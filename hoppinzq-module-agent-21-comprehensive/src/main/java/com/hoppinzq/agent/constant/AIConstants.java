package com.hoppinzq.agent.constant;

import com.fasterxml.jackson.databind.ObjectMapper;

import java.io.File;

/**
 * 一些常量
 * @author hoppinzq
 */
public class AIConstants {
    //协议实现：openai（默认）或 anthropic，见 client/LlmProviders
    public static final String PROVIDER = "openai";
    //OpenAI 兼容地址（DeepSeek）或者代理地址 必填；SDK 会在其后拼接 /chat/completions
    public static final String OPENAI_BASE_URL = "https://api.deepseek.com";
    //Anthropic 兼容地址（DeepSeek）或者代理地址 必填；SDK 会在其后拼接 /v1/messages
    public static final String ANTHROPIC_BASE_URL = "https://api.deepseek.com/anthropic";
    //API KEY 必填（两个端点通用）
    public static final String API_KEY = System.getenv("DEEPSEEK_API_KEY");
    //模型名称 必填
    public static final String MODEL = "deepseek-v4-flash";

    //最大token数量
    public static final int MAX_TOKENS = 12500;
    //采样温度（teammate 循环等使用）
    public static final double TEMPERATURE = 0.5;
    public static final long TIMEOUT = 5 * 60;
    public static final int MAX_RETRIES = 5;

    public static final ObjectMapper OBJECT_MAPPER = new ObjectMapper();
    public static final String JSON_FAIL = "{\"error\": \"json序列化失败\"}";

    //是否开启打印日志，MCP stdio不允许打印日志，如果你拿去改造为MCP，请注意！
    public static final Boolean LOG_ENABLE = false;
//是否静默：true 时不打印工具调用/结果/拦截等过程噪声（只保留 AI 回复、错误与警告）。
//跑长任务/批处理时开启；教学演示保持 false 以便看到循环内部。
public static final boolean QUIET_ENABLE = false;

    //路径限制模式：true=允许任意绝对路径（关闭安全沙箱），false=只允许 ROOT 范围内的路径
    //建议本地开发环境设为 true，生产环境设为 false
    public static final Boolean UNRESTRICTED_PATH_MODE = true;
    //是否开启扩展思考（Claude thinking / DeepSeek reasoning），由 Provider 映射为各自协议参数
    public static final boolean THINK_ENABLED = false;
    //扩展思考 token 预算（仅 Anthropic 协议使用）
    public static final int THINK_BUDGET_TOKENS = 10000;

//单次任务循环（runTask）的最大迭代轮次：子智能体/定时任务等无会话场景的硬闸，防止无限循环烧 token
public static final int SUBTASK_MAX_ITERATIONS = 30;



    public static final String MODULE_NAME = "hoppinzq-module-agent-21-comprehensive";
    // 工作目录
    public static final String ROOT = System.getProperty("user.dir") + File.separator + MODULE_NAME;
//运行环境提示（参考 Python s01 的 ENVIRONMENT_PROMPT）：告知模型当前 shell 环境与工作目录，
//追加在模块系统提示之后——Windows 上不说明 shell 类型，模型会高频输出 ls / rm 等 Unix 命令。
//内核 chatMessage 与子代理 SubAgentRunner 共用这一份，避免文案双份漂移。
public static final String ENVIRONMENT_PROMPT =
        "\n\n[运行环境] 工作目录: " + ROOT + "。"
                + (System.getProperty("os.name", "").toLowerCase().contains("win")
                        ? "bash 工具在 Windows 上通过 cmd.exe 执行：请使用 cmd 语法，而不是 Unix Bash 或 PowerShell 语法"
                        : "bash 工具使用系统 shell（Unix-like）")
                + " 优先直接行动解决问题（Act, don't explain）。";
    public static final String WORKTREES_DIR_NAME = ".worktrees";
    public static final String WORKTREES_DIR = ROOT + File.separator + WORKTREES_DIR_NAME;

    // skills 目录（SkillLoader 从 classpath 加载）
    public static final String SKILL_PATH = "skills";
    // 上下文压缩阈值
    public static final int TOKEN_THRESHOLD = 20000;
    public static final String TRANSCRIPT_DIR = ROOT + File.separator + ".transcripts";
    public static final int KEEP_RECENT = 10;

    // ========================= ContextCompactor 压缩策略常量 =========================
    // L1 snip_compact：消息数超过该值时裁掉中段
    public static final int MAX_MESSAGES = 50;
    // L1 snip_compact：头部保留的消息条数
    public static final int KEEP_HEAD = 3;
    // L3 tool_result_budget：单条消息总字节数超过该值时持久化大输出
    public static final int MAX_BYTES_PER_MESSAGE = 200_000;
    // L3 tool_result_budget：单个工具结果超过该字节数才持久化到磁盘
    public static final int PERSIST_THRESHOLD = 30000;
}
