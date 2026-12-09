# -*- coding: utf-8 -*-
"""Generate agent-01-baseloop.book.json with verbatim code snippets."""
import json, os, sys

REPO = r"D:/ai/hoppinai-agent/hoppinai-agent/hoppinzq-module-agent-01-baseloop"
OUT = r"D:/ai/hoppinai-agent/hoppinai-agent/tutorial-lab/agent-01-baseloop-tutorial/app/src/data/imported-books/agent-01-baseloop.book.json"

def p(rel):
    return os.path.join(REPO, rel)

def lines_of(rel):
    with open(p(rel), encoding="utf-8") as f:
        return f.readlines()

def snippet(rel, start, end):
    """1-based inclusive line range, verbatim, no trailing newline."""
    ls = lines_of(rel)
    assert 1 <= start <= end <= len(ls), (rel, start, end, len(ls))
    return "\n".join(x.rstrip("\n") for x in ls[start-1:end])

def walk(title, rel, start, end, summary, anns, lang="java"):
    code = snippet(rel, start, end)
    n = code.count("\n") + 1
    annotations = []
    for i, (marker, ls, le, sym, atitle, expl) in enumerate(anns):
        assert start <= ls <= le <= start + n - 1, (title, marker, ls, le, start, start+n-1)
        annotations.append({
            "id": "ann-%d" % (i+1), "marker": marker,
            "lineStart": ls, "lineEnd": le,
            "symbolName": sym, "title": atitle, "explanation": expl,
        })
    return {
        "type": "code_walkthrough", "title": title, "filePath": rel,
        "language": lang, "startLine": start, "summary": summary,
        "code": code, "annotations": annotations,
    }

ZQ = "src/main/java/com/hoppinzq/agent/base/ZQAgent.java"
TOOLS = "src/main/java/com/hoppinzq/agent/tool/Tools.java"
TDEF = "src/main/java/com/hoppinzq/agent/tool/ToolDefinition.java"
SM = "src/main/java/com/hoppinzq/agent/session/SessionManager.java"
AG = "src/main/java/com/hoppinzq/agent/Agent01.java"
KST = "src/test/java/com/hoppinzq/agent/KernelSmokeTest.java"

def article_loop():
    return {
        "id": "loop", "slug": "loop", "chapterTitle": "深入解析",
        "title": "主循环：两层 while 各管一件事",
        "subtitle": "外层等用户，内层追工具；两层之间没有第三层",
        "readingMinutes": 9, "viewsLabel": "核心机制", "scopeLabel": "适用: Agent 入门",
        "updatedAt": "2026-12-09", "hasBotanicalBanner": True,
        "leadSummary": "外层 while 只做“读一行、问一次模型”；一旦模型要工具，内层 while 接着追到它不再要为止。",
        "nextArticleId": "tools",
        "sections": [
            {"id": "sec-loop-flow", "title": "一次提问穿过哪里", "level": 2, "blocks": [
                {"type": "call_flow", "title": "从键盘到工具结果回灌", "trigger": "用户在终端输入一条指令",
                 "steps": [
                    {"stepNumber": 1, "title": "读入一行并跳过空行", "filePath": ZQ,
                     "functionName": "run", "inputSummary": "scanner.nextLine() 返回字符串",
                     "outputSummary": "空输入被 continue 丢弃；非空进入命令判断",
                     "description": "Scanner 阻塞在主线程上，所以 01 号模块没有并发；这也是后面 background 能力出现的原因。"},
                    {"stepNumber": 2, "title": "斜杠命令旁路", "filePath": ZQ,
                     "functionName": "run", "inputSummary": "userInput 以 / 开头",
                     "outputSummary": "AgentCommandHandler.handleCommand 处理，不进入 messageParams",
                     "description": "命令不发给模型，否则历史里会多出一条模型看不懂的 user 消息。"},
                    {"stepNumber": 3, "title": "追加用户消息", "filePath": ZQ,
                     "functionName": "appendMessage", "inputSummary": "LlmMessage.user(userInput)",
                     "outputSummary": "messageParams 末尾多一条 role=user，并已落盘",
                     "description": "所有追加都走 appendMessage，落盘与内存因此不会分叉。"},
                    {"stepNumber": 4, "title": "第一次模型调用", "filePath": ZQ,
                     "functionName": "chatMessage", "inputSummary": "messageParams 活引用 + tools 列表",
                     "outputSummary": "LlmResponse，finishReason 可能是 TOOL_CALLS",
                     "description": "chatMessage 是唯一的 OpenAI / Anthropic 协议出口，Provider 的选择在 LlmProviders.create。"},
                    {"stepNumber": 5, "title": "执行工具并回灌", "filePath": ZQ,
                     "functionName": "executeToolCalls", "inputSummary": "assistant 消息里的 ToolCall 列表",
                     "outputSummary": "N 条 role=tool 消息，tool_call_id 与调用一一对应",
                     "description": "每个 ToolCall 必须配一条 tool 消息；少一条，下一次请求就会被协议拒绝。"},
                 ]},
                {"type": "prose", "paragraphs": [
                    "外层 `while (true)` 的退出条件只有一个：进程被杀或用户输入触发 `/exit`。它不判断任务是否完成，因为多轮对话本来就没有“完成”这个状态。",
                    "真正的结束信号在内层：`hasPendingToolCalls(response)` 为假时，模型给出的是普通文本，本轮就结束，控制权回到键盘。",
                ]},
            ]},
            {"id": "sec-loop-outer", "title": "外层：读入、追问、追加", "level": 2, "blocks": [
                walk("外层循环的骨架", ZQ, 107, 145,
                     "把键盘输入变成一轮模型调用，失败时保留历史并继续等待下一条输入",
                     [
                        ("①", 108, 112, "nextLine", "空行直接丢弃",
                         "空输入若进入历史，模型会收到一条空 user 消息，多数后端会返回 400。这里用 continue 把它挡在 messageParams 之前。"),
                        ("②", 114, 117, "isCommand", "斜杠命令不发给模型",
                         "命令在追加消息之前处理，所以 /stats、/exit 不会污染上下文；这也是能力注册的斜杠命令能共用同一入口的原因。"),
                        ("③", 118, 118, "appendMessage", "先追加再请求",
                         "appendMessage 同时写内存与磁盘；如果先请求后追加，进程中途崩溃时这条用户输入就丢了。"),
                        ("④", 122, 122, "chatMessage", "所有协议差异收在这一行",
                         "OpenAI 与 Anthropic 的请求体在 chatMessage 里才成形，循环本身不关心协议字段。"),
                        ("⑤", 139, 144, "executeToolCalls", "内层循环从工具调用开始",
                         "toolResults 为空时立刻 break：个别后端返回 tool_calls 却给不出有效调用，继续请求会原地死循环。"),
                     ]),
            ]},
            {"id": "sec-loop-inner", "title": "内层：追到模型不再要工具", "level": 2, "blocks": [
                walk("工具结果回灌与下一轮请求", ZQ, 146, 167,
                     "把工具结果写回历史，再问一次模型；直到 finishReason 不再是工具调用",
                     [
                        ("①", 146, 148, "onToolMessagesAppended", "工具结果合并落盘",
                         "一轮可能有多条 tool 消息，落盘时合并成一条 user 快照；resume 时再展开，避免会话文件膨胀。"),
                        ("②", 150, 155, "chatMessage", "回灌后再请求",
                         "这里不复用上一次 response，因为 messageParams 已经多了工具结果；复用的结果一定是旧上下文。"),
                        ("③", 161, 163, "appendMessage", "assistant 消息立即入历史",
                         "下一轮请求要把上一轮的 assistant tool_calls 一起带上，否则 tool_call_id 找不到对应调用。"),
                        ("④", 165, 166, "warnIfTruncated", "截断要吵出来",
                         "max_tokens 截断会让 tool_calls 只剩半截；静默继续只会反复失败，所以这里直接打印警告。"),
                     ]),
                {"type": "prose", "paragraphs": [
                    "内层的循环条件是 `hasPendingToolCalls`，不是“消息里有 tool_calls”。前者读 `finishReason`，后者读消息体，两者在兼容后端上可能不一致。",
                    "代码同时检查两者：`FinishReason.TOOL_CALLS` 优先，消息体非空兜底。代价是极少数后端两条都不给时，工具结果会被当成普通回复结束。",
                ]},
            ]},
            {"id": "sec-limit", "title": "循环没有步数上限", "level": 2, "blocks": [
                walk("为什么要有 runTask 这条旁路", ZQ, 404, 435,
                     "交互式 run 没有迭代上限，程序化 runTask 用 30 轮硬闸防止无限烧 token",
                     [
                        ("①", 408, 411, "SUBTASK_MAX_ITERATIONS", "交互式不设上限",
                         "人在键盘前能随时 Ctrl+C，所以 run 不需要计数；程序驱动的任务没有这个人在场，必须给硬闸。"),
                        ("②", 425, 430, "executeToolCalls", "没有工具调用即收工",
                         "runTask 把最后一次纯文本当作任务结果返回，调用方只拿到字符串，不感知循环结构。"),
                     ]),
                {"type": "callout", "variant": "warning", "title": "给内层加步数上限会改变交互语义",
                 "body": "`run()` 里没有计数，是因为用户可能连续追问二十轮都能看到输出；把 30 这个常量的判断搬进外层，会让长对话在第 31 轮被强行截断。要限流应在 Provider 层做，而不是改循环条件。"},
            ]},
        ],
        "relatedFiles": [
            {"path": ZQ, "role": "主循环与工具分发"},
            {"path": "src/main/java/com/hoppinzq/agent/constant/AIConstants.java", "role": "迭代上限与模型参数"},
        ],
    }

def article_tools():
    return {
        "id": "tools", "slug": "tools", "chapterTitle": "深入解析",
        "title": "一个工具如何被模型选中并执行",
        "subtitle": "从 JSON Schema 到进程输出，中间只有匹配名字、解析参数、调用函数三步",
        "readingMinutes": 10, "viewsLabel": "核心机制", "scopeLabel": "适用: 工具调用入门",
        "updatedAt": "2026-12-09", "hasBotanicalBanner": False,
        "leadSummary": "模型只会返回一个名字和一段 JSON；把它变成一个真实进程，全靠 executeToolCalls 里的名字匹配。",
        "prevArticleId": "loop", "nextArticleId": "session",
        "sections": [
            {"id": "sec-tool-protocol", "title": "协议只看名字与 JSON", "level": 2, "blocks": [
                {"type": "prose", "paragraphs": [
                    "`ToolDefinition` 只往请求里放三样东西：`name`、`description`、`inputSchema`。模型据此决定调不调、传什么，真正的执行函数 `function` 不参与序列化。",
                    "`BashDefinition` 的 schema 把 `command` 与 `type` 都放进 `required`，代价是模型必须显式给 type；好处是不同 shell 的语义不会被默默猜错。",
                ]},
                {"type": "comparison_table", "title": "两种工具注册方式", "headers": ["注册方式", "type 字段", "执行入口", "典型使用者"],
                 "rows": [
                    ["Function<String,String>", "为 null", "function.apply", "01 的 bash、03 的 todo"],
                    ["TypedToolFunction<T>", "具体入参类", "typedInvoker → function.apply", "04 之后的 sub_agent、skill"],
                 ]},
            ]},
            {"id": "sec-tool-dispatch", "title": "名字匹配与参数解析", "level": 2, "blocks": [
                walk("遍历 ToolCall 并找到对应工具", ZQ, 206, 234,
                     "每个 ToolCall 先过能力拦截，再按名字找 ToolDefinition；找不到也算一次正常回灌",
                     [
                        ("①", 208, 211, "getToolCalls", "一次回复可能带多个调用",
                         "OpenAI 允许一条 assistant 消息里并列多个 tool_calls，所以这里必须遍历而不是取第一个。"),
                        ("②", 214, 221, "dispatchBeforeToolCall", "能力可以抢先拒绝",
                         "权限能力返回非空字符串时，工具根本不执行，拦截文本直接当作结果回灌；05 之后的 skill、09 的 permission 都挂在这个点。"),
                        ("③", 229, 234, "getName", "名字是唯一路由键",
                         "没有注册表 Map，也没有前缀匹配；名字对不上就落到 matched == null 的错误分支。"),
                     ]),
                walk("结果、异常与回灌", ZQ, 235, 256,
                     "无论成功失败都产出一条 role=tool 消息，保证下一次请求的协议完整性",
                     [
                        ("①", 235, 238, "matched", "找不到工具也回灌",
                         "不回灌会让 tool_call_id 悬空，下一次请求直接被后端拒绝；所以这里把错误当成文本结果。"),
                        ("②", 239, 243, "invokeTool", "唯一执行点",
                         "内核只允许通过 invokeTool 分发；直接取 function 会跳过 typed 分支，能力包工具必 NPE。"),
                        ("③", 251, 253, "LlmMessage.tool", "错误也是普通文本",
                         "协议没有 isError 标记，错误只能拼进文本；模型能否看懂取决于提示词，不取决于字段。"),
                     ]),
            ]},
            {"id": "sec-invoke", "title": "typed 与 function 两条分支", "level": 2, "blocks": [
                walk("invokeTool 如何同时兼容两种注册", ZQ, 357, 370,
                     "按 type 是否为空分流：基座工具包一层 input，强类型工具直接反序列化成 POJO",
                     [
                        ("①", 358, 362, "readTree", "空参数兜底成 {}",
                         "有些后端对无参工具返回空字符串；不兜底的话 readTree 直接抛异常，整轮工具调用中断。"),
                        ("②", 363, 367, "ObjectNode", "基座工具收到包了一层的 JSON",
                         "把原始参数塞进 input 字段，是老 ToolDefinition 的既定契约；改了它，所有基座工具要一起改。"),
                        ("③", 368, 369, "treeToValue", "强类型路径直接变 POJO",
                         "typedInvoker 的入参已经是 BashInput 这类对象；这条分支正是 P0 回归点，KernelSmokeTest 专门覆盖它。"),
                     ]),
            ]},
            {"id": "sec-tool-impl", "title": "bash 工具的三道闸", "level": 2, "blocks": [
                walk("BashDefinition 的定义", TDEF, 31, 44,
                     "工具定义就是元数据加一个方法引用，不包含任何执行逻辑",
                     [
                        ("①", 31, 34, "BashDefinition", "描述里写死当前系统",
                         "description 在类初始化时拼上 os.name；换机器运行时模型看到的描述也跟着变，这是有意为之。"),
                        ("②", 42, 43, "BashInput", "类型与函数分开注册",
                         "type 供内核反序列化，function 供执行；两者不一致时，解析出来的参数和执行的函数会对不上。"),
                     ]),
                walk("危险命令黑名单", TOOLS, 58, 67,
                     "在启动进程之前拦掉明确破坏性的命令，黑名单之外交给权限能力",
                     [
                        ("①", 61, 61, "toLowerCase", "统一小写比较",
                         "Windows 的 Rd /S /Q C: 与 rd /s /q c: 等价；不先 toLowerCase，大小写一换就绕过。"),
                        ("②", 63, 66, "contains", "包含即拦截，不做精确匹配",
                         "命令里只要出现黑名单子串就拒绝，宁可误伤也不放过拼接型命令；120 秒超时与 5 万字符截断是另外两层，负责防止挂死与撑爆上下文。"),
                     ]),
            ]},
        ],
        "relatedFiles": [
            {"path": ZQ, "role": "工具分发与执行"},
            {"path": TDEF, "role": "工具定义与 schema"},
            {"path": TOOLS, "role": "bash 执行与安全边界"},
        ],
    }

def article_session():
    return {
        "id": "session", "slug": "session", "chapterTitle": "深入解析",
        "title": "会话落盘：每条消息都立刻写文件",
        "subtitle": "没有数据库，只有一个 .sessions/<sessionId>.json；恢复时把合并的 tool 消息再展开",
        "readingMinutes": 8, "viewsLabel": "运行时", "scopeLabel": "适用: 状态管理",
        "updatedAt": "2026-12-09", "hasBotanicalBanner": False,
        "leadSummary": "会话的真相在磁盘上：内存里的 messageParams 只是磁盘快照的活引用，每次追加都同步落盘。",
        "prevArticleId": "tools", "nextArticleId": "extend",
        "sections": [
            {"id": "sec-session-start", "title": "启动：恢复还是新建", "level": 2, "blocks": [
                {"type": "prose", "paragraphs": [
                    "`SessionManager.bootstrap(args)` 是入口唯一的会话决策点：带参数就按 id 恢复，不带就列出现有会话让用户选。",
                    "会话 id 由 `yyyyMMdd-HHmmss` 加四位随机十六进制组成，`generateId` 里没有重试；同一秒并发启动两次有极小概率撞号，本地单人使用可以接受。",
                ]},
                walk("bootstrap 的三条分支", SM, 65, 80,
                     "参数恢复、列表为空直接新建、列表非空进入交互选择",
                     [
                        ("①", 67, 73, "resume", "带了 id 就一定以它继续",
                         "resume 返回 false 表示文件不存在或为空，但 sessionId 已经设好；之后 startNew 不覆盖它，所以新文件仍用这个 id。"),
                        ("②", 74, 80, "listSessions", "空目录直接开新会话",
                         "首次运行不会弹菜单；这个分支也是自动化脚本无参启动时能直接跑通的原因。"),
                     ]),
            ]},
            {"id": "sec-session-append", "title": "运行时：追加即落盘", "level": 2, "blocks": [
                walk("两条落盘路径：单条消息与合并工具结果", SM, 179, 197,
                     "单条消息直接转换落盘；一轮多条 tool 结果先合并成一条 user 快照再落盘",
                     [
                        ("①", 179, 183, "onMessageAppended", "assistant 先编调用序号",
                         "callIndex 取当前 assistant 数量加一，与 token 账本的调用序号对齐；先写消息再记 usage 时，两者才对得上。"),
                        ("②", 184, 186, "persist", "写内存后立刻落盘",
                         "persist 是同步 IO；每条消息一次写盘的代价是延迟，换来崩溃时不丢最后一条输入。"),
                        ("③", 193, 197, "onToolMessagesAppended", "多工具结果合并一条",
                         "一轮 N 条 tool 消息合并成一个 user 快照；会话文件因此不随工具数量线性膨胀，恢复时再由 populate 展开。"),
                     ]),
                {"type": "callout", "variant": "insight", "title": "tool 结果合并落盘，恢复时再展开",
                 "body": "`onToolMessagesAppended` 把一轮 N 条 tool 消息合并成一条 user 快照；`populate` 用 MessageConverter 再拆回 N 条。会话文件因此不会随工具数量线性膨胀，代价是恢复逻辑要维护两种形态。"},
            ]},
            {"id": "sec-session-populate", "title": "恢复：thinking 块要回填", "level": 2, "blocks": [
                {"type": "prose", "paragraphs": [
                    "`populate` 在 `run()` 启动时把磁盘消息灌回 `messageParams`。多数消息直接转换，只有最后一条 assistant 需要额外处理。",
                    "Anthropic 扩展思考开启时，工具循环请求必须携带末轮 thinking 块及其签名；`restoreThinking` 只对最后一条 assistant 生效，因为更早的 thinking 不需要签名校验。",
                ]},
                {"type": "callout", "variant": "warning", "title": "改会话格式要同时改两处转换",
                 "body": "`MessageConverter` 的正向（toSessionMessage）与反向（toLlmMessages）必须成对修改；只改一边，恢复出来的上下文和模型实际看到的不一致，最典型的表现是 tool_call_id 对不上。"},
            ]},
        ],
        "relatedFiles": [
            {"path": SM, "role": "会话生命周期与统计"},
            {"path": "src/main/java/com/hoppinzq/agent/session/MessageConverter.java", "role": "消息双向转换"},
            {"path": "src/main/java/com/hoppinzq/agent/session/SessionStore.java", "role": "会话文件读写"},
        ],
    }

def article_extend():
    return {
        "id": "extend", "slug": "extend", "chapterTitle": "开发指南",
        "title": "加一个工具要改哪几处",
        "subtitle": "定义、注册、提示词三处；内核一行不用动",
        "readingMinutes": 7, "viewsLabel": "扩展指南", "scopeLabel": "适用: 二次开发",
        "updatedAt": "2026-12-09", "hasBotanicalBanner": False,
        "leadSummary": "新增工具不需要碰 ZQAgent：写一个 ToolDefinition，把它加进 main 的 tools 列表，再补一句提示词。",
        "prevArticleId": "session", "nextArticleId": "test",
        "sections": [
            {"id": "sec-extend-steps", "title": "三处改动", "level": 2, "blocks": [
                {"type": "file_responsibility_list", "title": "新增工具会碰到的文件", "items": [
                    {"path": TDEF, "symbol": "ToolDefinition", "role": "定义工具",
                     "keyDetail": "新增一个静态字段：name、description、createInputSchema、入参类、执行函数。description 会直接进模型上下文，写清楚适用场景与副作用。"},
                    {"path": TOOLS, "symbol": "executeBash", "role": "实现执行体",
                     "keyDetail": "执行函数签名是 String -> String；解析参数、捕获异常、返回文本，异常也要转成文本，否则整轮工具调用中断。"},
                    {"path": AG, "symbol": "main", "role": "注册到列表",
                     "keyDetail": "tools.add(新定义) 之后，ZQAgent 构造时会拷贝成可变列表；能力注册的工具也追加到这份列表里。"},
                ]},
                {"type": "prose", "paragraphs": [
                    "`ToolDefinition` 的 `invoke` 只有两条分支：`typedInvoker` 优先，其次 `function`。两条都为空时抛 `IllegalStateException`，所以新增工具必须至少给一个执行体。",
                    "如果工具要给能力包用，优先做强类型：入参类加 public 字段，执行体用 `TypedToolFunction<T>`。这样内核会帮你 `treeToValue`，执行体里不用再手写 Jackson 解析。",
                ]},
            ]},
            {"id": "sec-extend-invoke", "title": "执行体是怎么被调到的", "level": 2, "blocks": [
                walk("ToolDefinition.invoke 的两条分支", TDEF, 97, 108,
                     "typed 优先、function 兜底；两条都没有就是配置错误",
                     [
                        ("①", 98, 100, "typedInvoker", "typed 优先",
                         "能力包工具只填 typedInvoker；如果再填 function，前一行会让 function 永远不执行，排查时容易误判。"),
                        ("②", 101, 106, "function", "function 接收字符串或对象",
                         "基座工具拿到的是原始 JSON 字符串；typed 路径传入的已经是 POJO，两条分支的参数形态不同。"),
                     ]),
                {"type": "callout", "variant": "warning", "title": "入参类要么 public 字段，要么写无参构造",
                 "body": "Jackson 反序列化 BashInput 依赖 public 字段或完整 getter/setter；只写私有字段又没有注解时，解析结果全是 null，工具会平静地返回错误而不是崩溃，最容易被忽略。"},
            ]},
        ],
        "relatedFiles": [
            {"path": TDEF, "role": "新增工具的定义位置"},
            {"path": AG, "role": "注册入口"},
            {"path": "src/main/java/com/hoppinzq/agent/tool/schema/BashInput.java", "role": "入参类样例"},
        ],
    }

def article_test():
    return {
        "id": "test", "slug": "test", "chapterTitle": "开发指南",
        "title": "用假 Provider 真跑一遍循环",
        "subtitle": "不发网络请求，也能断言工具被执行、结果被回灌、循环会退出",
        "readingMinutes": 6, "viewsLabel": "测试", "scopeLabel": "适用: 回归测试",
        "updatedAt": "2026-12-09", "hasBotanicalBanner": False,
        "leadSummary": "内核曾经出现过 typed 工具必 NPE 的 P0 缺陷，三道静态门禁都没抓到；KernelSmokeTest 用假 Provider 把循环真的跑了一遍。",
        "prevArticleId": "extend",
        "sections": [
            {"id": "sec-test-why", "title": "为什么需要真跑", "level": 2, "blocks": [
                {"type": "prose", "paragraphs": [
                    "编译通过、字节一致、提示词测试通过，都只能证明代码形状对；`invokeTool` 里 typed 分支一旦写错，只有真正执行一次工具循环才会暴露。",
                    "`FakeLlmProvider` 按脚本返回预设响应，并快照每次请求的消息列表；测试因此能断言“第二次请求的最后一条是不是 role=tool”。",
                ]},
            ]},
            {"id": "sec-test-case", "title": "一条断言覆盖两种注册方式", "level": 2, "blocks": [
                walk("KernelSmokeTest 的主用例", KST, 77, 107,
                     "同时触发 typed 与 function 两种工具，并检查第二次请求里 role=tool 的内容",
                     [
                        ("①", 78, 82, "toolUse", "第一轮要求两个工具",
                         "两个 ToolCall 并列在同一轮，模拟真实模型一次要多个工具的情况；只测单工具会漏掉遍历逻辑。"),
                        ("②", 84, 84, "ZQAgent", "不注入 SessionManager",
                         "没有会话时 runTask 仍要能跑；这也顺带验证了 appendMessage 在 sessionManager 为 null 时的分支。"),
                        ("③", 91, 98, "requests", "断言请求次数与最后一条消息",
                         "第二次请求的最后一条必须是 role=tool，且内容等于工具返回值；少回灌或回灌错位都会在这里失败。"),
                        ("④", 105, 106, "runTask", "返回值是最后一条纯文本",
                         "runTask 的契约是“文本即结果”，调用方不需要知道中间执行了几轮工具。"),
                     ]),
                {"type": "callout", "variant": "insight", "title": "快照消息列表，而不是保留引用",
                 "body": "LlmRequest.messages 是 agent.messageParams 的活引用，循环返回后还会继续追加；FakeLlmProvider 在 complete 时 new ArrayList 快照，断言看到的才是调用时刻的真实上下文。"},
            ]},
            {"id": "sec-test-run", "title": "跑哪条命令", "level": 2, "blocks": [
                {"type": "prose", "paragraphs": [
                    "单模块测试用 `mvn test -pl hoppinzq-module-agent-01-baseloop`；只想跑这一类时加 `-Dtest=KernelSmokeTest`。",
                    "`KernelSmokeTest` 的两个用例分别是工具回灌与纯文本退出；后者断言 `provider.requests.size() == 1`，用来防止无工具时死循环。",
                ]},
            ]},
        ],
        "relatedFiles": [
            {"path": KST, "role": "内核冒烟测试"},
            {"path": "src/test/java/com/hoppinzq/agent/FakeLlmProvider.java", "role": "假 Provider"},
        ],
    }

def article_overview():
    return {
        "id": "overview", "slug": "overview", "chapterTitle": "快速开始",
        "title": "一个工具，一个循环",
        "subtitle": "01 号模块的全部内容，就是让模型能反复调用 bash 直到它不再需要",
        "readingMinutes": 5, "viewsLabel": "核心导读", "scopeLabel": "适用: 后端入门",
        "updatedAt": "2026-12-09", "hasBotanicalBanner": True,
        "leadSummary": "把 26 个 Java 文件压成一条链路：入口装配、主循环、协议出口、会话与工具，后面 24 个模块都在这条线上加能力。",
        "nextArticleId": "setup",
        "sections": [
            {"id": "sec-overview-arch", "title": "三个层次，一条链路", "level": 2, "blocks": [
                {"type": "architecture_diagram", "id": "arch-main", "title": "01 的运行时拓扑",
                 "subtitle": "点击节点看职责；有源码按钮的可直接定位", "caption": "图 1.1 — 一次用户输入依次穿过入口、内核、协议与工具",
                 "layers": [
                    {"id": "l1", "label": "入口装配", "role": "只负责把对象拼起来", "nodes": [
                        {"id": "n-agent01", "title": "Agent01", "subtitle": "main 方法", "techTag": "Agent01.java",
                         "icon": "module", "filePath": AG,
                         "responsibility": "创建 Provider、放一个 bash 工具、设置系统提示词、启动会话，然后交给 ZQAgent。",
                         "keySymbols": ["main", "buildSystemPrompt"], "targetArticleId": "setup"},
                    ]},
                    {"id": "l2", "label": "内核循环", "role": "永不感知具体能力", "nodes": [
                        {"id": "n-zqagent", "title": "ZQAgent", "subtitle": "run / runTask", "techTag": "ZQAgent.java",
                         "icon": "ai", "filePath": ZQ,
                         "responsibility": "维护消息列表，调用模型，执行工具，把结果回灌，决定何时退出内层循环。",
                         "keySymbols": ["run", "executeToolCalls", "chatMessage"], "targetArticleId": "loop"},
                        {"id": "n-command", "title": "AgentCommandHandler", "subtitle": "斜杠命令旁路", "techTag": "command/",
                         "icon": "gateway", "filePath": "src/main/java/com/hoppinzq/agent/command/AgentCommandHandler.java",
                         "responsibility": "识别 /stats、/usage、/exit；命中时不进入模型上下文。",
                         "keySymbols": ["isCommand", "handleCommand"], "targetArticleId": "loop"},
                    ]},
                    {"id": "l3", "label": "协议与状态", "role": "可替换的边界", "nodes": [
                        {"id": "n-provider", "title": "LlmProviders", "subtitle": "OpenAI / Anthropic", "techTag": "client/",
                         "icon": "server", "filePath": "src/main/java/com/hoppinzq/agent/client/LlmProviders.java",
                         "responsibility": "按 AIConstants.PROVIDER 选择协议实现；内核只见 LlmProvider 接口。",
                         "keySymbols": ["create", "complete"], "targetArticleId": "tools"},
                        {"id": "n-tool", "title": "ToolDefinition", "subtitle": "名字加 JSON Schema", "techTag": "tool/",
                         "icon": "module", "filePath": TDEF,
                         "responsibility": "向模型描述工具；模型返回名字与参数后，由 ZQAgent 匹配并执行。",
                         "keySymbols": ["BashDefinition", "invoke"], "targetArticleId": "tools"},
                        {"id": "n-session", "title": "SessionManager", "subtitle": ".sessions/*.json", "techTag": "session/",
                         "icon": "database", "filePath": SM,
                         "responsibility": "启动时恢复历史，每条消息追加时同步落盘；没有数据库。",
                         "keySymbols": ["bootstrap", "onMessageAppended"], "targetArticleId": "session"},
                    ]},
                 ],
                 "connections": [
                    {"from": "n-agent01", "to": "n-zqagent", "label": "装配", "style": "solid"},
                    {"from": "n-zqagent", "to": "n-provider", "label": "请求", "style": "solid"},
                    {"from": "n-zqagent", "to": "n-tool", "label": "执行", "style": "solid"},
                    {"from": "n-zqagent", "to": "n-session", "label": "落盘", "style": "dashed"},
                 ]},
                {"type": "prose", "paragraphs": [
                    "`Agent01.main` 只做四件事：`LlmProviders.create()`、把 `BashDefinition` 放进 `tools`、设置系统提示词、调用 `SessionManager.bootstrap(args)`。它不继承 ZQAgent，组装完就退场。",
                    "真正的循环在 `ZQAgent.run()`：读一行、问一次模型、有工具就执行、把结果回灌，再问。这条链路在整个 01–25 里保持不变。",
                ]},
            ]},
            {"id": "sec-overview-files", "title": "26 个文件，4 个主角", "level": 2, "blocks": [
                {"type": "file_responsibility_list", "title": "先读这四个", "items": [
                    {"path": AG, "symbol": "main", "role": "装配", "keyDetail": "看它注入了什么、没有注入什么，就能知道这个模块启用了哪些能力。01 只有 bash。"},
                    {"path": ZQ, "symbol": "run", "role": "主循环", "keyDetail": "外层处理对话，内层追工具调用；所有能力钩子的分发点也在这里。"},
                    {"path": TDEF, "symbol": "BashDefinition", "role": "工具契约", "keyDetail": "name、description、inputSchema、入参类、执行函数五件套，模型只看见前三件。"},
                    {"path": SM, "symbol": "bootstrap", "role": "会话", "keyDetail": "恢复还是新建、历史怎么回灌、每条消息怎么写盘，都在这一个类里。"},
                ]},
                {"type": "prose", "paragraphs": [
                    "`client/` 下是协议实现，01 默认走 OpenAI 兼容的 DeepSeek 地址；换成 `PROVIDER=anthropic` 不需要改循环。",
                    "剩下的 `MessageConverter`、`SessionStore` 与 `capability/*` 是支撑件：前两个在 3 个文件里完成消息双向转换与 `.sessions/<id>.json` 读写，后两个定义能力契约。01 本身不注册任何能力包，所以 `capability/` 只有三个接口。",
                ]},
            ]},
            {"id": "sec-overview-film", "title": "整本一支演示片", "level": 2, "blocks": [
                {"type": "film_embed", "title": "一个工具，一个循环 · 全书演示片",
                 "src": "films/agent-01-baseloop/ch01/index.html",
                 "caption": "用 68 秒把入口装配、主循环、工具分发、会话落盘与冒烟测试串成一条线",
                 "durationSeconds": 68, "height": 480,
                 "beats": [
                    {"id": "open", "title": "片头", "at": 3.5},
                    {"id": "loop", "title": "主循环", "at": 0.8},
                    {"id": "inner", "title": "内层条件", "at": 0.8},
                    {"id": "tool", "title": "唯一的工具", "at": 0.8},
                    {"id": "session", "title": "会话落盘", "at": 0.8},
                    {"id": "test", "title": "冒烟测试", "at": 0.8},
                    {"id": "end", "title": "尾声", "at": 0.8},
                 ],
                 "credit": "旁白与画面由 hoppinzq-tutorial 生成；配音 zh-CN-YunxiNeural（Edge TTS）"},
            ]},
            {"id": "sec-overview-why", "title": "循环为什么值得单独成章", "level": 2, "blocks": [
                {"type": "prose", "paragraphs": [
                    "后面的 24 个模块分别加 todo、subagent、skill、compress、permission；它们改的是工具列表和钩子，不约而同地复用同一段 `while (hasPendingToolCalls(response))`。",
                    "把 `ZQAgent.run()` 这段循环当内核冻结，代价是入口类必须学会装配而不是覆写；收益是每个新能力都可以独立测试，不必复制 `while (hasPendingToolCalls(response))` 这 4 行。",
                ]},
                {"type": "callout", "variant": "insight", "title": "能力只挂四个钩子，循环本身不分支",
                 "body": "`beforeLlmCall`、`afterLlmResponse`、`beforeToolCall`、`afterToolCall` 四个点覆盖了压缩、权限、记账、记忆；能力再多，主循环的 if 语句数量不变。"},
            ]},
        ],
        "relatedFiles": [
            {"path": AG, "role": "入口"},
            {"path": ZQ, "role": "主循环"},
            {"path": "README.md", "role": "模块说明（部分历史段落已过期）"},
        ],
    }

def article_setup():
    return {
        "id": "setup", "slug": "setup", "chapterTitle": "快速开始",
        "title": "把 01 跑起来",
        "subtitle": "一个环境变量、一条 Maven 命令；Windows 与 Linux 只差 shell 类型",
        "readingMinutes": 4, "viewsLabel": "上手", "scopeLabel": "适用: 环境配置",
        "updatedAt": "2026-12-09", "hasBotanicalBanner": False,
        "leadSummary": "需要 Java 17、Maven 3.6 和一个能用的 DEEPSEEK_API_KEY；启动后直接用自然语言下命令。",
        "prevArticleId": "overview", "nextArticleId": "loop",
        "sections": [
            {"id": "sec-setup-config", "title": "配置只有三处", "level": 2, "blocks": [
                {"type": "prose", "paragraphs": [
                    "`AIConstants.PROVIDER` 默认 `openai`，对应 `OPENAI_BASE_URL=https://api.deepseek.com`；换 Anthropic 协议时同时改 `PROVIDER` 与 `ANTHROPIC_BASE_URL`。",
                    "`API_KEY` 从环境变量 `DEEPSEEK_API_KEY` 读取，没有硬编码；`MODEL` 默认 `deepseek-v4-flash`，换模型只改 `AIConstants` 里这一行。",
                    "`UNRESTRICTED_PATH_MODE` 设为 `true` 关掉路径沙箱，本机调试时少一次路径判断；代价是模型可以读写任意绝对路径，只剩 `DANGEROUS_COMMANDS` 黑名单兜底。",
                ]},
                {"type": "comparison_table", "title": "两种系统的运行方式", "headers": ["系统", "编译命令", "默认 shell", "输出编码"],
                 "rows": [
                    ["Windows", "mvn -pl hoppinzq-module-agent-01-baseloop compile", "cmd.exe /c", "GBK"],
                    ["Linux / macOS", "mvn -pl hoppinzq-module-agent-01-baseloop compile", "bash -c", "UTF-8"],
                 ]},
            ]},
            {"id": "sec-setup-run", "title": "启动与会话选择", "level": 2, "blocks": [
                {"type": "prose", "paragraphs": [
                    "首次运行 `SessionManager.bootstrap(args)` 发现没有历史会话，直接新建一个 `yyyyMMdd-HHmmss-XXXX` 的 id，并在 `.sessions/` 下写一个空文件。",
                    "再次运行会列出历史会话；输入序号恢复，直接回车开新会话。也可以 `java ... Agent01 <sessionId>` 直接恢复指定 id。",
                ]},
                {"type": "callout", "variant": "warning", "title": "bash 工具真的能执行任意命令",
                 "body": "`Tools.executeBash` 只有一份危险命令黑名单和 120 秒超时，没有沙箱。`UNRESTRICTED_PATH_MODE=true` 时路径也不受限，别把 01 直接暴露给不可信输入。"},
            ]},
            {"id": "sec-setup-verify", "title": "怎么确认跑通了", "level": 2, "blocks": [
                {"type": "prose", "paragraphs": [
                    "输入“查看当前目录”应看到一条 `工具: bash(...)` 与一行 `结果: ...`；这说明模型调用、工具执行、结果回灌三段都通了。",
                    "没有工具调用也能正常结束：直接问“你好”，模型回文本后循环停在 `hasPendingToolCalls == false`，不会卡住。",
                ]},
            ]},
        ],
        "relatedFiles": [
            {"path": "src/main/java/com/hoppinzq/agent/constant/AIConstants.java", "role": "协议、地址、密钥、模型"},
            {"path": AG, "role": "入口与系统提示词"},
        ],
    }

def build():
    def loc(rel):
        return sum(1 for _ in open(p(rel), encoding="utf-8"))
    def fnode(fid, rel, role, art=None, sym=None):
        d = {"id": fid, "name": os.path.basename(rel), "path": rel, "kind": "file",
             "role": role, "language": "java" if rel.endswith(".java") else "markdown",
             "linesOfCode": loc(rel), "summary": role, "snippet": ""}
        if sym:
            d["exportedSymbols"] = sym
        if art:
            d["linkedArticleId"] = art
        return d
    file_tree = [
        {"id": "dir-src", "name": "src", "path": "src", "kind": "directory", "children": [
            {"id": "dir-main", "name": "main", "path": "src/main", "kind": "directory", "children": [
                {"id": "dir-java", "name": "java", "path": "src/main/java", "kind": "directory", "children": [
                    {"id": "dir-agent", "name": "agent", "path": "src/main/java/com/hoppinzq/agent", "kind": "directory", "children": [
                        fnode("f-agent01", AG, "入口：装配 Provider、工具、提示词与会话", "overview", ["main"]),
                        {"id": "dir-base", "name": "base", "path": "src/main/java/com/hoppinzq/agent/base", "kind": "directory", "children": [
                            fnode("f-zq", ZQ, "主循环、工具分发、能力钩子", "loop", ["run", "runTask", "chatMessage"]),
                        ]},
                        {"id": "dir-tool", "name": "tool", "path": "src/main/java/com/hoppinzq/agent/tool", "kind": "directory", "children": [
                            fnode("f-tdef", TDEF, "工具定义与 schema 构造", "tools", ["BashDefinition", "invoke"]),
                            fnode("f-tools", TOOLS, "bash 执行实现", "tools", ["executeBash"]),
                            {"id": "dir-schema", "name": "schema", "path": "src/main/java/com/hoppinzq/agent/tool/schema", "kind": "directory", "children": [
                                fnode("f-bashinput", "src/main/java/com/hoppinzq/agent/tool/schema/BashInput.java", "bash 入参", "tools", ["BashInput"]),
                            ]},
                        ]},
                        {"id": "dir-session", "name": "session", "path": "src/main/java/com/hoppinzq/agent/session", "kind": "directory", "children": [
                            fnode("f-sm", SM, "会话生命周期与 token 统计", "session", ["bootstrap", "onMessageAppended"]),
                            fnode("f-conv", "src/main/java/com/hoppinzq/agent/session/MessageConverter.java", "消息双向转换", "session", ["toLlmMessages"]),
                            fnode("f-store", "src/main/java/com/hoppinzq/agent/session/SessionStore.java", "会话文件读写", "session", ["save", "load"]),
                        ]},
                        {"id": "dir-client", "name": "client", "path": "src/main/java/com/hoppinzq/agent/client", "kind": "directory", "children": [
                            fnode("f-providers", "src/main/java/com/hoppinzq/agent/client/LlmProviders.java", "按常量选择协议实现", "tools", ["create"]),
                            fnode("f-provider", "src/main/java/com/hoppinzq/agent/client/LlmProvider.java", "协议中立接口", "tools", ["complete"]),
                        ]},
                        {"id": "dir-command", "name": "command", "path": "src/main/java/com/hoppinzq/agent/command", "kind": "directory", "children": [
                            fnode("f-cmd", "src/main/java/com/hoppinzq/agent/command/AgentCommandHandler.java", "斜杠命令分发", "loop", ["isCommand"]),
                        ]},
                        {"id": "dir-cap", "name": "capability", "path": "src/main/java/com/hoppinzq/agent/capability", "kind": "directory", "children": [
                            fnode("f-cap", "src/main/java/com/hoppinzq/agent/capability/Capability.java", "能力契约", "loop", ["Capability"]),
                            fnode("f-hook", "src/main/java/com/hoppinzq/agent/capability/AgentHook.java", "四个钩子", "loop", ["AgentHook"]),
                        ]},
                        {"id": "dir-const", "name": "constant", "path": "src/main/java/com/hoppinzq/agent/constant", "kind": "directory", "children": [
                            fnode("f-const", "src/main/java/com/hoppinzq/agent/constant/AIConstants.java", "模型与运行参数", "setup", ["MODEL", "MAX_TOKENS"]),
                        ]},
                    ]},
                ]},
            ]},
            {"id": "dir-test", "name": "test", "path": "src/test", "kind": "directory", "children": [
                {"id": "dir-testjava", "name": "java", "path": "src/test/java", "kind": "directory", "children": [
                    {"id": "dir-testagent", "name": "agent", "path": "src/test/java/com/hoppinzq/agent", "kind": "directory", "children": [
                        fnode("f-kst", KST, "内核冒烟测试", "test", ["testRunTaskExecutesBothToolStylesAndFeedsResultsBack"]),
                        fnode("f-fake", "src/test/java/com/hoppinzq/agent/FakeLlmProvider.java", "按脚本返回响应的假 Provider", "test", ["FakeLlmProvider"]),
                    ]},
                ]},
            ]},
        ]},
        fnode("f-readme", "README.md", "模块说明与历史沿革", "overview"),
    ]

    book = {
        "schemaVersion": "1.0.0", "id": "agent-01-baseloop", "slug": "agent-01-baseloop",
        "title": "从零开始的 Agent 内核：01 基础循环",
        "subtitle": "一个 bash 工具、一个 while 循环，讲清智能体最小的可运行内核",
        "repoName": "hoppinzq-module-agent-01-baseloop",
        "languageStack": ["Java 17", "Jackson", "Maven"],
        "license": "MIT", "updatedAt": "2026-12-09",
        "summary": "hoppinzq-agent 的 01 号模块只有 bash 工具与工具调用循环。书卷从入口装配讲到内层 while，再从工具分发讲到会话落盘，最后给出加工具与跑回归测试的具体改法。",
        "quickMetrics": {"filesAnalyzed": 26, "coreModules": 5, "readingTimeMinutes": 49,
                         "entryPoints": [AG]},
        "chapters": [
            {"id": "ch-quickstart", "title": "快速开始", "description": "先建立全景与运行方式，不贴源码", "order": 1,
             "articles": [article_overview(), article_setup()]},
            {"id": "ch-internals", "title": "深入解析", "description": "主循环、工具分发、会话落盘", "order": 2,
             "articles": [article_loop(), article_tools(), article_session()]},
            {"id": "ch-guide", "title": "开发指南", "description": "扩展与验证", "order": 3,
             "articles": [article_extend(), article_test()]},
        ],
        "fileTree": file_tree,
        "glossary": [
            {"term": "ToolDefinition", "category": "工具", "definition": "工具元数据与执行体的容器：name、description、inputSchema 进模型，type 与 function 供内核执行。",
             "sourceFile": TDEF},
            {"term": "BashDefinition", "category": "工具", "definition": "01 唯一的工具定义，命令与类型两个参数，执行体是 Tools.executeBash。", "sourceFile": TDEF},
            {"term": "messageParams", "category": "内核", "definition": "ZQAgent 内存中的消息列表，既是请求上下文，也是会话落盘的源头。", "sourceFile": ZQ},
            {"term": "hasPendingToolCalls", "category": "内核", "definition": "决定内层循环是否继续：优先看 finishReason，消息体非空兜底。", "sourceFile": ZQ},
            {"term": "appendMessage", "category": "内核", "definition": "追加消息并同步落盘的唯一入口；绕过它会让内存与磁盘分叉。", "sourceFile": ZQ},
            {"term": "SessionManager.bootstrap", "category": "会话", "definition": "启动时决定恢复历史会话还是新建；带命令行 id 时直接按 id 继续。", "sourceFile": SM},
            {"term": "callIndex", "category": "会话", "definition": "assistant 消息在会话内的序号，与 token 账本的调用序号对齐。", "sourceFile": SM},
            {"term": "typedInvoker", "category": "工具", "definition": "强类型工具的执行入口，接收已反序列化的 POJO；与 function 互斥。", "sourceFile": TDEF},
            {"term": "DANGEROUS_COMMANDS", "category": "安全", "definition": "bash 工具的危险命令黑名单，统一小写比较以防止大小写绕过。", "sourceFile": TOOLS},
            {"term": "SUBTASK_MAX_ITERATIONS", "category": "内核", "definition": "runTask 的 30 轮硬闸；交互式 run 不使用它。", "sourceFile": "src/main/java/com/hoppinzq/agent/constant/AIConstants.java"},
        ],
        "entryGuide": {
            "prerequisites": ["JDK 17+", "Maven 3.6+", "环境变量 DEEPSEEK_API_KEY"],
            "setupSteps": [
                {"title": "编译模块", "command": "mvn -pl hoppinzq-module-agent-01-baseloop compile", "note": "在仓库根目录执行"},
                {"title": "设置密钥", "command": "export DEEPSEEK_API_KEY=你的密钥", "note": "Windows cmd 用 set DEEPSEEK_API_KEY=..."},
                {"title": "启动 Agent", "command": "mvn -pl hoppinzq-module-agent-01-baseloop exec:java -Dexec.mainClass=com.hoppinzq.agent.Agent01", "note": "无参启动会询问新会话或恢复历史"},
                {"title": "跑内核测试", "command": "mvn test -pl hoppinzq-module-agent-01-baseloop -Dtest=KernelSmokeTest", "note": "不发网络请求"},
            ],
        },
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(book, f, ensure_ascii=False, indent=2)
    print("written", OUT)
    print("articles", sum(len(c["articles"]) for c in book["chapters"]))

if __name__ == "__main__":
    build()
