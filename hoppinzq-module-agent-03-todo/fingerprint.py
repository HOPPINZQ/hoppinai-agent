import hashlib
import pathlib
import subprocess

root = pathlib.Path(r"D:\ai\hoppinai-agent\hoppinai-agent")
mods = ["01-baseloop", "02-tooluse", "03-todo", "04-subagent", "05-skill",
        "06-compact", "07-task", "08-background", "09-permission", "10-hooks",
        "11-memory", "12-errorrecovery", "13-mcp", "14-react", "15-sysprompt",
        "16-cron", "17-teams", "18-protocols", "19-autonomous", "20-worktree",
        "21-comprehensive", "22-multimodal", "23-sandbox", "24-harness", "25-goaloop"]

rel = "src/main/java/com/hoppinzq/agent/base/ZQAgent.java"


def git_show(m):
    path = f"hoppinzq-module-agent-{m}/{rel}"
    try:
        return subprocess.run(["git", "show", f"HEAD:{path}"],
                              cwd=root, capture_output=True, check=True).stdout
    except subprocess.CalledProcessError:
        return None


print("=== HEAD 版本（修复前）ZQAgent.java 字节级指纹 ===")
before = {}
for m in mods:
    b = git_show(m)
    if b is None:
        print(f"{m:<18} 无记录")
        continue
    h = hashlib.md5(b).hexdigest()[:12]
    before.setdefault(h, []).append(m)
for h, ms in before.items():
    print(f"  md5={h}  size={len(git_show(ms[0])):>6}  出现 {len(ms):>2} 次: {', '.join(ms)}")

print()
print("=== 原始 348-349 行内容（HEAD）===")
b = git_show("03-todo").decode("utf-8")
lines = b.splitlines()
for i in (348, 349):
    print(f"{i}: {lines[i-1]}")

print()
print("=== 工作区版本（修复后）字节级指纹 ===")
after = {}
for m in mods:
    p = root / f"hoppinzq-module-agent-{m}" / rel
    b = p.read_bytes()
    h = hashlib.md5(b).hexdigest()[:12]
    after.setdefault(h, []).append(m)
for h, ms in after.items():
    print(f"  md5={h}  size={len((root / f'hoppinzq-module-agent-{ms[0]}' / rel).read_bytes()):>6}  出现 {len(ms):>2} 次: {', '.join(ms)}")
