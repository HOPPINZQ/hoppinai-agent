package com.hoppinzq.agent.base;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.hoppinzq.agent.capability.AgentHook;
import com.hoppinzq.agent.capability.Capability;
import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.client.LlmProvider;
import com.hoppinzq.agent.client.LlmRequest;
import com.hoppinzq.agent.client.LlmResponse;
import com.hoppinzq.agent.context.SessionContextHolder;
import com.hoppinzq.agent.session.TokenUsage;
import com.hoppinzq.agent.tool.ToolDefinition;
import com.hoppinzq.agent.tool.Tools;
import lombok.extern.slf4j.Slf4j;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.BiConsumer;
import java.util.function.Function;
import java.util.function.Supplier;

import static com.hoppinzq.agent.constant.AIConstants.MAX_TOKENS;
import static com.hoppinzq.agent.constant.AIConstants.OBJECT_MAPPER;
import static com.hoppinzq.agent.constant.AIConstants.REACT_ENABLE;
import static com.hoppinzq.agent.constant.AIConstants.SUBTASK_MAX_ITERATIONS;
import static com.hoppinzq.agent.constant.AIConstants.TEMPERATURE;
import static com.hoppinzq.agent.constant.AIConstants.TOKEN_THRESHOLD;

/**
 * 智能体基类(Web 版)。
 *
 * <p>继承内核 {@link ZQAgent}（与教学模块 06 权威源字节一致）。{@link #runTask} 有两种循环，
 * 由 {@link #reactMode} 选择（默认取 {@code AIConstants.REACT_ENABLE}）：
 * <ul>
 *   <li><b>内核循环</b>（reactMode=false）：逐字调用内核的 {@code super.runTask}——迭代上限、
 *       能力钩子分发、usage 记录、typed/Function 双路径工具分发全部与教学模块一致。
 *       内核循环只认内核字段 {@code messageParams}（一个实例一份上下文），而 Web 的多会话共享
 *       同一个 WebZQAgent，因此每次 runTask 新建一个「会话专属」的内核子实例，其字段直接指向
 *       该会话的消息表（见 {@link #newKernelAgent}）——不在共享单例上改动任何状态。</li>
 *   <li><b>ReAct 文本协议循环</b>（reactMode=true）：{@code <thought>/<action>/<action_input>/Observation}
 *       正则解析，自始至终只操作会话自己的消息列表（线程安全），迭代闸 SUBTASK_MAX_ITERATIONS 与内核一致。</li>
 * </ul>
 *
 * <p>Web 场景特有(教学模块没有的部分):
 * <ul>
 *   <li>多会话消息表 {@link #sessionMessages}(Spring 层按 sessionId 管理);</li>
 *   <li>每次 LLM 请求前注入后台通知 + 微压缩/自动压缩(覆写 {@link #chatMessage},阻塞与流式共用);</li>
 *   <li>SSE 流式单轮 {@link #chatMessageStream}(多轮循环由 controller 的 streamChat 驱动);</li>
 *   <li>持久化两个挂钩：{@link #setTurnListener} 一轮 runTask 结束后交出 {@link TurnRecord}（宿主落库），
 *       {@link #setHistoryLoader} 会话首次被触及时恢复上下文（重启后对话能接着聊）。</li>
 * </ul>
 *
 * <p>manager 注入:经 {@link Tools#setManagers} 交给 Tools 自持(21-comprehensive 风格),
 * 工具定义不再静态依赖本类字段。
 *
 * @author hoppinzq
 */
@Slf4j
public class WebZQAgent extends ZQAgent {

    /** Spring 层多会话的消息表:sessionId -> 上下文(内核 messageParams 服务于交互式单会话,这里按会话隔离) */
    protected final ConcurrentHashMap<String, List<LlmMessage>> sessionMessages = new ConcurrentHashMap<>();

    /** 是否走 ReAct 文本协议循环（false = 内核循环）；默认取 AIConstants.REACT_ENABLE */
    private final boolean reactMode;

    /** 内核子实例标记：true 表示本实例的 messageParams 已绑定某个会话，runTask 直接走内核循环 */
    private boolean kernelBound = false;

    /** 正在记录的那一轮 runTask（线程封闭：每个线程只记录自己正在跑的那一轮，并发会话互不串扰） */
    private final ThreadLocal<TurnRecord> recording = new ThreadLocal<>();

    /** 内核循环的工具执行结果：内核没有可覆写的入口，只能从它的 afterToolCall 钩子拿回（挂到会话子实例上） */
    private final AgentHook recordingHook = new AgentHook() {
        @Override
        public void afterToolCall(String toolName, String result) {
            TurnRecord record = recording.get();
            if (record != null) {
                record.recordResult(toolName, result);
            }
        }
    };

    /** 一轮 runTask 结束后的回调（会话 id, 往返记录）：宿主用它把程序化驱动的对话落库 */
    private BiConsumer<String, TurnRecord> turnListener;

    /** 某个会话第一次被触及时恢复它的上下文（宿主从库里读历史）；null = 不恢复 */
    private Function<String, List<LlmMessage>> historyLoader;

    /** ReAct 工具调用的留档 id 序号（与 SSE 路径的 "react_" 前缀一致；恢复上下文时据此识别 Observation 形态） */
    private static final AtomicInteger REACT_CALL_SEQ = new AtomicInteger();

    /** 仅供内核循环回传工具结果的内部「能力」：没有工具/命令/提示片段，只有一个 afterToolCall 钩子 */
    private static final class RecordingCapability implements Capability {
        private final AgentHook hook;

        RecordingCapability(AgentHook hook) {
            this.hook = hook;
        }

        @Override
        public String name() {
            return "web-turn-recording";
        }

        @Override
        public List<AgentHook> hooks() {
            return List.of(hook);
        }
    }

    /** ReAct 循环的 todo 提醒状态 */
    private int roundsSinceTodo = 0;
    private long lastTodoVersion = 0;

    public WebZQAgent(LlmProvider provider, String model) {
        this(provider, model, new ArrayList<>());
    }

    public WebZQAgent(LlmProvider provider, String model, List<ToolDefinition> tools) {
        this(provider, model, tools, REACT_ENABLE);
    }

    /** 显式指定循环模式（教学/测试用）：reactMode=false 走内核循环 */
    public WebZQAgent(LlmProvider provider, String model, List<ToolDefinition> tools, boolean reactMode) {
        super(provider, model, tools);
        this.reactMode = reactMode;
    }

    /**
     * 注入全部 manager(转发给 Tools 自持注入,工具经 Tools getter 惰性获取)。
     */
    public void initManagers(com.hoppinzq.agent.tool.background.BackgroundManager backgroundManager,
                             com.hoppinzq.agent.tool.task.TaskManager taskManager,
                             com.hoppinzq.agent.tool.compact.ContextCompactor compactor,
                             com.hoppinzq.agent.tool.skill.SkillLoader skillLoader,
                             com.hoppinzq.agent.tool.manager.TodoManager todoManager) {
        Tools.setManagers(todoManager, taskManager, backgroundManager, compactor, skillLoader);
        if (todoManager != null) {
            this.lastTodoVersion = todoManager.getVersion();
        }
    }

    /** 取某个会话的消息表；该会话第一次被触及时，若宿主设置了 historyLoader，先从库里恢复历史上下文 */
    public List<LlmMessage> getMessageParams(String sessionId) {
        return getMessageParams(sessionId, true);
    }

    /**
     * @param restore false = 不恢复历史、返回空表（给「每轮都从零开始」的专用会话用，例如网易云私信轮次）
     */
    public List<LlmMessage> getMessageParams(String sessionId, boolean restore) {
        return sessionMessages.computeIfAbsent(sessionId, id -> {
            List<LlmMessage> history = new ArrayList<>();
            Function<String, List<LlmMessage>> loader = historyLoader;
            if (restore && loader != null) {
                try {
                    List<LlmMessage> restored = loader.apply(id);
                    if (restored != null) {
                        history.addAll(restored);
                    }
                } catch (Exception e) {
                    // 恢复失败不该让会话不可用：退回空上下文（相当于重启后的旧行为）
                    log.error("恢复会话上下文失败，按空上下文继续: sessionId={}", id, e);
                }
            }
            return history;
        });
    }

    /** 当前线程所属的会话 id（HTTP 请求头 X-Session-Id / 轮次线程设定）；没有则为 "default" */
    public static String currentSessionId() {
        String sessionId = SessionContextHolder.get();
        return sessionId != null ? sessionId : "default";
    }

    public List<LlmMessage> getCurrentMessageParams() {
        return getMessageParams(currentSessionId());
    }

    /** 一轮 runTask 结束后的回调（会话 id, 往返记录）。回调抛异常只记日志，不影响对话本身。 */
    public void setTurnListener(BiConsumer<String, TurnRecord> listener) {
        this.turnListener = listener;
    }

    /** 会话首次被触及时恢复上下文：loader 入参为会话 id，返回该会话的历史消息（可为 null） */
    public void setHistoryLoader(Function<String, List<LlmMessage>> loader) {
        this.historyLoader = loader;
    }

    /**
     * 工具执行入口(与内核 invokeTool 同一实现:Function 路径传 JSON 字符串)。
     * 内核版是 private,ReAct 循环与 SSE 循环需要 public 入口,实现保持对齐。
     */
    public String invokeTool(ToolDefinition tool, String arguments) throws Exception {
        JsonNode input = OBJECT_MAPPER.readTree(arguments == null || arguments.isBlank() ? "{}" : arguments);
        if (tool.getType() == null) {
            if (!input.isObject()) {
                throw new IllegalArgumentException("工具 '" + tool.getName() + "' 参数不是 JSON 对象");
            }
            ObjectNode root = OBJECT_MAPPER.createObjectNode();
            root.set("input", input);
            root.put("tool_name", tool.getName());
            return tool.invoke(root.toString());
        }
        Object pojo = OBJECT_MAPPER.treeToValue(input, tool.getType());
        return tool.invoke(pojo);
    }

    /**
     * 覆写内核 chatMessage:请求前注入后台通知 + 压缩手术(阻塞与流式共用)。
     *
     * <p>ReAct 模式下<b>不能</b>走内核的请求构建:内核恒带 {@code tools}(原生工具调用),
     * 而 ReAct 是让模型输出 {@code <action>/<action_input>} 文本来调工具——两种协议同时声明,
     * 模型会直接返回 tool_calls 而不出 Action 文本,ReAct 循环拿不到任何动作。
     * 此时按 Web 版自己的 {@link #buildLlmRequest} 发请求(不声明 tools、带 temperature),
     * 且只使用传入的会话列表,不触碰内核字段——多会话共享单例时线程安全。
     *
     * <p>内核模式下传入的就是子实例自己的 messageParams,交给内核即可
     * (能力钩子 + 内核请求构建,与教学模块一致)。
     */
    @Override
    protected LlmResponse chatMessage(List<LlmMessage> messageParams) {
        compactIfNeeded(messageParams);
        LlmResponse response = reactMode
                ? provider.complete(buildLlmRequest(messageParams))
                : super.chatMessage(messageParams);
        record(response);
        return response;
    }

    /** 把一次模型回复（文本 + 原生工具调用 + usage）记入当前线程正在跑的那一轮 */
    private void record(LlmResponse response) {
        TurnRecord record = recording.get();
        if (record == null || response == null) {
            return;
        }
        TokenUsage usage = response.getUsage();
        long in = usage == null || usage.getInputTokens() == null ? 0 : usage.getInputTokens();
        long out = usage == null || usage.getOutputTokens() == null ? 0 : usage.getOutputTokens();
        record.onResponse(response.getMessage(), in, out);
    }

    /**
     * 流式单轮补全(SSE):压缩后交给 Provider 流式接口。
     * 多轮工具循环由 controller 的 streamChat 驱动(SSE 事件形状与前端契约绑定,不并入内核)。
     */
    public void chatMessageStream(List<LlmMessage> messageParams, LlmProvider.StreamListener listener) {
        compactIfNeeded(messageParams);
        provider.stream(buildLlmRequest(messageParams), listener);
    }

    /** 注入后台通知 + 微压缩/自动压缩。 */
    private void compactIfNeeded(List<LlmMessage> messageParams) {
        if (Tools.getBackgroundManager() != null) {
            com.hoppinzq.agent.tool.background.BackgroundManager.injectBackgroundNotifications(
                    messageParams, Tools.getBackgroundManager());
        }

        List<LlmMessage> compactedParams = messageParams;
        if (Tools.getCompactor() != null) {
            compactedParams = Tools.getCompactor().microCompact(new ArrayList<>(messageParams));
            if (com.hoppinzq.agent.tool.compact.ContextCompactor.estimateTokens(compactedParams) > TOKEN_THRESHOLD) {
                log.info("[自动压缩已触发]");
                compactedParams = Tools.getCompactor().autoCompact(compactedParams);
                messageParams.clear();
                messageParams.addAll(compactedParams);
            }
        }
        // 注意：无压缩器时不做任何手术——旧实现此处 clear 后 addAll(compactedParams)，
        // 而 compactedParams 与 messageParams 是同一引用，等于把会话上下文清空（存量 bug，
        // 线上未触发只因 controller 恒注入 compactor）

        if (Tools.manualCompactRequested && Tools.getCompactor() != null) {
            log.info("[手动压缩]");
            List<LlmMessage> compressed = Tools.getCompactor().autoCompact(messageParams);
            messageParams.clear();
            messageParams.addAll(compressed);
            Tools.manualCompactRequested = false;
        }
    }

    private LlmRequest buildLlmRequest(List<LlmMessage> messageParams) {
        LlmRequest.LlmRequestBuilder builder = LlmRequest.builder()
                .model(getModel())
                .messages(messageParams)
                .systemPrompt(getSystemPrompt())
                .maxTokens(MAX_TOKENS);
        if (!reactMode && getTools() != null && !getTools().isEmpty()) {
            builder.tools(getTools());
        }
        builder.temperature(TEMPERATURE);
        return builder.build();
    }

    /**
     * 程序化驱动一次主循环。
     * <ul>
     *   <li>内核子实例（{@link #kernelBound}）：直接走内核 {@code super.runTask}；</li>
     *   <li>内核模式：转交给该会话专属的内核子实例（见 {@link #newKernelAgent}）；</li>
     *   <li>ReAct 模式：{@link #reactRunTask}。</li>
     * </ul>
     */
    @Override
    public String runTask(String prompt) {
        if (kernelBound) {
            // 会话子实例：逐字执行内核循环，同时记下这一轮的往返
            return runRecorded(prompt, () -> super.runTask(prompt));
        }
        List<LlmMessage> currentMessages = getCurrentMessageParams();
        if (!reactMode) {
            return newKernelAgent(currentMessages).runTask(prompt);
        }
        return runRecorded(prompt, () -> reactRunTask(currentMessages, prompt));
    }

    /** 跑一轮并留下往返记录：结束时（无论成败）把记录交给宿主的回调落库 */
    private String runRecorded(String prompt, Supplier<String> loop) {
        TurnRecord record = new TurnRecord(prompt);
        recording.set(record);
        try {
            record.result = loop.get();
            return record.result;
        } catch (RuntimeException e) {
            record.result = "Error: " + e.getMessage();
            throw e;
        } finally {
            recording.remove();
            notifyTurn(record);
        }
    }

    private void notifyTurn(TurnRecord record) {
        BiConsumer<String, TurnRecord> listener = turnListener;
        if (listener == null) {
            return;
        }
        try {
            listener.accept(currentSessionId(), record);
        } catch (Exception e) {
            // 落库是旁路：失败只记日志，不能让已经跑完的对话报错
            log.error("一轮对话落库失败（不影响对话本身）: prompt={}", preview(record.prompt), e);
        }
    }

    private static String preview(String text) {
        if (text == null) {
            return "";
        }
        return text.length() <= 40 ? text : text.substring(0, 40) + "...";
    }

    /**
     * 新建一个「会话专属」的内核子实例:内核循环只认内核字段 {@code messageParams},
     * 这里让子实例的字段直接指向该会话的消息表,于是内核的 {@code super.runTask} 原样运行,
     * 读写的就是这个会话的上下文。子实例线程封闭(每次 runTask 新建、用完即弃),
     * 共享单例上的状态不被触碰——多会话并发因此互不串扰。
     *
     * <p>能力实例与宿主共享(工具表已随 {@code getTools()} 带过去,这里只挂钩子),
     * 不重复回调 {@code onStart}:调度器等生命周期只由宿主启动一次。
     */
    private WebZQAgent newKernelAgent(List<LlmMessage> sessionMessages) {
        WebZQAgent bound = new WebZQAgent(getProvider(), getModel(), getTools(), false);
        bound.kernelBound = true;
        bound.setSystemPrompt(getSystemPrompt());
        bound.setMessageParams(sessionMessages);
        bound.getCapabilities().addAll(getCapabilities());
        bound.getCapabilities().add(new RecordingCapability(bound.recordingHook));
        bound.turnListener = this.turnListener;
        return bound;
    }

    /** ReAct 循环解析出 Action 后登记一次工具调用（当前线程没有在记录则返回 null） */
    private TurnRecord.ToolCallRecord recordCall(String name, String argumentsJson) {
        TurnRecord record = recording.get();
        if (record == null) {
            return null;
        }
        return record.addCall("react_" + System.currentTimeMillis() + "_" + REACT_CALL_SEQ.incrementAndGet(),
                name, argumentsJson);
    }

    /** ReAct 文本协议循环:<thought>/<action>/<action_input>/Observation 正则解析。 */
    private String reactRunTask(List<LlmMessage> currentMessages, String prompt) {
        currentMessages.add(LlmMessage.user(prompt));

        int iterations = 0;
        while (true) {
            if (++iterations > SUBTASK_MAX_ITERATIONS) {
                return "Error: 已达单次任务最大迭代轮次 " + SUBTASK_MAX_ITERATIONS + "，任务终止。";
            }

            LlmResponse response;
            try {
                // 覆写的 chatMessage：请求前完成后台通知注入与压缩
                response = chatMessage(currentMessages);
            } catch (Exception e) {
                return "Error: " + e.getMessage();
            }
            LlmMessage message = response.getMessage();
            if (message == null) {
                return "Error: 响应中没有消息";
            }

            String resultText = message.getText() == null ? "" : message.getText();
            log.info("AI: {}", resultText);

            currentMessages.add(LlmMessage.assistant(resultText, null));

            if (resultText.contains("<action>")) {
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
                    if ("task_completed".equals(action)) {
                        try {
                            Map<String, Object> inputMap = OBJECT_MAPPER.readValue(actionInputStr, Map.class);
                            Object res = inputMap.get("result");
                            if (res != null) {
                                return res.toString();
                            }
                            return "Task completed.";
                        } catch (Exception e) {
                            return "Error parsing task_completed: " + e.getMessage();
                        }
                    }

                    ToolDefinition targetTool = null;
                    for (ToolDefinition tool : getTools()) {
                        if (tool.getName().equals(action)) {
                            targetTool = tool;
                            break;
                        }
                    }

                    TurnRecord.ToolCallRecord call = recordCall(action, actionInputStr);
                    String observation;
                    if (targetTool != null) {
                        try {
                            observation = invokeTool(targetTool, actionInputStr);
                            log.info("Result: {}", observation);
                        } catch (Exception e) {
                            observation = "执行异常: " + e.getMessage();
                            log.error("Error: {}", e.getMessage(), e);
                        }
                    } else {
                        observation = "未知的工具: " + action;
                    }
                    if (call != null) {
                        call.result = observation;
                    }

                    List<LlmMessage> toolResults = new ArrayList<>();
                    toolResults.add(LlmMessage.user("Observation: " + observation));

                    onToolExecution(toolResults);

                    currentMessages.add(LlmMessage.user("Observation: " + observation));
                } else {
                    return resultText;
                }
            } else {
                return resultText;
            }

        }
    }

    public void onToolExecution(List<LlmMessage> toolResults) {
        if (Tools.getTodoManager() != null) {
            long currentVersion = Tools.getTodoManager().getVersion();
            if (currentVersion > lastTodoVersion) {
                roundsSinceTodo = 0;
                lastTodoVersion = currentVersion;
            } else {
                roundsSinceTodo++;
            }

            if (roundsSinceTodo >= 3) {
                String reminder = String.format("<reminder>\n您已经 %d 个回合没有更新待办事项列表了。请更新列表以反映当前进度。\n</reminder>", roundsSinceTodo);
                toolResults.add(LlmMessage.user(reminder));
            }
        }
    }
}
