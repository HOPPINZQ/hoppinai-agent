# 一个工具，一个循环 — storyboard

Film: `site/agent-01-baseloop/ch01/` · language zh · 160.7 s (2:41) · 1600 × 900
Angle: 一个工具 + 一个循环 = 一个智能体；这个循环从 01 到 25 逐字节没改。

| # | beat | s | 旁白（说什么） | 画面（看到什么） | 来源 |
|---|---|---|---|---|---|
| 1 | open | 0–20.8 | 一个工具，一个循环。没有编排框架，没有黑盒。这是整个系列的第一个模块，也是后面二十四个模块共用的那台发动机。先看清最小的那台机器。 | 暖纸横格纸。片名先立住，随后一张终端卡片落下，逐字打出「你: 看看当前目录下有哪些文件」和 `bash({"command":"dir /b"})`、结果列表与 AI 的第一句。印章「真实运行」落下；说到「发动机」时，舞台顶端 01–25 的刻度亮起，01 为红。 | 真实运行记录 `tools/agent-01-baseloop/run-module.log`；模块 01–25 列表见仓库根 `pom.xml` |
| 2 | loop | 20.8–50.6 | 拆开看，只有四样东西：系统提示词、消息历史、工具清单、一个循环。历史与工具发给模型；模型说调用 bash；程序执行，把输出追加回历史；再发一次。出口只有一个：模型不再调用工具。没有这个出口，工具调用就只是一次会议。 | 四张纸卡落在桌面上：提示词、工具清单（虚线箭头指向 LLM）、消息历史、执行 bash。三条实线箭头组成三角循环：`messages`、`tool_calls`、`{"role":"tool"}`（红色，结果回到历史）。`while (还要工具)` 红章在循环中心亮起；最后一条红箭头从 LLM 指向「回答」，标「不再调用工具」。 | `base/ZQAgent.java` run() 第 139–167 行；`LlmMessage.tool(...)` |
| 3 | run | 50.6–88.6 | 现在真跑一遍。输入：看看当前目录下有哪些文件。它调用 bash 执行 dir；输出回到上下文；又补一条命令确认路径；这才回答。两个文件、七个目录。两次调用，一次回答。动手的始终是这段循环。它先列目录，再确认路径，最后才总结——这就是循环在替你追问。 | 一张大终端卡片，按旁白的词逐行打出真实记录（保留原样）：两次 `工具: bash(...)`、`结果: .sessions pom.xml README.md src target`、`2 个文件 13,610 字节 7 个目录`、`AI: 当前目录下有 2 个文件、7 个目录。`。右上角计数器 0→1→2；「动手的：这段循环」的红框括住整张卡。旁白结束后，一张会话账本小卡浮出：`3 次调用 · 5,404 输入 · 435 输出`、`缓存命中 3,456（64%）`。 | 真实运行日志（`tools/agent-01-baseloop/run-module.log`，2026-12-06，DeepSeek `deepseek-v4-flash`）；`/stats` 输出 |
| 4 | code | 88.6–122.7 | 循环短得不像话。外层等你输入；内层一个 while，条件是模型还要调用工具；循环体只有三步：执行、追加、再问一次。它不再调用工具，就回到外层。其余代码都在伺候它：写 .sessions、工具描述成 JSON Schema、两种协议翻译成同一份请求。模型负责想，循环负责做，会话负责记。 | 第一张代码纸：入口类六行装配。随后换成循环纸：外层 `while (true)`、内层 `while (hasPendingToolCalls(response))`（红线划出），循环体三行执行/追加/再问。右侧页边注依次出现：`.sessions/<id>.json · 每条消息落盘，重启恢复`；`JSON Schema · 工具的说明书`；`OpenAI · Anthropic · 同一份请求`。 | `Agent01.java` 28–39 行；`ZQAgent.java` 139–167 行；`session/`、`ToolDefinition.java`、`client/` |
| 5 | echo | 122.7–149.1 | 从 01 到 25，循环没有重写——二十五个模块内核逐字节一致。记忆、权限、子代理、压缩、定时任务，都是挂在循环前后的能力，通过四个钩子插进来。变的是能力，不变的是循环。以后你每加一个功能，只问一句：它能不能挂成一个能力？ | 25 枚模块卡片排成 5×5，01 红框圈出；一条红线在卡片之间的缝里穿行，标「同一个循环 · 内核逐字节一致」。说到能力时网格压暗，五枚红章标签落在下方：记忆 / 权限 / 子代理 / 上下文压缩 / 定时任务。 | CLAUDE.md「两层设计」；`bin/check-kernel-sync.sh`；`capability/AgentHook.java` 的四个钩子 |
| 6 | end | 149.1–160.3 | 一个工具，一个循环，等于一个智能体。剩下的，都是往这个循环上长出来的。 | 回到片名。终端卡片打出运行命令 `mvn -pl hoppinzq-module-agent-01-baseloop exec:java -Dexec.mainClass=com.hoppinzq.agent.Agent01`；五个能力词在下方亮起；157 s 起末尾一行：下一站 02 工具调用，停留到片尾。 | README 快速开始；模块 02 标题 |

## Sources / facts

- 模块只有 `bash` 一个工具：`Agent01.java` 第 30–31 行 `tools.add(BashDefinition)`。
- 内层循环条件 `hasPendingToolCalls(response)`：`ZQAgent.java` 第 139 行；方法在第 185–191 行，以 `finish_reason == TOOL_CALLS` 为主判据，toolCalls 非空兜底。
- 工具结果作为 `role=tool` 消息追加：`executeToolCalls()` 第 206–256 行；`LlmMessage.tool(callId, result)`。
- 会话落盘 `.sessions/<id>.json`：`SessionManager` / `SessionStore`；启动恢复在 `bootstrap` 第 65–111 行。
- 双协议：`client/OpenAIProvider.java`、`client/AnthropicProvider.java`、`LlmProviders.create()`。
- 25 个模块内核逐字节一致：仓库 `bin/check-kernel-sync.sh`（以 06-compact 为权威源）。
- 四个钩子：`capability/AgentHook.java` — beforeLlmCall / afterLlmResponse / beforeToolCall / afterToolCall。
- 真实运行：2026-12-06，`mvn -q exec:java -Dexec.mainClass=com.hoppinzq.agent.Agent01`，输入「看看当前目录下有哪些文件」，模型 `deepseek-v4-flash`；输出 2 次工具调用、2 个文件 13,610 字节、7 个目录（含 . 与 ..）。日志在 `tools/agent-01-baseloop/run-module.log`。
- 会话账本：同一次会话的 `/stats` — 3 次调用、输入 5,404、输出 435、缓存命中 3,456（64.0%）。
- 音乐：J. S. Bach, Cello Suite No. 1 Prelude (BWV 1007), performed by Fopseh, CC0, Wikimedia Commons。剪辑时用 atempo 0.9632 适配片长，loudnorm 到 −16 LUFS。
## 深入（新增）

| beat | 旁白 | 画面 | 来源 |
|---|---|---|---|
| deep | 再往里看三个细节：循环条件只看 stop_reason；每次响应 printText；截断时 warnIfTruncated。 | 三张细节卡：退出条件 / 每次都打印 / 截断告警。 | ZQAgent 139–167、176–196 行；s01「处理响应」 |
