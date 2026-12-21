package com.hoppinzq.controller;

import com.alibaba.fastjson.JSON;
import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.client.LlmProvider;
import com.hoppinzq.agent.client.LlmProviders;
import com.hoppinzq.agent.client.LlmResponse;
import com.hoppinzq.agent.context.SessionContextHolder;
import com.hoppinzq.agent.base.WebZQAgent;
import com.hoppinzq.agent.service.ChatMessageService;
import com.hoppinzq.agent.service.ChatSessionService;
import com.hoppinzq.agent.service.ChatToolMarker;
import com.hoppinzq.agent.service.ChatTranscriptService;
import com.hoppinzq.agent.tool.background.BackgroundManager;
import com.hoppinzq.agent.tool.compact.ContextCompactor;
import com.hoppinzq.agent.tool.manager.TodoManager;
import com.hoppinzq.agent.tool.skill.SkillLoader;
import com.hoppinzq.agent.tool.task.TaskManager;
import com.hoppinzq.agent.tool.ToolDefinition;
import com.hoppinzq.agent.capability.wyyim.WyyImCapability;
import com.hoppinzq.agent.tool.Tools;
import com.hoppinzq.wyymusic.im.WyyImProperties;
import com.hoppinzq.wyymusic.im.service.WyyImClient;
import com.hoppinzq.wyymusic.im.service.WyyImService;
import com.hoppinzq.wyymusic.im.store.WyyImMessageStore;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.*;
import reactor.core.publisher.Flux;
import reactor.core.publisher.FluxSink;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;

import static com.hoppinzq.agent.constant.AIConstants.*;
import static com.hoppinzq.agent.tool.ToolDefinition.*;
import static com.hoppinzq.agent.tool.ToolDefinition.ContentSearchDefinition;

@Slf4j
@RestController
@RequestMapping("/agent")
@CrossOrigin(origins = "*")
public class AgentChatController {

    private final LlmProvider provider;
    private final List<ToolDefinition> tools;
    private final WebZQAgent zqAgent;
    private final ExecutorService executorService = Executors.newCachedThreadPool();
    private final SkillLoader skillLoader = new SkillLoader();
    /** 网易云私信能力：工具 / 提示片段由它在装配时注册；这里留着是为了手动触发一轮 agent 模式回复 */
    private final WyyImCapability wyyImCapability;
    private final WyyImProperties wyyImProperties;

    @Autowired
    private ChatSessionService chatSessionService;

    @Autowired
    private ChatMessageService chatMessageService;

    public AgentChatController(WyyImClient wyyImClient, WyyImService wyyImService,
                               WyyImProperties wyyImProperties, WyyImMessageStore wyyImMessageStore,
                               ChatTranscriptService chatTranscriptService) {
        this.provider = LlmProviders.create();
        this.wyyImProperties = wyyImProperties;

        // 基座工具：内核 ZQAgent 的 tools 是 final，构造时注入（案例 AgentNN 同一模式）
        List<ToolDefinition> addTools = new ArrayList<>();
        // 添加基础工具
        addTools.add(BashDefinition);
        addTools.add(EditFileDefinition);
        addTools.add(WriteFileDefinition);
        addTools.add(ReadFileDefinition);
        addTools.add(ListFilesDefinition);
        addTools.add(GlobDefinition);
        addTools.add(ContentSearchDefinition);

        // 补充demo中的额外工具
        addTools.add(SubAgentDefinition);
        addTools.add(TodoDefinition);
        addTools.add(SkillsDefinition);
        addTools.add(ContentCompactDefinition);
        addTools.add(TaskCreateDefinition);
        addTools.add(TaskUpdateDefinition);
        addTools.add(TaskListDefinition);
        addTools.add(TaskGetDefinition);
        addTools.add(BackgroundRunDefinition);
        addTools.add(CheckBackgroundDefinition);

        // 网易云私信 / 点歌工具改由 WyyImCapability 提供（见下方能力装配）

        BackgroundManager backgroundManager = new BackgroundManager();
        TaskManager taskManager = new TaskManager();
        ContextCompactor compactor = new ContextCompactor(provider, MODEL);
        TodoManager todoManager = new TodoManager();

        // 内核 ZQAgent 的 tools 是 final，基座工具在构造时注入（案例 AgentNN 同一模式）
        this.zqAgent = new WebZQAgent(provider, MODEL, addTools);
        this.zqAgent.initManagers(backgroundManager, taskManager, compactor, skillLoader, todoManager);

        // 持久化两个挂钩（都挂在 agent 上，与走哪种循环无关）：
        //   1) 一轮 runTask 结束后把往返记录写进 chat_message——/agent/runTask 与网易云私信的每一轮自动回复；
        //   2) 会话第一次被触及时从 chat_message 恢复上下文——进程重启后对话能接着聊
        //      （streamChat 走的是同一个 getMessageParams，所以网页对话同样受益）
        this.zqAgent.setTurnListener(chatTranscriptService::saveTurn);
        this.zqAgent.setHistoryLoader(chatTranscriptService::restore);

        // 网易云私信：工具 / 提示片段 / 定时轮询全部由能力提供（案例的 capability 装配方式）。
        // 系统提示必须在能力注册之前组装完——onStart 可能立刻启动轮询，不能让第一轮拿到半截提示词，
        // 所以工具清单显式传入（基座 + 能力工具），最后一步才 capability(...)。
        this.wyyImCapability = new WyyImCapability(wyyImClient, wyyImProperties, wyyImService, wyyImMessageStore);
        List<ToolDefinition> allTools = new ArrayList<>(addTools);
        allTools.addAll(this.wyyImCapability.tools());
        this.zqAgent.setSystemPrompt(buildSystemPrompt(allTools)
                + "\n\n" + String.join("\n\n", this.wyyImCapability.promptFragments()));
        this.zqAgent.capability(this.wyyImCapability);
        // SSE 循环按名字查找工具用：与内核共享同一张表（含能力注册的工具）
        this.tools = this.zqAgent.getTools();
    }

    /**
     * 基础系统提示词（不含能力片段；网易云私信的片段由 WyyImCapability.promptFragments 提供）。
     *
     * @param tools 基座 + 能力工具的完整清单——本方法在能力注册之前调用，不能读字段 this.tools
     */
    private String buildSystemPrompt(List<ToolDefinition> tools) {
        if (REACT_ENABLE) {
            StringBuilder toolDescriptions = new StringBuilder();
            for (ToolDefinition tool : tools) {
                toolDescriptions.append("- ").append(tool.getName()).append(": ").append(tool.getDescription()).append("\n");
                try {
                    toolDescriptions.append("  参数 Schema: ").append(OBJECT_MAPPER.writeValueAsString(tool.getInputSchema())).append("\n");
                } catch (Exception ignored) {}
            }

            String actionNames = tools.stream().map(ToolDefinition::getName).reduce((a, b) -> a + "," + b).orElse("");

            return String.format("""
                你是一个专业的编程智能体，具有强大的后台任务执行能力。你使用 ReAct 模式结合推理和行动来解决复杂问题。

                ## ReAct 模式说明

                当需要使用工具时，请按照以下三行标签格式思考和行动（标签名全小写、必须闭合）：

                <thought>思考并确定下一步的最佳行动方案</thought>
                <action>%s</action>
                <action_input>工具参数，必须是 JSON 对象</action_input>
                Observation: 工具执行结果，你不能私自赋值，刚开始没值

                ... (<thought>/<action>/<action_input>/Observation 可以重复N次)

                ## 重要规则

                1. 不使用工具时，回复中不要出现 <thought>、<action>、<action_input> 这些标签；
                2. 使用工具前，先检查是否缺少必要参数，缺少必要参数时直接向用户提问，不要出现这些标签；
                3. 对话时，一次只能返回一组 <thought>/<action>/<action_input>/Observation，绝不能返回多个；
                4. 绝对不能私自给 Observation 赋值，Observation 是 <action> 的返回值；
                5. 工具执行遇到问题时，向用户寻求帮助；
                6. 需要执行同一个工具多次时，<action_input> 可以出现多次；
                7. <action_input> 内必须是合法 JSON 对象，以 { 开头、} 结尾。

                ## 示例

                用户: 请列出当前目录的文件

                AI:
                <thought>用户想要查看当前目录的文件列表，我应该使用 list_files 工具</thought>
                <action>list_files</action>
                <action_input>{}</action_input>

                用户: (工具执行结果) Observation: ["file1.txt", "file2.java", ...]

                AI: 我找到了以下文件：file1.txt, file2.java, ...

                ## 可用工具

                %s

                ## 可用技能

                %s

                ### 技能使用策略

                1. **主动学习**：遇到不熟悉的领域时，主动使用 load_skill 工具获取专业知识
                2. **何时加载技能**：遇到不熟悉的编程概念、需要遵循特定最佳实践、执行标准化工作流程时
                3. **技能加载流程**：识别知识缺口 → 使用 load_skill 加载 → 阅读理解 → 应用知识解决问题

                ## 工作环境
                - 工作目录: %s
                - 操作系统: %s

                请记住：你的目标是帮助用户高效地完成任务。使用 ReAct 模式，你可以通过思考、行动、观察的循环来逐步解决问题。
                ""","工具名称，必须是[" + actionNames + "]中的一个", toolDescriptions, skillLoader.getDescriptions(), ROOT, System.getProperty("os.name"));
        } else {
            return """
                # 角色
                你是一个专业的编程智能体，具有强大的后台任务执行能力。
                
                ## 工作环境
                - 工作目录: %s
                - 操作系统: %s
                
                # 核心能力
                
                ## 文件操作
                - read: 读取文件内容
                - write: 写入文件内容
                - edit: 编辑文件（替换字符串）
                - list_files: 列出目录下的文件
                
                ## 代码搜索
                - grep: 使用ripgrep搜索代码内容，支持正则表达式
                
                ## 命令执行
                - bash: 执行Shell命令（适用于快速命令）
                - background_run: 在后台执行耗时命令（不阻塞对话）
                - check_background: 检查后台任务状态
                
                ## 任务管理
                - task_create: 创建新任务
                - task_update: 更新任务状态和依赖关系
                - task_list: 列出所有任务
                - task_get: 获取任务详情
                - todo: 管理待办事项列表
                
                ## 高级功能
                - sub_agent: 委托子智能体处理复杂任务
                - load_skill: 加载特定技能
                - compact: 手动触发对话压缩
                
                # 工作指南
                
                ## 后台任务使用
                1. **识别耗时命令**: 对于预计耗时超过5秒的命令，使用background_run
                   - 常见场景: npm install, pytest, docker build, git clone, mvn build
                   - 批量测试: pytest, npm test
                   - 数据处理: 大文件转换、批量操作
                
                2. **后台任务流程**:
                   ```
                   用户请求 → background_run(command)
                            → 立即返回task_id
                            → 任务在后台执行
                            → 完成后自动注入结果到对话
                   ```
                
                3. **状态监控**:
                   - 使用check_background查看所有后台任务
                   - 后台任务完成时会自动通知
                   - 无需手动轮询，系统会自动注入结果
                
                ## 对话管理
                1. **自动压缩**: 当对话历史过长时，系统会自动压缩并保留关键信息
                2. **手动压缩**: 使用compact工具可主动触发压缩
                3. **待办提醒**: 系统会定期提醒更新待办事项
                
                ## 最佳实践
                1. **优先使用后台任务**: 避免长时间阻塞对话
                2. **合理使用任务管理**: 将大任务分解为小任务，便于跟踪进度
                3. **及时更新待办**: 保持待办事项列表的准确性
                4. **充分利用搜索**: 使用grep快速定位代码
                
                # 重要提醒
                - 后台任务会自动通知结果，无需手动检查
                - 对话过长时会自动压缩，不用担心token限制
                - 定期更新待办事项，保持任务追踪的准确性
                - 对于复杂任务，使用sub_agent委托处理
                - 遇到问题时，使用grep查找相关代码
                
# 技能系统

## 可用技能

%s

                ## 技能使用策略

                1. **主动学习**：遇到不熟悉的领域时，主动使用 load_skill 工具获取专业知识
                2. **何时加载技能**：遇到不熟悉的编程概念、需要遵循特定最佳实践、执行标准化工作流程时
                3. **技能加载流程**：识别知识缺口 → 使用 load_skill 加载 → 阅读理解 → 应用知识解决问题
                """.formatted(ROOT, System.getProperty("os.name"), skillLoader.getDescriptions());
        }
    }

    @PostMapping(value = "/runTask")
    public String runTask(@RequestBody Map<String, String> requestBody,
                          @RequestHeader(value = "X-Session-Id", required = false) String sessionId) {
        String message = requestBody.get("message");
        if (message == null || message.trim().isEmpty()) {
            throw new IllegalArgumentException("message不能为空");
        }
        if (sessionId != null && !sessionId.isEmpty()) {
            SessionContextHolder.set(sessionId);
        }
        try {
            return zqAgent.runTask(message);
        } catch (Exception e) {
            log.error("Agent runTask error", e);
            return "Error: " + e.getMessage();
        } finally {
            SessionContextHolder.clear();
        }
    }

    /**
     * 立即执行一轮 agent 模式的网易云私信自动回复（主 agent + wyy_im_* 工具），返回 agent 的汇报文本。
     * <p>注意：未开启 wyy.im.dry-run 时会真实发送私信。建议在 wyy.im.agent-auto-reply=true 时使用——
     * 此时旧链路自动让位；两种模式同时跑，可能对同一条消息各回一次。
     */
    @PostMapping("/wyy/im/reply")
    public Map<String, Object> wyyImReply() {
        Map<String, Object> body = new java.util.LinkedHashMap<>();
        body.put("agentAutoReply", wyyImProperties.isAgentAutoReply());
        body.put("dryRun", wyyImProperties.isDryRun());
        body.put("result", wyyImCapability.runRound());
        return body;
    }

    @PostMapping(value = "/streamChat", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public Flux<String> streamChat(@RequestBody Map<String, String> requestBody,
                                   @RequestHeader(value = "X-Session-Id", required = false) String sessionId) {
        String message = requestBody.get("message");
        if (message == null || message.trim().isEmpty()) {
            return Flux.error(new IllegalArgumentException("message不能为空"));
        }

        final String finalSessionId = (sessionId != null && !sessionId.isEmpty()) ? sessionId : "default";

        List<LlmMessage> messages = zqAgent.getMessageParams(finalSessionId);
        messages.add(LlmMessage.user(message));

        chatSessionService.createSession(finalSessionId, "新会话");
        int userOrder = chatMessageService.getNextMessageOrder(finalSessionId);
        chatMessageService.saveMessage(finalSessionId, "user", message, userOrder);

        final StringBuilder assistantResponse = new StringBuilder();
        final AtomicLong totalInputTokens = new AtomicLong(0);
        final AtomicLong totalOutputTokens = new AtomicLong(0);

        return Flux.create(emitter -> {
            SessionContextHolder.set(finalSessionId);
            executorService.submit(() -> {
                try {
                    processAgentStream(messages, emitter, finalSessionId, assistantResponse, totalInputTokens, totalOutputTokens);
                } catch (Exception e) {
                    log.error("Agent stream error", e);
                    emitter.error(e);
                } finally {
                    SessionContextHolder.clear();
                }
            });
        });
    }

    private void appendToolCallToResponse(StringBuilder assistantResponse, String toolId, String toolName, String status, Object toolInput, Object toolResult) {
        Map<String, Object> toolCall = new java.util.HashMap<>();
        toolCall.put("type", "tool_call");
        toolCall.put("tool_id", toolId);
        toolCall.put("tool_name", toolName);
        toolCall.put("status", status);
        if (toolInput != null) {
            toolCall.put("tool_input", toolInput);
        }
        if (toolResult != null) {
            toolCall.put("tool_result", toolResult);
        }
        // 标记格式的唯一定义处：runTask 落库、恢复上下文都按同一套编解码
        assistantResponse.append(ChatToolMarker.encode(toolCall));
    }

    private void persistAssistantResponse(String sessionId, StringBuilder assistantResponse, long token) {
        if (assistantResponse.length() > 0) {
            try {
                int order = chatMessageService.getNextMessageOrder(sessionId);
                chatMessageService.saveMessage(sessionId, "assistant", assistantResponse.toString(), order, token);
                chatSessionService.updateSessionTime(sessionId);
                assistantResponse.setLength(0);
            } catch (Exception e) {
                log.error("Failed to persist assistant response", e);
            }
        }
    }

    /**
     * 流式处理：把协议中立的 {@link LlmProvider.StreamListener} 回调翻译为 SSE 事件
     * （事件 JSON 形状与旧版保持一致，前端无需改动）。
     */
    private void processAgentStream(List<LlmMessage> messages, FluxSink<String> emitter,
                                    String sessionId, StringBuilder assistantResponse,
                                    AtomicLong totalInputTokens, AtomicLong totalOutputTokens) {
        StringBuilder fullTextResponse = new StringBuilder();
        AtomicBoolean done = new AtomicBoolean(false);

        LlmProvider.StreamListener listener = new LlmProvider.StreamListener() {
            @Override
            public void onTextDelta(String text) {
                if (emitter.isCancelled()) {
                    throw new RuntimeException("Client disconnected");
                }
                fullTextResponse.append(text);
                assistantResponse.append(text);
                emitter.next(JSON.toJSONString(Map.of(
                        "type", "content_block_delta",
                        "index", 0,
                        "delta", Map.of(
                                "type", "text_delta",
                                "text", text
                        )
                )));
            }

            @Override
            public void onToolUse(String toolId, String toolName, String argumentsJson) {
                if (done.get()) {
                    return;
                }
                try {
                    Object parsedInput;
                    try {
                        parsedInput = JSON.parse(argumentsJson);
                    } catch (Exception e) {
                        parsedInput = argumentsJson;
                    }

                    emitter.next(JSON.toJSONString(Map.of(
                            "type", "tool_status",
                            "status", "calling",
                            "tool_name", toolName,
                            "tool_id", toolId,
                            "tool_input", parsedInput
                    )));
                    appendToolCallToResponse(assistantResponse, toolId, toolName, "calling", parsedInput, null);

                    if ("task_completed".equals(toolName)) {
                        emitter.next(JSON.toJSONString(Map.of(
                                "type", "task_completed",
                                "result", parsedInput
                        )));
                        long totalTokens = totalInputTokens.get() + totalOutputTokens.get();
                        persistAssistantResponse(sessionId, assistantResponse, totalTokens);
                        done.set(true);
                        emitter.complete();
                        return;
                    }

                    String toolResult = null;
                    boolean found = false;
                    for (ToolDefinition tool : tools) {
                        if (tool.getName().equals(toolName)) {
                            try {
                                toolResult = zqAgent.invokeTool(tool, argumentsJson);
                            } catch (Exception e) {
                                toolResult = "错误: " + e.getMessage();
                            }
                            found = true;
                            break;
                        }
                    }
                    if (!found) {
                        toolResult = "Error: Tool not found";
                        Map<String, Object> errMap = new java.util.HashMap<>();
                        errMap.put("type", "tool_status");
                        errMap.put("status", "unknown");
                        errMap.put("tool_name", toolName);
                        errMap.put("tool_id", toolId);
                        emitter.next(JSON.toJSONString(errMap));
                        appendToolCallToResponse(assistantResponse, toolId, toolName, "unknown", null, toolResult);
                    } else {
                        Map<String, Object> succMap = new java.util.HashMap<>();
                        succMap.put("type", "tool_status");
                        succMap.put("status", "success");
                        succMap.put("tool_name", toolName);
                        succMap.put("tool_id", toolId);
                        succMap.put("tool_result", toolResult);
                        emitter.next(JSON.toJSONString(succMap));
                        appendToolCallToResponse(assistantResponse, toolId, toolName, "success", null, toolResult);
                    }

                    // 回灌 assistant(文本+tool_use) 与 tool 结果，再递归拉起下一轮流式请求
                    messages.add(LlmMessage.assistant(
                            fullTextResponse.length() > 0 ? fullTextResponse.toString() : null,
                            List.of(LlmMessage.ToolCall.builder()
                                    .id(toolId).name(toolName).argumentsJson(argumentsJson).build())));
                    List<LlmMessage> toolResults = new ArrayList<>();
                    toolResults.add(LlmMessage.tool(toolId, toolResult));
                    zqAgent.onToolExecution(toolResults);
                    messages.addAll(toolResults);

                    fullTextResponse.setLength(0);
                    if (!emitter.isCancelled() && !done.get()) {
                        processAgentStream(messages, emitter, sessionId, assistantResponse, totalInputTokens, totalOutputTokens);
                    }
                } catch (Exception e) {
                    log.error("Tool execution failed", e);
                    Map<String, Object> errMap = new java.util.HashMap<>();
                    errMap.put("type", "tool_status");
                    errMap.put("status", "error");
                    errMap.put("tool_name", toolName);
                    errMap.put("tool_id", toolId);
                    errMap.put("error_msg", e.getMessage() != null ? e.getMessage() : "Unknown error");
                    errMap.put("tool_result", e.getMessage() != null ? e.getMessage() : "Unknown error");
                    emitter.next(JSON.toJSONString(errMap));
                    appendToolCallToResponse(assistantResponse, toolId, toolName, "error", null,
                            e.getMessage() != null ? e.getMessage() : "Unknown error");
                    done.set(true);
                    emitter.error(e);
                }
            }

            @Override
            public void onComplete(LlmResponse.FinishReason finishReason, com.hoppinzq.agent.session.TokenUsage usage) {
                if (usage != null) {
                    totalInputTokens.addAndGet(usage.getInputTokens() != null ? usage.getInputTokens() : 0);
                    totalOutputTokens.addAndGet(usage.getOutputTokens() != null ? usage.getOutputTokens() : 0);
                }
                if (done.get()) {
                    return;
                }
                // REACT 分支：从累计文本解析 <action>/<action_input>
                if (REACT_ENABLE) {
                    String resultText = fullTextResponse.toString();
                    if (resultText.contains("<action>")) {
                        try {
                            String action = null;
                            java.util.regex.Pattern actionPattern = java.util.regex.Pattern.compile("<action>\\s*(.*?)\\s*</action>", java.util.regex.Pattern.DOTALL);
                            java.util.regex.Matcher actionMatcher = actionPattern.matcher(resultText);
                            if (actionMatcher.find()) {
                                action = actionMatcher.group(1).trim();
                            }

                            String actionInputStr = null;
                            java.util.regex.Pattern inputPattern = java.util.regex.Pattern.compile("<action_input>\\s*(\\{.*?\\})\\s*</action_input>", java.util.regex.Pattern.DOTALL);
                            java.util.regex.Matcher inputMatcher = inputPattern.matcher(resultText);
                            if (inputMatcher.find()) {
                                actionInputStr = inputMatcher.group(1);
                            }

                            if (action != null && actionInputStr != null) {
                                String fakeToolId = "react_" + System.currentTimeMillis();

                                Object parsedInput;
                                try {
                                    parsedInput = JSON.parse(actionInputStr);
                                } catch (Exception e) {
                                    parsedInput = actionInputStr;
                                }

                                Map<String, Object> callingMap = new java.util.HashMap<>();
                                callingMap.put("type", "tool_status");
                                callingMap.put("status", "calling");
                                callingMap.put("tool_name", action);
                                callingMap.put("tool_id", fakeToolId);
                                callingMap.put("tool_input", parsedInput);
                                emitter.next(JSON.toJSONString(callingMap));
                                appendToolCallToResponse(assistantResponse, fakeToolId, action, "calling", parsedInput, null);

                                if ("task_completed".equals(action)) {
                                    emitter.next(JSON.toJSONString(Map.of("type", "task_completed", "result", parsedInput)));
                                    long totalTokens = totalInputTokens.get() + totalOutputTokens.get();
                                    persistAssistantResponse(sessionId, assistantResponse, totalTokens);
                                    done.set(true);
                                    emitter.complete();
                                    return;
                                }

                                String toolResult = null;
                                boolean found = false;
                                for (ToolDefinition tool : tools) {
                                    if (tool.getName().equals(action)) {
                                        toolResult = zqAgent.invokeTool(tool, actionInputStr);
                                        found = true;
                                        break;
                                    }
                                }

                                Map<String, Object> resultMap = new java.util.HashMap<>();
                                resultMap.put("type", "tool_status");
                                resultMap.put("tool_name", action);
                                resultMap.put("tool_id", fakeToolId);
                                if (!found) {
                                    toolResult = "Error: Tool not found";
                                    resultMap.put("status", "unknown");
                                } else {
                                    resultMap.put("status", "success");
                                    resultMap.put("tool_result", toolResult);
                                }
                                emitter.next(JSON.toJSONString(resultMap));
                                appendToolCallToResponse(assistantResponse, fakeToolId, action, found ? "success" : "unknown", null, toolResult);

                                messages.add(LlmMessage.assistant(resultText, null));
                                messages.add(LlmMessage.user("Observation: " + toolResult));

                                fullTextResponse.setLength(0);
                                if (!emitter.isCancelled()) {
                                    processAgentStream(messages, emitter, sessionId, assistantResponse, totalInputTokens, totalOutputTokens);
                                }
                            } else {
                                messages.add(LlmMessage.assistant(resultText, null));
                                long totalTokens = totalInputTokens.get() + totalOutputTokens.get();
                                emitter.next(JSON.toJSONString(Map.of("type", "end", "token", totalTokens)));
                                persistAssistantResponse(sessionId, assistantResponse, totalTokens);
                                done.set(true);
                                emitter.complete();
                            }
                        } catch (Exception e) {
                            log.error("ReAct execution failed", e);
                            done.set(true);
                            emitter.error(e);
                        }
                    } else {
                        messages.add(LlmMessage.assistant(resultText, null));
                        long totalTokens = totalInputTokens.get() + totalOutputTokens.get();
                        emitter.next(JSON.toJSONString(Map.of("type", "end", "token", totalTokens)));
                        persistAssistantResponse(sessionId, assistantResponse, totalTokens);
                        done.set(true);
                        emitter.complete();
                    }
                } else {
                    long totalTokens = totalInputTokens.get() + totalOutputTokens.get();
                    emitter.next(JSON.toJSONString(Map.of("type", "end", "token", totalTokens)));
                    persistAssistantResponse(sessionId, assistantResponse, totalTokens);
                    done.set(true);
                    emitter.complete();
                }
            }

            @Override
            public void onError(Throwable t) {
                if (done.get()) {
                    return;
                }
                done.set(true);
                emitter.error(t);
            }
        };

        try {
            zqAgent.chatMessageStream(messages, listener);
        } catch (Exception e) {
            log.error("Stream closed with error", e);
            if (!done.get()) {
                emitter.error(e);
            }
        }
    }
}
