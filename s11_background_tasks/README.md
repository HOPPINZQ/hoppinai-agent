# s11: Background Tasks — 慢操作丢后台, agent 继续思考

[s10](../s10_task_system/) → `s11` → [s12](../s12_cron_scheduler/)

> *"慢操作丢后台，Agent Loop 继续运行"* —— 后台线程执行命令，主循环立刻拿到回执继续干活；完成结果在后续轮次以通知注入对话。
>
> **Harness 层**：并发 —— 异步执行，不阻塞主循环。

---

## 问题

读取文件或跑一条 `git status` 通常很快，同步执行时等待并不明显。但安装依赖、跑完整测试、构建项目可能要几分钟。命令返回之前，Harness 既处理不了当前响应里的下一个工具调用，也进不了下一轮——模型和循环一起干等。

如果后续工作并不依赖这条命令，等待就没有意义。例如 Agent 启动全套测试后，本来还能顺手检查文档、整理别的文件，同步执行却会让整个循环停在这条 Bash 调用上。

s11 要解决的就是：**让耗时命令在后台执行，主循环可以立刻继续做别的事，并在后续轮次收到完成结果。**

## 解决方案

![](images/background-tasks-overview.svg)

本章把慢操作交给后台守护线程。当前工具调用先返回一个带任务 id 的占位 `tool_result`，Agent Loop 照常运行；下一次调用 LLM 前，主循环把已完成任务的结果以 `<task_notification>` 通知的形式并入对话。

同步 vs 后台：

| | 同步 (`bash`) | 后台 (`bash_background`) |
|---|---|---|
| 慢操作 | 当前工具调用被阻塞 | 守护线程池里执行 |
| Agent Loop | 等待命令返回 | 收到占位结果后继续运行 |
| 结果 | 命令结束后返回 | 先返回 `bg_0001` 这样的任务 id，后续轮次注入结果 |
| 何时使用 | 快命令，或下一步依赖其输出 | 预计超过 5 秒、且当前不依赖其输出的命令 |
| 主动查询 | — | `background_check`（带 `task_id` 查单个，省略列全部） |

## 工作原理

`s11_background_tasks.java` 在 s01 的循环上只叠了四块：`bash_background` 工具、`BackgroundManager`、通知注入、`background_check`。按四步读。

**第 1 步：显式请求后台执行。** 模型通过 `bash_background` 工具明确表达"这条命令丢后台"——不再靠猜 `install`、`build`、`test` 等关键词：

```java
{"bash_background", "在后台线程中执行命令，立即返回后台任务 id，不阻塞当前对话。适用于预计超过 5 秒的耗时命令（装依赖、跑测试、构建、克隆仓库等）。完成后结果会自动注入对话。",
 """
 {"type":"object","properties":{"command":{"type":"string","description":"要在后台执行的命令"}},"required":["command"]}
 """},
```

**第 2 步：登记任务，立刻返回任务 id。** `BackgroundManager.start()` 先写入任务表，再把执行体提交给线程池，然后马上返回回执——绝不等待命令结束：

```java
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
```

模型这一轮拿到的 `tool_result` 里没有任何执行输出，只有任务 id——它就是后续追踪、查询、对号的锚点。

**第 3 步：后台线程跑完，把结局写回任务表并入队。** 执行体在守护线程里跑完整条命令，四种结局（`completed` / `failed` / `timeout` / 中断）都落到同一个收尾：写状态、写结果、把任务 id 塞进完成队列 `ready`：

```java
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
```

任务表用 `ConcurrentHashMap`，完成队列用 `ConcurrentLinkedQueue`——两者都是 JDK 自带的线程安全原语。任务对象里 `status`/`result` 由后台线程写、主线程读，`BgTask` 用 `synchronized` 的 `finish/status/result` 方法保证可见性。

**第 4 步：下一次调用 LLM 前，排空队列并注入通知。** 注入放在循环顶部、"调用模型之前"这个固定时机（s04 的 `beforeLlmCall` 挂点在本章的内联版）：

```java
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
```

通知长这样，每条一个结构化块，命令摘要限 80 字符、结果摘要限 500 字符：

```java
sb.append("<task_notification>\n")
  .append("  <task_id>").append(task.id).append("</task_id>\n")
  .append("  <status>").append(task.status()).append("</status>\n")
  .append("  <command>").append(abbrev(task.command, BG_COMMAND_SUMMARY_CHARS)).append("</command>\n")
  .append("  <summary>").append(abbrev(task.result(), BG_MAX_NOTIFICATION_CHARS)).append("</summary>\n")
  .append("</task_notification>");
```

为什么不用原始 `tool_use_id` 回填？因为那次 `bash_background` 调用已经用"已启动"的占位 `tool_result` 回复过了——一条 `tool_use` 永远只对应一条 `tool_result`。后台结果作为独立的用户事件并入对话，模型在下一轮"读历史"时自然看到。

循环本体几乎没变，只是把注入放在顶部，并在工具分发里多出两个分支：

```java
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
```

主动查询工具 `background_check` 走 `BackgroundManager.check()`：带 `task_id` 返回该任务的状态与已有输出（运行中则提示暂无输出），不带则列出全部任务。REPL 里还留了个控制台入口：输入 `/bg` 直接看任务总表。

### 合起来跑

```
Turn 1:
  LLM → bash_background "sleep 3 && echo background_done"
  → start() 登记 bg_0001，守护线程开跑
  → tool_result: "[后台任务 bg_0001 已启动]..."

  LLM → bash "echo foreground_done"          （主循环没有等后台，立刻干别的）
  → tool_result: "foreground_done"

  LLM → background_check "bg_0001"
  → "[running] bg_0001 ... (运行中，暂无输出)"

Turn 3:
  后台线程跑完 → 任务表写 completed → ready.offer("bg_0001")
  → injectBackgroundResults() 在调模型前排空队列
  → 消息里并入 <task_notification> status=completed summary=background_done
  → LLM 看到通知，汇报结果
```

慢命令在后台跑的同时，主循环完成了前台命令和一次状态查询——两件事真正同时发生了。

## 关键设计

**① 为什么"完成通知注入"而不是阻塞等待？** 阻塞等待把并行又打回了串行。让后台线程直接回调主循环看似最快，却可能在主循环组装请求的半路上闯入，竞态防不胜防。通知队列让双方只遵守一个约定：**后台线程只管往队列里放，主循环只在两次 LLM 调用之间排空它。** 注入时机固定在"轮与轮之间"，结果既不会插进正在组装的 HTTP 请求，也不会插进一次工具执行中间；一个 `ConcurrentLinkedQueue` 就消灭了回调地狱。代价是后台结果**不会主动唤醒模型**——如果模型在通知入队前就结束了本轮对话，结果要等下一次用户提问进入循环时才会被注入；想拿到实时进度就用 `background_check` 主动查。

**② 为什么用 daemon 线程？** 线程池里的线程全部 `setDaemon(true)`。如果主流程已经干完活要退出，而某条后台命令还挂着（等一个永不返回的调用、或陷入死循环），非守护线程会把整个 JVM 吊成僵尸；守护线程随主程序一起自然消亡，不需要任何额外清理代码，进程退出永远是干净的。正常退出路径上 `main` 的 `finally` 还会调 `bg.shutdown()`（`pool.shutdownNow()`），顺手中断仍在跑的后台线程并强杀对应进程。

**③ 把失控的每一维都设上闸门。** 后台化解放了时间，也放大了危险的维度：

| 失控维度 | 闸门 |
|---|---|
| 时间 | 单条后台命令 300 秒超时（`BG_TIMEOUT_SECONDS`），到点 `destroyForcibly()` 强杀并标记 `timeout` |
| 体量 | 任务表结果限 5 万字符（`BG_MAX_RESULT_CHARS`），注入通知摘要限 500 字符（`BG_MAX_NOTIFICATION_CHARS`），命令摘要限 80 字符 |
| 数量 | 任务表封顶 100 条（`BG_MAX_RETAINED_TASKS`），超出后只淘汰最早的已结束任务，运行中的绝不碰 |
| 读输出阻塞 | 输出读取放在单独的守护线程，主线程用 `waitFor(timeout)` 等待——命令挂起不输出也能按时走到超时分支 |

另外，`bash_background` 沿用与同步 `bash` 相同的危险命令黑名单；它不是权限体系（完整权限在 s03），只是教学版最粗的拦截。

**④ 与 s12 定时的关系。** s11 解决的是"**现在**要跑的慢命令怎么不挡路"——由模型显式发起，跑完把结果寄回。s12 的 Cron Scheduler 是时间维度上的变种：由"到点"触发执行，而不是"现在"；它可以直接复用本章后台执行的那套模式（后台线程跑任务 + 结果入队 + 注入对话），只是触发源从工具调用换成了定时器。如果说 s11 是"把时间用满"，s12 就是"让时间自己来敲门"。

## 试一下

> **安全提示**：代码会执行模型生成的 shell 命令，建议在临时目录里跑。

```sh
# 首次：准备依赖与配置（若已执行过 s01 可跳过）
mvn -q dependency:copy-dependencies -DoutputDirectory=lib
cp .env.example .env        # 填入 API_KEY（默认走 DeepSeek，环境变量 DEEPSEEK_API_KEY 亦可）

bin/run.sh s11_background_tasks   # Windows 用 Git Bash
```

试试这些提示词：

1. `后台跑 sleep 5 && echo done，然后先数一下 md 文件，再汇报后台结果`
2. `用 bash_background 启动 sleep 3 && echo background_done，同时用 bash 执行 echo foreground_done，等通知出现后再用 background_check 确认结果`
3. `启动一条 10 秒的后台命令，立刻用 background_check 查一下它的状态`

观察重点：

- `bash_background` 是否**立刻**返回了 `bg_0001` 这样的任务 id，而不是等命令跑完？
- 等待期间模型是否继续调用了别的工具（前台命令、`background_check`）？
- 完整结果是否在后续轮次以 `<task_notification>` 的形式自动注入，而不是靠模型轮询？`background_check` 查到的状态与输出是否一致？

## 下一步

后台任务解决了"慢操作不阻塞"。但如果想让某件事**定时**发生呢？比如"每天早上 9 点跑测试"、"每 5 分钟检查一次服务器状态"。

[s12: Cron Scheduler](../s12_cron_scheduler/) —— 给 Agent 装一个闹钟：到点自动往运行队列里送活。