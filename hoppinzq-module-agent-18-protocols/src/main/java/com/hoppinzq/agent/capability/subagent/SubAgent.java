package com.hoppinzq.agent.capability.subagent;

import com.hoppinzq.agent.client.LlmProvider;
import com.hoppinzq.agent.client.LlmProviders;

import com.hoppinzq.agent.tool.ToolDefinition;

import lombok.extern.slf4j.Slf4j;

import java.util.ArrayList;
import java.util.List;

import static com.hoppinzq.agent.constant.AIConstants.*;
import static com.hoppinzq.agent.tool.ToolDefinition.*;

/**
 * 子Agent助手类。
 * <p>原 base 包已迁入 {@code capability/subagent}（能力自持）：由
 * {@link SubAgentCapability} 在工具执行体中调用，宿主 provider/model 由能力传入，
 * 不再依赖内核 base 包。拔除本目录即可完全移除子智能体能力。
 *
 * @author hoppinzq
 */
@Slf4j
public class SubAgent {

    /**
     * 子代理系统提示词：工具面描述与 promptFragments 保持一致（只有 read/write/edit 三个工具）。
     */
    private static final String SUB_AGENT_PROMPT =
            "你是一个子智能体。你已接收一个具体任务，请使用可用的工具（读取文件、写入文件、编辑文件）来完成该任务。任务完成后，请直接返回结果。";

    /**
     * 执行子Agent任务（带 Token 统计）
     *
     * @param provider LLM 服务提供方（协议中立），用于与AI模型交互
     * @param model 使用的AI模型名称
     * @param input 子Agent的输入参数，包含任务提示词等信息
     * @return 包含执行结果和 Token 使用情况的 SubAgentResult
     */
    public static SubAgentSessionResult executeSubAgentWithTokenUsage(LlmProvider provider, String model, SubAgentInput input) {
        try {
            if (LOG_ENABLE) {
                log.info("--- 子Agent启动 ---");
                log.info("子Agent提示词: {}", input.getPrompt());
            }

            // 创建子Agent可用的工具列表
            List<ToolDefinition> subTools = new ArrayList<>();
            subTools.add(ReadFileDefinition);    // 添加读取文件工具
            subTools.add(EditFileDefinition);    // 添加编辑文件工具
            subTools.add(WriteFileDefinition);   // 添加写入文件工具

            // 子任务循环在本能力包的 SubAgentRunner（独立上下文 + task_completed 收工契约）；
            // 内核的 runTask 是宿主主循环的程序化入口（cron 复用），与子代理无关
            long[] tokens = new long[2];
            String text = SubAgentRunner.run(provider, model, subTools, SUB_AGENT_PROMPT,
                    input.getPrompt(), usage -> {
                if (usage.getInputTokens() != null) tokens[0] += usage.getInputTokens();
                if (usage.getOutputTokens() != null) tokens[1] += usage.getOutputTokens();
            });
            SubAgentSessionResult result = SubAgentSessionResult.success(text, tokens[0], tokens[1]);

            if (LOG_ENABLE) {
                log.info("--- 子Agent结束 ---");
                log.info("子Agent执行结果: {}", result.getResult());
                log.info(result.formatTokenUsage());
            }

            return result;
        } catch (Exception e) {
            // 捕获异常并记录错误日志
            String errorMsg = "子Agent执行错误: " + e.getMessage();
            if (LOG_ENABLE) {
                log.error(errorMsg, e);
            }
            return SubAgentSessionResult.error(errorMsg);
        }
    }

    /**
     * 执行子Agent任务
     *
     * @param provider LLM 服务提供方（协议中立），用于与AI模型交互
     * @param model 使用的AI模型名称
     * @param input 子Agent的输入参数，包含任务提示词等信息
     * @return 子Agent执行结果，如果出错则返回错误信息
     */
    public static String executeSubAgent(LlmProvider provider, String model, SubAgentInput input) {
        SubAgentSessionResult result = executeSubAgentWithTokenUsage(provider, model, input);
        if (LOG_ENABLE) {
            log.info(result.formatTokenUsage());
        }
        return result.getResult();
    }

    /**
     * 执行子Agent任务（使用默认配置）
     *
     * @param input 子Agent的输入参数，包含任务提示词等信息
     * @return 子Agent执行结果，如果出错则返回错误信息
     */
    public static String executeSubAgent(SubAgentInput input) {
        // 使用默认配置创建协议中立的 Provider
        LlmProvider provider = LlmProviders.create();
        return executeSubAgent(provider, MODEL, input);
    }

    /**
     * 执行子Agent任务（使用默认配置，带 Token 统计）
     *
     * @param input 子Agent的输入参数，包含任务提示词等信息
     * @return 包含执行结果和 Token 使用情况的 SubAgentResult
     */
    public static SubAgentSessionResult executeSubAgentWithTokenUsage(SubAgentInput input) {
        // 使用默认配置创建协议中立的 Provider
        LlmProvider provider = LlmProviders.create();
        return executeSubAgentWithTokenUsage(provider, MODEL, input);
    }
}