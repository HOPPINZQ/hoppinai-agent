# Agent 01《一个工具，一个循环》— 视频生成提示词

来源：`app/dist/films/agent-01-baseloop/ch01/index.html`（分镜脚本）+ `audio/zh/timings.js`（旁白与卡点）。
全片 7 幕，约 3 分 07 秒，16:9。风格锚点：**纸面技术笔记**（横格纸 + 手绘墨线 + 红墨强调 + 真实终端打字）。

> 用法提示：多数文生视频工具单段上限 5–10s，建议按「镜头」拆条生成；画面里的中文代码/终端文字
> 尽量交给后期字幕层叠加（AI 视频工具容易写错汉字），生成时只描述版式与氛围。

---

## 0. 全局风格主提示词（每条分镜前拼接）

**中文：**
16:9 扁平二维动画，技术笔记美学：米白色横格纸背景、手绘墨线框图、橙红色墨迹强调、衬线中文注释与等宽代码混排。镜头几乎静止，只有极缓的推近与横移；元素以「墨水笔迹逐笔描出」的方式出现，终端文字逐行打出并带光标闪烁。纸张质感细腻，光线均匀柔和，像有人伏案做笔记的俯拍。无任何真实人物出现。

**English (for Veo / Sora / Runway):**
Flat 2D motion graphics, 16:9, "engineering notebook" aesthetic: cream ruled-paper background, hand-inked line diagrams, one orange-red accent ink color, serif Chinese annotations mixed with monospaced code. Nearly static camera with a very slow push-in; elements appear as if drawn stroke-by-stroke with an ink pen; terminal text types line by line with a blinking cursor. Soft even lighting, top-down desk-note mood, no people.

---

## 1. open · 片头钩子（~16s）

**画面提示词：**
横格纸正中，大字标题「一个工具，一个循环」以墨迹描出，下方细字副题淡入；纸面上方出现 01→25 的刻度尺，第 01 格亮起红墨。随后一台深色 cmd 终端窗口落幅，逐行打出真实会话：用户问「看看当前目录下有哪些文件」→ 红色一行 `bash({"command": "dir /b"})` → 灰色列出目录文件 → AI 回答。末尾盖下一枚红色「真实运行」印章。

**English:**
On ruled paper, a large ink-drawn Chinese title "一个工具，一个循环" writes itself in; a 01→25 tick ruler fades in above and the first tick glows red. A dark cmd terminal drops onto the sheet and types a real session line by line: a user request, a red tool-call line `bash({"command":"dir /b"})`, dim file-listing output, an AI reply. A red rubber-stamp "real run" thuds onto the corner.

**旁白（云希）：** 一个工具，一个循环。/（3s）没有编排框架，没有黑盒。/（7s）这是整个系列的第一个模块，也是后面二十四个模块共用的那台发动机。/（13s）先看清最小的那台机器。

---

## 2. loop · 四样东西，一个出口（~32s）

**画面提示词：**
纸面上依次描出方框流程图：左上「系统提示词」与「工具清单 tools[]」两框，虚线墨箭头汇入中央大框 LLM；下方「消息历史」与「执行 bash」两框由粗箭头连成三角回路，箭头旁标注小字 `messages / tool_calls / {"role":"tool"}`；一条红箭头从 LLM 指向右上「回答」框；最后 LLM 下方出现虚线红胶囊标签 `while (还要工具)`。整体像手绘白板图逐笔生长，节奏跟随旁白。

**English:**
An ink diagram grows stroke by stroke on paper: boxes "system prompt" and "tools[]" feed dashed arrows into a central LLM box; below, "message history" and "run bash" form a thick-arrow triangle loop labeled messages / tool_calls / role:tool; one red arrow escapes from LLM to an "answer" box at top right; finally a dashed red pill `while (还要工具)` pops under the loop. Whiteboard-sketch feel, pacing follows narration.

**旁白：** 拆开来看，一个智能体只有四样东西：系统提示词、消息历史、工具清单，和一个循环。/（9s）历史与工具一起发给模型；（13s）模型回来说，调用 bash；（16s）程序执行命令，把输出作为一条工具消息追加回历史；（22s）然后再发一次。（24s）出口只有一个：模型不再调用工具。（28s）没有这个出口，工具调用就只是一次会议。

---

## 3. deep · 三个容易忽略的细节（~30s）

**画面提示词：**
居中标题「三个容易忽略的细节」淡入；三张微倾斜、带胶带与纸纹的纸卡从左到右依次贴上纸面：卡1 标题「退出条件」，卡2「每次都打印」，卡3「截断告警」，每卡三行小字（代码字体 + 衬线混排）。末尾底部盖一行红字批注「循环是发动机，细节是仪表」。

**English:**
Title "三个容易忽略的细节" fades in; three slightly tilted paper cards with tape strips get pinned onto the sheet left to right, headers "exit condition / always print / truncation warn", three small monospace lines each. A red margin note "循环是发动机，细节是仪表" writes itself along the bottom.

**旁白：** 再往里看三个细节。/（3s）循环条件不数 content 块，只看 stop_reason 是不是 tool_use；（10s）模型输出空工具调用，也不会误判。（14s）每次响应都先 printText，纯文本回复不会被静默吞掉。（20s）命中 max_tokens 时 warnIfTruncated 会告警——截断的工具调用不完整，最容易被当成死循环。

---

## 4. run · 真实会话回放（~39s）

**画面提示词：**
一台放大的 cmd 终端窗口（标题栏「cmd — Agent01 · 2026-12-06」）占满画面，逐行打出八行真实对话：用户提问 → AI 思考句 → 红色工具行 `bash dir /b` → 灰色目录结果 → 第二条红色工具行 → 路径确认结果 → 文件统计 → AI 总结。右上角计数徽章从「工具调用 0」翻到 1 再翻到 2。随后终端上方落下一条红色括线，标注「动手的：这段循环」。最后顶部滑入一张小纸卡：`3 次调用 · 5,404 输入 · 435 输出 · 缓存命中 64%`。

**English:**
A large cmd terminal (title "cmd — Agent01 · 2026-12-06") fills the frame, typing eight real conversation lines: user ask, AI sentence, red tool-call line running dir, dim output list, a second red tool line, path confirmation, file counts, final AI answer. A badge top-right ticks 0→1→2 "tool calls". A red bracket line draws above the terminal, captioned "the loop is the hand". A small index card slides down with token stats: 3 calls / 5,404 in / 435 out / cache 64%.

**旁白：** 现在真跑一遍。/（2s）输入是，看看当前目录下有哪些文件。（7s）它先调用 bash，执行 dir。（11s）输出原样回到上下文；（14s）它又补了一条命令确认路径；（17s）这才开始回答。（19s）屏幕上出现两个文件、七个目录。（23s）两次工具调用，一次完整回答。（27s）模型没有碰过你的电脑——动手的，始终是这段循环。（32s）它先列目录，再确认路径，最后才总结——这就是循环在替你追问。

---

## 5. code · 循环本身（~36s）

**画面提示词：**
一张大纸卡展示 Java 装配代码（7 行等宽代码，最后一行 `agent.run();` 标红）；纸卡翻面切换为双重 while 循环核心代码（9 行），其中 `while (hasPendingToolCalls(...))` 被红笔逐笔划线强调，页边浮出手写注释「// 外层：等你的下一句」「// 内层：工具循环」。右侧纸面逐条浮出三行注记：`.sessions/<id>.json 每条消息落盘`、`JSON Schema 工具的说明书`、`OpenAI · Anthropic 同一份请求`，每行带细墨线。

**English:**
A big index card shows seven lines of Java wiring code, last line `agent.run();` highlighted red. The card flips to reveal the double-while loop (9 lines); a red pen underlines `while (hasPendingToolCalls(...))` stroke by stroke, with two handwritten margin notes in Chinese. Three annotation lines float in at the right: session persistence / JSON Schema / dual protocol — each under a thin ink rule.

**旁白：** 循环本身短得不像话。（3s）外层等你输入；（5s）内层一个 while，条件是模型还要调用工具；（9s）循环体只有三步：执行、追加、再问一次。（14s）它不再调用工具，就回到外层。（18s）其余代码都在伺候它：把消息写进 .sessions 以便下次恢复，把工具描述成 JSON Schema，把 OpenAI 和 Anthropic 两种协议翻译成同一份请求。（31s）模型负责想，循环负责做，会话负责记。

---

## 6. echo · 25 个模块，同一个循环（~26s）

**画面提示词：**
俯视纸面：25 张小卡片排成 5×5 蛇形网格，一张接一张错峰出现（01「基础循环」红框高亮，其余淡色），一条红色细线沿蛇形路径在卡片间描出贯穿全网的轨迹。随后网格整体压暗，底部浮起五个红色圆角胶囊：记忆 / 权限 / 子代理 / 上下文压缩 / 定时任务。顶部批注「同一个循环 · 内核逐字节一致」。

**English:**
Top-down on paper: 25 small numbered cards populate a 5×5 boustrophedon grid with staggered timing — card 01 outlined in red — while a thin red wire draws a continuous snake path through all cards. The grid dims; five red pill labels (memory / permission / subagent / compaction / cron) float up under it. A margin note on top reads "same loop, byte-identical kernel".

**旁白：** 从 01 到 25，这个循环没有重写——二十五个模块的内核逐字节一致。（7s）记忆、权限、子代理、上下文压缩、定时任务，都是挂在循环前后的能力，通过四个钩子插进来。（17s）有变化的是能力，不变的是循环。（21s）以后你每加一个功能，只问一句：它能不能挂成一个能力？

---

## 7. end · 尾声（~9s）

**画面提示词：**
回到片头版式：大字标题「一个工具，一个循环」再次描出，副题细字；下方一台窄终端打出运行命令 `mvn -pl hoppinzq-module-agent-01-baseloop exec:java -Dexec.mainClass=com.hoppinzq.agent.Agent01`；五个能力词从终端上方逐个字向上生长浮现；最后一行小字「下一站：02 工具调用 —— 让工具变多」淡入收尾。

**English:**
Return to the title layout: the big ink title re-draws itself; below, a narrow terminal types the Maven run command; five capability words sprout upward above it; a closing line "Next: 02 more tools" fades in.

**旁白：** 一个工具，一个循环，等于一个智能体。（5s）剩下的，都是往这个循环上长出来的。

---

## 附：BGM 与配音参数

- BGM：`app/dist/films/audio/bgm/part1.mp3`，音量 0.32，从片头音乐先行垫入
- 配音：Edge TTS `zh-CN-YunxiNeural`（云希），语速 −4%
- 完整逐句时间码见 `ch01/audio/zh/timings.js`
