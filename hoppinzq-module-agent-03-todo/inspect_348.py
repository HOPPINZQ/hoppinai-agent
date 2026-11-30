import pathlib

root = pathlib.Path(r"D:\ai\hoppinai-agent\hoppinai-agent")
mods = ["01-baseloop", "02-tooluse", "03-todo", "04-subagent",
        "05-skill", "06-compact", "07-task", "08-background"]

for m in mods:
    p = root / f"hoppinzq-module-agent-{m}" / "src/main/java/com/hoppinzq/agent/base/ZQAgent.java"
    lines = p.read_text(encoding="utf-8").splitlines()
    print(f"--- {m}  (总 {len(lines)} 行) ---")
    start = 344
    for i in range(start, min(start + 14, len(lines) + 1)):
        mark = ""
        if "invokeTool" in lines[i - 1]:
            mark = "   <== 签名"
        if "tool.invoke(" in lines[i - 1]:
            mark = "   <== 修复点"
        print(f"{i:>4}: {lines[i-1]}{mark}")
    print()
