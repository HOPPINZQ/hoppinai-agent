#!/usr/bin/env bash
# 能力包同步校验：多模块共享的能力包目录必须与权威源逐字节一致。
# 与 check-kernel-sync.sh 同一思路——内核之外的重复拷贝同样会漂移，
# 改一处能力（如 SubAgentCapability）需要同步到所有持有它的模块。
#
# 权威源与应一致范围来自实测（diff -rq 全量比对）：
#   todo     03-todo      → 04 05
#   subagent 04-subagent  → 05 06 07 08 09 10 16 17 18 19 20
#   skill    05-skill     → 06 07 08 09 10 16 17 18 21 24
#   task     07-task      → 08
# （19/20 无 skill 目录——它们的技能装载走各自路径，不纳入）
# 不纳入校验的能力（仅一个模块持有，或结构有意不同）：
#   compact（仅 06）、background（仅 08）、permission/hooks/memory/recovery/mcp/react/
#   prompt/cron/teams/protocol/autonomous/worktree/multimodal/sandbox/goal（演进中，各模块自有形态）；
#   19/20 的 task 目录与 07 结构不同（历史分叉），同步需先做收敛改造，此处不比对。
#
# 用法：bash bin/check-capability-sync.sh
set -uo pipefail

cd "$(dirname "$0")/.."

PKG="src/main/java/com/hoppinzq/agent/capability"

# 能力名|权威源模块后缀|应一致的模块后缀列表（空格分隔）
RULES=(
    "todo|03-todo|04-subagent 05-skill"
    "subagent|04-subagent|05-skill 06-compact 07-task 08-background 09-permission 10-hooks 16-cron 17-teams 18-protocols 19-autonomous 20-worktree"
    "skill|05-skill|06-compact 07-task 08-background 09-permission 10-hooks 16-cron 17-teams 18-protocols 21-comprehensive 24-harness"
    "task|07-task|08-background"
)

drift=0
for rule in "${RULES[@]}"; do
    IFS='|' read -r cap auth targets <<< "$rule"
    ref="$PKG/$cap"
    if [ ! -d "hoppinzq-module-agent-$auth/$ref" ]; then
        echo "权威源目录不存在: hoppinzq-module-agent-$auth/$ref"
        drift=$((drift + 1))
        continue
    fi
    for target in $targets; do
        dir="hoppinzq-module-agent-$target/$ref"
        if [ ! -d "$dir" ]; then
            echo "缺失  $dir（权威源: $auth）"
            drift=$((drift + 1))
            continue
        fi
        diffs=$(diff -rq "hoppinzq-module-agent-$auth/$ref" "$dir" 2>/dev/null | wc -l)
        if [ "$diffs" -gt 0 ]; then
            diff -rq "hoppinzq-module-agent-$auth/$ref" "$dir" 2>/dev/null | head -10 | sed "s/^/漂移  [$cap] /"
            drift=$((drift + diffs))
        fi
    done
done

if [ "$drift" -gt 0 ]; then
    echo ""
    echo "[FAIL] 发现 $drift 处能力包漂移。请以各能力权威源同步（见脚本头部清单），或确认该模块有意偏离。"
    exit 1
fi
echo "[OK] 能力包同步校验通过"
