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
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Scanner;
import java.util.concurrent.TimeUnit;
import java.util.stream.Collectors;
import java.util.stream.Stream;

/**
 * s07_skill_loading —— 目录常驻，全文按需加载
 *
 * <p>领域知识（规范、清单、操作手册）不该在启动时全部塞进 system prompt：
 * 10 份技能全文就是上万 token，且每一轮都要为用不上的那 9 份重复付费。
 * 本章把知识拆成两层：
 * <pre>
 *     启动时（第一层，便宜）：扫描 skills/*&#47;SKILL.md，只把「名称 + 一句话描述」目录放进 system prompt
 *     运行中（第二层，按需）：模型调用 read_skill(name)，完整 SKILL.md 作为 tool_result 进入消息列表
 * </pre>
 * 全文永远不进 system prompt——这既保住了提示词缓存，也让上下文只为真正用到的技能付费。
 *
 * <p><b>为什么保留 s01 的整块内核：</b>循环、消息模型、双协议客户端从 s01 原样内联，
 * 本章只在工具池里多了一个 {@code read_skill}，并在拼装 system prompt 时多了一段技能目录。
 * 每章一个自包含文件，打开即可从头读到尾、单独运行。
 *
 * <p>运行（在仓库根目录执行，skills/ 就在仓库根）：
 * <pre>
 *     bin/run.sh s07_skill_loading
 * </pre>
 * 配置读环境变量，也可写在仓库根 .env（见 .env.example）：
 * PROVIDER / BASE_URL / API_KEY / MODEL。
 *
 * <p>示例提示词：仓库里有哪些技能？用 pdf 技能的描述回答我能做什么
 * <p>示例提示词：先读 code-review 技能的说明，再审查 README.md
 *
 * @author hoppinzq
 */
public class s07_skill_loading {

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
    // 3. 技能加载器：启动时扫描 skills/*/SKILL.md，抽出「名称 + 描述」目录
    // ==================================================================

    /**
     * 技能加载器：把磁盘上的说明书目录读成一张内存注册表。
     *
     * <p>为什么只存名称和描述做目录：目录要在每一轮留在 system prompt 里，
     * 它的成本必须极小；全文只在模型点名时才从内存取出。为什么全文也缓存进内存：
     * read_skill 是热路径，查到就直接返回，不做任何磁盘读取。
     */
    static final class SkillLoader {

        /** 一个技能：frontmatter 里的名称、压成一行的描述，以及完整文件内容。 */
        record Skill(String name, String description, String content) {}

        /** frontmatter 解析结果：name、description 与分隔线之后的正文。 */
        record Frontmatter(String name, String description, String body) {}

        private final Path skillsDir;
        private final Map<String, Skill> skills = new LinkedHashMap<>();

        SkillLoader(Path skillsDir) {
            this.skillsDir = skillsDir;
            scan();
        }

        /** 扫描 skills/*&#47;SKILL.md。目录不存在也不报错——没装技能就是空目录。 */
        void scan() {
            skills.clear();
            if (!Files.isDirectory(skillsDir)) return;
            try {
                Path root = skillsDir.toRealPath();
                List<Path> manifests;
                try (Stream<Path> dirs = Files.list(skillsDir)) {
                    manifests = dirs
                            .map(d -> d.resolve("SKILL.md"))
                            .filter(Files::isRegularFile)
                            .sorted()
                            .toList();
                }
                for (Path manifest : manifests) {
                    // 真实路径必须在 skills/ 之内，防止软链接把任意文件伪装成技能。
                    if (!manifest.toRealPath().startsWith(root)) continue;
                    String content = Files.readString(manifest, StandardCharsets.UTF_8);
                    Frontmatter fm = parseFrontmatter(content);
                    String name = fm.name().isBlank()
                            ? manifest.getParent().getFileName().toString()
                            : fm.name();
                    String description = fm.description().isBlank()
                            ? firstBodyLine(fm.body())
                            : fm.description();
                    // 描述在目录里只占一行：折成列表的分行、多行块都压成单空格。
                    description = description.replaceAll("\\s+", " ").trim();
                    skills.put(name, new Skill(name, description, content));
                }
            } catch (IOException e) {
                System.out.println("[skills] 扫描失败: " + e.getMessage());
            }
        }

        /**
         * 解析开头的 YAML frontmatter（--- 到 ---）。
         *
         * <p>为什么自己写几十行而不引入 YAML 库：技能文件只需要 name / description 两个键，
         * 且描述可能是 `|` 或 `>` 块标量（多行）。这里支持普通标量、引号和块标量，
         * 其余键直接跳过——教学重点在两层加载，不在 YAML 规范。
         */
        static Frontmatter parseFrontmatter(String text) {
            String[] lines = text.split("\\R", -1);
            if (lines.length == 0 || !lines[0].trim().equals("---")) {
                return new Frontmatter("", "", text.trim());
            }
            int end = -1;
            for (int i = 1; i < lines.length; i++) {
                if (lines[i].trim().equals("---")) { end = i; break; }
            }
            if (end < 0) return new Frontmatter("", "", text.trim());   // 没有闭合线 = 没 frontmatter

            String name = "";
            String description = "";
            int i = 1;
            while (i < end) {
                String line = lines[i];
                int colon = line.indexOf(':');
                // 顶层键必须是顶格的 "key: value"；缩进行属于上一个块标量，不单独成键。
                if (colon > 0 && !Character.isWhitespace(line.charAt(0))) {
                    String key = line.substring(0, colon).trim();
                    String value = line.substring(colon + 1).trim();
                    if (value.startsWith("|") || value.startsWith(">")) {
                        List<String> parts = new ArrayList<>();
                        i++;
                        while (i < end && (lines[i].isBlank()
                                || lines[i].startsWith(" ") || lines[i].startsWith("\t"))) {
                            parts.add(lines[i].trim());
                            i++;
                        }
                        value = String.join(" ", parts).trim();
                    } else {
                        value = stripQuotes(value);
                        i++;
                    }
                    if (key.equals("name")) name = value;
                    else if (key.equals("description")) description = value;
                } else {
                    i++;
                }
            }
            String body = String.join("\n", Arrays.copyOfRange(lines, end + 1, lines.length)).trim();
            return new Frontmatter(name, description, body);
        }

        private static String stripQuotes(String v) {
            if (v.length() >= 2
                    && ((v.startsWith("\"") && v.endsWith("\""))
                        || (v.startsWith("'") && v.endsWith("'")))) {
                return v.substring(1, v.length() - 1).trim();
            }
            return v;
        }

        /** 没写 description 时的兜底：正文第一行去掉 Markdown 标题符号。 */
        private static String firstBodyLine(String body) {
            for (String line : body.split("\\R")) {
                String s = line.trim();
                if (!s.isEmpty()) return s.replaceFirst("^#+\\s*", "");
            }
            return "";
        }

        int size() { return skills.size(); }

        /** 第一层：目录。每行「- 名称: 一句话描述」，这是唯一常驻 system prompt 的技能信息。 */
        String catalog() {
            if (skills.isEmpty()) return "（未找到技能）";
            return skills.values().stream()
                    .map(s -> "- " + s.name() + ": " + s.description())
                    .collect(Collectors.joining("\n"));
        }

        /**
         * 第二层：按名称取全文。查的是启动时建好的内存表，绝不把 name 当文件路径用。
         * 名字拼错时返回可用清单而不是抛异常——让模型下一轮能自己纠正。
         */
        String load(String name) {
            Skill skill = skills.get(name);
            if (skill != null) return skill.content();
            String available = skills.isEmpty() ? "无" : String.join(", ", skills.keySet());
            return "错误：未知技能 '" + name + "'。可用技能：" + available;
        }
    }

    /** 从当前目录向上找 skills/，这样在仓库根或章节目录里运行都能找到同一份技能库。 */
    private static Path findSkillsDir() {
        Path dir = Path.of(System.getProperty("user.dir")).toAbsolutePath();
        while (dir != null) {
            Path candidate = dir.resolve("skills");
            if (Files.isDirectory(candidate)) return candidate;
            dir = dir.getParent();
        }
        return Path.of(System.getProperty("user.dir"), "skills");
    }

    // ==================================================================
    // 4. 工具：bash + read_skill。schema 一份定义，两种导出格式在 Llm 里处理
    // ==================================================================

    /** {name, description, inputSchema JSON} —— 后续章节不断往这里加行即可。 */
    private static final String[][] TOOL_SPECS = {
        {"bash", "执行一条 Shell 命令并返回输出。工作目录为当前目录。",
         """
         {"type":"object","properties":{"command":{"type":"string","description":"要执行的命令"}},"required":["command"]}
         """},
        {"read_skill", "按名称读取某个技能的完整说明书（SKILL.md 全文）。当任务涉及特定领域规范、流程或最佳实践时调用；可用技能见系统提示中的技能目录。",
         """
         {"type":"object","properties":{"name":{"type":"string","description":"技能名称，例如 code-review、pdf"}},"required":["name"]}
         """},
    };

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

    // ==================================================================
    // 5. 核心循环：向模型要下一步；有 tool_use 就执行并回灌，没有就结束
    // ==================================================================

    static void agentLoop(Llm llm, List<Msg> messages, SkillLoader skills) {
        while (true) {
            JsonNode resp = llm.chat(messages);
            List<Block> blocks = llm.parseAssistant(resp);
            messages.add(Msg.assistant(blocks));   // 先如实入账模型的这一轮

            List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
            if (calls.isEmpty()) return;           // 模型不再要求工具 → 本轮对话结束

            List<Block> results = new ArrayList<>();
            for (Block c : calls) {
                String output;
                if ("read_skill".equals(c.name)) {
                    // 第二层：模型点名要的书，全文从内存表里取出，作为 tool_result 回灌。
                    String name = c.input.path("name").asText("");
                    System.out.println("[read_skill] " + name);
                    output = skills.load(name);
                    if (output.startsWith("错误：")) {
                        System.out.println(output);
                    } else {
                        System.out.println("已加载技能 '" + name + "' 全文（" + output.length() + " 字符）");
                    }
                } else {
                    String command = c.input.path("command").asText("");
                    System.out.println("$ " + command);
                    output = runBash(command);
                    System.out.println(abbrev(output, 200));
                }
                results.add(Block.toolResult(c.id, output)); // 全文进消息列表，system prompt 原封不动
            }
            messages.add(Msg.userBlocks(results));
        }
    }

    // ==================================================================
    // 6. REPL 入口
    // ==================================================================

    private static String buildSystemPrompt(SkillLoader skills) {
        boolean windows = System.getProperty("os.name").toLowerCase().contains("win");
        return """
                你是一个运行在本机上的编程智能体，由 hoppinzq 创建。
                工作目录：%s
                操作系统：%s（bash 工具将使用 %s 执行命令）
                你可以用 bash 工具真正执行命令——先行动，再汇报结果；不要只描述你"打算"做什么。
                执行 rm、kill、format 等破坏性操作前先向用户确认。

                可用技能（这里只是目录：名称 + 一句话描述）：
                %s

                处理不熟悉的主题、需要遵循特定规范或标准流程时，先用 read_skill 工具按名称读取该技能的完整说明书，
                读懂之后再动手。不要凭印象猜测规范。
                任务完成后，用一段简短中文总结你做了什么。
                """.formatted(System.getProperty("user.dir"),
                System.getProperty("os.name"), windows ? "cmd.exe" : "bash",
                skills.catalog());
    }

    private static String abbrev(String s, int max) {
        if (s == null) return "";
        return s.length() <= max ? s : s.substring(0, max) + "…(截断)";
    }

    private static String abbrev(String s) { return abbrev(s, 200); }

    public static void main(String[] args) {
        Cfg cfg = Cfg.load();
        Path skillsDir = findSkillsDir();
        SkillLoader skills = new SkillLoader(skillsDir);   // 启动时扫描一次，目录常驻
        Llm llm = new Llm(cfg, buildSystemPrompt(skills));
        System.out.println("s07: Skill Loading — 目录常驻，全文按需加载");
        System.out.printf("provider=%s  model=%s%n输入问题回车发送；q 退出%n", cfg.provider, cfg.model);
        System.out.println("已扫描技能目录 " + skillsDir + "（" + skills.size() + " 个技能）:");
        System.out.println(skills.catalog());
        System.out.println();

        List<Msg> history = new ArrayList<>();
        Scanner sc = new Scanner(System.in, StandardCharsets.UTF_8);
        while (true) {
            System.out.print("s07 >> ");
            if (!sc.hasNextLine()) break;
            String query = sc.nextLine().trim();
            if (query.isEmpty()) continue;
            if (query.equalsIgnoreCase("q") || query.equalsIgnoreCase("exit")) break;
            history.add(Msg.userText(query));
            try {
                agentLoop(llm, history, skills);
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