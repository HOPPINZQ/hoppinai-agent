package com.hoppinzq.agent.capability.wyyim;

import com.hoppinzq.agent.base.WebZQAgent;
import com.hoppinzq.agent.base.ZQAgent;
import com.hoppinzq.agent.capability.Capability;
import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.context.SessionContextHolder;
import com.hoppinzq.agent.tool.ToolDefinition;
import com.hoppinzq.wyymusic.im.WyyImProperties;
import com.hoppinzq.wyymusic.im.model.ImConversation;
import com.hoppinzq.wyymusic.im.model.ImMessage;
import com.hoppinzq.wyymusic.im.model.ImRunResult;
import com.hoppinzq.wyymusic.im.model.ImSong;
import com.hoppinzq.wyymusic.im.service.WyyImClient;
import com.hoppinzq.wyymusic.im.service.WyyImService;
import com.hoppinzq.wyymusic.im.store.WyyImMessageStore;
import lombok.extern.slf4j.Slf4j;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.locks.ReentrantLock;

import static com.hoppinzq.agent.constant.AIConstants.SUBTASK_MAX_ITERATIONS;
import static com.hoppinzq.wyymusic.im.store.WyyImMessageStore.*;

/**
 * 网易云私信能力包（案例形态的 demo：可整体摘除的能力）。
 *
 * <p>它把「网易云私信自动回复」从一条独立的小 AI 链路（{@code WyyImScheduler → WyyImService.runOnce
 * → WyyImAi}：自己拼 prompt、自己调模型、靠 JSON 协议取回复）改成<b>主对话 agent 自己做</b>：
 * <pre>
 *   定时器命中 → 代码先筛一遍「哪些会话需要回复」（不花 LLM 调用；没有就不叫醒模型）
 *     → 有待回复 → agent.runTask(任务 prompt)
 *        → wyy_im_pending   待回复清单（复用上面的筛选结果）
 *        → wyy_im_history   读最近对话
 *        → wyy_send_text    回复（写什么、要不要顺带点歌，模型判断）
 *        → wyy_send_song    可选
 * </pre>
 * 确定性的部分（机器人过滤、去重、超时、演练模式、条数上限）留在代码里，语言生成的部分交给 agent。
 * 这与 cron 能力的做法一致：调度只负责「发现」，执行交给宿主 agent 的 {@link ZQAgent#runTask}。
 *
 * <p>向内核提供：
 * <ul>
 *   <li>工具：{@code wyy_im_pending} / {@code wyy_im_conversations} / {@code wyy_im_history} /
 *       {@code wyy_search_song} / {@code wyy_send_text} / {@code wyy_send_song} / {@code wyy_im_skip}；
 *       未开启 agent 模式时另有 {@code wyy_im_auto_reply}（旧链路入口，保持原有行为）</li>
 *   <li>系统提示片段：工具清单 + 回复规范（人设、长度、何时点歌）</li>
 *   <li>生命周期：{@link #onStart} 在 {@code wyy.im.agent-auto-reply=true} 时启动轮询（daemon 线程），
 *       {@link #onStop} 关闭</li>
 * </ul>
 *
 * <p>持久化：
 * <ul>
 *   <li><b>私信留档与去重</b>走 {@link WyyImMessageStore}（PostgreSQL）。收到的私信、发出的回复在网关
 *       {@link WyyImClient} 统一落库；「这条消息回复过没有」以库里的状态为准，进程重启后不会重复回复。
 *       查询状态失败时按「已处理」处理——宁可这一轮漏回，也不重复打扰对方。</li>
 *   <li><b>每一轮的对话记录</b>（任务 prompt、工具调用与结果、汇报）由宿主 WebZQAgent 的往返记录写进
 *       chat_message（会话 {@link #SESSION_ID}），与本模块其它对话同一张表。</li>
 * </ul>
 *
 * <p>与旧链路的关系：两者共用 {@link WyyImClient} 与 {@link WyyImProperties}（同一套 cookie、dry-run、
 * 机器人名单）；{@code agent-auto-reply=true} 时旧链路的 {@code runOnce} 自动让位，不会双重回复。
 * 默认 {@code agent-auto-reply=false}，行为与之前一致。
 *
 * <p>比旧链路多一个依赖：宿主必须是 {@link WebZQAgent}（多会话）。私信轮次跑在专用会话
 * {@link #SESSION_ID} 里，与用户会话互不污染上下文。
 *
 * @author hoppinzq
 */
@Slf4j
public class WyyImCapability implements Capability {

    /** agent 模式专用的会话 id：私信轮次与用户会话隔离，互不污染上下文 */
    public static final String SESSION_ID = "wyy-im";

    /** 一轮里没有需要回复的私信时的返回值 */
    public static final String NOTHING_TO_REPLY = "本轮无需回复";

    /** 交给宿主 agent 的任务 prompt（工具清单由系统提示给出，这里只说流程） */
    public static final String POLL_PROMPT = """
    现在执行一轮「网易云私信自动回复」，严格按以下步骤：
    1. 调用 wyy_im_pending 查看待回复的私信清单。如果清单为空，只回复「本轮无需回复」并结束。
    2. 逐个处理清单里的会话：先调用 wyy_im_history 读取最近的对话（uid 用清单给出的值），理解对方在说什么。
    3. 用 wyy_send_text 回复对方（uid 与清单一致）。同一个会话只回复一次。
    4. 只有当对方在聊音乐、点歌、说心情，或对话氛围适合分享一首歌时，才用 wyy_send_song 送歌；不要强行推歌。
    5. 如果这条消息不适合回复（骚扰、广告、无法回应的内容），调用 wyy_im_skip 跳过它，不要发送任何内容。
    6. 全部处理完后汇报结果：待回复 N 个、已回复 M 个、跳过 K 个。
    """;

    /** 回复规范：沿用旧链路 WyyImAi 的人设与约束 */
    static final String REPLY_RULES = """
    ## 网易云私信回复规范（wyy_send_text / wyy_send_song 的内容要求）
    处理网易云私信时，你以「云村小助手」的身份回复——网易云音乐私信里一个有人情味的音乐搭子。
    1. 用中文口语，1~3 句话，尽量 80 字以内；不要自称 AI，不要说"作为一个人工智能"。
    2. 对方聊音乐、点歌、说心情、求推荐，或氛围合适时，可以用 wyy_send_song 分享一首歌（keywords 尽量是"歌名 歌手"）；否则不要强行推歌。
    3. 不要编造歌曲 id、播放链接或歌手信息；歌以 wyy_search_song / wyy_send_song 的返回为准。
    4. 对方道谢、告别时，简短回应即可。
    5. 不讨论敏感内容；不引导转账、付费或点击外链。
    """;

    private static final DateTimeFormatter TIME_FORMAT = DateTimeFormatter.ofPattern("MM-dd HH:mm");

    /** 一个待回复会话最多占用的工具轮次：history + send_text + send_song */
    private static final int TURNS_PER_CONVERSATION = 3;

    private static final int HANDLED_CACHE_SIZE = 5_000;

    private final WyyImClient client;
    private final WyyImProperties properties;
    /** 旧链路（独立小 AI）：仅在未开启 agent 模式时用于 wyy_im_auto_reply，可为 null */
    private final WyyImService legacyService;
    /** 私信留档与去重状态 */
    private final WyyImMessageStore store;

    private final ReentrantLock roundLock = new ReentrantLock();

    /**
     * 已处理 key 的进程内缓存（有界）。库是事实来源，这里是两层保险：
     * 一是省掉每轮对同一条消息的重复查询；二是消息<b>已经发出去</b>之后写库若失败，
     * 至少在本进程内不会再把它当成「没回复过」。
     */
    private final Map<String, Boolean> handledKeys = Collections.synchronizedMap(
            new LinkedHashMap<>() {
                @Override
                protected boolean removeEldestEntry(Map.Entry<String, Boolean> eldest) {
                    return size() > HANDLED_CACHE_SIZE;
                }
            });

    /** 每个会话已知的最后消息时间：先用会话列表的时间粗筛，减少无意义的 history 请求 */
    private final Map<Long, Long> lastKnownTime = new ConcurrentHashMap<>();

    /** 待回复会话 -> 其最后一条对方消息的 key：回复/跳过后据此标记已处理 */
    private final Map<Long, String> pendingKeys = new ConcurrentHashMap<>();

    /** 已判定待回复、但既没回复也没跳过的会话：轮次结束时清掉它们的粗筛时间，保证下一轮重试 */
    private final Set<Long> awaiting = ConcurrentHashMap.newKeySet();

    /** 本轮已回复或已跳过的会话（uid）：清单里不再列出，也不能再对它发文本 */
    private final Set<Long> handled = ConcurrentHashMap.newKeySet();

    /** 当前自动轮次开始时的筛选结果；null = 不在自动轮次里（对话中手动调用工具时实时筛选） */
    private volatile Scan roundScan;

    /** onStart 捕获的宿主 agent */
    private volatile WebZQAgent agent;

    private volatile ScheduledExecutorService poller;

    /** 一轮开始时的筛选结果 */
    private record Scan(int scanned, List<ImConversation> pending) {
    }

    public WyyImCapability(WyyImClient client, WyyImProperties properties, WyyImService legacyService,
                           WyyImMessageStore store) {
        this.client = client;
        this.properties = properties;
        this.legacyService = legacyService;
        this.store = store;
    }

    @Override
    public String name() {
        return "wyy-im";
    }

    // ============================== 生命周期 ==============================

    @Override
    public void onStart(ZQAgent agent) {
        if (!(agent instanceof WebZQAgent)) {
            throw new IllegalStateException(
                    "wyy-im 能力依赖多会话宿主 WebZQAgent（私信轮次使用独立会话 " + SESSION_ID + "）");
        }
        this.agent = (WebZQAgent) agent;
        if (!properties.isEnabled() || !properties.isAgentAutoReply()) {
            log.info("[wyy-im] agent 模式自动回复未开启（wyy.im.agent-auto-reply=false），仅注册工具");
            return;
        }
        poller = Executors.newSingleThreadScheduledExecutor(r -> {
            Thread t = new Thread(r, "wyy-im-agent-poller");
            t.setDaemon(true);
            return t;
        });
        // 单线程 + 固定延迟：上一轮跑完才开始计时，轮次之间天然不重叠
        poller.scheduleWithFixedDelay(this::safeRound,
                Math.max(0, properties.getInitialDelayMs()),
                Math.max(1000, properties.getPollIntervalMs()),
                TimeUnit.MILLISECONDS);
        if (isBlank(properties.getCookie())) {
            log.warn("[wyy-im] agent 模式已开启，但未配置 Cookie，轮询不会做任何事。请设置环境变量 WYY_COOKIE 或配置 wyy.im.cookie");
        }
        log.info("[wyy-im] agent 模式私信自动回复已启动: 轮询间隔={}ms, dryRun={}, 推荐歌曲={}",
                properties.getPollIntervalMs(), properties.isDryRun(), properties.isSendSong());
    }

    @Override
    public void onStop() {
        ScheduledExecutorService running = poller;
        poller = null;
        if (running != null) {
            running.shutdownNow();
        }
    }

    /**
     * 执行一轮：先用代码筛出待回复的私信；有的话把任务 prompt 交给宿主 agent，由它用 wyy_im_* 工具跑完。
     * <p>定时轮询与手动触发（HTTP）都走这里；同一时刻只允许一轮（tryLock，重入直接跳过）。
     *
     * @return agent 的汇报文本；没有待回复的私信时为 {@link #NOTHING_TO_REPLY}（不叫醒模型）
     */
    public String runRound() {
        if (!properties.isEnabled()) {
            return "私信自动回复未开启（wyy.im.enabled=false）";
        }
        if (isBlank(properties.getCookie())) {
            return "未配置 Cookie，跳过";
        }
        WebZQAgent host = agent;
        if (host == null) {
            return "能力尚未挂载：需要先 agent.capability(new WyyImCapability(...))";
        }
        if (!roundLock.tryLock()) {
            return "上一轮仍在执行，跳过本次";
        }
        try {
            handled.clear();
            // 先用代码筛一遍：没有待回复的私信就不叫醒模型——省一次 LLM 调用，也不产生空转的对话记录
            Scan scan = scan();
            if (scan == null) {
                return "Error: 无法获取当前网易云登录账号，请检查 wyy.im.cookie 是否有效";
            }
            if (scan.pending().isEmpty()) {
                return NOTHING_TO_REPLY;
            }
            roundScan = scan;
            // 每轮都是独立任务：不恢复历史、从空上下文开始，不携带上一轮的对话
            List<LlmMessage> context = host.getMessageParams(SESSION_ID, false);
            context.clear();
            SessionContextHolder.set(SESSION_ID);
            try {
                return host.runTask(POLL_PROMPT);
            } finally {
                SessionContextHolder.clear();
                retryNextRound();
            }
        } catch (Exception e) {
            log.error("[wyy-im] agent 模式本轮执行失败", e);
            return "Error: " + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage());
        } finally {
            roundScan = null;
            roundLock.unlock();
            handled.clear();
        }
    }

    private void safeRound() {
        try {
            String result = runRound();
            if (NOTHING_TO_REPLY.equals(result)) {
                log.debug("[wyy-im] agent 本轮结果: {}", result);
            } else {
                log.info("[wyy-im] agent 本轮结果: {}", preview(result));
            }
        } catch (Exception e) {
            log.error("[wyy-im] agent 模式定时轮询异常", e);
        }
    }

    /** 本轮判定待回复、但既没回复也没跳过的会话：清掉粗筛时间，保证下一轮重新检查（而不是被粗筛挡住） */
    private void retryNextRound() {
        for (Long uid : awaiting) {
            lastKnownTime.remove(uid);
        }
        awaiting.clear();
    }

    // ============================== 工具 ==============================

    @Override
    public List<ToolDefinition> tools() {
        List<ToolDefinition> tools = new ArrayList<>();

        tools.add(new ToolDefinition(
                "wyy_im_pending",
                "查看「对方发来、尚未回复」的网易云私信会话清单（已跳过机器人、自己和超时消息，并做过去重）。"
                        + "处理私信的第一步：返回每个待回复会话的 uid、昵称、最后一条消息。",
                ToolDefinition.createInputSchema(Map.of(), List.of()),
                Map.class,
                this::invokePending));

        tools.add(new ToolDefinition(
                "wyy_im_conversations",
                "查看当前登录的网易云账号的私信会话列表。返回每个会话的对方 uid、昵称、未读数和最后一条消息。",
                ToolDefinition.createInputSchema(
                        Map.of("limit", ToolDefinition.createProperty("integer", "最多返回多少个会话，默认 20")),
                        List.of()
                ),
                WyyImInputs.Conversations.class,
                this::invokeConversations));

        tools.add(new ToolDefinition(
                "wyy_im_history",
                "查看与某个网易云用户的私信聊天记录（按时间升序）。uid 来自 wyy_im_pending 或 wyy_im_conversations。"
                        + "回复前先读记录，理解上下文。",
                ToolDefinition.createInputSchema(
                        Map.of(
                                "uid", ToolDefinition.createProperty("integer", "对方用户 id，必填"),
                                "limit", ToolDefinition.createProperty("integer", "最多返回多少条消息，默认 20")
                        ),
                        List.of("uid")
                ),
                WyyImInputs.History.class,
                this::invokeHistory));

        tools.add(new ToolDefinition(
                "wyy_search_song",
                "在网易云音乐搜索歌曲，返回歌曲 id、歌名、歌手，可用于 wyy_send_song 的 songId。"
                        + "用户想听歌、求推荐、描述心情时使用。",
                ToolDefinition.createInputSchema(
                        Map.of(
                                "keywords", ToolDefinition.createProperty("string", "搜索关键词，如「周杰伦 晴天」或「适合雨天的民谣」"),
                                "limit", ToolDefinition.createProperty("integer", "返回数量，默认 5，最多 10")
                        ),
                        List.of("keywords")
                ),
                WyyImInputs.SearchSong.class,
                this::invokeSearchSong));

        tools.add(new ToolDefinition(
                "wyy_send_text",
                "以当前登录的网易云账号向指定用户发送一条文本私信。这是真实发送操作，发送前必须确认 uid 和内容。"
                        + "dry-run 模式下只会返回拟发送内容，不会真正发送。",
                ToolDefinition.createInputSchema(
                        Map.of(
                                "uid", ToolDefinition.createProperty("integer", "对方用户 id，必填"),
                                "msg", ToolDefinition.createProperty("string", "私信内容，必填")
                        ),
                        List.of("uid", "msg")
                ),
                WyyImInputs.SendText.class,
                this::invokeSendText));

        tools.add(new ToolDefinition(
                "wyy_send_song",
                "以当前登录的网易云账号向指定用户发送一首歌曲私信。传 songId 直接发送；也可以传 keywords，由工具先搜索再发送第一首。"
                        + "这是真实发送操作，dry-run 模式下不会真正发送。",
                ToolDefinition.createInputSchema(
                        Map.of(
                                "uid", ToolDefinition.createProperty("integer", "对方用户 id，必填"),
                                "songId", ToolDefinition.createProperty("integer", "歌曲 id；与 keywords 二选一"),
                                "keywords", ToolDefinition.createProperty("string", "搜歌关键词；songId 为空时使用"),
                                "msg", ToolDefinition.createProperty("string", "随歌曲发送的一句话")
                        ),
                        List.of("uid")
                ),
                WyyImInputs.SendSong.class,
                this::invokeSendSong));

        tools.add(new ToolDefinition(
                "wyy_im_skip",
                "把一个待回复会话标记为已处理但不回复。用于不需要回复的私信（骚扰、广告、无法回应的内容），"
                        + "避免每轮都被重复列出。等对方再来新消息时才会重新处理。",
                ToolDefinition.createInputSchema(
                        Map.of(
                                "uid", ToolDefinition.createProperty("integer", "对方用户 id，必填"),
                                "reason", ToolDefinition.createProperty("string", "跳过原因")
                        ),
                        List.of("uid")
                ),
                WyyImInputs.Skip.class,
                this::invokeSkip));

        // 旧链路入口：只在未切换 agent 模式时保留。切换后由 agent 自己执行，
        // 不能再用「工具里驱动 agent」的方式——那会在一轮 runTask 里再起一轮 runTask。
        if (!properties.isAgentAutoReply() && legacyService != null) {
            tools.add(new ToolDefinition(
                    "wyy_im_auto_reply",
                    "立即执行一轮私信自动回复：拉取所有未回复会话，交给 AI 生成回复，并发送文本/歌曲。"
                            + "与定时任务逻辑一致。用户说「处理一下私信」「帮我回复未读消息」时使用。",
                    ToolDefinition.createInputSchema(Map.of(), List.of()),
                    Map.class,
                    this::invokeLegacyAutoReply));
        }

        return tools;
    }

    // ============================== 提示片段 ==============================

    @Override
    public List<String> promptFragments() {
        StringBuilder tools = new StringBuilder("# 网易云私信\n");
        for (ToolDefinition tool : tools()) {
            tools.append("- ").append(tool.getName()).append(": ").append(tool.getDescription()).append('\n');
        }
        return List.of(tools.toString(), REPLY_RULES);
    }

    // ============================== 工具实现 ==============================

    private String invokePending(Map input) {
        // 自动轮次内复用轮次开始时的筛选结果（不重复请求接口）；对话中手动调用则实时筛选
        Scan scan = roundScan;
        boolean live = scan == null;
        if (live) {
            scan = scan();
        }
        if (scan == null) {
            return "错误：无法获取当前网易云登录账号，请检查 wyy.im.cookie 是否有效";
        }
        List<ImConversation> pending = outstanding(scan.pending());
        if (pending.isEmpty()) {
            return "共扫描 " + scan.scanned() + " 个会话，没有需要回复的私信";
        }
        StringBuilder sb = new StringBuilder("共扫描 ").append(scan.scanned())
                .append(" 个会话，其中 ").append(pending.size()).append(" 个待回复");
        if (live && pending.size() >= perCallLimit()) {
            sb.append("（已达单次上限，其余会话下一轮处理）");
        }
        sb.append("：\n");
        for (int i = 0; i < pending.size(); i++) {
            ImConversation conversation = pending.get(i);
            sb.append(i + 1).append(". uid=").append(conversation.getUserId())
                    .append(" 昵称=").append(conversation.getNickname())
                    .append(" 最后消息=").append(truncate(conversation.getLastMessage(), 80));
            if (conversation.getLastTime() > 0) {
                sb.append(" 时间=").append(formatTime(conversation.getLastTime()));
            }
            sb.append('\n');
        }
        return sb.toString();
    }

    /** 扫描会话列表并筛出待回复的会话；登录态无效时返回 null */
    private Scan scan() {
        long selfUid = client.resolveSelfUid();
        if (selfUid <= 0) {
            log.warn("[wyy-im] 无法获取当前网易云登录账号，请检查 wyy.im.cookie 是否有效");
            return null;
        }
        List<ImConversation> conversations = client.listConversations(selfUid);
        return new Scan(conversations.size(), findPending(selfUid, conversations));
    }

    /** 清单里去掉本轮已回复/已跳过的 */
    private List<ImConversation> outstanding(List<ImConversation> pending) {
        List<ImConversation> left = new ArrayList<>();
        for (ImConversation conversation : pending) {
            if (!handled.contains(conversation.getUserId())) {
                left.add(conversation);
            }
        }
        return left;
    }

    /**
     * 从会话列表里筛出待回复的会话。筛选规则与旧链路 WyyImService.processConversation 一致：
     * 跳过自己与机器人 → 会话列表无新动静则不拉 history → 最后一条是自己发的不算 → 已处理过的不算
     * → 超过 max-age-minutes 的旧消息标记处理后不算。
     */
    private List<ImConversation> findPending(long selfUid, List<ImConversation> conversations) {
        List<ImConversation> pending = new ArrayList<>();
        int inspected = 0;
        for (ImConversation conversation : conversations) {
            if (inspected >= Math.max(1, properties.getMaxConversations())) {
                break;
            }
            if (conversation.getUserId() <= 0 || conversation.getUserId() == selfUid) {
                continue;
            }
            if (isBot(conversation)) {
                log.debug("[wyy-im] 跳过机器人会话: {} ({})", conversation.getNickname(), conversation.getUserId());
                continue;
            }
            inspected++;
            if (isPending(selfUid, conversation)) {
                pending.add(conversation);
                if (pending.size() >= perCallLimit()) {
                    break;
                }
            }
        }
        return pending;
    }

    private boolean isPending(long selfUid, ImConversation conversation) {
        long peerUid = conversation.getUserId();
        long listTime = conversation.getLastTime();

        // 粗筛：会话列表没有任何新动静时，不再拉取 history
        Long known = lastKnownTime.get(peerUid);
        if (conversation.getNewMsgCount() <= 0 && listTime > 0 && known != null && listTime <= known) {
            return false;
        }

        List<ImMessage> history;
        try {
            history = client.history(selfUid, peerUid);
        } catch (Exception e) {
            log.warn("[wyy-im] 拉取聊天记录失败 uid={}: {}", peerUid, e.getMessage());
            return false;
        }
        if (history.isEmpty()) {
            if (listTime > 0) {
                lastKnownTime.merge(peerUid, listTime, Math::max);
            }
            return false;
        }
        ImMessage last = history.get(history.size() - 1);
        lastKnownTime.merge(peerUid, Math.max(listTime, last.getTime()), Math::max);

        if (last.isFromSelf()) {
            // 已对话的不管：最后一条是我们发出的
            return false;
        }
        String key = last.dedupeKey(peerUid);
        if (isHandled(key)) {
            return false;
        }
        long ageMinutes = properties.getMaxAgeMinutes();
        if (ageMinutes > 0 && last.getTime() > 0
                && System.currentTimeMillis() - last.getTime() > ageMinutes * 60_000L) {
            // 旧消息不再打扰
            markHandled(peerUid, key, STATUS_EXPIRED);
            return false;
        }
        pendingKeys.put(peerUid, key);
        awaiting.add(peerUid);
        return true;
    }

    // ============================== 去重 ==============================

    /** 回复成功（或演练模式下已拟好回复）：该会话最后那条对方消息标记为已处理 */
    private void markReplied(long uid) {
        awaiting.remove(uid);
        String key = pendingKeys.remove(uid);
        if (key != null) {
            markHandled(uid, key, STATUS_REPLIED);
        }
    }

    private boolean isHandled(String msgKey) {
        return handledKeys.containsKey(msgKey) || store.isHandled(msgKey);
    }

    private void markHandled(long peerUid, String msgKey, String status) {
        // 先落进程内缓存再写库：写库失败时，本进程内仍然不会把这条消息当成「没处理过」
        handledKeys.put(msgKey, Boolean.TRUE);
        try {
            store.markHandled(peerUid, msgKey, status);
        } catch (Exception e) {
            log.error("[wyy-im] 标记私信处理状态失败（本进程内仍按已处理对待）key={}, status={}", msgKey, status, e);
        }
    }

    // ============================== 工具实现（续） ==============================

    private String invokeConversations(WyyImInputs.Conversations in) {
        long selfUid = client.resolveSelfUid();
        if (selfUid <= 0) {
            return "错误：无法获取当前网易云登录账号，请检查 wyy.im.cookie 是否有效";
        }
        List<ImConversation> conversations = client.listConversations(selfUid);
        if (conversations.isEmpty()) {
            return "当前账号（uid=" + selfUid + "）暂无私信会话";
        }
        int size = clamp(in.getLimit(), 20, 1, 50);
        StringBuilder sb = new StringBuilder("当前账号 uid=").append(selfUid)
                .append("，共 ").append(conversations.size()).append(" 个会话：\n");
        for (int i = 0; i < Math.min(size, conversations.size()); i++) {
            ImConversation conversation = conversations.get(i);
            sb.append(i + 1).append(". uid=").append(conversation.getUserId())
                    .append(" 昵称=").append(conversation.getNickname())
                    .append(" 未读=").append(conversation.getNewMsgCount())
                    .append(" 最后消息=").append(truncate(conversation.getLastMessage(), 80));
            if (conversation.getLastTime() > 0) {
                sb.append(" 时间=").append(formatTime(conversation.getLastTime()));
            }
            sb.append('\n');
        }
        return sb.toString();
    }

    private String invokeHistory(WyyImInputs.History in) {
        long selfUid = client.resolveSelfUid();
        if (selfUid <= 0) {
            return "错误：无法获取当前网易云登录账号，请检查 wyy.im.cookie 是否有效";
        }
        if (in.getUid() == null || in.getUid() <= 0) {
            return "错误：uid 必填，可先调用 wyy_im_pending 或 wyy_im_conversations 获取";
        }
        int size = clamp(in.getLimit(), 20, 1, 100);
        List<ImMessage> messages = client.history(selfUid, in.getUid());
        if (messages.isEmpty()) {
            return "与 uid=" + in.getUid() + " 没有聊天记录";
        }
        int from = Math.max(0, messages.size() - size);
        StringBuilder sb = new StringBuilder("与 uid=").append(in.getUid())
                .append(" 的最近 ").append(messages.size() - from).append(" 条私信：\n");
        for (int i = from; i < messages.size(); i++) {
            ImMessage message = messages.get(i);
            sb.append('[').append(formatTime(message.getTime())).append("] ")
                    .append(message.isFromSelf() ? "我" : "对方")
                    .append(": ").append(truncate(message.getText(), 200)).append('\n');
        }
        return sb.toString();
    }

    private String invokeSearchSong(WyyImInputs.SearchSong in) {
        String keywords = in.getKeywords() == null ? "" : in.getKeywords().trim();
        if (keywords.isEmpty()) {
            return "错误：keywords 必填";
        }
        int size = clamp(in.getLimit(), 5, 1, 10);
        List<ImSong> songs = client.searchSongs(keywords, size);
        if (songs.isEmpty()) {
            return "没有搜索到歌曲：" + keywords;
        }
        StringBuilder sb = new StringBuilder("搜索「").append(keywords).append("」结果：\n");
        for (int i = 0; i < songs.size(); i++) {
            sb.append(i + 1).append(". ").append(songDesc(songs.get(i))).append('\n');
        }
        return sb.toString();
    }

    private String invokeSendText(WyyImInputs.SendText in) {
        long uid = in.getUid() == null ? 0L : in.getUid();
        String msg = in.getMsg() == null ? "" : in.getMsg().trim();
        if (uid <= 0) {
            return "错误：uid 必填（来自 wyy_im_pending / wyy_im_conversations）";
        }
        if (msg.isEmpty()) {
            return "错误：msg 必填";
        }
        // 防重复发送只约束自动轮次：用户在对话里手动给同一个人连发两条是正常用法，不能拦。
        // 轮次线程持有 roundLock，而 agent 执行工具与轮次同线程，据此区分「自动轮次」与「用户手动调用」。
        boolean inRound = roundLock.isHeldByCurrentThread();
        if (inRound && handled.contains(uid)) {
            // 旧链路一个会话只发一次；agent 模式下模型可能重复调用，这里兜住
            return "错误：本轮已经回复过 uid=" + uid + "，请勿重复发送";
        }
        msg = limit(msg, Math.max(20, properties.getMaxReplyLength()));
        if (properties.isDryRun()) {
            if (inRound) {
                handled.add(uid);
                awaiting.remove(uid);
            }
            // 网关层只会给「真正发出去」的消息留档；演练模式下拟发送的内容在这里补一条记录
            recordOutgoing(DIRECTION_OUT_TEXT, uid, msg, null, null, true);
            return "当前为 dry-run 演练模式，未发送。拟发送给 uid=" + uid + "：" + msg;
        }
        boolean ok = client.sendText(uid, msg);
        if (!ok) {
            // 留在 awaiting 里：轮次结束时清掉粗筛时间，下一轮重试
            return "发送失败，请检查 Cookie 是否有效或网易云接口是否可用（下一轮会重试）";
        }
        if (inRound) {
            handled.add(uid);
        }
        markReplied(uid);
        return "已向 uid=" + uid + " 发送私信：" + msg;
    }

    private String invokeSendSong(WyyImInputs.SendSong in) {
        long uid = in.getUid() == null ? 0L : in.getUid();
        if (uid <= 0) {
            return "错误：uid 必填";
        }
        if (!properties.isSendSong()) {
            return "错误：配置已关闭点歌（wyy.im.send-song=false）";
        }
        ImSong song;
        if (in.getSongId() != null && in.getSongId() > 0) {
            song = ImSong.builder().id(in.getSongId()).name("歌曲 id=" + in.getSongId()).build();
        } else {
            String keywords = in.getKeywords() == null ? "" : in.getKeywords().trim();
            if (keywords.isEmpty()) {
                return "错误：songId 与 keywords 至少填写一个";
            }
            song = client.searchSong(limit(keywords, 60));
            if (song == null) {
                return "没有搜索到歌曲：" + keywords;
            }
        }
        String msg = in.getMsg() == null ? "" : in.getMsg().trim();
        if (msg.isEmpty()) {
            msg = "这首歌很适合现在的你";
        }
        msg = limit(msg, 60);
        String desc = songDesc(song);
        if (properties.isDryRun()) {
            recordOutgoing(DIRECTION_OUT_SONG, uid, msg, song.getId(), song.getName(), true);
            return "当前为 dry-run 演练模式，未发送。拟发送歌曲给 uid=" + uid + "：" + desc + "｜" + msg;
        }
        boolean ok = client.sendSong(uid, song, msg);
        return ok ? "已向 uid=" + uid + " 发送歌曲：" + desc
                : "发送歌曲失败，请检查 Cookie 是否有效或网易云接口是否可用";
    }

    private String invokeSkip(WyyImInputs.Skip in) {
        long uid = in.getUid() == null ? 0L : in.getUid();
        if (uid <= 0) {
            return "错误：uid 必填";
        }
        String key = pendingKeys.remove(uid);
        awaiting.remove(uid);
        handled.add(uid);
        if (key == null) {
            return "uid=" + uid + " 当前不在待回复清单里，无需跳过";
        }
        markHandled(uid, key, STATUS_SKIPPED);
        log.info("[wyy-im] 跳过会话 uid={}：{}", uid, in.getReason());
        return "已跳过 uid=" + uid + "，等对方再来消息时才会重新处理";
    }

    private String invokeLegacyAutoReply(Map input) {
        ImRunResult result = legacyService.runOnce();
        StringBuilder sb = new StringBuilder("私信自动回复执行完成：\n")
                .append("- 扫描会话: ").append(result.getScannedConversations()).append('\n')
                .append("- 待回复: ").append(result.getPendingConversations()).append('\n')
                .append("- 已回复: ").append(result.getRepliedConversations()).append('\n');
        if (result.getDetails() != null && !result.getDetails().isEmpty()) {
            sb.append("- 详情: ").append(String.join("；", result.getDetails())).append('\n');
        }
        if (result.getErrors() != null && !result.getErrors().isEmpty()) {
            sb.append("- 错误: ").append(String.join("；", result.getErrors())).append('\n');
        }
        return sb.toString();
    }

    // ============================== 留档 ==============================

    /** 留档是旁路：失败只记日志，不影响工具返回 */
    private void recordOutgoing(String direction, long peerUid, String content, Long songId, String songName,
                                boolean dryRun) {
        try {
            store.saveOutgoing(direction, peerUid, content, songId, songName, dryRun, SESSION_ID);
        } catch (Exception e) {
            log.warn("[wyy-im] 私信发送记录入库失败 uid={}: {}", peerUid, e.getMessage());
        }
    }

    // ============================== 内部工具 ==============================

    /** 单次 wyy_im_pending 最多列出的会话数：既受 max-conversations 约束，也要保证一轮能在迭代闸内做完 */
    private int perCallLimit() {
        int byIterations = Math.max(1, (SUBTASK_MAX_ITERATIONS - 1) / TURNS_PER_CONVERSATION);
        return Math.max(1, Math.min(Math.max(1, properties.getMaxConversations()), byIterations));
    }

    private boolean isBot(ImConversation conversation) {
        List<Long> botIds = properties.getBotUserIds();
        if (botIds != null && botIds.contains(conversation.getUserId())) {
            return true;
        }
        String nickname = conversation.getNickname();
        List<String> keywords = properties.getBotNicknameKeywords();
        if (nickname != null && keywords != null) {
            String lower = nickname.toLowerCase(Locale.ROOT);
            for (String keyword : keywords) {
                if (!isBlank(keyword) && lower.contains(keyword.toLowerCase(Locale.ROOT))) {
                    return true;
                }
            }
        }
        return false;
    }

    private static int clamp(Integer value, int defaultValue, int min, int max) {
        int size = value == null ? defaultValue : value;
        return Math.max(min, Math.min(max, size));
    }

    private static String limit(String text, int max) {
        if (text == null) {
            return "";
        }
        return text.length() <= max ? text : text.substring(0, max);
    }

    private static String formatTime(long epochMillis) {
        if (epochMillis <= 0) {
            return "-";
        }
        LocalDateTime time = LocalDateTime.ofInstant(Instant.ofEpochMilli(epochMillis), ZoneId.systemDefault());
        return TIME_FORMAT.format(time);
    }

    private static String truncate(String text, int max) {
        if (text == null) {
            return "";
        }
        String singleLine = text.replace('\n', ' ').trim();
        return singleLine.length() <= max ? singleLine : singleLine.substring(0, max) + "...";
    }

    private static String songDesc(ImSong song) {
        StringBuilder sb = new StringBuilder("id=").append(song.getId()).append(" 《").append(song.getName()).append('》');
        if (song.getArtist() != null) {
            sb.append(" - ").append(song.getArtist());
        }
        if (song.getAlbum() != null) {
            sb.append("（专辑：").append(song.getAlbum()).append('）');
        }
        return sb.toString();
    }

    private static String preview(String text) {
        if (text == null) {
            return "";
        }
        return text.length() <= 40 ? text : text.substring(0, 40) + "...";
    }

    private static boolean isBlank(String text) {
        return text == null || text.isBlank();
    }
}
