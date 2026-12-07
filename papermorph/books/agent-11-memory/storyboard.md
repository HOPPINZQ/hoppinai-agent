# 让下一次会话记得你 — storyboard

Film: `site/agent-11-memory/ch01/` · language zh · 1600 × 900 · documentary · 约 3 分钟
Angle: 记忆不靠更长的上下文，而靠会话之外的文件。回合结束后抽取事实，写进 .memory/ 和索引；下一次会话按新问题挑选相关条目，拼进系统提示。
Look: 纸面技术笔记（暖纸、横格、墨线、等宽代码、红印章）。

| # | beat | 旁白（说什么） | 画面（看到什么） | 来源 |
|---|---|---|---|---|
| 1 | open | 会话一关，上下文就没了。[[hook]]模块 11 把值得记住的事写到会话之外：下次开机，它还记得你。 | 片名立住，25 格系列刻度亮起，11 为红；一张记忆生命周期卡落下，红章「跨会话」。 | MemoryCapability.java 14–34 行；MemoryStore 22–35 行；README |
| 2 | flow | 记忆不靠更长的上下文，而靠会话之外的文件。[[a]]一轮对话以 assistant 收尾，抽取器才工作。[[b]]它请模型按固定格式抽事实：类型、名字、标签、一句话。[[c]]每条写进 .memory 下的 Markdown，并在 MEMORY.md 里留一行索引。[[d]]下一次会话，选择器按新问题挑相关条目，拼进系统提示——最多五条。 | 四个纸盒：抽取、落盘、选择、注入；中间一个 .memory/ 文件夹与 MEMORY.md 索引。 | MemoryCapability 68–150 行；MemoryExtractor 38–97 行；MemorySelector 31–89 行；MemoryStore 60–131 行 |
| 3 | deep | 再往里看。[[d1]]记忆只收跨会话还有用的东西：偏好、纠正、项目约定、外部入口；一次性细节不记。[[d2]]每轮最多两次轻量调用：一次选相关，一次抽事实；失败就降级，不阻断主对话。[[d3]]文件到十条，提示一次整理；这一版只提示，生产实现才会去重、合并、淘汰。 | 三张细节卡：值得记什么、两次轻量调用、整理阈值；红线标出 5 条注入与 10 个文件。 | MemoryConfig 20–26 行；MemoryCapability 93–139 行；MemoryStore 102–114 行；MemoryExtractor / MemorySelector |
| 4 | run | 示例：[[ask]]第一次会话，用户说「我偏好 vim，不要 emoji」；[[tool]]回合结束后抽取器落了两条记忆，写进 .memory 和索引；[[out]]第二次会话，用户只问「写个编辑器配置」，选择器把这两条拼进系统提示，模型直接按 vim、无 emoji 来答。 | 终端打出两段会话：第一次抽取两条记忆，第二次注入两条；右侧记忆卡列出存储、索引、上限。 | 示例流程，依据 MemoryExtractor 的保存格式与 MemorySelector 的注入行为；无真实会话 |
| 5 | code | [[c1]]一个 beforeLlmCall 钩子做两件事：抽取与注入，都只读消息，不改对话本身。[[c2]]抽取器让模型按 type、name、tags、body 四段输出，逐行解析落盘。[[c3]]选择器把索引和新问题交给模型，最多挑五条，再读正文拼进系统提示。 | 三张代码卡：钩子、抽取器、选择器；红线标出只读返回、四段格式、最多五条。 | MemoryCapability 68–150 行；MemoryExtractor 38–97 行；MemorySelector 31–89 行；MemoryConfig 15–26 行 |
| 6 | end | 记忆是会话之外的第二层。[[end]]下一站，13 MCP——把外部工具接进来。 | 回到片名；终端打出运行命令；末尾一行下一站 13。 | README 编译运行；模块 13 标题 |

## Sources / facts

- 存储：<ROOT>/.memory/ 一条记忆一个 .md，frontmatter 含 type/name/tags/created；<ROOT>/MEMORY.md 是索引（MemoryStore 22–35、60–131 行）。
- 抽取：beforeLlmCall 检测最后一条是 assistant 文本才抽取；格式 TYPE|name|tag1,tag2|body，TYPE ∈ user/feedback/project/reference（MemoryExtractor 24–97 行）。
- 注入：按最新用户输入调 LLM 从索引选记忆名，最多 MAX_INJECT=5 条，读正文（≤400 字符/条）拼进 system prompt 的「相关记忆」段（MemorySelector 31–89 行；MemoryConfig）。
- 只读钩子：抽取与注入都不修改 messages，只刷新 agent 的 systemPrompt（MemoryCapability 68–139 行）。
- /memory 命令打印记忆条数与索引（MemoryCapability 154–180 行）；文件数 ≥10 时提示 consolidate（MemoryStore 102–114 行）。
- 模块没有留下真实会话；第三幕的两段会话是示例，画面明确标注。
- 适合记的东西：用户偏好、纠正过的做法、项目约定、外部入口/排查线索；一次性细节不记（README；data/s11「适合保存什么」）。
- 每轮最多两次轻量 LLM 调用：选择相关记忆（MemorySelector）+ 抽取事实（MemoryExtractor）；失败只打印，不阻断主对话（MemoryCapability 93–139 行）。
- 文件数 ≥ 10 触发 consolidate；当前教学实现只打印建议，不真正合并（MemoryStore 102–114 行）。
- 旁白 Edge `zh-CN-YunxiNeural`，rate `-4%`；音频由 `tools/agent-11-memory/make_tts.py` 直接生成 MP3 与 `timings.js`（本机无 ffmpeg）。
- 音乐：复用 01 的巴赫大提琴（160.56 s），在尾声淡出，赶在音轨循环之前。
