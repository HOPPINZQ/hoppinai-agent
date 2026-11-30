package com.hoppinzq.agent;

import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.client.LlmProvider;
import com.hoppinzq.agent.client.LlmRequest;
import com.hoppinzq.agent.client.LlmResponse;
import com.hoppinzq.agent.session.TokenUsage;

import java.util.ArrayList;
import java.util.List;

/**
 * 冒烟测试用假 LLM Provider：按脚本依次返回响应，并记录每次收到的请求。
 * <p>不发起任何网络调用，用于验证内核工具循环（ZQAgent.runTask）的编排逻辑。
 *
 * @author hoppinzq
 */
public class FakeLlmProvider implements LlmProvider {

    /** 响应脚本：第 N 次 complete() 返回第 N 个响应 */
    private final List<LlmResponse> script;
    /** 每次收到的请求（按调用顺序） */
    public final List<LlmRequest> requests = new ArrayList<>();

    public FakeLlmProvider(LlmResponse... responses) {
        this.script = List.of(responses);
    }

    @Override
    public LlmResponse complete(LlmRequest request) {
        // 快照 messages：LlmRequest.messages 是 agent.messageParams 的活引用，
        // runTask 主循环在请求返回后还会继续追加（最终 assistant 回复）；
        // 快照保留下的是「调用时刻」模型真实看到的上下文，供断言使用。
        requests.add(LlmRequest.builder()
                .model(request.getModel())
                .systemPrompt(request.getSystemPrompt())
                .messages(new ArrayList<>(request.getMessages()))
                .tools(request.getTools())
                .maxTokens(request.getMaxTokens())
                .temperature(request.getTemperature())
                .thinking(request.isThinking())
                .thinkingBudgetTokens(request.getThinkingBudgetTokens())
                .build());
        return script.get(requests.size() - 1);
    }

    /** 便捷构造：纯文本回复（无工具调用，finishReason=STOP） */
    public static LlmResponse assistantText(String text) {
        return LlmResponse.builder()
                .message(LlmMessage.assistant(text, null))
                .finishReason(LlmResponse.FinishReason.STOP)
                .usage(TokenUsage.builder().inputTokens(1L).outputTokens(1L).build())
                .build();
    }

    /** 便捷构造：工具调用回复（finishReason=TOOL_CALLS） */
    public static LlmResponse toolUse(LlmMessage.ToolCall... calls) {
        return LlmResponse.builder()
                .message(LlmMessage.assistant(null, List.of(calls)))
                .finishReason(LlmResponse.FinishReason.TOOL_CALLS)
                .usage(TokenUsage.builder().inputTokens(1L).outputTokens(1L).build())
                .build();
    }
}
