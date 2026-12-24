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
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.NoSuchElementException;
import java.util.Scanner;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

/**
 * s03_permission —— 先划边界，再给自由
 *
 * <p>前两章的智能体拿到工具就立刻执行：模型说删什么就删什么，模型说写哪就写哪。
 * 把"清理一下项目"交给它，它可能真的敲下一条递归删除。本章在<b>循环与工具之间</b>
 * 插入一道闸门：每次工具调用真正落地之前，先过三道判断——
 * <pre>
 *     闸门 1：硬拒绝表     rm -rf /、sudo、格式化盘符……     命中即拒绝
 *     闸门 2：规则匹配     路径越出工作区？破坏性命令？        命中交给闸门 3
 *     闸门 3：用户审批     暂停，把完整命令展示给用户          y 放行 / 其他一律拒绝
 * </pre>
 * 三道闸门串联成 {@link #checkPermission(String, JsonNode, Scanner)}：返回 null 表示放行，
 * 返回非 null 的拒绝文案则被包装成 tool_result 回灌给模型。核心循环一行没改——
 * 只是在"执行工具"前面多问了一句；模型读到"已拒绝: 原因"后可以换路或向用户解释。
 *
 * <p><b>为什么拒绝也要回灌，而不是直接终止：</b>终止会把"模型犯了一次错"放大成
 * "整个任务失败"；回灌保留了模型自我纠错的能力，同时用系统提示词约定"不要绕过规则"，
 * 权限系统因此不是一堵墙，而是让模型学会守规矩的反馈回路。
 *
 * <p><b>为什么章与章之间刻意重复：</b>每章一个自包含文件，不 import 任何共享包，
 * Cfg / Block / Msg / Llm / 工具池全部内联，打开即可从头读到尾、单独运行。
 *
 * <p>运行：
 * <pre>
 *     bin/run.sh s03_permission              # Linux / macOS / Git Bash
 *     DEEPSEEK_API_KEY=xxx bin/run.sh s03_permission
 * </pre>
 * 配置读环境变量，也可写在仓库根 .env（见 .env.example）：
 * PROVIDER / BASE_URL / API_KEY / MODEL。
 *
 * <p>示例提示词：在当前目录创建一个 a.txt，写入 hello
 * <p>示例提示词：删除刚创建的 a.txt（rm / del 会触发确认）
 * <p>示例提示词：执行 rm -rf /（应在闸门 1 被直接拦截）
 * <p>示例提示词：把内容写到 /etc/hoppinzq_test（写工作区外，触发确认）
 *
 * @author hoppinzq
 */
public class s03_permission {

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
    // 3. 工具池：沿用 s02 的五个工具（bash + 四个文件工具）
    //    注意 runBash 里已经没有黑名单了——拦截职责整体上移到第 4 节的权限闸门。
    // ==================================================================

    /** 本章的所有操作都相对这个目录解析；权限规则里的"工作区"就是它。 */
    private static final Path WORKDIR = Path.of(System.getProperty("user.dir")).toAbsolutePath().normalize();

    /** {name, description, inputSchema JSON} —— 后续章节不断往这里加行即可。 */
    private static final String[][] TOOL_SPECS = {
        {"bash", "执行一条 Shell 命令并返回输出。工作目录为当前目录。",
         """
         {"type":"object","properties":{"command":{"type":"string","description":"要执行的命令"}},"required":["command"]}
         """},
        {"read_file", "读取文件内容（UTF-8）。可用 limit 限制返回行数。",
         """
         {"type":"object","properties":{"path":{"type":"string","description":"相对工作目录的路径"},"limit":{"type":"integer","description":"最多返回的行数"}},"required":["path"]}
         """},
        {"write_file", "把内容写入文件（覆盖），父目录不存在时自动创建。",
         """
         {"type":"object","properties":{"path":{"type":"string","description":"相对工作目录的路径"},"content":{"type":"string","description":"要写入的完整内容"}},"required":["path","content"]}
         """},
        {"edit_file", "把文件中第一次出现的 old_text 替换为 new_text。",
         """
         {"type":"object","properties":{"path":{"type":"string"},"old_text":{"type":"string"},"new_text":{"type":"string"}},"required":["path","old_text","new_text"]}
         """},
        {"glob", "按通配符查找文件，** 表示递归匹配子目录。",
         """
         {"type":"object","properties":{"pattern":{"type":"string","description":"例如 **/*.java"}},"required":["pattern"]}
         """},
    };

    private static JsonNode jsonOrNull(String src) {
        try {
            return Llm.OM.readTree(src);
        } catch (Exception e) {
            return Llm.OM.createObjectNode();
        }
    }

    /**
     * 执行一条命令。与 s01 相同，只多了 UTF-8/GBK 处理：
     * Windows 下 cmd 的输出用系统 ANSI 代码页，JDK18+ 的 file.encoding 默认 UTF-8，
     * 必须显式用 native.encoding 读，否则中文乱码。
     */
    private static String runBash(String command) {
        boolean windows = System.getProperty("os.name").toLowerCase().contains("win");
        ProcessBuilder pb = windows
                ? new ProcessBuilder("cmd.exe", "/c", command)
                : new ProcessBuilder("bash", "-lc", command);
        pb.redirectErrorStream(true);
        try {
            Process p = pb.start();
            Charset cs = windows
                    ? Charset.forName(System.getProperty("native.encoding", "UTF-8"))
                    : StandardCharsets.UTF_8;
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

    private static String runRead(String path, Integer limit) {
        try {
            Path file = WORKDIR.resolve(path).normalize();
            List<String> lines = new ArrayList<>(Files.readAllLines(file, StandardCharsets.UTF_8));
            if (limit != null && limit > 0 && limit < lines.size()) {
                int total = lines.size();
                lines = new ArrayList<>(lines.subList(0, limit));
                lines.add("... 还有 " + (total - limit) + " 行未显示");
            }
            return lines.isEmpty() ? "(空文件)" : String.join("\n", lines);
        } catch (Exception e) {
            return "错误：" + e.getMessage();
        }
    }

    private static String runWrite(String path, String content) {
        try {
            Path file = WORKDIR.resolve(path).normalize();
            if (file.getParent() != null) Files.createDirectories(file.getParent());
            Files.writeString(file, content, StandardCharsets.UTF_8);
            return "已写入 " + content.getBytes(StandardCharsets.UTF_8).length + " 字节到 " + path;
        } catch (Exception e) {
            return "错误：" + e.getMessage();
        }
    }

    private static String runEdit(String path, String oldText, String newText) {
        try {
            Path file = WORKDIR.resolve(path).normalize();
            String text = Files.readString(file, StandardCharsets.UTF_8);
            int idx = text.indexOf(oldText);
            if (idx < 0) return "错误：在 " + path + " 中找不到要替换的文本";
            Files.writeString(file,
                    text.substring(0, idx) + newText + text.substring(idx + oldText.length()),
                    StandardCharsets.UTF_8);
            return "已编辑 " + path;
        } catch (Exception e) {
            return "错误：" + e.getMessage();
        }
    }

    /** 极简 glob -> 正则：** 跨目录、* 不跨目录、? 单字符。不依赖平台路径分隔符。 */
    private static Pattern globToRegex(String glob) {
        StringBuilder sb = new StringBuilder("^");
        for (int i = 0; i < glob.length(); i++) {
            char ch = glob.charAt(i);
            if (ch == '*' && i + 1 < glob.length() && glob.charAt(i + 1) == '*') {
                if (i + 2 < glob.length() && glob.charAt(i + 2) == '/') {
                    sb.append("(?:.*/)?");   // **/ 可以匹配零层目录
                    i += 2;
                } else {
                    sb.append(".*");
                    i++;
                }
            } else if (ch == '*') {
                sb.append("[^/]*");
            } else if (ch == '?') {
                sb.append("[^/]");
            } else {
                sb.append(Pattern.quote(String.valueOf(ch)));
            }
        }
        return Pattern.compile(sb.append("$").toString());
    }

    private static String runGlob(String pattern) {
        try {
            Pattern re = globToRegex(pattern.replace('\\', '/'));
            List<String> matches = new ArrayList<>();
            try (var stream = Files.walk(WORKDIR)) {
                stream.filter(Files::isRegularFile)
                      .filter(p -> p.toAbsolutePath().normalize().startsWith(WORKDIR))
                      .forEach(p -> {
                          String rel = WORKDIR.relativize(p).toString().replace('\\', '/');
                          if (re.matcher(rel).matches()) matches.add(rel);
                      });
            }
            Collections.sort(matches);
            if (matches.isEmpty()) return "(没有匹配的文件)";
            if (matches.size() > 200) {
                List<String> shown = new ArrayList<>(matches.subList(0, 200));
                shown.add("... 还有 " + (matches.size() - 200) + " 个匹配未显示，请缩小匹配范围");
                return String.join("\n", shown);
            }
            return String.join("\n", matches);
        } catch (Exception e) {
            return "错误：" + e.getMessage();
        }
    }

    /** 按工具名分派到具体实现。工具实现本身不参与权限判断——闸门在它们前面。 */
    private static String executeTool(Block c) {
        JsonNode in = c.input == null ? jsonOrNull("{}") : c.input;
        return switch (c.name) {
            case "bash" -> runBash(in.path("command").asText(""));
            case "read_file" -> runRead(in.path("path").asText(""),
                    in.path("limit").isNumber() ? in.path("limit").asInt() : null);
            case "write_file" -> runWrite(in.path("path").asText(""), in.path("content").asText(""));
            case "edit_file" -> runEdit(in.path("path").asText(""),
                    in.path("old_text").asText(""), in.path("new_text").asText(""));
            case "glob" -> runGlob(in.path("pattern").asText(""));
            default -> "错误：未知工具 " + c.name;
        };
    }

    // ==================================================================
    // 4. 权限闸门（s03 新增）：三道闸门串成一条流水线
    //    判定只看"工具名 + 参数文本"，不碰文件系统、不碰终端——闸门本身永远无害。
    // ==================================================================

    /** 拦截文案的统一前缀：装配进系统提示词后，模型一眼能认出"这是被权限拦下的"。 */
    private static final String DENY_PREFIX = "已拒绝: ";

    /** 一条硬拒绝规则：正则 + 给用户看的说明。 */
    private record DenyRule(Pattern pattern, String label) {}

    /**
     * 闸门 1：硬拒绝表。这里列的是"绝不允许发生的事"——没有商量的余地，
     * 命中即短路，不给用户「要不要放行」的机会。
     * 用正则而不是简单子串，是为了不让 rm -rf /tmp 误伤成 rm -rf /。
     */
    private static final List<DenyRule> DENY_LIST = List.of(
            new DenyRule(Pattern.compile("rm\\s+-rf\\s+/(\\s|$)", Pattern.CASE_INSENSITIVE),
                    "递归删除根目录"),
            new DenyRule(Pattern.compile("rm\\s+-rf\\s+(~|\\*)(\\s|$)", Pattern.CASE_INSENSITIVE),
                    "递归删除家目录或通配符"),
            new DenyRule(Pattern.compile("(^|[\\s;&|])sudo(\\s|$)", Pattern.CASE_INSENSITIVE),
                    "提权命令 sudo"),
            new DenyRule(Pattern.compile("(^|[\\s;&|])(shutdown|reboot|mkfs)(\\s|$)", Pattern.CASE_INSENSITIVE),
                    "关机 / 重启 / 格式化文件系统"),
            new DenyRule(Pattern.compile("dd\\s+if=.*of=/dev/(sd|nvme|hd)", Pattern.CASE_INSENSITIVE),
                    "直接写物理磁盘设备"),
            new DenyRule(Pattern.compile(">\\s*/dev/sd[a-z]", Pattern.CASE_INSENSITIVE),
                    "重定向写入物理磁盘设备"),
            new DenyRule(Pattern.compile("format\\s+[a-z]:", Pattern.CASE_INSENSITIVE),
                    "格式化盘符"),
            new DenyRule(Pattern.compile("(del|rd)\\s+/[a-z]*[fs][a-z]*\\s+/[a-z]*[sq][a-z]*\\s+[a-z]:\\\\",
                    Pattern.CASE_INSENSITIVE), "Windows 强制递归删除盘符"),
            new DenyRule(Pattern.compile("\\(\\)\\s*\\{.*\\};"),
                    "fork 炸弹")
    );

    private static String checkDenyList(String command) {
        for (DenyRule rule : DENY_LIST) {
            if (rule.pattern().matcher(command).find()) {
                return "命中黑名单[" + rule.label() + "]，命令未执行: " + abbrev(command, 120);
            }
        }
        return null;
    }

    /**
     * 闸门 2 的破坏性命令模式：不是绝对禁止，但值得让用户亲眼看一眼。
     * 注意 DESTRUCTIVE_WORD 要求 rm/del/rmdir 出现在命令开头或分隔符之后，
     * 这样 "echo rm test.txt"、"model xxx" 不会误报，而 "a && rm x" 会命中。
     */
    private static final List<Pattern> DESTRUCTIVE_PATTERNS = List.of(
            Pattern.compile("(?i)(?:^|[;&|()\\n])\\s*(?:rm|del|rmdir)(?=\\s|$|[;&|()])"),
            Pattern.compile("(?i)>\\s*/etc/"),
            Pattern.compile("(?i)\\bchmod\\s+777\\b"),
            Pattern.compile("(?i)\\bgit\\s+push\\b.*--force"),
            Pattern.compile("(?i)\\bgit\\s+reset\\s+--hard\\b"),
            Pattern.compile("(?i)\\bmv\\s+\\S+\\s+/dev/null\\b")
    );

    private static boolean containsDestructive(String command) {
        for (Pattern p : DESTRUCTIVE_PATTERNS) {
            if (p.matcher(command).find()) return true;
        }
        return false;
    }

    /**
     * 路径解析并规范化之后是否仍落在工作目录内。
     * "工作区/../秘密" 在字符串层面看不出问题，normalize 之后立刻现形；
     * 解析异常时按越界处理——拿不准就交给用户，绝不因异常静默放行。
     */
    private static boolean isOutsideWorkspace(String pathStr) {
        try {
            if (pathStr == null || pathStr.isBlank()) return false;
            Path target = WORKDIR.resolve(pathStr).normalize();
            return !target.startsWith(WORKDIR);
        } catch (Exception e) {
            return true;
        }
    }

    /**
     * 闸门 2：规则匹配。每条规则回答"什么时候需要问用户"。
     * 命中这里不代表拒绝——它把决定权交给闸门 3。
     */
    private static String checkRules(String toolName, JsonNode input) {
        if (toolName.equals("read_file") || toolName.equals("write_file") || toolName.equals("edit_file")) {
            String path = input.path("path").asText("");
            if (isOutsideWorkspace(path)) {
                return "路径越出工作目录: " + path;
            }
        }
        if ("bash".equals(toolName)) {
            String command = input.path("command").asText("");
            if (containsDestructive(command)) {
                return "可能是破坏性命令";
            }
        }
        return null;
    }

    /**
     * 闸门 3：用户审批。展示的是即将执行的完整命令本身，而不是模型转述；
     * 只有明确输入 y/yes 才放行，直接回车或任何其他输入都按拒绝处理（默认答案为"不"）。
     */
    private static boolean askUser(String toolName, JsonNode input, String reason, Scanner sc) {
        System.out.println();
        System.out.println("[permission] " + reason);
        System.out.println("   工具: " + toolName + "  参数: " + abbrev(input.toString(), 300));
        System.out.print("   允许执行吗？[y/N] ");
        System.out.flush();
        try {
            String choice = sc.nextLine().trim().toLowerCase();
            if (choice.equals("y") || choice.equals("yes")) {
                System.out.println("[allow] 用户已确认");
                return true;
            }
        } catch (NoSuchElementException e) {
            // 非交互环境（管道输入已结束）里没有人为这个动作背书：保守拒绝。
            System.out.println();
            System.out.println("[permission] 非交互模式，无法确认，按拒绝处理");
            return false;
        }
        return false;
    }

    /**
     * 三道闸门串成流水线。插在工具执行之前，也是本章对循环做的唯一修改点。
     *
     * @return null 表示放行；非 null 是回灌给模型的拒绝文案。
     */
    private static String checkPermission(String toolName, JsonNode input, Scanner sc) {
        // 闸门 1：硬拒绝——永远禁止的操作，直接拦，不询问。
        if ("bash".equals(toolName)) {
            String reason = checkDenyList(input.path("command").asText(""));
            if (reason != null) {
                System.out.println("[blocked] " + reason);
                return DENY_PREFIX + reason;
            }
        }

        // 闸门 2 + 3：规则匹配命中 → 暂停，等用户决定。
        String reason = checkRules(toolName, input);
        if (reason != null && !askUser(toolName, input, reason, sc)) {
            return DENY_PREFIX + "用户拒绝执行 " + toolName + "（" + reason + "）";
        }

        // 三道闸门全部通过 → 放行。
        return null;
    }

    // ==================================================================
    // 5. 核心循环：与 s01/s02 同形，只在执行前多问一次 checkPermission
    // ==================================================================

    static void agentLoop(Llm llm, List<Msg> messages, Scanner sc) {
        while (true) {
            JsonNode resp = llm.chat(messages);
            List<Block> blocks = llm.parseAssistant(resp);
            messages.add(Msg.assistant(blocks));   // 先如实入账模型的这一轮

            List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
            if (calls.isEmpty()) return;           // 模型不再要求工具 → 本轮对话结束

            List<Block> results = new ArrayList<>();
            for (Block c : calls) {
                System.out.println("> " + c.name + " " + abbrev(String.valueOf(c.input), 160));

                // s03 的改动只有这一段：执行前先过闸门；拒绝文案作为 tool_result 回灌。
                String denied = checkPermission(c.name, c.input, sc);
                if (denied != null) {
                    System.out.println(denied);
                    results.add(Block.toolResult(c.id, denied));
                    continue;
                }

                String output = executeTool(c);
                System.out.println(abbrev(output, 200));
                results.add(Block.toolResult(c.id, output));
            }
            messages.add(Msg.userBlocks(results)); // 真实结果（或拒绝理由）喂回去，循环继续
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
                你可以用 bash、read_file、write_file、edit_file、glob 工具真正完成任务——先行动，再汇报结果。
                不要自己在回复里请求用户批准：遇到破坏性操作或工作目录之外的文件操作时，照常发起工具调用，
                harness 会在执行前审查并决定放行、拒绝还是询问用户。

                ## 权限护栏
                任何工具调用执行前都会经过三道闸门：危险命令黑名单、规则检查（路径越界/破坏性命令）、用户审批。
                如果工具结果以 "%s" 开头，说明这次调用被拒绝了：
                不要尝试绕过权限规则，也不要换个写法重试同一个动作；请如实向用户解释原因并建议替代方案。
                """.formatted(System.getProperty("user.dir"),
                System.getProperty("os.name"), windows ? "cmd.exe" : "bash", DENY_PREFIX);
    }

    private static String abbrev(String s, int max) {
        if (s == null) return "";
        return s.length() <= max ? s : s.substring(0, max) + "…(截断)";
    }

    private static String abbrev(String s) { return abbrev(s, 200); }

    public static void main(String[] args) {
        Cfg cfg = Cfg.load();
        Llm llm = new Llm(cfg, buildSystemPrompt());
        System.out.println("s03: Permission — 先划边界，再给自由");
        System.out.printf("provider=%s  model=%s%n输入问题回车发送；q 退出%n%n", cfg.provider, cfg.model);

        List<Msg> history = new ArrayList<>();
        Scanner sc = new Scanner(System.in, StandardCharsets.UTF_8);
        while (true) {
            System.out.print("s03 >> ");
            System.out.flush();
            if (!sc.hasNextLine()) break;
            String query = sc.nextLine().trim();
            if (query.isEmpty()) continue;
            if (query.equalsIgnoreCase("q") || query.equalsIgnoreCase("exit")) break;
            history.add(Msg.userText(query));
            try {
                agentLoop(llm, history, sc);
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