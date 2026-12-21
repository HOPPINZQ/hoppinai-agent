# 设计说明 — hoppinzq-skills-rsi

## 目标与非目标

**目标**：把 Claude Code 会话里已经发生的 skill 执行痕迹（谁在什么时候调了哪个 skill、用了哪些工具、
报了什么错、用户下一轮怎么反馈、花了多少 token 与时间）变成可检索的记录，再结合静态体检，
让「改进 skill」这件事有证据、可审批、可回滚、可积累经验。

**非目标**：
- 不做后台常驻服务，不偷偷修改 settings / hooks（当前由用户选定为 description 触发模式）。
- 不做模型训练、不做自动提交、不做跨项目画像。
- 不替代 skill-creator 的评测与 description 优化；本 skill 产出「真实问题清单 + 改进提案」。

## 为什么是会话转录，而不是 hooks

Claude Code 会把主会话的每一步写进 `~/.claude/projects/<encoded-cwd>/<sessionId>.jsonl`。
这份转录已经包含两类 skill 调用形态：

1. 用户输入 `/skill-name ...` → 用户消息里出现 `<command-name>/skill-name</command-name>`；
2. 模型调用 `Skill` 工具 → assistant 消息里出现 `tool_use({name:"Skill", input:{skill, args}})`。

因此不需要 hooks 也能在「被调用时」还原事实。代价是：

- **不调用就不记录**：它不是一个后台进程；复盘发生在你加载本 skill 的那一刻。
- 转录里没有的操作（被权限拒绝前的命令、模型临时想法）无法还原；报告里不要编造。
- 需要 Claude Code 转录格式保持可用；解析器集中在 `scripts/rsi.py` 的 `parse_transcript()`，
  格式变化时改一处并补 `rsi_selftest.py`，说明见 `transcript-format.md`。

**可选未来方向（未实现、未安装）**：如果以后想要后台自动记录，可在 `.claude/settings.local.json`
加 `PostToolUse`（matcher=`Skill`）与 `Stop` 钩子，把会话 id / transcript 路径写进
`.claude/rsi/`，再定时调用同一个 `scan`。这需要用户明确同意后另做，本 skill 不会安装它。

## 数据流

```
Claude Code 会话
   └─ ~/.claude/projects/<enc>/<session>.jsonl
          │  rsi.py scan --session latest|all
          ▼
.claude/rsi/runs.json         每次 skill 执行一条记录（幂等合并，按 会话+开始时间戳 去重）
.claude/rsi/ledger.jsonl      追加式事件账本（skill_run / proposal / decision / snapshot / rollback / lesson）
.claude/rsi/state.json        最近一次 scan 的时间与会话列表
          │  rsi.py report / doctor / lesson list
          ▼
   证据报告（Markdown / JSON）
          │  Claude 阅读目标 skill 源码，判断根因，写提案
          ▼
.claude/rsi/proposals/<id>.md + proposals.json     （状态 proposed）
          │  用户决策（采纳 / 拒绝 / 暂缓 / 忽略）
          ▼
snapshot → 修改 → 验证 → decide --apply → lesson add
          └─ 验证失败 → rollback
```

### `.claude/rsi/` 目录

| 路径 | 说明 |
|---|---|
| `.gitignore` | 首次创建时写入 `*`，运行时数据不进 git |
| `runs.json` | 当前所有 skill 执行记录（`{version, updated, runs: {id: run}}`） |
| `ledger.jsonl` | 追加事件账本，便于审计（包含 run 关键字段、提案与决策） |
| `state.json` | 最近一次扫描的会话与时间 |
| `proposals.json` + `proposals/<id>.md` | 提案索引与正文 |
| `backups/<skill>/<时间>-<提案id>/` | 修改前快照 |
| `lessons.json` | 经验库：`{cue, lesson, evidence, confidence, proposal, skill, created}` |

### run 记录关键字段

- `id`：`R-<session前8位>-<开始时间戳>`；用时间戳而非行号，因为 Claude Code 压缩上下文时会重写转录、
  行号会变（见 `transcript-format.md`）。
- `skill`, `args`, `source`（`command` | `tool`）, `line`, `transcript`, `session`, `started`, `ended`, `duration_s`
- `tools`（各工具次数）、`tool_calls`、`error_count`、`errors[]`（工具名、行号、脱敏后片段）
- `tokens`（input / output / cache_read / cache_creation / llm_calls）
- `final_text`（收尾回复摘要）、`follow_up`（下一轮用户输入 + `user_correction` / `user_interrupted` 标记）
- `status`（`completed` | `open`）、`end_reason`（`next_user_prompt` | `eof`）、`flags`

## 人工审批门与安全约束

1. **提案与修改分离**：`propose`/`decide`/`snapshot` 都不会修改 skill 内容；只有用户在看过提案后
   明确同意，Claude 才用编辑工具落地。
2. **可回滚**：任何落地前先 `snapshot`；验证失败或用户反悔时 `rollback <提案id>` 恢复整个 skill 目录。
3. **编辑面白名单**：`--files` 只接受目标 skill 内的相对路径，拒绝 `..` 与绝对路径；
   Claude 只改提案列出的文件。
4. **脱敏**：运行记录、ledger、提案正文写入前都会经过 `redact()`；只保存截断后的摘要与行号指针。
5. **防自我递归**：默认跳过 `hoppinzq-skills-rsi` 自己的调用记录；用户显式点名时才复盘自身。
6. **不编造验证**：`--verify` 必须来自真正跑过的命令；失败要写明，而不是改状态。

## 借鉴仓库根目录 `rsi/` 的部分

仓库根目录 `rsi/` 是一个给 Java agent 用的离线 RSI harness：它定义 8 类可编辑 harness 表面
（system_prompt / guardrails / memory / tools / skills / subagents / plugins / scripts），在合成
ledger 任务上跑 propose → probe → compose → blind select → reflect → 外部评分，再把采用结果导出
bundle。本 skill 与它面向的对象不同，但借用了四条约束：

| 借鉴点 | `rsi/` 中的来源 | 在本 skill 的落点 |
|---|---|---|
| 提案必须能追到证据，证据不足就保持原样 | `recursion.py` 的 `PROPOSAL_NOTE`、guardrails | 诊断硬规则 + 提案模板的「证据」节 |
| 编辑面白名单 / 越界拒绝 | `tree.py` 的 `SurfaceSpec.allows()`、readonly 前缀 | `propose --files` 校验相对路径、SKILL.md 规定只改提案文件 |
| 经验库 `cue → lesson`（可执行配置延续学习） | `library.py` 的 `Experience` / `Library.note_text` | `.claude/rsi/lessons.json` + `rsi.py lesson add/list` + 报告第五节 |
| 验证/评分与决策隔离、原子写与幂等/可续跑 | `scoring.py` 的 score isolation、`store.py` 的 `atomic_json` | 报告只引用事实；`write_json` 临时文件 + `os.replace`；scan 幂等合并 |

刻意**没有**照搬的：离线 executor 与 LLM proposer、blind candidate selection、8-surface 抽象。
它们服务于「自动优化 agent harness」；本 skill 是人机协同复盘真实 Claude Code skill 执行，
当前保持轻量：脚本只做确定性的采集/体检/记账，判断由 Claude 做，决定由用户做。
如果以后需要比较两个候选改法，可以借 `rsi/` 的盲选思路：对两个快照各跑同一组验证，再匿名对比结果。

## 局限与维护

- 转录格式若变化：`parse_transcript()` 需同步更新并重跑 `rsi_selftest.py`。
- 中断后再「继续」的 skill 执行会被记成两段：中断时本期窗口以 `user_interrupted` 闭合，
  后续输入不自动并入原 run；报告里看 `flags` 判断，不要把它误读成完整时长。
- 子代理（sidechain）里的 Skill 调用默认不计入；需要时扩展解析器。
- 运行时数据只在本地；清理直接删除 `.claude/rsi/` 即可（会丢失历史记录与快照）。