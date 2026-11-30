package com.hoppinzq.agent.tool;

import com.fasterxml.jackson.databind.node.ObjectNode;
import com.hoppinzq.agent.tool.schema.*;
import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;

import static com.hoppinzq.agent.constant.AIConstants.OBJECT_MAPPER;
import com.hoppinzq.agent.tool.schema.GlobInput;

/**
 * ToolDefinition 工具定义类（cron 模块本地副本）。
 * <p>
 * 与 module-02 的差异：新增 3 个 cron 工具定义（schedule_cron / list_crons / cancel_cron）。
 *
 * @author hoppinzq
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
@Builder
public class ToolDefinition {
    private String name;
    private String description;
    /** 协议中立的 JSON Schema（type/properties/required），由 Provider 转为各自 SDK 类型 */
    private ObjectNode inputSchema;

    private Class<?> type;
    private Function<String, String> function;
    private TypedToolInvoker typedInvoker;

    @FunctionalInterface
    public interface TypedToolFunction<T> {
        String apply(T input) throws Exception;
    }

    @FunctionalInterface
    public interface TypedToolInvoker {
        String apply(Object input) throws Exception;
    }

    public ToolDefinition(String name, String description, ObjectNode inputSchema, Class<?> type, Function<String, String> function) {
        this.name = name;
        this.description = description;
        this.inputSchema = inputSchema;
        this.type = type;
        this.function = function;
        this.typedInvoker = null;
    }

    public <T> ToolDefinition(String name, String description, ObjectNode inputSchema, Class<T> type, TypedToolFunction<T> typedFunction) {
        this.name = name;
        this.description = description;
        this.inputSchema = inputSchema;
        this.type = type;
        this.function = null;
        this.typedInvoker = input -> typedFunction.apply(type.cast(input));
    }

    /**
     * 创建协议中立的 InputSchema（JSON Schema：type/properties/required），
     * 由 Provider 实现类负责转为各自 SDK 的 schema 类型。
     */
    public static ObjectNode createInputSchema(Map<String, Object> properties, List<String> required) {
        ObjectNode schema = OBJECT_MAPPER.createObjectNode();
        schema.put("type", "object");
        schema.set("properties", OBJECT_MAPPER.valueToTree(properties));
        if (required != null && !required.isEmpty()) {
            schema.set("required", OBJECT_MAPPER.valueToTree(required));
        }
        return schema;
    }

    public static ToolDefinition BashDefinition = new ToolDefinition(
            "bash",
            "执行 Shell 命令并返回其输出结果。适用于需要运行各种 Shell 命令的场景，可用于文件操作、程序执行、系统信息查询等多种任务。比如：如果用户让你打开网站，直接使用 start [url]；你要进入目录，如果返回系统找不到指定的路径，则尝试一下绝对路径。始终记住，你处于 " + System.getProperty("os.name").toLowerCase() + " 操作系统。"
                    + "列目录或按模式查找文件，优先使用 glob 工具（输出干净、可直接过滤）；确需用命令时，Windows 用 dir /b、Unix 用 ls -1，"
                    + "避免卷标、目录统计头部等噪声占用上下文。",
            createInputSchema(
                    Map.of(
                            "command", createProperty("string", "要执行的命令字符串。"),
                            "type", createProperty("string", "命令类型，可选值：cmd（Windows CMD）、powershell（Windows PowerShell）、bash（Linux/Mac）。如不指定，系统将根据操作系统自动选择。")
                    ),
                    List.of("command", "type")
            ),
            BashInput.class,
            Tools::executeBash
    );

public static ToolDefinition GlobDefinition = new ToolDefinition(
            "glob",
            "使用glob模式查找匹配的文件和目录。\n\n支持通配符匹配文件路径，类似Python的glob.glob()功能。\n支持的glob模式：\n- *: 匹配当前目录下所有文件和目录\n- *.ext: 匹配当前目录下所有.ext文件\n- **/*.ext: 递归匹配所有.ext文件\n- test_*.py: 匹配以test_开头的Python文件\n- */: 只匹配目录\n\n列目录或按模式查找文件时优先使用本工具（而不是 bash 的 dir / ls），输出更干净、可直接过滤。",
            createInputSchema(
                    Map.of(
                            "pattern", createProperty("string", "Glob匹配模式，支持通配符。例如：*.java, **/*.json, test_*.py")
                    ),
                    List.of("pattern")
            ),
            GlobInput.class,
            Tools::glob
    );

    public static ToolDefinition ReadFileDefinition = new ToolDefinition(
            "read_file",
            "读取指定相对文件路径的内容。适用于需要查看文件内容的场景，支持查看各种类型文件的完整内容。请注意，此工具仅用于文件，不可用于目录。",
            createInputSchema(
                    Map.of("path", createProperty("string", "工作目录中文件的相对路径。")),
                    List.of("path")
            ),
            ReadFileInput.class,
            Tools::readFile
    );

    public static ToolDefinition WriteFileDefinition = new ToolDefinition(
            "write_file",
            "将内容写入文件。如果文件不存在，则创建该文件。",
            createInputSchema(
                    Map.of(
                            "path", createProperty("string", "文件的路径"),
                            "content", createProperty("string", "要写入的内容")
                    ),
                    List.of("path", "content")
            ),
            WriteFileInput.class,
            Tools::writeFile
    );

    public static ToolDefinition EditFileDefinition = new ToolDefinition(
            "edit_file",
            "编辑文本文件。\n\n将指定文件中的'oldStr'替换为'newStr'。请注意，'oldStr'和'newStr'必须不同。\n若指定路径的文件不存在，则会自动创建该文件。",
            createInputSchema(
                    Map.of(
                            "path", createProperty("string", "文件的路径"),
                            "oldStr", createProperty("string", "要搜索的文本\n必须完全匹配，并且只能有一个完全匹配"),
                            "newStr", createProperty("string", "替换oldStr的文本")
                    ),
                    List.of()
            ),
            EditFileInput.class,
            Tools::editFile
    );

public static ToolDefinition ListFilesDefinition = new ToolDefinition(
            "list_files",
            "列出指定目录下的所有文件和子目录（递归遍历）。可按扩展名筛选，用于了解项目结构。",
            createInputSchema(
                    Map.of(
                            "path", createProperty("string", "可选：要列出内容的目录路径（相对工作目录），空则使用工作目录。"),
                            "fileType", createProperty("string", "可选：按文件扩展名筛选（例如 java、md）。")
                    ),
                    List.of()
            ),
            ListFilesInput.class,
            Tools::listFiles
    );

    public static ToolDefinition ContentSearchDefinition = new ToolDefinition(
            "content_search",
            "使用ripgrep (rg)搜索代码或文本。\n\n适用于查找代码库中的代码片段、函数定义、变量使用情况或任何文本内容。\n支持按正则表达式、文件类型或目录进行精准搜索。",
            createInputSchema(
                    Map.of(
                            "pattern", createProperty("string", "要查找的文本内容或内容的正则表达式。"),
                            "path", createProperty("string", "可选搜索路径（文件或目录）。"),
                            "fileType", createProperty("string", "可选的文件扩展名，用于限制搜索范围（例如，'md'、'java'、'txt'）。"),
                            "caseSensitive", createProperty("boolean", "搜索是否应区分大小写（默认值：false）。")
                    ),
                    List.of("pattern")
            ),
            ContentSearchInput.class,
            Tools::searchContent
    );

    // ========================= cron 工具 =========================

    public static ToolDefinition ScheduleCronDefinition = new ToolDefinition(
            "schedule_cron",
            "调度一个定时任务。命中 5 字段 cron 表达式（min hour day-of-month month day-of-week）时，把 prompt 作为新的用户消息注入 agent。\n" +
                    "示例：\n" +
                    "- 每 2 分钟跑一次：*/2 * * * *\n" +
                    "- 每天 9:30：30 9 * * *\n" +
                    "- 每周一 9 点：0 9 * * 1\n" +
                    "recurring=false 表示只触发一次（one-shot）；durable=true 表示进程重启后仍然有效。",
            createInputSchema(
                    Map.of(
                            "cron", createProperty("string", "5 字段 cron 表达式，例如 '*/2 * * * *'."),
                            "prompt", createProperty("string", "触发时要注入的 prompt。"),
                            "recurring", createProperty("boolean", "是否周期触发，默认 true。"),
                            "durable", createProperty("boolean", "是否持久化到 .scheduled_tasks.json，默认 false。")
                    ),
                    List.of("cron", "prompt")
            ),
            CronScheduleInput.class,
            Tools::scheduleCron
    );

    public static ToolDefinition ListCronsDefinition = new ToolDefinition(
            "list_crons",
            "列出当前所有已注册的 cron 任务（id、cron、prompt、recurring、durable、lastFire、nextFire）。无需参数。",
            createInputSchema(
                    Map.of(),
                    List.of()
            ),
            Map.class,
            Tools::listCrons
    );

    public static ToolDefinition CancelCronDefinition = new ToolDefinition(
            "cancel_cron",
            "按 id 取消一个已注册的 cron 任务。",
            createInputSchema(
                    Map.of("id", createProperty("string", "要取消的任务 id（来自 list_crons）")),
                    List.of("id")
            ),
            CronCancelInput.class,
            Tools::cancelCron
    );

    // ========================= background 工具 =========================

    public static ToolDefinition BashBackgroundDefinition = new ToolDefinition(
            "bash_background",
            "在后台执行 shell 命令，立即返回占位结果（task_id），不阻塞当前工作。\n" +
                    "命令结束后，结果会在下一轮以 <后台任务结果> 通知的形式注入对话。\n" +
                    "适合安装依赖、跑长测试等耗时操作：发起后可继续做别的事，用 check_background 查询进度。",
            createInputSchema(
                    Map.of("command", createProperty("string", "要后台执行的命令")),
                    List.of("command")
            ),
            BashBackgroundInput.class,
            Tools::runBashBackground
    );

    public static ToolDefinition CheckBackgroundDefinition = new ToolDefinition(
            "check_background",
            "查询后台任务状态与输出。不传 task_id 时列出全部后台任务。",
            createInputSchema(
                    Map.of("task_id", createProperty("string", "后台任务 id（可选，来自 bash_background 的返回）")),
                    List.of()
            ),
            BackgroundCheckInput.class,
            Tools::checkBackground
    );

    // ========================= teams 工具 =========================

    public static ToolDefinition SpawnTeammateDefinition = new ToolDefinition(
            "spawn_teammate",
            "启动一个 teammate 线程，它会进入自己的 LLM 循环。teammate 通过共享 mailbox 与 lead 通信。",
            createInputSchema(
                    Map.of(
                            "name", createProperty("string", "teammate 的名字，mailbox 文件名与之对应"),
                            "role", createProperty("string", "teammate 的角色描述，如 'refactor'、'reviewer'"),
                            "prompt", createProperty("string", "启动时交给 teammate 的初始 prompt")
                    ),
                    List.of("name", "role")
            ),
            SpawnTeammateInput.class,
            Tools::spawnTeammate
    );

    public static ToolDefinition SendMessageDefinition = new ToolDefinition(
            "send_message",
            "向另一个成员（lead 或其它 teammate）发消息。teammate 调用时 from 自动设为自身名字；lead 调用时 from=lead。" +
                    "type 可选：message（默认）、plan_approval_request。",
            createInputSchema(
                    Map.of(
                            "to", createProperty("string", "接收方名字（lead 或 teammate 名字）"),
                            "content", createProperty("string", "消息正文。若 type=plan_approval_request，请放 JSON 字符串 {requestId, plan}"),
                            "type", createProperty("string", "消息类型，默认 message；可选 plan_approval_request")
                    ),
                    List.of("to", "content")
            ),
            SendMessageInput.class,
            Tools::sendMessage
    );

    public static ToolDefinition CheckInboxDefinition = new ToolDefinition(
            "check_inbox",
            "读取并清空 lead 自己的 mailbox，返回当前所有未读消息。",
            createInputSchema(
                    Map.of(),
                    List.of()
            ),
            Map.class,
            Tools::checkInbox
    );

    // ========================= protocol 工具 =========================

    public static ToolDefinition RequestShutdownDefinition = new ToolDefinition(
            "request_shutdown",
            "向某个 teammate 发送 shutdown_request，请求其退出。teammate 收到后会回 shutdown_response 并结束线程。",
            createInputSchema(
                    Map.of("teammate", createProperty("string", "要关闭的 teammate 名字")),
                    List.of("teammate")
            ),
            ShutdownRequestInput.class,
            Tools::requestShutdown
    );

    public static ToolDefinition RequestPlanDefinition = new ToolDefinition(
            "request_plan",
            "请求某个 teammate 提交方案。本质是向 teammate 发一条 message（默认正文 '请提交你的计划'）。",
            createInputSchema(
                    Map.of(
                            "teammate", createProperty("string", "目标 teammate 名字"),
                            "plan", createProperty("string", "可选，给 teammate 的提示文本")
                    ),
                    List.of("teammate")
            ),
            RequestPlanInput.class,
            Tools::requestPlan
    );

    public static ToolDefinition ReviewPlanDefinition = new ToolDefinition(
            "review_plan",
            "审批 teammate 提交的方案（对应一个 requestId）。approved=true 表示通过，false 表示驳回。" +
                    "审批结果会通过 plan_approval_response 消息回送给该 teammate。",
            createInputSchema(
                    Map.of(
                            "requestId", createProperty("string", "plan_approval_request 的 id"),
                            "approved", createProperty("boolean", "是否通过，默认 false"),
                            "comment", createProperty("string", "可选，审批意见")
                    ),
                    List.of("requestId", "approved")
            ),
            ReviewPlanInput.class,
            Tools::reviewPlan
    );

    // ========================= task 工具 =========================

    public static ToolDefinition CreateTaskDefinition = new ToolDefinition(
            "create_task",
            "创建一个新任务。任务会被 teammates 的自主认领机制（IdlePoller）自动发现并认领。",
            createInputSchema(
                    Map.of(
                            "subject", createProperty("string", "任务标题。"),
                            "description", createProperty("string", "任务描述。")
                    ),
                    List.of("subject")
            ),
            TaskCreateInput.class,
            Tools::createTask
    );

    public static ToolDefinition ListTasksDefinition = new ToolDefinition(
            "list_tasks",
            "列出所有任务（含状态和依赖）。",
            createInputSchema(Map.of(), List.of()),
            Map.class,
            Tools::listTasks
    );

    public static ToolDefinition GetTaskDefinition = new ToolDefinition(
            "get_task",
            "获取单个任务详情。",
            createInputSchema(
                    Map.of("taskId", createProperty("integer", "任务 id。")),
                    List.of("taskId")
            ),
            TaskGetInput.class,
            Tools::getTask
    );

    public static ToolDefinition ClaimTaskDefinition = new ToolDefinition(
            "claim_task",
            "认领一个任务（设置 owner + in_progress 状态）。仅 teammate 可调用。",
            createInputSchema(
                    Map.of("taskId", createProperty("integer", "要认领的任务 id。")),
                    List.of("taskId")
            ),
            TaskClaimInput.class,
            Tools::claimTask
    );

    public static ToolDefinition CompleteTaskDefinition = new ToolDefinition(
            "complete_task",
            "将任务标记为完成。",
            createInputSchema(
                    Map.of("taskId", createProperty("integer", "要完成的任务 id。")),
                    List.of("taskId")
            ),
            TaskClaimInput.class,
            Tools::completeTask
    );

    // ========================= worktree 工具 =========================

    public static ToolDefinition CreateWorktreeDefinition = new ToolDefinition(
            "create_worktree",
            "创建一个 git worktree（分支 wt/<name> 挂到 .worktrees/<name> 目录），并可选绑定到某个 task。" +
                    "teammate 认领带 worktree 的 task 后会自动把 cwd 切到该目录。",
            createInputSchema(
                    Map.of(
                            "name", createProperty("string", "worktree 名字（也是分支名 wt/<name>）"),
                            "taskId", createProperty("integer", "可选：要绑定的 task id")
                    ),
                    List.of("name")
            ),
            CreateWorktreeInput.class,
            Tools::createWorktree
    );

    public static ToolDefinition RemoveWorktreeDefinition = new ToolDefinition(
            "remove_worktree",
            "移除一个 worktree。discard=true（默认）时连同分支一起删除；discard=false 仅从 git worktree 索引中移除。",
            createInputSchema(
                    Map.of(
                            "name", createProperty("string", "worktree 名字"),
                            "discard", createProperty("boolean", "是否连同分支删除，默认 true")
                    ),
                    List.of("name")
            ),
            RemoveWorktreeInput.class,
            Tools::removeWorktree
    );

    public static ToolDefinition KeepWorktreeDefinition = new ToolDefinition(
            "keep_worktree",
            "标记某个 worktree 为 keep：完成后不自动清理。教学版仅记录日志，实际清理由 remove_worktree 显式调用。",
            createInputSchema(
                    Map.of("name", createProperty("string", "worktree 名字")),
                    List.of("name")
            ),
            KeepWorktreeInput.class,
            Tools::keepWorktree
    );

    // ========================= mock MCP 工具 =========================

    public static ToolDefinition ConnectMcpDefinition = new ToolDefinition(
            "connect_mcp",
            "连接一个 mock MCP server（教学版，进程内 mock）。可选 server：docs（文档搜索）、deploy（部署）。" +
                    "连接后该 server 的工具按 mcp__<server>__<tool> 前缀暴露给 LLM。",
            createInputSchema(
                    Map.of("server", createProperty("string", "要连接的 server 名：docs / deploy")),
                    List.of("server")
            ),
            ConnectMcpInput.class,
            Tools::connectMcp
    );

    // 下面是 connect 之后可用的 mock MCP 工具（前缀 mcp__<server>__<tool>，避免命名冲突）
    public static ToolDefinition McpDocsSearchDefinition = new ToolDefinition(
            "mcp__docs__search",
            "(readOnly) docs server：在 mock 文档库里按 query 搜索。",
            createInputSchema(
                    Map.of("query", createProperty("string", "搜索关键词")),
                    List.of("query")
            ),
            String.class,
            (java.util.function.Function<String, String>) input -> Tools.mcpCall("mcp__docs__search", input)
    );

    public static ToolDefinition McpDocsGetVersionDefinition = new ToolDefinition(
            "mcp__docs__get_version",
            "(readOnly) docs server：返回 mock 文档库版本号。",
            createInputSchema(Map.of(), List.of()),
            String.class,
            (java.util.function.Function<String, String>) input -> Tools.mcpCall("mcp__docs__get_version", input)
    );

    public static ToolDefinition McpDeployStatusDefinition = new ToolDefinition(
            "mcp__deploy__status",
            "(readOnly) deploy server：查询当前部署状态。",
            createInputSchema(Map.of(), List.of()),
            String.class,
            (java.util.function.Function<String, String>) input -> Tools.mcpCall("mcp__deploy__status", input)
    );

    public static ToolDefinition McpDeployRunDefinition = new ToolDefinition(
            "mcp__deploy__run",
            "(destructive) deploy server：触发一次部署。需要 env 字段。",
            createInputSchema(
                    Map.of("env", createProperty("string", "目标环境，如 staging / production")),
                    List.of("env")
            ),
            String.class,
            (java.util.function.Function<String, String>) input -> Tools.mcpCall("mcp__deploy__run", input)
    );

    public static Map<String, Object> createProperty(String type, String description) {
        Map<String, Object> property = new HashMap<>();
        property.put("type", type);
        property.put("description", description);
        return property;
    }

    public String invoke(Object convertedInput) throws Exception {
        if (typedInvoker != null) {
            return typedInvoker.apply(convertedInput);
        }
        if (function != null) {
            if (convertedInput instanceof String) {
                return function.apply((String) convertedInput);
            }
            return function.apply(OBJECT_MAPPER.writeValueAsString(convertedInput));
        }
        throw new IllegalStateException("没有该工具的处理方法: " + name);
    }
}
