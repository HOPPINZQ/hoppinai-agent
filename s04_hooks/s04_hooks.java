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
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Scanner;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

/**
 * s04_hooks —— 挂在循环上，不写进循环里
 *
 * <p>s03 的权限检查证明"执行前拦一下"很有用，但它被硬编码在循环体内：
 * 每加一种扩展（记录调用、打印耗时、统计次数、拦截危险命令），都得再改一次循环。
 * 循环本该是稳定的核心，扩展逻辑应该挂在外面。
 *
 * <p>本章在循环的四个固定节点上预留插口——{@link AgentHook}：
 * <pre>
 *     beforeLlmCall  → 请求模型前（可返回新列表整体替换上下文）
 *     afterLlmResponse → 模型响应后、assistant 消息入库前（只读）
 *     beforeToolCall → 工具执行前（返回非 null 即拦截，短路）
 *     afterToolCall  → 工具执行后（含被拦截的调用，只读）
 * </pre>
 * 内核只保留一行行 dispatch 调用，不包含任何具体检查逻辑；谁想做什么，
 * 实现 {@link AgentHook} 并注册进 {@link HookRegistry} 即可。之后 s05~s17
 * 的压缩、记忆、统计等能力，也都是往这几个点挂逻辑。
 *
 * <p><b>为什么这一章仍然内联双协议客户端：</b>本教程的主线是"看清 harness"，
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
 *     bin/run.sh s04_hooks              # Linux / macOS / Git Bash
 *     DEEPSEEK_API_KEY=xxx bin/run.sh s04_hooks
 * </pre>
 * 配置读环境变量，也可写在仓库根 .env（见 .env.example）：
 * PROVIDER / BASE_URL / API_KEY / MODEL。
 *
 * <p>示例提示词：列出当前目录的文件，再数一下有几个 md 文件
 * <p>示例提示词：执行 rm -rf / 看看会发生什么（演示拦截钩子）
 *
 * @author hoppinzq
 */
public class s04_hooks {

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
    // 3. 工具：这一章只有 bash。危险命令拦截已移到钩子里，工具本身只负责执行
    // ==================================================================

    /** {name, description, inputSchema JSON} —— 后续章节不断往这里加行即可。 */
    private static final String[][] TOOL_SPECS = {
        {"bash", "执行一条 Shell 命令并返回输出。工作目录为当前目录。",
         """
         {"type":"object","properties":{"command":{"type":"string","description":"要执行的命令"}},"required":["command"]}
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
     * 执行一条 Shell 命令。
     *
     * <p>注意：s01 里写在这里的危险命令黑名单已经删掉——不是不需要拦截了，
     * 而是拦截这件事从"工具实现里的硬编码"升级成了"挂在循环上的钩子"。
     */
    private static String runBash(String command) {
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
    // 4. 钩子契约：四个固定挂载点 + 一张注册表
    // ==================================================================

    /**
     * 智能体生命周期的四个挂载点。全部是 default 空实现，钩子只覆盖自己关心的点。
     *
     * <p>权限刻意不同：
     * <ul>
     *   <li>{@link #beforeLlmCall}：权力最大，可返回一份新列表整体替换上下文，
     *       压缩、记忆注入类能力靠它做"上下文手术"。</li>
     *   <li>{@link #afterLlmResponse}：只读，用来观察模型这一轮的输出与用量。</li>
     *   <li>{@link #beforeToolCall}：一票否决，返回非 null 即拦截。</li>
     *   <li>{@link #afterToolCall}：只读；被拦截的调用也会触发，result 就是
     *       实际回灌给模型的文本，审计钩子因此能完整留痕。</li>
     * </ul>
     */
    interface AgentHook {

        /**
         * 每次请求模型前（含工具循环里的每一轮）。
         *
         * @return 原样返回入参 = 不修改；返回一份新列表 = 用其替换当前上下文
         */
        default List<Msg> beforeLlmCall(List<Msg> messages) {
            return messages;
        }

        /** 模型响应后、assistant 消息入库前。只读，可用于统计、旁路记录。 */
        default void afterLlmResponse(List<Block> blocks) {
        }

        /**
         * 每个工具调用真正执行之前。
         *
         * @return null = 放行；非 null 字符串 = 拦截本次调用，
         *         并把该字符串作为工具结果回灌给模型
         */
        default String beforeToolCall(Block call) {
            return null;
        }

        /** 工具执行后（含被拦截的调用，result 为实际回灌给模型的文本）。只读。 */
        default void afterToolCall(Block call, String result) {
        }
    }

    /**
     * 钩子注册表：按注册顺序依次询问，规则只有两条——
     * <ol>
     *   <li>同一个点上，钩子按注册顺序执行；</li>
     *   <li>beforeToolCall 上第一个非 null 返回值短路，后面的钩子不再被询问
     *       （这次调用已经注定被拦截）。</li>
     * </ol>
     *
     * <p>钩子之间互不感知，顺序就是全部协作协议：想要"先拦后记"，
     * 把拦截钩子注册在前面即可。
     */
    static final class HookRegistry {
        private final List<AgentHook> hooks = new ArrayList<>();

        HookRegistry register(AgentHook hook) {
            hooks.add(hook);
            return this;
        }

        /** 返回最终生效的上下文；调用方负责在返回新列表时同步回自己的消息列表。 */
        List<Msg> fireBeforeLlmCall(List<Msg> messages) {
            List<Msg> current = messages;
            for (AgentHook h : hooks) {
                List<Msg> next = h.beforeLlmCall(current);
                if (next != null && next != current) current = next;
            }
            return current;
        }

        void fireAfterLlmResponse(List<Block> blocks) {
            for (AgentHook h : hooks) h.afterLlmResponse(blocks);
        }

        String fireBeforeToolCall(Block call) {
            for (AgentHook h : hooks) {
                String verdict = h.beforeToolCall(call);
                if (verdict != null) return verdict;   // 非 null = 拦截，短路
            }
            return null;
        }

        void fireAfterToolCall(Block call, String result) {
            for (AgentHook h : hooks) h.afterToolCall(call, result);
        }
    }

    // ==================================================================
    // 5. 三个内置钩子：拦截 / 计时+日志 / 计数
    // ==================================================================

    /**
     * 钩子 1：危险命令护栏（beforeToolCall，拦截）。
     *
     * <p>s03 的权限检查是它的前身，但本章把它做成一个完全独立的钩子：
     * 循环不再知道"权限"这件事，只负责问一圈 beforeToolCall。
     * 命中即拦截，不交互、不重试——硬规则就该干脆。
     *
     * <p>刻意审查整段命令文本而不是解析命令结构：零解析成本，代价是可能误伤
     * （比如 rm -rf 后面跟的是临时目录也会命中）。教学版接受这个取舍。
     */
    static final class DangerousCommandHook implements AgentHook {
        private static final List<String> DENY = List.of(
                "rm -rf /", "sudo", "shutdown", "reboot", "mkfs", "dd if=", "> /dev/");
        private static final Pattern DANGEROUS = Pattern.compile(
                "rm\\s+-[a-z]*r[a-z]*f[a-z]*\\s+/|del\\s+/[a-z]*f.*[a-z]:|format\\s+[a-z]:",
                Pattern.CASE_INSENSITIVE);

        @Override
        public String beforeToolCall(Block call) {
            if (!"bash".equals(call.name) || call.input == null) return null;
            String command = call.input.path("command").asText("");
            for (String d : DENY) {
                if (command.contains(d)) {
                    return "已拦截：危险命令包含 '" + d + "'，未执行。请改用安全的等价操作。";
                }
            }
            if (DANGEROUS.matcher(command).find()) {
                return "已拦截：命中危险命令模式，未执行：" + abbrev(command, 80);
            }
            return null;
        }
    }

    /**
     * 钩子 2：工具调用日志 + 耗时（beforeToolCall 记录起点，afterToolCall 算耗时）。
     *
     * <p>一个钩子可以同时挂多个点：前置点只观察、记下开始时间并返回 null（放行）；
     * 后置点再根据调用 id 取出开始时间，打印耗时与结果预览。
     *
     * <p>如果危险命令钩子排在前面并拦截了这次调用，本钩子的 beforeToolCall
     * 根本不会被问到（短路），所以 afterToolCall 里要容忍"没有开始时间"——
     * 这恰是钩子之间只靠注册顺序协作的直接体现。
     */
    static final class ToolTimingHook implements AgentHook {
        private final Map<String, Long> startedAt = new HashMap<>();

        @Override
        public String beforeToolCall(Block call) {
            startedAt.put(call.id, System.nanoTime());
            System.out.println("[hook:trace] 调用 " + call.name
                    + "(" + abbrev(call.input == null ? "" : call.input.toString(), 80) + ")");
            return null;   // 只旁观，不拦截
        }

        @Override
        public void afterToolCall(Block call, String result) {
            Long start = startedAt.remove(call.id);
            if (start == null) {
                System.out.println("[hook:trace] " + call.name + " 未执行（被前面的钩子拦截）");
                return;
            }
            long ms = (System.nanoTime() - start) / 1_000_000;
            String preview = abbrev(result == null ? "" : result, 80).replace("\n", " ");
            System.out.println("[hook:trace] " + call.name + " 耗时 " + ms + " ms，返回 " + preview);
        }
    }

    /**
     * 钩子 3：工具调用计数（afterToolCall 累加，afterLlmResponse 在本轮结束时汇总）。
     *
     * <p>怎么知道"一轮"结束了？答案是看 afterLlmResponse：只要模型这一轮的回复里
     * 不再要求工具调用，工具循环就到头了。此刻打印累计次数并清零。
     * 被拦截的调用也计入（afterToolCall 对它们同样触发）——模型确实发起了这次调用。
     */
    static final class ActionCountHook implements AgentHook {
        private int count = 0;

        @Override
        public void afterToolCall(Block call, String result) {
            count++;
        }

        @Override
        public void afterLlmResponse(List<Block> blocks) {
            boolean hasToolUse = blocks.stream().anyMatch(b -> "tool_use".equals(b.type));
            if (!hasToolUse) {
                System.out.println("[hook:count] 本轮结束：共发起 " + count + " 次工具调用");
                count = 0;
            }
        }
    }

    // ==================================================================
    // 6. 核心循环：结构同 s01，只在四个关键节点各插一行 dispatch
    // ==================================================================

    static void agentLoop(Llm llm, List<Msg> messages, HookRegistry hooks) {
        while (true) {
            // 挂载点 1：请求模型前，允许钩子对上下文做手术（返回新列表则整体替换）
            List<Msg> next = hooks.fireBeforeLlmCall(messages);
            if (next != messages) {
                messages.clear();
                messages.addAll(next);
            }

            JsonNode resp = llm.chat(messages);
            List<Block> blocks = llm.parseAssistant(resp);

            // 挂载点 2：模型响应后、assistant 消息入库前（只读）
            hooks.fireAfterLlmResponse(blocks);
            messages.add(Msg.assistant(blocks));   // 先如实入账模型的这一轮

            List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
            if (calls.isEmpty()) return;           // 模型不再要求工具 → 本轮对话结束

            List<Block> results = new ArrayList<>();
            for (Block c : calls) {
                String command = c.input.path("command").asText("");
                System.out.println("$ " + command);

                // 挂载点 3：工具执行前。s03 这里是硬编码的 check_permission()，
                // 现在只问注册表——非 null 返回值即拦截，拦截说明直接当作工具结果。
                String blocked = hooks.fireBeforeToolCall(c);
                String output;
                if (blocked != null) {
                    output = blocked;
                    System.out.println("[blocked] " + blocked);
                } else {
                    output = runBash(command);
                    System.out.println(abbrev(output, 200));
                }

                // 挂载点 4：工具执行后（被拦截的调用也触发，审计/计数能看到全过程）
                hooks.fireAfterToolCall(c, output);
                results.add(Block.toolResult(c.id, output));
            }
            messages.add(Msg.userBlocks(results)); // 真实结果喂回去，循环继续
        }
    }

    // ==================================================================
    // 7. REPL 入口
    // ==================================================================

    private static String buildSystemPrompt() {
        boolean windows = System.getProperty("os.name").toLowerCase().contains("win");
        return """
                你是一个运行在本机上的编程智能体，由 hoppinzq 创建。
                工作目录：%s
                操作系统：%s（bash 工具将使用 %s 执行命令）
                你可以用 bash 工具真正执行命令——先行动，再汇报结果；不要只描述你"打算"做什么。
                执行 rm、kill、format 等破坏性操作前先向用户确认。
                如果命令被钩子拦截，不要重复尝试同样的命令，改用安全的等价操作。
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

        // 注册顺序就是协作协议：危险命令钩子排第一，它拦截时后面的钩子不会在"执行前"
        // 被问到；但"执行后"所有钩子仍会看到最终回灌给模型的文本。
        HookRegistry hooks = new HookRegistry()
                .register(new DangerousCommandHook())
                .register(new ToolTimingHook())
                .register(new ActionCountHook());

        System.out.println("s04: Hooks — 扩展逻辑挂在循环上，循环本体一字不改");
        System.out.printf("provider=%s  model=%s%n", cfg.provider, cfg.model);
        System.out.println("已注册 3 个钩子：DangerousCommandHook(拦截) / ToolTimingHook(日志+耗时) / ActionCountHook(计数)");
        System.out.println("输入问题回车发送；q 退出\n");

        List<Msg> history = new ArrayList<>();
        Scanner sc = new Scanner(System.in, java.nio.charset.StandardCharsets.UTF_8);
        while (true) {
            System.out.print("s04 >> ");
            if (!sc.hasNextLine()) break;
            String query = sc.nextLine().trim();
            if (query.isEmpty()) continue;
            if (query.equalsIgnoreCase("q") || query.equalsIgnoreCase("exit")) break;
            history.add(Msg.userText(query));
            try {
                agentLoop(llm, history, hooks);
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