package com.hoppinzq.agent;

import com.hoppinzq.agent.base.WebZQAgent;
import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.client.LlmRequest;
import com.hoppinzq.agent.constant.AIConstants;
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
 * ReAct 模式（openclaw 默认，{@code REACT_ENABLE=true}）下 WebZQAgent 的两条硬约束。
 *
 * <p>回归背景：WebZQAgent 改为继承内核 ZQAgent 后，ReAct 循环曾借道内核的 chatMessage 发请求，
 * 带来两个缺陷——按序号返回脚本的 FakeLlmProvider 抓不到，这里用断言请求形态的方式钉死：
 * <ol>
 *   <li><b>请求形态</b>：内核 chatMessage 恒带原生 {@code tools}，而 ReAct 靠模型输出
 *       {@code <action>/<action_input>} 文本调工具。两种协议同时声明，模型会直接返回 tool_calls
 *       而不出 Action 文本，ReAct 循环拿不到任何动作。ReAct 请求必须不声明 tools、带 temperature。</li>
 *   <li><b>多会话隔离</b>：Web 的多个会话共享同一个 WebZQAgent。内核字段 {@code messageParams}
 *       只有一份，ReAct 循环若把会话列表绑到这个共享字段上，并发请求会互相串上下文。
 *       ReAct 循环必须只操作会话自己的消息列表。</li>
 * </ol>
 *
 * @author hoppinzq
 */
public class WebZQAgentReActTest {

    private static final List<String> SESSIONS = List.of("alpha", "beta", "gamma", "delta");

    @BeforeEach
    public void reset() {
        EchoProvider.SEEN_TAGS.clear();
    }

    @Test
    public void reActRequestMustNotAdvertiseNativeTools() {
        EchoProvider provider = new EchoProvider(true);
        WebZQAgent agent = new WebZQAgent(provider, "fake-model", List.of(EchoProvider.SLOW_TOOL));
        agent.setSystemPrompt("sys");

        SessionContextHolder.set("react-shape");
        try {
            assertEquals("done react-shape", agent.runTask("react-shape"));
        } finally {
            SessionContextHolder.clear();
        }

        assertEquals(2, provider.requests.size(), "ReAct 一轮：发起动作 + 收尾，共两次请求");
        for (LlmRequest request : provider.requests) {
            assertTrue(request.getTools() == null || request.getTools().isEmpty(),
                    "ReAct 文本协议下不能向模型声明原生 tools");
            assertEquals(AIConstants.TEMPERATURE, request.getTemperature(), 1e-9,
                    "ReAct 请求沿用 Web 版自己的 temperature");
            assertEquals("sys", request.getSystemPrompt(), "ReAct 请求使用宿主的系统提示词");
        }
    }

    @Test
    public void concurrentSessionsMustNotShareContext() throws Exception {
        EchoProvider provider = new EchoProvider(true);
        // 多会话共享同一个 agent（与 Spring 单例一致）
        WebZQAgent shared = new WebZQAgent(provider, "fake-model", List.of(EchoProvider.SLOW_TOOL));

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
            assertEquals(4, mine.size(), "user / assistant(Action) / user(Observation) / assistant");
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

        // 3. 慢工具恰好被每个会话各执行一次，标签与所属会话一致
        assertEquals(SESSIONS.size(), EchoProvider.SEEN_TAGS.size());
        for (String tag : EchoProvider.SEEN_TAGS) {
            assertTrue(SESSIONS.contains(tag), "工具入参串了会话: " + tag);
        }
    }
}
