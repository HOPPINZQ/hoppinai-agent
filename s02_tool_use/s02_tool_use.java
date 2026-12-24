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
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Scanner;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Function;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/**
 * s02_tool_use —— 多一个工具，只加一个 handler
 *
 * <p>s01 用一个 while 循环 + bash 证明了智能体的最小骨架。本章把"工具执行"那一行
 * 从硬编码的 runBash 换成一张分发表 {@code Map<String, Function<JsonNode, String>>}：
 * <pre>
 *     s01: output = runBash(c.input.path("command").asText(""));
 *     s02: output = TOOL_HANDLERS.get(c.name).apply(c.input);
 * </pre>
 * 从此加一个工具只需要做两件事：往 {@link #TOOL_SPECS} 加一条 JSON schema，
 * 往 {@link #TOOL_HANDLERS} 加一行映射。循环体、tool_use 判断、tool_result 回灌
 * 全部与 s01 一字不差。
 *
 * <p><b>为什么要专用文件工具，bash 明明什么都能干：</b>bash 没有给 Agent 增加新能力，
 * 但让模型把"读这个文件"翻译成 shell 语法——引号、转义、多行文本——是模型出错最多的地方。
 * 专用工具把意图变成结构化参数（path / content），Harness 看到的不再是一条不透明命令，
 * 而是具名操作：s03 才能按工具和路径决定放行或拒绝，s04 才能在统一 hook 点记录。
 * 本章同时给出 list_files（列目录/按模式找文件）与 search_content（ripgrep 全文搜索），
 * 让模型在陌生代码库里"找东西"从反复猜路径变成一次查询。
 *
 * <p><b>引擎降级：</b>search_content 优先使用仓库自带的 bin/ripgrep 跨平台二进制
 * （也认环境变量 RG_PATH）；找不到时退到系统自带的 grep（Unix）或 findstr（Windows），
 * 保证工具在任何机器上都能用——只是正则语法与输出细节略有差异。
 *
 * <p><b>为什么章与章之间刻意重复：</b>Cfg / Block / Msg / Llm / agentLoop 全部原样内联自
 * s01，不 import 任何共享包。打开这一个文件即可从头读到尾、单独运行；重复是代价最小的一种清晰。
 *
 * <p>运行：
 * <pre>
 *     bin/run.sh s02_tool_use              # Linux / macOS / Git Bash
 *     DEEPSEEK_API_KEY=xxx bin/run.sh s02_tool_use
 * </pre>
 * 配置读环境变量，也可写在仓库根 .env（见 .env.example）：
 * PROVIDER / BASE_URL / API_KEY / MODEL。
 *
 * <p>示例提示词：读取 s01_agent_loop/s01_agent_loop.java 的前 20 行并总结它分几段
 * <p>示例提示词：在当前目录创建 hello.txt 写入"你好，智能体"，再读出来验证
 * <p>示例提示词：用 search_content 找一下 BOOL_GLOB 在哪些文件里出现
 *
 * @author hoppinzq
 */
public class s02_tool_use {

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
    // 3. 工具定义：一份 schema 同时喂给两种协议（Llm 里分叉导出格式）
    // ==================================================================

    /** 工作目录：所有文件工具的路径都以它为沙箱边界。 */
    private static final Path WORKDIR = Path.of(System.getProperty("user.dir")).toAbsolutePath().normalize();

    /** 单次工具结果的最大字符数：再长就截断，防止一次输出撑爆上下文。 */
    private static final int MAX_RESULT_CHARS = 50_000;

    /**
     * {name, description, inputSchema JSON} —— 加一个工具就往这里加一条。
     * 描述文案本身也是提示工程：模型选不选、怎么用某个工具，很大程度由这几句话决定。
     */
    private static final String[][] TOOL_SPECS = {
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
        {"search_content", "用正则表达式搜索代码内容，返回 路径:行号:内容 的匹配行。优先用 ripgrep。",
         """
         {"type":"object","properties":{"pattern":{"type":"string","description":"正则表达式"},"path":{"type":"string","description":"搜索目录或文件，默认当前工作目录"},"file_type":{"type":"string","description":"按文件类型过滤，如 java、py、js（ripgrep --type）"},"case_sensitive":{"type":"boolean","description":"是否区分大小写，默认 false"}},"required":["pattern"]}
         """},
    };

    private static JsonNode jsonOrNull(String src) {
        try {
            return Llm.OM.readTree(src);
        } catch (Exception e) {
            return Llm.OM.createObjectNode();
        }
    }

    // -- 3.1 工具实现：每个工具一个独立方法，入参是模型给的 JsonNode，出参永远是字符串 --

    /**
     * 路径沙箱：把模型给的路径解析成绝对路径，并校验它仍落在工作目录内。
     * 相对路径以工作目录为基准；越界（比如一串 ../ 跳出去）直接拒绝并说明原因。
     * 本章只做最简单的边界校验——完整的权限体系（谁能执行这个工具）在 s03 展开。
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

    /** 把失败变成模型能读懂、能据此重试的一句话——错误文案是写给模型看的，不是给日志看的。 */
    private static String error(Exception e) {
        String msg = e.getMessage();
        return "错误：" + (msg == null || msg.isBlank() ? e.getClass().getSimpleName() : msg);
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
     * 宁可让模型带着清楚的错误信息重试，也不替它赌一个"可能改错地方"的结果——
     * 0 次说明它看错了文件，多次说明片段不够独特，两者都应该在执行前暴露。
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

    /**
     * 定位仓库自带的 ripgrep 二进制（版本 15.2.0，按 OS/架构选文件名）。
     * 顺序：环境变量 RG_PATH → 从工作目录向上找 bin/ripgrep/。都不行返回 null 交由调用方降级。
     */
    private static Path locateRg() {
        String env = System.getenv("RG_PATH");
        if (env != null && !env.isBlank()) {
            Path p = Path.of(env);
            if (Files.isRegularFile(p)) return p;
        }
        String name = rgBinaryName();
        if (name == null) return null;
        Path dir = WORKDIR;
        for (int i = 0; i < 6 && dir != null; i++) {
            Path cand = dir.resolve("bin").resolve("ripgrep").resolve(name);
            if (Files.isRegularFile(cand)) return cand;
            dir = dir.getParent();
        }
        return null;
    }

    /** 内置 ripgrep 文件名：仓库只带了 Windows x86_64、Linux x86_64/aarch64 三个平台。 */
    private static String rgBinaryName() {
        String os = System.getProperty("os.name", "").toLowerCase();
        String arch = System.getProperty("os.arch", "").toLowerCase();
        boolean arm = arch.contains("aarch64") || arch.contains("arm64");
        if (os.contains("win")) return "rg-15.2.0-x86_64-pc-windows-msvc.exe";
        if (os.contains("linux")) return arm
                ? "rg-15.2.0-aarch64-unknown-linux-musl"
                : "rg-15.2.0-x86_64-unknown-linux-musl";
        // macOS 没有随仓库分发二进制，直接返回 null 走 grep 降级。
        return null;
    }

    /**
     * search_content：ripgrep 优先，找不到时降级到系统 grep / findstr。
     * 为什么还要降级：内置二进制是给"开箱即用"准备的，但工具不能因为换了台机器就失效；
     * grep/findstr 到处都有，代价是正则语法和参数能力弱一些（例如 findstr 的 /r 正则子集），
     * 输出格式仍尽量保持 路径:行号:内容，让模型不必感知引擎差异。
     */
    private static String runSearchContent(JsonNode in) {
        try {
            String pattern = in.path("pattern").asText("");
            if (pattern.isBlank()) return "错误：pattern 不能为空";
            String rawPath = in.path("path").asText(".");
            Path base = safePath(rawPath);
            if (!Files.exists(base)) return "错误：路径不存在: " + rawPath;
            String pathArg = WORKDIR.equals(base) ? "." : WORKDIR.relativize(base).toString().replace('\\', '/');
            String fileType = in.path("file_type").asText("");
            boolean caseSensitive = in.path("case_sensitive").asBoolean(false);

            Path rg = locateRg();
            ProcessBuilder pb;
            if (rg != null) {
                List<String> args = new ArrayList<>();
                args.add(rg.toString());
                args.add("--line-number");
                args.add("--with-filename");
                args.add("--color=never");
                args.add("--no-heading");
                args.add(caseSensitive ? "--case-sensitive" : "--ignore-case");
                if (!fileType.isBlank()) {
                    args.add("--type");
                    args.add(fileType);
                }
                args.add("--");
                args.add(pattern);
                // 搜索整个工作目录时不传路径参数：rg 默认遍历当前目录，输出里也不带 "./" 前缀。
                if (!WORKDIR.equals(base)) args.add(pathArg);
                pb = new ProcessBuilder(args);
            } else if (isWindows()) {
                // 降级引擎一：Windows 自带的 findstr（/s 递归、/n 行号、/r 正则）。
                // 注意：findstr 是正则子集，且不支持 --type 文件类型过滤。
                String flags = caseSensitive ? "/s /n /r" : "/s /n /i /r";
                String cmd = "findstr " + flags + " \"" + pattern + "\" \"" + pathArg + "\\*\"";
                pb = new ProcessBuilder("cmd.exe", "/c", cmd);
            } else {
                // 降级引擎二：Unix 自带的 grep -rn（-E 扩展正则、-I 跳过二进制文件）。
                List<String> args = new ArrayList<>(List.of("grep", "-rn", "-E", "-I"));
                if (!caseSensitive) args.add("-i");
                args.add("--");
                args.add(pattern);
                args.add(pathArg);
                pb = new ProcessBuilder(args);
            }
            pb.directory(WORKDIR.toFile());
            pb.redirectErrorStream(true);
            String result = execSearch(pb);
            if (result.startsWith("错误：") || result.equals("没有找到匹配的内容")) return result;

            // 结果限流：最多 50 行 + 总字数上限，防止一个宽泛的正则把上下文吞掉。
            String[] lines = result.split("\n");
            if (lines.length > 50) {
                result = String.join("\n", java.util.Arrays.copyOf(lines, 50))
                        + "\n... (共 " + lines.length + " 行匹配，仅显示前 50 行；请收窄 pattern 或 path)";
            }
            return abbrev(result, MAX_RESULT_CHARS);
        } catch (Exception e) {
            return error(e);
        }
    }

    /** 运行搜索子进程：独立看门狗防挂死（30s 超时强杀），输出统一转字符串。 */
    private static String execSearch(ProcessBuilder pb) throws Exception {
        Process p = pb.start();
        AtomicBoolean timedOut = new AtomicBoolean(false);
        Thread watchdog = new Thread(() -> {
            try {
                if (!p.waitFor(30, TimeUnit.SECONDS)) {
                    timedOut.set(true);
                    p.destroyForcibly();
                }
            } catch (InterruptedException ignored) {
                // 进程已提前退出，看门狗无事可做
            }
        });
        watchdog.setDaemon(true);
        watchdog.start();

        String out;
        try (var stream = p.getInputStream()) {
            out = new String(stream.readAllBytes(), nativeCharset());
        }
        p.waitFor();
        watchdog.interrupt();
        if (timedOut.get()) return "错误：搜索超时(30s)，请缩小搜索范围";
        int exit = p.exitValue();
        out = out.strip();
        // rg / grep / findstr 都以退出码 1 表示"没有匹配"；>=2 才是真正的执行错误。
        if (exit >= 2) return "错误：搜索执行失败(exit " + exit + ")\n" + abbrev(out, 2000);
        if (out.isEmpty()) return "没有找到匹配的内容";
        return out;
    }

    // ==================================================================
    // 4. 分发表：工具名 → 处理函数。加一个工具 = TOOL_SPECS 加一条 + 这里加一行
    // ==================================================================

    /**
     * 这一张 map 就是 s02 的全部秘密：循环只认"名字 → 函数"，不关心具体是哪个工具。
     * 处理器统一接收 JsonNode、返回 String，所以增删工具都不需要改循环一行。
     */
    private static final Map<String, Function<JsonNode, String>> TOOL_HANDLERS = Map.of(
            "bash", s02_tool_use::runBash,
            "read_file", s02_tool_use::runReadFile,
            "write_file", s02_tool_use::runWriteFile,
            "edit_file", s02_tool_use::runEditFile,
            "list_files", s02_tool_use::runListFiles,
            "search_content", s02_tool_use::runSearchContent
    );

    // ==================================================================
    // 5. 核心循环：与 s01 完全一致，只有工具执行那一行从硬编码变成查表
    // ==================================================================

    static void agentLoop(Llm llm, List<Msg> messages) {
        while (true) {
            JsonNode resp = llm.chat(messages);
            List<Block> blocks = llm.parseAssistant(resp);
            messages.add(Msg.assistant(blocks));   // 先如实入账模型的这一轮

            List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
            if (calls.isEmpty()) return;           // 模型不再要求工具 → 本轮对话结束

            List<Block> results = new ArrayList<>();
            for (Block c : calls) {
                // 按模型返回的原始顺序逐个执行（模型可能一次要调多个工具）。
                System.out.println("[tool] " + c.name + " " + abbrev(c.input == null ? "{}" : c.input.toString(), 160));
                // s01 这里是硬编码 runBash(...)；s02 只改成按名字查表分发。
                Function<JsonNode, String> handler = TOOL_HANDLERS.get(c.name);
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
    // 6. REPL 入口
    // ==================================================================

    private static boolean isWindows() {
        return System.getProperty("os.name").toLowerCase().contains("win");
    }

    /** 子进程输出的字符集：Windows 用系统 ANSI 代码页，类 Unix 用 UTF-8。 */
    private static Charset nativeCharset() {
        return isWindows()
                ? Charset.forName(System.getProperty("native.encoding", "UTF-8"))
                : StandardCharsets.UTF_8;
    }

    private static String buildSystemPrompt() {
        return """
                你是一个运行在本机上的编程智能体，由 hoppinzq 创建。
                工作目录：%s
                操作系统：%s（bash 工具将使用 %s 执行命令）
                可用工具：bash、read_file、write_file、edit_file、list_files、search_content。
                读写文件优先使用专用文件工具（路径相对工作目录；不需要 shell 引号转义）。
                在陌生代码库里找代码，先用 search_content 或 list_files，不要靠猜路径。
                你可以用 bash 工具真正执行命令——先行动，再汇报结果；不要只描述你"打算"做什么。
                执行 rm、kill、format 等破坏性操作前先向用户确认。
                任务完成后，用一段简短中文总结你做了什么。
                """.formatted(System.getProperty("user.dir"),
                System.getProperty("os.name"), isWindows() ? "cmd.exe" : "bash");
    }

    private static String abbrev(String s, int max) {
        if (s == null) return "";
        return s.length() <= max ? s : s.substring(0, max) + "…(截断)";
    }

    private static String abbrev(String s) { return abbrev(s, 200); }

    public static void main(String[] args) {
        Cfg cfg = Cfg.load();
        Llm llm = new Llm(cfg, buildSystemPrompt());
        System.out.println("s02: Tool Use — 加一个工具，只加一个 handler");
        System.out.printf("provider=%s  model=%s  工作目录=%s%n输入问题回车发送；q 退出%n%n",
                cfg.provider, cfg.model, WORKDIR);
        System.out.println("搜索引擎: " + (locateRg() != null ? locateRg() : "ripgrep 未找到，降级为 "
                + (isWindows() ? "findstr" : "grep")));
        System.out.println();

        List<Msg> history = new ArrayList<>();
        Scanner sc = new Scanner(System.in, StandardCharsets.UTF_8);
        while (true) {
            System.out.print("s02 >> ");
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