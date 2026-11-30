package com.hoppinzq.agent;

import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.session.SessionManager;
import com.hoppinzq.agent.session.SessionMessage;
import com.hoppinzq.agent.session.SessionStore;
import com.hoppinzq.agent.session.TokenUsage;
import org.junit.jupiter.api.Test;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;

import static com.hoppinzq.agent.constant.AIConstants.ROOT;
import static org.junit.jupiter.api.Assertions.*;

/**
 * usage 与消息对应关系测试：callIndex 让 token 账本可以回连到具体的 assistant 消息。
 * <p>内核写入顺序是 appendMessage(assistant) → recordUsage，因此第 N 次 LLM 调用的
 * usage 与第 N 条 assistant 消息的 callIndex 相同；压缩重写消息后按序重排。
 *
 * @author hoppinzq
 */
public class SessionUsageCorrelationTest {

    @Test
    public void testCallIndexLinksUsageToAssistantMessage() throws Exception {
        SessionManager sm = new SessionManager(new SessionStore(), new com.hoppinzq.agent.session.MessageConverter());
        String sessionId = sm.startNew();
        try {
            // 第 1 次调用：assistant 消息 + usage
            sm.onMessageAppended(LlmMessage.user("hello"));
            sm.onMessageAppended(LlmMessage.assistant("hi", null));
            sm.recordUsage(TokenUsage.builder().inputTokens(10L).outputTokens(5L).build());

            // 第 2 次调用
            sm.onMessageAppended(LlmMessage.assistant("second", null));
            sm.recordUsage(TokenUsage.builder().inputTokens(20L).outputTokens(6L).build());

            List<SessionMessage> msgs = sm.getMessages();
            List<TokenUsage> usage = sm.getUsageList();
            assertEquals(2, usage.size(), "两次调用应有两条 usage");

            assertEquals(1, msgs.get(1).getCallIndex(), "第 1 条 assistant 消息 callIndex=1");
            assertEquals(2, msgs.get(2).getCallIndex(), "第 2 条 assistant 消息 callIndex=2");
            assertEquals(1, usage.get(0).getCallIndex(), "第 1 条 usage 对应第 1 条 assistant 消息");
            assertEquals(2, usage.get(1).getCallIndex(), "第 2 条 usage 对应第 2 条 assistant 消息");

            // 压缩重写（replaceMessages）后序号按序重排，仍与 usage 对齐
            sm.replaceMessages(List.of(
                    LlmMessage.user("summary"),
                    LlmMessage.assistant("ok", null)));
            List<SessionMessage> replaced = sm.getMessages();
            assertEquals(1, replaced.get(1).getCallIndex(), "重写后 assistant 序号从 1 重排");
        } finally {
            Path file = Paths.get(ROOT, ".sessions", sessionId + ".json");
            Files.deleteIfExists(file);
        }
    }
}