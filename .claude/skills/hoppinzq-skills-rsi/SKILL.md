---
name: hoppinzq-skills-rsi
description: >
  元技能：复盘其它 skill 在本项目会话中的真实执行记录（调用方式、工具调用、报错、返工、用户纠正、token 与时长），
  结合静态体检定位问题与改进空间，产出带证据的改进提案，并交给用户逐条决策是否修改 skill 文件（未经明确同意绝不改动）。
  当用户提到：复盘 skill、改进/优化 skill、skill 执行情况、skills-rsi、看看刚才那个 skill 做得怎么样、
  skill 哪里有问题、为什么这个 skill 老出错/返工、给 skill 做体检、整理 skill 经验，或刚执行完的 skill
  过程中出现失败、报错、返工、用户纠正、跳过步骤时，务必主动使用本 skill（即使没有说出「rsi」字样）。
  也用于在 skill-creator 评测之前先从真实执行记录里收集问题，以及查阅/沉淀 skill 的改进经验库。
---

# hoppinzq-skills-rsi

这是一个**元 skill**：复盘其它 skill 在真实会话里的执行痕迹，找出问题与改进空间，产出有证据的提案；
**只有用户明确同意后才修改 skill 文件**。

本 skill 按用户选定方式**只靠 description 触发**：不改 `.claude/settings.json`、不安装 hooks、不驻留后台。
它能在你看到它的那一刻工作，因为 Claude Code 已经把会话过程写进了转录文件（`~/.claude/projects/.../*.jsonl`），
`scripts/rsi.py` 直接读转录还原每个 skill 的执行情况。代价要说清楚：**没有人/模型调用它，就不会有新的复盘**——
所以刚执行完一个 skill 如果出了问题，或者用户想复盘，要主动加载它。

它不是：通用业务助手、自动改 skill 的机器人、skill-creator 的替代品、跨项目监控服务。

## 什么时候用 / 不用

用：
- 用户说「复盘一下刚才的 skill」「改进/优化这个 skill」「看看 skill 执行得怎么样」「skill 哪里有问题」「给 skill 体检」。
- 刚执行完某个 skill，过程出现明显失败、报错、返工、用户纠正、步骤被跳过。
- 需要查看某个 skill 的历史执行统计或已沉淀的经验。
- 准备用 skill-creator 改一个 skill 之前，先从真实记录里收集问题。

不用：
- 普通业务开发任务（用户没有提到 skill 的复盘/改进）。
- 刚跑完一个 skill 一切顺利、用户也没要求复盘——不要为每件事都生成报告。
- 目标 skill 正在执行中间：等它结束再复盘；不要在执行中途改它的文件。

## 数据与边界

- 数据源：Claude Code 会话转录 `<home>/.claude/projects/<encoded-cwd>/<sessionId>.jsonl`。
  自动按当前项目根目录定位；也可用 `--transcript <路径>` 指定单个文件。
- 产物目录：`<项目>/.claude/rsi/`，首次运行自动创建并写入 `.gitignore`（内容 `*`），**不会进 git**。
- 脚本纯 Python 标准库、不联网；所有写入运行记录的文本先脱敏（API key / token / Bearer 等），
  只存摘要与行号指针，不复制完整 transcript。
- 默认跳过 `hoppinzq-skills-rsi` 自身的执行记录（避免自我递归）。用户点名要复盘它自己时，
  显式用 `--skill hoppinzq-skills-rsi` / `--include-self`，同样走人工审批。
- 复盘的是**转录里留下的事实**；没进转录的操作（被拒绝前的命令、用户口头的临时要求）无法还原，报告里不要假装知道。

## 工作流（按顺序执行，别跳步）

### 1. 确定范围并采集

在项目根目录执行（脚本只在项目根找 `.claude/skills`；不在根时传 `--project-root`）：

```bash
python .claude/skills/hoppinzq-skills-rsi/scripts/rsi.py scan --session latest
```

- `--session latest`（默认）只扫最近修改的会话；要回看历史用 `--session all` 或 `--session <sessionId 前缀>`。
- `--transcript <file.jsonl>` 直接指定单个转录文件。
- `--json` 输出机器可读摘要。重复执行是幂等的（按会话 + 开始时间戳去重）。
- 如果还没有任何记录：先 `scan`；用户刚在**另一个会话**里跑过 skill 时，用 `--session all`。

### 2. 读报告、静态体检与历史经验

```bash
python .claude/skills/hoppinzq-skills-rsi/scripts/rsi.py report --skill <skill名>
python .claude/skills/hoppinzq-skills-rsi/scripts/rsi.py report --skill <skill名> --format json
python .claude/skills/hoppinzq-skills-rsi/scripts/rsi.py doctor --skill <skill名>
python .claude/skills/hoppinzq-skills-rsi/scripts/rsi.py lesson list --skill <skill名>
```

- `report` 给出：每次执行（来源 `command`/`tool`、参数、工具调用计数与明细、错误、token、时长、
  收尾回复、下一轮用户输入与信号 `user_correction`/`user_interrupted`/`window_open`）、静态体检结果、
  历史提案与决策、经验库。
- `doctor` 检查 frontmatter、SKILL.md 引用但缺失的 `scripts/`/`references/`/`assets/` 文件、
  SKILL.md 超过 500 行、脚本语法错误、JSON 损坏。
- 然后**亲自读**目标 skill 的 `SKILL.md` 与相关脚本/参考（只读需要的部分）。报告只是证据入口，
  判断代码/文档该不该改是你的活。先看 `lesson list` 与 `report` 里的已拒绝/已忽略提案，别重复提同样的建议。

### 3. 诊断：把现象归因到 skill 本身

分类与例子见 `references/finding-taxonomy.md`，核心是区分：

- **skill 缺陷**：description 缺触发词/范围不对、缺关键步骤或失败分支、脚本路径/参数/编码错、
  文档与仓库事实漂移、SKILL.md 过长重复、缺少自测/检查项。
- **环境一次性问题**：网络、缺依赖、机器路径、用户改主意——不要硬改 skill；可以记成 `lesson` 或 `wontfix`。
- **用户返工/纠正**：看 `follow_up.flags` 里的 `user_correction` 与用户原话，找根因是说明不清还是步骤缺失。

硬规则：
- 每条发现必须能引用证据：run id、转录行号、doctor finding、文件:行。**没有证据就不列为问题**。
- 一次偶发失败先观察；重复出现或结构性缺陷才值得提案。优先 1–3 条高价值建议，不凑数。
- 提案只能引用 `runs.json`、`doctor` 与目标 skill 源文件里的事实；不要把猜测写成结论。
- 如果问题需要大规模 A/B 评测或重写 description 触发逻辑，建议改用 skill-creator 做评测，本 skill 提供真实问题清单。

### 4. 形成提案（这一步绝不改目标 skill）

按 `assets/proposal-template.md` 写正文到临时文件，再登记：

```bash
python .claude/skills/hoppinzq-skills-rsi/scripts/rsi.py propose \
  --skill <skill名> --title "一句话问题" --severity P1 \
  --evidence <run-id>,<file:line> --files SKILL.md,references/design.md \
  --body-file <临时文件>
```

- `propose` 只在 `.claude/rsi/proposals/<提案id>.md` 与 `proposals.json` 记账；正文自动脱敏。
- `--files` 只能是目标 skill 内的相对路径；脚本拒绝 `..` 与绝对路径。
- **未获用户明确同意前，绝不修改目标 skill 的任何文件**（SKILL.md、scripts、references、assets 都算）。
- 把摘要给用户看：改什么文件、为什么、证据是什么、改了会怎样、不改会怎样、如何验证、风险/回滚。
  用 AskUserQuestion（可用时）或直接文字提问四个选项：
  **采纳 / 修改后采纳 / 暂不处理（deferred）/ 标记忽略（wontfix）**。等用户回答，不要替他决定。

### 5. 用户批准后落地

1. 备份：`rsi.py snapshot --skill <skill名> --proposal <提案id>`
2. 只改提案列出的文件；发现必须动别的文件 → 停手，回去问用户。
3. 真跑验证：目标 skill 自己的 selftest / lint / 闸门命令，或 `rsi.py doctor --skill <skill名>`。
   如实记录命令与结果，没跑或失败都不要写通过。
4. 成功：`rsi.py decide <提案id> --decision approved --apply --files <改动文件> --verify "<命令与结果摘要>"`
5. 失败：`rsi.py rollback <提案id>` 从备份恢复，如实报告失败，再决定是否修改方案。
6. 用户拒绝/暂缓：`rsi.py decide <提案id> --decision rejected|wontfix|deferred --note "<原因>"`
   （`wontfix` 表示以后不再重复提同一问题）。
7. 沉淀经验：验证通过后运行
   `rsi.py lesson add --skill <skill名> --cue "当……" --lesson "……" --evidence <提案id/run id> --confidence high|medium|low --proposal <提案id>`，
   让下次复盘直接复用这次教训。

### 6. 收尾

给用户一段简短总结：看了几次执行、发现哪些问题、提了哪些提案、还有什么等他决定。
不要把整篇 report 粘进对话。用户没要求改时，就停在提案阶段。

## 设计决策（为什么）

- **为什么用会话转录而不是 hooks**：启用方式由用户选为「只靠 skill 描述触发」，不碰 `settings.json`。
  转录是 Claude Code 已经落盘的事实来源，同时覆盖 `/skill` 斜杠命令与 `Skill` 工具两种调用形态。
  想改成后台自动记录时，可在 `.claude/settings.local.json` 加 `PostToolUse(Skill)` 与 `Stop`
  钩子复用同一个 `scan`——但那是另一个明确决策，本 skill 不偷偷安装；详见 `references/design.md`。
- **为什么要证据和用户审批**：skill 是长期资产，一次失败可能只是环境问题。没有证据就改会让 skill
  过拟合、越改越臃肿；审批门保证用户始终是最终决策者，快照/回滚保证可恢复。
- **借鉴了仓库根目录 `rsi/` 的什么**：`rsi/` 是给 Java agent 用的离线 RSI harness（编辑 8 类 harness 表面、
  外部评分 + blind selection、经验库）。本 skill 借用了其中的四条约束——提案必须能追到证据、
  编辑目标文件白名单、`cue → lesson` 经验库、验证与决策隔离——但面对的是 Claude Code 真实会话里的
  skill 复盘，不跑离线任务；细节和差异见 `references/design.md`。

## CLI 速查

所有子命令都接受 `--project-root <目录>`（默认从当前目录向上找 `.git`/`.claude`）。

| 子命令 | 作用 |
|---|---|
| `scan [--session latest\|all\|id] [--transcript F] [--include-self] [--json]` | 解析转录，提取/更新 skill 执行记录 |
| `report [--skill S] [--format markdown\|json] [--include-self]` | 汇总执行记录 + 体检 + 提案 + 经验 |
| `doctor [--skill S] [--scope project\|all] [--json]` | 静态体检 `.claude/skills` |
| `propose --skill S --title T [--severity P0\|P1\|P2] --body/--body-file B [--evidence E] [--files F]` | 登记提案（不改目标 skill） |
| `decide <pid> --decision approved\|rejected\|wontfix\|deferred [--apply] [--note N] [--files F] [--verify V]` | 记录用户决策 |
| `snapshot --skill S --proposal P` | 修改前备份 skill |
| `rollback <pid>` | 从快照恢复 skill |
| `lesson add\|list [--skill S] ...` | 记录/查看可复用经验 |
| `status [--json]` | 数据路径与统计 |

## 自测

改过本 skill 的任何脚本后运行，必须全绿：

```bash
python .claude/skills/hoppinzq-skills-rsi/scripts/rsi_selftest.py
```

## 参考文件

- `references/design.md` — 架构、数据布局、与 hooks / repo `rsi/` 的关系、边界与隐私。
- `references/finding-taxonomy.md` — 问题分类、证据等级、提案模板、审批协议、反模式。
- `references/transcript-format.md` — Claude Code 转录 JSONL 的字段与两种 skill 调用形态（解析器维护必读）。
- `assets/proposal-template.md` — 提案正文模板。