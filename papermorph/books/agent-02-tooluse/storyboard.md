# 六件工具，一个循环 — storyboard（2026-12-07 重写版）

Film: `site/agent-02-tooluse/ch01/` · zh · 142.9 s（2:23）· 1600×900 · 配音 123.2 s + 停顿
Angle: 加工具不改循环——循环是内核，工具是可插拔的零件；专用工具把"不受约束的 Shell"换成"有形状的参数"。

| # | beat | ~s | 旁白（说什么） | 画面（看到什么） | 来源 |
|---|---|---|---|---|---|
| 1 | open | 0–21.0 | 上一集的循环只有 bash 一把锤子：cat 截断不可预测，sed 遇到特殊字符就崩，每次调用都是不受约束的安全面。这一集不换循环，只换工具。 | 横格纸。左侧一张 01 的小终端卡片（bash 一把锤子），右侧三行红字缺陷逐条划线；随后"02"印章落下。 | README「Module 01 只有一个 bash 工具…不受约束的安全面」 |
| 2 | tools | 21.0–44.6 | 六件工具：bash、read_file、write_file、edit_file、glob、content_search。每件只有一件事，参数先写成 JSON Schema：类型、说明、必填；模型填参数，Jackson 把字符串映射成类型。 | 六张工具卡按 3×2 落位（真实 required 列表），每卡：工具名（mono）+ 中文动作 + 参数 + `required: [...]`；说到 Schema 时右侧出现一份真实 schema 片段与 `BashInput` 类型卡。 | `ToolDefinition.java` 31–105 行；`tool/schema/*.java` 六个 Input 类 |
| 3 | search | 44.6–68.6 | content_search 先看有没有 ripgrep：内置二进制、环境变量 RG_PATH、系统 PATH，三级定位；找到就进程调用，stderr 单独消费防挂死，30 秒超时，64KB 边读边截；找不到就退回纯 Java 扫描，工具照样能用。 | 一条三级定位的阶梯（内置 → RG_PATH → PATH）→ 命中 ripgrep 分支；右侧三枚护栏标签：`stderr 独立消费`、`30s 超时`、`64KB 截断`；最后一条兜底箭头指向 `JavaContentSearcher`。 | `Tools.java` 615–760 行；`tool/search/RipgrepLocator.java`、`JavaContentSearcher.java` |
| 4 | bash | 68.6–87.6 | bash 也加了护栏：120 秒强杀、输出满 50,000 字符截断并写明被截断；Windows 走 cmd 或 powershell，Linux/Mac 走 bash；编码按系统选 UTF-8 或 GBK，中文输出不乱码。 | 终端卡片：`cmd.exe /c` / `powershell.exe -Command` / `bash -c` 三个分支亮起；下方两枚红章 `120s 强杀`、`50,000 字符截断`，编码行 `UTF-8 / GBK`。 | `Tools.java` 129–235 行 |
| 5 | run | 87.6–113.1 | 真实跑一遍：glob 一次调用列出 33 个 Java 文件；content_search 一次调用命中 52 行、6 个文件；两次工具调用，7,411 个输入 token、1,136 个输出 token。模型自己把结果分类汇总成一张表。 | 大终端卡片逐行打出真实记录（节选，保留原样）：`工具: glob({"pattern": "**/*.java"})` → 文件清单滚动 → `工具: content_search({"pattern": "SessionManager"})` → 命中行 → `AI: 33 个（31 个 main + 2 个 test）…`；右侧计数卡：调用 2 / 输入 7,411 / 输出 1,136 / 缓存命中 27.6%。 | `tools/agent-02-tooluse/run-clean.log`（2026-12-07，`deepseek-v4-flash`，会话 20261207-223308-90b0） |
| 6 | code | 113.1–130.4 | 而内核一行没改：入口类只是多写了六行 tools.add；调度还是那一次遍历，按名字找到 ToolDefinition，invoke 执行。工具变六件，循环还是 01 的那一圈。 | 代码纸：`tools.add(BashDefinition)` … 六行；红线划出 `for (ToolDefinition tool : tools)` 的名字匹配；左侧一枚小循环图标与 01 相同，标注"同一个 run()"。 | `Agent02.java` 34–44 行；`ZQAgent.java` executeToolCalls 匹配段 |
| 7 | end | 130.4–142.9 | 加工具不改循环，加能力也不改循环——这条规矩，后面二十多个模块一直在用。 | 片名落定 + 运行命令 `mvn -pl hoppinzq-module-agent-02-tooluse exec:java -Dexec.mainClass=com.hoppinzq.agent.Agent02`；底部一行：下一站 03 待办清单。 | README 快速开始 |

## Sources / facts

- 工具数量与注册：`Agent02.java` 34–44 行六个 `tools.add(...)`（bash / edit_file / write_file / read_file / glob / content_search）。
- 真实 required 列表：`ToolDefinition.java` 41（command, type）、51（path）、64（path, content）、78（空）、93（pattern）、105（pattern）。
- content_search 参数：pattern、path、fileType、caseSensitive（`ContentSearchInput.java`）。
- bash 护栏：`Tools.java` 129 行 `BASH_TIMEOUT_SECONDS = 120`、131 行 `BASH_MAX_OUTPUT_CHARS = 50_000`、158/161/164 行 cmd/powershell/bash 分支、186 行 UTF-8/GBK、235 行截断提示文案。
- ripgrep：651 行 `RipgrepLocator.locate()`，671–745 行进程调用（689 行 `MAX_RESULT_CHARS = 64 * 1024`、690 行 stderr 2000 字符、30 秒超时），746 行起兜底 Java 实现。
- glob 上限：`Tools.java` 586 行 `int globLimit = 200`。
- 真实运行：会话 20261207-223308-90b0，输入「用 glob 数一下…再用 content_search 找出…只做这两步」；`glob(**/*.java)` 返回 33 个文件（模型汇总为 31 main + 2 test），`content_search(SessionManager)` 返回 52 行命中、涉及 6 个文件；`/stats` 调用 2 次、输入 7,411、输出 1,136、缓存命中 2,048（27.6%）、总计 8,547。日志 `tools/agent-02-tooluse/run-clean.log`。
- 内核未改：01 与 02 的 `base/ZQAgent.java`、`client/`、`session/`、`capability/` 契约由 `bin/check-kernel-sync.sh` 校验逐字节一致。