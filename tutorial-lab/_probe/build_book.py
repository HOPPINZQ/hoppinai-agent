# -*- coding: utf-8 -*-
"""Build agent-01-baseloop.book.json from real source slices (no hand transcription)."""
import json
from pathlib import Path

REPO = Path(r"D:/myProject/github/hoppinai-agent/hoppinzq-module-agent-01-baseloop")
OUT = Path(r"D:/myProject/github/hoppinai-agent/tutorial-lab/agent-01-baseloop-tutorial/app/src/data/imported-books/agent-01-baseloop.book.json")

MAIN = "src/main/java/com/hoppinzq/agent/"


def slice_code(rel, start, end):
    lines = (REPO / rel).read_text(encoding="utf-8").split("\n")
    return "\n".join(lines[start - 1:end])


def loc(rel):
    return len((REPO / rel).read_text(encoding="utf-8").splitlines())


def wt(title, rel, language, start, end, summary, anns):
    return {
        "type": "code_walkthrough",
        "title": title,
        "filePath": rel,
        "language": language,
        "startLine": start,
        "summary": summary,
        "code": slice_code(rel, start, end),
        "annotations": [
            {
                "id": aid,
                "marker": marker,
                "lineStart": a,
                "lineEnd": b,
                "symbolName": sym,
                "title": t,
                "explanation": exp,
            }
            for (aid, marker, a, b, sym, t, exp) in anns
        ],
    }


def file_node(rel, role, symbols, summary, linked=None, deps=None, snippet=None):
    name = rel.rsplit("/", 1)[-1]
    node = {
        "id": "f-" + rel.replace("/", "-").replace(".", "-"),
        "name": name,
        "path": rel,
        "kind": "file",
        "role": role,
        "language": "java",
        "linesOfCode": loc(rel),
        "exportedSymbols": symbols,
        "summary": summary,
    }
    if deps:
        node["dependencies"] = deps
    if snippet:
        node["snippet"] = snippet
    if linked:
        node["linkedArticleId"] = linked
    return node


def dir_node(rel, children):
    return {
        "id": "d-" + rel.replace("/", "-"),
        "name": rel.rsplit("/", 1)[-1],
        "path": rel,
        "kind": "directory",
        "children": children,
    }


# ---------------------------------------------------------------- articles

loop_code = wt(
    "内层循环的二十九行",
    MAIN + "base/ZQAgent.java", "java", 139, 167,
    "工具循环的完整退出路径：判断是否还要工具、执行并回灌结果、再请求模型，任何一步失败都退回外层。",
    [
        ("ann-loop-cond", "①", 139, 139, "hasPendingToolCalls",
         "循环条件只看还有没有工具调用",
         "finish_reason 是主判据，toolCalls 非空是兜底。个别 OpenAI 兼容端点返回工具调用却仍报 stop，只认 finish_reason 会让循环提前退出。"),
        ("ann-empty", "②", 140, 144, "executeToolCalls",
         "空结果必须立刻跳出",
         "工具名写错或参数完全无法执行时，这一轮没有任何 role=tool 消息可回灌；继续请求只会让模型重复同一个无效调用，所以这里用 break 而不是 continue。"),
        ("ann-persist", "③", 145, 148, "onToolMessagesAppended",
         "回灌与落盘是同一步",
         "工具结果先追加进 messageParams，再交给会话管理器合并落盘。少了后一步，重启恢复时会看到 assistant 的工具调用却找不到对应结果，Anthropic 协议会直接拒答。"),
        ("ann-retry", "④", 150, 155, "chatMessage",
         "模型调用失败就退回外层",
         "循环内的异常不重试，直接 break 回外层等用户下一句；重试留给 provider 的 HTTP 层，避免在同一条无效上下文上反复烧 token。"),
        ("ann-append", "⑤", 161, 163, "appendMessage",
         "先落盘 assistant，再记账再打印",
         "appendMessage 同步写会话，recordUsageIfNeeded 才能把 usage 的 callIndex 对上刚写入的 assistant 序号；顺序反了，账本里的第几次调用会对错消息。"),
    ],
)

chat_code = wt(
    "一次请求的组装",
    MAIN + "base/ZQAgent.java", "java", 373, 390,
    "把中立上下文交给能力钩子、拼上环境提示，再调用 provider；协议差异全部止步于这一行 complete。",
    [
        ("ann-before", "①", 375, 375, "dispatchBeforeLlmCall",
         "每次请求前先让能力动上下文",
         "压缩、裁剪类能力返回新列表时，这里把 messageParams 整体替换并同步落盘；模型看到的和历史文件里存的是同一份，重启才不会回灌未压缩的旧上下文。"),
        ("ann-env", "②", 376, 378, "ENVIRONMENT_PROMPT",
         "系统提示词后面强制追加环境说明",
         "调用方给的角色提示再完整，也不能省掉工作目录与 shell 类型；Windows 上缺这句，模型会输出 ls、rm 这类 Unix 命令。"),
        ("ann-provider", "③", 379, 387, "provider.complete",
         "协议差异止步于 provider",
         "内核只拼中立请求：模型名、系统提示、消息、工具、maxTokens；OpenAI 与 Anthropic 的字段差异、工具 schema 转换都在实现类里，循环本身不认识任何一个协议。"),
        ("ann-after", "④", 388, 388, "dispatchAfterLlmResponse",
         "响应回调放在消息入库之前",
         "afterLlmResponse 拿得到 finishReason 与 usage，但此时 assistant 还没 append；统计类能力只能旁路记录，不能改写本轮上下文。"),
    ],
)

tooldef_code = wt(
    "bash 工具的定义",
    MAIN + "tool/ToolDefinition.java", "java", 31, 44,
    "一个静态工具定义把名称、描述、JSON Schema、参数类型和执行函数固定在一起，模型只看到前三项。",
    [
        ("ann-static", "①", 31, 31, "BashDefinition",
         "工具是静态单例，不是每次新建",
         "全进程一份定义，构造时就完成 schema 与执行函数的绑定；main 里只把它加进列表，重复注册会被 ZQAgent.capability 的同名检查跳过。"),
        ("ann-os", "②", 33, 34, "System.getProperty",
         "描述里写死操作系统，减少无效命令",
         "工具描述直接拼进每次请求；告诉模型当前是 Windows 还是 Unix，比在提示词里反复强调更靠近工具本身，模型选错 shell 的概率更低。"),
        ("ann-required", "③", 40, 40, "List.of",
         "type 被标成必填，但执行端允许省略",
         "required 里同时列了 command 和 type，描述却写 type 可选；模型按 schema 会倾向传 type，省略时 executeBash 走系统默认分支，行为仍可用，但这处契约不一致会误导新接入的模型。"),
        ("ann-input", "④", 42, 42, "BashInput.class",
         "参数类型只服务于反序列化",
         "BashInput 是 Jackson 的落点，command 与 type 两个字段对应 schema；它不承担校验，空 command 在 executeBash 里才被拒绝。"),
    ],
)

tools_code = wt(
    "执行端的三道保险",
    MAIN + "tool/Tools.java", "java", 112, 141,
    "超时看门狗与输出上限一起保证一条失控命令既不会挂死 Agent，也不会把上下文撑爆。",
    [
        ("ann-watchdog", "①", 114, 125, "watchdog",
         "看门狗先杀进程，再让读取自然结束",
         "python 无参、交互式 REPL 这类命令不写输出，阻塞在 read 上时后面的超时等待永远执行不到；先 destroyForcibly 关管道，read 收到 EOF 才能走到超时判断。"),
        ("ann-timeout", "②", 116, 116, "BASH_TIMEOUT_SECONDS",
         "120 秒是硬超时，不区分命令",
         "常驻 server、下载大文件都会在这个阈值被强杀；需要更长的任务应拆成后台进程，而不是调大这个常量，否则整个 Agent 会被一条命令挂住。"),
        ("ann-truncate", "③", 130, 141, "BASH_MAX_OUTPUT_CHARS",
         "超长输出只排空不再拼接",
         "管道必须读到 EOF，子进程才不会因缓冲区写满而卡死；超过 50000 字符后继续读但丢弃，最后只追加一句截断提示，避免一次 ls -R 撑爆上下文。"),
    ],
)

session_code = wt(
    "回放与落盘",
    MAIN + "session/SessionManager.java", "java", 162, 187,
    "启动时把会话文件展开成模型消息，运行中把每条 assistant 消息连同 callIndex 写回文件。",
    [
        ("ann-thinking", "①", 166, 170, "restoreThinking",
         "最后一条 assistant 要回填 thinking",
         "Anthropic 扩展思考开启后，工具循环的请求必须带上一轮 thinking 块及签名，否则 400；只给最后一条回填，是因为更早的 thinking 对当前调用没有协议要求，全部回放只会白占 token。"),
        ("ann-onappend", "②", 179, 187, "onMessageAppended",
         "写消息与写 usage 共用同一个序号",
         "assistant 落盘时 callIndex 取已有 assistant 数加一，recordUsage 随后也按当前 assistant 数记账；两处都依赖 appendMessage 先执行，顺序一变账本就会错位。"),
        ("ann-persist-each", "③", 186, 186, "persist",
         "每条消息立刻落盘，换的是吞吐",
         "每追加一条就整份 JSON 重写，进程被 Ctrl+C 杀掉也不丢已发生的对话；代价是长会话里写放大明显，05 之后的模块才用别的存储形态替掉它。"),
    ],
)

hook_code = wt(
    "四个挂载点",
    MAIN + "capability/AgentHook.java", "java", 30, 50,
    "能力能介入循环的全部位置：模型调用前、响应后、工具调用前、工具调用后，默认实现全部放行。",
    [
        ("ann-hook-before", "①", 30, 32, "beforeLlmCall",
         "返回同一个列表就是不修改",
         "内核只在引用变化时替换上下文；能力若原地改列表并返回同一引用，ZQAgent.dispatchBeforeLlmCall 不会触发 replaceMessages，模型看到了压缩结果但会话文件仍存旧历史。"),
        ("ann-hook-tool", "②", 38, 45, "beforeToolCall",
         "非 null 就是拦截，返回值直接当工具结果",
         "权限能力不需要抛异常，只要返回一段拒绝文案；模型看到的是普通的 tool 消息，下一轮会换一种做法，而不是整条循环崩掉。"),
        ("ann-hook-after", "③", 48, 50, "afterToolCall",
         "被拦截的调用也会走到这里",
         "回调拿到的 result 是实际回灌给模型的文本，所以审计能力既能看到真正执行的结果，也能看到拒绝文案，不会漏掉被挡下的动作。"),
    ],
)

agent01_code = wt(
    "六行装配",
    MAIN + "Agent01.java", "java", 28, 39,
    "入口类只做四件事：建 provider、装工具、建 agent、接会话；循环逻辑一行都不在这里。",
    [
        ("ann-create", "①", 29, 31, "LlmProviders.create",
         "装配只做四件事",
         "建 provider、装工具、建 agent、接会话；入口类不继承 ZQAgent，循环逻辑一行都不在这，换模块时只改工具与能力列表。"),
        ("ann-session-order", "②", 37, 37, "SessionManager.bootstrap",
         "会话在 run 之前就绪",
         "bootstrap 先决定恢复还是新开，run 启动时才能把历史灌进 messageParams；顺序反了，第一轮请求就看不到旧对话。"),
        ("ann-run", "③", 38, 38, "agent.run",
         "run 之后不再返回",
         "run 是交互式死循环，直到 /exit 或输入流结束；程序化场景要用 runTask，它带 SUBTASK_MAX_ITERATIONS=30 的硬闸。"),
    ],
)

# ---------------------------------------------------------------- book

book = {
    "schemaVersion": "1.0.0",
    "id": "agent-01-baseloop",
    "slug": "agent-01-baseloop",
    "title": "一个工具，一个循环",
    "subtitle": "26 个 Java 文件、3,488 行、一个 bash 工具——二十五个模块共用的最小内核",
    "repoName": "hoppinzq-module-agent-01-baseloop",
    "languageStack": ["Java 17", "OpenAI/Anthropic 双协议", "Maven 3.9"],
    "license": "MIT",
    "updatedAt": "2026-12-08",
    "summary": "模块 01 用 26 个 Java 文件立起整条链路的原点：一个 bash 工具、一条内层 while、一份可恢复的会话。书卷从工具循环拆到 bash 执行，再回答这个循环够用到哪里。",
    "quickMetrics": {
        "filesAnalyzed": 26,
        "coreModules": 5,
        "readingTimeMinutes": 21,
        "entryPoints": [MAIN + "Agent01.java"],
    },
    "chapters": [
        {
            "id": "ch-loop",
            "title": "循环本身",
            "description": "先看一圈工具调用怎么走完，再看唯一那件工具的执行边界",
            "order": 1,
            "articles": [
                {
                    "id": "loop-core",
                    "slug": "loop-core",
                    "chapterTitle": "循环本身",
                    "title": "一个工具，一个循环",
                    "subtitle": "内层 while 只看模型还要不要工具，循环体只有执行、追加、再问三件事",
                    "readingMinutes": 6,
                    "viewsLabel": "核心导读",
                    "scopeLabel": "适用: Agent 入门",
                    "updatedAt": "2026-12-08",
                    "hasBotanicalBanner": True,
                    "leadSummary": "模型说调用 bash，程序执行，把输出塞回历史，再问一次；出口只有一个。",
                    "nextArticleId": "bash-tool",
                    "sections": [
                        {
                            "id": "sec-loop-film",
                            "title": "先看一遍真实运行",
                            "level": 2,
                            "blocks": [
                                {
                                    "type": "film_embed",
                                    "title": "一个工具，一个循环",
                                    "src": "films/agent-01-baseloop/ch01/index.html",
                                    "beats": [],
                                },
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "2026-12-06 的真实会话里，用户只说了一句「看看当前目录下有哪些文件」，模型先调 bash 执行 dir /b，拿到 7 个目录与 2 个文件；它没有立刻总结，又补了一条确认路径的命令，才回答。",
                                        "两次工具调用、一次回答，3 次 LLM 请求，输入 5,404 token、输出 435 token，缓存命中 3,456（64.0%）。数字来自 papermorph/tools/agent-01-baseloop/run-module.log 末尾的 /stats。",
                                    ],
                                },
                                {
                                    "type": "callout",
                                    "variant": "insight",
                                    "title": "循环替模型追问，模型只负责决定下一步",
                                    "body": "模型看不到终端，只看到 executeToolCalls 回灌的上一轮输出。补第二条命令不是写死的流程，而是循环把每次结果原样送回后模型自己的选择。",
                                },
                            ],
                        },
                        {
                            "id": "sec-loop-contract",
                            "title": "四个对象撑起一圈循环",
                            "level": 2,
                            "blocks": [
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "ZQAgent 的字段只有几样：systemPrompt、messageParams、tools、provider 与可选的 sessionManager。循环不改这些对象的形状，只负责按顺序把它们交给模型。",
                                        "LlmMessage 把三种角色压成同一个类型：user 带文本，assistant 带文本与 toolCalls，tool 带 toolCallId 与结果文本。LlmResponse.FinishReason 只有 STOP、LENGTH、TOOL_CALLS 三个值，循环只认最后一个。",
                                        "ToolDefinition 管工具的说明书，LlmProvider 管协议翻译。要加第二件工具，不需要改循环：往 tools 列表里再加一个定义，下一轮请求就会带上它。",
                                    ],
                                },
                                {
                                    "type": "comparison_table",
                                    "title": "循环内外的职责划分",
                                    "headers": ["对象", "循环里用它做什么", "循环不碰的部分"],
                                    "rows": [
                                        ["messageParams", "每次请求原样带上，工具结果追加在这里", "持久化由 SessionManager 决定"],
                                        ["ToolDefinition", "作为 tools 列表发给模型，按 name 匹配执行", "JSON Schema 的协议转换在 Provider"],
                                        ["LlmResponse", "读 finishReason 决定是否继续", "usage 记账由 SessionManager 负责"],
                                        ["LlmProvider", "只调用 complete(request)", "重试、超时、流式都在实现类内部"],
                                    ],
                                },
                            ],
                        },
                        {
                            "id": "sec-loop-flow",
                            "title": "一次调用走完一圈",
                            "level": 2,
                            "blocks": [
                                {
                                    "type": "call_flow",
                                    "title": "一句输入到一次回答",
                                    "trigger": "用户在终端输入「看看当前目录下有哪些文件」",
                                    "steps": [
                                        {
                                            "stepNumber": 1,
                                            "title": "读取输入并追加为 user 消息",
                                            "filePath": MAIN + "base/ZQAgent.java",
                                            "functionName": "scanner.nextLine",
                                            "inputSummary": "输入流第 1 行：看看当前目录下有哪些文件",
                                            "outputSummary": "messageParams 末尾新增 role=user 消息",
                                            "description": "空输入直接丢弃；以斜杠开头的命令交给 AgentCommandHandler，不会发给模型。",
                                        },
                                        {
                                            "stepNumber": 2,
                                            "title": "组装请求发给模型",
                                            "filePath": MAIN + "base/ZQAgent.java",
                                            "functionName": "chatMessage",
                                            "inputSummary": "messageParams 1 条 + tools=[bash] + systemPrompt",
                                            "outputSummary": "LlmResponse{finishReason=TOOL_CALLS, toolCalls=[bash]}",
                                            "description": "provider 把中立请求翻译成当前协议的字段，模型回一个工具调用而不是文本。",
                                        },
                                        {
                                            "stepNumber": 3,
                                            "title": "执行工具调用",
                                            "filePath": MAIN + "base/ZQAgent.java",
                                            "functionName": "executeToolCalls",
                                            "inputSummary": "ToolCall{id=call_1, name=bash, argumentsJson={\"command\":\"dir /b\"}}",
                                            "outputSummary": "role=tool 消息，text=7 个目录与 2 个文件的列表",
                                            "description": "按 name 在 tools 列表里找到定义，解析 JSON 入参，调用 Tools.executeBash。",
                                        },
                                        {
                                            "stepNumber": 4,
                                            "title": "结果回灌后再请求一次",
                                            "filePath": MAIN + "base/ZQAgent.java",
                                            "functionName": "chatMessage",
                                            "inputSummary": "messageParams 含 user + assistant + tool 共 3 条",
                                            "outputSummary": "LlmResponse{finishReason=STOP, toolCalls=[]}",
                                            "description": "模型看到目录列表后决定再确认路径，于是这一轮仍是工具调用；第二次回灌后它才给出文本回答。",
                                        },
                                        {
                                            "stepNumber": 5,
                                            "title": "退出内层循环",
                                            "filePath": MAIN + "base/ZQAgent.java",
                                            "functionName": "hasPendingToolCalls",
                                            "inputSummary": "finishReason=STOP 且 toolCalls 为空",
                                            "outputSummary": "控制权回到外层 while (true)，等待下一句输入",
                                            "description": "退出不是额外的一次判断，而是 while 条件为 false 后自然离开；外层继续阻塞在 scanner。",
                                        },
                                    ],
                                },
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "第 2 步与第 4 步是同一个 chatMessage，区别只在上下文的最后几条：前一次以 user 结尾，后一次以 tool 结尾。模型靠这个位置判断上一轮动作有没有结果。",
                                        "第 5 步不是额外的判断函数，而是 hasPendingToolCalls 返回 false 后自然离开 while；外层 while (true) 继续等下一句输入。",
                                    ],
                                },
                            ],
                        },
                        {
                            "id": "sec-loop-code",
                            "title": "内层循环的二十九行",
                            "level": 2,
                            "blocks": [
                                loop_code,
                                {
                                    "type": "callout",
                                    "variant": "warning",
                                    "title": "空工具结果必须 break，不能 continue",
                                    "body": "工具名拼错时 executeToolCalls 会返回空列表；如果继续请求，模型看到上下文没变，会重复同一个无效调用，直到撞上 max_tokens 或被人工打断。",
                                },
                            ],
                        },
                        {
                            "id": "sec-loop-boundary",
                            "title": "边界：三种停下来的方式",
                            "level": 3,
                            "blocks": [
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "正常退出只有一种：finishReason 是 STOP，且 toolCalls 为空。此时内层 while 结束，warnIfTruncated 检查有没有被 MAX_TOKENS=12500 截断。",
                                        "异常退出有三种：工具执行抛异常会被包成一条文本错误回灌；chatMessage 抛异常直接 break 回外层；工具列表为空直接 break。三种都不会让进程崩溃，但都要求模型下一轮自己纠正。",
                                        "真正会让循环停不下来的是截断：finish_reason=length 时工具调用 JSON 可能只写了一半，模型下一轮仍想补全。warnIfTruncated 只打印警告，不自动重试，这是模块 12 才补的错误恢复。",
                                    ],
                                },
                                {
                                    "type": "callout",
                                    "variant": "warning",
                                    "title": "截断告警只提示，不修复",
                                    "body": "看到 [警告] 本轮回复被 max_tokens=12500 截断 时，先调大 MAX_TOKENS 或拆小任务；循环本身没有重试逻辑。",
                                },
                            ],
                        },
                    ],
                    "relatedFiles": [
                        {"path": MAIN + "base/ZQAgent.java", "role": "内层工具循环与请求组装"},
                        {"path": MAIN + "client/LlmMessage.java", "role": "三种角色的中立消息"},
                        {"path": MAIN + "client/LlmResponse.java", "role": "三种 FinishReason"},
                        {"path": MAIN + "Agent01.java", "role": "模块入口与装配"},
                    ],
                },
                {
                    "id": "bash-tool",
                    "slug": "bash-tool",
                    "chapterTitle": "循环本身",
                    "title": "唯一的一件工具",
                    "subtitle": "ToolDefinition 把名称、说明、JSON Schema 和执行函数钉在一起",
                    "readingMinutes": 5,
                    "viewsLabel": "工具拆解",
                    "scopeLabel": "适用: 工具集成",
                    "updatedAt": "2026-12-08",
                    "leadSummary": "一个工具就够跑通循环；真正决定上限的是工具描述与执行边界。",
                    "prevArticleId": "loop-core",
                    "nextArticleId": "session-protocol",
                    "sections": [
                        {
                            "id": "sec-tool-contract",
                            "title": "工具定义是一份协议",
                            "level": 2,
                            "blocks": [
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "ToolDefinition 把五样东西绑在一起：name、description、inputSchema、参数 Class、执行函数。模型只看到前三样，程序只用后两样，中间靠 name 对齐。",
                                        "模块 01 的 BashDefinition 是静态字段，构造时就把 BashInput.class 与 Tools::executeBash 固定下来。Agent01.main 只做一次 tools.add(BashDefinition)，没有第二件工具。",
                                    ],
                                },
                                {
                                    "type": "callout",
                                    "variant": "insight",
                                    "title": "工具描述会进入每一次请求",
                                    "body": "description 与 inputSchema 不是文档，是每轮都要发给模型的输入。写长一句，25 轮工具循环就多付 25 次 token。",
                                },
                            ],
                        },
                        {
                            "id": "sec-tool-schema",
                            "title": "Schema 里的两个参数",
                            "level": 2,
                            "blocks": [
                                tooldef_code,
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "schema 的 properties 里，command 是真正必填的字符串；type 只在需要切换 cmd、powershell 或 bash 时出现。执行端 executeBash 对 type 为空有完整的默认分支，按 os.name 选 cmd 或 bash。",
                                        "第 40 行的 required 却把 type 也列了进去，和描述里的「可选」不一致。模型通常照 required 传值，所以这个偏差没有炸；但新接一个模型时，它可能因为 schema 要求而传一个当前系统不支持的 type，直接拿到「不支持的命令类型」错误。",
                                    ],
                                },
                                {
                                    "type": "callout",
                                    "variant": "warning",
                                    "title": "改 schema 时先改 required",
                                    "body": "把 type 标成可选只需改第 40 行：从 List.of(\"command\", \"type\") 删掉第二项；反过来，如果执行端删掉默认分支，required 必须同步补上，否则省略 type 会让 switch 落到空值分支。",
                                },
                            ],
                        },
                        {
                            "id": "sec-tool-exec",
                            "title": "执行端的三道保险",
                            "level": 2,
                            "blocks": [
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "executeBash 先跑黑名单：DANGEROUS_COMMANDS 里有 rm -rf /、shutdown、rd /s /q c: 等 14 条，统一转小写后做包含匹配，命中就返回 Error: Dangerous command blocked，子进程根本不启动。",
                                        "第二个保险是看门狗：BASH_TIMEOUT_SECONDS=120，到点 destroyForcibly 杀子进程。第三个是输出上限：BASH_MAX_OUTPUT_CHARS=50_000，超出后继续排空管道但不再拼接。",
                                    ],
                                },
                                tools_code,
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "编码也按类型分：type=bash 或非 Windows 默认走 UTF-8，Windows 的 cmd 与 powershell 走 GBK。选错编码不会让命令失败，但中文输出会变成乱码进上下文，模型可能据此做出错误判断。",
                                    ],
                                },
                            ],
                        },
                        {
                            "id": "sec-tool-extend",
                            "title": "再加一件工具要动哪三处",
                            "level": 3,
                            "blocks": [
                                {
                                    "type": "file_responsibility_list",
                                    "title": "新增工具的三处改动",
                                    "items": [
                                        {"path": MAIN + "tool/ToolDefinition.java", "symbol": "BashDefinition", "role": "定义模板", "keyDetail": "照着静态字段写新 name、description、schema 与执行函数；type 字段决定走 Function 还是 TypedToolInvoker。"},
                                        {"path": MAIN + "tool/Tools.java", "symbol": "executeBash", "role": "执行实现", "keyDetail": "新工具的方法可以放在同一个类，也可以另建类；只要签名能被方法引用接上。"},
                                        {"path": MAIN + "Agent01.java", "symbol": "main", "role": "装配点", "keyDetail": "在 tools.add(BashDefinition) 旁边加一行；ZQAgent.capability 的同名检查只对能力工具生效，入口类这里不会去重。"},
                                    ],
                                },
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "模块 02 就是这样把文件读写与 ripgrep 搜索加进来的：工具从 1 件变成 6 件，循环一行没改。真正变的是系统提示词要解释新工具，以及模型的选择空间变大后更容易走错路。",
                                        "加工具不会自动带来权限控制。beforeToolCall 钩子要到模块 09 才接上；在那之前，BashDefinition 的黑名单是唯一防线。",
                                    ],
                                },
                            ],
                        },
                        {
                            "id": "sec-tool-verify",
                            "title": "怎么确认它真的执行了",
                            "level": 3,
                            "blocks": [
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "跑 mvn test -pl hoppinzq-module-agent-01-baseloop，KernelSmokeTest 会注册两条工具调用并通过 FakeLlmProvider 走完循环；当前结果是 Tests run: 2, Failures: 0, Errors: 0, Skipped: 0。",
                                        "真实运行时看两行输出：工具: bash({\"command\": \"dir /b\", \"type\": \"cmd\"}) 与 结果: ...。如果只有工具行没有结果行，说明 executeBash 抛了异常，错误文本已经作为工具结果回灌，下一轮模型会看到。",
                                    ],
                                },
                            ],
                        },
                    ],
                    "relatedFiles": [
                        {"path": MAIN + "tool/ToolDefinition.java", "role": "工具定义与 schema 构造"},
                        {"path": MAIN + "tool/Tools.java", "role": "bash 执行与三道保险"},
                        {"path": MAIN + "tool/schema/BashInput.java", "role": "bash 参数反序列化目标"},
                        {"path": MAIN + "constant/AIConstants.java", "role": "模型、超时与路径常量"},
                    ],
                },
            ],
        },
        {
            "id": "ch-beyond",
            "title": "循环之外",
            "description": "会话与协议负责让循环记得住、换得动；最后一篇回答这个循环够用到哪里",
            "order": 2,
            "articles": [
                {
                    "id": "session-protocol",
                    "slug": "session-protocol",
                    "chapterTitle": "循环之外",
                    "title": "循环之外的记忆与翻译",
                    "subtitle": "SessionManager 把每条消息落盘，LlmProviders 把两种协议压成同一份请求",
                    "readingMinutes": 5,
                    "viewsLabel": "运行时拆解",
                    "scopeLabel": "适用: 持久化与协议",
                    "updatedAt": "2026-12-08",
                    "leadSummary": "循环本身不理解持久化，也不认识 OpenAI 与 Anthropic；这两件事都在它外面。",
                    "prevArticleId": "bash-tool",
                    "nextArticleId": "limits",
                    "sections": [
                        {
                            "id": "sec-session-persist",
                            "title": "每条消息都落盘",
                            "level": 2,
                            "blocks": [
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "ZQAgent.appendMessage 是所有消息追加的唯一入口：先写 messageParams，再调用 sessionManager.onMessageAppended。如果绕过它直接改列表，模型这一轮能看到，重启后却恢复不出来。",
                                        "工具结果走的是另一条路：executeToolCalls 返回的 N 条 role=tool 由 onToolMessagesAppended 合并成一条 SessionMessage，保持旧版会话文件的格式。",
                                    ],
                                },
                                session_code,
                                {
                                    "type": "callout",
                                    "variant": "warning",
                                    "title": "工具结果不走 appendMessage",
                                    "body": "N 条 tool 消息合并落盘是为了兼容旧格式；如果改成逐条 append，回放时 toolCallId 的顺序会和 usage 的 callIndex 对不上。",
                                },
                            ],
                        },
                        {
                            "id": "sec-session-boot",
                            "title": "启动时的两条路",
                            "level": 2,
                            "blocks": [
                                {
                                    "type": "call_flow",
                                    "title": "从启动到历史回灌",
                                    "trigger": "在仓库根执行 Agent01，不带 sessionId",
                                    "steps": [
                                        {
                                            "stepNumber": 1,
                                            "title": "选择恢复或新开",
                                            "filePath": MAIN + "session/SessionManager.java",
                                            "functionName": "bootstrap",
                                            "inputSummary": "args=[]，.sessions 下有 2 个历史 id",
                                            "outputSummary": "Scanner 读到回车，sessionId=20261208-221500-abcd",
                                            "description": "有命令行参数就直接 resume；没有就列出历史会话，让用户输入序号或直接回车。",
                                        },
                                        {
                                            "stepNumber": 2,
                                            "title": "回放历史消息",
                                            "filePath": MAIN + "session/SessionManager.java",
                                            "functionName": "populate",
                                            "inputSummary": "sessionData.messages 共 4 条 SessionMessage",
                                            "outputSummary": "messageParams 展开为 6 条 LlmMessage",
                                            "description": "一条 user+tool_result 的 SessionMessage 会展开成多条 role=tool；最后一条 assistant 还会回填 thinking 块。",
                                        },
                                        {
                                            "stepNumber": 3,
                                            "title": "新消息追加并落盘",
                                            "filePath": MAIN + "session/SessionManager.java",
                                            "functionName": "onMessageAppended",
                                            "inputSummary": "LlmMessage{role=user, text=看看当前目录下有哪些文件}",
                                            "outputSummary": "SessionMessage 追加并写回 .sessions/20261208-221500-abcd.json",
                                            "description": "落盘发生在每次追加之后，不等会话结束；进程被杀掉时已发生的对话仍在文件里。",
                                        },
                                        {
                                            "stepNumber": 4,
                                            "title": "记录 token 账本",
                                            "filePath": MAIN + "session/SessionManager.java",
                                            "functionName": "recordUsage",
                                            "inputSummary": "TokenUsage{input=5404, output=435, cacheRead=3456}",
                                            "outputSummary": "usage[callIndex=3] 写入同一个会话文件",
                                            "description": "callIndex 取当前 assistant 消息数，与刚落盘的第 3 条 assistant 对齐。",
                                        },
                                    ],
                                },
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "bootstrap(args) 先看命令行：有 sessionId 就 resume，没有就列出 .sessions 目录让用户选。选中的会话不是马上读进模型，而是等 run 启动时调用 populate 展开。",
                                        "恢复失败不会报错退出：resume 返回 false 后仍以该 sessionId 继续，第一次落盘会覆盖同名的空文件。这个选择让「想恢复但写错 id」变成一次新会话，而不是启动失败。",
                                    ],
                                },
                            ],
                        },
                        {
                            "id": "sec-session-protocol",
                            "title": "一份请求，两种协议",
                            "level": 2,
                            "blocks": [
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "LlmProviders.create 只按 AIConstants.PROVIDER 选实现：openai 走 OpenAIProvider，anthropic 走 AnthropicProvider。两者共用同一把 DEEPSEEK_API_KEY，区别只在端点与协议字段。",
                                        "内核发给 provider 的永远是同一份 LlmRequest：model、systemPrompt、messages、tools、maxTokens、thinking。协议差异被关在实现类里，循环只认识 LlmResponse.FinishReason。要接第三个协议，实现 LlmProvider 并在 LlmProviders.create 里加一个分支，循环不用动。",
                                    ],
                                },
                                chat_code,
                                {
                                    "type": "comparison_table",
                                    "title": "同一份请求在两种协议里的落点",
                                    "headers": ["中立字段", "OpenAI 落点", "Anthropic 落点"],
                                    "rows": [
                                        ["role=tool 消息", "独立的 role=tool 消息，带 tool_call_id", "合并进 user 消息的 tool_result 块"],
                                        ["FinishReason.TOOL_CALLS", "finish_reason=tool_calls", "stop_reason=tool_use"],
                                        ["tools", "FunctionDefinition.parameters", "Tool.input_schema"],
                                        ["countTokens", "jtokkit 的 cl100k_base 估算", "原生 count_tokens 接口"],
                                    ],
                                },
                            ],
                        },
                        {
                            "id": "sec-session-stats",
                            "title": "会话账本怎么读",
                            "level": 3,
                            "blocks": [
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "/stats 打印的是 SessionManager 的聚合：getCallCount 取 usage 数组长度，getInputTokens、getOutputTokens、getCacheReadTokens 各自求和。真实会话的 3 次调用、5,404 输入、435 输出、3,456 缓存命中都落在这个数组里。",
                                        "缓存命中率按 cacheReadTokens / inputTokens 算，OpenAI 与 DeepSeek 的 prompt_tokens_details.cached_tokens 是输入 token 的子集，所以这个比值不会超过 1。Anthropic 的 cache read 是独立字段，语义不同但公式仍可用。",
                                    ],
                                },
                            ],
                        },
                    ],
                    "relatedFiles": [
                        {"path": MAIN + "session/SessionManager.java", "role": "会话生命周期、回放与 token 账本"},
                        {"path": MAIN + "session/SessionStore.java", "role": ".sessions 文件读写"},
                        {"path": MAIN + "client/LlmProviders.java", "role": "按 PROVIDER 选择协议实现"},
                        {"path": MAIN + "client/OpenAIProvider.java", "role": "OpenAI 协议实现"},
                        {"path": MAIN + "client/AnthropicProvider.java", "role": "Anthropic 协议实现"},
                    ],
                },
                {
                    "id": "limits",
                    "slug": "limits",
                    "chapterTitle": "循环之外",
                    "title": "这个循环够用到哪里",
                    "subtitle": "循环从 01 到 25 逐字节没改，变的是挂在四个钩子上的能力",
                    "readingMinutes": 5,
                    "viewsLabel": "架构判断",
                    "scopeLabel": "适用: 架构取舍",
                    "updatedAt": "2026-12-08",
                    "leadSummary": "二十五个模块共用同一条内层循环；不够的是能力，不是骨架。",
                    "prevArticleId": "session-protocol",
                    "sections": [
                        {
                            "id": "sec-limits-enough",
                            "title": "够用，因为退出条件只有一条",
                            "level": 2,
                            "blocks": [
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "对「解释这段代码」「看看目录里有什么」这类任务，模型不再调用工具就是回答完了。hasPendingToolCalls 只看这一条，所以循环没有状态机、没有计划表，也没有超时重试。",
                                        "少掉的东西都有代价：没有计划表，长任务容易跑偏；没有重试，网络抖动会让一次工具循环直接退回外层；没有权限钩子，bash 能执行到黑名单之外的一切命令。模块 01 接受这些代价，是为了让循环短到可以一眼读完。",
                                    ],
                                },
                                {
                                    "type": "callout",
                                    "variant": "insight",
                                    "title": "最小循环的边界是任务长度",
                                    "body": "一轮问答或几次工具调用内就返回 STOP 的任务，这套循环够用；需要跨小时、跨进程、需要审批的任务，才值得引入后面的能力。",
                                },
                            ],
                        },
                        {
                            "id": "sec-limits-capability",
                            "title": "不够时，先加能力而不是改循环",
                            "level": 2,
                            "blocks": [
                                {
                                    "type": "architecture_diagram",
                                    "id": "arch-capability-hooks",
                                    "title": "能力挂在四个钩子上",
                                    "subtitle": "点击节点查看职责，虚线表示能力通过钩子间接介入",
                                    "caption": "图 2.1 — 记忆、权限、压缩都不改内层 while，只在内核分发点前后工作",
                                    "layers": [
                                        {
                                            "id": "l-extension",
                                            "label": "扩展通道",
                                            "role": "能力注册到内核的三条路",
                                            "nodes": [
                                                {"id": "n-tool", "title": "工具注册", "subtitle": "Capability.tools()", "techTag": "Capability", "icon": "module", "filePath": MAIN + "capability/Capability.java", "responsibility": "能力把自己的 ToolDefinition 合并进 tools 列表，同名工具以先注册者为准。", "keySymbols": ["tools"]},
                                                {"id": "n-hook", "title": "钩子注册", "subtitle": "Capability.hooks()", "techTag": "AgentHook", "icon": "queue", "filePath": MAIN + "capability/AgentHook.java", "responsibility": "能力把自己的 AgentHook 挂到四个分发点，执行顺序等于注册顺序。", "keySymbols": ["hooks"]},
                                                {"id": "n-command", "title": "命令与提示片段", "subtitle": "commands() / promptFragments()", "techTag": "Capability", "icon": "gateway", "filePath": MAIN + "capability/Capability.java", "responsibility": "注册斜杠命令与系统提示片段，不碰循环结构。", "keySymbols": ["commands", "promptFragments"]},
                                            ],
                                        },
                                        {
                                            "id": "l-hook",
                                            "label": "钩子层",
                                            "role": "内核唯一的能力分发点",
                                            "nodes": [
                                                {"id": "n-before-llm", "title": "beforeLlmCall", "subtitle": "返回新列表即替换", "techTag": "AgentHook", "icon": "queue", "filePath": MAIN + "capability/AgentHook.java", "responsibility": "每次模型调用前拿到完整上下文，决定是否裁剪或替换。"},
                                                {"id": "n-before-tool", "title": "beforeToolCall", "subtitle": "非 null 即拦截", "techTag": "AgentHook", "icon": "auth", "filePath": MAIN + "capability/AgentHook.java", "responsibility": "每个工具调用前拿到 ToolCall，返回拒绝文案就跳过执行。"},
                                                {"id": "n-after-tool", "title": "afterToolCall", "subtitle": "结果与拦截都回调", "techTag": "AgentHook", "icon": "module", "filePath": MAIN + "capability/AgentHook.java", "responsibility": "工具执行后拿到工具名与实际回灌文本，用于审计与统计。"},
                                            ],
                                        },
                                        {
                                            "id": "l-kernel",
                                            "label": "内核层",
                                            "role": "01 到 25 逐字节一致",
                                            "nodes": [
                                                {"id": "n-outer", "title": "外层 while (true)", "subtitle": "等待用户输入", "techTag": "ZQAgent.run", "icon": "server", "filePath": MAIN + "base/ZQAgent.java", "responsibility": "读一行输入，处理斜杠命令，把其余文本交给模型。"},
                                                {"id": "n-inner", "title": "内层工具循环", "subtitle": "hasPendingToolCalls", "techTag": "ZQAgent.run", "icon": "ai", "filePath": MAIN + "base/ZQAgent.java", "responsibility": "执行工具、回灌结果、再请求，直到模型不再调用工具。"},
                                                {"id": "n-exec", "title": "executeToolCalls", "subtitle": "按 name 匹配后执行", "techTag": "ZQAgent", "icon": "gateway", "filePath": MAIN + "base/ZQAgent.java", "responsibility": "把一条 assistant 消息里的每个 ToolCall 变成一条 role=tool 消息。"},
                                            ],
                                        },
                                    ],
                                    "connections": [
                                        {"from": "n-tool", "to": "n-exec", "label": "tools 列表", "style": "solid"},
                                        {"from": "n-hook", "to": "n-before-llm", "label": "注册", "style": "dashed"},
                                        {"from": "n-hook", "to": "n-before-tool", "label": "注册", "style": "dashed"},
                                        {"from": "n-before-llm", "to": "n-inner", "label": "上下文", "style": "dashed"},
                                        {"from": "n-before-tool", "to": "n-exec", "label": "拦截", "style": "dashed"},
                                        {"from": "n-after-tool", "to": "n-exec", "label": "审计", "style": "dashed"},
                                        {"from": "n-outer", "to": "n-inner", "label": "调用", "style": "solid"},
                                        {"from": "n-inner", "to": "n-exec", "label": "逐条调用", "style": "solid"},
                                    ],
                                },
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "内核只在四个固定点分发：beforeLlmCall、afterLlmResponse、beforeToolCall、afterToolCall。记忆、权限、压缩、定时任务都挂在这四个点上，循环本身不需要知道它们存在。",
                                        "从 01 到 25，ZQAgent.run 的内层循环逐字节一致，bin/check-kernel-sync.sh 以 06-compact 为权威源做字节比对。任何模块私自改循环，都会在同步检查里暴露。",
                                    ],
                                },
                                {
                                    "type": "comparison_table",
                                    "title": "三种改法的改动面与代价",
                                    "headers": ["做法", "改动面", "代价"],
                                    "rows": [
                                        ["改内层 while", "ZQAgent.run 与 25 个模块的逐字节同步", "必须回 06-compact 重新分发，任何漂移都被 check-kernel-sync.sh 拦下"],
                                        ["加一个能力", "capability/<name>/ 加 Agent 装配一行", "钩子拿不到私有字段，只能从四个分发点介入"],
                                        ["换一个工具", "ToolDefinition 定义加 Agent01 的 tools.add", "工具描述进每次请求，描述越长输入 token 越多"],
                                    ],
                                },
                            ],
                        },
                        {
                            "id": "sec-limits-hooks",
                            "title": "四个钩子就是全部扩展点",
                            "level": 2,
                            "blocks": [
                                hook_code,
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "beforeLlmCall 返回新列表就会替换上下文；返回同一个引用则什么都不发生。beforeToolCall 返回非 null 就拦截，文本直接成为工具结果。afterToolCall 连被拦截的调用也会收到。",
                                        "这四个点足够表达模块 03 到 25 的全部能力，但也仅此而已：能力拿不到 ZQAgent 的私有字段，只能通过 onStart(ZQAgent agent) 拿到公开方法。想改循环结构，只能回内核。",
                                    ],
                                },
                            ],
                        },
                        {
                            "id": "sec-limits-decision",
                            "title": "判断标准：能不能挂成一个能力",
                            "level": 3,
                            "blocks": [
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "新功能先问三个问题：它需不需要在 AgentHook 的模型调用前后看上下文？需不需要在工具执行前后介入？需不需要注册自己的工具或斜杠命令？三个都否，就不该碰内核。",
                                        "模块 02 加了文件工具，属于注册工具；模块 03 的 todo 属于工具加提示词片段；模块 09 的权限属于 beforeToolCall；模块 06 的压缩属于 beforeLlmCall。同一套契约覆盖了四类需求。",
                                    ],
                                },
                                {
                                    "type": "callout",
                                    "variant": "warning",
                                    "title": "改内核前先回 06-compact",
                                    "body": "内核文件以 06-compact 为权威源，直接改 01 会让同步检查失败；正确顺序是先改 06，再逐模块复制，最后跑 bin/check-kernel-sync.sh。",
                                },
                            ],
                        },
                        {
                            "id": "sec-limits-verify",
                            "title": "怎么确认循环没被改坏",
                            "level": 3,
                            "blocks": [
                                {
                                    "type": "prose",
                                    "paragraphs": [
                                        "三个命令：mvn test -pl hoppinzq-module-agent-01-baseloop 跑两条冒烟用例；bash bin/check-kernel-sync.sh 比对内核文件；bash bin/check-raw-esc.sh 确认源码里没有裸 ESC 字节。",
                                        "当前测试结果是 Tests run: 2, Failures: 0, Errors: 0, Skipped: 0，耗时 0.155 s。冒烟用例覆盖 typed 与 Function 两种工具注册方式，正好是 invokeTool 最容易 NPE 的分支。",
                                    ],
                                },
                            ],
                        },
                    ],
                    "relatedFiles": [
                        {"path": MAIN + "capability/AgentHook.java", "role": "四个钩子契约"},
                        {"path": MAIN + "capability/Capability.java", "role": "能力注册契约"},
                        {"path": MAIN + "base/ZQAgent.java", "role": "内核循环与钩子分发"},
                        {"path": MAIN + "Agent01.java", "role": "能力装配入口"},
                    ],
                },
            ],
        },
    ],
}

# ---------------------------------------------------------------- file tree

client_dir = dir_node(MAIN + "client", [
    file_node(MAIN + "client/LlmProvider.java", "协议中立接口", ["LlmProvider"], "定义 complete/stream/countTokens 三个出口。"),
    file_node(MAIN + "client/LlmProviders.java", "协议实现工厂", ["LlmProviders"], "按 AIConstants.PROVIDER 创建 OpenAI 或 Anthropic 实现。", linked="session-protocol"),
    file_node(MAIN + "client/LlmMessage.java", "三种角色的中立消息", ["LlmMessage", "ToolCall", "ContentPart"], "user、assistant、tool 三种角色的公共表示。", linked="loop-core"),
    file_node(MAIN + "client/LlmRequest.java", "协议中立请求", ["LlmRequest"], "model、systemPrompt、messages、tools、maxTokens、thinking。"),
    file_node(MAIN + "client/LlmResponse.java", "协议中立响应", ["LlmResponse", "FinishReason"], "message、finishReason、usage；FinishReason 只有 STOP/LENGTH/TOOL_CALLS。", linked="loop-core"),
    file_node(MAIN + "client/OpenAIProvider.java", "OpenAI 协议实现", ["OpenAIProvider"], "把中立请求翻译为 openai-java 的 ChatCompletionCreateParams。", linked="session-protocol"),
    file_node(MAIN + "client/AnthropicProvider.java", "Anthropic 协议实现", ["AnthropicProvider"], "把连续 role=tool 合并为 user 消息里的 tool_result 块。", linked="session-protocol"),
])

session_dir = dir_node(MAIN + "session", [
    file_node(MAIN + "session/SessionManager.java", "会话生命周期与 token 账本", ["SessionManager"], "bootstrap、populate、onMessageAppended、recordUsage 都在这里。", linked="session-protocol"),
    file_node(MAIN + "session/SessionStore.java", "会话文件读写", ["SessionStore"], ".sessions/<id>.json 的保存、加载与列表。", linked="session-protocol"),
    file_node(MAIN + "session/SessionData.java", "会话文件顶层结构", ["SessionData"], "messages、usage、createdAt、updatedAt。"),
    file_node(MAIN + "session/SessionMessage.java", "可序列化消息", ["SessionMessage"], "role、text、toolCalls、callIndex 等字段。"),
    file_node(MAIN + "session/MessageConverter.java", "消息双向转换", ["MessageConverter"], "LlmMessage 与 SessionMessage 互转，并回填 thinking。"),
    file_node(MAIN + "session/SessionBlock.java", "工具结果块", ["SessionBlock"], "一条 user 记录里承载多个 tool_result 的内部形态。"),
    file_node(MAIN + "session/TokenUsage.java", "单次调用计量", ["TokenUsage"], "inputTokens、outputTokens、cacheReadTokens、callIndex。"),
])

tool_dir = dir_node(MAIN + "tool", [
    file_node(MAIN + "tool/ToolDefinition.java", "工具定义与 schema 构造", ["ToolDefinition", "TypedToolFunction"], "name、description、inputSchema、type、执行函数。", linked="bash-tool"),
    file_node(MAIN + "tool/Tools.java", "bash 执行与三道保险", ["Tools"], "黑名单、120 秒看门狗、5 万字符输出上限。", linked="bash-tool"),
    dir_node(MAIN + "tool/schema", [
        file_node(MAIN + "tool/schema/BashInput.java", "bash 参数反序列化目标", ["BashInput"], "command 与 type 两个字段。", linked="bash-tool"),
    ]),
])

capability_dir = dir_node(MAIN + "capability", [
    file_node(MAIN + "capability/Capability.java", "能力注册契约", ["Capability"], "工具、钩子、命令、提示词片段、生命周期五个可选出口。", linked="limits"),
    file_node(MAIN + "capability/AgentHook.java", "四个钩子契约", ["AgentHook"], "beforeLlmCall、afterLlmResponse、beforeToolCall、afterToolCall。", linked="limits"),
    file_node(MAIN + "capability/AgentCommand.java", "斜杠命令契约", ["AgentCommand"], "命令名、说明与执行入口。"),
])

agent_dir = dir_node(MAIN.rstrip("/"), [
    file_node(MAIN + "Agent01.java", "模块入口与装配", ["Agent01"], "建 provider、装 bash、建 agent、接会话。", linked="loop-core"),
    dir_node(MAIN + "base", [
        file_node(MAIN + "base/ZQAgent.java", "内核循环与钩子分发", ["ZQAgent"], "run、chatMessage、executeToolCalls、runTask 与四个能力分发点。", linked="loop-core"),
    ]),
    capability_dir,
    client_dir,
    dir_node(MAIN + "command", [
        file_node(MAIN + "command/AgentCommandHandler.java", "斜杠命令分发", ["AgentCommandHandler"], "识别 /stats、/usage、/exit 并调用对应处理器。"),
    ]),
    dir_node(MAIN + "constant", [
        file_node(MAIN + "constant/AIConstants.java", "常量与环境提示", ["AIConstants"], "MODEL、MAX_TOKENS、PROVIDER、ENVIRONMENT_PROMPT 等。", linked="bash-tool"),
    ]),
    session_dir,
    tool_dir,
])

test_dir = dir_node("src/test", [
    dir_node("src/test/java", [
        dir_node("src/test/java/com", [
            dir_node("src/test/java/com/hoppinzq", [
                dir_node("src/test/java/com/hoppinzq/agent", [
                    file_node("src/test/java/com/hoppinzq/agent/FakeLlmProvider.java", "冒烟测试用假 Provider", ["FakeLlmProvider"], "按脚本返回响应并记录每次请求。"),
                    file_node("src/test/java/com/hoppinzq/agent/KernelSmokeTest.java", "内核冒烟测试", ["KernelSmokeTest"], "用两条工具调用跑完 runTask，覆盖 typed 与 Function 两种注册方式。", linked="limits"),
                ]),
            ]),
        ]),
    ]),
])

book["fileTree"] = [
    dir_node("src", [
        dir_node("src/main", [
            dir_node("src/main/java", [
                dir_node("src/main/java/com", [
                    dir_node("src/main/java/com/hoppinzq", [agent_dir]),
                ]),
            ]),
        ]),
        test_dir,
    ]),
    file_node("pom.xml", "Maven 模块描述", [], "模块 01 的依赖与打包配置。"),
    file_node("README.md", "模块说明", [], "项目简介、核心特性与实现原理。"),
]

book["glossary"] = [
    {"term": "内层工具循环", "category": "内核", "definition": "ZQAgent.run 里以 hasPendingToolCalls(response) 为条件的 while，执行工具、回灌结果、再请求，直到模型不再要工具。", "sourceFile": MAIN + "base/ZQAgent.java"},
    {"term": "finish_reason", "category": "协议", "definition": "模型响应结束原因；TOOL_CALLS 表示还要执行工具，STOP 表示本轮结束，LENGTH 表示被 max_tokens 截断。", "sourceFile": MAIN + "client/LlmResponse.java"},
    {"term": "role=tool", "category": "协议", "definition": "工具结果消息，必须带 toolCallId；OpenAI 要求每个 tool_call_id 恰好一条，Anthropic 会合并成 user 消息里的 tool_result 块。", "sourceFile": MAIN + "client/LlmMessage.java"},
    {"term": "BashDefinition", "category": "工具", "definition": "模块 01 唯一的工具定义：name=bash，参数 command 与 type，执行函数 Tools::executeBash。", "sourceFile": MAIN + "tool/ToolDefinition.java"},
    {"term": "BashInput", "category": "工具", "definition": "bash 工具的 Jackson 反序列化目标，字段 command 与 type，不承担校验。", "sourceFile": MAIN + "tool/schema/BashInput.java"},
    {"term": "DANGEROUS_COMMANDS", "category": "安全", "definition": "executeBash 执行前的黑名单，命中后直接返回 Error: Dangerous command blocked，不启动子进程。", "sourceFile": MAIN + "tool/Tools.java"},
    {"term": ".sessions", "category": "持久化", "definition": "SessionStore 的落盘目录，每个会话一个 JSON；SessionManager.bootstrap 从这里列历史并恢复。", "sourceFile": MAIN + "session/SessionStore.java"},
    {"term": "SessionMessage", "category": "持久化", "definition": "可序列化的消息形态；一条 user+tool_result 记录在回放时展开成多条 role=tool 消息。", "sourceFile": MAIN + "session/SessionMessage.java"},
    {"term": "callIndex", "category": "计量", "definition": "assistant 消息与 TokenUsage 的关联序号，两边都按当前 assistant 数递增，用来把 token 账本回连到具体调用。", "sourceFile": MAIN + "session/SessionManager.java"},
    {"term": "Capability", "category": "扩展", "definition": "可插拔能力契约：工具、钩子、斜杠命令、提示词片段、生命周期五个可选出口。", "sourceFile": MAIN + "capability/Capability.java"},
    {"term": "AgentHook", "category": "扩展", "definition": "四个挂载点：beforeLlmCall、afterLlmResponse、beforeToolCall、afterToolCall，默认空实现。", "sourceFile": MAIN + "capability/AgentHook.java"},
    {"term": "ENVIRONMENT_PROMPT", "category": "提示词", "definition": "追加在模块系统提示后的运行环境说明，告知工作目录与 shell 类型，Windows 上防止模型输出 Unix 命令。", "sourceFile": MAIN + "constant/AIConstants.java"},
]

book["entryGuide"] = {
    "prerequisites": ["JDK 17+", "Maven 3.9+", "DEEPSEEK_API_KEY 环境变量"],
    "setupSteps": [
        {"title": "编译并运行模块 01", "command": "mvn exec:java -pl hoppinzq-module-agent-01-baseloop -Dexec.mainClass=com.hoppinzq.agent.Agent01", "note": "在仓库根执行；启动后列出历史会话，回车开新会话。"},
        {"title": "跑一遍内核冒烟测试", "command": "mvn test -pl hoppinzq-module-agent-01-baseloop", "note": "KernelSmokeTest 用 FakeLlmProvider 执行两条工具调用，无需 API key。"},
        {"title": "恢复已有会话", "command": "mvn exec:java -pl hoppinzq-module-agent-01-baseloop -Dexec.mainClass=com.hoppinzq.agent.Agent01 -Dexec.args=20261206-195851-da41", "note": "把 sessionId 作为第一个参数传入；不存在时以该 ID 新建。"},
    ],
}

OUT.write_text(json.dumps(book, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("WROTE", OUT, OUT.stat().st_size, "bytes")