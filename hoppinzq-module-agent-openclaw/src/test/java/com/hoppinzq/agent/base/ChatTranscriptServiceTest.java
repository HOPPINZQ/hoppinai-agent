package com.hoppinzq.agent.base;

import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.service.ChatTranscriptService;
import com.hoppinzq.agent.service.ChatToolMarker;
import com.hoppinzq.agent.entity.ChatMessage;
import org.junit.jupiter.api.Test;

import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

/**
 * agent 对话落库与恢复的转换逻辑（纯函数，不依赖数据库）：
 * 一轮 {@code runTask} <-> chat_message 两行（user + 内联工具标记的 assistant）。
 * 「落库时写的格式」与「恢复时读的格式」必须互为逆运算，这组测试钉住这一点。
 *
 * @author hoppinzq
 */
public class ChatTranscriptServiceTest {

    private static ChatMessage row(String role, String content) {
        ChatMessage row = new ChatMessage();
        row.setRole(role);
        row.setContent(content);
        return row;
    }

    @Test
    public void turnWithToolCallsFormatsToMarkerInline() {
        TurnRecord turn = new TurnRecord("帮我看看私信");
        turn.onResponse(LlmMessage.assistant(null,
                List.of(new LlmMessage.ToolCall("c1", "wyy_im_pending", "{}"))), 10, 5);
        assertTrue(turn.items.get(0) instanceof TurnRecord.ToolCallRecord);
        ((TurnRecord.ToolCallRecord) turn.items.get(0)).result = "没有需要回复的私信";
        turn.onResponse(LlmMessage.assistant("本轮无需回复", null), 20, 8);
        turn.result = "本轮无需回复";

        String assistant = ChatTranscriptService.formatAssistant(turn);
        // 文本、标记、文本按发生顺序内联
        assertTrue(assistant.contains("本轮无需回复"), "两段模型文本都应在正文里");
        assertTrue(assistant.contains("\"tool_name\":\"wyy_im_pending\""), "工具调用以内联标记记录");
        assertTrue(assistant.contains("\"tool_result\":\"没有需要回复的私信\""));
        assertFalse(assistant.startsWith("\n"), "不应以空行开头");

        // 恢复方向：assistant 行 + 前面的 user 行 -> 完整的 LLM 往返。
        // 一行 assistant 还原为「一条 assistant（全部正文 + 唯一调用）+ 该调用的结果」——
        // 与原对话的「assistant / tool / assistant」三条在协议上都合法、语义等价。
        List<LlmMessage> restored = ChatTranscriptService.restoreMessages(List.of(
                row("user", "帮我看看私信"),
                row("assistant", assistant)));
        assertEquals(3, restored.size(), "user / assistant(正文+toolCalls) / tool");
        assertEquals("帮我看看私信", restored.get(0).getText());
        assertEquals(1, restored.get(1).getToolCalls().size());
        assertEquals("wyy_im_pending", restored.get(1).getToolCalls().get(0).getName());
        assertTrue(restored.get(1).getText().contains("本轮无需回复"), "两段模型文本都在正文里");
        assertTrue(restored.get(2).isTool());
        assertEquals("没有需要回复的私信", restored.get(2).getText());
    }

    @Test
    public void plainTextTurnRoundTrips() {
        TurnRecord turn = new TurnRecord("你好");
        turn.onResponse(LlmMessage.assistant("你好，有什么可以帮你？", null), 5, 5);
        turn.result = "你好，有什么可以帮你？";

        String assistant = ChatTranscriptService.formatAssistant(turn);
        assertFalse(assistant.contains("TOOL"), "没有工具调用就不应有标记");
        List<LlmMessage> restored = ChatTranscriptService.restoreMessages(List.of(
                row("user", "你好"), row("assistant", assistant)));
        assertEquals(2, restored.size());
        assertEquals("你好，有什么可以帮你？", restored.get(1).getText());
    }

    @Test
    public void sseStyleMultipleCallsInOneRowAreRestored() {
        // SSE 流式路径的一行 assistant 里可能有两步调用（calling 标记不带结果，success 标记带）；
        // 按 id 去重，取每个 id 最后一次出现的非空结果
        Map<String, Object> calling = new java.util.LinkedHashMap<>();
        calling.put("type", "tool_call");
        calling.put("tool_id", "t1");
        calling.put("tool_name", "wyy_send_text");
        calling.put("status", "calling");
        calling.put("tool_input", Map.of("uid", 7, "msg", "hi"));
        Map<String, Object> success = new java.util.LinkedHashMap<>(calling);
        success.put("status", "success");
        success.put("tool_result", "已向 uid=7 发送私信：hi");

        String content = ChatToolMarker.encode(calling) + ChatToolMarker.encode(success) + "回复好了";
        List<LlmMessage> restored = ChatTranscriptService.restoreMessages(List.of(row("assistant", content)));

        // assistant(2 个 toolCalls？不——同一 id 去重后 1 个) + 1 条 tool 结果
        assertEquals(2, restored.size(), "assistant + tool");
        assertEquals(1, restored.get(0).getToolCalls().size(), "同一调用的 calling/success 按 id 去重");
        assertEquals("已向 uid=7 发送私信：hi", restored.get(1).getText());
        assertTrue(restored.get(0).getText().contains("回复好了"), "正文不丢");
    }

    @Test
    public void reActCallsRestoreAsObservationText() {
        // ReAct 的动作在上下文里是 Observation 文本（user），不是 role=tool——恢复时要还原成原来的形态
        Map<String, Object> call = new java.util.LinkedHashMap<>();
        call.put("type", "tool_call");
        call.put("tool_id", "react_1700000000000_1");
        call.put("tool_name", "wyy_send_text");
        call.put("status", "success");
        call.put("tool_input", Map.of("uid", 9));
        call.put("tool_result", "已向 uid=9 发送私信：好");
        String content = "<thought>回复</thought>\n<action>wyy_send_text</action>\n" + ChatToolMarker.encode(call);

        List<LlmMessage> restored = ChatTranscriptService.restoreMessages(List.of(row("assistant", content)));
        assertEquals(2, restored.size());
        assertTrue(restored.get(1).isUser(), "ReAct 动作还原为 user 消息");
        assertTrue(restored.get(1).getText().startsWith("Observation: "));
    }

    @Test
    public void interruptedCallGetsPlaceholderResult() {
        // 落了 calling 标记但那一轮被打断（没有 success）：恢复时补占位结果，保证消息序列对协议合法
        Map<String, Object> calling = new java.util.LinkedHashMap<>();
        calling.put("type", "tool_call");
        calling.put("tool_id", "c9");
        calling.put("tool_name", "wyy_search_song");
        calling.put("status", "calling");
        calling.put("tool_input", Map.of("keywords", "晴天"));
        String content = ChatToolMarker.encode(calling);

        List<LlmMessage> restored = ChatTranscriptService.restoreMessages(List.of(row("assistant", content)));
        assertEquals(2, restored.size());
        assertTrue(restored.get(1).getText().contains("缺失"), "应提示结果缺失而不是静默丢掉");
    }

    @Test
    public void emptyAndForeignRowsAreSkipped() {
        assertTrue(ChatTranscriptService.restoreMessages(List.of()).isEmpty());
        assertTrue(ChatTranscriptService.restoreMessages(List.of(
                row("assistant", "  "), row("tool", "x"), row("user", "  "))).isEmpty(),
                "空行与无法安全归位的外部行都跳过");
    }
}
