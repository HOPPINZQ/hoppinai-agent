package com.hoppinzq.agent;

import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.client.LlmProvider;
import com.hoppinzq.agent.client.LlmRequest;
import com.hoppinzq.agent.client.LlmResponse;
import com.hoppinzq.agent.session.TokenUsage;
import com.hoppinzq.agent.tool.ToolDefinition;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * 按「上下文内容」应答的假 Provider（区别于按序号返回脚本的 {@link FakeLlmProvider}）：
 * 上下文里还没有工具结果就发起一次 {@code slow_echo}，有了就回 {@code done <会话标签>}。
 * <p>会话标签取上下文第一条 user 消息的文本——因此只要请求上下文串了会话，
 * 标签、工具入参、最终回复都会跟着变，断言立刻能发现。
 *
 * <p>发起动作的形式由构造参数决定：ReAct 模式回 {@code <thought>/<action>/<action_input>} 文本，
 * 内核模式回原生 tool_calls——与对应循环期望的模型行为一致。
 *
 * @author hoppinzq
 */
public final class EchoProvider implements LlmProvider {

    /** 慢工具收到的标签（按执行顺序） */
    public static final List<String> SEEN_TAGS = new CopyOnWriteArrayList<>();

    /** 慢工具入参 */
    public static class SlowInput {
        public String tag;
    }

    /** 冒烟用慢工具：执行 150ms 把并发交错放大，返回收到的标签 */
    public static final ToolDefinition SLOW_TOOL = new ToolDefinition(
            "slow_echo",
            "冒烟测试用慢工具",
            ToolDefinition.createInputSchema(
                    Map.of("tag", ToolDefinition.createProperty("string", "会话标签")),
                    List.of("tag")),
            SlowInput.class,
            (SlowInput in) -> {
                Thread.sleep(150);
                SEEN_TAGS.add(in.tag);
                return "ok " + in.tag;
            });

    /** 每次收到的请求快照（messages 为拷贝，反映调用时刻模型看到的上下文） */
    public final List<LlmRequest> requests = new CopyOnWriteArrayList<>();

    /** true = 以 ReAct 文本发起动作；false = 以原生 tool_calls 发起 */
    private final boolean reActText;

    private final AtomicInteger calls = new AtomicInteger();

    public EchoProvider(boolean reActText) {
        this.reActText = reActText;
    }

    /** 一次纯文本回复（finishReason=STOP） */
    private static LlmResponse text(String text) {
        return LlmResponse.builder()
                .message(LlmMessage.assistant(text, null))
                .finishReason(LlmResponse.FinishReason.STOP)
                .usage(TokenUsage.builder().inputTokens(1L).outputTokens(1L).build())
                .build();
    }

    @Override
    public LlmResponse complete(LlmRequest request) {
        List<LlmMessage> messages = new ArrayList<>(request.getMessages());
        requests.add(LlmRequest.builder()
                .model(request.getModel())
                .systemPrompt(request.getSystemPrompt())
                .messages(messages)
                .tools(request.getTools())
                .maxTokens(request.getMaxTokens())
                .temperature(request.getTemperature())
                .thinking(request.isThinking())
                .thinkingBudgetTokens(request.getThinkingBudgetTokens())
                .build());

        String tag = tagOf(messages);
        if (hasToolResult(messages)) {
            return text("done " + tag);
        }
        if (reActText) {
            return text("<thought>需要调用工具</thought>\n<action>slow_echo</action>\n<action_input>{\"tag\":\"" + tag + "\"}</action_input>");
        }
        return LlmResponse.builder()
                .message(LlmMessage.assistant(null, List.of(new LlmMessage.ToolCall(
                        "call-" + calls.incrementAndGet(), "slow_echo", "{\"tag\":\"" + tag + "\"}"))))
                .finishReason(LlmResponse.FinishReason.TOOL_CALLS)
                .usage(TokenUsage.builder().inputTokens(1L).outputTokens(1L).build())
                .build();
    }

    /** 上下文第一条 user 消息的文本（即会话标签） */
    public static String tagOf(List<LlmMessage> messages) {
        return messages.stream().filter(LlmMessage::isUser).findFirst()
                .map(LlmMessage::getText).orElse("");
    }

    /** 是否已有工具结果：内核循环是 role=tool 消息，ReAct 循环是 Observation 文本 */
    public static boolean hasToolResult(List<LlmMessage> messages) {
        return messages.stream().anyMatch(m -> m.isTool()
                || (m.getText() != null && m.getText().startsWith("Observation:")));
    }

    /** 一条消息的可读内容（assistant 工具调用消息的 text 为 null，退回 toolCalls 的字符串形式） */
    public static String contentOf(LlmMessage message) {
        return message.getText() == null ? String.valueOf(message.getToolCalls()) : message.getText();
    }
}
