# 先列步骤，再动手 — storyboard

Film: `site/agent-03-todo/ch01/` · language zh · 1600 × 900 · documentary · 约 3 分钟
Angle: 多步任务需要一个外部记忆：一块挂在循环边上的白板。模型写它、读它，每完成一步就更新；能力在模型连续三个回合不更新时敲一下桌子。
Look: 沿用 01/02 的纸面技术笔记（暖纸、横格、墨线、等宽代码、红印章）；本片多一块反复出现的「白板/清单卡」。

| # | beat | 旁白（说什么） | 画面（看到什么） | 来源 |
|---|---|---|---|---|
| 1 | open | 能力越强，活越长。多步任务一长，模型很容易忘了自己走到第几步。没有计划的 agent，走哪算哪。模块 03 的答案不是更长的提示词，而是一块白板：待办清单。 | 片名「先列步骤，再动手」先立住。顶端 01–25 的系列刻度亮起，03 为红。一条五步的路线在纸上铺开，走到一半变成乱线，红印章「走哪算哪」落下。说到白板时，一张写满方框的 todo 卡从纸面升起。 | `hoppinzq-module-agent-03-todo` README 引语；`Agent03.java` 35–60 行；系列模块列表见仓库根 `pom.xml` |
| 2 | plan | todo 工具只做一件事：把整张清单交回来。每项有 id、内容、状态；pending、in_progress、completed 三种，渲染成方框、箭头、叉。最多二十项，同时只能有一个进行中——计划不许膨胀，注意力不许分叉。每次更新，版本号加一，末尾的完成数跟着走。 | 一张大清单卡：五项任务，左侧方块随状态变成 `[ ]`、`[>]`、`[x]`，进行中的一项带 `<- activeForm`。右侧图例：`[ ] pending / [>] in_progress / [x] completed`。两枚约束标签落下：`≤ 20 项`、`in_progress ≤ 1`。卡片右下角停在 `v3 · (2/5)`；页边版本历史 `v1 (0/5) → v2 (1/5) → v3 (2/5)`。 | `TodoCapability.java` 53–83 行（todo 工具与嵌套 Schema）；`TodoManager.java` 61–116 行（校验、版本自增）、131–156 行（渲染）；`TodoConfig.java` 16–18 行 |
| 3 | remind | 白板不会自己说话。TodoCapability 挂了一个 beforeLlmCall 钩子：每轮模型调用前，比较版本号。连续三个回合没更新，就往上下文里塞一张提醒条。提醒一次，计数归零；不刷屏，也不让清单悄悄烂掉。 | 左侧一个 LLM 循环框，右侧一张消息列表纸卡。一个计数器 `0 → 1 → 2 → 3`；到 3 时，一张红色 `<reminder>` 小条滑进消息列表：「您已经 3 个回合没有更新待办事项列表了。」计数器随即归零。页边注：`version 变了 → 计数清零`、`没变 → +1`。 | `TodoCapability.java` 88–131 行（beforeLlmCall / maybeRemind）；`TodoConfig.java` 18 行（REMINDER_ROUNDS = 3） |
| 4 | run | 真跑一次。任务：创建一个 Python 项目，包含 utils.py 和 tests 目录。它先列五项：目录、utils、测试包、测试文件、最后验证。然后每写一个文件，就把对应的框打勾：一杠五、二杠五、四杠五。最后一项验证跑了三十一个测试——第一次一败三十成，改完再跑，三十一全绿。清单收在五杠五。十三次模型调用，十六次工具调用，两万二千 tokens。 | 左边一张大终端卡，按旁白的词逐行打出 2026-07-02 的会话：`你: 帮我创建一个 Python 项目，包含 utils.py 和 tests 目录`；`工具: glob`；`工具: todo(5 项)`；`write_file(utils.py) → 5862 字节`；`todo → 1/5`；`write_file(tests/__init__.py) → 55 字节`；`todo → 2/5`；`write_file(tests/test_utils.py) → 9698 字节`；`todo → 4/5`；`bash(pytest) → 1 failed, 30 passed`；`edit_file → OK`；`bash(pytest) → 31 passed`；`todo → 5/5`。右边一张清单卡同步打勾。说到数字时浮出账本：`13 次调用 · 16 次工具 · 22,044 tokens`。 | 真实会话 `hoppinzq-module-agent-03-todo/.sessions/20260702-133115-3ea9.json`（2026-07-02，DeepSeek `deepseek-v4-flash`）；工具调用与结果原文见 `tools/agent-03-todo/session-133115.txt` |
| 5 | code | 代码只有三块。todo 的 Schema 是嵌套的：todos 数组，每项 id、content、status 三个必填。TodoManager 在更新时校验：内容非空、状态合法、最多二十项、进行中至多一个；通过后 version 加一。入口类只多两行：注册能力，拼上它贡献的提示片段。工具、提醒、/todos 命令、任务管理提示词，全在能力包里。 | 三张代码纸卡。左：嵌套 Schema（`todos: array` → `items.required = [id, content, status]`），红线划出 `required`。中：`update()` 的四条校验与 `version++`，红框圈出 `inProgressCount > 1` 与 `MAX_TODOS`。右：入口装配 `agent.capability(todo);` 与 `setSystemPrompt(… + todo.promptFragments());`。页边注：`capability/todo/ = 工具 + 钩子 + /todos + 提示词`。 | `TodoCapability.java` 56–83、88–96、136–167 行；`TodoManager.java` 61–116 行；`Agent03.java` 43–51 行 |
| 6 | end | 一块白板，挂在循环边上。拔掉 capability/todo，它就连同提醒一起消失。下一站，04 子代理——把一整件事，交给另一个循环。 | 回到片名。终端打出运行命令 `mvn -pl hoppinzq-module-agent-03-todo exec:java -Dexec.mainClass=com.hoppinzq.agent.Agent03`；`capability/todo/` 目录被一只红笔从装配图上拿走，工具、钩子、/todos、提示词一起消失；末尾一行：下一站 04 子代理。 | `Agent03.java` 35–60 行；`TodoCapability.java` 14–34 行（可整体复制的特性包）；模块 04 标题 |

## Sources / facts

- 入口类只做装配：`Agent03.java` 35–60 行；基座 6 个工具 39–41 行；`agent.capability(todo)` 46–47 行；提示片段拼接 50–51 行。
- todo 工具与嵌套 Schema：`TodoCapability.java` 56–83 行；`todos` 数组，每项 `id` / `content` / `status`，`required` 三项。
- 三种状态：`pending` / `in_progress` / `completed`；渲染 `[ ]` / `[>]` / `[x]`，进行中追加 `<- activeForm`，末尾 `(done/total 已完成)`：`TodoManager.java` 131–156 行。
- 约束：最多 20 项、同时只能 1 个 `in_progress`、内容非空、状态合法：`TodoManager.java` 61–116 行；上限常量 `TodoConfig.MAX_TODOS = 20`。
- 版本追踪：每次成功更新 `version++`（`TodoManager.java` 114 行）；渲染前清空并写入校验后的列表（112–115 行）。
- 提醒钩子：`TodoCapability.hooks()` 返回 `beforeLlmCall`（88–96 行）；`maybeRemind` 比较版本，连续 `REMINDER_ROUNDS = 3` 个回合未更新时注入一条 `<reminder>` user 消息，然后计数归零（103–131 行）；`TodoConfig.REMINDER_ROUNDS = 3`。
- `/todos` 命令只在本地打印当前列表，不发给 LLM：`TodoCapability.java` 136–154 行。
- 能力自持：`TodoManager` 实例由 `TodoCapability` 持有（37–38 行），入口类不再有静态 `todoManager`；拔除 `capability/todo/` 并删掉注册行即可完全移除。
- 真实会话（2026-07-02，`20260702-133115-3ea9`，DeepSeek `deepseek-v4-flash`）：用户「帮我创建一个 Python 项目，包含 utils.py 和 tests 目录」；5 项清单，5 次 todo 更新：0/5 → 1/5 → 2/5 → 4/5 → 5/5；写入 `utils.py`（5862 字节）、`tests/__init__.py`（55 字节）、`tests/test_utils.py`（9698 字节）；pytest 第一次 `1 failed, 30 passed`，两次 `edit_file` 修复后 `31 passed`；13 条 usage、16 次工具调用、总 tokens 22,044（输入 13,421 + 输出 8,623）。
- 旧会话的工具输入没有落盘（`toolInputJson` 为空），所以画面只显示工具名与真实返回的清单文本，不伪造 JSON 参数。
- 旁白使用 Edge `zh-CN-YunxiNeural`，rate `-4%`；音频由 `tools/agent-03-todo/make_tts.py` 直接生成 MP3 与 `timings.js`（本机无 ffmpeg）。
- 音乐：复用 01 已批准的 J. S. Bach, Cello Suite No. 1 Prelude (BWV 1007), performed by Fopseh, CC0, Wikimedia Commons（`audio/bgm/part1.mp3`，160.56 s）；本片约 2 分 46 秒，`MUSIC_OFF` 在尾声第 8 s（约 157 s 处）淡出，赶在 160.56 s 音轨循环之前。

## 深入（新增）

| beat | 旁白 | 画面 | 来源 |
|---|---|---|---|
| deep | 三个细节：版本追踪；两条硬约束；提醒塞进工具结果。 | 三张细节卡：版本追踪 / 硬约束 / 提醒怎么进。 | TodoManager 61–116 行；TodoCapability 103–131 行 |
