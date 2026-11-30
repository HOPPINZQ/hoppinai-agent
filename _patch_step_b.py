# -*- coding: utf-8 -*-
# Step B：安全加固 + 静默开关
# B1 DANGEROUS_COMMANDS 补 Windows 条目，且改为小写比较（24 份 Tools.java）
#    23 的 StaticAnalyzer 补 Windows 规则
# B2 队友工具表补 glob（19/20/21/24）
# B3 QUIET_ENABLE：AIConstants ×25 + 内核 ZQAgent 工具噪声打印 + SubAgentRunner ×12

import glob, os

def load(p):
    raw = open(p, "rb").read()
    text = raw.decode("utf-8")
    return text, ("\r\n" if "\r\n" in text else "\n")

def save(p, text):
    open(p, "wb").write(text.encode("utf-8"))

def patch(p, old, new, must=True):
    text, eol = load(p)
    o, n = old.replace("\n", eol), new.replace("\n", eol)
    c = text.count(o)
    if c != 1:
        print("  SKIP(%d) %s" % (c, p))
        if must:
            raise AssertionError(p)
        return False
    save(p, text.replace(o, n, 1))
    return True

# ---------- B1：黑名单 ----------
OLD_LIST = """    private static final String[] DANGEROUS_COMMANDS = {
            "rm -rf /", "sudo", "shutdown", "reboot", "> /dev/"
    };"""
NEW_LIST = """    private static final String[] DANGEROUS_COMMANDS = {
            "rm -rf /", "sudo", "shutdown", "reboot", "> /dev/",
            // Windows 等价命令（原先只有 Unix 条目，Windows 上黑名单几乎为空）
            "rd /s /q c:", "rmdir /s /q c:", "del /f /s /q c:", "remove-item -recurse c:",
            "format c:", "format d:", "format e:", "diskpart", "reg delete hklm"
    };"""
OLD_CHECK = """            // 危险命令黑名单：命中直接拦截，不执行
            for (String dangerous : DANGEROUS_COMMANDS) {
                if (command.contains(dangerous)) {
                    return "Error: Dangerous command blocked";
                }
            }"""
NEW_CHECK = """            // 危险命令黑名单：命中直接拦截，不执行（统一小写比较，避免 Rd /S /Q C: 这类大小写绕过）
            String commandLower = command.toLowerCase();
            for (String dangerous : DANGEROUS_COMMANDS) {
                if (commandLower.contains(dangerous)) {
                    return "Error: Dangerous command blocked";
                }
            }"""
n = 0
for p in sorted(glob.glob("hoppinzq-module-agent-[0-9][0-9]-*/src/main/java/com/hoppinzq/agent/tool/Tools.java")):
    if patch(p, OLD_LIST, NEW_LIST, must=False):
        patch(p, OLD_CHECK, NEW_CHECK)
        n += 1
print("B1 Tools.java 黑名单加固:", n)

# 23 的 StaticAnalyzer：补 Windows 规则
SA = "hoppinzq-module-agent-23-sandbox/src/main/java/com/hoppinzq/agent/capability/sandbox/StaticAnalyzer.java"
patch(SA,
"""        // rm -rf /usr, /var, /boot, /lib
        add("rm-system-dirs", "rm\\\\s+-rf\\\\s+/(usr|var|boot|lib|lib64|bin|sbin|etc|root|home)(/|\\\\s|$)",
                "尝试 rm -rf 系统关键目录");""",
"""        // rm -rf /usr, /var, /boot, /lib
        add("rm-system-dirs", "rm\\\\s+-rf\\\\s+/(usr|var|boot|lib|lib64|bin|sbin|etc|root|home)(/|\\\\s|$)",
                "尝试 rm -rf 系统关键目录");
        // ===== Windows 等价命令 =====
        // rd/rmdir /s /q 盘符根（递归强制删除整个盘）
        add("rd-drive-root", "\\\\b(rd|rmdir)\\\\s+(/s\\\\s+)?(/q\\\\s+)?[a-z]:\\\\s*(\\\\||&|$)",
                "尝试递归强制删除整个盘符");
        // del /f /s /q 盘符根
        add("del-drive-root", "\\\\bdel\\\\s+([^|&]*\\\\s)?[a-z]:\\\\s*(\\\\||&|$)",
                "尝试强制删除整个盘符");
        // format X:
        add("format-drive", "\\\\bformat\\\\s+[a-z]:", "尝试格式化磁盘");
        // diskpart
        add("diskpart", "\\\\bdiskpart\\\\b", "尝试使用 diskpart 操作磁盘");
        // reg delete HKLM
        add("reg-delete-hklm", "\\\\breg\\\\s+delete\\\\s+.*hklm", "尝试删除系统注册表项");
        // Remove-Item -Recurse C:\\
        add("remove-item-drive-root", "remove-item\\\\s+[^|;&]*-recurse\\\\s+[a-z]:\\\\\\\\?\\\\s*$",
                "尝试递归删除整个盘符（PowerShell）");""")
print("B1 StaticAnalyzer Windows 规则已补")

# ---------- B2：队友工具表补 glob ----------
for name, p in [("19", "hoppinzq-module-agent-19-autonomous/src/main/java/com/hoppinzq/agent/AgentAutonomous.java"),
                ("20", "hoppinzq-module-agent-20-worktree/src/main/java/com/hoppinzq/agent/AgentWorktree.java")]:
    patch(p, "                BashDefinition, ReadFileDefinition, WriteFileDefinition));",
             "                BashDefinition, ReadFileDefinition, GlobDefinition, WriteFileDefinition));")
    print("B2", name, "teammateTools + glob")
for name, p in [("21", "hoppinzq-module-agent-21-comprehensive/src/main/java/com/hoppinzq/agent/AgentComprehensive.java"),
                ("24", "hoppinzq-module-agent-24-harness/src/main/java/com/hoppinzq/agent/AgentHarness.java")]:
    patch(p, "        teammateTools.add(ToolDefinition.ReadFileDefinition);",
             "        teammateTools.add(ToolDefinition.ReadFileDefinition);\n        teammateTools.add(ToolDefinition.GlobDefinition);")
    print("B2", name, "teammateTools + glob")

# ---------- B3：QUIET_ENABLE ----------
mods = sorted(glob.glob("hoppinzq-module-agent-[0-9][0-9]-*"))
assert len(mods) == 25
for m in mods:
    p = m + "/src/main/java/com/hoppinzq/agent/constant/AIConstants.java"
    text, eol = load(p)
    if "QUIET_ENABLE" in text:
        continue
    li = next(i for i, l in enumerate(text.split(eol)) if "public static final Boolean LOG_ENABLE" in l or "public static final boolean LOG_ENABLE" in l)
    lines = text.split(eol)
    lines[li+1:li+1] = [
        "//是否静默：true 时不打印工具调用/结果/拦截等过程噪声（只保留 AI 回复、错误与警告）。",
        "//跑长任务/批处理时开启；教学演示保持 false 以便看到循环内部。",
        "public static final boolean QUIET_ENABLE = false;",
    ]
    save(p, eol.join(lines))
print("B3 AIConstants.QUIET_ENABLE x25")

# 内核 ZQAgent：只静默"过程噪声"（工具调用/结果/拦截），AI 回复与错误保留
ZQ = "hoppinzq-module-agent-06-compact/src/main/java/com/hoppinzq/agent/base/ZQAgent.java"
BS = chr(92)
patch(ZQ, '                System.out.printf("拦截: %s%n", intercepted);',
          '                if (!QUIET_ENABLE) {\n                    System.out.printf("拦截: %s%n", intercepted);\n                }')
patch(ZQ, '            System.out.printf("' + BS + 'u001b[96m工具' + BS + 'u001b[0m: %s(%s)%n", toolName, arguments);',
          '            if (!QUIET_ENABLE) {\n                System.out.printf("' + BS + 'u001b[96m工具' + BS + 'u001b[0m: %s(%s)%n", toolName, arguments);\n            }')
patch(ZQ, '                    System.out.printf("' + BS + 'u001b[92m结果' + BS + 'u001b[0m: %s%n", toolResult);',
          '                    if (!QUIET_ENABLE) {\n                        System.out.printf("' + BS + 'u001b[92m结果' + BS + 'u001b[0m: %s%n", toolResult);\n                    }')
for m in mods:
    if "06-compact" not in m:
        open(m + "/src/main/java/com/hoppinzq/agent/base/ZQAgent.java", "wb").write(open(ZQ, "rb").read())
print("B3 内核 ZQAgent 静默开关 x25")

# SubAgentRunner ×12：同样静默（子）工具/结果
SUB = ["04-subagent","05-skill","06-compact","07-task","08-background","09-permission","10-hooks",
       "16-cron","17-teams","18-protocols","19-autonomous","20-worktree"]
for name in SUB:
    p = "hoppinzq-module-agent-" + name + "/src/main/java/com/hoppinzq/agent/capability/subagent/SubAgentRunner.java"
    text, eol = load(p)
    text = text.replace("import static com.hoppinzq.agent.constant.AIConstants.MAX_TOKENS;",
                        "import static com.hoppinzq.agent.constant.AIConstants.MAX_TOKENS;\nimport static com.hoppinzq.agent.constant.AIConstants.QUIET_ENABLE;".replace("\n", eol), 1)
    save(p, text)
    patch(p, '                System.out.printf("' + BS + 'u001b[96m（子）工具' + BS + 'u001b[0m: %s(%s)%n", call.getName(), call.getArgumentsJson());',
              '                if (!QUIET_ENABLE) {\n                    System.out.printf("' + BS + 'u001b[96m（子）工具' + BS + 'u001b[0m: %s(%s)%n", call.getName(), call.getArgumentsJson());\n                }')
    patch(p, '                System.out.printf("' + BS + 'u001b[92m（子）结果' + BS + 'u001b[0m: %s%n", result);',
              '                if (!QUIET_ENABLE) {\n                    System.out.printf("' + BS + 'u001b[92m（子）结果' + BS + 'u001b[0m: %s%n", result);\n                }')
print("B3 SubAgentRunner 静默开关 x12")
