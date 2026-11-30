package com.hoppinzq.agent.capability.subagent;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.hoppinzq.agent.client.LlmMessage;
import com.hoppinzq.agent.client.LlmProvider;
import com.hoppinzq.agent.client.LlmRequest;
import com.hoppinzq.agent.client.LlmResponse;
import com.hoppinzq.agent.session.TokenUsage;
import com.hoppinzq.agent.tool.ToolDefinition;

import java.util.ArrayList;
import java.util.List;

import static com.hoppinzq.agent.constant.AIConstants.ENVIRONMENT_PROMPT;
import static com.hoppinzq.agent.constant.AIConstants.MAX_TOKENS;
import static com.hoppinzq.agent.constant.AIConstants.QUIET_ENABLE;
import static com.hoppinzq.agent.constant.AIConstants.OBJECT_MAPPER;
import static com.hoppinzq.agent.constant.AIConstants.THINK_BUDGET_TOKENS;
import static com.hoppinzq.agent.constant.AIConstants.THINK_ENABLED;

/**
 * 子智能体执行基座：在一条独立上下文里跑完一个子任务。
 *
 * <p>为什么放在能力包而不放内核：独立上下文、task_completed 收工契约、（子）前缀输出、
 * token 用量聚合都是子代理（模块 04）的语义，基座模块（01-03）不该在内核里读到它们。
 * 内核的 {@code ZQAgent.runTask} 只是宿主主循环的程序化入口，与本类无关。
 *
 * <p>本循环是主干道的一个迷你副本：请求 → 有工具调用则执行回灌 → 再请求，
 * 直到没有工具调用或模型调用 task_completed 收工。对内核的依赖仅限
 * client（协议中立模型）、tool/ToolDefinition、AIConstants 常量，符合能力包依赖规则。
 *
 * @author hoppinzq
 */
public final class SubAgentRunner {

    private SubAgentRunner() {
    }

    /**
     * 执行一次独立任务循环。
     *
     * @param provider      LLM 服务提供方（复用宿主实例，保证父子协议配置一致）
     * @param model         模型名称
     * @param tools         子代理可用的工具面
     * @param systemPrompt 子代理系统提示词（运行环境提示见 AIConstants.ENVIRONMENT_PROMPT，由本类追加）
     * @param prompt        任务提示词
     * @param usageConsumer 每次调用的 token 用量回调（可为 null）
     * @return 任务结果文本：task_completed 的 result，或无工具调用时的文本回复
     */
    public static String run(LlmProvider provider, String model, List<ToolDefinition> tools,
                             String systemPrompt, String prompt,
                             java.util.function.Consumer<TokenUsage> usageConsumer) {
        List<LlmMessage> messages = new ArrayList<>();
        messages.add(LlmMessage.user(prompt));

        int iterations = 0;
        while (true) {
            // 迭代上限：子任务无限循环烧 token 的硬闸
            if (++iterations > SubAgentConfig.MAX_ITERATIONS) {
                return "Error: 已达子任务最大迭代轮次 " + SubAgentConfig.MAX_ITERATIONS
                        + "，任务终止。请把任务拆解得更小，或分多次委派。";
            }

            // 与内核 chatMessage 同构：系统提示 + 运行环境提示，同一组 token/thinking 参数
            LlmResponse response = provider.complete(LlmRequest.builder()
                    .model(model)
.systemPrompt(systemPrompt + ENVIRONMENT_PROMPT)
                    .messages(messages)
                    .tools(tools)
                    .maxTokens(MAX_TOKENS)
                    .thinking(THINK_ENABLED)
                    .thinkingBudgetTokens(THINK_BUDGET_TOKENS)
                    .build());
            if (usageConsumer != null && response.getUsage() != null) {
                usageConsumer.accept(response.getUsage());
            }
            LlmMessage message = response.getMessage();
            if (message == null) {
                return "Error: 响应中没有消息";
            }
            messages.add(message);

            if (message.getText() != null && !message.getText().isBlank()) {
                System.out.printf("\u001b[94m（子）AI\u001b[0m: %s%n", message.getText());
            }

            List<LlmMessage> toolResults = new ArrayList<>();
            for (LlmMessage.ToolCall call : message.getToolCalls()) {
                if (!QUIET_ENABLE) {
                    System.out.printf("\u001b[96m（子）工具\u001b[0m: %s(%s)%n", call.getName(), call.getArgumentsJson());
                }

                // task_completed 是子代理的收工契约：模型宣告任务完成并交回结果
                if ("task_completed".equals(call.getName())) {
                    try {
                        JsonNode input = OBJECT_MAPPER.readTree(
                                call.getArgumentsJson() == null || call.getArgumentsJson().isBlank()
                                        ? "{}" : call.getArgumentsJson());
                        JsonNode res = input.get("result");
                        if (res != null && res.isTextual()) {
                            return res.asText();
                        }
                        return "Task completed.";
                    } catch (Exception e) {
                        return "Error parsing task_completed: " + e.getMessage();
                    }
                }

                toolResults.add(LlmMessage.tool(call.getId(), invokeTool(tools, call)));
            }

            if (toolResults.isEmpty()) {
                // 没有工具调用：文本回复即任务结果；命中输出上限时告警（截断的工具调用不完整）
                warnIfTruncated(response);
                return message.getText() == null ? "" : message.getText();
            }
            messages.addAll(toolResults);
        }
    }

    /**
     * 与内核 invokeTool 同语义：找不到工具/执行异常都以"错误: ..."文本回灌，
     * 让模型自行纠正；typed 构造的工具统一走 ToolDefinition.invoke 分发。
     */
    private static String invokeTool(List<ToolDefinition> tools, LlmMessage.ToolCall call) {
        for (ToolDefinition tool : tools) {
            if (!tool.getName().equals(call.getName())) {
                continue;
            }
            try {
                JsonNode input = OBJECT_MAPPER.readTree(
                        call.getArgumentsJson() == null || call.getArgumentsJson().isBlank()
                                ? "{}" : call.getArgumentsJson());
                String result;
                if (tool.getType() == null) {
                    if (!input.isObject()) {
                        throw new IllegalArgumentException("工具 '" + tool.getName() + "' 参数不是 JSON 对象");
                    }
                    ObjectNode root = OBJECT_MAPPER.createObjectNode();
                    root.set("input", input);
                    root.put("tool_name", tool.getName());
                    result = tool.invoke(root.toString());
                } else {
                    Object pojo = OBJECT_MAPPER.treeToValue(input, tool.getType());
                    result = tool.invoke(pojo);
                }
                if (!QUIET_ENABLE) {
                    System.out.printf("\u001b[92m（子）结果\u001b[0m: %s%n", result);
                }
                return result;
            } catch (Exception e) {
                System.out.printf("\u001b[91m（子）错误\u001b[0m: %s%n", e.getMessage());
                return "错误: " + e.getMessage();
            }
        }
        String notFound = "错误: 工具 '" + call.getName() + "' 没有找到";
        System.out.printf("\u001b[91m（子）错误\u001b[0m: %s%n", notFound);
        return notFound;
    }

    /** 命中 LENGTH 时打印警告，避免静默截断工具调用导致死循环（与内核同语义）。 */
    private static void warnIfTruncated(LlmResponse response) {
        if (response.getFinishReason() == LlmResponse.FinishReason.LENGTH) {
            System.out.printf("\u001b[91m[警告]\u001b[0m 子任务回复被 max_tokens=%d 截断。%n", MAX_TOKENS);
        }
    }

}
