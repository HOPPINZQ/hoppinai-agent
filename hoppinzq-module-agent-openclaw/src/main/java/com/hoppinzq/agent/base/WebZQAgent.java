package com.hoppinzq.agent.base;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.client.LlmProvider;
import com.hoppinzq.agent.client.LlmRequest;
import com.hoppinzq.agent.client.LlmResponse;
import com.hoppinzq.agent.tool.ToolDefinition;
import com.hoppinzq.agent.tool.Tools;
import lombok.extern.slf4j.Slf4j;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import static com.hoppinzq.agent.constant.AIConstants.MAX_TOKENS;
import static com.hoppinzq.agent.constant.AIConstants.OBJECT_MAPPER;
import static com.hoppinzq.agent.constant.AIConstants.REACT_ENABLE;
import static com.hoppinzq.agent.constant.AIConstants.SUBTASK_MAX_ITERATIONS;
import static com.hoppinzq.agent.constant.AIConstants.TEMPERATURE;
import static com.hoppinzq.agent.constant.AIConstants.TOKEN_THRESHOLD;

/**
 * 智能体基类(Web 版)。
 *
 * <p>继承内核 {@link ZQAgent}（与教学模块 06 权威源字节一致）:
 * 默认 {@code runTask} 直接走内核循环——迭代上限、能力钩子分发、usage 记录、
 * QUIET_ENABLE 静默、typed/Function 双路径工具分发全部与案例一致。
 *
 * <p>Web 场景特有(教学模块没有的部分):
 * <ul>
 *   <li>多会话消息表 {@link #sessionMessages}(Spring 层按 sessionId 管理,内核 messageParams 是单会话的);</li>
 *   <li>每次 LLM 请求前注入后台通知 + 微压缩/自动压缩(覆写 {@link #chatMessage},阻塞与流式共用);</li>
 *   <li>SSE 流式单轮 {@link #chatMessageStream}(多轮循环由 controller 的 streamChat 驱动);</li>
 *   <li>ReAct 文本协议循环({@code REACT_ENABLE=true} 时,{@code Action:/Action Input:/Observation}
 *       正则解析,含 todo 提醒;迭代闸 SUBTASK_MAX_ITERATIONS 与内核一致)。</li>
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

    /** ReAct 循环的 todo 提醒状态 */
    private int roundsSinceTodo = 0;
    private long lastTodoVersion = 0;

    public WebZQAgent(LlmProvider provider, String model) {
        super(provider, model, new ArrayList<>());
    }

    public WebZQAgent(LlmProvider provider, String model, List<ToolDefinition> tools) {
        super(provider, model, tools);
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

    public List<LlmMessage> getMessageParams(String sessionId) {
        return sessionMessages.computeIfAbsent(sessionId, k -> new ArrayList<>());
    }

    public List<LlmMessage> getCurrentMessageParams() {
        String sessionId = com.hoppinzq.agent.context.SessionContextHolder.get();
        if (sessionId != null) {
            return getMessageParams(sessionId);
        }
        return sessionMessages.computeIfAbsent("default", k -> new ArrayList<>());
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
     * 内核循环(runTask 非 ReAct 路径)与 ReAct 循环都经由本方法,压缩语义与旧版一致。
     */
    @Override
    protected LlmResponse chatMessage(List<LlmMessage> messageParams) {
        compactIfNeeded(messageParams);
        return super.chatMessage(messageParams);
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
        if (!REACT_ENABLE && getTools() != null && !getTools().isEmpty()) {
            builder.tools(getTools());
        }
        builder.temperature(TEMPERATURE);
        return builder.build();
    }

    /**
     * 程序化驱动一次主循环。
     * <p>REACT_ENABLE=false 时直接走内核 {@code super.runTask}(与教学模块完全一致);
     * =true 时走 ReAct 文本协议循环(本类特性)。
     */
    @Override
    public String runTask(String prompt) {
        if (!REACT_ENABLE) {
            return super.runTask(prompt);
        }
        return reactRunTask(prompt);
    }

    /** ReAct 文本协议循环:Thought/Action/Action Input/Observation 正则解析。 */
    private String reactRunTask(String prompt) {
        List<LlmMessage> currentMessages = getCurrentMessageParams();
        // 内核 dispatchBeforeLlmCall 硬编码返回内核字段 messageParams（单会话设计），
        // 多会话场景必须让两者共享同一列表，否则每次请求的上下文都是空的内核列表
        setMessageParams(currentMessages);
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

                if (resultText.contains("Action:")) {
                    String action = null;
                    java.util.regex.Pattern actionPattern = java.util.regex.Pattern.compile("Action:\\s*([^\\n]+)");
                    java.util.regex.Matcher actionMatcher = actionPattern.matcher(resultText);
                    if (actionMatcher.find()) {
                        action = actionMatcher.group(1).trim();
                    }

                    String actionInputStr = null;
                    java.util.regex.Pattern inputPattern = java.util.regex.Pattern.compile("Action Input:\\s*(\\{.*?\\})(?=\\s*\\n|$)", java.util.regex.Pattern.DOTALL);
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
