# OpenFilm 输入提示词 — Agent 01《一个工具，一个循环》

直接整段粘贴给 OpenFilm（它以 HTML 分镜渲片，所以文案全部给原文，禁止改写）。

---

请制作一支中文技术讲解短片《一个工具，一个循环》，是 hoppinzq Java 智能体教程系列（01–25）的第一集：讲清最小智能体 = 一个 LLM 调用循环 + 一个 bash 工具。总时长约 3 分 08 秒，7 幕，16:9。

【全局风格】纸面技术笔记：米白横格纸背景（浅蓝格线），手绘墨线框图/箭头/下划线，只用一种强调色——橙红墨（约 #d9531e）；正文衬线中文，代码等宽字体。动效语言限定为：墨迹逐笔描出、纸卡带胶带滑入、终端逐行打字（光标闪烁）、红笔划线、印章落下。镜头固定或极缓推近，无运镜切换，无人物出镜。一条安静的背景音乐铺底（音量 0.32，片头先行），旁白为中文男声、语速约 −4%。

【硬性约束】所有标题、代码、终端文字必须是 HTML 真实文本层，逐字使用我给出的原文，不得改写、翻译或增减；不要出现 AI 生图式的乱码文字。

【幕表】按顺序制作 7 幕，每幕给出时长、旁白原文（按句卡点）与画面要点：

第 1 幕 open（16s）
旁白：一个工具，一个循环。／没有编排框架，没有黑盒。／这是整个系列的第一个模块，也是后面二十四个模块共用的那台发动机。／先看清最小的那台机器。
画面：横格纸中央墨迹描出大标题「一个工具，一个循环」，下浮副题「hoppinzq-module-agent-01-baseloop · Agent 01」；上方亮出一排 01→25 刻度尺，第 01 格为红色，配文「01 —————————————— 25 · 同一个循环」；随后落下一台深色 cmd 终端（标题「cmd — Agent01」），逐行打出四行：
你: 看看当前目录下有哪些文件
工具: bash({"command": "dir /b", "type": "cmd"})
结果: .sessions  pom.xml  README.md  src  target
AI: 我来查看当前目录下的文件。
末了盖一枚红印章「真实运行」。

第 2 幕 loop（32s）
旁白：拆开来看，一个智能体只有四样东西：系统提示词、消息历史、工具清单，和一个循环。／历史与工具一起发给模型；／模型回来说，调用 bash；／程序执行命令，把输出作为一条工具消息追加回历史；／然后再发一次。／出口只有一个：模型不再调用工具。／没有这个出口，工具调用就只是一次会议。
画面：墨线方框流程图逐笔生长——「系统提示词」「工具清单  tools[]」两框以虚线箭头汇入中央大框「LLM」（边标 system / tools）；下方「消息历史」与「执行 bash」与 LLM 构成三角回路（边标 messages / tool_calls / {"role": "tool"}，回灌那条为红色）；一条红箭头从 LLM 逃逸到右上「回答」框，旁注「不再调用工具」；最后 LLM 下方弹出虚线红胶囊「while (还要工具)」。

第 3 幕 deep（30s）
旁白：再往里看三个细节。／循环条件不数 content 块，只看 stop_reason 是不是 tool_use；／模型输出空工具调用，也不会误判。／每次响应都先 printText，纯文本回复不会被静默吞掉。／命中 max_tokens 时 warnIfTruncated 会告警——截断的工具调用不完整，最容易被当成死循环。
画面：居中标题「三个容易忽略的细节」；三张微倾斜、带胶带的纸卡依次贴上，每卡一个红字标题加三行小字：
卡1「退出条件」：stop_reason == tool_use ／不看自己累的 hasToolUse ／空工具调用也不误判
卡2「每次都打印」：printText 在 create 后 ／纯文本回复 ／不会被静默吞掉
卡3「截断告警」：finish_reason == length ／warnIfTruncated ／截断的 tool_call 易致死循环
底部红笔批注「循环是发动机，细节是仪表」。

第 4 幕 run（39s）
旁白：现在真跑一遍。／输入是，看看当前目录下有哪些文件。／它先调用 bash，执行 dir。／输出原样回到上下文；／它又补了一条命令确认路径；／这才开始回答。／屏幕上出现两个文件、七个目录。／两次工具调用，一次完整回答。／模型没有碰过你的电脑——动手的，始终是这段循环。／它先列目录，再确认路径，最后才总结——这就是循环在替你追问。
画面：放大版 cmd 终端（标题「cmd — Agent01 · 2026-12-06」）逐行打出八行真实会话：
你: 看看当前目录下有哪些文件
AI: 我来查看当前目录下的文件。
工具: bash({"command": "dir /b", "type": "cmd"})
结果: .sessions  pom.xml  README.md  src  target
工具: bash({"command": "cd & echo ---- & dir", "type": "cmd"})
结果: D:\myProject\...\hoppinzq-module-agent-01-baseloop
      2 个文件  13,610 字节      7 个目录
AI: 当前目录下有 2 个文件、7 个目录。
右上角计数徽章随红色工具行两次翻动「工具调用 0→1→2」；终端上方落一条红色括线注「动手的：这段循环」；顶部滑入小纸卡「3 次调用 · 5,404 输入 · 435 输出／缓存命中 3,456（64%）」，注「同一会话 /stats」。

第 5 幕 code（36s）
旁白：循环本身短得不像话。／外层等你输入；／内层一个 while，条件是模型还要调用工具；／循环体只有三步：执行、追加、再问一次。／它不再调用工具，就回到外层。／其余代码都在伺候它：把消息写进 .sessions 以便下次恢复，把工具描述成 JSON Schema，把 OpenAI 和 Anthropic 两种协议翻译成同一份请求。／模型负责想，循环负责做，会话负责记。
画面：大纸卡展示 Java 装配代码（末行标红）：
LlmProvider provider = LlmProviders.create();
List<ToolDefinition> tools = new ArrayList<>();
tools.add(BashDefinition);

ZQAgent agent = new ZQAgent(provider, MODEL, tools);
agent.setSessionManager(SessionManager.bootstrap(args));
agent.run();
卡头注「入口类 Agent01：只负责装配」；纸卡翻面为双重循环（内层 while 一行标红并被红笔逐笔划线）：
while (true) {
    messageParams.add(LlmMessage.user(input));

    while (hasPendingToolCalls(response)) {
        List<LlmMessage> toolResults = executeToolCalls(message);
        messageParams.addAll(toolResults);
        response = chatMessage(messageParams);
    }
}
两条页边注「// 外层：等你的下一句」「// 内层：工具循环」，划线旁注「循环条件：模型还要工具」；右侧纸面依次浮出三行注记：「.sessions/<id>.json 每条消息落盘 · 重启恢复」「JSON Schema 工具的说明书」「OpenAI · Anthropic 同一份请求」。

第 6 幕 echo（26s）
旁白：从 01 到 25，这个循环没有重写——二十五个模块的内核逐字节一致。／记忆、权限、子代理、上下文压缩、定时任务，都是挂在循环前后的能力，通过四个钩子插进来。／有变化的是能力，不变的是循环。／以后你每加一个功能，只问一句：它能不能挂成一个能力？
画面：25 张编号卡片排成 5×5 蛇形网格错峰出现（01「基础循环」红框高亮，其余淡色），名称依次为：基础循环、工具调用、待办、子代理、技能、压缩、任务、后台、权限、钩子、记忆、错误恢复、MCP、ReAct、系统提示、定时、团队、协议、自主、工作树、综合、多模态、沙箱、工作台、目标循环；一条红色细线沿蛇形轨迹在卡片间描出贯穿全网的通路；顶部批注「同一个循环 · 内核逐字节一致」；随后网格压暗，底部浮起五个红色圆角胶囊：记忆／权限／子代理／上下文压缩／定时任务。

第 7 幕 end（9s）
旁白：一个工具，一个循环，等于一个智能体。／剩下的，都是往这个循环上长出来的。
画面：回到片头版式，大标题再次描出，副题「Agent 01 · hoppinzq-module-agent-01-baseloop · MIT」；下方窄终端（标题 bash）打出两行：
$ mvn -pl hoppinzq-module-agent-01-baseloop exec:java \
    -Dexec.mainClass=com.hoppinzq.agent.Agent01
五个词「记忆 权限 子代理 压缩 定时」自终端上方逐个字向上生长；收尾淡入一行小字「下一站：02 工具调用 —— 让工具变多」。
