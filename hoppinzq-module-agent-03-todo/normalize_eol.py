import hashlib
import pathlib

root = pathlib.Path(r"D:\ai\hoppinai-agent\hoppinai-agent")
mods = ["01-baseloop", "02-tooluse", "03-todo", "04-subagent", "05-skill",
        "06-compact", "07-task", "08-background", "09-permission", "10-hooks",
        "11-memory", "12-errorrecovery", "13-mcp", "14-react", "15-sysprompt",
        "16-cron", "17-teams", "18-protocols", "19-autonomous", "20-worktree",
        "21-comprehensive", "22-multimodal", "23-sandbox", "24-harness", "25-goaloop"]
rel = "src/main/java/com/hoppinzq/agent/base/ZQAgent.java"

# 以 01 为基准（CRLF），把落单的 LF 版本归一化
base = (root / "hoppinzq-module-agent-01-baseloop" / rel).read_bytes()
base_lf = base.replace(b"\r\n", b"\n")

for m in mods:
    p = root / f"hoppinzq-module-agent-{m}" / rel
    b = p.read_bytes()
    if b != base:
        p.write_bytes(base)          # 统一为字节完全一致
        print(f"[归一] {m}  {len(b)} -> {len(base)} 字节")

print("\n=== 归一后指纹 ===")
groups = {}
for m in mods:
    b = (root / f"hoppinzq-module-agent-{m}" / rel).read_bytes()
    groups.setdefault(hashlib.md5(b).hexdigest()[:12], []).append(m)
for h, ms in groups.items():
    print(f"  md5={h}  出现 {len(ms)} 次  ({len((root / f'hoppinzq-module-agent-{ms[0]}' / rel).read_bytes())} 字节)")
