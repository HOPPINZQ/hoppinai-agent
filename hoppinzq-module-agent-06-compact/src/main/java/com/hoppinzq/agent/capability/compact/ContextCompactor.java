package com.hoppinzq.agent.capability.compact;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.client.LlmProvider;
import com.hoppinzq.agent.client.LlmRequest;
import com.hoppinzq.agent.client.LlmResponse;
import com.hoppinzq.agent.capability.compact.CompactConfig;
import com.hoppinzq.agent.session.MessageConverter;
import com.hoppinzq.agent.session.SessionBlock;
import com.hoppinzq.agent.session.SessionManager;
import com.hoppinzq.agent.session.SessionMessage;
import lombok.extern.slf4j.Slf4j;

import java.io.BufferedWriter;
import java.io.FileWriter;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static com.hoppinzq.agent.capability.compact.CompactConfig.*;
import static com.hoppinzq.agent.constant.AIConstants.ROOT;

/**
 * 上下文压缩器 - 四层压缩策略
 *
 * 压缩流程（参考Python s08设计）：
 * - L1: snip_compact      — 裁掉中间消息（消息数 > 50）
 * - L2: micro_compact     — 旧tool_result替换为占位符（保留最近3条）
 * - L3: tool_result_budget — 持久化大输出到磁盘（单次消息 > 30KB）
 * - L4: auto_compact      — LLM完整摘要（token超阈值）
 * - Emergency: reactive_compact — API返回prompt_too_long时触发
 *
 * 核心原则：cheap first, expensive last
 * 执行顺序：budget → snip → micro → auto
 *
 * <p>协议中立：公开 API 面向 {@link LlmMessage}；内部把消息转换为
 * {@link SessionMessage}/{@link SessionBlock}（块语义与旧版一致，轮次原子性天然保持）
 * 完成压缩手术后转换回中立消息。LLM 摘要与 token 计数均走 {@link LlmProvider}。
 *
 * @author hoppinzq
 */
@Slf4j
public class ContextCompactor {
    private final LlmProvider provider;
    private final String model;
    private final ObjectMapper mapper = new ObjectMapper();
    private final SessionManager sessionManager;
    private final MessageConverter converter = new MessageConverter();
    private final TranscriptStore transcriptStore;

    public ContextCompactor(LlmProvider provider, String model, SessionManager sessionManager) {
        this.provider = provider;
        this.model = model;
        this.sessionManager = sessionManager;
        // 能力自持存储：压缩记录不进内核会话文件
        this.transcriptStore = new TranscriptStore(
                sessionManager == null ? "default" : sessionManager.getSessionId());
    }

    /**
     * 兼容旧版本构造函数（不使用 SessionManager）
     */
    public ContextCompactor(LlmProvider provider, String model) {
        this(provider, model, null);
    }

    // ============================== 编排入口 ==============================

    /**
     * 每次调用 LLM 前的完整压缩管线（Agent 每轮只需调用这一个方法）。
     *
     * <p>执行顺序：budget → snip → micro → auto（cheap first, expensive last）：
     * 前三层均为本地变换（0 API 调用），token 仍超阈值时才触发 LLM 摘要（1 API 调用）。
     *
     * @param messages 原始消息列表（不会被修改）
     * @return 压缩后的消息列表；调用方应以返回值替换自身上下文
     */
    public List<LlmMessage> compactIfNeeded(List<LlmMessage> messages) {
        List<LlmMessage> working = new ArrayList<>(messages);
        working = toolResultBudget(working);
        working = snipCompact(working);
        working = microCompact(working);

        if (countTokens(working) > CONTEXT_LIMIT) {
            System.out.println("[自动 LLM 摘要压缩已触发]");
            working = autoCompact(working, "auto");
        }
        return working;
    }

    /**
     * 生成当前上下文的 token 使用统计报告（/tokens 命令展示用）。
     *
     * @param messages 当前消息列表
     * @return 多行报告文本（含结尾空行），直接打印即可
     */
    public String formatTokenStats(List<LlmMessage> messages) {
        int currentTokens = countTokens(messages);
        int threshold = CONTEXT_LIMIT;
        StringBuilder sb = new StringBuilder();
        sb.append("\n\u001b[90m========== 当前 Token 统计 ==========\u001b[0m\n");
        sb.append("当前消息数: ").append(messages.size()).append('\n');
        sb.append("估算 tokens: ").append(currentTokens).append('\n');
        sb.append("压缩阈值: ").append(threshold).append('\n');
        sb.append("使用率: ").append(String.format("%.1f%%", currentTokens * 100.0 / threshold)).append('\n');
        if (currentTokens >= threshold) {
            sb.append("\u001b[91m状态: 已超过阈值，建议执行压缩\u001b[0m\n");
        } else if (currentTokens >= threshold * 0.8) {
            sb.append("\u001b[93m状态: 接近阈值（80%），建议关注\u001b[0m\n");
        } else {
            sb.append("\u001b[92m状态: 正常\u001b[0m\n");
        }
        sb.append('\n');
        return sb.toString();
    }

    // ============================== 列表形态转换 ==============================

    private List<SessionMessage> toSessionMessages(List<LlmMessage> messages) {
        List<SessionMessage> out = new ArrayList<>(messages.size());
        for (LlmMessage m : messages) {
            out.add(converter.toSessionMessage(m));
        }
        return out;
    }

    private List<LlmMessage> toLlmMessages(List<SessionMessage> messages) {
        List<LlmMessage> out = new ArrayList<>(messages.size());
        for (SessionMessage sm : messages) {
            out.addAll(converter.toLlmMessages(sm));
        }
        return out;
    }

    // ============================== L1: snip_compact ==============================
    /**
     * L1: snip_compact — 裁掉中间消息（消息数超过50条时）
     *
     * 功能说明：
     * - 保留头部 KEEP_HEAD 条消息（初始上下文）
     * - 保留尾部消息（当前工作）
     * - 中间全部裁掉，替换为占位符
     * - 特殊处理：不能把 assistant(tool_use) 和后面的 user(tool_result) 拆开
     *
     * @param messages 原始消息列表
     * @return 压缩后的消息列表
     */
    public List<LlmMessage> snipCompact(List<LlmMessage> messages) {
        if (messages.size() <= MAX_MESSAGES) {
            return messages;
        }
        List<SessionMessage> sms = toSessionMessages(messages);

        // 计算保留的头部和尾部
        int headEnd = KEEP_HEAD;
        int tailStart = sms.size() - (MAX_MESSAGES - KEEP_HEAD);

        // 边界条件1：不能把 assistant(tool_use) 和后面的 user(tool_result) 拆开
        if (headEnd > 0 && _messageHasToolUse(sms.get(headEnd - 1))) {
            while (headEnd < sms.size() && _isToolResultMessage(sms.get(headEnd))) {
                headEnd++;
            }
        }

        // 边界条件2：尾部起点也不能拆开 tool_use 和 tool_result
        if (tailStart > 0 && tailStart < sms.size()
                && _isToolResultMessage(sms.get(tailStart))
                && _messageHasToolUse(sms.get(tailStart - 1))) {
            tailStart--;
        }

        // 如果边界处理后头尾重叠，返回原消息列表
        if (headEnd >= tailStart) {
            return messages;
        }

        int snipped = tailStart - headEnd;

        // 构建压缩后的消息列表：头部 + 占位符 + 尾部
        List<SessionMessage> newMessages = new ArrayList<>(sms.subList(0, headEnd));
        newMessages.add(SessionMessage.builder()
                .role("user")
                .text("[已省略 " + snipped + " 条对话历史消息]")
                .build());
        newMessages.addAll(sms.subList(tailStart, sms.size()));

        System.out.printf("\u001b[95m[snip compact]\u001b[0m 裁掉 %d 条消息（保留头部 %d 条）%n",
                snipped, KEEP_HEAD);

        return toLlmMessages(newMessages);
    }

    // ============================== L3: tool_result_budget ==============================
    /**
     * L3: tool_result_budget — 持久化大输出到磁盘
     *
     * 功能说明：
     * - 检查最后一条消息中的所有 tool_result
     * - 如果总字节数超过 MAX_BYTES_PER_MESSAGE，则持久化大的结果
     * - 按大小排序，优先持久化最大的结果
     * - 将持久化的结果替换为占位符，包含文件路径和预览
     *
     * @param messages 原始消息列表
     * @return 压缩后的消息列表
     */
    public List<LlmMessage> toolResultBudget(List<LlmMessage> messages) {
        if (messages.isEmpty()) {
            return messages;
        }
        List<SessionMessage> sms = toSessionMessages(messages);

        // 获取最后一条消息
        SessionMessage last = sms.get(sms.size() - 1);

        // 检查是否是用户消息且包含 tool_result
        if (!_isToolResultMessage(last)) {
            return messages;
        }

        // 收集所有 tool_result 块
        List<ToolResultInfo> toolResults = new ArrayList<>();
        if (last.getBlocks() != null) {
            List<SessionBlock> contents = last.getBlocks();
            for (int i = 0; i < contents.size(); i++) {
                SessionBlock block = contents.get(i);
                if ("tool_result".equals(block.getType())) {
                    toolResults.add(new ToolResultInfo(sms.size() - 1, i, block));
                }
            }
        }

        // 计算总字节数
        long totalBytes = 0;
        for (ToolResultInfo info : toolResults) {
            totalBytes += _getContentLength(info.result());
        }

        if (totalBytes <= MAX_BYTES_PER_MESSAGE) {
            return messages;
        }

        // 按大小排序（大到小）
        toolResults.sort((a, b) -> Long.compare(_getContentLength(b.result()), _getContentLength(a.result())));

        // 创建新的消息列表（复制）
        List<SessionMessage> newMessages = new ArrayList<>(sms);

        // 重建最后一条消息的块列表
        List<SessionBlock> newBlocks = new ArrayList<>();

        // 处理每个 tool_result
        long currentTotal = totalBytes;
        for (ToolResultInfo info : toolResults) {
            if (currentTotal <= MAX_BYTES_PER_MESSAGE) {
                // 已经降到阈值以下，直接保留原始块
                newBlocks.add(last.getBlocks().get(info.partIdx()));
                break;
            }

            SessionBlock result = info.result();
            long contentLength = _getContentLength(result);

            if (contentLength <= PERSIST_THRESHOLD) {
                // 小于持久化阈值，保留原始内容
                newBlocks.add(last.getBlocks().get(info.partIdx()));
                continue;
            }

            // 持久化到磁盘
            String originalContent = _extractContentString(result);
            String persistedContent = _persistLargeOutput(result.getToolUseId(), originalContent);

            // 创建替换的占位符块
            newBlocks.add(SessionBlock.builder()
                    .type("tool_result")
                    .toolUseId(result.getToolUseId())
                    .toolResultContent(persistedContent)
                    .isError(false)
                    .build());

            // 更新总字节数
            currentTotal = currentTotal - contentLength + persistedContent.length();
        }

        // 重建最后一条消息
        if (!newBlocks.isEmpty()) {
            newMessages.set(newMessages.size() - 1, SessionMessage.builder()
                    .role("user")
                    .blocks(newBlocks)
                    .build());
        }

        System.out.printf("\u001b[95m[budget compact]\u001b[0m 持久化 %d 个大工具结果%n",
                toolResults.size());

        return toLlmMessages(newMessages);
    }

    // ============================== Emergency: reactive_compact ==============================
    /**
     * 紧急压缩 - 当API返回prompt_too_long时触发
     *
     * 功能说明：
     * - 保存完整对话记录到磁盘
     * - 生成对话摘要
     * - 保留首条用户消息 + 最近 KEEP_RECENT 条消息
     * - 中间用摘要替换
     *
     * @param messages 原始消息列表
     * @return 压缩后的消息列表
     */
    public List<LlmMessage> reactiveCompact(List<LlmMessage> messages) {
        try {
            List<SessionMessage> sms = toSessionMessages(messages);

            // 步骤1：保存完整对话记录
            String transcriptPath = _saveTranscriptToDisk(sms);

            // 步骤2：生成摘要
            String summary = _generateSummary(sms);

            // 步骤3：构建压缩后的消息列表
            List<SessionMessage> newMessages = new ArrayList<>();

            // 保留首条用户消息（如果存在）
            if (!sms.isEmpty()) {
                SessionMessage first = sms.get(0);
                if ("user".equals(first.getRole())) {
                    newMessages.add(first);
                }
            }

            // 添加摘要消息
            newMessages.add(SessionMessage.builder()
                    .role("user")
                    .text("[紧急压缩以释放上下文]\n\n完整记录: " + transcriptPath + "\n\n" + summary)
                    .build());

            // 保留最近 KEEP_RECENT 条消息
            int tailStart = Math.max(0, sms.size() - KEEP_RECENT);

            // 边界条件：不能拆开 tool_use 和 tool_result
            if (tailStart > 0 && tailStart < sms.size()
                    && _isToolResultMessage(sms.get(tailStart))
                    && _messageHasToolUse(sms.get(tailStart - 1))) {
                tailStart--;
            }

            newMessages.addAll(sms.subList(tailStart, sms.size()));

            System.out.printf("\u001b[95m[reactive compact]\u001b[0m 保留首条 + 最近 %d 条，省略中间 %d 条%n",
                    KEEP_RECENT, sms.size() - newMessages.size());

            return toLlmMessages(newMessages);

        } catch (Exception e) {
            System.err.println("紧急压缩失败: " + e.getMessage());
            // 失败时返回原始消息列表
            return messages;
        }
    }

    // ============================== 辅助方法 ==============================

    /**
     * 判断消息是否包含 tool_use
     */
    private boolean _messageHasToolUse(SessionMessage msg) {
        if (!"assistant".equals(msg.getRole()) || msg.getBlocks() == null) {
            return false;
        }
        for (SessionBlock block : msg.getBlocks()) {
            if ("tool_use".equals(block.getType())) {
                return true;
            }
        }
        return false;
    }

    /**
     * 判断消息是否包含 tool_result
     */
    private boolean _isToolResultMessage(SessionMessage msg) {
        if (!"user".equals(msg.getRole()) || msg.getBlocks() == null) {
            return false;
        }
        for (SessionBlock block : msg.getBlocks()) {
            if ("tool_result".equals(block.getType())) {
                return true;
            }
        }
        return false;
    }

    /**
     * 获取 tool_result 的内容长度
     */
    private long _getContentLength(SessionBlock result) {
        return _extractContentString(result).length();
    }

    /**
     * 从 tool_result 块中提取内容字符串
     */
    private String _extractContentString(SessionBlock result) {
        return result.getToolResultContent() == null ? "" : result.getToolResultContent();
    }

    /**
     * 持久化大输出到磁盘
     */
    private String _persistLargeOutput(String toolUseId, String output) {
        try {
            // 创建 tool-results 目录
            Path toolResultsDir = Paths.get(ROOT, ".task_outputs", "tool-results");
            Files.createDirectories(toolResultsDir);

            // 保存到文件
            Path filePath = toolResultsDir.resolve(toolUseId + ".txt");
            if (!Files.exists(filePath)) {
                Files.write(filePath, output.getBytes());
            }

            // 返回占位符
            String preview = output.length() > 2000 ? output.substring(0, 2000) : output;
            return String.format(
                    "<persisted-output>\n完整输出: %s\n预览:\n%s\n</persisted-output>",
                    filePath, preview
            );
        } catch (IOException e) {
            System.err.println("持久化工具结果失败: " + e.getMessage());
            return "[工具结果持久化失败: " + e.getMessage() + "]";
        }
    }

    /**
     * 保存对话记录到磁盘
     */
    private String _saveTranscriptToDisk(List<SessionMessage> messages) throws IOException {
        Path transcriptDir = Paths.get(ROOT, ".transcripts");
        Files.createDirectories(transcriptDir);

        String timestamp = String.valueOf(System.currentTimeMillis());
        Path filePath = transcriptDir.resolve("transcript_" + timestamp + ".jsonl");

        List<String> lines = new ArrayList<>();
        for (SessionMessage msg : messages) {
            lines.add(mapper.writeValueAsString(msg));
        }
        Files.write(filePath, lines);

        return filePath.toString();
    }

    /**
     * 生成对话摘要（1 次 LLM 调用，不带工具）
     */
    private String _generateSummary(List<SessionMessage> messages) {
        try {
            String conversationText = mapper.writeValueAsString(messages);
            if (conversationText.length() > 80000) {
                conversationText = conversationText.substring(0, 80000);
            }

            String prompt = "请总结这段对话以保持上下文连贯性。需要包含：\n" +
                    "1) 已完成的工作内容\n" +
                    "2) 当前状态\n" +
                    "3) 做出的关键决策\n" +
                    "4) 剩余工作\n" +
                    "5) 用户约束\n" +
                    "请简洁明了，但保留关键细节。\n\n" + conversationText;

            return completeText(prompt, 2000);
        } catch (Exception e) {
            return "[摘要生成失败: " + e.getMessage() + "]";
        }
    }

    /**
     * 无工具的纯文本补全，返回 assistant 文本（失败抛异常由调用方处理）
     */
    private String completeText(String prompt, int maxTokens) {
        LlmResponse response = provider.complete(LlmRequest.builder()
                .model(model)
                .messages(List.of(LlmMessage.user(prompt)))
                .maxTokens(maxTokens)
                .build());
        String text = response.getMessage() == null ? null : response.getMessage().getText();
        return text == null ? "" : text;
    }

    // ============================== L2: micro_compact ==============================
    /**
     * L2: micro_compact — 旧 tool_result 替换为占位符（保留最近3条）
     *
     * 功能说明：
     * - 遍历所有消息，收集工具调用和工具结果的位置信息
     * - 将旧的工具执行结果替换为简洁的占位符（如"[已执行: read_file]"）
     * - 保留最近KEEP_RECENT个工具结果不变，确保最近的工作上下文完整
     *
     * @param messages 原始消息列表
     * @return 压缩后的消息列表
     */
    public List<LlmMessage> microCompact(List<LlmMessage> messages) {
        List<SessionMessage> sms = toSessionMessages(messages);

        // 最近一条 assistant 之后的 tool_result 属于"本轮批次"，整批保留
        // （上游 b5bd0dd/b6b5f33：按全局倒数计数会把本轮超出 KEEP_RECENT 的结果裁掉，模型丢上下文）
        int lastAssistantIdx = -1;
        for (int i = sms.size() - 1; i >= 0; i--) {
            if ("assistant".equals(sms.get(i).getRole())) {
                lastAssistantIdx = i;
                break;
            }
        }

        // 【阶段1：信息收集】
        List<ToolResultInfo> toolResults = new ArrayList<>();
        // 工具ID -> 工具名称映射，用于生成占位符
        Map<String, String> toolNameMap = new HashMap<>();

        for (int i = 0; i < sms.size(); i++) {
            SessionMessage msg = sms.get(i);
            try {
                if ("assistant".equals(msg.getRole())) {
                    // 助手消息：收集工具调用的 ID 和名称映射
                    if (msg.getBlocks() != null) {
                        for (SessionBlock block : msg.getBlocks()) {
                            if ("tool_use".equals(block.getType())) {
                                toolNameMap.put(block.getToolUseId(), block.getToolName());
                            }
                        }
                    }
                } else if ("user".equals(msg.getRole())) {
                    // 用户消息：收集工具结果的位置信息
                    if (msg.getBlocks() != null) {
                        List<SessionBlock> contents = msg.getBlocks();
                        for (int j = 0; j < contents.size(); j++) {
                            SessionBlock block = contents.get(j);
                            if ("tool_result".equals(block.getType())) {
                                toolResults.add(new ToolResultInfo(i, j, block));
                            }
                        }
                    }
                }
            } catch (Exception e) {
                System.err.println("[微压缩] 处理第 " + i + " 条消息时出错: " + e.getMessage());
                // 跳过此条消息，继续处理下一条
            }
        }

        // 【阶段2：判断是否需要压缩】—— 只统计"本轮批次之外"的旧结果
        List<ToolResultInfo> olderResults = new ArrayList<>();
        for (ToolResultInfo info : toolResults) {
            if (info.msgIdx() <= lastAssistantIdx) {
                olderResults.add(info);
            }
        }
        if (olderResults.size() <= KEEP_RECENT) {
            return messages;
        }

        // 【阶段3：执行压缩】
        List<SessionMessage> newMessages = new ArrayList<>();
        // 在此索引之前的"旧"工具结果都将被替换为占位符；本轮批次整批保留
        int thresholdIndex = olderResults.size() - KEEP_RECENT;
        int currentResultIndex = 0;

        // 【阶段4：重建消息列表】
        for (int i = 0; i < sms.size(); i++) {
            SessionMessage msg = sms.get(i);
            if ("user".equals(msg.getRole())) {
                if (msg.getBlocks() == null) {
                    newMessages.add(msg);
                    continue;
                }
                // 本轮批次（最近一条 assistant 之后）完整保留
                boolean protectedBatch = i > lastAssistantIdx;
                List<SessionBlock> newBlocks = new ArrayList<>();
                boolean changed = false;

                for (SessionBlock block : msg.getBlocks()) {
                    if ("tool_result".equals(block.getType())) {
                        if (!protectedBatch && currentResultIndex < thresholdIndex) {
                            // 将旧的工具执行结果替换为简洁的占位符
                            String toolId = block.getToolUseId();
                            String toolName = toolNameMap.getOrDefault(toolId, "unknown");
                            newBlocks.add(SessionBlock.builder()
                                    .type("tool_result")
                                    .toolUseId(toolId)
                                    .toolResultContent("[已执行: " + toolName + "]")
                                    .isError(false)
                                    .build());
                            changed = true;
                        } else {
                            // 本轮批次与最近 KEEP_RECENT 条旧结果：完整保留
                            newBlocks.add(block);
                        }
                        if (!protectedBatch) {
                            currentResultIndex++;
                        }
                    } else {
                        // 非工具结果内容（如文本）直接保留
                        newBlocks.add(block);
                    }
                }

                if (changed && !newBlocks.isEmpty()) {
                    newMessages.add(SessionMessage.builder()
                            .role("user")
                            .blocks(newBlocks)
                            .build());
                } else {
                    // 内容未改变（或防御性兜底），保留原消息
                    newMessages.add(msg);
                }
            } else {
                newMessages.add(clearOldThinking(msg, currentResultIndex, thresholdIndex));
            }
        }

        return toLlmMessages(newMessages);
    }

    /**
     * 压缩窗口外的 assistant 原生思考块替换为占位符。
     * <p>依据：DeepSeek 禁止回传 reasoning_content（恢复时本就被剥离）、Claude 只认最后一轮思考，
     * 旧轮次思考留在内存只会虚增 token 估算，无任何上下文价值。
     */
    private SessionMessage clearOldThinking(SessionMessage msg, int currentResultIndex, int thresholdIndex) {
        if (!"assistant".equals(msg.getRole()) || msg.getBlocks() == null
                || currentResultIndex >= thresholdIndex) {
            return msg;
        }
        boolean changed = false;
        List<SessionBlock> newBlocks = new ArrayList<>();
        for (SessionBlock block : msg.getBlocks()) {
            if ("thinking".equals(block.getType()) && block.getText() != null && !block.getText().isBlank()) {
                newBlocks.add(SessionBlock.builder().type("thinking").text("[已省略思考]").build());
                changed = true;
            } else {
                newBlocks.add(block);
            }
        }
        if (!changed) {
            return msg;
        }
        return SessionMessage.builder().role("assistant").text(msg.getText()).blocks(newBlocks).build();
    }


    /**
     * L4: 自动压缩 - 完整对话压缩
     *
     * @param messages 原始消息列表
     * @return 压缩后的消息列表（仅包含摘要消息）
     */
    public List<LlmMessage> autoCompact(List<LlmMessage> messages) {
        return autoCompact(messages, "auto");
    }

    /**
     * L4: 完整对话压缩（可指定压缩原因）
     *
     * @param messages 原始消息列表
     * @param reason 压缩原因（auto/manual）
     * @return 压缩后的消息列表
     */
    public List<LlmMessage> autoCompact(List<LlmMessage> messages, String reason) {
        String timestamp = LocalDateTime.now().format(DateTimeFormatter.ISO_LOCAL_DATE_TIME);
        int estimatedTokens = countTokens(messages);
        int messageCount = messages.size();

        String transcriptPath = null;

        // 【步骤1】保存完整对话记录（能力自持存储）
        try {
            transcriptPath = transcriptStore.saveFull(toSessionMessages(messages));
            System.out.println("[准备压缩] 消息数: " + messageCount + ", 估算tokens: " + estimatedTokens);
            System.out.println("[对话记录已保存: " + transcriptPath + "]");

            // 【步骤2】生成对话摘要
            String conversationText = mapper.writeValueAsString(toSessionMessages(messages));
            if (conversationText.length() > 80000) {
                conversationText = conversationText.substring(0, 80000);
            }

            String summaryPrompt = "请总结这段对话以保持上下文连贯性。需要包含：\n" +
                    "1) 已完成的工作内容\n" +
                    "2) 当前状态\n" +
                    "3) 做出的关键决策\n" +
                    "请简洁明了，但保留关键细节。\n\n" + conversationText;

            String summary = completeText(summaryPrompt, 2000);

            // 【步骤3】压缩元数据记录（能力自持存储）
            try {
                TranscriptRecord record = TranscriptRecord.builder()
                        .timestamp(timestamp)
                        .messageCount(messageCount)
                        .estimatedTokens(estimatedTokens)
                        .summary(summary)
                        .reason(reason)
                        .build();
                transcriptStore.record(record);
                System.out.println("[压缩记录已保存]");
            } catch (Exception e) {
                System.err.println("[压缩记录保存失败] " + e.getMessage());
            }

            // 【步骤4】构建压缩后的新消息列表；携带当前用户请求（上游 7226f55），
            // 防止摘要压缩后模型忘记正在进行的任务
            List<LlmMessage> newHistory = new ArrayList<>();
            String activeRequest = latestUserRequest(messages);
            String header = "[对话已压缩。完整记录: " + transcriptPath + "]";
            if (activeRequest != null) {
                header += "\n\n[当前用户请求]\n" + activeRequest;
            }
            newHistory.add(LlmMessage.user(header + "\n\n[对话摘要（仅供参考）]\n" + summary));
            newHistory.add(LlmMessage.assistant("收到。我已从摘要中获取了上下文。继续当前任务。", null));

            return newHistory;

        } catch (IOException e) {
            // 压缩失败时返回原始消息列表，确保对话不中断
            System.err.println("自动压缩时出错: " + e.getMessage());
            return messages;
        }
    }

    /**
     * 计算 token 数量：优先走 Provider（anthropic 原生精确计数 / openai jtokkit 估算），失败时按字符数/4 兜底。
     */
    public int countTokens(List<LlmMessage> messages) {
        try {
            return provider.countTokens(LlmRequest.builder()
                    .model(model)
                    .messages(messages)
                    .build());
        } catch (Exception e) {
            // Provider 不支持时，使用备用估算方法
            System.err.println("[Token 计算失败，使用备用方法] " + e.getMessage());
            try {
                String json = mapper.writeValueAsString(toSessionMessages(messages));
                return json.length() / 4;
            } catch (Exception ex) {
                return 0;
            }
        }
    }

    /**
     * 工具结果信息记录
     *
     * 用于在压缩过程中跟踪工具结果的位置信息：
     * - msgIdx: 消息在消息列表中的索引
     * - partIdx: 工具结果在消息内容块中的索引
     * - result: 工具执行结果块
     */
    private static record ToolResultInfo(int msgIdx, int partIdx, SessionBlock result) {}

    /**
     * 提取最近一条真实用户输入（跳过 tool 结果与 [压缩占位符]）。
     */
    private String latestUserRequest(List<LlmMessage> messages) {
        for (int i = messages.size() - 1; i >= 0; i--) {
            LlmMessage m = messages.get(i);
            if (m.isUser() && m.getText() != null && !m.getText().isBlank()
                    && !m.getText().startsWith("[")) {
                return m.getText();
            }
        }
        return null;
    }
}
