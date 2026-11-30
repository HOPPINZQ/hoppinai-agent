package com.hoppinzq.agent.service;

import org.junit.jupiter.api.Test;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.*;

/**
 * 工具调用标记的编解码：chat_message 里 assistant 消息内联工具调用的格式。
 * SSE 流式路径写、runTask 落库写、恢复上下文读——三处共用，格式不能有任何歧义。
 *
 * @author hoppinzq
 */
public class ChatToolMarkerTest {

    private static Map<String, Object> toolCall(String id, String name, String status, Object input, Object result) {
        Map<String, Object> toolCall = new LinkedHashMap<>();
        toolCall.put("type", "tool_call");
        toolCall.put("tool_id", id);
        toolCall.put("tool_name", name);
        toolCall.put("status", status);
        toolCall.put("tool_input", input);
        toolCall.put("tool_result", result);
        return toolCall;
    }

    @Test
    public void encodeThenSplitRoundTrip() {
        Map<String, Object> call = toolCall("c1", "wyy_send_text", "success",
                Map.of("uid", 101, "msg", "在的"), "已向 uid=101 发送私信：在的");

        String content = "我来回复一下" + ChatToolMarker.encode(call) + "搞定了";
        List<Object> parts = ChatToolMarker.split(content);

        assertEquals(3, parts.size());
        assertEquals("我来回复一下\n", parts.get(0), "标记前的换行属于前面的文本片段");
        assertEquals("\n搞定了", parts.get(2));
        @SuppressWarnings("unchecked")
        Map<String, Object> marker = (Map<String, Object>) parts.get(1);
        assertEquals("c1", marker.get("tool_id"));
        assertEquals("wyy_send_text", marker.get("tool_name"));
        assertEquals("success", marker.get("status"));
        assertEquals(101, ((Number) ((Map<?, ?>) marker.get("tool_input")).get("uid")).intValue());
        assertEquals("已向 uid=101 发送私信：在的", marker.get("tool_result"));
    }

    @Test
    public void commentCloseInsideToolResultMustNotBreakTheMarker() {
        // 工具结果里出现 "-->"：若原样写入，HTML 注释会在这里提前闭合，后面的 JSON 变成正文
        String result = "修复步骤：a --> b --> c";
        String content = "看这个" + ChatToolMarker.encode(toolCall("c1", "bash", "success", "{}", result));

        List<Object> parts = ChatToolMarker.split(content);
        // 「一段文本 + 一个标记 + 标记后的换行」：如果 --> 把标记提前闭合了，这里会多出正文片段且解析不出标记
        assertEquals(3, parts.size());
        @SuppressWarnings("unchecked")
        Map<String, Object> marker = (Map<String, Object>) parts.get(1);
        assertEquals(result, marker.get("tool_result"), "结果原文应完整还原");
    }

    @Test
    public void malformedMarkerStaysAsPlainText() {
        // 没闭合的标记：整个留在文本里
        String unclosed = "正文 <!--TOOL:{\"tool_name\":\"x\"} 后面还有字";
        assertEquals(List.of(unclosed), ChatToolMarker.split(unclosed));

        // 不是 JSON 的标记：一个字都不丢，只是被拆成两段文本，不产生标记
        String notJson = "前面 <!--TOOL:这不是JSON--> 后面";
        List<Object> parts = ChatToolMarker.split(notJson);
        assertEquals(notJson, String.join("", parts.stream().map(String.class::cast).toList()));
        assertTrue(parts.stream().noneMatch(Map.class::isInstance));
    }

    @Test
    public void textWithoutMarkersIsUntouched() {
        assertEquals(List.of("就是一段普通回复"), ChatToolMarker.split("就是一段普通回复"));
        assertTrue(ChatToolMarker.split("").isEmpty());
    }
}
