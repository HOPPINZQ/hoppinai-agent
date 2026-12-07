# 把任务画成一张图 — storyboard

Film: `site/agent-07-task/ch01/` · language zh · 1600 × 900 · documentary · 约 3 分钟
Angle: 清单只管顺序，管不了依赖。任务图把每个任务变成一个节点，把先后写在 blockedBy / blocks 边上；完成一个节点，下游自动解锁，能并行的自然并排。
Look: 纸面技术笔记（暖纸、横格、墨线、等宽代码、红印章）。

| # | beat | 旁白（说什么） | 画面（看到什么） | 来源 |
|---|---|---|---|---|
| 1 | open | 清单只管顺序，管不了依赖。[[hook]]模块 07 把任务画成一张图：谁能先做、谁要等谁，写在边上。 | 片名立住，25 格系列刻度亮起，07 为红；一张四行任务图卡落下，红章「DAG」。 | TaskCapability.java 14–38 行；TaskManager.java；TaskConfig.java |
| 2 | flow | 任务不再是一张清单，而是一张有向无环图。[[a]]task_create 给每个任务一个短 ID，落到 .tasks/task_<id>.json。[[b]]blockedBy 和 blocks 双向记录依赖。[[c]]task_list 只把 blockedBy 为空的任务标成可执行，能并行的自然并排。[[d]]task_complete 完成一个，就自动把下游的 blockedBy 删掉——解锁是图自己做的。 | 四个纸盒：create、依赖、可执行、complete；第三个盒子里两个任务并排，第四个盒子里下游的 blockedBy 被划掉。 | TaskCapability 61–220 行（6 个工具）；TaskManager 56–165、170–221、314–392 行 |
| 3 | deep | 三个容易混淆的点。[[d1]]任务 ID 是 UUID 的前八位，短 ID 支持前缀匹配，重启后还能引用。[[d2]]claim 不只是改状态，它是一把锁：只有 pending 且依赖全完成才能认领，owner 写进任务。[[d3]]todo 管一轮对话里的步骤，task 管跨会话的图；一个在内存，一个落 .tasks/。 | 三张细节卡：短 ID、claim 锁、todo/task 分工；红线标出 8 位前缀与 owner。 | TaskManager 314–343、412–430 行；TaskConfig 17 行；TodoManager（模块 03） |
| 4 | run | 看一张示例任务图。[[ask]]Parse 先做；[[tool]]Transform 和 Emit 都只等 Parse，可以并行；Test 要等两者。[[out]]Parse 一完成，下游的 blockedBy 自动清空，task_list 立刻把 Transform 和 Emit 标成可执行。 | 终端打出创建与依赖；右侧任务卡列出 4 个节点，Transform 与 Emit 并排为可执行，Test 仍被阻塞。 | README「创建并行任务 / 完成并解锁」示例；TaskManager 的格式与依赖语义 |
| 5 | code | [[c1]]创建只是写一个 JSON，短 ID 就是 UUID 前八位。[[c2]]完成时遍历 .tasks，把这张图的节点从所有 blockedBy 里删掉，双向依赖同时维护。[[c3]]canStart 检查所有前置是否完成，claim 才把 pending 改成 in_progress。 | 三张代码卡：创建、完成解锁、认领；红线标出短 ID、blockedBy 移除、canStart。 | TaskManager 56–79、110–165、226–246、296–392 行；TaskCapability 61–220 行 |
| 6 | end | 任务图让并行变成默认选项。[[end]]下一站，08 后台任务——把耗时的命令放到另一条线程。 | 回到片名；终端打出运行命令；末尾一行下一站 08。 | README 编译运行；模块 08 标题 |

## Sources / facts

- 6 个工具：task_create / task_update / task_list / task_get / task_claim / task_complete（TaskCapability 61–220 行）。
- 任务持久化：<ROOT>/.tasks/task_<uuid>.json；短 ID = UUID 前 8 位（TaskManager 56–79 行；TaskConfig 15–18 行）。
- 依赖：blockedBy / blocks 双向维护；addBlocks 时同步下游的 blockedBy（TaskManager 127–161 行）。
- 完成自动解锁：completed 时 clearDependency 遍历 .tasks，从所有 blockedBy 移除该 ID（226–246 行）。
- 可执行 = pending 且 blockedBy 为空；claim 只能认领 pending 且 canStart，成功后 owner + in_progress（296–343 行）。
- 示例任务图来自 README「创建并行任务 / 完成并解锁」，不是一次真实会话；工具输入未落盘，画面只显示工具名与任务结果格式。
- 短 ID = UUID 前 8 位，支持前缀匹配；resolveTaskId 扫描 .tasks 找唯一前缀（TaskManager 412–430 行；TaskConfig 17 行）。
- claim 是锁：只接受 pending 且 canStart 的任务，写入 owner 后转 in_progress（314–343 行）。
- todo 与 task 的分工：todo 管一轮内的步骤（模块 03），task 持久化跨会话的依赖图（.tasks/）。
- 旁白 Edge `zh-CN-YunxiNeural`，rate `-4%`；音频由 `tools/agent-07-task/make_tts.py` 直接生成 MP3 与 `timings.js`（本机无 ffmpeg）。
- 音乐：复用 01 的巴赫大提琴（160.56 s），在尾声淡出，赶在音轨循环之前。
