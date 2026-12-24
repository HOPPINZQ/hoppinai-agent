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
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Scanner;
import java.util.concurrent.TimeUnit;
import java.util.stream.Collectors;

/**
 * s05_todo_write —— 没有计划的 agent 走哪算哪
 *
 * <p>本章在 s01 的循环上只加一个工具 {@code todo_write}：模型把任务清单写进来，
 * 清单由 {@link TodoManager} 校验、持有并渲染成文本，作为 tool_result 回到模型眼前。
 * 连续 3 个工具轮次没有更新清单时，harness 再把当前清单状态作为提醒附在这一轮
 * 的 tool_result 之后，把走神的模型拉回计划轨道。
 *
 * <pre>
 *     +----------+      +-------+      +--------------+
 *     |   User   | ---> |  LLM  | ---> | Tools        |
 *     |  prompt  |      |       |      | bash +       |
 *     +----------+      +---^---+      | todo_write   |
 *                           |          +------+-------+
 *                           |                 | update
 *                           |          +------v----------+
 *                           |          | TodoManager     |
 *                           |          | [ ] pending     |
 *                           |          | [>] in progress |
 *                           |          | [x] completed   |
 *                           |          +------+----------+
 *                           | tool_result     |
 *                           +-----------------+
 *
 *              连续 3 回合未用 todo_write -> 附一条 reminder（含当前清单）
 * </pre>
 *
 * <p><b>关键语义：</b>todo 是"给模型看的镜子"，不是执行器。它不给模型增加任何
 * 执行能力，只是把原本藏在思维链里的计划外化成上下文里看得见、留得住的状态。
 * 真正干活仍然靠 bash（以及后续章节的工具）。
 *
 * <p><b>为什么这一章要内联双协议客户端：</b>本教程的主线是"看清 harness"，
 * 所以不引入 anthropic-java / openai-java SDK，而是用 JDK 自带的 HttpClient
 * 直接构造并解析两种 API 的 JSON 报文。应用大模型的本质就是一次 HTTP 调用；
 * provider=openai 走 /chat/completions（DeepSeek、GLM 等一切兼容端点），
 * provider=anthropic 走 /v1/messages。两种线格式的差异全部写在一个
 * {@link Llm} 类里，读者可以逐行对照官方文档。
 *
 * <p><b>为什么章与章之间刻意重复：</b>每章一个自包含文件，打开即可从头读到尾、
 * 单独运行，不需要先理解任何共享框架。这是 learn-claude-code 的教学模型，
 * 重复正是代价最小的一种清晰。
 *
 * <p>运行：
 * <pre>
 *     bin/run.sh s05_todo_write              # Linux / macOS / Git Bash
 *     DEEPSEEK_API_KEY=xxx bin/run.sh s05_todo_write
 * </pre>
 * 配置读环境变量，也可写在仓库根 .env（见 .env.example）：
 * PROVIDER / BASE_URL / API_KEY / MODEL。
 *
 * <p>示例提示词：分三步：列出 md 文件数量、列出 java 文件数量、把两个结果写入 counts.txt。先列计划再执行
 *
 * @author hoppinzq
 */
public class s05_todo_write {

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
    // 3. 工具：本章是 bash + todo_write。schema 一份定义，两种导出格式在 Llm 里处理
    // ==================================================================

    /** {name, description, inputSchema JSON} —— 后续章节不断往这里加行即可。 */
    private static final String[][] TOOL_SPECS = {
        {"bash", "执行一条 Shell 命令并返回输出。工作目录为当前目录。",
         """
         {"type":"object","properties":{"command":{"type":"string","description":"要执行的命令"}},"required":["command"]}
         """},
        // s05 新增：todo_write。todos 每次提交的是"完整清单"（整表替换），不是增量修改。
        {"todo_write", "创建并管理当前会话的任务清单。开始多步任务前先用它列出计划步骤，执行过程中用完整清单更新每项状态。",
         """
         {"type":"object","properties":{"todos":{"type":"array","maxItems":20,"items":{"type":"object","properties":{"content":{"type":"string","minLength":1},"status":{"type":"string","enum":["pending","in_progress","completed"]}},"required":["content","status"]}}},"required":["todos"]}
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
    // 3.5 待办管理器：模型写进来的"镜子"——只记录状态，不执行任何任务
    // ==================================================================

    /** 一项待办。状态只有三种：pending / in_progress / completed。 */
    static final class Todo {
        final String content;
        final String status;

        Todo(String content, String status) {
            this.content = content;
            this.status = status;
        }
    }

    /**
     * 待办管理器：校验并持有清单，渲染成文本回给模型。
     *
     * <p><b>为什么要有硬约束：</b>空内容、拼错的状态、超过 20 项、同时多个 in_progress
     * 都会让清单失去可读性与纪律性。不合规的提交整体拒绝并说明原因（由工具层转成错误
     * 的 tool_result），模型看到错误后会重新提交一张正确的表——这比悄悄存下脏数据有用得多。
     *
     * <p><b>为什么是整表替换：</b>模型不擅长维护"服务器上现在长什么样"的心智副本。
     * 每次提交完整列表，模型只需对着当前事实现状重新声明一遍；出错后重提交即可。
     */
    static final class TodoManager {
        private final List<Todo> items = new ArrayList<>();

        /** 校验并整表替换。返回渲染后的清单文本；不合规抛 IllegalArgumentException。 */
        synchronized String update(JsonNode todos) {
            if (todos == null || !todos.isArray()) {
                throw new IllegalArgumentException("todos 必须是数组");
            }
            if (todos.size() > 20) {
                throw new IllegalArgumentException("最多允许 20 个待办事项");
            }
            List<Todo> validated = new ArrayList<>();
            int inProgressCount = 0;
            for (int i = 0; i < todos.size(); i++) {
                JsonNode item = todos.get(i);
                if (!item.isObject()) {
                    throw new IllegalArgumentException("todos[" + i + "] 必须是对象");
                }
                String content = item.path("content").asText("").trim();
                String status = item.path("status").asText("pending").trim().toLowerCase();
                if (content.isEmpty()) {
                    throw new IllegalArgumentException("todos[" + i + "] 缺少 content");
                }
                if (!List.of("pending", "in_progress", "completed").contains(status)) {
                    throw new IllegalArgumentException("todos[" + i + "] 状态无效: " + status);
                }
                if ("in_progress".equals(status)) inProgressCount++;
                validated.add(new Todo(content, status));
            }
            if (inProgressCount > 1) {
                throw new IllegalArgumentException("同一时间只能有一个 in_progress");
            }
            items.clear();
            items.addAll(validated);
            return render();
        }

        /**
         * 渲染清单：[ ] 待处理 / [>] 进行中 / [x] 已完成，末尾附完成统计。
         * 每提交一次立刻回显，既是对模型的强制状态确认，也是塞进上下文的一条紧凑快照。
         */
        synchronized String render() {
            if (items.isEmpty()) {
                return "暂无待办事项。";
            }
            StringBuilder sb = new StringBuilder();
            for (Todo t : items) {
                String mark = switch (t.status) {
                    case "completed" -> "[x]";
                    case "in_progress" -> "[>]";
                    default -> "[ ]";
                };
                sb.append(mark).append(' ').append(t.content).append('\n');
            }
            long done = items.stream().filter(t -> "completed".equals(t.status)).count();
            sb.append("\n(").append(done).append('/').append(items.size()).append(" 已完成)");
            return sb.toString();
        }
    }

    /** 全局唯一清单，对应参照 Python 版的 TODO = TodoManager()：同一会话跨轮保留。 */
    private static final TodoManager TODO = new TodoManager();

    /** todo_write 工具执行体：校验失败作为错误结果返回给模型，让它自己改对。 */
    private static String runTodoWrite(JsonNode input) {
        try {
            String output = TODO.update(input.path("todos"));
            System.out.println("\n## 当前任务清单\n" + output + "\n");
            return output;
        } catch (IllegalArgumentException e) {
            return "错误：" + e.getMessage();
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

    // ==================================================================
    // 4. 核心循环：向模型要下一步；有 tool_use 就执行并回灌，没有就结束
    // ==================================================================

    static void agentLoop(Llm llm, List<Msg> messages) {
        int roundsSinceTodo = 0;
        while (true) {
            JsonNode resp = llm.chat(messages);
            List<Block> blocks = llm.parseAssistant(resp);
            messages.add(Msg.assistant(blocks));   // 先如实入账模型的这一轮

            List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
            if (calls.isEmpty()) return;           // 模型不再要求工具 → 本轮对话结束

            List<Block> results = new ArrayList<>();
            boolean usedTodo = false;
            for (Block c : calls) {
                String output;
                if ("todo_write".equals(c.name)) {
                    // 只更新清单状态，不执行任何实际任务——todo 是给模型的镜子。
                    usedTodo = true;
                    output = runTodoWrite(c.input);
                } else {
                    String command = c.input.path("command").asText("");
                    System.out.println("$ " + command);
                    output = runBash(command);
                    System.out.println(abbrev(output, 200));
                }
                results.add(Block.toolResult(c.id, output));
            }

            // 催办：连续 3 个工具轮次没碰 todo_write，就把当前清单状态作为 reminder
            // 附在本轮 tool_result 之后（同一个 user 消息里的 text 块）。
            roundsSinceTodo = usedTodo ? 0 : roundsSinceTodo + 1;
            if (roundsSinceTodo >= 3) {
                String reminder = "<reminder>已经连续 " + roundsSinceTodo
                        + " 个回合没有更新待办清单了。当前清单：\n" + TODO.render()
                        + "\n请检查任务状态、更新已完成项，然后继续。</reminder>";
                System.out.println("[reminder] " + abbrev(reminder, 200));
                results.add(Block.text(reminder));
                roundsSinceTodo = 0;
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
                开始任何多步任务前，先用 todo_write 列出你的计划步骤，再动手执行；
                执行过程中随进度用 todo_write 更新每项状态（pending / in_progress / completed），
                同一时间只保持一个 in_progress，全部完成后再收尾。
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
        System.out.println("s05: TodoWrite — 没有计划的 agent 走哪算哪");
        System.out.printf("provider=%s  model=%s%n输入问题回车发送；q 退出%n%n", cfg.provider, cfg.model);

        List<Msg> history = new ArrayList<>();
        Scanner sc = new Scanner(System.in, java.nio.charset.StandardCharsets.UTF_8);
        while (true) {
            System.out.print("s05 >> ");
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