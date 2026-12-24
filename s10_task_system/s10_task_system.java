import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.Charset;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.security.SecureRandom;
import java.time.Duration;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Scanner;
import java.util.Set;
import java.util.concurrent.TimeUnit;
import java.util.function.Function;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

/**
 * s10_task_system —— 大目标拆成小任务，排好序，持久化
 *
 * <p>s05 的 todo_write 只是模型手里的一张内存清单：每项只有内容和状态，活在当前会话里。
 * 一旦目标跨会话、有先后依赖、或者要分给多个执行者，平面清单就不够用了。
 * 本章把计划搬出上下文，落到磁盘目录 {@code .tasks/}：
 * <pre>
 *     .tasks/
 *       task_a1b2c3d4.json  {"status":"completed","blockedBy":[]}
 *       task_e5f6a7b8.json  {"status":"pending",  "blockedBy":["task_a1b2c3d4"]}
 *       task_11223344.json  {"status":"pending",  "blockedBy":["task_e5f6a7b8"]}
 * </pre>
 * 每个任务是一个独立 JSON 文件，带 {@code blockedBy} 依赖边、三态状态机
 * （pending → in_progress → completed）和 {@code owner}。所有任务拼成一张 DAG，
 * "现在能做什么"不再靠模型猜，而是由依赖拓扑算出来：待处理且前置全部完成 = 就绪。
 *
 * <p><b>为什么是文件而不是内存列表：</b>上下文会被压缩重写、进程会重启、多个智能体
 * 需要看见同一块任务板；磁盘文件三件事同时满足，而且人可以直接打开检查、手工修。
 * 内存里的清单只能回答"还有哪些没做"，文件里的任务图能回答"现在能干哪个、谁在干、
 * 干完之后会解锁谁"。
 *
 * <p><b>为什么依赖要两阶段建立：</b>模型可能在一轮回复里同时发出多个 task_create，
 * 这些同级调用在任何一个结果产生前就已经确定，所以创建时拿不到彼此的 ID。工作法是
 * 先创建全部节点、拿到运行时 ID，再用 task_update 补依赖边。
 *
 * <p><b>为什么章与章之间刻意重复：</b>Cfg / Block / Msg / Llm / agentLoop / REPL 全部
 * 原样内联自 s01，不 import 任何共享包。打开这一个文件即可从头读到尾、单独运行；
 * 重复是代价最小的一种清晰。
 *
 * <p>运行：
 * <pre>
 *     bin/run.sh s10_task_system              # Linux / macOS / Git Bash
 *     DEEPSEEK_API_KEY=xxx bin/run.sh s10_task_system
 * </pre>
 * 配置读环境变量，也可写在仓库根 .env（见 .env.example）：
 * PROVIDER / BASE_URL / API_KEY / MODEL。
 *
 * <p>示例提示词：把"写一个数字猜谜游戏"拆成 3 个有依赖关系的任务并依次完成
 * <p>示例提示词：列出任务板，并告诉我哪些任务现在就可以开始
 *
 * @author hoppinzq
 */
public class s10_task_system {

    // ==================================================================
    // 0. 配置：环境变量优先，其次 .env 文件，最后给 DeepSeek 双端点默认值
    // ==================================================================

    /** 一次运行所需的全部配置。刻意做成普通类而不是常量表：配置是"运行时才知道的事"。 */
    static final class Cfg {
        final String provider;   // "openai" | "anthropic"
        final String baseUrl;
        final String apiKey;
        final String model;

        Cfg(String provider, String baseUrl, String apiKey, String model) {
            this.provider = provider;
            this.baseUrl = baseUrl;
            this.apiKey = apiKey;
            this.model = model;
        }

        static Cfg load() {
            Map<String, String> dotEnv = loadDotEnv();
            String provider = pick(dotEnv, "PROVIDER", "openai");
            // 默认端点沿用本仓库一贯的 DeepSeek 双协议入口：OpenAI 兼容 + Anthropic 兼容。
            String baseUrl = pick(dotEnv, "BASE_URL",
                    provider.equals("anthropic")
                            ? "https://api.deepseek.com/anthropic"
                            : "https://api.deepseek.com");
            String apiKey = firstNonEmpty(
                    pick(dotEnv, "API_KEY", ""),
                    pick(dotEnv, "DEEPSEEK_API_KEY", ""),
                    pick(dotEnv, provider.equals("anthropic") ? "ANTHROPIC_API_KEY" : "OPENAI_API_KEY", ""));
            if (apiKey.isEmpty()) {
                throw new IllegalStateException(
                        "缺少 API key：请设置环境变量 API_KEY / DEEPSEEK_API_KEY，或在 .env 中配置（参考 .env.example）");
            }
            String model = pick(dotEnv, "MODEL", "deepseek-v4-flash");
            return new Cfg(provider, baseUrl, apiKey, model);
        }

        /** 环境变量 > .env > 默认值。 */
        private static String pick(Map<String, String> dotEnv, String key, String def) {
            String v = System.getenv(key);
            if (v != null && !v.isBlank()) return v.trim();
            v = dotEnv.get(key);
            if (v != null && !v.isBlank()) return v.trim();
            return def;
        }

        /** 极简 .env 解析：KEY=VALUE，# 注释，不处理引号转义——够用即可。 */
        private static Map<String, String> loadDotEnv() {
            Path p = Path.of(".env");
            if (!Files.exists(p)) return Map.of();
            try {
                return Files.readAllLines(p).stream()
                        .map(String::trim)
                        .filter(l -> !l.isEmpty() && !l.startsWith("#") && l.contains("="))
                        .collect(Collectors.toMap(
                                l -> l.substring(0, l.indexOf('=')).trim(),
                                l -> l.substring(l.indexOf('=') + 1).trim(),
                                (a, b) -> a));
            } catch (IOException e) {
                return Map.of();
            }
        }

        private static String firstNonEmpty(String... vs) {
            for (String v : vs) if (!v.isEmpty()) return v;
            return "";
        }
    }

    // ==================================================================
    // 1. 消息模型：用与协议无关的 Block/Msg 表示，序列化时才分叉成两种线格式
    // ==================================================================

    /** 内容块：一段文本、一次工具调用请求（tool_use）、或一次工具结果（tool_result）。 */
    static final class Block {
        final String type;          // text | tool_use | tool_result
        final String text;          // text / tool_result 的文本内容
        final String id;            // tool_use 的调用 id
        final String toolUseId;     // tool_result 回填的目标 id
        final String name;          // tool_use 的工具名
        final JsonNode input;       // tool_use 的入参（已解析的 JSON）

        private Block(String type, String text, String id, String toolUseId, String name, JsonNode input) {
            this.type = type; this.text = text; this.id = id;
            this.toolUseId = toolUseId; this.name = name; this.input = input;
        }

        static Block text(String t) { return new Block("text", t, null, null, null, null); }
        static Block toolUse(String id, String name, JsonNode input) {
            return new Block("tool_use", null, id, null, name, input);
        }
        static Block toolResult(String toolUseId, String content) {
            return new Block("tool_result", content, null, toolUseId, null, null);
        }
    }

    /** 一条消息 = 角色 + 若干内容块。assistant 消息只可能是 text/tool_use。 */
    static final class Msg {
        final String role;               // user | assistant
        final List<Block> blocks;

        Msg(String role, List<Block> blocks) { this.role = role; this.blocks = blocks; }

        static Msg userText(String t) { return new Msg("user", List.of(Block.text(t))); }
        static Msg userBlocks(List<Block> bs) { return new Msg("user", bs); }
        static Msg assistant(List<Block> bs) { return new Msg("assistant", bs); }
    }

    // ==================================================================
    // 2. 双协议 LLM 客户端：构造请求、发送、把响应解析成 Block
    // ==================================================================

    static final class Llm {
        private static final ObjectMapper OM = new ObjectMapper();
        private static final HttpClient HTTP = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(30)).build();

        private final Cfg cfg;
        private final boolean anthropic;
        private final String system;

        Llm(Cfg cfg, String system) {
            this.cfg = cfg;
            this.anthropic = "anthropic".equalsIgnoreCase(cfg.provider);
            this.system = system;
        }

        /** 发一轮请求，拿到原始 JSON 响应。非 2xx 直接带响应体抛错——教学代码不静默吞错。 */
        JsonNode chat(List<Msg> messages) {
            ObjectNode req = OM.createObjectNode();
            ArrayNode msgs = OM.createArrayNode();
            ArrayNode tools = OM.createArrayNode();
            if (anthropic) {
                req.put("model", cfg.model).put("system", system).put("max_tokens", 8000);
                for (Msg m : messages) appendAnthropic(msgs, m);
                for (String[] t : TOOL_SPECS) {
                    ObjectNode tool = OM.createObjectNode();
                    tool.put("name", t[0]).put("description", t[1]);
                    tool.set("input_schema", OM.valueToTree(jsonOrNull(t[2])));
                    tools.add(tool);
                }
            } else {
                req.put("model", cfg.model).put("max_tokens", 8000);
                msgs.add(OM.createObjectNode().put("role", "system").put("content", system));
                for (Msg m : messages) appendOpenai(msgs, m);
                for (String[] t : TOOL_SPECS) {
                    ObjectNode fn = OM.createObjectNode();
                    fn.put("name", t[0]).put("description", t[1])
                      .set("parameters", OM.valueToTree(jsonOrNull(t[2])));
                    tools.add(OM.createObjectNode().put("type", "function").set("function", fn));
                }
            }
            req.set("messages", msgs);
            req.set("tools", tools);

            String url = cfg.baseUrl + (anthropic ? "/v1/messages" : "/chat/completions");
            HttpRequest.Builder builder = HttpRequest.newBuilder(URI.create(url))
                    .timeout(Duration.ofSeconds(180))
                    .header("content-type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofString(req.toString(), java.nio.charset.StandardCharsets.UTF_8));
            if (anthropic) {
                builder.header("x-api-key", cfg.apiKey).header("anthropic-version", "2023-06-01");
            } else {
                builder.header("authorization", "Bearer " + cfg.apiKey);
            }
            try {
                HttpResponse<String> resp = HTTP.send(builder.build(), HttpResponse.BodyHandlers.ofString());
                if (resp.statusCode() / 100 != 2) {
                    throw new IOException("HTTP " + resp.statusCode() + ": "
                            + abbrev(resp.body(), 500));
                }
                return OM.readTree(resp.body());
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new RuntimeException("请求被中断", e);
            } catch (IOException e) {
                throw new RuntimeException("LLM 请求失败: " + e.getMessage(), e);
            }
        }

        /** 把 assistant 响应解析成与协议无关的 Block 列表。 */
        List<Block> parseAssistant(JsonNode resp) {
            List<Block> out = new ArrayList<>();
            if (anthropic) {
                for (JsonNode b : resp.path("content")) {
                    String type = b.path("type").asText();
                    if ("text".equals(type) && !b.path("text").asText().isEmpty()) {
                        out.add(Block.text(b.path("text").asText()));
                    } else if ("tool_use".equals(type)) {
                        out.add(Block.toolUse(b.path("id").asText(), b.path("name").asText(), b.path("input")));
                    }
                }
            } else {
                JsonNode message = resp.path("choices").path(0).path("message");
                String content = message.path("content").asText("");
                if (!content.isEmpty()) out.add(Block.text(content));
                for (JsonNode c : message.path("tool_calls")) {
                    JsonNode fn = c.path("function");
                    out.add(Block.toolUse(c.path("id").asText(), fn.path("name").asText(),
                            jsonOrNull(fn.path("arguments").asText("{}"))));
                }
            }
            return out;
        }

        // -- 序列化：同一个 Msg 写成两种线格式 --------------------------------

        /** Anthropic：一条 user 消息可以携带多个 tool_result 内容块，assistant 原样带块。 */
        private static void appendAnthropic(ArrayNode arr, Msg m) {
            ObjectNode msg = OM.createObjectNode().put("role", m.role);
            ArrayNode content = OM.createArrayNode();
            for (Block b : m.blocks) {
                ObjectNode part = OM.createObjectNode();
                switch (b.type) {
                    case "text" -> { part.put("type", "text").put("text", b.text); }
                    case "tool_use" -> {
                        part.put("type", "tool_use").put("id", b.id).put("name", b.name).set("input", b.input);
                    }
                    case "tool_result" -> {
                        part.put("type", "tool_result").put("tool_use_id", b.toolUseId).put("content", b.text);
                    }
                    default -> { continue; }
                }
                content.add(part);
            }
            msg.set("content", content);
            arr.add(msg);
        }

        /**
         * OpenAI：assistant 的工具调用是顶层 tool_calls 数组；每个 tool_result 是一条独立的
         * role=tool 消息（必须紧跟在发起调用的 assistant 之后）。一条内部 Msg 因此可能
         * 展开为多条线上消息——这正是 append 而不是 return 的原因。
         */
        private static void appendOpenai(ArrayNode arr, Msg m) {
            if ("assistant".equals(m.role)) {
                ObjectNode msg = OM.createObjectNode().put("role", "assistant");
                String text = m.blocks.stream().filter(b -> "text".equals(b.type))
                        .map(b -> b.text).collect(Collectors.joining());
                msg.put("content", text.isEmpty() ? null : text);
                List<Block> calls = m.blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
                if (!calls.isEmpty()) {
                    ArrayNode tcs = OM.createArrayNode();
                    for (Block c : calls) {
                        ObjectNode fn = OM.createObjectNode()
                                .put("name", c.name)
                                .put("arguments", c.input == null ? "{}" : c.input.toString());
                        tcs.add(OM.createObjectNode().put("id", c.id).put("type", "function").set("function", fn));
                    }
                    msg.set("tool_calls", tcs);
                }
                arr.add(msg);
            } else {
                // user：纯文本 -> 一条 user；tool_result -> 每条独立 tool 消息
                for (Block b : m.blocks) {
                    if ("text".equals(b.type)) {
                        arr.add(OM.createObjectNode().put("role", "user").put("content", b.text));
                    } else if ("tool_result".equals(b.type)) {
                        arr.add(OM.createObjectNode().put("role", "tool")
                                .put("tool_call_id", b.toolUseId).put("content", b.text));
                    }
                }
            }
        }
    }

    // ==================================================================
    // 3. 工具定义：bash + 任务系统 6 件套。
    //    schema 一份定义，两种导出格式在 Llm 里处理；执行分发表在段 4。
    // ==================================================================

    /** {name, description, inputSchema JSON} —— 后续章节不断往这里加行即可。 */
    private static final String[][] TOOL_SPECS = {
        {"bash", "执行一条 Shell 命令并返回输出。工作目录为当前目录。",
         """
         {"type":"object","properties":{"command":{"type":"string","description":"要执行的命令"}},"required":["command"]}
         """},
        // s10 新增：任务工具。create 先建节点拿到运行时 ID，update 再用这些 ID 连边。
        {"task_create", "创建一个待处理任务，返回运行时生成的唯一 ID（形如 task_xxxxxxxx）。新任务的 blockedBy 为空。",
         """
         {"type":"object","properties":{"subject":{"type":"string","description":"任务标题"},"description":{"type":"string","description":"任务详情与验收标准"}},"required":["subject"]}
         """},
        {"task_update", "给一个尚未开始的任务追加前置依赖。task_id 与 addBlockedBy 中的 ID 都必须来自 task_create 的返回值。",
         """
         {"type":"object","properties":{"task_id":{"type":"string","pattern":"^task_[0-9a-f]{8}$"},"addBlockedBy":{"type":"array","items":{"type":"string","pattern":"^task_[0-9a-f]{8}$"},"minItems":1}},"required":["task_id","addBlockedBy"]}
         """},
        {"task_list", "列出全部任务的当前状态、负责人、依赖，以及现在就可以开始的任务。",
         """
         {"type":"object","properties":{}}
         """},
        {"task_get", "按 ID 读取一个任务的完整 JSON（含 description 与依赖细节）。",
         """
         {"type":"object","properties":{"task_id":{"type":"string","pattern":"^task_[0-9a-f]{8}$"}},"required":["task_id"]}
         """},
        {"task_claim", "认领一个前置任务已全部完成的 pending 任务，把状态改为 in_progress 并登记 owner。",
         """
         {"type":"object","properties":{"task_id":{"type":"string","pattern":"^task_[0-9a-f]{8}$"}},"required":["task_id"]}
         """},
        {"task_complete", "完成一个已认领的 in_progress 任务，并报告因此被解锁的下游任务。",
         """
         {"type":"object","properties":{"task_id":{"type":"string","pattern":"^task_[0-9a-f]{8}$"}},"required":["task_id"]}
         """},
    };

    private static JsonNode jsonOrNull(String src) {
        try {
            return Llm.OM.readTree(src);
        } catch (Exception e) {
            return Llm.OM.createObjectNode();
        }
    }

    // ==================================================================
    // 3.5 任务系统：磁盘上的任务图
    // ==================================================================

    /** 任务 ID 的形状必须固定：既防路径穿越，也让模型一眼区分任务 ID 与普通文本。 */
    private static final Pattern TASK_ID_PATTERN = Pattern.compile("^task_[0-9a-f]{8}$");

    /** 任务状态只允许这三态：pending（待处理）→ in_progress（进行中）→ completed（已完成）。 */
    private static final List<String> STATUSES = List.of("pending", "in_progress", "completed");

    /**
     * 一条任务记录。字段刻意与落盘 JSON 一一对应：
     * id / subject / description / status / owner / blockedBy。
     * blockedBy 只存"我在等谁"；下游由全表扫描算出，避免双向簿记不一致。
     */
    static final class Task {
        final String id;
        final String subject;
        final String description;
        String status;
        String owner;                       // null 表示无人认领
        final List<String> blockedBy;       // 前置任务 ID 列表

        Task(String id, String subject, String description, String status, String owner, List<String> blockedBy) {
            this.id = id;
            this.subject = subject;
            this.description = description;
            this.status = status;
            this.owner = owner;
            this.blockedBy = new ArrayList<>(blockedBy);
        }

        ObjectNode toJson(ObjectMapper om) {
            ObjectNode n = om.createObjectNode();
            n.put("id", id);
            n.put("subject", subject);
            n.put("description", description);
            n.put("status", status);
            if (owner == null) n.putNull("owner"); else n.put("owner", owner);
            ArrayNode deps = n.putArray("blockedBy");
            for (String d : blockedBy) deps.add(d);
            return n;
        }

        static Task fromJson(JsonNode n) {
            String id = n.path("id").asText("");
            String status = n.path("status").asText("");
            if (!STATUSES.contains(status)) {
                throw new IllegalArgumentException("任务状态无效: " + status);
            }
            List<String> deps = new ArrayList<>();
            for (JsonNode d : n.path("blockedBy")) deps.add(d.asText());
            String owner = n.path("owner").isNull() || !n.path("owner").isTextual()
                    ? null : n.path("owner").asText();
            return new Task(id, n.path("subject").asText(""), n.path("description").asText(""),
                    status, owner, deps);
        }
    }

    /**
     * 任务存储：一个任务一个 JSON 文件，整个 .tasks/ 目录就是共享任务板。
     *
     * <p><b>为什么每次读写都落在文件上而不是缓存在内存：</b>压缩会重写对话上下文、
     * 进程会重启、多个智能体会同时看这块板；文件系统是零依赖的共享存储。
     * 每次操作前重新读盘，保证看到的是磁盘上的最新事实。
     *
     * <p><b>为什么 ready 由依赖拓扑算出来：</b>"能不能开始"不是模型说可以就可以，
     * 而是检查 blockedBy 里每一项的状态是否都是 completed。就绪集合因此是从
     * 任务图推导出的唯一答案，任何执行者读同一批文件都会得到同样的结论。
     */
    static final class TaskStore {
        private static final ObjectMapper OM = new ObjectMapper();
        private final Path workdir;
        private final Path tasksDir;
        private final SecureRandom random = new SecureRandom();

        TaskStore(Path workdir) {
            this.workdir = workdir.toAbsolutePath().normalize();
            this.tasksDir = this.workdir.resolve(".tasks");
        }

        /** 校验任务 ID 并拼出文件路径，确保不会逃出工作目录。 */
        private Path taskPath(String taskId) {
            if (taskId == null || !TASK_ID_PATTERN.matcher(taskId).matches()) {
                throw new IllegalArgumentException("无效的任务 ID: " + taskId);
            }
            Path root = tasksDir.toAbsolutePath().normalize();
            if (!root.startsWith(workdir)) {
                throw new IllegalArgumentException("任务目录逃出了工作目录");
            }
            Path path = root.resolve(taskId + ".json").normalize();
            if (!path.startsWith(root)) {
                throw new IllegalArgumentException("无效的任务 ID: " + taskId);
            }
            return path;
        }

        boolean exists(String taskId) {
            return Files.isRegularFile(taskPath(taskId));
        }

        /** 创建任务：分配随机 ID，排他写入文件（已存在就重试），blockedBy 固定为空。 */
        Task create(String subject, String description) {
            if (subject == null || subject.isBlank()) {
                throw new IllegalArgumentException("任务标题不能为空");
            }
            try {
                Files.createDirectories(tasksDir);
                for (int attempt = 0; attempt < 100; attempt++) {
                    String id = String.format("task_%08x", random.nextInt());
                    Task task = new Task(id, subject.strip(), description == null ? "" : description,
                            "pending", null, List.of());
                    try {
                        Files.writeString(taskPath(id), OM.writerWithDefaultPrettyPrinter()
                                        .writeValueAsString(task.toJson(OM)),
                                StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE);
                        return task;
                    } catch (FileAlreadyExistsException e) {
                        // 极小概率撞号：换一个随机 ID 重试。
                    }
                }
                throw new IllegalStateException("无法分配唯一的任务 ID");
            } catch (IOException e) {
                throw new RuntimeException("写入任务文件失败: " + e.getMessage(), e);
            }
        }

        Task load(String taskId) {
            Path path = taskPath(taskId);
            if (!Files.isRegularFile(path)) {
                throw new IllegalArgumentException("任务不存在: " + taskId);
            }
            try {
                Task task = Task.fromJson(OM.readTree(Files.readString(path)));
                if (!task.id.equals(taskId)) {
                    throw new IllegalArgumentException("任务文件内的 ID 与文件名不一致: " + taskId);
                }
                return task;
            } catch (IOException e) {
                throw new RuntimeException("读取任务文件失败: " + e.getMessage(), e);
            }
        }

        void save(Task task) {
            try {
                Files.createDirectories(tasksDir);
                Files.writeString(taskPath(task.id),
                        OM.writerWithDefaultPrettyPrinter().writeValueAsString(task.toJson(OM)),
                        StandardOpenOption.CREATE, StandardOpenOption.TRUNCATE_EXISTING, StandardOpenOption.WRITE);
            } catch (IOException e) {
                throw new RuntimeException("保存任务文件失败: " + e.getMessage(), e);
            }
        }

        /** 按文件名排序读取全部任务。目录不存在时返回空表——新会话从空板开始。 */
        List<Task> list() {
            if (!Files.isDirectory(tasksDir)) return List.of();
            try (var stream = Files.list(tasksDir)) {
                return stream
                        .filter(p -> p.getFileName().toString().startsWith("task_"))
                        .filter(p -> p.getFileName().toString().endsWith(".json"))
                        .map(p -> load(p.getFileName().toString().replaceFirst("\\.json$", "")))
                        .sorted((a, b) -> a.id.compareTo(b.id))
                        .toList();
            } catch (IOException e) {
                throw new RuntimeException("扫描任务目录失败: " + e.getMessage(), e);
            }
        }

        /** 检查 taskId 是否沿 blockedBy 传递地依赖 targetId（用于环检测）。 */
        boolean dependsOn(String taskId, String targetId) {
            List<String> pending = new ArrayList<>();
            pending.add(taskId);
            Set<String> visited = new HashSet<>();
            while (!pending.isEmpty()) {
                String current = pending.remove(pending.size() - 1);
                if (current.equals(targetId)) return true;
                if (!visited.add(current)) continue;
                Task t = load(current);
                pending.addAll(t.blockedBy);
            }
            return false;
        }

        /**
         * 给 pending 且未认领的任务追加依赖。先校验整次修改再统一保存：
         * 自依赖、不存在的依赖、以及会形成环的依赖都整体拒绝。
         */
        Task updateDependencies(String taskId, List<String> addBlockedBy) {
            if (addBlockedBy == null) {
                throw new IllegalArgumentException("addBlockedBy 必须是任务 ID 数组");
            }
            Task task = load(taskId);
            if (!"pending".equals(task.status) || task.owner != null) {
                throw new IllegalArgumentException("任务 " + taskId + " 只能在 pending 且未认领时修改依赖");
            }
            List<String> dependencies = new ArrayList<>(new LinkedHashSet<>(addBlockedBy));
            for (String dep : dependencies) {
                if (dep.equals(taskId)) {
                    throw new IllegalArgumentException("任务不能依赖自己");
                }
                if (!exists(dep)) {
                    throw new IllegalArgumentException("依赖任务不存在: " + dep);
                }
                if (!task.blockedBy.contains(dep) && dependsOn(dep, taskId)) {
                    throw new IllegalArgumentException("检测到依赖环: " + taskId + " -> " + dep);
                }
            }
            for (String dep : dependencies) {
                if (!task.blockedBy.contains(dep)) task.blockedBy.add(dep);
            }
            save(task);
            return task;
        }

        /** 前置任务中尚未完成（或文件已丢失）的那些。 */
        List<String> incompleteDependencies(Task task) {
            List<String> incomplete = new ArrayList<>();
            for (String dep : task.blockedBy) {
                try {
                    if (!"completed".equals(load(dep).status)) incomplete.add(dep);
                } catch (IllegalArgumentException e) {
                    incomplete.add(dep);   // 文件不存在或损坏 → 视作未完成
                }
            }
            return incomplete;
        }

        /** 就绪判定只回答一个问题：前置任务是否全部 completed。 */
        boolean canStart(String taskId) {
            return incompleteDependencies(load(taskId)).isEmpty();
        }

        /** 认领：只有 pending 且依赖全部完成的任务才能进入 in_progress。 */
        String claim(String taskId, String owner) {
            Task task = load(taskId);
            if (!"pending".equals(task.status)) {
                return "任务 " + taskId + " 当前是 " + task.status + "，无法认领";
            }
            List<String> incomplete = incompleteDependencies(task);
            if (!incomplete.isEmpty()) {
                return "被以下未完成任务阻塞: " + String.join(", ", incomplete);
            }
            task.owner = owner;
            task.status = "in_progress";
            save(task);
            System.out.println("  [claim] " + task.subject + " -> in_progress (owner: " + owner + ")");
            return "已认领 " + task.id + "（" + task.subject + "）";
        }

        /** 完成：只允许认领者完成 in_progress 任务，并报告因此刚被解锁的下游任务。 */
        String complete(String taskId, String owner) {
            Task task = load(taskId);
            if (!"in_progress".equals(task.status)) {
                return "任务 " + taskId + " 当前是 " + task.status + "，只有 in_progress 任务才能完成";
            }
            if (!owner.equals(task.owner)) {
                return "任务 " + taskId + " 属于 " + task.owner + "，不是 " + owner;
            }
            // 完成前先记住哪些任务已经是就绪态，完成后再扫一遍取差集 = 刚刚被解锁的任务。
            Set<String> readyBefore = new HashSet<>();
            for (Task t : list()) {
                if ("pending".equals(t.status) && !t.blockedBy.isEmpty() && canStart(t.id)) {
                    readyBefore.add(t.id);
                }
            }
            task.status = "completed";
            save(task);
            List<String> unblocked = new ArrayList<>();
            for (Task t : list()) {
                if ("pending".equals(t.status) && !t.blockedBy.isEmpty()
                        && !readyBefore.contains(t.id) && canStart(t.id)) {
                    unblocked.add(t.subject);
                }
            }
            System.out.println("  [complete] " + task.subject);
            String message = "已完成 " + task.id + "（" + task.subject + "）";
            if (!unblocked.isEmpty()) {
                message += "\n解锁: " + String.join(", ", unblocked);
                System.out.println("  [unblocked] " + String.join(", ", unblocked));
            }
            return message;
        }

        /** 渲染任务板：统计头 + 每任务一行 + 末尾的就绪名单。 */
        String renderBoard() {
            List<Task> tasks = list();
            if (tasks.isEmpty()) {
                return "暂无任务。使用 task_create 创建。";
            }
            long pendingCount = tasks.stream().filter(t -> "pending".equals(t.status)).count();
            long progressCount = tasks.stream().filter(t -> "in_progress".equals(t.status)).count();
            long doneCount = tasks.stream().filter(t -> "completed".equals(t.status)).count();
            StringBuilder sb = new StringBuilder();
            sb.append("总计: ").append(tasks.size())
              .append(" | 待处理: ").append(pendingCount)
              .append(" | 进行中: ").append(progressCount)
              .append(" | 已完成: ").append(doneCount).append('\n');
            List<String> ready = new ArrayList<>();
            for (Task t : tasks) {
                String marker = switch (t.status) {
                    case "completed" -> "[x]";
                    case "in_progress" -> "[>]";
                    default -> "[ ]";
                };
                sb.append(marker).append(' ').append(t.id).append(": ").append(t.subject)
                  .append(" [").append(t.status).append(']');
                if (t.owner != null) sb.append(" [").append(t.owner).append(']');
                if (!t.blockedBy.isEmpty()) {
                    sb.append(" (blockedBy: ").append(String.join(", ", t.blockedBy)).append(')');
                }
                if ("pending".equals(t.status) && canStart(t.id)) {
                    ready.add(t.id);
                    sb.append(" (就绪)");
                }
                sb.append('\n');
            }
            if (!ready.isEmpty()) {
                sb.append("可立即执行: ").append(String.join(", ", ready));
            } else {
                sb.append("可立即执行: (无)");
            }
            return sb.toString().stripTrailing();
        }
    }

    /** 全局唯一任务板，对应 .tasks/ 目录；所有任务工具都通过它读写磁盘。 */
    private static final TaskStore TASKS = new TaskStore(Path.of(""));

    // -- 任务工具处理函数：校验失败以错误文本回给模型，让它自己修正 -----------------

    private static String runTaskCreate(JsonNode input) {
        Task task = TASKS.create(input.path("subject").asText(""), input.path("description").asText(""));
        System.out.println("  [create] " + task.subject + " -> " + task.id);
        return "已创建 " + task.id + "：" + task.subject;
    }

    private static String runTaskUpdate(JsonNode input) {
        JsonNode depsNode = input.path("addBlockedBy");
        if (!depsNode.isArray() || depsNode.isEmpty()) {
            throw new IllegalArgumentException("addBlockedBy 必须是非空的任务 ID 数组");
        }
        List<String> deps = new ArrayList<>();
        for (JsonNode d : depsNode) deps.add(d.asText());
        Task task = TASKS.updateDependencies(input.path("task_id").asText(""), deps);
        String depsText = task.blockedBy.isEmpty() ? "(无)" : String.join(", ", task.blockedBy);
        System.out.println("  [update] " + task.subject + " blockedBy: " + depsText);
        return "已更新 " + task.id + " 的依赖: " + depsText;
    }

    private static String runTaskList() {
        String board = TASKS.renderBoard();
        System.out.println("\n## 任务板\n" + board + "\n");
        return board;
    }

    private static String runTaskGet(JsonNode input) {
        Task task = TASKS.load(input.path("task_id").asText(""));
        try {
            return Llm.OM.writerWithDefaultPrettyPrinter().writeValueAsString(task.toJson(Llm.OM));
        } catch (IOException e) {
            throw new RuntimeException(e);
        }
    }

    private static String runTaskClaim(JsonNode input) {
        return TASKS.claim(input.path("task_id").asText(""), "agent");
    }

    private static String runTaskComplete(JsonNode input) {
        return TASKS.complete(input.path("task_id").asText(""), "agent");
    }

    /** 危险命令黑名单：教学版只做最粗的拦截，完整的权限体系在 s03 展开。 */
    private static String runBash(String command) {
        List<String> dangerous = List.of("rm -rf /", "sudo", "shutdown", "reboot", "> /dev/", "format ");
        for (String d : dangerous) {
            if (command.contains(d)) return "错误：危险命令已被拦截: " + d;
        }
        boolean windows = System.getProperty("os.name").toLowerCase().contains("win");
        ProcessBuilder pb = windows
                ? new ProcessBuilder("cmd.exe", "/c", command)
                : new ProcessBuilder("bash", "-lc", command);
        pb.redirectErrorStream(true);
        try {
            Process p = pb.start();
            // Windows 下 cmd 的输出用系统 ANSI 代码页（GBK 等），不是 UTF-8；
            // JDK18+ 的 file.encoding 默认 UTF-8，必须显式用 native.encoding 读，否则中文乱码。
            Charset cs = windows
                    ? Charset.forName(System.getProperty("native.encoding", "UTF-8"))
                    : Charset.forName("UTF-8");
            String out;
            try (var in = p.getInputStream()) {
                out = new String(in.readAllBytes(), cs);
            }
            if (!p.waitFor(120, TimeUnit.SECONDS)) {
                p.destroyForcibly();
                return "错误：命令执行超时(120s)";
            }
            out = out.strip();
            return out.isEmpty() ? "(无输出)" : abbrev(out, 50_000);
        } catch (Exception e) {
            return "错误：" + e.getMessage();
        }
    }

    // ==================================================================
    // 4. 分发表 + 核心循环：向模型要下一步；有 tool_use 就执行并回灌，没有就结束
    // ==================================================================

    /** 工具名 → 处理函数。加一个工具 = 上面 TOOL_SPECS 加一条 + 这里加一行。 */
    private static final Map<String, Function<JsonNode, String>> TOOL_HANDLERS = Map.of(
            "bash", input -> runBash(input.path("command").asText("")),
            "task_create", s10_task_system::runTaskCreate,
            "task_update", s10_task_system::runTaskUpdate,
            "task_list", input -> runTaskList(),
            "task_get", s10_task_system::runTaskGet,
            "task_claim", s10_task_system::runTaskClaim,
            "task_complete", s10_task_system::runTaskComplete
    );

    static void agentLoop(Llm llm, List<Msg> messages) {
        while (true) {
            JsonNode resp = llm.chat(messages);
            List<Block> blocks = llm.parseAssistant(resp);
            messages.add(Msg.assistant(blocks));   // 先如实入账模型的这一轮

            List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
            if (calls.isEmpty()) return;           // 模型不再要求工具 → 本轮对话结束

            List<Block> results = new ArrayList<>();
            for (Block c : calls) {
                String output;
                if ("bash".equals(c.name)) {
                    String command = c.input.path("command").asText("");
                    System.out.println("$ " + command);
                    output = runBash(command);
                    System.out.println(abbrev(output, 200));
                } else {
                    Function<JsonNode, String> handler = TOOL_HANDLERS.get(c.name);
                    try {
                        output = handler == null ? "未知工具: " + c.name : handler.apply(c.input);
                    } catch (Exception e) {
                        output = "错误: " + e.getMessage();
                    }
                }
                results.add(Block.toolResult(c.id, output));
            }
            messages.add(Msg.userBlocks(results)); // 真实结果喂回去，循环继续
        }
    }

    // ==================================================================
    // 5. REPL 入口
    // ==================================================================

    private static String buildSystemPrompt() {
        boolean windows = System.getProperty("os.name").toLowerCase().contains("win");
        return """
                你是一个运行在本机上的编程智能体，由 hoppinzq 创建。
                工作目录：%s
                操作系统：%s（bash 工具将使用 %s 执行命令）
                任务系统（任务板持久化在 .tasks/ 目录，跨会话保留）的使用方法：
                1. 接到多步骤目标，先用 task_create 为每个子任务建立节点，记下返回的 ID；
                2. 再用 task_update 的 addBlockedBy 声明依赖——只能引用上一步返回的确切 ID；
                3. 用 task_list 查看哪些任务就绪，对就绪任务先 task_claim 再动手，做完用 task_complete；
                4. 每完成一个任务就重新 task_list，接着认领刚被解锁的下游任务，直到全部完成。
                不要在一轮里既创建任务又依赖同轮刚生成的 ID：先创建全部节点，再补依赖边。
                任务板在磁盘上，对话里不需要复述全部计划；需要细节时用 task_get。
                你可以用 bash 工具真正执行命令——先行动，再汇报结果；不要只描述你"打算"做什么。
                执行 rm、kill、format 等破坏性操作前先向用户确认。
                任务完成后，用一段简短中文总结你做了什么。
                """.formatted(System.getProperty("user.dir"),
                System.getProperty("os.name"), windows ? "cmd.exe" : "bash");
    }

    private static String abbrev(String s, int max) {
        if (s == null) return "";
        return s.length() <= max ? s : s.substring(0, max) + "…(截断)";
    }

    private static String abbrev(String s) { return abbrev(s, 200); }

    public static void main(String[] args) {
        Cfg cfg = Cfg.load();
        Llm llm = new Llm(cfg, buildSystemPrompt());
        System.out.println("s10: Task System — 大目标拆成小任务，排好序，持久化");
        System.out.printf("provider=%s  model=%s%n输入问题回车发送；q 退出%n%n", cfg.provider, cfg.model);

        List<Msg> history = new ArrayList<>();
        Scanner sc = new Scanner(System.in, java.nio.charset.StandardCharsets.UTF_8);
        while (true) {
            System.out.print("s10 >> ");
            if (!sc.hasNextLine()) break;
            String query = sc.nextLine().trim();
            if (query.isEmpty()) continue;
            if (query.equalsIgnoreCase("q") || query.equalsIgnoreCase("exit")) break;
            history.add(Msg.userText(query));
            try {
                agentLoop(llm, history);
            } catch (RuntimeException e) {
                System.out.println("[错误] " + e.getMessage());
            }
            // 打印模型本轮的最终文本
            Msg last = history.get(history.size() - 1);
            if ("assistant".equals(last.role)) {
                for (Block b : last.blocks) {
                    if ("text".equals(b.type)) System.out.println(b.text);
                }
            }
            System.out.println();
        }
        System.out.println("再见。");
    }
}