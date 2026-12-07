# 让时间在后台走 — storyboard

Film: `site/agent-08-background/ch01/` · language zh · 1600 × 900 · documentary · 约 3 分钟
Angle: 耗时的命令不该堵住对话。后台任务把命令交给守护线程，主循环先走；跑完把结果放进通知队列，下一次请求前再注入——等，但不占用对话。
Look: 纸面技术笔记（暖纸、横格、墨线、等宽代码、红印章）。

| # | beat | 旁白（说什么） | 画面（看到什么） | 来源 |
|---|---|---|---|---|
| 1 | open | 有些命令要跑几分钟。[[hook]]模块 08 不让主线程等：把时间放到后台，把结果带回对话。 | 片名立住，25 格系列刻度亮起，08 为红；一张四行时间线卡落下，红章「不阻塞」。 | BackgroundCapability.java 16–42 行；README 核心特性 |
| 2 | flow | 耗时的命令不该堵住对话。[[a]]background_run 把命令交给守护线程池，立即返回一个八位 task_id。[[b]]主循环接着说别的事，后台跑 pytest、npm install。[[c]]跑完把结果放进通知队列。[[d]]下一次 LLM 调用前，钩子排空队列，把 task_notification 塞进上下文——不用轮询。 | 四个纸盒：启动、线程池、队列、注入；上方一条主循环线，后台线程在下方并行。 | BackgroundCapability 63–128 行；BackgroundManager 42–81、110–132、246–309 行 |
| 3 | deep | 三个边界。[[d1]]用通知队列而不是轮询：结果完成才入队，下一次请求前统一注入，模型不用一遍遍问好了没。[[d2]]结果必须截断：单任务最多五万字符，通知摘要五百字符，完整结果用 check_background 查。[[d3]]资源有上限：三百秒超时、保留最近一百个任务，关闭时五秒优雅收尾。 | 三张细节卡：通知队列、截断、资源上限；红线标出 500 字符与 300 s。 | BackgroundConfig 14–26 行；BackgroundManager 246–309、386–420 行；BackgroundCapability 57–61 行 |
| 4 | run | 示例：[[ask]]后台跑 pytest，立刻拿到 00000001；[[tool]]主循环不等，继续做别的事；[[out]]完成后通知队列被排空，task_notification 出现在下一次请求里，模型像收到一条用户消息一样读到结果。 | 终端打出启动、立即返回、主循环继续、通知注入；右侧任务卡列出 00000001 与超时/通知上限。 | 示例流程，依据 BackgroundManager 的返回格式与 <task_notification> XML；现有 08 会话只用了 bash，未调用 background_run |
| 5 | code | [[c1]]启动只是登记任务、提交线程，立刻返回。[[c2]]后台线程合并 stderr、看门狗三百秒、结果截到五万字符，完成后入队。[[c3]]钩子每次请求前排空队列，有通知才追加一条 user 消息，没有就原样返回。 | 三张代码卡：启动、后台执行、注入；红线标出「立即返回」、看门狗、空队列原样返回。 | BackgroundManager 110–132、150–233、246–309 行；BackgroundCapability 66–128 行 |
| 6 | end | 等，但不占用对话。[[end]]下一站，11 记忆——让智能体跨会话记住你。 | 回到片名；终端打出运行命令；末尾一行下一站 11。 | README 编译运行；模块 11 标题 |

## Sources / facts

- 2 个工具：background_run（command）与 check_background（taskId 可选）；/background 命令（BackgroundCapability 63–150 行）。
- 立即返回：runInBackground 生成 8 位十六进制 ID、登记任务、executor.submit 后直接返回（BackgroundManager 110–132 行）。
- 后台执行：cmd.exe /c 或 bash -c，合并 stderr，工作目录 ROOT；看门狗 300 秒强杀；结果截断 50,000 字符（150–233 行；BackgroundConfig）。
- 通知队列：ConcurrentLinkedQueue；完成后 enqueueNotification，通知摘要 ≤ 500 字符（246–309 行）。
- 注入：beforeLlmCall 调 drainNotificationsAsXml；有通知才复制消息列表并追加一条 user 消息，无通知原样返回（BackgroundCapability 112–128 行）。
- 线程安全与生命周期：ConcurrentHashMap、AtomicInteger、守护线程池；onStop 调 shutdown（42–51、410–420 行）。
- 现有 08 会话（20260707-170236、20260707-170417）只调用了 bash，没有 background_run；第三幕明确标注为例流程。
- 通知队列的目的：不轮询。任务完成才入队，下一次 beforeLlmCall 统一排空并追加一条 user 消息（112–128 行）。
- 截断：任务结果 ≤ 50,000 字符，通知摘要 ≤ 500 字符，完整结果用 check_background 查（BackgroundConfig 18–21 行）。
- 资源上限：300 s 超时、保留最近 100 个任务、onStop 调 shutdown（5 s 宽限后强制）（15–27、386–420 行）。
- 旁白 Edge `zh-CN-YunxiNeural`，rate `-4%`；音频由 `tools/agent-08-background/make_tts.py` 直接生成 MP3 与 `timings.js`（本机无 ffmpeg）。
- 音乐：复用 01 的巴赫大提琴（160.56 s），在尾声淡出，赶在音轨循环之前。
