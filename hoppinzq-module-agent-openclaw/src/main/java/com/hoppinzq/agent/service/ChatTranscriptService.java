package com.hoppinzq.agent.service;

import com.alibaba.fastjson.JSON;
import com.hoppinzq.agent.base.TurnRecord;
import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.entity.ChatMessage;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * agent 对话落库与恢复。
 *
 * <p>两个方向：
 * <ul>
 *   <li><b>落库</b> {@link #saveTurn}：把一轮 {@code runTask} 写成两行——user 行是任务 prompt，
 *       assistant 行是「文本 + 内联工具调用标记」（见 {@link ChatToolMarker}），与 SSE 流式路径写出来的
 *       assistant 消息同一种格式。网页对话（/agent/runTask）和网易云私信的每一轮自动回复（会话 wyy-im）都走这里。</li>
 *   <li><b>恢复</b> {@link #restore}：进程重启后内存里的会话上下文是空的；某个会话第一次被触及时，
 *       从 chat_message 把历史消息读回来重建成 LLM 上下文，对话就能接着聊。</li>
 * </ul>
 *
 * @author hoppinzq
 */
@Slf4j
@Service
public class ChatTranscriptService {

    private static final String ROLE_USER = "user";
    private static final String ROLE_ASSISTANT = "assistant";

    /** 恢复时 SSE 路径给 ReAct 动作编的 id 前缀：这类「工具调用」在上下文里其实是 Observation 文本 */
    private static final String REACT_TOOL_ID_PREFIX = "react_";

    private final ChatSessionService chatSessionService;
    private final ChatMessageService chatMessageService;

    public ChatTranscriptService(ChatSessionService chatSessionService, ChatMessageService chatMessageService) {
        this.chatSessionService = chatSessionService;
        this.chatMessageService = chatMessageService;
    }

    /**
     * 把一轮 runTask 落库。
     * <p>synchronized：「取下一个序号」和「写入」是两条语句，同一时刻可能有多个会话同时落库，
     * 串行化这两步，避免并发下写出重复的 message_order。
     */
    public synchronized void saveTurn(String sessionId, TurnRecord turn) {
        chatSessionService.createSession(sessionId, "新会话");
        int order = chatMessageService.getNextMessageOrder(sessionId);
        chatMessageService.saveMessage(sessionId, ROLE_USER, turn.prompt, order);
        String assistant = formatAssistant(turn);
        if (!assistant.isBlank()) {
            chatMessageService.saveMessage(sessionId, ROLE_ASSISTANT, assistant, order + 1, turn.totalTokens());
        }
        chatSessionService.updateSessionTime(sessionId);
    }

    /** 从库里的会话消息恢复 LLM 上下文（按 message_order 升序） */
    public List<LlmMessage> restore(String sessionId) {
        return restoreMessages(chatMessageService.listMessages(sessionId));
    }

    // ============================== 落库方向 ==============================

    /** 一轮往返 -> assistant 行正文：模型文本与工具调用标记按发生顺序内联 */
    public static String formatAssistant(TurnRecord turn) {
        StringBuilder sb = new StringBuilder();
        for (Object item : turn.items) {
            if (item instanceof String text) {
                if (!text.isBlank()) {
                    sb.append(text.strip()).append('\n');
                }
            } else if (item instanceof TurnRecord.ToolCallRecord call) {
                sb.append(ChatToolMarker.encode(toolCallMap(call)));
            }
        }
        return sb.toString().strip();
    }

    private static Map<String, Object> toolCallMap(TurnRecord.ToolCallRecord call) {
        Map<String, Object> toolCall = new LinkedHashMap<>();
        toolCall.put("type", "tool_call");
        toolCall.put("tool_id", call.id);
        toolCall.put("tool_name", call.name);
        toolCall.put("status", statusOf(call.result));
        toolCall.put("tool_input", parseInput(call.argumentsJson));
        toolCall.put("tool_result", call.result);
        return toolCall;
    }

    private static String statusOf(String result) {
        if (result == null) {
            return "calling";
        }
        for (String errorPrefix : new String[]{"错误", "Error", "执行异常", "未知的工具"}) {
            if (result.startsWith(errorPrefix)) {
                return "error";
            }
        }
        return "success";
    }

    /** 入参尽量解析成对象（与 SSE 路径一致：前端拿到结构化的 tool_input）；解析不了就保留原文 */
    private static Object parseInput(String argumentsJson) {
        if (argumentsJson == null || argumentsJson.isBlank()) {
            return null;
        }
        try {
            return JSON.parse(argumentsJson);
        } catch (Exception e) {
            return argumentsJson;
        }
    }

    // ============================== 恢复方向 ==============================

    /**
     * 库里的行 -> LLM 上下文。
     * <ul>
     *   <li>user 行 -> user 消息；</li>
     *   <li>assistant 行 -> 一条 assistant 消息（全部正文 + 全部唯一工具调用），随后按调用顺序各跟一条
     *       结果消息。SSE 的一行里可能含多步调用（且同一调用有 calling/success 两条标记，按 id 去重、
     *       结果取最后一次非空）。「正文 + 调用」同在一条 assistant 里对 OpenAI / Anthropic 两种协议
     *       都合法，语义与原对话等价（模型看到自己说过什么、调了什么、结果是什么）。</li>
     *   <li>标记 id 以 {@code react_} 开头的是 ReAct 文本协议的动作，它在上下文里是 Observation 文本
     *       （user 消息）而不是 role=tool 消息，恢复时还原成原形态。</li>
     * </ul>
     * 只有标记、没有结果的调用（那一轮被中断）补一条占位结果，保证序列对协议仍然合法。
     */
    public static List<LlmMessage> restoreMessages(List<ChatMessage> rows) {
        List<LlmMessage> messages = new ArrayList<>();
        for (ChatMessage row : rows) {
            String content = row.getContent();
            if (content == null || content.isBlank()) {
                continue;
            }
            if (ROLE_USER.equals(row.getRole())) {
                messages.add(LlmMessage.user(content));
            } else if (ROLE_ASSISTANT.equals(row.getRole())) {
                appendAssistant(messages, content);
            }
            // 其它角色（如外部手工写入的 tool 行）没有 toolCallId 可依据，无法安全地放回序列，跳过
        }
        return messages;
    }

    private static void appendAssistant(List<LlmMessage> out, String content) {
        StringBuilder text = new StringBuilder();
        // 同一个调用在 SSE 里会有 calling / success 两条标记，按 id 去重，结果取最后一次非空
        Map<String, LlmMessage.ToolCall> calls = new LinkedHashMap<>();
        Map<String, String> results = new HashMap<>();
        for (Object part : ChatToolMarker.split(content)) {
            if (part instanceof String s) {
                text.append(s);
                continue;
            }
            Map<String, Object> marker = castMarker(part);
            String id = string(marker.get("tool_id"));
            if (id == null) {
                id = "restored_" + calls.size();
            }
            calls.putIfAbsent(id, LlmMessage.ToolCall.builder()
                    .id(id)
                    .name(string(marker.getOrDefault("tool_name", "unknown")))
                    .argumentsJson(arguments(marker.get("tool_input")))
                    .build());
            if (marker.containsKey("tool_result") && marker.get("tool_result") != null) {
                results.put(id, render(marker.get("tool_result")));
            }
        }

        List<LlmMessage.ToolCall> toolCalls = new ArrayList<>(calls.values());
        String body = text.toString().strip();
        if (body.isEmpty() && toolCalls.isEmpty()) {
            return;
        }
        out.add(LlmMessage.assistant(body, toolCalls));
        for (LlmMessage.ToolCall call : toolCalls) {
            String result = results.getOrDefault(call.getId(), "[工具结果缺失：这一轮被中断]");
            if (call.getId().startsWith(REACT_TOOL_ID_PREFIX)) {
                out.add(LlmMessage.user("Observation: " + result));
            } else {
                out.add(LlmMessage.tool(call.getId(), result));
            }
        }
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> castMarker(Object part) {
        return (Map<String, Object>) part;
    }

    private static String string(Object value) {
        return value == null ? null : String.valueOf(value);
    }

    /** tool_input 是对象时还原成 JSON 文本（ToolCall.argumentsJson 的形态），不是对象就按原文 */
    private static String arguments(Object toolInput) {
        if (toolInput == null) {
            return "{}";
        }
        return toolInput instanceof String s ? s : JSON.toJSONString(toolInput);
    }

    /** tool_result 是对象时序列化成文本（内核回灌给模型的也是文本） */
    private static String render(Object toolResult) {
        return toolResult instanceof String s ? s : JSON.toJSONString(toolResult);
    }
}
