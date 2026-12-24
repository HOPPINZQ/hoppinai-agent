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
 * s06_subagent —— 给子任务一份全新的消息列表
 *
 * <p>主代理多了一件工具：{@code task}。收到子任务时，它没有把父对话交给新代理，而是
 * 直接 {@code new} 一份全新的空 {@code messages} 列表，用同一个 {@link Llm} 类
 * （同一份 {@link Cfg} 配置）跑一个受限工具池的子循环。子代理自然停止（不再调工具）
 * 或耗尽轮次后，只把它的最终文本作为一条 {@code tool_result} 回给父代理。
 *
 * <pre>
 *    父代理                          子代理
 *    +--------------------+          +--------------------+
 *    | messages=[...]     |          | messages=[prompt]  |
 *    |                    |  task    |                    |
 *    | 工具: bash/read_file| -------> | 自己的 agentLoop    |
 *    |       task         |          | 工具池: 只有 bash    |
 *    |                    |          |        + read_file |
 *    | tool_result        | <------- | 最终文本（一条）     |
 *    +--------------------+          +--------------------+
 * </pre>
 * 隔离的是<b>消息</b>，不是进程或文件系统：父子共享当前工作目录，写文件和命令
 * 影响同一个工作区。子代理的工具池里没有 {@code task}，所以它不能再委派，
 * 从工具面上就根除了无限递归。
 *
 * <p><b>为什么只回一条 tool_result：</b>子代理可能读了十几个文件、试错好几轮，
 * 这些中间过程如果全部灌进父上下文，上下文隔离就形同虚设。父代理只需要结论，
 * 不需要过程。这与 s08 的上下文压缩恰好互补：压缩是对已有历史做手术，
 * 委派是一开始就不让脏活进主历史。
 *
 * <p><b>为什么章与章之间刻意重复：</b>每章一个自包含文件，打开即可从头读到尾、
 * 单独运行。Cfg / Block / Msg / Llm 与 s01 逐字保持一致，只叠加本章的 task 机制。
 *
 * <p>运行：
 * <pre>
 *     bin/run.sh s06_subagent              # Linux / macOS / Git Bash
 *     DEEPSEEK_API_KEY=xxx bin/run.sh s06_subagent
 * </pre>
 * 配置读环境变量，也可写在仓库根 .env（见 .env.example）：
 * PROVIDER / BASE_URL / API_KEY / MODEL。
 *
 * <p>示例提示词：派一个子代理去数 README.md 有多少行，主代理只汇报结果
 *
 * @author hoppinzq
 */
public class s06_subagent {

    // ==================================================================
    // 0. 配置：环境变量优先，其次 .env 文件，最后给 DeepSeek 双端点默认值
    // ==================================================================

    /** 一次运行所需的全部配置。父子两个 Llm 共享同一个 Cfg，模型接入不会分叉。 */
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

    /**
     * 与 s01 相同的双协议客户端，只多了一个字段 {@code toolSpecs}：
     * 父代理与子代理各持一个实例，但共享同一份 Cfg（provider/baseUrl/apiKey/model），
     * 差别仅在 system 提示词与工具池。为什么不把工具池写死成全局静态：
     * 工具面就是权限边界，放进实例里，子代理自然拿不到 task。
     */
    static final class Llm {
        private static final ObjectMapper OM = new ObjectMapper();
        private static final HttpClient HTTP = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(30)).build();

        private final Cfg cfg;
        private final boolean anthropic;
        private final String system;
        final String[][] toolSpecs;

        Llm(Cfg cfg, String system, String[][] toolSpecs) {
            this.cfg = cfg;
            this.anthropic = "anthropic".equalsIgnoreCase(cfg.provider);
            this.system = system;
            this.toolSpecs = toolSpecs;
        }

        /** 发一轮请求，拿到原始 JSON 响应。非 2xx 直接带响应体抛错——教学代码不静默吞错。 */
        JsonNode chat(List<Msg> messages) {
            ObjectNode req = OM.createObjectNode();
            ArrayNode msgs = OM.createArrayNode();
            ArrayNode tools = OM.createArrayNode();
            if (anthropic) {
                req.put("model", cfg.model).put("system", system).put("max_tokens", 8000);
                for (Msg m : messages) appendAnthropic(msgs, m);
                for (String[] t : toolSpecs) {
                    ObjectNode tool = OM.createObjectNode();
                    tool.put("name", t[0]).put("description", t[1]);
                    tool.set("input_schema", OM.valueToTree(jsonOrNull(t[2])));
                    tools.add(tool);
                }
            } else {
                req.put("model", cfg.model).put("max_tokens", 8000);
                msgs.add(OM.createObjectNode().put("role", "system").put("content", system));
                for (Msg m : messages) appendOpenai(msgs, m);
                for (String[] t : toolSpecs) {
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
                        arr.add(OM.createObjectNode().put("role", "tool").put("tool_call_id", b.toolUseId)
                                .put("content", b.text));
                    }
                }
            }
        }
    }

    // ==================================================================
    // 3. 工具：父代理有 bash / read_file / task，子代理只有前两个
    // ==================================================================

    /** {name, description, inputSchema JSON}。工具池按"谁拥有它"显式分组。 */
    private static final String[] BASH_SPEC = {
        "bash", "执行一条 Shell 命令并返回输出。工作目录为当前目录。",
        """
        {"type":"object","properties":{"command":{"type":"string","description":"要执行的命令"}},"required":["command"]}
        """};
    private static final String[] READ_FILE_SPEC = {
        "read_file", "读取一个文本文件的内容。",
        """
        {"type":"object","properties":{"path":{"type":"string","description":"相对当前目录的文件路径"},"limit":{"type":"integer","description":"最多读取的行数（可选）"}},"required":["path"]}
        """};
    private static final String[] TASK_SPEC = {
        "task", "派一个拥有全新上下文的子代理去完成一段独立任务，只返回它的最终文本结论。"
                + "子代理看不到当前对话，prompt 必须写清目标、范围和交付物。",
        """
        {"type":"object","properties":{"prompt":{"type":"string","description":"给子代理的自足任务描述"}},"required":["prompt"]}
        """};

    /** 子代理工具池：只有基础工具，刻意不含 task——不能再委派，递归从工具面上被禁止。 */
    private static final String[][] SUB_TOOLS = { BASH_SPEC, READ_FILE_SPEC };

    /** 父代理工具池：基础工具 + task 入口。 */
    private static final String[][] PARENT_TOOLS = { BASH_SPEC, READ_FILE_SPEC, TASK_SPEC };

    /** 子代理最多跑多少轮，防止模型在子循环里无限打转烧 token。 */
    private static final int SUB_MAX_TURNS = 30;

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

    /** 读文件：path 相对当前工作目录，limit 可选（只给前 N 行）。异常转成文本回灌。 */
    private static String runRead(String path, int limit) {
        if (path == null || path.isBlank()) return "错误：read_file 缺少 path";
        try {
            List<String> lines = Files.readAllLines(Path.of(path), java.nio.charset.StandardCharsets.UTF_8);
            if (limit > 0 && limit < lines.size()) {
                return String.join("\n", lines.subList(0, limit))
                        + "\n... (" + (lines.size() - limit) + " more lines)";
            }
            return lines.isEmpty() ? "(空文件)" : String.join("\n", lines);
        } catch (Exception e) {
            return "错误：" + e.getMessage();
        }
    }

    /** 工具池即权限：名字不在当前 Llm 的 toolSpecs 里就拒绝执行，模型幻觉也越不过去。 */
    private static boolean hasTool(Llm llm, String name) {
        for (String[] t : llm.toolSpecs) {
            if (t[0].equals(name)) return true;
        }
        return false;
    }

    /**
     * 统一的分发表：父、子循环走同一个 dispatchTool，区别只在传进来的 Llm 是谁。
     * 因此子代理即使幻觉出一个 task 调用，也会被 hasTool 挡掉——这正是"工具面即权限边界"。
     */
    private static String dispatchTool(Llm llm, Llm subLlm, Block c, String prefix) {
        if (!hasTool(llm, c.name)) {
            return "错误：工具 '" + c.name + "' 不在当前上下文的工具池里";
        }
        return switch (c.name) {
            case "bash" -> {
                String command = c.input.path("command").asText("");
                System.out.println(prefix + "$ " + command);
                String output = runBash(command);
                System.out.println(prefix + abbrev(output, 200));
                yield output;
            }
            case "read_file" -> {
                String path = c.input.path("path").asText("");
                int limit = c.input.path("limit").asInt(0);
                System.out.println(prefix + "read_file(" + path + (limit > 0 ? ", limit=" + limit : "") + ")");
                String output = runRead(path, limit);
                System.out.println(prefix + abbrev(output, 200));
                yield output;
            }
            case "task" -> {
                String prompt = c.input.path("prompt").asText("");
                if (prompt.isBlank()) yield "错误：task 的 prompt 不能为空";
                System.out.println(prefix + "task: " + abbrev(prompt, 120));
                yield runSubagent(subLlm, prompt);
            }
            default -> "错误：未知工具 " + c.name;
        };
    }

    // ==================================================================
    // 4. 新增机制：子代理循环（全新 messages、受限工具池、只回最终文本）
    // ==================================================================

    /**
     * 跑一次子任务。
     *
     * <p>关键在下面第一行：{@code messages} 是新建的空列表，只放一条任务描述，
     * 父代理的历史一个字都不复制。子循环的骨架和主循环一模一样，但它：
     * 1) 用父代理同一个 Llm 类的另一个实例（同一份 Cfg，换了 SUB 系统提示词与更小工具池）；
     * 2) 没有 task 工具，无法再委派孙代理；
     * 3) 只在自然停止时把最后一段文本交回去，中间的 tool_use / tool_result 全部留在
     *    子循环的局部 messages 里，随方法返回一起被丢弃。
     */
    static String runSubagent(Llm subLlm, String prompt) {
        System.out.println("[sub] 子代理启动（全新 messages，看不到父上下文）");
        List<Msg> messages = new ArrayList<>();
        messages.add(Msg.userText(prompt));    // 全新列表：子代理世界的全部输入

        for (int turn = 1; turn <= SUB_MAX_TURNS; turn++) {
            JsonNode resp = subLlm.chat(messages);
            List<Block> blocks = subLlm.parseAssistant(resp);
            messages.add(Msg.assistant(blocks));

            List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
            if (calls.isEmpty()) {
                // 自然停止：这段文本就是交还给父代理的唯一产物
                String finalText = blocks.stream()
                        .filter(b -> "text".equals(b.type))
                        .map(b -> b.text)
                        .collect(Collectors.joining("\n"));
                System.out.println("[sub] 子代理完成（最终文本 " + finalText.length() + " 字符）");
                return finalText.isBlank() ? "(子代理没有给出总结)" : finalText;
            }

            List<Block> results = new ArrayList<>();
            for (Block c : calls) {
                String output = dispatchTool(subLlm, subLlm, c, "[sub] ");
                results.add(Block.toolResult(c.id, output));
            }
            messages.add(Msg.userBlocks(results)); // 子循环自己消化中间结果，父代理看不见
        }
        System.out.println("[sub] 子代理达到 " + SUB_MAX_TURNS + " 轮上限，强制停止");
        return "子代理在 " + SUB_MAX_TURNS + " 轮内没有给出最终答案，任务已停止。";
    }

    // ==================================================================
    // 5. 主循环：与 s01 相同，只是分发工具时多了 task 和 read_file
    // ==================================================================

    static void agentLoop(Llm llm, Llm subLlm, List<Msg> messages) {
        while (true) {
            JsonNode resp = llm.chat(messages);
            List<Block> blocks = llm.parseAssistant(resp);
            messages.add(Msg.assistant(blocks));   // 先如实入账模型的这一轮

            List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
            if (calls.isEmpty()) return;           // 模型不再要求工具 → 本轮对话结束

            List<Block> results = new ArrayList<>();
            for (Block c : calls) {
                String output = dispatchTool(llm, subLlm, c, "");
                results.add(Block.toolResult(c.id, output)); // task 只回一条最终文本
            }
            messages.add(Msg.userBlocks(results)); // 真实结果喂回去，循环继续
        }
    }

    // ==================================================================
    // 6. REPL 入口
    // ==================================================================

    private static String buildSystemPrompt() {
        boolean windows = System.getProperty("os.name").toLowerCase().contains("win");
        return """
                你是一个运行在本机上的编程智能体，由 hoppinzq 创建。
                工作目录：%s
                操作系统：%s（bash 工具将使用 %s 执行命令）
                你可以用 bash 和 read_file 真正操作本机——先行动，再汇报结果；不要只描述你"打算"做什么。
                遇到边界清晰、过程会产生大量中间输出的子任务（例如多文件调研），用 task 委派给子代理；
                父对话只需要它的结论，不需要它的过程。task 的 prompt 必须自足，因为子代理看不到当前对话。
                执行 rm、kill、format 等破坏性操作前先向用户确认。
                任务完成后，用一段简短中文总结你做了什么。
                """.formatted(System.getProperty("user.dir"),
                System.getProperty("os.name"), windows ? "cmd.exe" : "bash");
    }

    private static String buildSubSystemPrompt() {
        boolean windows = System.getProperty("os.name").toLowerCase().contains("win");
        return """
                你是一个子代理，已收到一个具体任务。你看不到父代理的任何对话历史，任务描述就是你的全部输入。
                工作目录：%s
                操作系统：%s（bash 工具将使用 %s 执行命令）
                用可用的工具（bash、read_file）独立完成这个任务。
                完成后，用一段简洁的中文文本返回结论——只交结果，不复述中间过程，这就是父代理收到的全部内容。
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
        // 同一个 Llm 类、同一份 Cfg：父子只差 system 与工具池
        Llm parentLlm = new Llm(cfg, buildSystemPrompt(), PARENT_TOOLS);
        Llm subLlm = new Llm(cfg, buildSubSystemPrompt(), SUB_TOOLS);
        System.out.println("s06: Subagent — 全新 messages，只交回最终文本");
        System.out.printf("provider=%s  model=%s%n输入问题回车发送；q 退出%n%n", cfg.provider, cfg.model);

        List<Msg> history = new ArrayList<>();
        Scanner sc = new Scanner(System.in, java.nio.charset.StandardCharsets.UTF_8);
        while (true) {
            System.out.print("s06 >> ");
            if (!sc.hasNextLine()) break;
            String query = sc.nextLine().trim();
            if (query.isEmpty()) continue;
            if (query.equalsIgnoreCase("q") || query.equalsIgnoreCase("exit")) break;
            history.add(Msg.userText(query));
            try {
                agentLoop(parentLlm, subLlm, history);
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