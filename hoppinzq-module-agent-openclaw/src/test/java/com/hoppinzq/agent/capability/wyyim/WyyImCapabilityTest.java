package com.hoppinzq.agent.capability.wyyim;

import com.hoppinzq.agent.FakeLlmProvider;
import com.hoppinzq.agent.base.WebZQAgent;
import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.client.LlmResponse;
import com.hoppinzq.agent.constant.AIConstants;
import com.hoppinzq.agent.context.SessionContextHolder;
import com.hoppinzq.agent.tool.ToolDefinition;
import com.hoppinzq.wyymusic.im.WyyImProperties;
import com.hoppinzq.wyymusic.im.model.ImConversation;
import com.hoppinzq.wyymusic.im.model.ImMessage;
import com.hoppinzq.wyymusic.im.model.ImSong;
import com.hoppinzq.wyymusic.im.service.WyyImClient;
import com.hoppinzq.wyymusic.im.store.InMemoryWyyImMessageStore;
import com.hoppinzq.wyymusic.im.store.WyyImMessage;
import com.hoppinzq.wyymusic.im.store.WyyImMessageStore;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

/**
 * 网易云私信 agent 模式的整轮链路：stub 网关 + 内存留档 + 真实的 WebZQAgent（ReAct 循环）。
 * <p>覆盖：筛选规则（机器人/已对话/去重）、一轮的完整往返与私信落库、
 * 去重后的第二轮空转（不叫醒模型）、跳过、演练模式、防重复发送。
 *
 * @author hoppinzq
 */
public class WyyImCapabilityTest {

    /** 网关替身：不碰网络；会话列表与聊天记录由测试给定，发送记录进内存 */
    static class StubClient extends WyyImClient {
        final List<ImConversation> conversations = new ArrayList<>();
        final Map<Long, List<ImMessage>> histories = new HashMap<>();
        final List<String> sent = new ArrayList<>();
        private final InMemoryWyyImMessageStore archive;

        StubClient(WyyImProperties properties, InMemoryWyyImMessageStore store) {
            super(null, properties, store);
            this.archive = store;
        }

        @Override
        public long resolveSelfUid() {
            return 42L;
        }

        @Override
        public List<ImConversation> listConversations(long selfUid) {
            return conversations;
        }

        @Override
        public List<ImMessage> history(long selfUid, long peerUid) {
            List<ImMessage> messages = histories.getOrDefault(peerUid, List.of());
            // 与真实网关一致：拉到的历史入库存档
            archive.saveIncoming(peerUid, messages);
            return messages;
        }

        @Override
        public boolean sendText(long userId, String text) {
            sent.add("text:" + userId + ":" + text);
            // 与真实网关一致：真正发出去的才留档
            archive.saveOutgoing(WyyImMessageStore.DIRECTION_OUT_TEXT, userId, text, null, null, false,
                    SessionContextHolder.get());
            return true;
        }

        @Override
        public boolean sendSong(long userId, ImSong song, String msg) {
            sent.add("song:" + userId + ":" + song.getId());
            archive.saveOutgoing(WyyImMessageStore.DIRECTION_OUT_SONG, userId, msg, song.getId(), song.getName(),
                    false, SessionContextHolder.get());
            return true;
        }
    }

    private WyyImProperties properties;
    private InMemoryWyyImMessageStore store;
    private StubClient client;
    private WyyImCapability capability;
    private final List<String> turnSessionPrompts = new ArrayList<>();

    @BeforeEach
    public void setUp() {
        properties = new WyyImProperties();
        properties.setCookie("cookie-for-test");
        properties.setAgentAutoReply(true);
        // 定时器首次延迟 1 小时：测试手动调 runRound，不被后台轮询干扰
        properties.setInitialDelayMs(3_600_000L);
        store = new InMemoryWyyImMessageStore();
        client = new StubClient(properties, store);
        capability = new WyyImCapability(client, properties, null, store);
    }

    @AfterEach
    public void tearDown() {
        capability.onStop();
        SessionContextHolder.clear();
    }

    /** 用给定脚本装配宿主并挂载能力（每次测试独立，避免后台轮询与手动轮次互相干扰） */
    private WebZQAgent mountWith(FakeLlmProvider provider) {
        WebZQAgent host = new WebZQAgent(provider, "fake-model", capability.tools(), true);
        host.setSystemPrompt("sys");
        host.setTurnListener((sessionId, turn) -> turnSessionPrompts.add(sessionId + ":" + turn.prompt));
        capability.onStart(host);
        return host;
    }

    /** ReAct 的一步：<thought> + <action> + <action_input> */
    private static LlmResponse reactTurn(String action, String actionInputJson) {
        String text = "<thought>调工具</thought>\n<action>" + action + "</action>\n<action_input>" + actionInputJson + "</action_input>";
        return LlmResponse.builder()
                .message(LlmMessage.assistant(text, null))
                .finishReason(LlmResponse.FinishReason.STOP)
                .build();
    }

    /** ReAct 收尾：纯文本（无 Action -> 循环返回该文本） */
    private static LlmResponse reactFinal(String text) {
        return LlmResponse.builder()
                .message(LlmMessage.assistant("<thought>结束</thought>\n" + text, null))
                .finishReason(LlmResponse.FinishReason.STOP)
                .build();
    }

    private static ImConversation conversation(long uid, String nickname, String lastMessage, int unread) {
        return ImConversation.builder()
                .userId(uid).nickname(nickname).lastMessage(lastMessage)
                .lastTime(System.currentTimeMillis()).newMsgCount(unread)
                .build();
    }

    private static ImMessage incoming(long uid, String text) {
        return ImMessage.builder().msgId(uid * 10).fromSelf(false).senderId(uid)
                .senderName("对方" + uid).text(text).time(System.currentTimeMillis() - 60_000).build();
    }

    private static ImMessage outgoingSelf(long uid, String text) {
        return ImMessage.builder().msgId(uid * 10 + 1).fromSelf(true).senderId(42L)
                .text(text).time(System.currentTimeMillis() - 30_000).build();
    }

    @Test
    public void fullRoundRepliesAndArchivesThenIdles() {
        // 101 对方等着回复；102 机器人（应被筛掉）
        client.conversations.add(conversation(101L, "小明", "在吗", 1));
        client.conversations.add(conversation(102L, "网易云小秘书", "系统通知", 3));
        client.histories.put(101L, List.of(outgoingSelf(101L, "上次推荐的歌不错"), incoming(101L, "在吗")));
        client.histories.put(102L, List.of(incoming(102L, "系统通知")));

        FakeLlmProvider provider = new FakeLlmProvider(
                reactTurn("wyy_im_pending", "{}"),
                reactTurn("wyy_im_history", "{\"uid\":101}"),
                reactTurn("wyy_send_text", "{\"uid\":101,\"msg\":\"在的，怎么了\"}"),
                reactFinal("待回复 1 个，已回复 1 个"));
        mountWith(provider);

        String result = capability.runRound();

        assertTrue(result.contains("已回复 1 个"), "agent 的汇报文本应原样返回，实际: " + result);
        assertEquals(List.of("text:101:在的，怎么了"), client.sent, "只向 101 发了一条文本，机器人 102 不碰");

        // 私信落库：101 收到一条（已标 replied）+ 发出一条；102 机器人不落库
        assertEquals(2, store.listByPeer(101L, 50).size(), "收到 + 发出");
        assertEquals(1, store.listByPeer(101L, 50).stream()
                .filter(r -> "replied".equals(r.getStatus())).count(), "收到的私信被标为已回复");
        assertEquals(1, store.byDirection("out_text").size());
        assertEquals("在的，怎么了", store.byDirection("out_text").get(0).getContent());
        assertTrue(store.listByPeer(102L, 10).isEmpty(), "机器人会话在筛选阶段就被跳过，history 没拉过");

        // 对话记录落库回调：一轮跑在专用会话 wyy-im 上，prompt 是轮次任务
        assertEquals(1, turnSessionPrompts.size());
        assertTrue(turnSessionPrompts.get(0).startsWith(WyyImCapability.SESSION_ID + ":"),
                "轮次跑在专用会话 " + WyyImCapability.SESSION_ID);
        assertTrue(turnSessionPrompts.get(0).contains("网易云私信自动回复"));

        // 第二轮：101 已回复，无待回复 -> 不叫醒模型
        int callsBefore = provider.requests.size();
        assertEquals(WyyImCapability.NOTHING_TO_REPLY, capability.runRound());
        assertEquals(callsBefore, provider.requests.size(), "没有待回复时不应发起任何 LLM 调用");
    }

    @Test
    public void skipMarksHandledSoNextRoundSkipsIt() {
        client.conversations.add(conversation(103L, "广告哥", "加微信看片", 1));
        client.histories.put(103L, List.of(incoming(103L, "加微信看片")));

        mountWith(new FakeLlmProvider(
                reactTurn("wyy_im_pending", "{}"),
                reactTurn("wyy_im_skip", "{\"uid\":103,\"reason\":\"广告\"}"),
                reactFinal("跳过 1 个")));

        assertTrue(capability.runRound().contains("跳过 1 个"));
        assertTrue(client.sent.isEmpty(), "跳过的会话不应发送任何内容");
        assertEquals("skipped", store.listByPeer(103L, 10).get(0).getStatus());

        // 第二轮：已跳过 -> 无待回复 -> 只有一次 pending 判定请求（脚本若被继续消费会脚本越界而炸）
        assertEquals(WyyImCapability.NOTHING_TO_REPLY, capability.runRound());
    }

    @Test
    public void dryRunRecordsWithoutMarkingReplied() {
        properties.setDryRun(true);
        client.conversations.add(conversation(104L, "乐迷", "推荐首歌", 1));
        client.histories.put(104L, List.of(incoming(104L, "推荐首歌")));

        mountWith(new FakeLlmProvider(
                reactTurn("wyy_im_pending", "{}"),
                reactTurn("wyy_send_text", "{\"uid\":104,\"msg\":\"给你推一首晴天\"}"),
                reactFinal("演练完成")));

        assertTrue(capability.runRound().contains("演练完成"));
        assertTrue(client.sent.isEmpty(), "演练模式不真正发送");

        // 发送记录以 dry_run 状态入库；收到的消息保持 pending（下一轮还能继续演练）
        assertEquals("dry_run", store.byDirection("out_text").get(0).getStatus());
        assertEquals("pending", store.listByPeer(104L, 10).stream()
                .filter(r -> "in".equals(r.getDirection())).findFirst().orElseThrow().getStatus());
    }

    @Test
    public void duplicateSendInRoundIsBlockedButManualIsNot() throws Exception {
        client.conversations.add(conversation(105L, "乐迷", "在吗", 1));
        client.histories.put(105L, List.of(incoming(105L, "在吗")));

        mountWith(new FakeLlmProvider(
                reactTurn("wyy_im_pending", "{}"),
                reactTurn("wyy_send_text", "{\"uid\":105,\"msg\":\"第一遍\"}"),
                reactTurn("wyy_send_text", "{\"uid\":105,\"msg\":\"第二遍\"}"),
                reactFinal("结束")));

        capability.runRound();
        assertEquals(List.of("text:105:第一遍"), client.sent, "同一轮里对同一会话的第二条发送被拦下");

        // 用户在对话里手动给同一个人连发两条是正常用法，不受轮次防重限制（roundLock 未被当前线程持有）
        ToolDefinition sendTool = capability.tools().stream()
                .filter(t -> "wyy_send_text".equals(t.getName())).findFirst().orElseThrow();
        String first = (String) sendTool.getTypedInvoker()
                .apply(AIConstants.OBJECT_MAPPER.readValue("{\"uid\":105,\"msg\":\"手动第一条\"}",
                        WyyImInputs.SendText.class));
        String second = (String) sendTool.getTypedInvoker()
                .apply(AIConstants.OBJECT_MAPPER.readValue("{\"uid\":105,\"msg\":\"手动第二条\"}",
                        WyyImInputs.SendText.class));
        assertTrue(first.contains("已向 uid=105"), first);
        assertTrue(second.contains("已向 uid=105"), "手动连发不受防重限制，实际: " + second);
        assertEquals(3, client.sent.size(), "轮次一条 + 手动两条");
    }

    @Test
    public void noCookieShortCircuits() {
        properties.setCookie("");
        assertEquals("未配置 Cookie，跳过", capability.runRound());
    }
}
