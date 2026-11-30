package com.hoppinzq.agent;

import com.hoppinzq.agent.base.WebZQAgent;
import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.client.LlmRequest;
import com.hoppinzq.agent.context.SessionContextHolder;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

import static org.junit.jupiter.api.Assertions.*;

/**
 * 内核模式（{@code reactMode=false}）下 WebZQAgent 的两条硬约束。
 *
 * <p>内核模式的意义：{@code runTask} 逐字调用内核的 {@code super.runTask}，与教学模块完全一致。
 * 但内核循环只认内核字段 {@code messageParams}（一个实例一份上下文），而 Web 的多会话共享
 * 同一个 WebZQAgent——直接在共享单例上跑内核循环，所有会话会写进同一份上下文。
 * 因此每次 runTask 新建「会话专属」的内核子实例（字段指向该会话的消息表）。
 *
 * @author hoppinzq
 */
public class WebZQAgentKernelLoopTest {

    private static final List<String> SESSIONS = List.of("alpha", "beta", "gamma", "delta");

    @BeforeEach
    public void reset() {
        EchoProvider.SEEN_TAGS.clear();
        WebZQAgentSmokeTest.TYPED_CALLS.clear();
    }

    @Test
    public void kernelLoopRunsUnmodifiedKernelToolLoop() {
        FakeLlmProvider provider = new FakeLlmProvider(
                FakeLlmProvider.toolUse(new LlmMessage.ToolCall("c1", "smoke_typed", "{\"text\":\"hi\"}")),
                FakeLlmProvider.assistantText("完成"));
        WebZQAgent agent = new WebZQAgent(provider, "fake-model",
                List.of(WebZQAgentSmokeTest.TYPED_TOOL), false);
        agent.setSystemPrompt("sys");

        SessionContextHolder.set("kernel-shape");
        try {
            assertEquals("完成", agent.runTask("做个冒烟"));
        } finally {
            SessionContextHolder.clear();
        }

        // 1. typed 工具被执行（内核 invokeTool 的 typedInvoker 路径）
        assertEquals(List.of("hi"), WebZQAgentSmokeTest.TYPED_CALLS);

        // 2. 请求形态与内核一致：声明了原生 tools
        assertEquals(2, provider.requests.size(), "内核一轮：工具调用 + 收尾，共两次请求");
        assertFalse(provider.requests.get(0).getTools().isEmpty(), "内核模式必须向模型声明 tools");

        // 3. 第二次请求的最后一条是 role=tool（内核循环语义，而非 ReAct 的 Observation 文本）
        List<LlmMessage> second = provider.requests.get(1).getMessages();
        LlmMessage last = second.get(second.size() - 1);
        assertTrue(last.isTool(), "工具结果应以 role=tool 回灌");
        assertEquals("typed:hi", last.getText(), "tool 消息内容应等于工具返回值");

        // 4. 会话消息表就是内核循环读写的上下文（宿主 getMessageParams 能看到完整往返）
        List<LlmMessage> mine = agent.getMessageParams("kernel-shape");
        assertEquals(4, mine.size(), "user / assistant(toolCalls) / tool / assistant");
        assertEquals("做个冒烟", mine.get(0).getText());
        assertEquals("完成", mine.get(3).getText());
    }

    @Test
    public void concurrentSessionsAreIsolatedInKernelMode() throws Exception {
        EchoProvider provider = new EchoProvider(false);
        // 多会话共享同一个 agent（与 Spring 单例一致）
        WebZQAgent shared = new WebZQAgent(provider, "fake-model",
                List.of(EchoProvider.SLOW_TOOL), false);

        ExecutorService pool = Executors.newFixedThreadPool(SESSIONS.size());
        try {
            List<Future<String>> futures = new ArrayList<>();
            for (String session : SESSIONS) {
                futures.add(pool.submit(() -> {
                    SessionContextHolder.set(session);
                    try {
                        return shared.runTask(session);
                    } finally {
                        SessionContextHolder.clear();
                    }
                }));
            }
            for (int i = 0; i < SESSIONS.size(); i++) {
                assertEquals("done " + SESSIONS.get(i), futures.get(i).get(10, TimeUnit.SECONDS),
                        "每个会话拿到的必须是自己的回复");
            }
        } finally {
            pool.shutdownNow();
        }

        // 1. 每个会话的消息表里只有自己的内容
        for (String session : SESSIONS) {
            List<LlmMessage> mine = shared.getMessageParams(session);
            assertEquals(4, mine.size(), "会话 " + session + " 的消息数");
            for (LlmMessage message : mine) {
                assertTrue(EchoProvider.contentOf(message).contains(session),
                        "会话 " + session + " 的消息表里混入了别的内容: " + EchoProvider.contentOf(message));
            }
        }

        // 2. 每次请求看到的上下文只属于发起它的那个会话
        assertEquals(SESSIONS.size() * 2, provider.requests.size());
        for (LlmRequest request : provider.requests) {
            String owner = EchoProvider.tagOf(request.getMessages());
            assertFalse(owner.isEmpty(), "请求上下文缺少发起会话的 user 消息");
            for (LlmMessage message : request.getMessages()) {
                assertTrue(EchoProvider.contentOf(message).contains(owner),
                        "发给会话 " + owner + " 的请求里出现了别的会话内容: " + EchoProvider.contentOf(message));
            }
        }

        // 3. 慢工具恰好被每个会话各执行一次
        assertEquals(SESSIONS.size(), EchoProvider.SEEN_TAGS.size());
        for (String tag : EchoProvider.SEEN_TAGS) {
            assertTrue(SESSIONS.contains(tag), "工具入参串了会话: " + tag);
        }
    }
}
