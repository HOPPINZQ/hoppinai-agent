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
import java.nio.file.StandardCopyOption;
import java.time.Duration;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.BitSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Scanner;
import java.util.UUID;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.locks.ReentrantLock;
import java.util.stream.Collectors;

/**
 * s12_cron_scheduler —— 定时触发，不需要人推
 *
 * <p>前十一章里，智能体都是"纯被动"的：人敲一句话，它动一轮；人不动手，它就停在那里。
 * 本章在 s01 的循环外围加一套时间机制，让模型可以预先登记"到点要做的事"：
 * <pre>
 *     schedule_cron(cron, prompt, recurring, durable)
 *            │
 *            ▼
 *     任务注册表（内存 + .cron/jobs.json）
 *            │  调度线程每秒用当前时间对齐 5 字段 cron
 *            ▼
 *     到期任务 → 待投递队列 → agent 空闲时注入 [Scheduled] 消息 → 跑一轮 agentLoop
 * </pre>
 * 与 s11 后台任务的分工：s11 解决"这次很慢，别等它"（同一轮对话里的空间安排），
 * s12 解决"以后按时做"（执行的起点由时间决定）。调度器只负责发现到点，
 * 真正的模型调用与工具执行仍然复用同一个 {@link #agentLoop}，且与用户回合
 * 通过 {@link ReentrantLock} 互斥，任何时刻只有一方改写上下文。
 *
 * <p><b>为什么这一章仍然从 s01 原样内联双协议客户端与循环：</b>本教程的每章都是
 * 自包含文件，打开即可从头读到尾、单独运行，不依赖任何共享框架。刻意重复是
 * learn-claude-code 的教学模型——重复是代价最小的一种清晰。
 *
 * <p><b>关于 cron 的取舍：</b>教学版实现经典 5 字段（分钟 小时 日 月 星期），
 * 支持 {@code *}、{@code * /N}、{@code N}、{@code N-M}、{@code N,M,...} 五种写法，
 * 不支持 L/W/#/? 等扩展语法——遇到不认识的就当场报错，而不是静默解析成别的意思。
 * 调度用"每秒轮询 + 当前分钟标记"而不是给每个任务挂精确计时器：代码短、天然容忍
 * 进程挂起与恢复，代价是最多 1 秒的触发延迟，对分钟级任务完全够用。
 *
 * <p>运行：
 * <pre>
 *     bin/run.sh s12_cron_scheduler              # Linux / macOS / Git Bash
 *     DEEPSEEK_API_KEY=xxx bin/run.sh s12_cron_scheduler
 * </pre>
 * 配置读环境变量，也可写在仓库根 .env（见 .env.example）：
 * PROVIDER / BASE_URL / API_KEY / MODEL。
 *
 * <p>示例提示词：每 2 分钟帮我执行一次 date，把结果告诉我
 * <p>示例提示词：1 分钟后提醒我检查构建状态（一次性任务，触发后自动删除）
 * <p>示例提示词：列出所有定时任务 / 取消 cron_xxxxxxxx
 *
 * @author hoppinzq
 */
public class s12_cron_scheduler {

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
    // 3. 工具：s01 的 bash + 本章新增的三个定时工具
    // ==================================================================

    /** {name, description, inputSchema JSON} —— 后续章节不断往这里加行即可。 */
    private static final String[][] TOOL_SPECS = {
        {"bash", "执行一条 Shell 命令并返回输出。工作目录为当前目录。",
         """
         {"type":"object","properties":{"command":{"type":"string","description":"要执行的命令"}},"required":["command"]}
         """},
        {"schedule_cron",
         "注册一个 5 字段 cron 定时任务（分钟 小时 日 月 星期，本地时间，星期 0=周日）。到点后把 prompt 作为一条 [Scheduled] 消息交给 agent 执行。"
                 + "示例：每 2 分钟 '*/2 * * * *'；每天 9:30 '30 9 * * *'；每周一 9 点 '0 9 * * 1'。"
                 + "recurring=false 表示只触发一次；durable=true 表示写入 .cron/jobs.json，进程重启后仍保留。",
         """
         {"type":"object","properties":{"cron":{"type":"string","description":"5 字段 cron 表达式，例如 '*/2 * * * *'"},"prompt":{"type":"string","description":"到点要执行的任务描述"},"recurring":{"type":"boolean","description":"是否周期触发，默认 true"},"durable":{"type":"boolean","description":"是否落盘、重启后恢复，默认 true"}},"required":["cron","prompt"]}
         """},
        {"list_crons",
         "列出当前所有定时任务（id、表达式、任务描述、周期/一次性、持久/临时、上次触发时间）。无需参数。",
         """
         {"type":"object","properties":{},"required":[]}
         """},
        {"cancel_cron",
         "按 id 取消一个定时任务。",
         """
         {"type":"object","properties":{"job_id":{"type":"string","description":"要取消的任务 id，来自 list_crons"}},"required":["job_id"]}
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
    // 4. Cron 机制：表达式解析 + 任务注册表（落盘）+ 两条后台线程
    // ==================================================================

    /**
     * 单个定时任务。字段直接是 public 的：Jackson 默认按 public 字段序列化，
     * 不需要 getter/setter 样板，也方便读者在 .cron/jobs.json 里逐字段对照。
     */
    static final class CronJob {
        public String id;                 // cron_xxxxxxxx
        public String cron;               // 5 字段表达式
        public String prompt;             // 到点注入给 agent 的任务描述
        public boolean recurring = true;  // true=周期；false=一次性，确认投递后自毁
        public boolean durable = true;    // true=写盘，重启后恢复；false=仅本次进程
        public boolean pendingDelivery;   // 已到期但尚未被 agent 成功接收
        public String lastFired;          // 上次命中的分钟标记 "yyyy-MM-dd HH:mm"，防同分钟重复入队

        CronJob() {
        }

        CronJob(String id, String cron, String prompt, boolean recurring, boolean durable) {
            this.id = id;
            this.cron = cron;
            this.prompt = prompt;
            this.recurring = recurring;
            this.durable = durable;
        }
    }

    /**
     * 5 字段 cron 表达式解析与匹配：minute hour day-of-month month day-of-week。
     *
     * <p>为什么解析期就展开成 BitSet：匹配是每秒都在发生的高频操作，展开后"某时刻是否命中"
     * 只是几次查表；同时非法字段在 {@code new CronExpression(...)} 时就抛错，登记工具可以
     * 当场把错误还给模型纠正，而不是等调度线程扫到才炸。
     *
     * <p>支持 {@code *}、{@code * /N}、{@code N}、{@code N-M}、{@code N,M,...}；
     * 不支持 L/W/#/? 等扩展语法——显式报错胜过静默歧义。
     * 日与星期同时受限时按经典语义取"任一命中"（OR）；只限制一边则只看那一边。
     */
    static final class CronExpression {
        private final BitSet minutes = new BitSet(60);
        private final BitSet hours = new BitSet(24);
        private final BitSet daysOfMonth = new BitSet(32);
        private final BitSet months = new BitSet(13);
        private final BitSet daysOfWeek = new BitSet(7);
        private final boolean domRestricted;
        private final boolean dowRestricted;

        CronExpression(String expr) {
            if (expr == null || expr.isBlank()) {
                throw new IllegalArgumentException("cron 表达式为空");
            }
            String[] fields = expr.trim().split("\\s+");
            if (fields.length != 5) {
                throw new IllegalArgumentException("cron 表达式必须是 5 字段（分 时 日 月 星期），实际 "
                        + fields.length + " 个: " + expr);
            }
            parseField(fields[0], 0, 59, minutes, "minute");
            parseField(fields[1], 0, 23, hours, "hour");
            parseField(fields[2], 1, 31, daysOfMonth, "day-of-month");
            parseField(fields[3], 1, 12, months, "month");
            parseField(fields[4], 0, 6, daysOfWeek, "day-of-week");
            this.domRestricted = !fields[2].equals("*");
            this.dowRestricted = !fields[4].equals("*");
        }

        private static void parseField(String field, int min, int max, BitSet out, String name) {
            if (field.equals("*")) {
                out.set(min, max + 1);
                return;
            }
            for (String rawPart : field.split(",")) {
                String part = rawPart.trim();
                if (part.isEmpty()) {
                    throw new IllegalArgumentException(name + " 字段含空项: " + field);
                }
                if (part.startsWith("*/")) {
                    int step = parseInt(part.substring(2), name);
                    if (step <= 0) {
                        throw new IllegalArgumentException(name + " 步长必须 > 0: " + part);
                    }
                    for (int v = min; v <= max; v += step) {
                        out.set(v);
                    }
                } else if (part.contains("-")) {
                    String[] ab = part.split("-", 2);
                    int start = parseInt(ab[0], name);
                    int end = parseInt(ab[1], name);
                    checkRange(start, min, max, name, part);
                    checkRange(end, min, max, name, part);
                    if (start > end) {
                        throw new IllegalArgumentException(name + " 范围起点大于终点: " + part);
                    }
                    for (int v = start; v <= end; v++) {
                        out.set(v);
                    }
                } else {
                    int v = parseInt(part, name);
                    checkRange(v, min, max, name, part);
                    out.set(v);
                }
            }
        }

        private static int parseInt(String s, String name) {
            try {
                return Integer.parseInt(s.trim());
            } catch (NumberFormatException e) {
                throw new IllegalArgumentException(name + " 字段必须是数字: " + s);
            }
        }

        private static void checkRange(int v, int min, int max, String name, String token) {
            if (v < min || v > max) {
                throw new IllegalArgumentException(name + " 超出范围 [" + min + "-" + max + "]: " + token);
            }
        }

        /** 给定本地时间是否命中。 */
        boolean matches(LocalDateTime t) {
            if (!minutes.get(t.getMinute())) return false;
            if (!hours.get(t.getHour())) return false;
            if (!months.get(t.getMonthValue())) return false;

            boolean domOk = daysOfMonth.get(t.getDayOfMonth());
            int cronDow = t.getDayOfWeek().getValue() % 7; // Java 周一=1..周日=7 -> cron 周日=0
            boolean dowOk = daysOfWeek.get(cronDow);

            if (domRestricted && dowRestricted) return domOk || dowOk;
            if (domRestricted) return domOk;
            if (dowRestricted) return dowOk;
            return true;
        }
    }

    /**
     * 任务注册表落盘：{@code .cron/jobs.json}，只保存 durable 任务。
     *
     * <p>为什么先写临时文件再原子替换：进程可能在任意时刻被强杀，如果直接覆盖原文件，
     * 杀在写一半就会留下半截 JSON；临时文件 + rename 保证磁盘上的文件要么是旧版本、
     * 要么是新版本，不会出现中间态。为什么不把临时任务也写盘：重启后复活一堆过期的
     * 一次性闹钟只会制造噪音——"活多久"应该由业务语义（durable 开关）决定，而不是存储机制。
     */
    static final class CronStore {
        private static final ObjectMapper OM = new ObjectMapper();
        private static final Path STORE = Path.of(".cron", "jobs.json");

        private CronStore() {
        }

        /** 读取失败（文件损坏等）打印错误并返回空列表，不静默吞掉问题。 */
        static List<CronJob> load() {
            if (!Files.exists(STORE)) return new ArrayList<>();
            try {
                String json = Files.readString(STORE, StandardCharsets.UTF_8);
                if (json.isBlank()) return new ArrayList<>();
                CronJob[] arr = OM.readValue(json, CronJob[].class);
                return new ArrayList<>(Arrays.asList(arr));
            } catch (Exception e) {
                System.out.println("  [cron] 读取 " + STORE + " 失败: " + e.getMessage());
                return new ArrayList<>();
            }
        }

        /** 全量重写 durable 任务；失败抛异常，让调用方回滚内存状态（避免内存与磁盘不一致）。 */
        static void save(List<CronJob> jobs) {
            List<CronJob> durable = jobs.stream().filter(j -> j.durable).collect(Collectors.toList());
            Path tmp = null;
            try {
                Files.createDirectories(STORE.getParent());
                tmp = STORE.resolveSibling(STORE.getFileName() + ".tmp");
                OM.writerWithDefaultPrettyPrinter().writeValue(tmp.toFile(), durable);
                try {
                    Files.move(tmp, STORE, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
                } catch (IOException atomicUnsupported) {
                    Files.move(tmp, STORE, StandardCopyOption.REPLACE_EXISTING);
                }
            } catch (IOException e) {
                throw new RuntimeException("保存 " + STORE + " 失败: " + e.getMessage(), e);
            } finally {
                if (tmp != null) {
                    try {
                        Files.deleteIfExists(tmp);
                    } catch (IOException ignore) {
                        // 清理临时文件失败不影响主流程
                    }
                }
            }
        }
    }

    /**
     * 调度器：任务注册表 + 待投递队列 + 两条 daemon 线程。
     *
     * <p>两条线程各司其职，这是"触发"与"执行"解耦的关键：
     * <ul>
     *   <li><b>扫描线程</b>（每 1 秒）：拿当前本地时间逐个比对任务表，命中且本分钟未触发过
     *       就标记 pendingDelivery、落盘、放进队列；</li>
     *   <li><b>分发线程</b>（每 200 毫秒）：队列非空时调用注入的 idleTurn 回调。
     *       回调尝试获取 agentLock，拿到且 Agent 空闲时拉起一轮定时任务；拿不到说明用户
     *       正在跑一轮对话，什么都不做，200 毫秒后再试——宁可晚到，不可并发踩踏上下文。</li>
     * </ul>
     * 所有对 jobs/queue 的访问都持有 {@link #lock}，扫描线程与分发线程不会互相看到半状态。
     */
    static final class CronScheduler {
        private static final DateTimeFormatter MINUTE_FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm");

        private final Map<String, CronJob> jobs = new LinkedHashMap<>();
        private final List<CronJob> queue = new ArrayList<>();
        private final Object lock = new Object();

        private volatile Runnable idleTurn;
        private volatile ScheduledExecutorService exec;

        /** 启动时恢复 durable 任务：先恢复再拉线程，避免"恢复了一半就开始命中"的竞态。 */
        void loadDurable() {
            List<CronJob> saved = CronStore.load();
            int loaded = 0;
            synchronized (lock) {
                for (CronJob job : saved) {
                    try {
                        if (job.id == null || !job.id.startsWith("cron_")) {
                            throw new IllegalArgumentException("非法任务 id: " + job.id);
                        }
                        if (job.prompt == null || job.prompt.isBlank()) {
                            throw new IllegalArgumentException("prompt 为空");
                        }
                        new CronExpression(job.cron); // 表达式已损坏的任务跳过，不拖垮启动
                        // 重启后清空 lastFired：否则若在同一分钟内重启，会被"同分钟防抖"误跳过第一次命中。
                        job.lastFired = null;
                        jobs.put(job.id, job);
                        if (job.pendingDelivery) {
                            queue.add(job);
                        }
                        loaded++;
                    } catch (Exception e) {
                        System.out.println("  [cron] 跳过无效持久任务: " + e.getMessage());
                    }
                }
            }
            if (loaded > 0) {
                System.out.println("  [cron] 从 " + CronStore.STORE + " 恢复 " + loaded + " 个持久任务");
            }
        }

        void start(Runnable idleTurn) {
            this.idleTurn = idleTurn;
            if (exec != null) return;
            ScheduledExecutorService e = Executors.newScheduledThreadPool(2, r -> {
                Thread t = new Thread(r, "cron-daemon");
                t.setDaemon(true);
                return t;
            });
            // 用 scheduleWithFixedDelay 而不是固定频率：单次扫描就算慢了，下一次也等它结束再计时，
            // 不会堆叠。线程内必须捕获所有异常，否则一次抛错就会让 ScheduledExecutorService
            // 静默取消后续任务。
            e.scheduleWithFixedDelay(this::tickSafe, 1, 1, TimeUnit.SECONDS);
            e.scheduleWithFixedDelay(this::dispatchSafe, 200, 200, TimeUnit.MILLISECONDS);
            this.exec = e;
        }

        void stop() {
            ScheduledExecutorService e = exec;
            if (e != null) {
                e.shutdownNow();
                exec = null;
            }
        }

        private void tickSafe() {
            try {
                pollDueJobs(LocalDateTime.now());
            } catch (Throwable t) {
                System.out.println("  [cron] 扫描异常: " + t.getMessage());
            }
        }

        private void dispatchSafe() {
            try {
                if (!hasQueue()) return;
                Runnable r = idleTurn;
                if (r != null) r.run();
            } catch (Throwable t) {
                System.out.println("  [cron] 分发异常: " + t.getMessage());
            }
        }

        /** 登记一个任务；表达式非法或落盘失败都会抛异常，由工具层转成错误文本回给模型。 */
        CronJob schedule(String cron, String prompt, boolean recurring, boolean durable) {
            new CronExpression(cron); // 解析期校验
            if (prompt == null || prompt.isBlank()) {
                throw new IllegalArgumentException("prompt 不能为空");
            }
            CronJob job = new CronJob(newId(), cron.trim(), prompt, recurring, durable);
            synchronized (lock) {
                jobs.put(job.id, job);
                try {
                    if (durable) saveLocked();
                } catch (RuntimeException e) {
                    jobs.remove(job.id);
                    throw e;
                }
            }
            System.out.println("  [cron] scheduled " + job.id + ": " + job.cron + " -> " + abbrev(prompt, 60));
            return job;
        }

        /** 按 id 取消；不存在返回 false。取消 durable 任务后立即落盘。 */
        boolean cancel(String id) {
            synchronized (lock) {
                CronJob job = jobs.get(id);
                if (job == null) return false;
                List<CronJob> prevQueue = new ArrayList<>(queue);
                jobs.remove(id);
                queue.removeIf(j -> j.id.equals(id));
                try {
                    if (job.durable) saveLocked();
                } catch (RuntimeException e) {
                    jobs.put(id, job);
                    queue.clear();
                    queue.addAll(prevQueue);
                    throw e;
                }
            }
            System.out.println("  [cron] cancelled " + id);
            return true;
        }

        List<CronJob> listJobs() {
            synchronized (lock) {
                return new ArrayList<>(jobs.values());
            }
        }

        /** 扫描：命中且不在待投递、且本分钟尚未触发 → 先落盘再入队。 */
        private void pollDueJobs(LocalDateTime now) {
            String marker = now.format(MINUTE_FMT);
            synchronized (lock) {
                for (CronJob job : new ArrayList<>(jobs.values())) {
                    try {
                        if (job.pendingDelivery || marker.equals(job.lastFired)) continue;
                        if (!new CronExpression(job.cron).matches(now)) continue;

                        // 先改状态并落盘，成功后再暴露到队列；失败则恢复原状态，
                        // 不让"只存在于内存里"的到期状态被分发线程看到。
                        boolean oldPending = job.pendingDelivery;
                        String oldLast = job.lastFired;
                        job.pendingDelivery = true;
                        job.lastFired = marker;
                        try {
                            if (job.durable) saveLocked();
                        } catch (RuntimeException e) {
                            job.pendingDelivery = oldPending;
                            job.lastFired = oldLast;
                            throw e;
                        }
                        queue.add(job);
                        System.out.println("  [cron] due " + job.id + ": " + abbrev(job.prompt, 60));
                    } catch (Exception e) {
                        System.out.println("  [cron] 处理任务 " + job.id + " 失败: " + e.getMessage());
                    }
                }
            }
        }

        List<CronJob> consumeQueue() {
            synchronized (lock) {
                List<CronJob> fired = new ArrayList<>(queue);
                queue.clear();
                return fired;
            }
        }

        /** 模型整轮成功接收后确认：周期任务清 pending；一次性任务出表。 */
        void acknowledge(List<CronJob> fired) {
            synchronized (lock) {
                List<CronJob> removed = new ArrayList<>();
                List<CronJob> touched = new ArrayList<>();
                for (CronJob delivered : fired) {
                    CronJob cur = jobs.get(delivered.id);
                    if (cur == null) continue;
                    touched.add(cur);
                    if (cur.recurring) {
                        cur.pendingDelivery = false;
                    } else {
                        removed.add(cur);
                        jobs.remove(cur.id);
                    }
                }
                try {
                    if (touched.stream().anyMatch(j -> j.durable)) saveLocked();
                } catch (RuntimeException e) {
                    // 落盘失败：把一次性任务放回表、待投递标记恢复，稍后重投
                    for (CronJob j : removed) jobs.put(j.id, j);
                    for (CronJob j : touched) {
                        j.pendingDelivery = true;
                        if (queue.stream().noneMatch(q -> q.id.equals(j.id))) queue.add(j);
                    }
                    System.out.println("  [cron] 确认落盘失败，稍后重投: " + e.getMessage());
                }
            }
        }

        /** 执行失败回滚：任务放回队列（至少一次交付），等 Agent 空闲再重试。 */
        void restore(List<CronJob> fired) {
            synchronized (lock) {
                for (CronJob delivered : fired) {
                    CronJob cur = jobs.get(delivered.id);
                    if (cur == null) continue;
                    cur.pendingDelivery = true;
                    if (queue.stream().noneMatch(q -> q.id.equals(cur.id))) {
                        queue.add(cur);
                    }
                }
            }
        }

        boolean hasQueue() {
            synchronized (lock) {
                return !queue.isEmpty();
            }
        }

        /** 调用方必须已持有 lock。 */
        private void saveLocked() {
            CronStore.save(new ArrayList<>(jobs.values()));
        }

        private String newId() {
            synchronized (lock) {
                for (int i = 0; i < 100; i++) {
                    String id = "cron_" + UUID.randomUUID().toString().replace("-", "").substring(0, 8);
                    if (!jobs.containsKey(id)) return id;
                }
            }
            throw new IllegalStateException("无法分配任务 id");
        }
    }

    /** 全进程一个调度器实例；工具处理器与 REPL 都通过它操作任务表。 */
    private static final CronScheduler SCHEDULER = new CronScheduler();

    private static String runScheduleCron(JsonNode input) {
        String cron = input.path("cron").asText("").trim();
        String prompt = input.path("prompt").asText("");
        boolean recurring = input.path("recurring").asBoolean(true);
        boolean durable = input.path("durable").asBoolean(true);
        if (cron.isEmpty()) return "错误：cron 表达式不能为空";
        if (prompt.isBlank()) return "错误：prompt 不能为空";
        try {
            CronJob job = SCHEDULER.schedule(cron, prompt, recurring, durable);
            return "已注册定时任务 " + job.id + ": cron='" + job.cron + "' recurring=" + job.recurring
                    + " durable=" + job.durable;
        } catch (Exception e) {
            return "错误：" + e.getMessage();
        }
    }

    private static String runListCrons(JsonNode input) {
        List<CronJob> jobs = SCHEDULER.listJobs();
        if (jobs.isEmpty()) return "当前没有定时任务。";
        StringBuilder sb = new StringBuilder();
        for (CronJob j : jobs) {
            sb.append(j.id).append(": ").append(j.cron).append(" -> ").append(abbrev(j.prompt, 60))
              .append(" [").append(j.recurring ? "recurring" : "one-shot").append(", ")
              .append(j.durable ? "durable" : "session").append("]");
            if (j.pendingDelivery) sb.append(" (待投递)");
            if (j.lastFired != null) sb.append(" lastFired=").append(j.lastFired);
            sb.append('\n');
        }
        return sb.toString().trim();
    }

    private static String runCancelCron(JsonNode input) {
        String jobId = input.path("job_id").asText("").trim();
        if (jobId.isEmpty()) return "错误：job_id 不能为空";
        try {
            return SCHEDULER.cancel(jobId) ? "已取消定时任务 " + jobId : "未找到定时任务 " + jobId;
        } catch (Exception e) {
            return "错误：" + e.getMessage();
        }
    }

    /** 按工具名分发。s01 只有 bash；本章在 switch 里多三个分支——循环本身一行没改。 */
    private static String executeTool(Block c) {
        return switch (c.name) {
            case "bash" -> runBash(c.input.path("command").asText(""));
            case "schedule_cron" -> runScheduleCron(c.input);
            case "list_crons" -> runListCrons(c.input);
            case "cancel_cron" -> runCancelCron(c.input);
            default -> "错误：未知工具 " + c.name;
        };
    }

    // ==================================================================
    // 5. 核心循环：向模型要下一步；有 tool_use 就执行并回灌，没有就结束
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
                if ("bash".equals(c.name)) {
                    String command = c.input.path("command").asText("");
                    System.out.println("$ " + command);
                } else {
                    System.out.println("[工具] " + c.name);
                }
                String output = executeTool(c);
                System.out.println(abbrev(output, 200));
                results.add(Block.toolResult(c.id, output));
            }
            messages.add(Msg.userBlocks(results)); // 真实结果喂回去，循环继续
        }
    }

    /**
     * 在 Agent 空闲时执行一轮定时任务：把队列里的到期任务作为 [Scheduled] 用户消息注入。
     *
     * <p>为什么注入而不是另起一个独立 Agent：注入共享的 history 后，任务描述与执行痕迹
     * 都留在同一段对话里，用户事后追问"刚才巡检结果如何"，模型能直接接上话。
     * 失败时把刚注入的消息整段回滚、任务放回队列——宁可延迟重试，也不留下半截上下文。
     */
    private static void runScheduledTurn(Llm llm, List<Msg> history) {
        List<CronJob> fired = SCHEDULER.consumeQueue();
        if (fired.isEmpty()) return;
        int scheduledStart = history.size();
        System.out.println();
        for (CronJob job : fired) {
            history.add(Msg.userText("[Scheduled] " + job.prompt));
            System.out.println("  [cron] delivered " + job.id + ": " + abbrev(job.prompt, 60));
        }
        try {
            agentLoop(llm, history);
            printAssistantText(history);
            SCHEDULER.acknowledge(fired);
        } catch (RuntimeException e) {
            while (history.size() > scheduledStart) {
                history.remove(history.size() - 1);
            }
            SCHEDULER.restore(fired);
            System.out.println("  [cron] 定时任务执行失败，已放回队列: " + e.getMessage());
        }
    }

    private static void printAssistantText(List<Msg> history) {
        if (history.isEmpty()) return;
        Msg last = history.get(history.size() - 1);
        if ("assistant".equals(last.role)) {
            for (Block b : last.blocks) {
                if ("text".equals(b.type)) System.out.println(b.text);
            }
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
                你可以用 bash 工具真正执行命令——先行动，再汇报结果；不要只描述你"打算"做什么。
                执行 rm、kill、format 等破坏性操作前先向用户确认。
                用户要你在将来某个时间做事（例如"N 分钟后提醒我""每天早上 9 点跑测试""每 5 分钟检查一下"）时，
                不要自己等待，改用 schedule_cron 登记任务：cron 为 5 字段（分 时 日 月 星期，本地时间，星期 0=周日）；
                一次性提醒传 recurring=false；需要进程重启后仍保留就保持 durable=true。
                到点后调度器会把 prompt 作为一条 [Scheduled] 用户消息注入对话，你再用工具完成它。
                用户可以让你 list_crons 查看任务或 cancel_cron 按 id 取消。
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
        List<Msg> history = new ArrayList<>();
        // 用户回合与定时回合共用同一把锁：同一时刻只有一方能改写 history。
        ReentrantLock agentLock = new ReentrantLock();

        System.out.println("s12: Cron Scheduler — 定时触发，不需要人推");
        System.out.printf("provider=%s  model=%s%n", cfg.provider, cfg.model);

        // 先恢复持久任务，再启动后台线程；分发线程在 Agent 空闲时会自己拉起定时回合。
        SCHEDULER.loadDurable();
        SCHEDULER.start(() -> {
            if (!agentLock.tryLock()) return; // 用户回合正在进行 → 让路，稍后再投
            try {
                if (SCHEDULER.hasQueue()) runScheduledTurn(llm, history);
            } finally {
                agentLock.unlock();
            }
        });

        System.out.println("输入问题回车发送；q 退出。定时任务由后台调度线程到点触发。\n");

        Scanner sc = new Scanner(System.in, StandardCharsets.UTF_8);
        try {
            while (true) {
                System.out.print("s12 >> ");
                if (!sc.hasNextLine()) break;
                String query = sc.nextLine().trim();
                if (query.isEmpty()) continue;
                if (query.equalsIgnoreCase("q") || query.equalsIgnoreCase("exit")) break;

                agentLock.lock();
                try {
                    history.add(Msg.userText(query));
                    agentLoop(llm, history);
                    printAssistantText(history);
                } catch (RuntimeException e) {
                    System.out.println("[错误] " + e.getMessage());
                } finally {
                    agentLock.unlock();
                }
                System.out.println();
            }
        } finally {
            SCHEDULER.stop();
        }
        System.out.println("再见。");
    }
}