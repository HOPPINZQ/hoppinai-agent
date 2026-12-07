# 六件工具，一个循环 — storyboard

Film: `site/agent-02-tooluse/ch01/` · language zh · 1600 × 900 · documentary · 约 216 s (3:36)
Angle: 工具变多，循环不变。加一件工具 = 往清单里加一张说明书（名字 / 描述 / JSON Schema / 处理函数），循环按名字查表。content_search 用 ripgrep 把“全读”换成“模型写正则、只取命中的行”。
Look: 复用 01 的纸面技术笔记（暖纸、横格、墨线、等宽代码、红印章）；01 的 books/site 只读，不覆盖。

| # | beat | 旁白（说什么） | 画面（看到什么） | 来源 |
|---|---|---|---|---|
| 1 | open | 在模块 01 里，这台智能体只有一把 bash 锤子：所有活都塞进 shell。cat 截断多少行，说不准；sed 碰到特殊字符就崩；每一次 bash 调用，都是一片不受约束的安全面。模块 02 的答案是六件专用工具：跑命令、读文件、写文件、改文件、找文件、搜内容。六件工具，同一个循环。 | 片名「六件工具，一个循环」先立住。一张写着 `bash` 的工具卡落下，旁边三行小字：`cat` 截断、`sed` 崩、无边界。说到六件工具时，另外五张工具卡从它身后展开成扇形；顶端 01→02 的刻度亮起，02 为红。 | `Agent02.java` 36–53 行；`ToolDefinition.java` 31–110 行；README「项目简介」 |
| 2 | tools | 先看工具本身。每件工具只做一件事。每个参数都写成 JSON Schema：类型、说明、必填项；模型照着填，Jackson 再把它映射回类型。相对路径统一从项目根目录解析；默认放开了限制——把路径限制打开，上一级目录就跳不出去。glob 最多回两百条，bash 最多跑一百二十秒。名字、说明、参数、边界——这就是工具的契约。 | 六张工具卡排成 2×3：bash(command,type)、read_file(path)、write_file(path,content)、edit_file(path,oldStr,newStr)、glob(pattern)、content_search(pattern,path,fileType,caseSensitive)。说到 Schema 时，每张卡下方浮出一行 `required: [...]`；说到边界时，四周画出 `ROOT` 虚线框，顶上标 `相对路径的解析起点` 与 `UNRESTRICTED_PATH_MODE = true（默认放开）`，一条 `..\\..\\etc` 的路径在限制打开时被红叉拦住；`glob ≤ 200`、`bash ≤ 120s` 两枚小标签出现。落章「工具的契约」。 | `ToolDefinition.java` 31–110 行（六个静态定义与 required 列表）；`Tools.java` 384–431 行（resolvePath；`UNRESTRICTED_PATH_MODE=true` 时相对路径仍从 ROOT 解析但跳过越界检查）、586–605 行（glob 200 条上限）、128–131 行（bash 120s 超时）；`AIConstants.java` 的 `UNRESTRICTED_PATH_MODE = true` |
| 3 | search | 六件工具里，content_search 最特别。它不是把一堆文件塞进上下文，而是让模型写一条正则，交给 ripgrep。ripgrep 按行扫、按文件类型过滤、区分大小写，只把命中的几行带回来。模型写正则，rg 做精确匹配——读的少了，答案反而更准。 | 左：写着 `src/**/*.java · 33 个文件` 的纸卡，红字「全部读进上下文」被划掉，页边注「上下文会变大」。中：搜索纸卡 `content_search({"pattern": "TODO", "fileType": "java"})`，其中 `"TODO"` 标红并注「AI 写的正则」；箭头指向 `ripgrep` 卡（按行 · 类型 · 大小写）。右：命中卡只列 `Agent02.java:26`、`ZQAgent.java:351`，注 `path:line:content`；落字「上下文更小 · 匹配更准」。 | `ToolDefinition.java` 83–97 行（ContentSearchDefinition）；`Tools.java` 637–749 行（searchContent / ripgrepSearch）；`RipgrepLocator.java`（内置 rg → RG_PATH → 纯 Java 降级） |
| 4 | dispatch | 工具变多了，循环改了吗？没有。注册只是往清单里加一行：new ToolDefinition，名字、描述、Schema、处理函数。循环拿着模型给的名字，在 List 里逐个比对，找到就调 invoke。ZQAgent 的 run、chatMessage、executeToolCalls，和 01 逐字节一致。加工具，改的是说明书，不是发动机。 | 左侧一张 `tools[]` 清单纸卡，六行工具名；中间一个 `LLM` 方框，吐出一张写着 `"read_file"` 的名字条；右侧一段小循环 `while (hasPendingToolCalls)`。说到注册，第七行 `my_tool` 落进清单；说到查表，红色高亮从第一行扫到 `read_file`，停住，箭头指向 `invoke(args)`；右上角落章「循环 0 行改动」，旁边一行 `01 ≡ 02 · 内核逐字节一致`。 | `Agent02.java` 38–52 行；`ZQAgent.java` 107、139–140、206–256 行；`ToolDefinition.invoke` 162–173 行；`bin/check-kernel-sync.sh` |
| 5 | run | 现在跑一次。先用 glob 找 src 下所有 Java 文件，回来三十三个。再用 content_search 搜 TODO，参数写的是相对路径 src——工具报错：系统找不到指定的文件。模型没有停，它换成绝对路径，重搜，找到两处；再加 caseSensitive，精确匹配只剩一处。四次工具调用，一次完整回答。模型看懂了错误，自己改了参数——这是工具契约在说话。 | 一张大终端卡，按旁白的词逐行打出会话记录（保留原样）：`glob({"pattern":"src/**/*.java"})` → 33 个文件；`content_search({"pattern":"TODO","path":"src",...})` → 红字 `错误: 搜索失败 (exit code=2) rg: src: 系统找不到指定的文件`；随后同一条工具换成绝对路径 → 两行命中；再加 `"caseSensitive": true` → 一行命中。右上角计数器 0→1→2→3→4；错误行旁一张手写小箭头标「自己换了绝对路径」。旁白结束后浮出账本：`4 次调用 · 10,565 输入 · 841 输出 · 缓存 7,552（71.5%）`。 | 真实会话 `.sessions/20261207-120000-demo.json`（2026-12-07，DeepSeek `deepseek-v4-flash`）；工具输出原文见 `tools/agent-02-tooluse/run-module.log` 与 `session-dump.txt`；`/stats` 汇总 |
| 6 | code | 调度本身只有几行。遍历工具清单，名字对上就执行；invoke 内部分三路：类型化函数、字符串函数、对象转 JSON。其余都在工具里：路径统一从 ROOT 解析，路径限制打开时挡住逃逸；Schema 说清参数的形状，Jackson 映射回类型。模型负责想，工具负责做，循环只负责把两边接上。 | 左卡是注册（`new ToolDefinition("read_file", …, ReadFileInput.class, Tools::readFile)` 的关键几行）；右卡是查表与 `invoke()` 的三路分派，`if (typedInvoker != null)` 与 `if (function != null)` 用红线划出。页边注依次出现：`ROOT.resolve(path).normalize()`（相对路径的解析起点）、`JSON Schema · 参数的形状与类型`、`模型想 · 工具做 · 循环接`。 | `ToolDefinition.java` 46–55、104–122、162–173 行；`ZQAgent.java` 225–242 行（`invokeTool` 用 Jackson 把 JSON 转成 `type` 再调 `invoke`，见 357–369 行）；`Tools.java` 384–431 行 |
| 7 | end | 六件工具，一个循环。加的每一件工具，都只是循环边上的一张说明书。下一站，03 待办清单——让智能体记住自己要做什么。 | 回到片名。终端打出运行命令 `mvn -pl hoppinzq-module-agent-02-tooluse exec:java -Dexec.mainClass=com.hoppinzq.agent.Agent02`；六件工具名在下方依次亮起；末尾一行：下一站 03 待办清单。 | README「快速开始」；模块 03 标题 |

## Sources / facts

- 六个工具与注册顺序：`Agent02.java` 38–45 行 — bash、edit_file、write_file、read_file、glob、content_search。
- 每个工具 = name + description + JSON Schema + type + handler：`ToolDefinition.java` 104–122 行；六个静态定义在 31–110 行。
- `edit_file` 的 required 列表为空：`ToolDefinition.java` 76–79 行（`List.of()`）。
- 查表调度：`ZQAgent.executeToolCalls` 206–256 行，`for (ToolDefinition tool : tools) if (tool.getName().equals(toolName)) { matched = tool; break; }`（225–231 行）。
- 三路 invoke：`ToolDefinition.invoke` 162–173 行。
- 路径解析与沙箱：`Tools.resolvePath` 384–431 行，相对路径统一以 `ROOT` 为起点（418–419 行）。注意默认配置 `AIConstants.UNRESTRICTED_PATH_MODE = true`，此时越界检查被跳过；把它设为 `false` 才有沙箱（说明文字因此写“路径限制打开时挡住逃逸”）。
- content_search 与 ripgrep：`ToolDefinition.ContentSearchDefinition` 83–97 行；`Tools.searchContent` 637–666 行调用 `ripgrepSearch` 671–749 行（`--line-number --with-filename --ignore-case --type`），`RipgrepLocator` 依次找内置二进制、`RG_PATH`，失败时降级到 `JavaContentSearcher`（654 行）。它替代的是“把整堆文件读进上下文”的召回：模型只给 pattern（正则）、path、fileType、caseSensitive，工具只回 `path:line:content` 的命中行。
- glob 200 条上限：`Tools.java` 586–594 行；bash 120 秒超时：128–131 行与 195–206 行。
- 循环与 01 逐字节一致：仓库 `bin/check-kernel-sync.sh`，以 06-compact 为权威源。
- 真实运行（2026-12-07）：`mvn -q -pl hoppinzq-module-agent-02-tooluse exec:java -Dexec.mainClass=com.hoppinzq.agent.Agent02`，会话 `20261207-120000-demo`，模型 `deepseek-v4-flash`。四次 API 调用、四次工具调用：
  1. `glob({"pattern": "src/**/*.java"})` → 33 个 Java 文件（31 main + 2 test）。
  2. `content_search({"pattern": "TODO", "path": "src", "fileType": "java"})` → `错误: 搜索失败 (exit code=2) rg: src: IO error ... 系统找不到指定的文件。 (os error 2)`。
  3. 同上，`path` 改为 `D:\ai\hoppinai-agent\hoppinai-agent\hoppinzq-module-agent-02-tooluse\src` → 2 处命中（`Agent02.java:26`、`ZQAgent.java:351`）。
  4. 同上，加 `"caseSensitive": true` → 1 处命中（`Agent02.java:26`）。
- 账本：4 次调用、输入 10,565、输出 841、缓存命中 7,552（71.5%）— 会话 `usage` 数组求和。
- 旁白使用 Edge `zh-CN-YunxiNeural`，rate `-4%`；音频由 `tools/agent-02-tooluse/make_tts.py` 直接生成 MP3 与 `timings.js`（本机无 ffmpeg，不使用 `tts.py`）。
- 音乐：复用 01 已批准的 J. S. Bach, Cello Suite No. 1 Prelude (BWV 1007), performed by Fopseh, CC0, Wikimedia Commons（`audio/bgm/part1.mp3`，160.56 s），同一段落、同一响度；本片约 216 s，`MUSIC_OFF` 让它在 run 第 22 s 淡出，赶在循环之前，后半段留给旁白。

## 深入（新增）

| beat | 旁白 | 画面 | 来源 |
|---|---|---|---|
| deep | 三个容易忽略的细节：三路 invoke；工具五件套；required 可为空。 | 三张细节卡：三路 invoke / 五件套 / required=[]。 | ToolDefinition 162–173 行；ToolDefinition 31–110 行 |
