# 把草稿纸留给孩子 — storyboard

Film: `site/agent-04-subagent/ch01/` · language zh · 1600 × 900 · documentary · 约 3 分钟
Angle: 父智能体是调度者，不是什么都自己干。子智能体在自己的 messages 里跑完整个循环，只把最后一段摘要和一行 token 账本交回来；草稿纸留在孩子那边。
Look: 沿用 01–03 的纸面技术笔记（暖纸、横格、墨线、等宽代码、红印章）；本片反复出现「父/子两张上下文卡 + 草稿纸漏斗」。

| # | beat | 旁白（说什么） | 画面（看到什么） | 来源 |
|---|---|---|---|---|
| 1 | open | 一个任务太大，主智能体自己的上下文会先被草稿纸淹死。大任务拆小：把一小块交给另一个循环。模块 04 的答案，是子智能体。 | 片名「把草稿纸留给孩子」先立住。顶端 01–25 的系列刻度亮起，04 为红。左边一张父上下文卡，工具记录一行行堆到溢出；一条虚线把它拆成一小块，推进右边一张空白的孩子卡。落章「上下文隔离」。 | `hoppinzq-module-agent-04-subagent` README 引语；`Agent04.java` 44–74 行；系列模块列表见仓库根 `pom.xml` |
| 2 | isolate | 子智能体有自己的 messages 数组，从空开始；父对话里的历史，它一行也看不到。它只带三个文件工具：读、写、改——没有 bash，没有搜索，没有 todo，也没有 sub_agent。最小权限，也顺手堵死了递归。 | 两张并排的上下文卡：`父 messages[]` 写满历史，`子 messages[]` 只有一条 user 任务。下方两排工具芯片：父 8 个（bash / read / write / edit / glob / content_search / todo / sub_agent），子 3 个（read / write / edit）；子侧缺的工具用红叉列出，`sub_agent` 上写「防递归」。 | `SubAgentCapability.java` 44–62、84–97 行；`SubAgent.java` 49–52 行（只有 read/edit/write）；`Agent04.java` 48–58 行（父的基座 6 + todo + sub_agent） |
| 3 | return | 子智能体跑完自己的循环，只把最后一段话交回来。中间的工具调用、读过的文件、写错的版本，全部留在它自己的上下文里，父智能体只收到一段摘要。再加一行 token 账本：这次子任务烧了多少输入、多少输出。 | 孩子卡里堆满工具记录（read / write / edit / task_completed），一只漏斗把它们压成一张摘要小条，飘回父卡；小条下方是 `输入=… 输出=… 总计=…` 的账本。页边注：`task_completed` 收工、`≤ 30 轮`。 | `SubAgentRunner.java` 51–120 行（独立 messages、task_completed、迭代上限）、126–160 行；`SubAgentSessionResult.java` 46–59 行；`SubAgentConfig.java` 17 行 |
| 4 | run | 真跑一次。任务：用子智能体写一个 HTML，介绍这个模块怎么工作。父智能体先列三项：看目录、委托、验证。只调一次 sub_agent；子智能体在自己的上下文里写完四万三千字节的 index.html，回来一段摘要和两万二千 tokens 的账本。父智能体读文件、跑 dir，清单三杠三。十三次调用，七万八千 tokens——孩子的草稿纸没进父上下文。 | 左边终端卡：`你: AI，用你的子智能体，帮我编写一个 html…`；`todo → 0/3`；`工具: sub_agent(prompt=…)`；`结果: ✅ index.html 已创建` 摘要；`子智能体 Token 使用: 输入=11791, 输出=10892, 总计=22683`；`read_file(index.html)`；`bash(dir)` → `43,683 字节`；`todo → 3/3`。右边一张父/子账本卡：父 `13 次调用 · 74,343 输入 · 3,737 输出`，子 `22,683 tokens`；箭头标「只回摘要」。 | 真实会话 `hoppinzq-module-agent-04-subagent/.sessions/20260702-160031-5d3d.json`（2026-07-02，DeepSeek `deepseek-v4-flash`）；工具调用与结果原文见 `tools/agent-04-subagent/session-160031.txt` |
| 5 | code | 子智能体能力只做三件事：注册 sub_agent 工具；onStart 捕获宿主，复用同一个 provider 和 model；执行时拉起一个独立的 SubAgentRunner。Runner 是主循环的迷你副本：请求、执行工具、回灌，直到 task_completed 或没有工具调用。最多三十轮；token 用量回调把孩子的账累加，随摘要一起交回。 | 三张代码纸卡。左：能力注册 `tools()` 的 sub_agent 定义与 `onStart(agent)`。中：`SubAgentRunner.run` 的循环（`messages.add(user)` → `provider.complete` → 工具回灌 → `task_completed`），红线圈出 `MAX_ITERATIONS`。右：`SubAgentSessionResult` 的 `inputTokens/outputTokens` 与 `formatTokenUsage()`；入口装配 `agent.capability(subAgent)`。 | `SubAgentCapability.java` 44–79 行；`SubAgentRunner.java` 51–120 行；`SubAgent.java` 41–79 行；`SubAgentSessionResult.java` 16–59 行；`Agent04.java` 54–63 行 |
| 6 | end | 父智能体是调度者，不是什么都自己干。把一整块任务交给另一个循环，草稿纸留在孩子那边。下一站，05 技能——给智能体一本按需翻页的手册。 | 回到片名。终端打出运行命令 `mvn -pl hoppinzq-module-agent-04-subagent exec:java -Dexec.mainClass=com.hoppinzq.agent.Agent04`；父卡与孩子卡并排，孩子的草稿纸被折好收起；末尾一行：下一站 05 技能。 | `Agent04.java` 44–74 行；模块 05 标题 |

## Sources / facts

- 父的基座工具 6 个，能力再注册 todo 与 sub_agent：`Agent04.java` 48–58 行；提示片段 61–63 行。
- 子智能体只有三个文件工具 read_file / edit_file / write_file：`SubAgent.java` 49–52 行；`SubAgentCapability.java` 84–90 行（无 bash/搜索/todo/sub_agent）。
- 独立上下文：`SubAgentRunner.run` 从 `new ArrayList<>()` 开始，只放一条 user prompt（54–55 行）；父对话的 messages 不传入。
- 收工契约：模型调用 `task_completed` 时返回其 `result` 文本（94–108 行）；否则没有工具调用时返回最后一段文本（113–116 行）。
- 迭代上限：`SubAgentConfig.MAX_ITERATIONS = 30`；Runner 在第 60–63 行检查并终止。
- 工具执行：Runner 的 `invokeTool` 与内核同语义，找不到/异常都以「错误: …」回灌（126–160 行）。
- token 账本：Runner 的 `usageConsumer` 每次调用累加（56–61、75–77 行）；`SubAgentSessionResult.formatTokenUsage()` 输出「输入/输出/总计」（56–59 行）；能力把结果与账本一起回灌（69–79 行）。
- 复用一个 provider/model：`SubAgentCapability.onStart` 捕获宿主（44–46 行），执行时传 `agent.getProvider()` / `agent.getModel()`（72–73 行）。
- 真实会话（2026-07-02，`20260702-160031-5d3d`，DeepSeek `deepseek-v4-flash`）：用户「AI，用你的子智能体，帮我编写一个 html，内容是介绍你的模块是怎么工作的」；todo 3 项（了解目录 / 委托写 HTML / 验证）；1 次 `sub_agent`；子智能体写出 `index.html` 43,683 字节，返回摘要与 `输入=11791, 输出=10892, 总计=22683`；父 `read_file` 验证并 `bash(dir)` 看到 43,683 字节；todo 3/3。
- 父的账本：13 条 usage，输入 74,343，输出 3,737，总 78,080。子智能体的中间工具历史不在父会话里，父只收到摘要与 token 行。
- 旧会话的工具输入没有落盘（`toolInputJson` 为空），画面只显示工具名、摘要与真实返回文本，不伪造 prompt 参数。
- 旁白 Edge `zh-CN-YunxiNeural`，rate `-4%`；音频由 `tools/agent-04-subagent/make_tts.py` 直接生成 MP3 与 `timings.js`（本机无 ffmpeg）。
- 音乐：复用 01 的巴赫大提琴（160.56 s），在尾声淡出，赶在音轨循环之前。

## 深入（新增）

| beat | 旁白 | 画面 | 来源 |
|---|---|---|---|
| deep | 三个设计细节：三件工具；摘要返回；编辑归一化。 | 三张细节卡：三件工具 / 摘要返回 / 编辑归一化。 | SubAgent 49–52 行；SubAgentRunner 51–120 行；Tools.normalizeForReplace 789–801 行 |
