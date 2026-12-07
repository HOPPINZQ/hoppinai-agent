# 把长对话折起来 — storyboard

Film: `site/agent-06-compact/ch01/` · language zh · 1600 × 900 · documentary · 约 3 分钟
Angle: 上下文装不下时，不删历史，而是把历史折起来：大输出先落盘、中间消息先裁掉、旧工具结果先占位，最后才请模型写摘要——便宜的先做，贵的最后做。
Look: 纸面技术笔记（暖纸、横格、墨线、等宽代码、红印章）。

| # | beat | 旁白（说什么） | 画面（看到什么） | 来源 |
|---|---|---|---|---|
| 1 | open | 上下文不是越大越好。一次请求装不下的对话，硬塞只会更贵、更慢。[[hook]]模块 06 不删历史，它把历史折起来：便宜的先做，贵的最后做。 | 片名立住，25 格系列刻度亮起，06 为红；一张四层管线卡落下，红章「cheap first」。 | CompactCapability.java 33–40 行（四层说明）、234–247 行（description）；CompactConfig.java |
| 2 | flow | 压缩不是一刀切，而是四层，从便宜到贵。[[a]]第一层，大工具结果先落盘，只留路径和预览。[[b]]第二层，消息超过五十条，保留头和尾，中间裁掉。[[c]]第三层，旧工具结果换成「已执行」，最近三条和本轮整批不动。[[d]]第四层，token 还超一万，才存下完整 transcript，请模型写摘要——只花一次调用。 | 四个纸盒依次亮起：budget → snip → micro → auto；箭头标 0 API / 0 API / 0 API / 1 API。 | CompactCapability.compactIfNeeded / description；ContextCompactor 86–97 行；CompactConfig 14–26 行 |
| 3 | deep | 再往里看三个细节。[[d1]]压缩只挂在一个钩子上：beforeLlmCall，每次请求前跑；此时工具结果已经完整回灌。[[d2]]裁剪不能拆开 tool_use 和 tool_result；边界一对不上，这一轮就放弃，宁可多留。[[d3]]摘要不丢当前请求：latestUserRequest 跳过以方括号开头的占位符，压缩后的历史仍带着你正在做的事。 | 三张细节卡：触发时机、tool_use/tool_result 不能拆、当前请求保留；红线标出 beforeLlmCall 与 latestUserRequest。 | CompactCapability 112–122 行（beforeLlmCall）；ContextCompactor 166–183 行（snip 边界）、719–728 行（latestUserRequest） |
| 4 | run | 真跑一次：[[ask]]一位用户先让它看项目，四十次调用、八十二条消息；[[tool]]一句「压缩一下」，compact 工具把历史折成摘要；[[out]]压缩完成后，会话接着走——整段会话四十次调用、约二十六万 tokens，没有断。 | 终端按顺序打出真实会话；右侧账本列出 40 次调用、输入 226,333、输出 32,399、合计 258,732 tokens。 | 真实会话 .sessions/20260703-142931-e5f0.json；compact 工具调用与「压缩完成」结果；usage 数组求和 |
| 5 | code | [[c1]]主入口只有一条管线：budget、snip、micro 都是本地变换，零 API 调用。[[c2]]微压缩把旧结果换成占位符，本轮批次整批保留，旧思考也清掉。[[c3]]真到阈值，才存 transcript、调一次模型写摘要，并把当前用户请求带回来。 | 三张代码卡：管线顺序、微压缩占位符、摘要重建；红线分别标出阈值判断、旧结果替换、transcript 保存。 | ContextCompactor 86–97、512–657、677–737 行；CompactCapability 76–108、112–122 行 |
| 6 | end | 把长对话折起来，而不是删掉。[[end]]完整历史还在磁盘上，上下文只留摘要。下一站，07 任务图——把多步工作画成一张有依赖的图。 | 回到片名；终端打出运行命令；末尾一行下一站 07。 | README 编译运行；模块 07 标题 |

## Sources / facts

- 四层顺序 budget → snip → micro → auto：ContextCompactor.compactIfNeeded 86–97 行；前三层 0 API 调用。
- L1 大输出：单条 > 30KB 持久化，批量 > 200KB 触发；持久化目录 .task_outputs/tool-results/（CompactConfig 22–24 行；ContextCompactor 214–305 行）。
- L2 snip：消息 > 50 条裁中间，保留头 3 条；不拆 tool_use/tool_result（ContextCompactor 156–199 行）。
- L3 micro：旧 tool_result → [已执行: name]，保留最近 3 条；本轮批次整批保留；旧 thinking → [已省略思考]（512–657 行）。
- L4 auto：token > 10,000 才触发；保存 transcript、LLM 摘要、重建为「header + 当前用户请求 + 摘要 + assistant 确认」两条消息（677–737 行）。
- 手动 compact 工具与 /compact、/tokens、/transcripts 命令：CompactCapability 76–177 行。
- 真实会话（2026-07-03，20260703-142931-e5f0，DeepSeek deepseek-v4-flash）：82 条消息、40 次调用、输入 226,333、输出 32,399、总 258,732；中途 compact 工具返回「压缩完成」，随后继续对话。
- 当前实现只在 beforeLlmCall 一个钩子跑压缩管线；工具循环内的每次请求前都会执行（CompactCapability 112–122 行）。
- snip 的边界保护：不把 assistant(tool_use) 与 user(tool_result) 拆开；边界重叠时直接返回原列表（ContextCompactor 166–183 行）。
- autoCompact 重建历史时带上 latestUserRequest（跳过以 [ 开头的占位符），避免摘要后忘记当前任务（719–728 行）。
- 旁白 Edge `zh-CN-YunxiNeural`，rate `-4%`；音频由 `tools/agent-06-compact/make_tts.py` 直接生成 MP3 与 `timings.js`（本机无 ffmpeg）。
- 音乐：复用 01 的巴赫大提琴（160.56 s），在尾声淡出，赶在音轨循环之前。
