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
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Queue;
import java.util.Scanner;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.stream.Collectors;

/**
 * s11_background_tasks —— 慢操作丢后台，agent 继续思考
 *
 * <p>s01 的循环里，一次 {@code bash} 调用要把命令完整跑完才会返回。读文件、{@code git status}
 * 只需几十毫秒，等待不明显；但 {@code npm install}、跑全套测试、构建镜像动辄几分钟，
 * 这段时间里模型和循环双双空转——明明还有别的活可以干。
 *
 * <p>本章在循环外围加一个"时间维度"的机制：
 * <pre>
 *     主线程（Agent Loop）                     后台守护线程
 *     +------------------------------+         +----------------------+
 *     | bash_background              | ------> | 跑命令、收输出        |
 *     | 立刻返回后台任务 id            |         | 完成后写结果入队      |
 *     | 继续调别的工具 / 下一轮推理      | <------ +----------------------+
 *     | 下一次 LLM 调用前：排空队列、注入通知 |
 *     +------------------------------+
 * </pre>
 * 三个关键词：<b>立即返回</b>（工具只负责"交出去"）、<b>守护线程</b>（线程负责"干下去"，
 * 且不会把 JVM 拖住不放）、<b>通知队列</b>（结果负责"送回来"，主循环在轮与轮之间"被看见"）。
 *
 * <p><b>为什么要"注入通知"而不是让主循环阻塞等待？</b>阻塞等待把并行又打回了串行；
 * 让后台线程直接回调主循环又会在主循环组装请求的半路上闯入，竞态防不胜防。队列把双方
 * 的约定压缩成一句话：后台线程只管往队列里放，主循环只在每次调模型前顺路排空它。
 * 后台结果不主动唤醒模型——下一次进入 Agent Loop 时才会被注入；想中途确认就用
 * {@code background_check} 主动查询。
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
 * 重复正是代价最小的一种清晰。s04 讲过 hooks，但本章不引入 Hook 框架，
 * 而是把"调用模型前注入"直接内联进循环，读者只需看这一个文件就能读懂全貌。
 *
 * <p>运行：
 * <pre>
 *     bin/run.sh s11_background_tasks              # Linux / macOS / Git Bash
 *     DEEPSEEK_API_KEY=xxx bin/run.sh s11_background_tasks
 * </pre>
 * 配置读环境变量，也可写在仓库根 .env（见 .env.example）：
 * PROVIDER / BASE_URL / API_KEY / MODEL。
 *
 * <p>示例提示词：后台跑 sleep 5 && echo done，然后先数一下 md 文件，再汇报后台结果
 * <p>示例提示词：启动一条耗时 3 秒的后台命令，立刻用 background_check 查一下状态
 *
 * @author hoppinzq
 */
public class s11_background_tasks {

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
    // 3. 工具：bash（同步等待）+ bash_background（立刻返回任务 id）+ background_check（查询）
    // ==================================================================

    /** {name, description, inputSchema JSON} —— 本章在 s01 的 bash 之外多了两个与后台相关的工具。 */
    private static final String[][] TOOL_SPECS = {
        {"bash", "同步执行一条 Shell 命令并等待结果返回。适用于快命令，或下一步依赖其输出的命令。",
         """
         {"type":"object","properties":{"command":{"type":"string","description":"要执行的命令"}},"required":["command"]}
         """},
        {"bash_background", "在后台线程中执行命令，立即返回后台任务 id，不阻塞当前对话。适用于预计超过 5 秒的耗时命令（装依赖、跑测试、构建、克隆仓库等）。完成后结果会自动注入对话。",
         """
         {"type":"object","properties":{"command":{"type":"string","description":"要在后台执行的命令"}},"required":["command"]}
         """},
        {"background_check", "查询后台任务状态。传 task_id 查看单个任务的状态与已有输出；不传则列出全部后台任务。",
         """
         {"type":"object","properties":{"task_id":{"type":"string","description":"后台任务 id，例如 bg_0001（可选）"}}}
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
    private static final List<String> DANGEROUS =
            List.of("rm -rf /", "sudo", "shutdown", "reboot", "> /dev/", "format ");

    /** 同步执行一条命令并等待结果——s01 的原版 bash 工具，保留下来与后台工具形成分工。 */
    private static String runBash(String command) {
        for (String d : DANGEROUS) {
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
    // 4. 后台任务：慢命令交给守护线程，完成时把通知放进并发队列
    // ==================================================================

    /** 单个后台命令的执行上限：到点强杀进程，绝不让一条失控命令永久占住线程。 */
    private static final int BG_TIMEOUT_SECONDS = 300;
    /** 任务表里保留的完整结果上限，防止刷屏命令把内存和通知文本撑爆。 */
    private static final int BG_MAX_RESULT_CHARS = 50_000;
    /** 注入对话的通知摘要上限；完整结果可随时用 background_check 查询。 */
    private static final int BG_MAX_NOTIFICATION_CHARS = 500;
    /** 命令在通知/任务列表中的摘要长度。 */
    private static final int BG_COMMAND_SUMMARY_CHARS = 80;
    /** 任务表封顶：超过后淘汰最早的已结束任务，运行中的任务绝不碰。 */
    private static final int BG_MAX_RETAINED_TASKS = 100;

    /** 后台命令的结局：输出文本 + 退出码（超时/异常时为 -1）+ 是否超时。 */
    record BgOutcome(String output, int exitCode, boolean timedOut) {}

    /**
     * 一个后台任务的状态。status/result 由后台线程写、主线程读，
     * 用 synchronized 保证跨线程可见性；id/command/startTime 创建后不再变化。
     */
    static final class BgTask {
        final String id;
        final String command;
        final long startTime = System.currentTimeMillis();
        private String status = "running";   // running | completed | failed | timeout
        private String result = "";

        BgTask(String id, String command) {
            this.id = id;
            this.command = command;
        }

        synchronized void finish(String status, String result) {
            this.status = status;
            this.result = result;
        }

        synchronized String status() { return status; }
        synchronized String result() { return result; }
    }

    /**
     * 后台任务管理器：生产者（后台线程）只往通知队列里塞任务 id，消费者（主循环）
     * 只在"两次 LLM 调用之间"排空队列——两边互不等待，也没有回调，竞态从结构上就不存在。
     */
    static final class BackgroundManager {
        private final Map<String, BgTask> tasks = new ConcurrentHashMap<>();
        /** 已完成、等待注入对话的任务 id 队列。ConcurrentLinkedQueue 的 offer/poll 天生线程安全。 */
        private final Queue<String> ready = new ConcurrentLinkedQueue<>();
        private final AtomicInteger counter = new AtomicInteger(0);

        /**
         * 线程池里的线程全部设为守护线程（daemon）：如果主流程已经结束、某条后台命令还挂着
         * （等一个永不返回的调用或死循环），非守护线程会把整个 JVM 吊成僵尸；守护线程则会
         * 随主程序一起自然消亡——不需要任何额外清理代码，进程退出永远是干净的。
         */
        private final ExecutorService pool = Executors.newCachedThreadPool(r -> {
            Thread t = new Thread(r, "bg-task-" + r.hashCode());
            t.setDaemon(true);
            return t;
        });

        /** 启动后台任务：登记任务表 → 提交线程池 → 立刻返回含任务 id 的回执，绝不等待命令结束。 */
        String start(String rawCommand) {
            String command = rawCommand == null ? "" : rawCommand.trim();
            if (command.isEmpty()) return "错误：后台命令不能为空";
            for (String d : DANGEROUS) {
                if (command.contains(d)) return "错误：危险命令已被拦截: " + d;
            }
            String taskId = String.format("bg_%04d", counter.incrementAndGet());
            tasks.put(taskId, new BgTask(taskId, command));
            cleanupOldTasks();
            try {
                pool.submit(() -> run(taskId, command));
            } catch (RuntimeException e) {
                tasks.remove(taskId);
                return "错误：启动后台任务失败: " + e.getMessage();
            }
            System.out.println("  [background] 已启动 " + taskId + ": " + abbrev(command, BG_COMMAND_SUMMARY_CHARS));
            return "[后台任务 " + taskId + " 已启动] 命令: " + abbrev(command, BG_COMMAND_SUMMARY_CHARS)
                    + "\n结果会在后续轮次自动注入对话，也可用 background_check 查询。";
        }

        /** 后台线程真正的执行体：跑命令 → 把结局写回任务表 → 把任务 id 塞进完成队列。 */
        private void run(String taskId, String command) {
            BgTask task = tasks.get(taskId);
            if (task == null) return;
            String status = "failed";
            String result = "";
            try {
                BgOutcome out = runBashForBackground(command, BG_TIMEOUT_SECONDS);
                if (out.timedOut()) {
                    status = "timeout";
                    result = "错误：命令执行超时(" + BG_TIMEOUT_SECONDS + "s)，进程已强制结束";
                } else if (out.exitCode() == 0) {
                    status = "completed";
                    result = out.output().isEmpty() ? "(无输出)" : out.output();
                } else {
                    status = "failed";
                    result = "命令退出码: " + out.exitCode() + "\n" + out.output();
                }
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                status = "failed";
                result = "错误：后台任务被中断";
            } catch (Exception e) {
                status = "failed";
                result = "错误：" + e.getMessage();
            }
            task.finish(status, abbrev(result, BG_MAX_RESULT_CHARS));
            ready.offer(taskId);   // 完成与入队在同一线程里顺序发生；主循环 poll 到 id 时结果已写好
            System.out.println("  [background] " + taskId + " 结束: " + status);
        }

        /**
         * 排空完成队列，把每个已完成任务格式化为一段 {@code <task_notification>} 文本；
         * 队列为空返回 null（表示这次调用模型前无需改动上下文）。
         *
         * <p>通知不复用原始 tool_use_id：那次调用已经用"已启动"的占位 tool_result 回复过了，
         * 一条 tool_use 永远只对应一条 tool_result；后台结果作为独立事件并入用户消息。
         */
        String drainNotificationsAsXml() {
            List<String> ids = new ArrayList<>();
            String id;
            while ((id = ready.poll()) != null) ids.add(id);
            if (ids.isEmpty()) return null;
            StringBuilder sb = new StringBuilder();
            for (String taskId : ids) {
                BgTask task = tasks.get(taskId);
                if (task == null) continue;
                if (sb.length() > 0) sb.append("\n");
                sb.append("<task_notification>\n")
                  .append("  <task_id>").append(task.id).append("</task_id>\n")
                  .append("  <status>").append(task.status()).append("</status>\n")
                  .append("  <command>").append(abbrev(task.command, BG_COMMAND_SUMMARY_CHARS)).append("</command>\n")
                  .append("  <summary>").append(abbrev(task.result(), BG_MAX_NOTIFICATION_CHARS)).append("</summary>\n")
                  .append("</task_notification>");
                System.out.println("  [background] 注入通知 " + taskId + ": " + task.status());
            }
            return sb.length() == 0 ? null : sb.toString();
        }

        /** 主动查询：带 taskId 看单个任务的实时状态与已有输出，不带则列出全部任务。 */
        String check(String taskId) {
            taskId = taskId == null ? "" : taskId.trim();
            if (!taskId.isEmpty()) {
                BgTask t = tasks.get(taskId);
                if (t == null) return "错误：未知后台任务 " + taskId;
                String res = t.result();
                return "[" + t.status() + "] " + t.id + "\n命令: " + abbrev(t.command, BG_COMMAND_SUMMARY_CHARS)
                        + "\n" + (res.isEmpty() ? "(运行中，暂无输出)" : res);
            }
            if (tasks.isEmpty()) return "(没有后台任务)";
            return tasks.values().stream()
                    .sorted(Comparator.comparing((BgTask t) -> t.id))
                    .map(t -> String.format("%s  %-9s  %s", t.id, t.status(),
                            abbrev(t.command, BG_COMMAND_SUMMARY_CHARS)))
                    .collect(Collectors.joining("\n"));
        }

        /** 任务表超过上限时清掉最早的已结束任务；运行中的任务永远保留。 */
        private void cleanupOldTasks() {
            if (tasks.size() <= BG_MAX_RETAINED_TASKS) return;
            int excess = tasks.size() - BG_MAX_RETAINED_TASKS;
            List<String> victims = tasks.values().stream()
                    .filter(t -> !"running".equals(t.status()))
                    .sorted(Comparator.comparingLong((BgTask t) -> t.startTime))
                    .limit(excess)
                    .map(t -> t.id)
                    .toList();
            victims.forEach(tasks::remove);
        }

        /** 退出时中断仍在跑的后台线程（进程会被强制结束）；它们是守护线程，JVM 不会被拖住。 */
        void shutdown() {
            pool.shutdownNow();
        }
    }

    /**
     * 后台线程里的命令执行：带超时（到点强杀进程）并合并 stderr。
     *
     * <p>为什么把读输出放在单独的守护线程：如果命令挂起且不输出，主等待线程直接
     * {@code readAllBytes()} 会永远卡在读取上，后面的超时判断根本走不到；开一个读线程
     * 后，主线可以安心 {@code waitFor(timeout)}，到点强杀、关管道、读线程自然返回。
     */
    private static BgOutcome runBashForBackground(String command, int timeoutSeconds) throws Exception {
        boolean windows = System.getProperty("os.name").toLowerCase().contains("win");
        ProcessBuilder pb = windows
                ? new ProcessBuilder("cmd.exe", "/c", command)
                : new ProcessBuilder("bash", "-lc", command);
        pb.redirectErrorStream(true);
        Process p = pb.start();
        // 与 runBash 相同：Windows 下按系统 ANSI 代码页解码 cmd 的输出，避免中文乱码。
        Charset cs = windows
                ? Charset.forName(System.getProperty("native.encoding", "UTF-8"))
                : Charset.forName("UTF-8");
        StringBuilder out = new StringBuilder();
        Thread reader = new Thread(() -> {
            try (var in = p.getInputStream()) {
                String text = new String(in.readAllBytes(), cs);
                synchronized (out) { out.append(text); }
            } catch (IOException ignored) {
                // 进程被强杀时管道关闭，已经读到的部分仍是有效输出
            }
        }, "bg-reader");
        reader.setDaemon(true);
        reader.start();
        boolean finished;
        try {
            finished = p.waitFor(timeoutSeconds, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            p.destroyForcibly();
            throw e;
        }
        if (!finished) {
            p.destroyForcibly();
            p.waitFor(5, TimeUnit.SECONDS);
            reader.join(2000);
            synchronized (out) { return new BgOutcome(out.toString().strip(), -1, true); }
        }
        reader.join(2000);
        synchronized (out) { return new BgOutcome(out.toString().strip(), p.exitValue(), false); }
    }

    // ==================================================================
    // 5. 核心循环：每次调用模型前，先把已完成的后台通知注入上下文
    // ==================================================================

    /**
     * 这就是 s04 那套 beforeLlmCall 挂点在本章的内联版（每章自包含，不引入 Hook 框架）。
     * 注入时机固定为"两次 LLM 调用之间"——结果不会插进正在组装的请求，也不会插进
     * 一次工具执行的中间，所以队列这一个线程安全原语就足够消灭竞态。
     *
     * <p>并入最后一条 user 消息而不是新起一条：模型在"读当前用户回合"时就能一并看到
     * 后台结果；最后一条不是 user 时才追加一条新的 user 消息。
     */
    static void injectBackgroundResults(List<Msg> messages, BackgroundManager bg) {
        String xml = bg.drainNotificationsAsXml();
        if (xml == null) return;
        System.out.println("[后台任务通知注入]\n" + abbrev(xml, 400));
        Block note = Block.text(xml);
        if (!messages.isEmpty() && "user".equals(messages.get(messages.size() - 1).role)) {
            Msg last = messages.remove(messages.size() - 1);
            List<Block> merged = new ArrayList<>(last.blocks);
            merged.add(note);
            messages.add(Msg.userBlocks(merged));
        } else {
            messages.add(Msg.userBlocks(List.of(note)));
        }
    }

    static void agentLoop(Llm llm, List<Msg> messages, BackgroundManager bg) {
        while (true) {
            injectBackgroundResults(messages, bg); // 每次调模型前：把已完成的后台结果寄回对话
            JsonNode resp = llm.chat(messages);
            List<Block> blocks = llm.parseAssistant(resp);
            messages.add(Msg.assistant(blocks));   // 先如实入账模型的这一轮

            List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
            if (calls.isEmpty()) return;           // 模型不再要求工具 → 本轮对话结束

            List<Block> results = new ArrayList<>();
            for (Block c : calls) {
                String output;
                switch (c.name) {
                    case "bash_background" -> {
                        String command = c.input.path("command").asText("");
                        System.out.println("$ [bg] " + command);
                        output = bg.start(command);    // 立刻返回任务 id，不等待命令结束
                        System.out.println(abbrev(output, 200));
                    }
                    case "background_check" -> {
                        String taskId = c.input.path("task_id").asText("");
                        System.out.println("$ [check] " + (taskId.isEmpty() ? "(全部)" : taskId));
                        output = bg.check(taskId);
                        System.out.println(abbrev(output, 200));
                    }
                    case "bash" -> {
                        String command = c.input.path("command").asText("");
                        System.out.println("$ " + command);
                        output = runBash(command);     // 同步等待
                        System.out.println(abbrev(output, 200));
                    }
                    default -> output = "错误：未知工具 " + c.name;
                }
                results.add(Block.toolResult(c.id, output));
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
                操作系统：%s（bash / bash_background 工具将使用 %s 执行命令）
                你可以用 bash 工具同步执行命令——先行动，再汇报结果；不要只描述你"打算"做什么。
                预计超过 5 秒的耗时命令（安装依赖、跑测试、构建、克隆仓库等），改用 bash_background：
                它会立刻返回后台任务 id，不阻塞对话，你可以在等待期间继续做别的事。
                后台任务完成后，结果会以 <task_notification> 消息自动注入对话，无需轮询；
                想中途确认进度或查看已有输出时，用 background_check（带 task_id 查单个，省略则列出全部）。
                判断不准时宁可把慢命令交给后台：放错了最多多等一轮，放前台则整段对话陪它干等。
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
        BackgroundManager bg = new BackgroundManager();
        System.out.println("s11: Background Tasks — 慢操作丢后台，agent 继续思考");
        System.out.printf("provider=%s  model=%s%n输入问题回车发送；/bg 查看后台任务；q 退出%n%n",
                cfg.provider, cfg.model);

        List<Msg> history = new ArrayList<>();
        Scanner sc = new Scanner(System.in, java.nio.charset.StandardCharsets.UTF_8);
        try {
            while (true) {
                System.out.print("s11 >> ");
                if (!sc.hasNextLine()) break;
                String query = sc.nextLine().trim();
                if (query.isEmpty()) continue;
                if (query.equalsIgnoreCase("q") || query.equalsIgnoreCase("exit")) break;
                if (query.equalsIgnoreCase("/bg")) {
                    System.out.println(bg.check(""));
                    System.out.println();
                    continue;
                }
                history.add(Msg.userText(query));
                try {
                    agentLoop(llm, history, bg);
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
            bg.shutdown();
        }
        System.out.println("再见。");
    }
}