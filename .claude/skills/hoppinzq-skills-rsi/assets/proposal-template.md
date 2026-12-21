# 提案正文模板

> 复制下面的结构写到临时文件，再用 `rsi.py propose --body-file <临时文件>` 登记。
> 每条结论都要能指回证据（run id / 转录行号 / doctor finding / 文件:行）。

## 问题

一句话说清是什么问题、在哪个 skill 的哪个文件/步骤。

## 证据

- `R-xxxxxxxx-20261221T123456`（hoppinzq-tutorial，command）：执行中 `...` 报错，L123
- `doctor`：[P1][missing_bundled_file] `scripts/foo.py` 不存在
- 源码：`.claude/skills/xxx/SKILL.md:42`

## 建议改动

给出要改的文件、具体改法（能贴 unified diff 最好），并解释为什么这样改能消除根因。

## 不改会怎样

说明维持现状的后果；如果只是"更优雅"而不是解决真实问题，写清这一点并考虑不提案。

## 验证方式

列出可执行的命令/检查（目标 skill 的自测、lint、闸门、`rsi.py doctor`），以及通过标准。

## 风险与回滚

- 风险：改动影响的调用方、可能的副作用、是否需要同步改其它文件。
- 回滚：本流程先 `rsi.py snapshot`，失败时 `rsi.py rollback <提案id>` 恢复。