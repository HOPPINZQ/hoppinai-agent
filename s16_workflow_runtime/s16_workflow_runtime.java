import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.fasterxml.jackson.databind.node.TextNode;

import java.io.BufferedWriter;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.Charset;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Scanner;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.Semaphore;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.BiFunction;
import java.util.function.Supplier;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

/**
 * s16_workflow_runtime —— 模型决定单步，脚本决定编排
 *
 * <p>s01 到 s15 的每一步都由模型看着对话历史临场决定。可有些流程的结构是固定的：
 * 例如"按 4 个维度审查文档 → 逐条对抗性验证 → 合并排序"。这类流程的形状写在宿主代码里，
 * 而不是靠模型一轮轮在聊天记录里拼出来。
 *
 * <p>本章在主循环的工具池里加一个 {@code workflow} 工具。模型只传工作流名称、参数和
 * 可选的续跑 runId，不提交任何可执行代码；宿主在可信的 {@code WORKFLOWS} 注册表里按名字
 * 查到脚本。脚本通过 {@link Ctx} 使用少量编排原语：
 * <ul>
 *   <li>{@code agent(prompt, schema, label)} —— 一次独立的无工具 LLM 子调用，可要求 JSON 输出；</li>
 *   <li>{@code parallel(thunks)} —— 等齐屏障，并发跑完所有分支；</li>
 *   <li>{@code pipeline(items, stages)} —— 每个 item 独立按阶段往下走，阶段之间不等齐；</li>
 *   <li>{@code phase(title)} / {@code log(message)} —— 进度事件。</li>
 * </ul>
 * 每个 agent() 的结果都会写进磁盘 journal（{@code .workflows/journal-<runId>.jsonl}），
 * key 由调用身份（label + prompt + schema）的稳定哈希得到。带 {@code resume_from_run_id}
 * 再跑一次时，没改过的调用直接回放 journal 里的结果，只有改过的步骤才会真的调用模型。
 *
 * <p>脚本里的中间结果只活在 Java 变量里，不会塞进主循环的 messages；主循环只在一次
 * tool_use 里拿回最终的 launched / result / task。
 *
 * <p>和之前每一章一样：{@code Cfg / Block / Msg / Llm / runBash / REPL} 都从 s01 原样内联，
 * 本章只在其外围叠加编排运行时。运行：
 * <pre>
 *     bin/run.sh s16_workflow_runtime
 *     bin/run.sh s16_workflow_runtime resume        # 用上一次的 runId 续跑，观察 journal 回放
 * </pre>
 * 配置文件同 s01：环境变量或仓库根 .env（PROVIDER / BASE_URL / API_KEY / MODEL）。
 *
 * <p>示例提示词：用 review-changes 工作流审查 README.md 的错别字和链接
 *
 * @author hoppinzq
 */
public class s16_workflow_runtime {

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

        /** 主循环用：带工具池的一轮请求。 */
        JsonNode chat(List<Msg> messages) {
            return chatWith(messages, this.system, 8000, true);
        }

        /**
         * 工作流子代理用：不带任何工具的一轮请求。
         * 子代理只看到 prompt 里给它的那一步内容，不能自己翻文件或跑命令——
         * 这是"编排由宿主脚本控制"的一部分。
         */
        JsonNode chatNoTools(List<Msg> messages) {
            return chatWith(messages, this.system, 2000, false);
        }

        /** 同一条路径发请求：maxTokens / system / 是否附带工具由调用方决定。 */
        private JsonNode chatWith(List<Msg> messages, String systemText, int maxTokens, boolean withTools) {
            ObjectNode req = OM.createObjectNode();
            ArrayNode msgs = OM.createArrayNode();
            ArrayNode tools = OM.createArrayNode();
            List<String[]> specs = withTools ? List.of(allToolSpecs()) : List.of();
            if (anthropic) {
                req.put("model", cfg.model).put("system", systemText).put("max_tokens", maxTokens);
                for (Msg m : messages) appendAnthropic(msgs, m);
                for (String[] t : specs) {
                    ObjectNode tool = OM.createObjectNode();
                    tool.put("name", t[0]).put("description", t[1]);
                    tool.set("input_schema", OM.valueToTree(jsonOrNull(t[2])));
                    tools.add(tool);
                }
            } else {
                req.put("model", cfg.model).put("max_tokens", maxTokens);
                msgs.add(OM.createObjectNode().put("role", "system").put("content", systemText));
                for (Msg m : messages) appendOpenai(msgs, m);
                for (String[] t : specs) {
                    ObjectNode fn = OM.createObjectNode();
                    fn.put("name", t[0]).put("description", t[1])
                      .set("parameters", OM.valueToTree(jsonOrNull(t[2])));
                    tools.add(OM.createObjectNode().put("type", "function").set("function", fn));
                }
            }
            req.set("messages", msgs);
            if (!specs.isEmpty()) req.set("tools", tools);

            String url = cfg.baseUrl + (anthropic ? "/v1/messages" : "/chat/completions");
            HttpRequest.Builder builder = HttpRequest.newBuilder(URI.create(url))
                    .timeout(Duration.ofSeconds(180))
                    .header("content-type", "application/json")
                    .POST(HttpRequest.BodyPublishers.ofString(req.toString(), StandardCharsets.UTF_8));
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

        /** 从原始响应里读 token 用量，用于任务统计与可选预算。 */
        int usageTokens(JsonNode resp) {
            JsonNode u = resp.path("usage");
            if (anthropic) {
                return u.path("input_tokens").asInt(0) + u.path("output_tokens").asInt(0);
            }
            return u.path("prompt_tokens").asInt(0) + u.path("completion_tokens").asInt(0);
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
    // 3. Workflow Runtime：可信脚本注册表 + 编排原语 + journal + resume
    // ==================================================================

    // -- 运行时护栏与存储位置 ------------------------------------------------

    /** 单次运行最多允许的 agent() 调用次数，防止脚本死循环把账号刷爆。 */
    private static final int AGENT_CAP = 1000;
    /** 同时进行的子代理 LLM 调用上限（parallel / pipeline 共用）。 */
    private static final int CONCURRENCY = 4;
    /** 快照、输出、journal 都放在当前目录的 .workflows/ 下。 */
    private static final Path STORE = Path.of(".workflows");
    private static final Pattern WORKFLOW_NAME_RE = Pattern.compile("^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$");
    private static final Pattern RUN_ID_RE = Pattern.compile("^wf_[A-Za-z0-9][A-Za-z0-9._-]{0,63}_[0-9a-f]{16}$");

    /** 输入或注册表不合法时抛出：由工具适配器转成一条 Error 工具结果，不打断主循环。 */
    static final class WorkflowInputError extends RuntimeException {
        WorkflowInputError(String message) { super(message); }
    }

    /** 一个可信工作流：元数据（名称/用途/阶段）+ 宿主写好的 Java 编排脚本。 */
    static final class WorkflowDef {
        final String name;
        final String description;
        final List<String> phases;
        final BiFunction<Ctx, JsonNode, JsonNode> script;

        WorkflowDef(String name, String description, List<String> phases,
                    BiFunction<Ctx, JsonNode, JsonNode> script) {
            this.name = name;
            this.description = description;
            this.phases = phases == null ? List.of() : List.copyOf(phases);
            this.script = script;
        }
    }

    /** 宿主注册表：模型只能按名字挑这里的脚本，不能提交或修改代码。 */
    static final Map<String, WorkflowDef> WORKFLOWS = new LinkedHashMap<>();

    static {
        WORKFLOWS.put("review-changes", new WorkflowDef(
                "review-changes",
                "按多个审查维度（错别字、链接、结构、准确性）审查文本或文件，逐条验证发现并按严重程度汇总；"
                        + "args 接受 changes（待审查文本）或 path（待审查文件路径）",
                List.of("Review", "Verify"),
                s16_workflow_runtime::reviewChanges));
    }

    /**
     * 启动前校验宿主注册的元数据。name 会进入文件名（.workflows/journal-<runId>.jsonl），
     * 所以必须是安全 slug；宁可启动前报错，也不要执行到一半才发现。
     */
    static void validateMeta(WorkflowDef def) {
        if (def == null || def.name == null || def.name.isBlank() || def.description == null || def.description.isBlank()) {
            throw new WorkflowInputError("meta 必须包含 name 和 description");
        }
        if (!WORKFLOW_NAME_RE.matcher(def.name).matches()) {
            throw new WorkflowInputError(
                    "meta.name 必须是 1-64 字符的安全 slug（字母、数字、'.'、'_'、'-'）");
        }
        for (String phase : def.phases) {
            if (phase == null || phase.isBlank()) {
                throw new WorkflowInputError("meta.phases 必须只包含非空字符串");
            }
        }
    }

    // -- 任务状态与进度事件 --------------------------------------------------

    /** 记录一次运行的状态、agent/token 用量，并打印 SDK 风格的 event / progress 行。 */
    static final class Task {
        final String taskId;
        final String runId;
        final String workflowName;
        volatile String status = "running";
        final AtomicInteger agents = new AtomicInteger();
        final AtomicLong tokens = new AtomicLong();
        final List<ObjectNode> progress = Collections.synchronizedList(new ArrayList<>());

        Task(String taskId, String runId, String workflowName) {
            this.taskId = taskId;
            this.runId = runId;
            this.workflowName = workflowName;
        }

        synchronized void event(String name, ObjectNode data) {
            System.out.printf("  event    %-18s %s%n", name, fieldsLine(data));
        }

        synchronized void progressEvent(String type, ObjectNode data) {
            ObjectNode entry = Llm.OM.createObjectNode();
            entry.put("type", type);
            data.fields().forEachRemaining(e -> entry.set(e.getKey(), e.getValue()));
            progress.add(entry);
            System.out.printf("  progress %-18s %s%n", type, fieldsLine(data));
        }

        private static String fieldsLine(ObjectNode data) {
            StringBuilder sb = new StringBuilder();
            data.fields().forEachRemaining(e -> {
                if (sb.length() > 0) sb.append(' ');
                sb.append(e.getKey()).append('=').append(e.getValue().asText());
            });
            return sb.toString();
        }
    }

    /** 可选 token 预算：args.budget 给了上限，就用完即停，不悄悄超支。 */
    static final class Budget {
        final Long total;
        long spent;

        Budget(Long total) { this.total = total; }

        synchronized void add(int n) {
            if (total != null && spent + n > total) {
                throw new WorkflowInputError("token 预算超限 (" + (spent + n) + " > " + total + ")");
            }
            spent += n;
        }

        synchronized long remaining() {
            return total == null ? Long.MAX_VALUE : Math.max(0, total - spent);
        }
    }

    // -- Agent Runner 边界 ---------------------------------------------------

    /** 一次子代理调用的结果：值 + token 用量。 */
    static final class RunnerOutput {
        final JsonNode value;
        final int tokens;

        RunnerOutput(JsonNode value, int tokens) {
            this.value = value;
            this.tokens = tokens;
        }
    }

    /** 工作流脚本不直接碰 HTTP：它只跟这个 Runner 边界打交道。 */
    @FunctionalInterface
    interface Runner {
        RunnerOutput run(String prompt, JsonNode schema, String label);
    }

    private static final String SUBAGENT_SYSTEM = """
            你是一个专注的工作流子代理。只完成交给你的单个步骤，没有 shell 或文件工具，
            也不要声称访问了 prompt 中没有提供的内容。
            如果要求返回 JSON，就只返回一个合法的 JSON 对象。
            """;

    /** 真实 LLM 的 Runner：复用本章内联的 Llm，工具池为空，max_tokens=2000。 */
    static final class LlmRunner implements Runner {
        private final Llm llm;

        LlmRunner(Cfg cfg) {
            this.llm = new Llm(cfg, SUBAGENT_SYSTEM);
        }

        @Override
        public RunnerOutput run(String prompt, JsonNode schema, String label) {
            String request = prompt;
            if (schema != null) {
                request += "\n\n只返回一个符合此 schema 的 JSON 对象：\n" + schema;
            }
            JsonNode resp = llm.chatNoTools(List.of(Msg.userText(request)));
            List<Block> blocks = llm.parseAssistant(resp);
            String text = blocks.stream()
                    .filter(b -> "text".equals(b.type))
                    .map(b -> b.text)
                    .collect(Collectors.joining("\n"))
                    .strip();
            int tokens = llm.usageTokens(resp);
            if (schema == null) {
                return new RunnerOutput(TextNode.valueOf(text), tokens);
            }
            JsonNode parsed = parseJsonLoose(text);
            // 解析失败也先把文本交回去，让 schema 校验失败并触发一次重试。
            return new RunnerOutput(parsed != null ? parsed : TextNode.valueOf(text), tokens);
        }
    }

    // -- 极简 JSON Schema 校验 ------------------------------------------------

    /** 支持 object / array / string / boolean / number / integer + required + enum，够 agent({schema}) 用。 */
    static String validateSchema(JsonNode schema, JsonNode value) {
        if (schema == null) return null;
        if (schema.has("enum")) {
            boolean found = false;
            for (JsonNode e : schema.path("enum")) {
                if (e.equals(value)) { found = true; break; }
            }
            if (!found) return "expected one of " + schema.path("enum");
        }
        String type = schema.path("type").asText("");
        switch (type) {
            case "object" -> {
                if (value == null || !value.isObject()) return "expected object";
                for (JsonNode req : schema.path("required")) {
                    String key = req.asText();
                    if (!value.has(key)) return "missing required key '" + key + "'";
                }
                var it = schema.path("properties").fields();
                while (it.hasNext()) {
                    var e = it.next();
                    if (value.has(e.getKey())) {
                        String err = validateSchema(e.getValue(), value.get(e.getKey()));
                        if (err != null) return e.getKey() + ": " + err;
                    }
                }
                return null;
            }
            case "array" -> {
                if (value == null || !value.isArray()) return "expected array";
                JsonNode items = schema.path("items");
                if (!items.isMissingNode() && !items.isNull()) {
                    for (int i = 0; i < value.size(); i++) {
                        String err = validateSchema(items, value.get(i));
                        if (err != null) return "[" + i + "]: " + err;
                    }
                }
                return null;
            }
            case "string" -> { return value != null && value.isTextual() ? null : "expected string"; }
            case "boolean" -> { return value != null && value.isBoolean() ? null : "expected boolean"; }
            case "number", "integer" -> { return value != null && value.isNumber() ? null : "expected number"; }
            default -> { return null; }
        }
    }

    /** 宽容解析模型文本里的 JSON：去掉 ``` 围栏，再从 prose 里找第一个可解析的 {...}。 */
    static JsonNode parseJsonLoose(String text) {
        if (text == null) return null;
        String s = text.strip();
        if (s.startsWith("```")) {
            int nl = s.indexOf('\n');
            s = nl >= 0 ? s.substring(nl + 1) : s.substring(3);
            int end = s.lastIndexOf("```");
            if (end >= 0) s = s.substring(0, end);
            s = s.strip();
        }
        try {
            return Llm.OM.readTree(s);
        } catch (Exception ignored) {
            // 落到下面的扫描
        }
        for (int i = 0; i < s.length(); i++) {
            if (s.charAt(i) != '{') continue;
            try {
                return Llm.OM.readTree(s.substring(i));
            } catch (Exception ignored) {
                // 换个起点继续找
            }
        }
        return null;
    }

    // -- Journal：已完成的 agent() 调用记录 ------------------------------------

    /**
     * 追加式 journal：.workflows/journal-<runId>.jsonl，一行一个 {"key":..., "value":...}。
     * resume 时先把已有记录读进 cache；命中 key 的 agent() 直接返回缓存，不再调用模型。
     */
    static final class Journal {
        final Path path;
        final Map<String, JsonNode> cache = new ConcurrentHashMap<>();
        private final BufferedWriter writer;

        Journal(String runId, boolean resume) {
            this.path = STORE.resolve("journal-" + runId + ".jsonl");
            try {
                Files.createDirectories(STORE);
                if (resume) {
                    if (!Files.exists(path)) {
                        throw new WorkflowInputError("resume journal not found for " + runId);
                    }
                    List<String> lines = Files.readAllLines(path, StandardCharsets.UTF_8);
                    for (int i = 0; i < lines.size(); i++) {
                        String line = lines.get(i);
                        if (line.isBlank()) continue;
                        try {
                            JsonNode rec = Llm.OM.readTree(line);
                            if (!rec.isObject() || !rec.path("key").isTextual() || !rec.has("value")) {
                                throw new IllegalArgumentException("expected key/value record");
                            }
                            cache.put(rec.get("key").asText(), rec.get("value"));
                        } catch (Exception e) {
                            throw new WorkflowInputError("resume journal 第 " + (i + 1) + " 行非法: " + e.getMessage());
                        }
                    }
                    writer = Files.newBufferedWriter(path, StandardCharsets.UTF_8,
                            StandardOpenOption.CREATE, StandardOpenOption.APPEND);
                } else {
                    // 新运行直接截断旧的同名 journal（runId 本来就是新的）
                    writer = Files.newBufferedWriter(path, StandardCharsets.UTF_8,
                            StandardOpenOption.CREATE, StandardOpenOption.TRUNCATE_EXISTING, StandardOpenOption.WRITE);
                }
            } catch (IOException e) {
                throw new RuntimeException("无法打开 journal: " + e.getMessage(), e);
            }
        }

        synchronized Optional<JsonNode> cached(String key) {
            return Optional.ofNullable(cache.get(key));
        }

        synchronized void record(String key, JsonNode value) {
            ObjectNode rec = Llm.OM.createObjectNode();
            rec.put("key", key);
            rec.set("value", value);
            try {
                writer.write(rec.toString());
                writer.newLine();
                writer.flush();     // 每条完成就落盘：崩在中间也能续
            } catch (IOException e) {
                throw new RuntimeException("写 journal 失败: " + e.getMessage(), e);
            }
            cache.put(key, value);
        }

        synchronized void close() {
            try {
                writer.close();
            } catch (IOException ignored) {
                // 关闭失败不影响已经 flush 的记录
            }
        }
    }

    /**
     * 调用身份 = label + prompt + schema 的稳定哈希。
     * 不能把"第几个调用"当 key：parallel / pipeline 的完成顺序不确定，resume 时会错位。
     */
    static String journalKey(String label, String prompt, JsonNode schema) {
        String basis = label + "|" + prompt + "|" + (schema == null ? "null" : schema.toString());
        return label + "#" + stableHash(basis).substring(0, 12);
    }

    static String stableHash(String s) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(md.digest(s.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 不可用", e);
        }
    }

    // -- 编排原语：脚本拿到的 Ctx ---------------------------------------------

    /** pipeline 的单个阶段：拿到上一阶段结果、原始 item 和下标，返回本阶段结果。 */
    @FunctionalInterface
    interface Stage {
        JsonNode apply(JsonNode prev, JsonNode item, int index);
    }

    /**
     * 注入给工作流脚本的执行上下文：只暴露 phase / log / agent / parallel / pipeline。
     * 脚本不直接读写文件、不跑 shell——所有模型访问都经过 agent() + journal。
     */
    static final class Ctx {
        final Task task;
        final Journal journal;
        final JsonNode args;
        final Runner runner;
        final Budget budget;

        private final Semaphore llmSem = new Semaphore(CONCURRENCY);
        private final ExecutorService parallelPool =
                Executors.newFixedThreadPool(CONCURRENCY, daemonFactory("wf-parallel"));
        private final ExecutorService pipelinePool =
                Executors.newCachedThreadPool(daemonFactory("wf-pipeline"));
        private final AtomicInteger agentCalls = new AtomicInteger();
        private final Set<String> phasesSeen = ConcurrentHashMap.newKeySet();
        private volatile String phase;

        Ctx(Cfg cfg, Task task, Journal journal, JsonNode args) {
            this.task = task;
            this.journal = journal;
            this.args = args;
            this.runner = new LlmRunner(cfg);
            JsonNode budgetNode = args.path("budget");
            this.budget = new Budget(budgetNode.isNumber() ? budgetNode.asLong() : null);
        }

        /** 标记当前阶段；同一阶段重复声明（例如每个 pipeline item 都调一次）只播报一次。 */
        void phase(String title) {
            if (title == null || title.isBlank()) return;
            this.phase = title;
            if (phasesSeen.add(title)) {
                task.progressEvent("workflow_phase", kv("title", title));
            }
        }

        void log(String message) {
            task.progressEvent("workflow_log", kv("message", message == null ? "" : message));
        }

        JsonNode agent(String prompt, JsonNode schema) {
            return agent(prompt, schema, null, null);
        }

        JsonNode agent(String prompt, JsonNode schema, String label) {
            return agent(prompt, schema, label, null);
        }

        /**
         * 跑一个子代理：无工具、独立上下文。带 schema 时要求返回 JSON 并校验，
         * 不合格就给一次重试机会；成功结果立刻写 journal，resume 时同 key 直接回放。
         */
        JsonNode agent(String prompt, JsonNode schema, String label, String phase) {
            String lbl = (label == null || label.isBlank()) ? defaultLabel(prompt) : label;
            String ph = (phase == null || phase.isBlank()) ? this.phase : phase;
            claimAgent();
            if (budget.remaining() <= 0) {
                throw new WorkflowInputError("token budget exceeded");
            }

            String key = journalKey(lbl, prompt, schema);
            Optional<JsonNode> cached = journal.cached(key);
            if (cached.isPresent()) {
                JsonNode value = cached.get();
                if (schema != null) {
                    String err = validateSchema(schema, value);
                    if (err != null) {
                        throw new WorkflowInputError("缓存输出未通过 schema 校验: " + err);
                    }
                }
                task.progressEvent("workflow_agent",
                        kv("label", lbl, "phase", ph == null ? "" : ph, "status", "cached"));
                return value;
            }

            RunnerOutput run = runWithPermit(prompt, schema, lbl);
            JsonNode value = run.value;
            long tokens = run.tokens;

            if (schema != null) {
                String err = validateSchema(schema, value);
                if (err != null) {
                    // 子代理输出不能全信：给一次重试，再不对就把错误挡在编排层
                    RunnerOutput retry = runWithPermit(prompt + "\n\n返回合法的 JSON。", schema, lbl);
                    value = retry.value;
                    tokens += retry.tokens;
                    err = validateSchema(schema, value);
                    if (err != null) {
                        throw new WorkflowInputError("agent(schema) 输出不合法: " + err);
                    }
                }
            }

            budget.add((int) tokens);
            task.agents.incrementAndGet();
            task.tokens.addAndGet(tokens);
            journal.record(key, value);
            task.progressEvent("workflow_agent",
                    kv("label", lbl, "phase", ph == null ? "" : ph, "status", "done"));
            return value;
        }

        /**
         * 等齐屏障：所有 thunk 并发跑完才返回；某个失败也要等其余已启动分支结束再抛错，
         * 这样成功分支的结果能完整写进 journal，最终通知也一定排在最后。
         */
        List<JsonNode> parallel(List<Supplier<JsonNode>> thunks) {
            List<Future<JsonNode>> futures = new ArrayList<>();
            for (Supplier<JsonNode> thunk : thunks) {
                futures.add(parallelPool.submit(thunk::get));
            }
            return joinAll(futures);
        }

        /**
         * 每个 item 独立走完所有 stage，阶段之间不等齐：
         * item A 可能已经在 Verify，item B 还在 Review。每个 stage 拿到 (上一阶段结果, 原始 item, 下标)。
         */
        List<JsonNode> pipeline(List<JsonNode> items, List<Stage> stages) {
            List<Future<JsonNode>> futures = new ArrayList<>();
            for (int i = 0; i < items.size(); i++) {
                final int idx = i;
                final JsonNode item = items.get(i);
                futures.add(pipelinePool.submit(() -> {
                    JsonNode value = item;
                    for (Stage stage : stages) {
                        value = stage.apply(value, item, idx);
                    }
                    return value;
                }));
            }
            return joinAll(futures);
        }

        private List<JsonNode> joinAll(List<Future<JsonNode>> futures) {
            List<JsonNode> values = new ArrayList<>();
            RuntimeException first = null;
            for (Future<JsonNode> f : futures) {
                try {
                    values.add(f.get());
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    if (first == null) first = new RuntimeException("工作流被中断", e);
                } catch (ExecutionException e) {
                    if (first == null) first = rethrowable(e.getCause());
                }
            }
            if (first != null) throw first;
            return values;
        }

        private RunnerOutput runWithPermit(String prompt, JsonNode schema, String label) {
            try {
                llmSem.acquire();
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new RuntimeException("等待并发许可时被中断", e);
            }
            try {
                return runner.run(prompt, schema, label);
            } finally {
                llmSem.release();
            }
        }

        private static RuntimeException rethrowable(Throwable t) {
            if (t instanceof RuntimeException re) return re;
            if (t instanceof Error err) throw err;
            return new RuntimeException(t.getMessage(), t);
        }

        private void claimAgent() {
            int n = agentCalls.incrementAndGet();
            if (n > AGENT_CAP) {
                throw new WorkflowInputError("agent() cap reached (" + AGENT_CAP + ")");
            }
        }

        void shutdown() {
            parallelPool.shutdownNow();
            pipelinePool.shutdownNow();
        }

        private static String defaultLabel(String prompt) {
            String flat = prompt == null ? "" : prompt.strip().replaceAll("\\s+", " ");
            return flat.length() <= 24 ? flat : flat.substring(0, 24) + "...";
        }
    }

    // -- Workflow 工具调用入口：校验 → runId → journal → 执行 → 落盘 -----------

    static String taskIdFor(String runId) {
        return "local_workflow_" + runId;
    }

    static String validateRunId(String runId) {
        if (runId == null || !RUN_ID_RE.matcher(runId).matches()) {
            throw new WorkflowInputError("invalid workflow runId");
        }
        return runId;
    }

    /** 新运行先原子地预留一个唯一 runId（创建空快照文件），再动 journal。 */
    static String reserveRunId(WorkflowDef def) {
        try {
            Files.createDirectories(STORE);
        } catch (IOException e) {
            throw new RuntimeException("无法创建 " + STORE + ": " + e.getMessage(), e);
        }
        SecureRandom random = new SecureRandom();
        for (int attempt = 0; attempt < 32; attempt++) {
            byte[] bytes = new byte[8];
            random.nextBytes(bytes);
            String runId = validateRunId("wf_" + def.name + "_" + HexFormat.of().formatHex(bytes));
            Path snapshot = STORE.resolve("run-" + runId + ".json");
            try {
                Files.createFile(snapshot);
                return runId;
            } catch (FileAlreadyExistsException e) {
                // 随机后缀碰撞就再抽一个
            } catch (IOException e) {
                throw new RuntimeException("无法预留 runId: " + e.getMessage(), e);
            }
        }
        throw new WorkflowInputError("could not allocate a unique workflow runId");
    }

    static ObjectNode readSnapshot(String runId) {
        Path path = STORE.resolve("run-" + runId + ".json");
        if (!Files.exists(path)) {
            throw new WorkflowInputError("resume snapshot not found for " + runId);
        }
        try {
            JsonNode snapshot = Llm.OM.readTree(Files.readString(path, StandardCharsets.UTF_8));
            if (!snapshot.isObject()) {
                throw new WorkflowInputError("invalid resume snapshot for " + runId);
            }
            return (ObjectNode) snapshot;
        } catch (IOException e) {
            throw new WorkflowInputError("invalid resume snapshot for " + runId);
        }
    }

    static void writeJsonAtomic(Path path, JsonNode value) {
        try {
            Files.createDirectories(path.getParent());
            Path tmp = path.resolveSibling(path.getFileName().toString() + ".tmp");
            Files.writeString(tmp, Llm.OM.writerWithDefaultPrettyPrinter().writeValueAsString(value),
                    StandardCharsets.UTF_8);
            try {
                Files.move(tmp, path, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException e) {
                Files.move(tmp, path, StandardCopyOption.REPLACE_EXISTING);
            }
        } catch (IOException e) {
            throw new RuntimeException("写文件失败 " + path + ": " + e.getMessage(), e);
        }
    }

    static void writeSnapshot(String runId, String workflowName, JsonNode args, Task task) {
        ObjectNode snapshot = Llm.OM.createObjectNode();
        snapshot.put("runId", runId);
        snapshot.put("workflowName", workflowName);
        snapshot.set("args", args);
        snapshot.set("task", serializeTask(task));
        writeJsonAtomic(STORE.resolve("run-" + runId + ".json"), snapshot);
    }

    static void writeLastRun(String runId) {
        try {
            Files.createDirectories(STORE);
            Files.writeString(STORE.resolve("last_run.txt"), runId, StandardCharsets.UTF_8);
        } catch (IOException ignored) {
            // last_run 只是 CLI resume 的便捷指针，失败不影响本次运行
        }
    }

    static ObjectNode serializeTask(Task task) {
        ObjectNode node = Llm.OM.createObjectNode();
        node.put("taskId", task.taskId);
        node.put("taskType", "local_workflow");
        node.put("runId", task.runId);
        node.put("workflowName", task.workflowName);
        node.put("status", task.status);
        ObjectNode usage = node.putObject("usage");
        usage.put("agents", task.agents.get());
        usage.put("tokens", task.tokens.get());
        ArrayNode progress = node.putArray("progress");
        synchronized (task.progress) {
            for (ObjectNode p : task.progress) progress.add(p);
        }
        return node;
    }

    /**
     * 模型可见的适配器：按名称从宿主注册表取可信脚本，再交给运行时执行。
     * 返回值就是最终作为 tool_result 回给主循环的那段 JSON。
     */
    static ObjectNode runWorkflow(Cfg cfg, String name, JsonNode args, String resumeFromRunId) {
        if (name == null || name.isBlank()) {
            throw new WorkflowInputError("workflow name must be a string");
        }
        WorkflowDef def = WORKFLOWS.get(name);
        if (def == null) {
            throw new WorkflowInputError("unknown workflow '" + name + "'");
        }
        if (args != null && !args.isNull() && !args.isObject()) {
            throw new WorkflowInputError("workflow args 必须是对象");
        }
        validateMeta(def);

        boolean resuming = resumeFromRunId != null && !resumeFromRunId.isBlank();
        JsonNode effectiveArgs = (args == null || args.isNull()) ? Llm.OM.createObjectNode() : args;
        String runId;
        if (resuming) {
            runId = validateRunId(resumeFromRunId);
            ObjectNode snapshot = readSnapshot(runId);
            if (!def.name.equals(snapshot.path("workflowName").asText())) {
                throw new WorkflowInputError("resume runId 与 workflow 名称不匹配");
            }
            JsonNode savedArgs = snapshot.path("args");
            if (args == null || args.isNull()) {
                effectiveArgs = savedArgs;
            } else if (!args.equals(savedArgs)) {
                throw new WorkflowInputError("resume args 与原始运行不一致");
            }
        } else {
            runId = reserveRunId(def);
        }

        Journal journal = new Journal(runId, resuming);
        Task task = new Task(taskIdFor(runId), runId, def.name);
        task.event("async_launched", kv("runId", runId, "taskId", task.taskId));
        task.event("task_started", kv("workflow", def.name,
                "phases", def.phases.isEmpty() ? "-" : String.join(",", def.phases),
                "resume", resuming));
        writeSnapshot(runId, def.name, effectiveArgs, task);

        JsonNode result;
        Ctx ctx = null;
        try {
            ctx = new Ctx(cfg, task, journal, effectiveArgs);
            result = def.script.apply(ctx, effectiveArgs);
            task.status = "completed";
        } catch (Exception e) {
            // 脚本失败也按正常结果返回 {"error": ...}，让主模型看得到发生了什么
            task.status = "failed";
            ObjectNode error = Llm.OM.createObjectNode();
            error.put("error", e.getMessage() == null ? e.toString() : e.getMessage());
            result = error;
        } finally {
            if (ctx != null) ctx.shutdown();
            journal.close();
        }

        String outputFile = ".workflows/run-" + runId + ".output.json";
        writeJsonAtomic(STORE.resolve("run-" + runId + ".output.json"), result);
        writeSnapshot(runId, def.name, effectiveArgs, task);
        writeLastRun(runId);
        task.event("task_notification", kv("status", task.status,
                "agents", task.agents.get(), "tokens", task.tokens.get(), "outputFile", outputFile));

        ObjectNode launched = Llm.OM.createObjectNode();
        launched.put("status", "async_launched");
        launched.put("taskId", task.taskId);
        launched.put("taskType", "local_workflow");
        launched.put("runId", runId);
        launched.put("workflowName", def.name);

        ObjectNode out = Llm.OM.createObjectNode();
        out.set("launched", launched);
        out.set("result", result);
        out.set("task", serializeTask(task));
        return out;
    }

    // -- 内置示例工作流：review-changes ---------------------------------------

    private static final JsonNode FINDINGS_SCHEMA = jsonOrNull("""
            {"type":"object","required":["findings"],"properties":{"findings":{"type":"array","items":{"type":"object","required":["title","severity"],"properties":{"title":{"type":"string"},"severity":{"type":"string","enum":["high","medium","low"]}}}}}}
            """);

    private static final JsonNode VERDICT_SCHEMA = jsonOrNull("""
            {"type":"object","required":["isReal","reason"],"properties":{"isReal":{"type":"boolean"},"reason":{"type":"string"}}}
            """);

    private static final String[][] DIMENSIONS = {
            {"typos", "错别字、漏字与笔误"},
            {"links", "链接、锚点与文件路径是否有效"},
            {"structure", "章节结构与可读性"},
            {"accuracy", "描述与代码或事实是否一致"},
    };

    private static String dimensionDesc(String dimension) {
        for (String[] d : DIMENSIONS) {
            if (d[0].equals(dimension)) return d[1];
        }
        return dimension;
    }

    private static int severityRank(String severity) {
        return switch (severity) {
            case "high" -> 0;
            case "medium" -> 1;
            case "low" -> 2;
            default -> 3;
        };
    }

    /**
     * 示例脚本：pipeline 让每个审查维度独立走 Review -> Verify，
     * Verify 阶段对每条发现并发做一次对抗性验证，最后只保留被确认的问题并按严重程度排序。
     * 编排形状写在代码里，中间结果留在脚本变量里，不进聊天历史。
     */
    private static JsonNode reviewChanges(Ctx ctx, JsonNode args) {
        ctx.phase("Review");
        JsonNode argsNode = args == null ? Llm.OM.createObjectNode() : args;

        String changes = "";
        JsonNode changesNode = argsNode.path("changes");
        if (changesNode.isTextual()) {
            changes = changesNode.asText();
        } else if (!changesNode.isMissingNode() && !changesNode.isNull()) {
            throw new WorkflowInputError("args.changes 必须是字符串");
        }
        if (changes.isBlank() && argsNode.path("path").isTextual()) {
            String path = argsNode.path("path").asText();
            Path file = Path.of(path);
            if (!Files.isRegularFile(file)) {
                throw new WorkflowInputError("args.path 文件不存在: " + path);
            }
            try {
                changes = Files.readString(file, StandardCharsets.UTF_8);
            } catch (IOException e) {
                throw new WorkflowInputError("读取 args.path 失败: " + e.getMessage());
            }
        }
        if (changes.length() > 12_000) {
            changes = changes.substring(0, 12_000) + "\n…(内容过长，已截断)";
        }
        String reviewInput = changes.strip().isEmpty() ? "No change context was supplied." : changes.strip();

        List<JsonNode> dimensions = new ArrayList<>();
        for (String[] d : DIMENSIONS) dimensions.add(TextNode.valueOf(d[0]));

        Stage audit = (prev, item, idx) -> {
            String dimension = item.asText();
            JsonNode out = ctx.agent(
                    "请审查下面的内容，找出与「" + dimensionDesc(dimension) + "」(" + dimension + ") 相关的问题。"
                            + "只报告能由给定文本直接支持的问题；如果没有问题，返回空的 findings 数组。\n\n"
                            + reviewInput,
                    FINDINGS_SCHEMA, "audit:" + dimension, "Review");
            ObjectNode node = Llm.OM.createObjectNode();
            node.put("dimension", dimension);
            node.set("findings", out.path("findings"));
            return node;
        };

        Stage verify = (audited, item, idx) -> {
            String dimension = item.asText();
            ctx.phase("Verify");
            JsonNode findings = audited.path("findings");
            List<Supplier<JsonNode>> thunks = new ArrayList<>();
            for (JsonNode finding : findings) {
                final JsonNode f = finding;
                final String title = finding.path("title").asText("finding");
                thunks.add(() -> ctx.agent(
                        "对下面这条「" + dimension + "」维度的发现做对抗性验证：只有给定内容确实支持它时才把 isReal 设为 true，否则说明理由。"
                                + "\n\n变更内容:\n" + reviewInput
                                + "\n\n发现:\n" + f.toString(),
                        VERDICT_SCHEMA, "verify:" + dimension + ":" + title, "Verify"));
            }
            List<JsonNode> verdicts = ctx.parallel(thunks);
            ArrayNode confirmed = Llm.OM.createArrayNode();
            for (int i = 0; i < findings.size(); i++) {
                JsonNode verdict = i < verdicts.size() ? verdicts.get(i) : null;
                if (verdict != null && verdict.path("isReal").asBoolean(false)) {
                    confirmed.add(findings.get(i));
                }
            }
            ObjectNode node = Llm.OM.createObjectNode();
            node.put("dimension", dimension);
            node.set("confirmed", confirmed);
            return node;
        };

        List<JsonNode> results = ctx.pipeline(dimensions, List.of(audit, verify));

        List<JsonNode> all = new ArrayList<>();
        for (JsonNode r : results) {
            String dimension = r.path("dimension").asText("");
            for (JsonNode finding : r.path("confirmed")) {
                ObjectNode merged = Llm.OM.createObjectNode();
                merged.put("dimension", dimension);
                finding.fields().forEachRemaining(e -> merged.set(e.getKey(), e.getValue()));
                all.add(merged);
            }
        }
        all.sort(Comparator.comparingInt(n -> severityRank(n.path("severity").asText(""))));
        ctx.log("confirmed " + all.size() + " real finding(s)");

        ObjectNode result = Llm.OM.createObjectNode();
        ArrayNode arr = Llm.OM.createArrayNode();
        all.forEach(arr::add);
        result.set("confirmed", arr);
        return result;
    }

    // ==================================================================
    // 4. 工具：bash（s01 原样）+ workflow（本章新增）
    // ==================================================================

    /** {name, description, inputSchema JSON} —— s01 的 bash 工具保持不动。 */
    private static final String[][] TOOL_SPECS = {
        {"bash", "执行一条 Shell 命令并返回输出。工作目录为当前目录。",
         """
         {"type":"object","properties":{"command":{"type":"string","description":"要执行的命令"}},"required":["command"]}
         """},
    };

    /** 工具描述里列出注册表里的所有工作流：模型看到的就是宿主允许它调用的全集。 */
    private static String workflowToolDescription() {
        StringBuilder sb = new StringBuilder(
                "按名称运行宿主注册的已保存工作流。你只需要传 name、args 和可选的 resume_from_run_id；"
                        + "编排脚本由宿主提供，不需要也不能提交代码。args 作为脚本输入。可用工作流：\n");
        for (WorkflowDef def : WORKFLOWS.values()) {
            sb.append("- ").append(def.name).append(": ").append(def.description);
            if (!def.phases.isEmpty()) {
                sb.append("（阶段: ").append(String.join(" → ", def.phases)).append("）");
            }
            sb.append('\n');
        }
        return sb.toString();
    }

    /** 模型可见的 schema 只有 name / args / resume_from_run_id 三个字段。 */
    private static String workflowToolSchema() {
        ArrayNode names = Llm.OM.createArrayNode();
        for (String name : WORKFLOWS.keySet()) names.add(name);
        ObjectNode schema = Llm.OM.createObjectNode();
        schema.put("type", "object");
        ObjectNode props = schema.putObject("properties");
        ObjectNode nameProp = props.putObject("name");
        nameProp.put("type", "string");
        nameProp.set("enum", names);
        props.putObject("args").put("type", "object");
        props.putObject("resume_from_run_id").put("type", "string");
        ArrayNode required = schema.putArray("required");
        required.add("name");
        schema.put("additionalProperties", false);
        return schema.toString();
    }

    private static String[][] allToolSpecs() {
        return new String[][]{
                TOOL_SPECS[0],
                {"workflow", workflowToolDescription(), workflowToolSchema()},
        };
    }

    private static JsonNode jsonOrNull(String src) {
        try {
            return Llm.OM.readTree(src);
        } catch (Exception e) {
            return Llm.OM.createObjectNode();
        }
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

    /** 把模型发来的 workflow 工具入参交给运行时；任何输入/运行错误都变成工具结果里的 Error 文本。 */
    static String executeWorkflowTool(Cfg cfg, JsonNode input) {
        try {
            String name = input.path("name").asText("");
            JsonNode args = input.has("args") && !input.get("args").isNull() ? input.get("args") : null;
            String resumeId = input.has("resume_from_run_id") && !input.get("resume_from_run_id").isNull()
                    ? input.get("resume_from_run_id").asText("") : null;
            ObjectNode out = runWorkflow(cfg, name, args, resumeId);
            return out.toString();
        } catch (RuntimeException e) {
            String msg = e.getMessage() == null ? e.toString() : e.getMessage();
            return e instanceof WorkflowInputError ? "Error: " + msg : "Error: " + msg;
        }
    }

    // ==================================================================
    // 5. 核心循环：向模型要下一步；有 tool_use 就执行并回灌，没有就结束
    // ==================================================================

    static void agentLoop(Llm llm, Cfg cfg, List<Msg> messages) {
        while (true) {
            JsonNode resp = llm.chat(messages);
            List<Block> blocks = llm.parseAssistant(resp);
            messages.add(Msg.assistant(blocks));   // 先如实入账模型的这一轮

            List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
            if (calls.isEmpty()) return;           // 模型不再要求工具 → 本轮对话结束

            List<Block> results = new ArrayList<>();
            for (Block c : calls) {
                String output;
                if ("workflow".equals(c.name)) {
                    JsonNode input = c.input == null ? Llm.OM.createObjectNode() : c.input;
                    System.out.println("[tool] workflow " + abbrev(input.toString(), 200));
                    output = executeWorkflowTool(cfg, input);
                    System.out.println(abbrev(output, 400));
                } else if ("bash".equals(c.name)) {
                    String command = c.input.path("command").asText("");
                    System.out.println("$ " + command);
                    output = runBash(command);
                    System.out.println(abbrev(output, 200));
                } else {
                    output = "Error: unknown tool '" + c.name + "'";
                }
                results.add(Block.toolResult(c.id, output));
            }
            messages.add(Msg.userBlocks(results)); // 真实结果喂回去，循环继续
        }
    }

    // ==================================================================
    // 6. REPL 入口（+ resume 续跑演示命令）
    // ==================================================================

    private static String buildSystemPrompt() {
        boolean windows = System.getProperty("os.name").toLowerCase().contains("win");
        return """
                你是一个运行在本机上的编程智能体，由 hoppinzq 创建。
                工作目录：%s
                操作系统：%s（bash 工具将使用 %s 执行命令）
                你可以用 bash 工具真正执行命令，也可以用 workflow 工具运行宿主保存好的工作流。
                当用户要求用某个工作流审查文件或改动时，调用 workflow 工具并传 name 与 args，
                例如 {"name":"review-changes","args":{"path":"README.md"}}；不要把整份文件贴进对话，
                也不要自己编造或提交工作流脚本。
                执行 rm、kill、format 等破坏性操作前先向用户确认。
                任务完成后，用一段简短中文总结你做了什么；如果运行了工作流，附上 runId。
                """.formatted(System.getProperty("user.dir"),
                System.getProperty("os.name"), windows ? "cmd.exe" : "bash");
    }

    private static String abbrev(String s, int max) {
        if (s == null) return "";
        return s.length() <= max ? s : s.substring(0, max) + "…(截断)";
    }

    private static String abbrev(String s) { return abbrev(s, 200); }

    private static ObjectNode kv(Object... pairs) {
        ObjectNode node = Llm.OM.createObjectNode();
        for (int i = 0; i + 1 < pairs.length; i += 2) {
            String key = String.valueOf(pairs[i]);
            Object value = pairs[i + 1];
            if (value instanceof Integer iv) node.put(key, iv);
            else if (value instanceof Long lv) node.put(key, lv);
            else if (value instanceof Boolean bv) node.put(key, bv);
            else node.put(key, value == null ? "" : String.valueOf(value));
        }
        return node;
    }

    private static ThreadFactory daemonFactory(String prefix) {
        AtomicInteger seq = new AtomicInteger();
        return r -> {
            Thread t = new Thread(r, prefix + "-" + seq.incrementAndGet());
            t.setDaemon(true);
            return t;
        };
    }

    private static void printWorkflowSummary(ObjectNode out) {
        JsonNode result = out.path("result");
        System.out.println("\nresult:");
        for (JsonNode f : result.path("confirmed")) {
            System.out.printf("  [%-6s] %s: %s%n",
                    f.path("severity").asText("?"),
                    f.path("dimension").asText("?"),
                    f.path("title").asText("?"));
        }
        if (result.has("error")) {
            System.out.println("  error: " + result.path("error").asText());
        }
        JsonNode task = out.path("task");
        String runId = task.path("runId").asText("");
        System.out.printf("%nstatus=%s  agents=%d  tokens=%d  journal=.workflows/journal-%s.jsonl%n",
                task.path("status").asText("?"),
                task.path("usage").path("agents").asInt(0),
                task.path("usage").path("tokens").asLong(0),
                runId);
    }

    /** CLI 续跑：同一个 runId 再跑一次，未改动的 agent() 全部命中 journal 缓存。 */
    private static void runResumeCommand(Cfg cfg, String explicitRunId) {
        String runId = explicitRunId;
        if (runId == null) {
            Path last = STORE.resolve("last_run.txt");
            if (!Files.exists(last)) {
                System.out.println("没有可续跑的记录：请先在交互模式里运行一次 workflow。");
                return;
            }
            try {
                runId = Files.readString(last, StandardCharsets.UTF_8).strip();
            } catch (IOException e) {
                System.out.println("读取 last_run.txt 失败: " + e.getMessage());
                return;
            }
        }
        try {
            ObjectNode snapshot = readSnapshot(runId);
            String name = snapshot.path("workflowName").asText("");
            JsonNode savedArgs = snapshot.path("args");
            System.out.println("resuming " + runId
                    + "（未改动的 agent() 调用会直接回放 journal 缓存）\n");
            ObjectNode out = runWorkflow(cfg, name, savedArgs, runId);
            printWorkflowSummary(out);
        } catch (RuntimeException e) {
            System.out.println("[错误] " + e.getMessage());
        }
    }

    public static void main(String[] args) {
        Cfg cfg = Cfg.load();
        if (args.length > 0 && "resume".equalsIgnoreCase(args[0])) {
            runResumeCommand(cfg, args.length > 1 ? args[1] : null);
            return;
        }

        Llm llm = new Llm(cfg, buildSystemPrompt());
        System.out.println("s16: Workflow Runtime — 模型决定单步，脚本决定编排");
        System.out.printf("provider=%s  model=%s%n输入问题回车发送；q 退出%n", cfg.provider, cfg.model);
        System.out.println("可用工作流：" + String.join(", ", WORKFLOWS.keySet()));
        System.out.println("试试：用 review-changes 工作流审查 README.md 的错别字和链接");
        System.out.println("续跑演示：bin/run.sh s16_workflow_runtime resume");
        System.out.println();

        List<Msg> history = new ArrayList<>();
        Scanner sc = new Scanner(System.in, StandardCharsets.UTF_8);
        while (true) {
            System.out.print("s16 >> ");
            if (!sc.hasNextLine()) break;
            String query = sc.nextLine().trim();
            if (query.isEmpty()) continue;
            if (query.equalsIgnoreCase("q") || query.equalsIgnoreCase("exit")) break;
            history.add(Msg.userText(query));
            try {
                agentLoop(llm, cfg, history);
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