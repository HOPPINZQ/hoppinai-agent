package com.hoppinzq.agent.base;

import com.hoppinzq.agent.client.LlmMessage;

import java.util.ArrayList;
import java.util.List;

/**
 * 一轮 runTask 的往返记录：任务 prompt、模型的每次回复（文本 + 工具调用）、每个工具的执行结果、
 * 最终回复、token 合计。
 *
 * <p>交互式对话（SSE）由 controller 边流式边落库；程序化驱动的 {@code runTask}（含网易云私信的
 * 每一轮自动回复）以前不留任何痕迹。WebZQAgent 在两种循环（内核 / ReAct）里统一记下这份记录，
 * 一轮结束后交给宿主的回调落库——于是「agent 对话消息」与「IM 轮次的对话记录」有了同一份数据源。
 *
 * <p>记录按发生顺序排列，元素二选一：
 * <ul>
 *   <li>{@link String} —— 模型回复的文本；</li>
 *   <li>{@link ToolCallRecord} —— 一次工具调用（紧跟在发起它的那段文本之后）。</li>
 * </ul>
 *
 * @author hoppinzq
 */
public final class TurnRecord {

    /** 一次工具调用：入参来自模型，结果来自执行 */
    public static final class ToolCallRecord {
        public final String id;
        public final String name;
        public final String argumentsJson;
        /** 工具返回文本；null = 没拿到结果（循环在执行前就被迭代闸/异常打断） */
        public String result;

        ToolCallRecord(String id, String name, String argumentsJson) {
            this.id = id;
            this.name = name;
            this.argumentsJson = argumentsJson;
        }
    }

    /** 任务 prompt（这一轮的 user 消息） */
    public final String prompt;

    /** 按发生顺序：String = 模型回复文本；ToolCallRecord = 一次工具调用 */
    public final List<Object> items = new ArrayList<>();

    /** runTask 的最终返回值（异常被打断时为 "Error: ..."） */
    public String result;

    private long inputTokens;
    private long outputTokens;
    private int llmCalls;

    public TurnRecord(String prompt) {
        this.prompt = prompt;
    }

    /** 记录一次模型回复：文本 + 原生工具调用（ReAct 文本协议没有原生调用，由循环解析后再 {@link #addCall}） */
    void onResponse(LlmMessage message, long inTokens, long outTokens) {
        llmCalls++;
        inputTokens += Math.max(0, inTokens);
        outputTokens += Math.max(0, outTokens);
        if (message == null) {
            return;
        }
        if (message.getText() != null && !message.getText().isBlank()) {
            items.add(message.getText());
        }
        if (message.getToolCalls() != null) {
            for (LlmMessage.ToolCall call : message.getToolCalls()) {
                items.add(new ToolCallRecord(call.getId(), call.getName(), call.getArgumentsJson()));
            }
        }
    }

    /** ReAct 循环解析出 Action 后登记一次工具调用 */
    ToolCallRecord addCall(String id, String name, String argumentsJson) {
        ToolCallRecord call = new ToolCallRecord(id, name, argumentsJson);
        items.add(call);
        return call;
    }

    /**
     * 按工具名给「最早一个还没有结果」的调用补上结果。
     * <p>内核循环的工具执行没有可覆写的入口，结果只能从内核的 afterToolCall 钩子拿回，
     * 而钩子只给工具名、不给调用 id——内核按调用顺序逐个执行并回调，所以按名顺序匹配是准确的。
     *
     * @return 是否找到了对应的调用
     */
    boolean recordResult(String toolName, String result) {
        for (Object item : items) {
            if (item instanceof ToolCallRecord call && call.result == null && call.name.equals(toolName)) {
                call.result = result;
                return true;
            }
        }
        return false;
    }

    /** 这一轮消耗的总 token（输入 + 输出） */
    public long totalTokens() {
        return inputTokens + outputTokens;
    }

    /** 这一轮发起的 LLM 调用次数 */
    public int llmCalls() {
        return llmCalls;
    }
}
