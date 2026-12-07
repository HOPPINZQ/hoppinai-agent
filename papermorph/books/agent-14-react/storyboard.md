# 先想，再做 — storyboard

Film: `site/agent-14-react/ch01/` · language zh · 1600 × 900 · documentary · 约 3 分钟
Angle: ReAct 不是另一套循环，而是一条输出约束：模型先把 Thought 写在纸上，再给 Action 和 Action Input，然后停下等 Observation；工具调用仍走内核的标准通道。
Look: 纸面技术笔记（暖纸、横格、墨线、等宽代码、红印章）。

| # | beat | 旁白（说什么） | 画面（看到什么） | 来源 |
|---|---|---|---|---|
| 1 | open | 工具调用很快，但模型的推理常常藏在黑盒里。[[hook]]模块 14 让推理先落在纸上：Thought、Action、Action Input，一行一行来。 | 片名立住，25 格系列刻度亮起，14 为红；一张四行格式卡落下，红章「ReAct」。 | ReActCapability.java 11–27、42–57 行；ReactConfig；README |
| 2 | flow | ReAct 不是另一套循环，而是一条输出约束。[[a]]模型先写一行 Thought：它打算做什么。[[b]]再写 Action：只能从工具清单里选。[[c]]第三行 Action Input：一个合法 JSON。[[d]]然后停下，等系统返回 Observation；下一轮再从 Thought 开始。 | 四个纸盒：Thought、Action、Action Input、Observation；箭头回到 Thought，右侧标「工具仍走标准 channel」。 | ReActCapability 103–174 行（ReAct 系统提示）；README |
| 3 | deep | 三个设计取舍。[[d1]]把推理写在纸上，是为了让思考链可见、格式固定，调试和教学都能看见模型怎么想。[[d2]]这一版只改提示：不注册工具、不挂钩子，工具仍走内核的原生 tool_calls——所以能力可以整体拔除。[[d3]]格式很脆：尖括号、加粗、中文冒号、一次多组、自己编 Observation，都会让任务失败。 | 三张细节卡：推理可见、只改提示、格式脆弱；红线标出「不挂钩子」与 tool_calls。 | ReActCapability 11–45、103–174 行；ReactConfig；Agent14.java 17–52 行 |
| 4 | run | 示例：[[ask]]「看看当前目录」；[[tool]]模型写 Thought、Action: glob、Action Input: {}，然后停住；[[out]]系统返回 Observation，模型看到文件列表，才写最终回答。整个工具调用仍走内核的标准工具通道。 | 终端打出 Thought/Action/Input、Observation 与最终回答；右侧约束卡列出开关、格式、工具名、Observation 规则。 | 示例流程，依据 ReActCapability 的系统提示格式；真实会话 20260703-174952 只有 2 次调用、无工具 |
| 5 | code | [[c1]]ReAct 能力只贡献提示片段：不注册工具，不挂钩子。[[c2]]提示里写死三行格式、禁止尖括号、加粗、中文冒号，并列出允许的工具名。[[c3]]REACT_ENABLE 为 false 时，换回普通提示，工具照常直接调用。 | 三张代码卡：能力只贡献提示、三行格式与禁止写法、REACT_ENABLE 开关；红线标出提示片段与开关分支。 | ReActCapability 37–57、90–175 行；ReactConfig |
| 6 | end | 先想，再做，再把观察写回下一轮。[[end]]下一站，15 系统提示——把这一整套装配收进一份提示。 | 回到片名；终端打出运行命令；末尾一行下一站 15。 | README 编译运行；模块 15 标题 |

## Sources / facts

- ReAct 在本框架里不是第二条主循环，而是提示词约束：能力只实现 promptFragments，不注册工具、不挂钩子（ReActCapability 11–45 行）。
- 提示要求单次回复只输出三行：Thought / Action / Action Input，并列出禁止写法（尖括号、Markdown 加粗、反引号、中文冒号、自填 Observation）与允许的工具名集合（103–174 行）。
- 工具调用仍由内核标准 tool_calls 通道执行；Observation 由系统返回（README 与提示）。
- REACT_ENABLE 开关控制提示：true 走 ReAct 三行格式，false 走普通提示（ReactConfig；ReActCapability 48–57 行）。
- 现有 14 会话（20260703-174952）只有 2 次调用、没有工具调用；第三幕是示例回合，画面明确标注。
- 当前 Java 版 ReAct 只保留提示约束：ReActCapability 只实现 promptFragments，不注册工具、不挂钩子；工具仍由内核标准 tool_calls 执行（11–45 行；Agent14 17–52 行）。
- 这是与旧 Python s14（不发送 tools + 正则解析 + Observation 注入）不同的取舍：能力化重构后保留提示格式，把解析交给标准通道，能力可整体拔除。
- 旁白 Edge `zh-CN-YunxiNeural`，rate `-4%`；音频由 `tools/agent-14-react/make_tts.py` 直接生成 MP3 与 `timings.js`（本机无 ffmpeg）。
- 音乐：复用 01 的巴赫大提琴（160.56 s），在尾声淡出，赶在音轨循环之前。
