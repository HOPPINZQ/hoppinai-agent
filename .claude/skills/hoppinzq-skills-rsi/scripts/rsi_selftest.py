#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rsi_selftest.py — hoppinzq-skills-rsi 的确定性自测（纯标准库，不联网、不启动子代理）。

用临时项目 + 合成 Claude Code 转录 JSONL 真跑 rsi.py 的：
  scan（两类 skill 调用）/ 脱敏 / 自跳过 / report / doctor /
  propose / snapshot / rollback / decide 全流程。

用法： python rsi_selftest.py
退出码：0 = 全部通过；1 = 有失败项。
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
RSI = HERE / "rsi.py"
FAILS = []


def check(desc, cond, detail=""):
    if cond:
        print("✓ %s" % desc)
    else:
        FAILS.append(desc)
        print("✗ %s" % desc)
        if detail:
            for line in str(detail).rstrip().splitlines()[-12:]:
                print("    " + line)


def run(args, env, cwd=None):
    p = subprocess.run([sys.executable, str(RSI)] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env, cwd=cwd)
    return p.returncode, (p.stdout or ""), (p.stderr or "")


def write(p, text):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def build_fixture():
    td = Path(tempfile.mkdtemp(prefix="rsi-selftest-"))
    proj = td / "proj"
    demo = proj / ".claude" / "skills" / "hoppinzq-demo"
    write(demo / "SKILL.md", """---
name: hoppinzq-demo
description: 演示用 skill，用于 rsi_selftest 验证执行记录解析、提案与回滚流程，不触发真实业务操作。
---

# hoppinzq-demo

按说明输出一个演示结果。
""")

    # 故意有问题的 skill：缺 frontmatter、引用了不存在的文件、超过 500 行、脚本语法错、JSON 损坏
    bad = proj / ".claude" / "skills" / "hoppinzq-bad"
    write(bad / "SKILL.md", "# bad skill\n\n见 scripts/missing.py\n" + "- filler line\n" * 520)
    write(bad / "scripts" / "bad.py", "def oops(:\n    pass\n")
    write(bad / "evals" / "evals.json", "{bad")

    # 转录目录：Claude Code 的项目目录名 = 绝对路径里非字母数字换成 '-'
    trans_root = td / "transcripts"
    enc = re.sub(r"[^A-Za-z0-9]", "-", str(proj.resolve()))
    sdir = trans_root / enc
    sdir.mkdir(parents=True)

    cwd = str(proj.resolve())
    s1 = "s1-session"
    ev = []

    def entry(typ, ts, content, **kw):
        o = {"type": typ, "timestamp": ts, "cwd": cwd, "sessionId": s1, "isSidechain": False}
        if typ in ("user", "assistant"):
            o["message"] = {"role": typ, "content": content}
            if typ == "assistant":
                o["message"]["usage"] = kw.pop("usage", {"input_tokens": 10, "output_tokens": 5,
                                                         "cache_read_input_tokens": 2,
                                                         "cache_creation_input_tokens": 3})
        o.update(kw)
        ev.append(o)

    # 第 1 次 skill 执行：斜杠命令触发，2 次工具调用，其中 1 次报错（含 secret），随后用户纠正
    ev.append({"type": "user", "timestamp": "2026-12-21T10:00:00.000Z", "cwd": cwd, "sessionId": s1,
               "isSidechain": False,
               "message": {"role": "user",
                           "content": "<command-message>hoppinzq-demo</command-message>\n"
                                      "<command-name>/hoppinzq-demo</command-name>\n"
                                      "<command-args>修复 demo</command-args>"}})
    ev.append({"type": "user", "timestamp": "2026-12-21T10:00:01.000Z", "cwd": cwd, "sessionId": s1,
               "isSidechain": False,
               "message": {"role": "user",
                           "content": [{"type": "text",
                                        "text": "Base directory for this skill: %s\n\n# hoppinzq-demo" % demo}]}})
    entry("assistant", "2026-12-21T10:00:05.000Z",
          [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}])
    entry("user", "2026-12-21T10:00:06.000Z",
          [{"type": "tool_result", "tool_use_id": "t1", "content": "ok", "is_error": False}])
    entry("assistant", "2026-12-21T10:00:10.000Z",
          [{"type": "tool_use", "id": "t2", "name": "Bash", "input": {"command": "cat secret"}}])
    entry("user", "2026-12-21T10:00:11.000Z",
          [{"type": "tool_result", "tool_use_id": "t2", "is_error": True,
            "content": "Error: command failed\nDEEPSEEK_API_KEY=sk-abcdef1234567890\nAuthorization: Bearer abcdefghijklmnop"}])
    entry("assistant", "2026-12-21T10:00:20.000Z",
          [{"type": "text", "text": "脚本路径写错了，已修复。"}])
    entry("user", "2026-12-21T10:01:00.000Z", "还是不对，重来一次，路径应该是 .claude/skills/hoppinzq-demo")

    # 第 2 次 skill 执行：Skill 工具触发，正常结束，用户说「继续」
    entry("assistant", "2026-12-21T10:02:00.000Z",
          [{"type": "tool_use", "id": "sk1", "name": "Skill",
            "input": {"skill": "hoppinzq-demo", "args": "再试一次"}}])
    entry("user", "2026-12-21T10:02:01.000Z",
          [{"type": "tool_result", "tool_use_id": "sk1", "is_error": False,
            "content": "Base directory for this skill: %s" % demo}])
    entry("assistant", "2026-12-21T10:02:30.000Z", [{"type": "text", "text": "done"}])
    entry("user", "2026-12-21T10:02:40.000Z", "继续")

    # 第 3 次：rsi 自身被 Skill 工具调用 → 默认跳过
    entry("assistant", "2026-12-21T10:03:00.000Z",
          [{"type": "tool_use", "id": "sk2", "name": "Skill",
            "input": {"skill": "hoppinzq-skills-rsi", "args": "self"}}])
    entry("assistant", "2026-12-21T10:03:10.000Z", [{"type": "text", "text": "self run"}])
    entry("user", "2026-12-21T10:03:20.000Z", "结束")

    with open(sdir / (s1 + ".jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for o in ev:
            f.write(json.dumps(o, ensure_ascii=False) + "\n")

    env = dict(os.environ)
    env["RSI_CLAUDE_PROJECTS_DIR"] = str(trans_root)
    env["PYTHONIOENCODING"] = "utf-8"
    return td, proj, env


def main():
    td, proj, env = build_fixture()
    try:
        # ---------- scan ----------
        rc, out, err = run(["scan", "--project-root", str(proj), "--session", "all", "--json"], env)
        check("scan 成功退出并找到 2 条 demo 执行记录（跳过 rsi 自身）",
              rc == 0 and json.loads(out)["runs_found"] == 2 and json.loads(out)["new"] == 2,
              out + err)

        runs_file = proj / ".claude" / "rsi" / "runs.json"
        raw_runs = runs_file.read_text(encoding="utf-8")
        runs = json.loads(raw_runs)["runs"]
        runs = list(runs.values())
        demo_runs = [r for r in runs if r["skill"] == "hoppinzq-demo"]
        check("runs.json 中存在两条 hoppinzq-demo 记录", len(demo_runs) == 2, [r["id"] for r in runs])
        cmd_run = next((r for r in demo_runs if r["source"] == "command"), None)
        tool_run = next((r for r in demo_runs if r["source"] == "tool"), None)
        check("斜杠命令调用被识别（source=command，args=修复 demo）",
              cmd_run is not None and cmd_run["args"] == "修复 demo", cmd_run)
        check("工具调用被识别（source=tool，args=再试一次）",
              tool_run is not None and tool_run["args"] == "再试一次" and tool_run["tool_calls"] == 0, tool_run)
        check("第一次执行统计到 2 次工具调用与 1 次错误",
              cmd_run and cmd_run["tool_calls"] == 2 and cmd_run["error_count"] == 1
              and cmd_run["tools"].get("Bash") == 2, cmd_run)
        check("错误被归到对应工具并截到证据行",
              cmd_run and cmd_run["errors"] and cmd_run["errors"][0]["tool"] == "Bash"
              and cmd_run["errors"][0]["line"] > 0, cmd_run and cmd_run["errors"])
        check("收尾回复被记录",
              cmd_run and "脚本路径写错" in cmd_run["final_text"], cmd_run and cmd_run["final_text"])
        check("用户纠正被识别为 follow_up（user_correction）",
              cmd_run and cmd_run["follow_up"]
              and "user_correction" in cmd_run["follow_up"]["flags"]
              and cmd_run["end_reason"] == "next_user_prompt", cmd_run and cmd_run["follow_up"])
        check("第二次执行正常闭合且无纠正信号",
              tool_run and tool_run["end_reason"] == "next_user_prompt"
              and tool_run["follow_up"] and not tool_run["follow_up"]["flags"], tool_run and tool_run["follow_up"])
        check("token 统计被累加（输入/输出/缓存读）",
              cmd_run and cmd_run["tokens"]["llm_calls"] == 3 and cmd_run["tokens"]["output"] > 0
              and cmd_run["tokens"]["cache_read"] > 0, cmd_run and cmd_run["tokens"])
        check("rsi 自身执行记录默认被跳过",
              all(r["skill"] != "hoppinzq-skills-rsi" for r in runs), [r["skill"] for r in runs])
        check("运行记录中已脱敏（不含原始 API key / Bearer token）",
              "sk-abcdef1234567890" not in raw_runs and "abcdefghijklmnop" not in raw_runs
              and "[REDACTED" in raw_runs, raw_runs[:400])
        ledger = (proj / ".claude" / "rsi" / "ledger.jsonl").read_text(encoding="utf-8")
        check("ledger.jsonl 记录了 skill_run 事件且已脱敏",
              "skill_run" in ledger and "sk-abcdef1234567890" not in ledger, ledger[:300])
        check("rsi 数据目录自带 .gitignore（不被 git 跟踪）",
              (proj / ".claude" / "rsi" / ".gitignore").read_text(encoding="utf-8").strip() == "*")

        # 重跑 scan 幂等：不新增不更新
        rc2, out2, _ = run(["scan", "--project-root", str(proj), "--session", "all", "--json"], env)
        check("重复 scan 幂等（new=0, updated=0）",
              rc2 == 0 and json.loads(out2)["new"] == 0 and json.loads(out2)["updated"] == 0, out2)

        # ---------- report ----------
        rc, out, err = run(["report", "--project-root", str(proj), "--skill", "hoppinzq-demo"], env)
        check("report（markdown）包含概览、运行明细与证据路径",
              rc == 0 and "hoppinzq-demo" in out and "工具调用" in out
              and "user_correction" in out and ".jsonl:" in out, out + err)
        rc, out, err = run(["report", "--project-root", str(proj), "--format", "json"], env)
        rep = json.loads(out) if rc == 0 else {}
        check("report（json）给出 stats 与 runs",
              rc == 0 and rep.get("stats", {}).get("hoppinzq-demo", {}).get("runs") == 2,
              out[:500] + err)

        # ---------- doctor ----------
        rc, out, err = run(["doctor", "--project-root", str(proj), "--json"], env)
        data = json.loads(out) if rc == 0 else {}
        codes = {f["code"] for f in data.get("findings", [])}
        check("doctor 对好 skill 无发现、对坏 skill 报齐 5 类问题",
              rc == 0
              and not any(f["skill"] == "hoppinzq-demo" for f in data.get("findings", []))
              and {"frontmatter_missing", "missing_bundled_file", "skill_md_long",
                   "script_syntax_error", "json_invalid"} <= codes,
              sorted(codes))
        rc, out, err = run(["doctor", "--project-root", str(proj), "--skill", "hoppinzq-demo", "--json"], env)
        check("doctor --skill hoppinzq-demo 输出 0 findings",
              rc == 0 and json.loads(out)["findings"] == [], out + err)

        # ---------- propose / snapshot / rollback / decide ----------
        demo_md = proj / ".claude" / "skills" / "hoppinzq-demo" / "SKILL.md"
        original = demo_md.read_text(encoding="utf-8")
        rc, out, err = run(["propose", "--project-root", str(proj), "--skill", "hoppinzq-demo",
                            "--title", "补充失败重试说明", "--severity", "P2",
                            "--body", "## 问题\n缺失败分支。\n\n## 建议\n补充重试说明。\n",
                            "--evidence", cmd_run["id"], "--files", "SKILL.md"], env)
        props_file = proj / ".claude" / "rsi" / "proposals.json"
        props = json.loads(props_file.read_text(encoding="utf-8"))["proposals"]
        pid = next(iter(props), None)
        check("propose 生成提案文件与索引（status=proposed）",
              rc == 0 and pid and props[pid]["status"] == "proposed"
              and (proj / props[pid]["body_path"]).is_file(), out + err)

        rc, out, err = run(["snapshot", "--project-root", str(proj), "--skill", "hoppinzq-demo",
                            "--proposal", pid], env)
        props = json.loads(props_file.read_text(encoding="utf-8"))["proposals"]
        backup_rel = props[pid].get("backup")
        backup_dir = proj / backup_rel if backup_rel else None
        check("snapshot 备份并写回提案记录",
              rc == 0 and backup_rel and backup_dir and (backup_dir / "SKILL.md").read_text(encoding="utf-8") == original,
              out + err)

        # 模拟批准后的修改 → 回滚
        demo_md.write_text(original + "\n<!-- rsi selftest change -->\n", encoding="utf-8")
        rc, out, err = run(["rollback", "--project-root", str(proj), pid], env)
        props = json.loads(props_file.read_text(encoding="utf-8"))["proposals"]
        check("rollback 把 skill 恢复为快照内容",
              rc == 0 and demo_md.read_text(encoding="utf-8") == original
              and props[pid]["status"] == "rolled_back", out + err)

        rc, out, err = run(["decide", "--project-root", str(proj), pid, "--decision", "rejected",
                            "--note", "先观察"], env)
        props = json.loads(props_file.read_text(encoding="utf-8"))["proposals"]
        check("decide rejected 记录状态与备注",
              rc == 0 and props[pid]["status"] == "rejected" and props[pid]["note"] == "先观察", out + err)

        rc, out, err = run(["decide", "--project-root", str(proj), pid, "--decision", "approved",
                            "--apply", "--note", "同意", "--files", "SKILL.md",
                            "--verify", "rsi_selftest ok"], env)
        props = json.loads(props_file.read_text(encoding="utf-8"))["proposals"]
        check("decide approved --apply 记录 applied 状态、文件与验证结果",
              rc == 0 and props[pid]["status"] == "applied"
              and props[pid].get("applied_files") == ["SKILL.md"]
              and props[pid].get("verify") == "rsi_selftest ok", out + err)

        ledger = (proj / ".claude" / "rsi" / "ledger.jsonl").read_text(encoding="utf-8")
        check("ledger 记录 proposal_created / snapshot / rollback / decision",
              all(k in ledger for k in ("proposal_created", "snapshot", "rollback", "decision")),
              ledger[-500:])

        # ---------- 目标文件白名单 / 提案脱敏 / 经验库 ----------
        rc, out, err = run(["propose", "--project-root", str(proj), "--skill", "hoppinzq-demo",
                            "--title", "越界测试", "--body", "x", "--files", "../escape.md"], env)
        check("propose 拒绝 ../ 越界目标文件", rc != 0 and "非法目标文件" in err, out + err)
        rc, out, err = run(["propose", "--project-root", str(proj), "--skill", "hoppinzq-demo",
                            "--title", "脱敏测试", "--body", "日志片段 DEEPSEEK_API_KEY=sk-zzzzzzzzzzzz9999 结束"], env)
        props = json.loads(props_file.read_text(encoding="utf-8"))["proposals"]
        prop2 = [p for p in props.values() if p.get("title") == "脱敏测试"]
        body2 = (proj / prop2[0]["body_path"]).read_text(encoding="utf-8") if prop2 else ""
        check("propose 写入前对正文脱敏（不落盘密钥）",
              rc == 0 and prop2 and "sk-zzzzzzzzzzzz9999" not in body2 and "[REDACTED" in body2,
              body2[:200])

        rc, out, err = run(["lesson", "add", "--project-root", str(proj), "--skill", "hoppinzq-demo",
                            "--cue", "SKILL.md 提到的脚本路径不存在", "--lesson", "先跑 rsi.py doctor 再读源码",
                            "--evidence", cmd_run["id"], "--confidence", "high",
                            "--proposal", pid], env)
        rc2, out2, err2 = run(["lesson", "list", "--project-root", str(proj), "--skill", "hoppinzq-demo", "--json"], env)
        lessons = json.loads(out2).get("lessons", []) if rc2 == 0 else []
        check("lesson add/list 记录并检索可复用经验",
              rc == 0 and rc2 == 0 and len(lessons) == 1
              and lessons[0]["confidence"] == "high" and lessons[0]["cue"].startswith("SKILL.md"),
              out + out2 + err2)
        rc, out, err = run(["report", "--project-root", str(proj), "--skill", "hoppinzq-demo"], env)
        check("report 含经验库章节与已记录经验",
              rc == 0 and "经验库（lessons）" in out and "先跑 rsi.py doctor" in out, out[-600:])

        rc, out, err = run(["status", "--project-root", str(proj), "--json"], env)
        st = json.loads(out) if rc == 0 else {}
        rsi_home_ok = Path(st.get("rsi_home", "")).name == "rsi"
        check("status 汇总 runs / proposals / 路径",
              rc == 0 and st.get("runs") == 2 and st.get("proposals") == 2 and rsi_home_ok,
              out + err)

    finally:
        shutil.rmtree(td, ignore_errors=True)

    print("=" * 46)
    if FAILS:
        print("✗ rsi_selftest 失败 %d 项" % len(FAILS))
        for name in FAILS:
            print("  - " + name)
        return 1
    print("✓ rsi_selftest 全部通过")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.exit(main())