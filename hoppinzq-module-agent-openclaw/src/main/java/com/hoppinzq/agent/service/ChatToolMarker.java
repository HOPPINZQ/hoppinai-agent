package com.hoppinzq.agent.service;

import com.alibaba.fastjson.JSON;
import com.fasterxml.jackson.core.type.TypeReference;
import com.hoppinzq.agent.constant.AIConstants;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * assistant 消息里的工具调用标记：{@code <!--TOOL:{json}-->}。
 *
 * <p>chat_message 一行只存「一条 assistant 消息」的正文，而 agent 的一轮回复里可能夹着多次工具调用。
 * 约定把每次调用以 HTML 注释的形式内联进正文（前端据此渲染工具卡片），字段：
 * {@code type / tool_id / tool_name / status / tool_input / tool_result}。
 * SSE 流式路径、runTask 落库路径都经这里编码；恢复会话上下文时也经这里拆回来——格式的唯一定义处。
 *
 * @author hoppinzq
 */
public final class ChatToolMarker {

    static final String PREFIX = "<!--TOOL:";
    static final String SUFFIX = "-->";

    private static final TypeReference<Map<String, Object>> MAP = new TypeReference<>() {
    };

    private ChatToolMarker() {
    }

    /**
     * 把一次工具调用编码成一行标记。
     *
     * <p>JSON 里的字符串值若恰好含 {@code -->}，会提前闭合注释、破坏标记。JSON 的结构字符里没有连字符和
     * 尖括号，所以这种序列只可能出现在字符串值内部——替换成等价的 JSON 转义（反斜杠 u 0 0 3 e 即 "&gt;"）即可，
     * 前端 JSON.parse 后拿到的仍是原文。
     */
    public static String encode(Map<String, Object> toolCall) {
        String json = JSON.toJSONString(toolCall).replace(SUFFIX, "--" + (char) 92 + "u003e");
        return "\n" + PREFIX + json + SUFFIX + "\n";
    }

    /**
     * 把一条 assistant 内容拆成交替出现的「文本」与「标记」。
     *
     * @return 元素为 {@link String}（正文片段）或 {@code Map<String,Object>}（解析后的标记）；
     *         没闭合 / 解析不了的标记原样留在文本里
     */
    public static List<Object> split(String content) {
        List<Object> parts = new ArrayList<>();
        int index = 0;
        while (true) {
            int start = content.indexOf(PREFIX, index);
            if (start < 0) {
                break;
            }
            int end = content.indexOf(SUFFIX, start + PREFIX.length());
            if (end < 0) {
                break;
            }
            Map<String, Object> marker = parse(content.substring(start + PREFIX.length(), end));
            if (marker == null) {
                // 不是合法的标记 JSON：跳过这个前缀，当作普通文本继续往后找
                parts.add(content.substring(index, start + PREFIX.length()));
                index = start + PREFIX.length();
                continue;
            }
            if (start > index) {
                parts.add(content.substring(index, start));
            }
            parts.add(marker);
            index = end + SUFFIX.length();
        }
        if (index < content.length()) {
            parts.add(content.substring(index));
        }
        return parts;
    }

    private static Map<String, Object> parse(String json) {
        try {
            Map<String, Object> marker = AIConstants.OBJECT_MAPPER.readValue(json, MAP);
            return marker.get("tool_name") == null ? null : marker;
        } catch (Exception e) {
            return null;
        }
    }
}
