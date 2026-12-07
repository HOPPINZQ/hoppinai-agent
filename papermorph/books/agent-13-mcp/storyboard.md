# 工具不止在本地 — storyboard

Film: `site/agent-13-mcp/ch01/` · language zh · 1600 × 900 · documentary · 约 3 分钟
Angle: MCP 把外部服务器上的工具接进同一个循环：启动时拉清单，转换成协议中立的 ToolDefinition；调用时透传参数、回传文本，模型看到的仍是普通工具。
Look: 纸面技术笔记（暖纸、横格、墨线、等宽代码、红印章）。

| # | beat | 旁白（说什么） | 画面（看到什么） | 来源 |
|---|---|---|---|---|
| 1 | open | 本地工具总有边界。[[hook]]模块 13 通过 MCP 把外部服务器接进来：工具清单在启动时拉，调用时透传。 | 片名立住，25 格系列刻度亮起，13 为红；一张 MCP 通道卡落下，红章「外部工具」。 | McpCapability.java 11–46、137–142 行；McpLoader；README |
| 2 | flow | 工具不一定长在本进程里。[[a]]一份 mcp 配置列出服务器：STDIO、SSE 或 Streamable HTTP。[[b]]客户端懒初始化，连上就拉工具清单。[[c]]每个 MCP 工具被转成协议中立的 ToolDefinition：名字清洗、Schema 原样保留。[[d]]执行时用闭包回查原名，结果里的多个文本块拼起来——模型看到的仍是普通工具调用。 | 四个纸盒：配置、连接、清单、调用；清单盒里列出 start_game、deploy_mcv、get_game_state。 | McpCapability 39–81 行；McpLoader 54–200 行；McpConfigLoader |
| 3 | deep | 三个兼容性细节。[[d1]]配置自己判传输：有 command 走 STDIO，有 url 看是 SSE 还是 Streamable HTTP，enabled 可以单独关一个服务。[[d2]]Schema 不能丢字段：OpenAI 兼容端点会校验完整 JSON Schema，$defs、additionalProperties 都要保留，properties 为 null 直接 400。[[d3]]名字要洗：非法字符换成下划线、超长截断，执行闭包保留原名。 | 三张细节卡：传输自动检测、Schema 完整性、名字清洗；红线标出 $defs 与 400。 | McpConfigLoader；McpLoader 98–145 行；README 协议兼容要点 |
| 4 | run | 真跑一次：[[ask]]「开启游戏」启动 MCP 游戏服务器；[[tool]]「展开基地车」调 get_game_state 和 deploy_mcv；[[out]]「继续玩」连续买建筑、生产单位——二十一次调用，一万三千 tokens。中间有一两次工具超时，错误照常回灌，游戏继续。 | 终端打出真实游戏会话；右侧账本列出 21 次调用与 tokens；工具名全部来自 MCP 服务器。 | 真实会话 .sessions/20260707-223845-4108.json；工具调用与超时结果；usage 求和 |
| 5 | code | [[c1]]能力懒初始化：tools() 和 onStart 谁先到都只连一次，关闭时释放子进程。[[c2]]名字里的点、斜杠映射成下划线，Schema 原样保留，只剔 null。[[c3]]调用兼容两种入参形态，多个 TextContent 拼接返回。 | 三张代码卡：能力生命周期、名字与 Schema 清洗、调用；红线标出懒初始化、非法字符映射、双形态入参。 | McpCapability 39–122 行；McpLoader 98–200 行 |
| 6 | end | 外部工具接进来，能力边界跟着长。[[end]]下一站，14 ReAct——让模型的推理写在行动前面。 | 回到片名；终端打出运行命令；末尾一行下一站 14。 | README 编译运行；模块 14 标题 |

## Sources / facts

- MCP 工具经 McpLoader.loadTools() 转成协议中立的 ToolDefinition，由内核合并进工具表（McpCapability 77–82 行）。
- 懒初始化：tools() 与 onStart 都可能先到，ensureInitialized 只连一次；onStop 关闭客户端与 stdio 子进程（53–73 行）。
- 名字清洗：非 [a-zA-Z0-9_-] 映射为 _，超 64 截断；执行闭包捕获真实工具名（McpLoader 98–120 行）。
- Schema 原样保留 type/properties/required/$defs 等，仅剔 null、补 type/properties 兜底（127–145 行）。
- 调用兼容 {tool_name,input} 与裸参数；多 TextContent 拼接返回（154–200 行）。
- 命令 /mcp 与 /mcp tools（McpCapability 86–121 行）。
- 真实会话（2026-07-07，20260707-223845-4108，DeepSeek deepseek-v4-flash）：21 次调用、输入 10,726、输出 2,708、总 13,434；工具 start_game / get_game_state / deploy_mcv / try_buy_building_and_build / produce；出现 10s 超时并继续。
- 配置自动判传输：有 command → STDIO；有 url 且含 /sse → SSE，否则 Streamable HTTP；enabled 可关单个服务（McpConfigLoader；data/s13）。
- Schema 兼容：完整保留 $defs、additionalProperties 等，剔 null，补 type/properties；properties:null 会被 OpenAI 兼容端点判 400（McpLoader 127–145 行）。
- 名字清洗：非法字符 → _，超 64 截断；执行闭包捕获真实工具名（98–120 行）。
- 旁白 Edge `zh-CN-YunxiNeural`，rate `-4%`；音频由 `tools/agent-13-mcp/make_tts.py` 直接生成 MP3 与 `timings.js`（本机无 ffmpeg）。
- 音乐：复用 01 的巴赫大提琴（160.56 s），在尾声淡出，赶在音轨循环之前。
