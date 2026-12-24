import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.io.PrintWriter;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.Charset;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Scanner;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.function.Function;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/**
 * s14_mcp_plugin —— 能力不够？把外部工具接进同一个工具池
 *
 * <p>前 13 章的工具都写在代码里：加一个能力就得改 {@code TOOL_SPECS} + 写一个 handler
 * + 重新编译。MCP（Model Context Protocol）把这件事变成"配置驱动"：
 * <pre>
 *     Harness（客户端）  --initialize-->  MCP server（外部进程）
 *                        <--serverInfo--
 *                        --notifications/initialized-->
 *                        --tools/list-->  [工具定义数组]
 *                        --tools/call-->  [content 文本结果]
 * </pre>
 * Harness 把 server 返回的工具定义"翻译"成和内置工具一模一样的形态，塞进同一个工具池；
 * 模型看到的只是一张更长的工具清单，不知道也不关心哪些是外来的。
 *
 * <p><b>为什么这一章不用 MCP SDK：</b>本教程的主线是"看清 harness"。MCP 的 stdio 传输
 * 本质就是：拉起一个子进程，把 JSON-RPC 2.0 消息按行（每行一条 UTF-8 JSON）写进它的
 * stdin、从它的 stdout 逐行读回来。几十行 JDK IO + Jackson 就足够讲透握手、发现、调用
 * 三件事。MCP 也支持 SSE 与 Streamable HTTP 两种远程传输，但那只是"消息怎么送"的差别，
 * 协议语义完全相同；stdio 把管道直接摊在眼前，最能说明本质。
 *
 * <p><b>为什么同文件带一个玩具 MCP server：</b>真实 server 往往要额外安装（npx/uvx/jar），
 * 本章用 {@code --demo-server} 启动参数让同一个文件摇身变成 MCP server，暴露 get_time 与
 * echo 两个静态工具。默认运行时会自动把内置 demo server 拉起为子进程并完成握手，
 * 开箱即可自连自测；仓库根目录若有 {@code .mcp.json}，则改为按配置挂载真实 server。
 *
 * <p><b>为什么章与章之间刻意重复：</b>Cfg / Block / Msg / Llm / agentLoop 全部原样内联自
 * s01（工具池扩展自 s02），不 import 任何共享包。打开这一个文件即可从头读到尾、单独运行；
 * 重复是代价最小的一种清晰。
 *
 * <p>运行：
 * <pre>
 *     bin/run.sh s14_mcp_plugin              # Linux / macOS / Git Bash
 *     DEEPSEEK_API_KEY=xxx bin/run.sh s14_mcp_plugin
 *     # 手动查看 demo server 的 JSON-RPC 报文（不是必须）
 *     echo '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | java -cp "lib/*" s14_mcp_plugin/s14_mcp_plugin.java --demo-server
 * </pre>
 * 配置读环境变量，也可写在仓库根 .env（见 .env.example）：
 * PROVIDER / BASE_URL / API_KEY / MODEL。
 *
 * <p>示例提示词：现在几点了？再帮我用 echo 工具回显"你好，MCP"
 * <p>示例提示词：现在几点了？把时间写进当前目录的 time.txt，再读出来确认
 * <p>示例提示词：先 /mcp 看看连了哪些 MCP 工具
 *
 * @author hoppinzq
 */
public class s14_mcp_plugin {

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
    // 2. 工具定义与工具池：内置工具和 MCP 工具最终长成同一个样子
    // ==================================================================

    /** 所有工具对模型暴露的统一形态：名字 + 描述 + JSON Schema。内置与外部没有区别。 */
    static final class ToolDef {
        final String name;
        final String description;
        final JsonNode inputSchema;

        ToolDef(String name, String description, JsonNode inputSchema) {
            this.name = name;
            this.description = description;
            this.inputSchema = inputSchema;
        }
    }

    /** 组装完成的工具池：specs 发给模型，handlers 留在本地做名字到函数的查表分发。 */
    static final class ToolPool {
        final List<ToolDef> specs;
        final Map<String, Function<JsonNode, String>> handlers;

        ToolPool(List<ToolDef> specs, Map<String, Function<JsonNode, String>> handlers) {
            this.specs = specs;
            this.handlers = handlers;
        }
    }

    // ==================================================================
    // 3. 双协议 LLM 客户端：构造请求、发送、把响应解析成 Block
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

        /**
         * 发一轮请求，拿到原始 JSON 响应。工具定义由调用方传入（而不是写死的常量），
         * 这样 MCP 动态发现的工具才能和内置工具一起出现在同一次请求里。
         * 非 2xx 直接带响应体抛错——教学代码不静默吞错。
         */
        JsonNode chat(List<Msg> messages, List<ToolDef> toolDefs) {
            ObjectNode req = OM.createObjectNode();
            ArrayNode msgs = OM.createArrayNode();
            ArrayNode tools = OM.createArrayNode();
            if (anthropic) {
                req.put("model", cfg.model).put("system", system).put("max_tokens", 8000);
                for (Msg m : messages) appendAnthropic(msgs, m);
                for (ToolDef t : toolDefs) {
                    ObjectNode tool = OM.createObjectNode();
                    tool.put("name", t.name).put("description", t.description);
                    tool.set("input_schema", t.inputSchema);
                    tools.add(tool);
                }
            } else {
                req.put("model", cfg.model).put("max_tokens", 8000);
                msgs.add(OM.createObjectNode().put("role", "system").put("content", system));
                for (Msg m : messages) appendOpenai(msgs, m);
                for (ToolDef t : toolDefs) {
                    ObjectNode fn = OM.createObjectNode();
                    fn.put("name", t.name).put("description", t.description);
                    fn.set("parameters", t.inputSchema);
                    tools.add(OM.createObjectNode().put("type", "function").set("function", fn));
                }
            }
            req.set("messages", msgs);
            req.set("tools", tools);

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
    // 4. 内置工具：bash + 四个文件工具（与 s02 同形，本章不需要 ripgrep 搜索）
    // ==================================================================

    /** 工作目录：所有文件工具的路径都以它为沙箱边界，也是子进程 MCP server 的工作目录。 */
    private static final Path WORKDIR = Path.of(System.getProperty("user.dir")).toAbsolutePath().normalize();

    /** 单次工具结果的最大字符数：再长就截断，防止一次输出撑爆上下文。 */
    private static final int MAX_RESULT_CHARS = 50_000;

    /**
     * 内置工具定义 {name, description, inputSchema JSON}。
     * 注意它们最终会被包装成和 MCP 工具完全相同的 ToolDef——模型无法区分来源。
     */
    private static final String[][] BASE_TOOL_SPECS = {
        {"bash", "执行一条 Shell 命令并返回输出。工作目录为当前目录。",
         """
         {"type":"object","properties":{"command":{"type":"string","description":"要执行的命令"}},"required":["command"]}
         """},
        {"read_file", "读取文本文件内容，返回原始文本。路径相对工作目录；可选 limit 只读前 N 行。",
         """
         {"type":"object","properties":{"path":{"type":"string","description":"文件路径，相对工作目录"},"limit":{"type":"integer","description":"最多读取的行数，省略则读全文"}},"required":["path"]}
         """},
        {"write_file", "把内容整体写入文件（覆盖已有文件，自动创建缺失的父目录）。",
         """
         {"type":"object","properties":{"path":{"type":"string","description":"文件路径，相对工作目录"},"content":{"type":"string","description":"要写入的完整文本"}},"required":["path","content"]}
         """},
        {"edit_file", "把文件里一段精确文本替换一次。old_text 必须在文件中恰好出现一次。",
         """
         {"type":"object","properties":{"path":{"type":"string","description":"文件路径，相对工作目录"},"old_text":{"type":"string","description":"要被替换的原文，必须唯一匹配"},"new_text":{"type":"string","description":"替换后的新文本"}},"required":["path","old_text","new_text"]}
         """},
        {"list_files", "列出目录下的文件与目录；可按文件名通配模式过滤，可选递归。",
         """
         {"type":"object","properties":{"path":{"type":"string","description":"目录路径，默认当前工作目录"},"pattern":{"type":"string","description":"文件名通配模式，支持 * 和 ?，默认 *"},"recursive":{"type":"boolean","description":"是否递归子目录，默认 false"}}}
         """},
    };

    private static JsonNode jsonOrNull(String src) {
        try {
            return Llm.OM.readTree(src);
        } catch (Exception e) {
            return Llm.OM.createObjectNode();
        }
    }

    private static boolean isWindows() {
        return System.getProperty("os.name").toLowerCase().contains("win");
    }

    /** 子进程输出的字符集：Windows 用系统 ANSI 代码页，类 Unix 用 UTF-8。 */
    private static Charset nativeCharset() {
        return isWindows()
                ? Charset.forName(System.getProperty("native.encoding", "UTF-8"))
                : StandardCharsets.UTF_8;
    }

    /** 把失败变成模型能读懂、能据此重试的一句话——错误文案是写给模型看的，不是给日志看的。 */
    private static String error(Exception e) {
        String msg = e.getMessage();
        return "错误：" + (msg == null || msg.isBlank() ? e.getClass().getSimpleName() : msg);
    }

    /**
     * 路径沙箱：把模型给的路径解析成绝对路径，并校验它仍落在工作目录内。
     * 完整的权限体系（谁能执行这个工具）在 s03 展开；这里只守工作目录边界。
     */
    private static Path safePath(String raw) {
        if (raw == null || raw.isBlank()) {
            throw new IllegalArgumentException("路径不能为空");
        }
        Path input = Path.of(raw);
        Path resolved = (input.isAbsolute() ? input : WORKDIR.resolve(input)).normalize();
        if (!resolved.startsWith(WORKDIR)) {
            throw new IllegalArgumentException("路径必须在工作目录内: " + raw);
        }
        return resolved;
    }

    /** 危险命令黑名单：教学版只做最粗的拦截，完整的权限体系在 s03 展开。 */
    private static String runBash(JsonNode in) {
        String command = in.path("command").asText("");
        if (command.isBlank()) return "错误：command 不能为空";
        List<String> dangerous = List.of("rm -rf /", "sudo", "shutdown", "reboot", "> /dev/", "format ");
        for (String d : dangerous) {
            if (command.contains(d)) return "错误：危险命令已被拦截: " + d;
        }
        boolean windows = isWindows();
        ProcessBuilder pb = windows
                ? new ProcessBuilder("cmd.exe", "/c", command)
                : new ProcessBuilder("bash", "-lc", command);
        pb.redirectErrorStream(true);
        try {
            Process p = pb.start();
            // Windows 下 cmd 的输出用系统 ANSI 代码页（GBK 等），不是 UTF-8；
            // JDK18+ 的 file.encoding 默认 UTF-8，必须显式用 native.encoding 读，否则中文乱码。
            String out;
            try (var stream = p.getInputStream()) {
                out = new String(stream.readAllBytes(), nativeCharset());
            }
            if (!p.waitFor(120, TimeUnit.SECONDS)) {
                p.destroyForcibly();
                return "错误：命令执行超时(120s)";
            }
            out = out.strip();
            return out.isEmpty() ? "(无输出)" : abbrev(out, MAX_RESULT_CHARS);
        } catch (Exception e) {
            return error(e);
        }
    }

    /** read_file：整读为文本；limit 把大文件的前几行摆到模型眼前，避免一上来吃掉整个上下文。 */
    private static String runReadFile(JsonNode in) {
        try {
            Path path = safePath(in.path("path").asText(""));
            if (!Files.isRegularFile(path)) return "错误：文件不存在或不是普通文件: " + in.path("path").asText();
            String content = Files.readString(path, StandardCharsets.UTF_8).replace("\r\n", "\n");
            int limit = in.path("limit").asInt(0);
            if (limit > 0) {
                String[] lines = content.split("\n", -1);
                if (lines.length > limit) {
                    String shown = String.join("\n", java.util.Arrays.copyOf(lines, limit));
                    return abbrev(shown, MAX_RESULT_CHARS) + "\n... (还有 " + (lines.length - limit) + " 行未显示，可调大 limit)";
                }
            }
            return abbrev(content, MAX_RESULT_CHARS);
        } catch (Exception e) {
            return error(e);
        }
    }

    /** write_file：自动补建父目录；返回字节数作为给模型的确认，让它不必再读一遍验证。 */
    private static String runWriteFile(JsonNode in) {
        try {
            Path path = safePath(in.path("path").asText(""));
            String content = in.path("content").asText("");
            if (path.getParent() != null) Files.createDirectories(path.getParent());
            byte[] bytes = content.getBytes(StandardCharsets.UTF_8);
            Files.write(path, bytes);
            return "已写入 " + bytes.length + " 字节到 " + in.path("path").asText();
        } catch (Exception e) {
            return error(e);
        }
    }

    /**
     * edit_file：要求 old_text 恰好出现一次才动手。
     * 宁可让模型带着清楚的错误信息重试，也不替它赌一个"可能改错地方"的结果。
     */
    private static String runEditFile(JsonNode in) {
        try {
            Path path = safePath(in.path("path").asText(""));
            String oldText = in.path("old_text").asText("");
            String newText = in.path("new_text").asText("");
            if (oldText.isEmpty()) return "错误：old_text 不能为空";
            if (!Files.isRegularFile(path)) return "错误：文件不存在: " + in.path("path").asText();
            String text = Files.readString(path, StandardCharsets.UTF_8);
            int first = text.indexOf(oldText);
            if (first < 0) return "错误：old_text 没有在文件里找到";
            if (text.indexOf(oldText, first + 1) >= 0) {
                return "错误：old_text 出现多次，请提供更长、更独特的上下文片段";
            }
            String updated = text.substring(0, first) + newText + text.substring(first + oldText.length());
            Files.writeString(path, updated, StandardCharsets.UTF_8);
            return "已编辑 " + in.path("path").asText();
        } catch (Exception e) {
            return error(e);
        }
    }

    /** 递归列目录时跳过的"不是源码"的目录：避免把模型带去翻依赖与构建产物。 */
    private static final List<String> SKIP_DIRS = List.of(".git", "target", "node_modules", "out", "build", "dist");

    /** list_files：把文件名通配模式翻成正则；只支持 * 和 ?，足够日常导航，不引入额外依赖。 */
    private static Pattern globPattern(String glob) {
        StringBuilder sb = new StringBuilder("^");
        for (char ch : glob.toCharArray()) {
            if (ch == '*') sb.append(".*");
            else if (ch == '?') sb.append('.');
            else sb.append(Pattern.quote(String.valueOf(ch)));
        }
        sb.append('$');
        return Pattern.compile(sb.toString());
    }

    /** list_files：相对工作目录、正斜杠分隔、排序输出；目录带 / 后缀，最多 200 项。 */
    private static String runListFiles(JsonNode in) {
        try {
            String rawPath = in.path("path").asText(".");
            Path base = safePath(rawPath);
            if (!Files.exists(base)) return "错误：路径不存在: " + rawPath;
            if (!Files.isDirectory(base)) return "错误：不是目录: " + rawPath;
            String glob = in.path("pattern").asText("*");
            if (glob.isBlank()) glob = "*";
            Pattern namePattern = globPattern(glob);
            boolean recursive = in.path("recursive").asBoolean(false);

            List<Path> found;
            try (Stream<Path> stream = recursive ? Files.walk(base) : Files.list(base)) {
                found = stream
                        .filter(p -> !p.equals(base))
                        .filter(p -> {
                            if (recursive) {
                                for (Path seg : WORKDIR.relativize(p)) {
                                    if (SKIP_DIRS.contains(seg.toString())) return false;
                                }
                            }
                            return true;
                        })
                        .filter(p -> namePattern.matcher(p.getFileName().toString()).matches())
                        .sorted(Comparator.comparing(p -> WORKDIR.relativize(p).toString()))
                        .limit(201)
                        .toList();
            }
            if (found.isEmpty()) return "(没有匹配的文件或目录)";
            StringBuilder sb = new StringBuilder();
            int shown = Math.min(found.size(), 200);
            for (int i = 0; i < shown; i++) {
                Path p = found.get(i);
                String rel = WORKDIR.relativize(p).toString().replace('\\', '/');
                if (Files.isDirectory(p)) rel += "/";
                sb.append(rel).append('\n');
            }
            if (found.size() > 200) {
                sb.append("... (匹配过多，仅显示前 200 项；请收窄 path、pattern 或关闭 recursive)");
            }
            return sb.toString().strip();
        } catch (Exception e) {
            return error(e);
        }
    }

    /** 内置工具名 → 处理函数。与 MCP 工具的处理函数最终会合并进同一个 map。 */
    private static final Map<String, Function<JsonNode, String>> BASE_HANDLERS = Map.of(
            "bash", s14_mcp_plugin::runBash,
            "read_file", s14_mcp_plugin::runReadFile,
            "write_file", s14_mcp_plugin::runWriteFile,
            "edit_file", s14_mcp_plugin::runEditFile,
            "list_files", s14_mcp_plugin::runListFiles
    );

    // ==================================================================
    // 5. 最小 MCP STDIO 客户端：JSON-RPC 2.0 over 子进程 stdin/stdout
    // ==================================================================

    /**
     * MCP 的 stdio 传输只有两条约定：
     * <ol>
     *   <li>每条消息是一行 UTF-8 JSON（JSON-RPC 2.0），以换行分隔，JSON 内部不能有裸换行；</li>
     *   <li>stdout 被协议独占——server 的日志只能写 stderr，否则会污染消息流。</li>
     * </ol>
     * 本章的客户端只做生命周期里的四步：initialize 握手 → notifications/initialized →
     * tools/list 发现 → tools/call 调用。真实客户端还会处理分页（nextCursor）、
     * 通知（notifications/tools/list_changed）与超时重连，但骨架就是这几步。
     */
    static final class McpStdioClient implements AutoCloseable {
        private static final ObjectMapper OM = new ObjectMapper();
        private static final long REQUEST_TIMEOUT_MS = 30_000;
        /** 读线程读到 EOF 时塞进队尾的哨兵：区分"服务器退出"与"超时没消息"。 */
        private static final String EOF_MARKER = "!mcp-stdio-eof!";

        private final String name;
        private final Process process;
        private final BufferedWriter stdin;
        private final BlockingQueue<String> stdout = new LinkedBlockingQueue<>();
        private final List<JsonNode> tools = new ArrayList<>();
        private int nextId = 1;
        private String protocolVersion = "";
        private String serverInfo = "";

        private McpStdioClient(String name, Process process) {
            this.name = name;
            this.process = process;
            this.stdin = new BufferedWriter(
                    new OutputStreamWriter(process.getOutputStream(), StandardCharsets.UTF_8));
            Thread reader = new Thread(() -> {
                try (BufferedReader r = new BufferedReader(
                        new InputStreamReader(process.getInputStream(), StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = r.readLine()) != null) stdout.add(line);
                } catch (IOException ignored) {
                    // 进程被关闭时读线程自然退出；EOF 哨兵会告诉等待方发生了什么
                } finally {
                    stdout.add(EOF_MARKER);
                }
            }, "mcp-reader-" + name);
            reader.setDaemon(true);
            reader.start();
        }

        /**
         * 按配置拉起子进程并完成握手 + 工具发现。
         * 启动失败直接抛异常，由调用方决定跳过该 server——一台连不上不该拖垮整个智能体。
         */
        static McpStdioClient connect(ServerSpec spec) throws IOException {
            ProcessBuilder pb = new ProcessBuilder(spec.command);
            pb.directory(WORKDIR.toFile());
            // stderr 留给 server 打日志（继承到当前终端），stdout 只走协议
            pb.redirectError(ProcessBuilder.Redirect.INHERIT);
            spec.env.forEach((k, v) -> pb.environment().put(k, v));
            Process process;
            try {
                process = pb.start();
            } catch (IOException e) {
                throw new IOException("启动命令失败（" + String.join(" ", spec.command) + "）: " + e.getMessage(), e);
            }
            McpStdioClient client = new McpStdioClient(spec.name, process);
            try {
                client.handshake();
                client.tools.addAll(client.listTools());
            } catch (IOException | RuntimeException e) {
                client.close();
                throw e;
            }
            return client;
        }

        /** 第 1 步：initialize 协商协议版本与能力；随后发一条 initialized 通知（不等回复）。 */
        private void handshake() throws IOException {
            ObjectNode params = OM.createObjectNode();
            params.put("protocolVersion", "2024-11-05");
            params.set("capabilities", OM.createObjectNode());
            ObjectNode clientInfo = params.putObject("clientInfo");
            clientInfo.put("name", "hoppinzq-agent-s14").put("version", "1.0");
            JsonNode result = request("initialize", params);
            this.protocolVersion = result.path("protocolVersion").asText("2024-11-05");
            JsonNode info = result.path("serverInfo");
            this.serverInfo = info.path("name").asText(name) + " " + info.path("version").asText("");
            notify("notifications/initialized");
        }

        /** 第 2 步：tools/list 拿回工具定义数组（name / description / inputSchema）。 */
        private List<JsonNode> listTools() throws IOException {
            JsonNode result = request("tools/list", OM.createObjectNode());
            List<JsonNode> out = new ArrayList<>();
            for (JsonNode t : result.path("tools")) out.add(t);
            return out;
        }

        /**
         * 第 3 步：tools/call 把调用转发给原 server。
         * 异常不往外抛，而是转成一句错误文本回灌给模型——模型看到原因后可以改参数重试，
         * 而不是让整个回合崩掉。
         */
        String callTool(String rawToolName, JsonNode arguments) {
            try {
                ObjectNode params = OM.createObjectNode();
                params.put("name", rawToolName);
                params.set("arguments", arguments != null && arguments.isObject()
                        ? arguments : OM.createObjectNode());
                JsonNode result = request("tools/call", params);
                // 结果可能是多个 content 块：全部保留、用换行拼接（只取最后一块会静默丢数据）。
                StringBuilder sb = new StringBuilder();
                for (JsonNode c : result.path("content")) {
                    if (sb.length() > 0) sb.append('\n');
                    if ("text".equals(c.path("type").asText())) {
                        sb.append(c.path("text").asText(""));
                    } else {
                        sb.append(c.toString());
                    }
                }
                String text = sb.length() > 0 ? sb.toString() : result.toString();
                if (result.path("isError").asBoolean(false)) return "MCP 错误：" + text;
                return abbrev(text, MAX_RESULT_CHARS);
            } catch (Exception e) {
                return "MCP 调用失败: " + e.getMessage();
            }
        }

        /** 发一条 JSON-RPC 请求并等待 id 匹配的响应；非本请求的通知/响应直接跳过。 */
        private synchronized JsonNode request(String method, ObjectNode params) throws IOException {
            int id = nextId++;
            ObjectNode req = OM.createObjectNode();
            req.put("jsonrpc", "2.0").put("id", id).put("method", method);
            if (params != null) req.set("params", params);
            send(req);

            long deadline = System.nanoTime() + TimeUnit.MILLISECONDS.toNanos(REQUEST_TIMEOUT_MS);
            while (true) {
                long remainMs = TimeUnit.NANOSECONDS.toMillis(deadline - System.nanoTime());
                if (remainMs <= 0) throw new IOException("MCP 请求超时(" + REQUEST_TIMEOUT_MS / 1000 + "s): " + method);
                String line;
                try {
                    line = stdout.poll(remainMs, TimeUnit.MILLISECONDS);
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    throw new IOException("MCP 请求被中断: " + method, e);
                }
                if (line == null) throw new IOException("MCP 请求超时(" + REQUEST_TIMEOUT_MS / 1000 + "s): " + method);
                if (EOF_MARKER.equals(line)) throw new IOException("MCP 服务器已退出: " + name);
                if (line.isBlank()) continue;

                JsonNode msg;
                try {
                    msg = OM.readTree(line);
                } catch (IOException e) {
                    throw new IOException("MCP 服务器输出了非 JSON 内容（stdio 管道被协议独占，日志应写 stderr）: "
                            + abbrev(line, 200), e);
                }
                // 没有 id 的是通知（notification），不需要配对，跳过即可
                if (!msg.has("id") || msg.get("id").isNull()) continue;
                if (!String.valueOf(id).equals(msg.path("id").asText())) continue;
                if (msg.has("error")) {
                    JsonNode err = msg.path("error");
                    throw new IOException("MCP 错误 " + err.path("code").asInt(0) + ": "
                            + err.path("message").asText("unknown error"));
                }
                return msg.path("result");
            }
        }

        /** 通知没有 id，服务器不会回复。 */
        private void notify(String method) throws IOException {
            ObjectNode msg = OM.createObjectNode();
            msg.put("jsonrpc", "2.0").put("method", method);
            send(msg);
        }

        private void send(JsonNode msg) throws IOException {
            stdin.write(msg.toString());
            stdin.write('\n');
            stdin.flush();
        }

        String name() { return name; }
        List<JsonNode> tools() { return tools; }
        String protocolVersion() { return protocolVersion; }
        String serverInfo() { return serverInfo; }

        /** 关闭 stdin 让 server 自然退出，等不到再强杀——stdio 子进程不显式关闭会留下孤儿进程。 */
        @Override
        public void close() {
            try {
                stdin.close();
            } catch (IOException ignored) {
                // 进程可能已经退出
            }
            try {
                if (!process.waitFor(1, TimeUnit.SECONDS)) {
                    process.destroy();
                    if (!process.waitFor(2, TimeUnit.SECONDS)) process.destroyForcibly();
                }
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                process.destroyForcibly();
            }
        }
    }

    // ==================================================================
    // 6. 配置发现：读页面根 .mcp.json，没有就用内置 demo server
    // ==================================================================

    /** 一条 stdio server 启动配置：名字 + 完整命令行 + 环境变量。 */
    static final class ServerSpec {
        final String name;
        final List<String> command;
        final Map<String, String> env;

        ServerSpec(String name, List<String> command, Map<String, String> env) {
            this.name = name;
            this.command = command;
            this.env = env;
        }
    }

    /**
     * 发现 MCP 服务器配置。格式沿用主流桌面 AI 助手的 .mcp.json：
     * <pre>
     * {
     *   "mcpServers": {
     *     "demo": {
     *       "command": "java",
     *       "args": ["...", "--demo-server"],
     *       "env": {"KEY": "VALUE"},
     *       "enabled": true
     *     }
     *   }
     * }
     * </pre>
     * 本章只实现 stdio（有 command 的条目）；有 url 的远程 SSE / Streamable HTTP 条目
     * 会被跳过并说明原因。没有 .mcp.json 或其中没有可用条目时，退回内置 demo server。
     */
    private static List<ServerSpec> loadServerSpecs() {
        Path cfgPath = WORKDIR.resolve(".mcp.json");
        if (Files.isRegularFile(cfgPath)) {
            try {
                JsonNode root = Llm.OM.readTree(Files.readString(cfgPath, StandardCharsets.UTF_8));
                JsonNode servers = root.path("mcpServers");
                if (servers.isObject() && servers.size() > 0) {
                    List<ServerSpec> specs = new ArrayList<>();
                    servers.fields().forEachRemaining(entry -> {
                        String name = entry.getKey();
                        JsonNode cfg = entry.getValue();
                        if (cfg.has("enabled") && !cfg.path("enabled").asBoolean(true)) {
                            System.out.println("[mcp] 跳过已禁用服务器: " + name);
                            return;
                        }
                        String command = cfg.path("command").asText("");
                        if (command.isBlank()) {
                            System.out.println("[mcp] 跳过服务器 " + name
                                    + "：本章只实现 stdio 传输（需要 command/args），不支持 url 远程 SSE/Streamable HTTP");
                            return;
                        }
                        List<String> cmd = new ArrayList<>();
                        cmd.add(command);
                        for (JsonNode a : cfg.path("args")) cmd.add(a.asText());
                        Map<String, String> env = new LinkedHashMap<>();
                        cfg.path("env").fields().forEachRemaining(e -> env.put(e.getKey(), e.getValue().asText()));
                        specs.add(new ServerSpec(name, cmd, env));
                    });
                    if (!specs.isEmpty()) return specs;
                }
                System.out.println("[mcp] .mcp.json 里没有可用的 stdio 服务器，改用内置 demo server");
            } catch (Exception e) {
                System.out.println("[mcp] 读取 .mcp.json 失败（" + e.getMessage() + "），改用内置 demo server");
            }
        } else {
            System.out.println("[mcp] 未找到 .mcp.json，使用内置 demo MCP server");
        }
        return List.of(new ServerSpec("demo", demoServerCommand(), Map.of()));
    }

    /**
     * 内置 demo server 的启动命令：用同一个 Java 可执行文件、同一个 classpath，
     * 再拉起本文件的 --demo-server 模式。
     * <p>优先走源码启动（java s14_mcp_plugin/s14_mcp_plugin.java），这样不先 javac 也能自连；
     * 找不到源文件时再退到已编译类（java -cp ... s14_mcp_plugin）。
     */
    private static List<String> demoServerCommand() {
        String javaBin = Path.of(System.getProperty("java.home"), "bin", isWindows() ? "java.exe" : "java").toString();
        String cp = System.getProperty("java.class.path", "lib/*");
        Path src = WORKDIR.resolve("s14_mcp_plugin").resolve("s14_mcp_plugin.java");
        if (Files.isRegularFile(src)) {
            return List.of(javaBin, "-Dfile.encoding=UTF-8", "-cp", cp, src.toString(), "--demo-server");
        }
        return List.of(javaBin, "-Dfile.encoding=UTF-8", "-cp", cp, "s14_mcp_plugin", "--demo-server");
    }

    // ==================================================================
    // 7. 工具池组装：把内置工具和已连接 server 的工具合并成一张表
    // ==================================================================

    /** OpenAI 函数名只允许字母数字下划线连字符；不合法的字符统一替换为下划线。 */
    private static final Pattern INVALID_NAME_CHARS = Pattern.compile("[^a-zA-Z0-9_-]");

    private static String normalizeToolName(String name) {
        if (name == null) return "";
        return INVALID_NAME_CHARS.matcher(name).replaceAll("_");
    }

    /**
     * 组装统一工具池。三件事：
     * <ul>
     *   <li>内置工具按原样进入池子；</li>
     *   <li>每个 MCP 工具改名为 {@code mcp__{server}__{tool}}——不同 server 都可能提供
     *       同名工具（search/status），加前缀才不会互相覆盖；</li>
     *   <li>handler 用闭包捕获 client 和 server 原始工具名：模型侧用清洗后的名字分发，
     *       执行时用原名回查 server，不需要维护改名对照表。</li>
     * </ul>
     * 名称冲突或超过 64 字符（OpenAI 函数名上限）的工具会被跳过并打印原因，绝不静默映射。
     */
    private static ToolPool assembleToolPool(Map<String, McpStdioClient> clients) {
        List<ToolDef> specs = new ArrayList<>();
        Map<String, Function<JsonNode, String>> handlers = new LinkedHashMap<>();
        Map<String, String> origins = new LinkedHashMap<>();

        for (String[] t : BASE_TOOL_SPECS) {
            specs.add(new ToolDef(t[0], t[1], jsonOrNull(t[2])));
            handlers.put(t[0], BASE_HANDLERS.get(t[0]));
            origins.put(t[0], "内置工具 " + t[0]);
        }

        for (Map.Entry<String, McpStdioClient> entry : clients.entrySet()) {
            String serverName = entry.getKey();
            McpStdioClient client = entry.getValue();
            String safeServer = normalizeToolName(serverName);
            for (JsonNode def : client.tools()) {
                String rawName = def.path("name").asText("");
                String prefixed = "mcp__" + safeServer + "__" + normalizeToolName(rawName);
                String origin = "MCP 工具 " + serverName + "/" + rawName;
                if (rawName.isBlank()) {
                    System.out.println("[mcp] 跳过无名字的工具（来自 " + serverName + "）");
                    continue;
                }
                if (prefixed.length() > 64) {
                    System.out.println("[mcp] 跳过过长的工具名（超过 64 字符）: " + prefixed);
                    continue;
                }
                if (origins.containsKey(prefixed)) {
                    System.out.println("[mcp] 跳过名称冲突的工具: " + prefixed
                            + " 同时来自 " + origins.get(prefixed) + " 与 " + origin);
                    continue;
                }
                // 完整保留 server 返回的 JSON Schema（$defs、additionalProperties 等），
                // 只补最基础的兜底：缺 type 补 object，缺 properties 补空对象。
                JsonNode rawSchema = def.path("inputSchema");
                ObjectNode schema = rawSchema.isObject()
                        ? ((ObjectNode) rawSchema).deepCopy()
                        : Llm.OM.createObjectNode();
                if (!schema.hasNonNull("type")) schema.put("type", "object");
                if (!schema.has("properties") || !schema.get("properties").isObject()) {
                    schema.set("properties", Llm.OM.createObjectNode());
                }
                String description = def.path("description").asText(rawName);
                specs.add(new ToolDef(prefixed, description, schema));
                // 闭包绑定当前 client 与原始工具名，循环变量变化不会串台
                final McpStdioClient boundClient = client;
                final String boundRawName = rawName;
                handlers.put(prefixed, args -> boundClient.callTool(boundRawName, args));
                origins.put(prefixed, origin);
            }
        }
        return new ToolPool(specs, handlers);
    }

    // ==================================================================
    // 8. 演示用玩具 MCP server：--demo-server 时运行，几十行 JSON-RPC
    // ==================================================================

    /** 演示 server 暴露的两个静态工具定义（tools/list 原样返回）。 */
    private static final String DEMO_TOOLS_JSON = """
            [
              {
                "name": "get_time",
                "description": "获取本机当前时间（格式 yyyy-MM-dd HH:mm:ss）。",
                "inputSchema": {"type": "object", "properties": {}}
              },
              {
                "name": "echo",
                "description": "把传入的 text 原样返回，用于验证 MCP 调用链路。",
                "inputSchema": {
                  "type": "object",
                  "properties": {"text": {"type": "string", "description": "要回显的文本"}},
                  "required": ["text"]
                }
              }
            ]
            """;

    /** JSON-RPC 协议级错误（未知方法、缺少必填参数等），由 server 主循环包成 error 字段。 */
    static final class RpcError extends RuntimeException {
        final int code;

        RpcError(int code, String message) {
            super(message);
            this.code = code;
        }
    }

    /**
     * 玩具 MCP server 主循环：stdin 逐行读 JSON-RPC，stdout 逐行写 JSON-RPC。
     * 这不是"模拟"——它就是真正的 stdio MCP server，只不过工具是静态的。
     */
    private static void runDemoServer() throws Exception {
        ObjectMapper om = new ObjectMapper();
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        PrintWriter out = new PrintWriter(new OutputStreamWriter(System.out, StandardCharsets.UTF_8), true);
        // stdout 被协议独占：横幅只能写 stderr，否则会把 JSON-RPC 消息流搅乱。
        System.err.println("[demo-mcp] stdio server 已就绪（工具：get_time、echo）");

        String line;
        while ((line = in.readLine()) != null) {
            if (line.isBlank()) continue;
            JsonNode req;
            try {
                req = om.readTree(line);
            } catch (Exception e) {
                ObjectNode err = om.createObjectNode();
                err.put("jsonrpc", "2.0").putNull("id");
                err.putObject("error").put("code", -32700).put("message", "Parse error");
                out.println(err);
                continue;
            }
            // 通知（没有 id）不需要回复；本章 server 只收到 notifications/initialized，直接忽略。
            if (!req.has("id") || req.get("id").isNull()) continue;

            ObjectNode resp = om.createObjectNode();
            resp.put("jsonrpc", "2.0");
            resp.set("id", req.get("id"));
            try {
                resp.set("result", demoDispatch(om, req.path("method").asText(""), req.path("params")));
            } catch (RpcError e) {
                resp.putObject("error").put("code", e.code).put("message", e.getMessage());
            } catch (Exception e) {
                resp.putObject("error").put("code", -32603).put("message", "Internal error: " + e.getMessage());
            }
            out.println(resp);
        }
    }

    /** 三类标准请求：initialize 握手、tools/list 发现、tools/call 调用。 */
    private static JsonNode demoDispatch(ObjectMapper om, String method, JsonNode params) throws Exception {
        switch (method) {
            case "initialize": {
                ObjectNode result = om.createObjectNode();
                result.put("protocolVersion", params.path("protocolVersion").asText("2024-11-05"));
                result.set("capabilities", om.readTree("{\"tools\":{\"listChanged\":false}}"));
                result.set("serverInfo", om.readTree("{\"name\":\"demo-mcp\",\"version\":\"0.1.0\"}"));
                return result;
            }
            case "ping":
                return om.createObjectNode();
            case "tools/list": {
                ObjectNode result = om.createObjectNode();
                result.set("tools", om.readTree(DEMO_TOOLS_JSON));
                return result;
            }
            case "tools/call": {
                String tool = params.path("name").asText("");
                JsonNode args = params.path("arguments");
                switch (tool) {
                    case "get_time": {
                        String now = LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss"));
                        return demoTextResult(om, now, false);
                    }
                    case "echo": {
                        if (!args.has("text")) throw new RpcError(-32602, "echo 缺少必填参数 text");
                        return demoTextResult(om, args.path("text").asText(""), false);
                    }
                    default:
                        throw new RpcError(-32602, "未知工具: " + tool);
                }
            }
            default:
                throw new RpcError(-32601, "Method not found: " + method);
        }
    }

    /** MCP tools/call 的标准返回形状：content 数组，每项是一段 text。 */
    private static ObjectNode demoTextResult(ObjectMapper om, String text, boolean isError) {
        ObjectNode result = om.createObjectNode();
        ObjectNode item = result.putArray("content").addObject();
        item.put("type", "text");
        item.put("text", text);
        if (isError) result.put("isError", true);
        return result;
    }

    // ==================================================================
    // 9. 核心循环：与 s01 相同，只是工具表和分发表来自组装好的 ToolPool
    // ==================================================================

    static void agentLoop(Llm llm, List<Msg> messages, ToolPool pool) {
        while (true) {
            JsonNode resp = llm.chat(messages, pool.specs);
            List<Block> blocks = llm.parseAssistant(resp);
            messages.add(Msg.assistant(blocks));   // 先如实入账模型的这一轮

            List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
            if (calls.isEmpty()) return;           // 模型不再要求工具 → 本轮对话结束

            List<Block> results = new ArrayList<>();
            for (Block c : calls) {
                System.out.println("[tool] " + c.name + " " + abbrev(c.input == null ? "{}" : c.input.toString(), 160));
                // 内置工具和 MCP 工具在这里完全同构：按名字查同一张分发表。
                Function<JsonNode, String> handler = pool.handlers.get(c.name);
                String output;
                if (handler == null) {
                    output = "错误：未知工具 " + c.name;
                } else {
                    try {
                        output = handler.apply(c.input);
                    } catch (Exception e) {
                        // 兜底：任何未捕获异常也必须变成可读文本回灌，绝不能让循环崩掉。
                        output = error(e);
                    }
                }
                System.out.println(abbrev(output, 200));
                results.add(Block.toolResult(c.id, output));
            }
            messages.add(Msg.userBlocks(results)); // 真实结果喂回去，循环继续
        }
    }

    // ==================================================================
    // 10. REPL 入口
    // ==================================================================

    private static String buildSystemPrompt(ToolPool pool, Map<String, McpStdioClient> clients) {
        StringBuilder sb = new StringBuilder();
        sb.append("""
                你是一个运行在本机上的编程智能体，由 hoppinzq 创建。
                工作目录：%s
                操作系统：%s（bash 工具将使用 %s 执行命令）
                可用内置工具：bash、read_file、write_file、edit_file、list_files。
                读写文件优先使用专用文件工具（路径相对工作目录；不需要 shell 引号转义）。
                你可以用 bash 工具真正执行命令——先行动，再汇报结果；不要只描述你"打算"做什么。
                执行 rm、kill、format 等破坏性操作前先向用户确认。
                任务完成后，用一段简短中文总结你做了什么。
                """.formatted(System.getProperty("user.dir"),
                System.getProperty("os.name"), isWindows() ? "cmd.exe" : "bash"));
        if (!clients.isEmpty()) {
            sb.append("\n外部工具（来自 MCP 服务器，已并入同一个工具池，直接调用即可）：\n");
            for (Map.Entry<String, McpStdioClient> entry : clients.entrySet()) {
                String prefix = "mcp__" + normalizeToolName(entry.getKey()) + "__";
                List<String> names = pool.specs.stream()
                        .map(t -> t.name)
                        .filter(n -> n.startsWith(prefix))
                        .toList();
                sb.append("- 服务器 ").append(entry.getKey()).append("：")
                  .append(names.isEmpty() ? "（无可用工具）" : String.join("、", names))
                  .append('\n');
            }
            sb.append("MCP 工具名格式为 mcp__服务器__工具；调用前看清参数结构，必填参数传全，名字与大小写要精确。\n");
        }
        return sb.toString();
    }

    private static String abbrev(String s, int max) {
        if (s == null) return "";
        return s.length() <= max ? s : s.substring(0, max) + "…(截断)";
    }

    private static String abbrev(String s) { return abbrev(s, 200); }

    /** /mcp 诊断命令：一目了然看到连了哪些 server、各自发现/挂载了哪些工具。 */
    private static void printMcpStatus(Map<String, McpStdioClient> clients, ToolPool pool) {
        if (clients.isEmpty()) {
            System.out.println("（未连接任何 MCP 服务器）");
            return;
        }
        System.out.println("已连接 MCP 服务器 " + clients.size() + " 个，工具池共 " + pool.specs.size()
                + " 个工具（内置 " + BASE_TOOL_SPECS.length + " + MCP " + (pool.specs.size() - BASE_TOOL_SPECS.length) + "）：");
        for (Map.Entry<String, McpStdioClient> entry : clients.entrySet()) {
            McpStdioClient c = entry.getValue();
            String prefix = "mcp__" + normalizeToolName(entry.getKey()) + "__";
            List<String> mounted = pool.specs.stream().map(t -> t.name).filter(n -> n.startsWith(prefix)).toList();
            List<String> raw = c.tools().stream().map(t -> t.path("name").asText()).toList();
            System.out.println("- " + entry.getKey() + "  serverInfo=" + c.serverInfo()
                    + "  protocol=" + c.protocolVersion()
                    + "  发现工具=" + raw + "  已挂载=" + mounted);
        }
    }

    public static void main(String[] args) {
        // 同一个文件兼做 MCP server：--demo-server 时只跑 JSON-RPC 循环，
        // 不读 .env、不打印任何 stdout 横幅（stdout 专属协议）。
        for (String a : args) {
            if ("--demo-server".equals(a)) {
                try {
                    runDemoServer();
                } catch (Exception e) {
                    System.err.println("[demo-mcp] 运行失败: " + e.getMessage());
                    System.exit(1);
                }
                return;
            }
        }

        System.out.println("s14: MCP Plugin — 能力不够？把外部工具接进同一个工具池");

        // 1. 读配置（.mcp.json 或内置 demo）并逐个连接；单个失败只跳过
        Map<String, McpStdioClient> clients = new LinkedHashMap<>();
        for (ServerSpec spec : loadServerSpecs()) {
            try {
                McpStdioClient client = McpStdioClient.connect(spec);
                clients.put(spec.name, client);
                List<String> names = client.tools().stream().map(t -> t.path("name").asText()).toList();
                System.out.println("[mcp] 已连接 " + spec.name + "（" + client.serverInfo() + "，协议 "
                        + client.protocolVersion() + "），发现 " + names.size() + " 个工具: " + names);
            } catch (Exception e) {
                System.out.println("[mcp] 连接 " + spec.name + " 失败，已跳过: " + e.getMessage());
            }
        }

        // 2. 合并工具池：内置 5 个 + 所有 MCP 工具，统一改名、查冲突、建分发表
        ToolPool pool = assembleToolPool(clients);
        int mcpCount = pool.specs.size() - BASE_TOOL_SPECS.length;
        System.out.println("[mcp] 工具池就绪：内置 " + BASE_TOOL_SPECS.length + " 个 + MCP " + mcpCount + " 个");

        Cfg cfg = Cfg.load();
        Llm llm = new Llm(cfg, buildSystemPrompt(pool, clients));
        System.out.printf("provider=%s  model=%s  工作目录=%s%n输入问题回车发送；/mcp 查看外部工具；q 退出%n%n",
                cfg.provider, cfg.model, WORKDIR);

        List<Msg> history = new ArrayList<>();
        Scanner sc = new Scanner(System.in, StandardCharsets.UTF_8);
        try {
            while (true) {
                System.out.print("s14 >> ");
                if (!sc.hasNextLine()) break;
                String query = sc.nextLine().trim();
                if (query.isEmpty()) continue;
                if (query.equalsIgnoreCase("q") || query.equalsIgnoreCase("exit")) break;
                if (query.equals("/mcp")) {
                    printMcpStatus(clients, pool);
                    System.out.println();
                    continue;
                }
                history.add(Msg.userText(query));
                try {
                    agentLoop(llm, history, pool);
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
        } finally {
            // 退出前统一关闭 stdio 子进程，避免留下孤儿进程
            for (McpStdioClient c : clients.values()) c.close();
        }
        System.out.println("再见。");
    }
}