#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hoppinzq-skills-rsi CLI：复盘其它 skill 的真实执行记录，产出改进提案。

子命令：
  scan      解析 Claude Code 会话转录（~/.claude/projects/<project>/<session>.jsonl），
            提取 skill 执行记录（两类调用：/skill 斜杠命令与 Skill 工具调用）
  report    汇总执行记录、静态体检与提案，输出 Markdown 或 JSON
  doctor    静态体检：frontmatter / 引用文件 / 体量 / 脚本语法 / JSON 合法性
  propose   登记改进提案（只写 .claude/rsi/proposals/，不动目标 skill）
  decide    记录用户决策（approved / rejected / wontfix / deferred），可带 --apply
  snapshot  修改前备份目标 skill 到 .claude/rsi/backups/
  rollback  从备份恢复目标 skill
  status    显示数据路径与统计

边界：
  - 只依赖 Python 标准库，不联网；
  - 只读会话转录与 .claude/skills；任何对 skill 文件的修改都必须由用户批准后由
    Claude 执行（本脚本的 propose/decide/snapshot/rollback 都不直接改 skill 内容，
    rollback 是用户批准流程里的恢复动作）；
  - 运行时数据落在 <项目>/.claude/rsi/，自带 .gitignore 不污染仓库；
  - 所有写入运行记录的文本先经过 redact()，不落盘 API key / token。
"""

import argparse
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SELF_SKILL = "hoppinzq-skills-rsi"
RSI_REL = Path(".claude") / "rsi"
SKILLS_REL = Path(".claude") / "skills"
VERSION = 1

# ------------------------------------------------------------------ 基础工具


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_ts(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def seconds_between(a, b):
    if a is None or b is None:
        return 0.0
    return round(max(0.0, (b - a).total_seconds()), 1)


def find_project_root(start):
    p = Path(start).expanduser().resolve()
    for cand in [p, *p.parents]:
        if (cand / ".git").exists() or (cand / ".claude").is_dir():
            return cand
    return p


def project_root(arg):
    if arg:
        return Path(arg).expanduser().resolve()
    return find_project_root(Path.cwd())


def rsi_home(root):
    return Path(root) / RSI_REL


def ensure_rsi(root):
    home = rsi_home(root)
    (home / "proposals").mkdir(parents=True, exist_ok=True)
    (home / "backups").mkdir(parents=True, exist_ok=True)
    gi = home / ".gitignore"
    if not gi.exists():
        gi.write_text("*\n", encoding="utf-8")
    return home


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-" + str(os.getpid()))
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def append_ledger(root, event):
    home = ensure_rsi(root)
    event = dict(event)
    event.setdefault("ts", now_iso())
    with open(home / "ledger.jsonl", "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def rel_to(root, path):
    try:
        return str(Path(path).resolve().relative_to(Path(root).resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


# ------------------------------------------------------------------ 脱敏与截断

SECRET_RULES = [
    # 环境变量/配置式：DEEPSEEK_API_KEY=xxx / API_KEY: xxx / password=xxx
    (re.compile(r"(?i)\b([A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD)\s*[=:]\s*)(?:\"[^\"]*\"|'[^']*'|\S+)"),
     r"\1[REDACTED]"),
    # Bearer token（必须先于后面的通用 key: value 规则，否则只吃掉 "Bearer" 一词）
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{8,}"), "Bearer [REDACTED]"),
    (re.compile(r"(?i)\b((?:api[_-]?key|secret|token|password|passwd)\s*[:=]\s*)([\"']?)([^\s\"']{6,})\2"),
     r"\1\2[REDACTED]\2"),
    (re.compile(r"(?i)\b(Authorization\s*[:=]\s*)(?!Bearer\b)([^\s\"']{4,})"), r"\1[REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"), "[REDACTED_KEY]"),
]


def redact(text):
    if text is None:
        return ""
    s = str(text)
    for pat, repl in SECRET_RULES:
        s = pat.sub(repl, s)
    return s


def snippet(text, limit=240):
    s = redact(text)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > limit:
        s = s[: limit - 1] + "…"
    return s


# ------------------------------------------------------------------ 转录定位

def claude_projects_dir():
    env = os.environ.get("RSI_CLAUDE_PROJECTS_DIR")
    if env:
        return Path(env).expanduser().resolve()
    return Path.home() / ".claude" / "projects"


def encode_cwd(path):
    # Claude Code 的项目目录名：绝对路径里非字母数字字符逐个换成 '-'
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def same_path(a, b):
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def transcript_cwd_matches(file, root):
    try:
        with open(file, "r", encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f):
                if i > 400:
                    break
                if '"cwd"' not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                cwd = o.get("cwd")
                if isinstance(cwd, str) and same_path(cwd, root):
                    return True
    except OSError:
        pass
    return False


def transcript_dir_for(root):
    base = claude_projects_dir()
    enc = base / encode_cwd(root)
    if enc.is_dir():
        return enc
    # 路径编码规则变化时兜底：按转录里的 cwd 字段找
    if base.is_dir():
        try:
            for d in sorted(base.iterdir()):
                if not d.is_dir():
                    continue
                files = sorted(d.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
                if files and transcript_cwd_matches(files[0], root):
                    return d
        except OSError:
            pass
    return enc


def select_transcripts(root, session="latest", explicit=None):
    if explicit:
        p = Path(explicit).expanduser()
        return [p] if p.is_file() else []
    d = transcript_dir_for(root)
    if not d.is_dir():
        return []
    files = sorted(d.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        return []
    if session == "all":
        return files
    if session == "latest":
        return [files[0]]
    for f in files:
        if f.stem == session or f.stem.startswith(session):
            return [f]
    return []


def skill_dirs(root, scope="project"):
    """已知 skill：项目 .claude/skills + （scope=all 时）用户 ~/.claude/skills。"""
    found = {}
    pd = Path(root) / SKILLS_REL
    if pd.is_dir():
        for d in sorted(pd.iterdir()):
            if d.is_dir() or d.is_symlink():
                found[d.name] = d
    if scope == "all":
        ud = Path.home() / ".claude" / "skills"
        if ud.is_dir():
            try:
                for d in sorted(ud.iterdir()):
                    if (d.is_dir() or d.is_symlink()) and d.name not in found:
                        found[d.name] = d
            except OSError:
                pass
    return found


# ------------------------------------------------------------------ 转录解析

CMD_NAME_RE = re.compile(r"<command-name>/\s*([^<\s]+)\s*</command-name>")
CMD_ARGS_RE = re.compile(r"<command-args>(.*?)</command-args>", re.S)
SKILL_BODY_PREFIX = "Base directory for this skill:"
CORRECTION_RE = re.compile(
    r"不对|错了|有问题|不行|失败|没成功|报错|异常|重来|重新|不要|别再|不是|漏了|少了|搞错|为什么|怎么还|没生效|修复一下|"
    r"\bfix\b|\bwrong\b|\bredo\b|\bfailed\b|\bbroken\b|\bagain\b",
    re.I,
)
INTERRUPT_RE = re.compile(r"Request interrupted by user|interrupted by user", re.I)


def blocks_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, str):
                parts.append(b)
            elif isinstance(b, dict):
                if b.get("type") == "text":
                    parts.append(b.get("text") or "")
                elif b.get("type") == "tool_result":
                    parts.append(blocks_text(b.get("content")))
                elif "content" in b:
                    parts.append(blocks_text(b.get("content")))
        return "\n".join(p for p in parts if p)
    if isinstance(content, dict):
        return blocks_text(content.get("content"))
    return ""


class RunAcc:
    def __init__(self, skill, args, source, line, ts, transcript, session):
        self.skill = skill
        self.args = snippet(args, 200) if args else ""
        self.source = source
        self.line = line
        self.started = ts.isoformat() if isinstance(ts, datetime) else (ts or "")
        self.transcript = str(transcript)
        self.session = session
        self.tools = {}
        self.tool_calls = 0
        self.tool_names = {}
        self.error_count = 0
        self.errors = []
        self.last_text = ""
        self.follow_up = None
        self.end_reason = "eof"
        self.ended = self.started
        self.tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_creation": 0, "llm_calls": 0}
        self._start_dt = ts if isinstance(ts, datetime) else None
        self._last_dt = self._start_dt

    def touch(self, ts):
        if isinstance(ts, datetime):
            if self._last_dt is None or ts > self._last_dt:
                self._last_dt = ts
            if self._start_dt is None:
                self._start_dt = ts

    def add_tool(self, name, tool_id, ts):
        self.touch(ts)
        self.tools[name] = self.tools.get(name, 0) + 1
        self.tool_calls += 1
        if tool_id:
            self.tool_names[tool_id] = name

    def add_usage(self, usage):
        if not isinstance(usage, dict):
            return
        self.tokens["input"] += int(usage.get("input_tokens") or 0)
        self.tokens["output"] += int(usage.get("output_tokens") or 0)
        self.tokens["cache_read"] += int(usage.get("cache_read_input_tokens") or 0)
        self.tokens["cache_creation"] += int(usage.get("cache_creation_input_tokens") or 0)
        self.tokens["llm_calls"] += 1

    def add_error(self, tool, line, text, ts):
        self.touch(ts)
        self.error_count += 1
        if len(self.errors) < 20:
            self.errors.append({"tool": tool, "line": line, "snippet": snippet(text, 240)})

    def close(self, reason, ts, follow_up_text=None, follow_up_line=None):
        self.touch(ts)
        self.end_reason = reason
        if isinstance(self._last_dt, datetime):
            self.ended = self._last_dt.isoformat()
        if follow_up_text is not None:
            self.follow_up = {
                "text": snippet(follow_up_text, 240),
                "line": follow_up_line,
                "flags": [],
            }
            if INTERRUPT_RE.search(follow_up_text):
                self.follow_up["flags"].append("user_interrupted")
            if CORRECTION_RE.search(follow_up_text):
                self.follow_up["flags"].append("user_correction")

    def to_dict(self):
        flags = []
        if self.error_count:
            flags.append("tool_error")
        if self.follow_up:
            flags.extend(self.follow_up.get("flags") or [])
        if self.end_reason == "eof":
            flags.append("window_open")
        duration = seconds_between(self._start_dt, self._last_dt)
        # id 用开始时间戳而不是行号：Claude Code 压缩上下文时会重写转录文件，行号会漂移
        stamp = self._start_dt.strftime("%Y%m%dT%H%M%S") if self._start_dt else "L%d" % self.line
        return {
            "id": "R-%s-%s" % (self.session[:8], stamp),
            "skill": self.skill,
            "args": self.args,
            "source": self.source,
            "line": self.line,
            "session": self.session,
            "transcript": self.transcript,
            "started": self.started,
            "ended": self.ended,
            "duration_s": duration,
            "status": "completed" if self.end_reason != "eof" else "open",
            "end_reason": self.end_reason,
            "tools": dict(sorted(self.tools.items(), key=lambda kv: (-kv[1], kv[0]))),
            "tool_calls": self.tool_calls,
            "error_count": self.error_count,
            "errors": self.errors,
            "final_text": self.last_text,
            "follow_up": self.follow_up,
            "tokens": self.tokens,
            "flags": flags,
        }


def parse_transcript(path, known, include_self=False):
    """流式解析一个转录文件，返回 skill 执行记录列表（按调用顺序）。"""
    path = Path(path)
    session = path.stem
    runs = []
    open_runs = []

    def close_all(reason, ts, follow_text=None, follow_line=None):
        nonlocal open_runs
        for r in open_runs:
            r.close(reason, ts, follow_text, follow_line)
            runs.append(r)
        open_runs = []

    def is_known_skill(name):
        return name in known

    try:
        fh = open(path, "r", encoding="utf-8", errors="replace")
    except OSError:
        return runs

    with fh:
        for lineno, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if o.get("isSidechain"):
                continue
            t = o.get("type")
            ts = parse_ts(o.get("timestamp"))

            if t == "user":
                content = (o.get("message") or {}).get("content")
                # 1) tool_result 条目（可能是 list，里面全是 tool_result）
                if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                    for b in content:
                        if not (isinstance(b, dict) and b.get("type") == "tool_result"):
                            continue
                        is_err = bool(b.get("is_error"))
                        for r in open_runs:
                            r.touch(ts)
                        if is_err:
                            res_txt = blocks_text(b.get("content"))
                            tid = b.get("tool_use_id")
                            for r in open_runs:
                                r.add_error(r.tool_names.get(tid, "?"), lineno, res_txt, ts)
                    continue

                if isinstance(content, str):
                    text = content
                elif isinstance(content, list):
                    text = "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
                else:
                    text = ""
                if not text.strip():
                    continue

                # 2) 斜杠命令调用（<command-name>/skill</command-name>）
                if "<command-name>" in text:
                    close_all("next_user_prompt", ts, None, lineno)
                    for m in CMD_NAME_RE.finditer(text):
                        name = m.group(1).strip()
                        if not is_known_skill(name) and name != SELF_SKILL:
                            continue
                        if name == SELF_SKILL and not include_self:
                            continue
                        am = CMD_ARGS_RE.search(text)
                        args = am.group(1).strip() if am else ""
                        r = RunAcc(name, args, "command", lineno, ts, path, session)
                        open_runs.append(r)
                    continue

                # 3) skill 正文注入（Base directory for this skill: ...）不算用户轮次
                if text.startswith(SKILL_BODY_PREFIX):
                    continue
                # 4) 本地命令输出等：忽略
                if text.startswith("<local-command-stdout>") or text.startswith("<local-command-stderr>"):
                    continue
                # 5) 真正的用户输入：关闭已有窗口并记录 follow_up
                close_all("next_user_prompt", ts, text, lineno)
                continue

            if t == "assistant":
                msg = o.get("message") or {}
                content = msg.get("content")
                usage = msg.get("usage")
                # 先给已经打开的 run 记 token（本次调用属于旧上下文）
                if usage and open_runs:
                    for r in open_runs:
                        r.touch(ts)
                        r.add_usage(usage)
                if not isinstance(content, list):
                    continue
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        name = b.get("name") or ""
                        if name == "Skill":
                            inp = b.get("input") or {}
                            skill = str(inp.get("skill") or "").strip()
                            args = str(inp.get("args") or "")
                            # Skill 调用本身算旧 run 的一次工具调用
                            for r in open_runs:
                                r.add_tool(name, b.get("id"), ts)
                            if not skill:
                                continue
                            if skill == SELF_SKILL and not include_self:
                                continue
                            r = RunAcc(skill, args, "tool", lineno, ts, path, session)
                            open_runs.append(r)
                            continue
                        for r in open_runs:
                            r.add_tool(name, b.get("id"), ts)
                    elif b.get("type") == "text":
                        txt = (b.get("text") or "").strip()
                        if txt:
                            for r in open_runs:
                                r.touch(ts)
                                r.last_text = snippet(txt, 400)
                continue

    close_all("eof", None, None, None)
    return [r.to_dict() for r in runs]


# ------------------------------------------------------------------ runs 合并


def runs_path(root):
    return rsi_home(root) / "runs.json"


def load_runs(root):
    data = read_json(runs_path(root), {"version": VERSION, "runs": {}})
    runs = data.get("runs") if isinstance(data, dict) else {}
    return runs if isinstance(runs, dict) else {}


def run_signature(r):
    return (r.get("status"), r.get("end_reason"), r.get("tool_calls"), r.get("error_count"), tuple(r.get("flags") or []))


def cmd_scan(a):
    root = project_root(a.project_root)
    ensure_rsi(root)
    known = set(skill_dirs(root, "all").keys())
    files = select_transcripts(root, a.session, a.transcript)
    if not files:
        msg = {
            "ok": False,
            "error": "找不到会话转录（可传 --transcript 或 --session all）",
            "transcripts_dir": str(transcript_dir_for(root)),
            "project_root": str(root),
        }
        if a.json:
            print(json.dumps(msg, ensure_ascii=False, indent=2))
        else:
            print("scanned 0 sessions (no transcript found): %s" % msg["transcripts_dir"])
        return 1

    existing = load_runs(root)
    new_count = updated_count = found_runs = 0
    sessions = []
    for f in files:
        found = parse_transcript(f, known, include_self=a.include_self)
        found_runs += len(found)
        sessions.append({"session": f.stem, "path": str(f), "runs": len(found)})
        for r in found:
            rid = r["id"]
            old = existing.get(rid)
            r["scanned_at"] = now_iso()
            if old is None:
                existing[rid] = r
                new_count += 1
                append_ledger(root, {"event": "skill_run", "id": rid, "skill": r["skill"],
                                     "status": r["status"], "flags": r["flags"],
                                     "tool_calls": r["tool_calls"], "error_count": r["error_count"]})
            else:
                if run_signature(old) != run_signature(r) or old.get("ended") != r.get("ended"):
                    updated_count += 1
                    existing[rid] = r
                    append_ledger(root, {"event": "skill_run_updated", "id": rid, "skill": r["skill"],
                                         "status": r["status"], "flags": r["flags"],
                                         "tool_calls": r["tool_calls"], "error_count": r["error_count"]})
                else:
                    # 内容未变：只刷新扫描时间，不刷屏账本
                    old["scanned_at"] = r["scanned_at"]
                    existing[rid] = old
    write_json(runs_path(root), {"version": VERSION, "updated": now_iso(), "runs": existing})
    state = read_json(rsi_home(root) / "state.json", {}) or {}
    state["last_scan"] = now_iso()
    state["last_sessions"] = sessions
    write_json(rsi_home(root) / "state.json", state)

    out = {"ok": True, "scanned_sessions": len(files), "runs_found": found_runs,
           "new": new_count, "updated": updated_count, "total_stored": len(existing),
           "sessions": sessions, "project_root": str(root)}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print("scanned %d session(s), runs=%d (new=%d, updated=%d, stored=%d)"
              % (len(files), found_runs, new_count, updated_count, len(existing)))
        for s in sessions:
            print("  %s  runs=%d" % (s["session"], s["runs"]))
    return 0


# ------------------------------------------------------------------ 静态体检（doctor）

PATH_TOKEN_RE = re.compile(
    r"(?<![\w/.-])((?:scripts|references|assets)/[A-Za-z0-9_./-]+\.(?:py|md|json|js|mjs|ts|css|html|txt|sh|yaml|yml|webp|png|svg))"
)


def parse_frontmatter(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for i in range(1, min(len(lines), 80)):
        if lines[i].strip() == "---":
            body = "\n".join(lines[1:i])
            fm = {}
            key = None
            for ln in body.splitlines():
                m = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", ln)
                if m:
                    key = m.group(1)
                    val = m.group(2).strip()
                    fm[key] = "" if val in (">", "|", ">-", "|-") else val
                elif key and ln.startswith((" ", "\t")):
                    fm[key] = (fm[key] + " " + ln.strip()).strip()
            return fm
    return None


def doctor_skill(name, sdir):
    findings = []

    def add(code, severity, message, file="SKILL.md"):
        findings.append({"skill": name, "code": code, "severity": severity, "file": file, "message": message})

    if sdir.is_symlink() and not sdir.exists():
        add("broken_symlink", "P1", "skill 目录是失效的符号链接：%s" % sdir, file="")
        return findings
    md = sdir / "SKILL.md"
    if not md.is_file():
        add("missing_skill_md", "P1", "缺少 SKILL.md")
        return findings
    try:
        text = md.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        add("unreadable_skill_md", "P1", "SKILL.md 无法读取：%s" % e)
        return findings

    fm = parse_frontmatter(text)
    if fm is None:
        add("frontmatter_missing", "P1", "SKILL.md 缺少 YAML frontmatter（--- name/description ---）")
    else:
        if not fm.get("name"):
            add("frontmatter_missing", "P1", "frontmatter 缺少 name")
        elif fm.get("name") != name:
            add("name_mismatch", "P2", "frontmatter name=%r 与目录名 %r 不一致" % (fm.get("name"), name))
        desc = fm.get("description") or ""
        if not desc.strip():
            add("frontmatter_missing", "P1", "frontmatter 缺少 description（模型靠它决定何时加载 skill）")
        elif len(desc.strip()) < 30:
            add("description_too_short", "P2", "description 只有 %d 个字符，触发线索可能不足" % len(desc.strip()))

    lines = text.count("\n") + 1
    if lines > 500:
        add("skill_md_long", "P2", "SKILL.md 有 %d 行（>500）：考虑把细节移到 references/ 做渐进披露" % lines)

    refs = []
    for m in PATH_TOKEN_RE.finditer(text):
        p = m.group(1)
        if p not in refs:
            refs.append(p)
    for rel in refs:
        if not (sdir / rel).exists():
            add("missing_bundled_file", "P1", "SKILL.md 提到了 %s，但该文件不存在" % rel, file=rel)

    for py in sorted((sdir / "scripts").glob("*.py")) if (sdir / "scripts").is_dir() else []:
        try:
            src = py.read_text(encoding="utf-8", errors="replace")
            compile(src, str(py), "exec")
        except SyntaxError as e:
            add("script_syntax_error", "P1", "脚本语法错误：%s (line %s)" % (e.msg, e.lineno), file=rel_to(sdir, py))
        except OSError:
            pass

    json_files = []
    for sub in ("evals", "references"):
        d = sdir / sub
        if d.is_dir():
            json_files.extend(sorted(d.glob("*.json")))
    for jf in json_files:
        try:
            json.loads(jf.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            add("json_invalid", "P2", "JSON 无法解析：%s" % str(e)[:120], file=rel_to(sdir, jf))

    findings.sort(key=lambda f: (f["severity"], f["code"], f["message"]))
    return findings


def collect_doctor(root, skill=None, scope="project", include_self=True):
    dirs = skill_dirs(root, scope)
    all_findings = []
    for name, sdir in dirs.items():
        if skill and name != skill:
            continue
        if name == SELF_SKILL and not include_self:
            continue
        all_findings.extend(doctor_skill(name, sdir))
    return all_findings


def cmd_doctor(a):
    root = project_root(a.project_root)
    findings = collect_doctor(root, a.skill, a.scope)
    if a.json:
        print(json.dumps({"project_root": str(root), "findings": findings}, ensure_ascii=False, indent=2))
        return 0
    if not findings:
        print("doctor: 0 findings")
        return 0
    print("doctor: %d finding(s)" % len(findings))
    for f in findings:
        loc = (" [%s]" % f["file"]) if f.get("file") and f["file"] != "SKILL.md" else ""
        print("- [%s][%s] %s%s: %s" % (f["severity"], f["code"], f["skill"], loc, f["message"]))
    return 0


# ------------------------------------------------------------------ 提案与决策

def proposals_path(root):
    return rsi_home(root) / "proposals.json"


def load_proposals(root):
    data = read_json(proposals_path(root), {"version": VERSION, "proposals": {}})
    props = data.get("proposals") if isinstance(data, dict) else {}
    return props if isinstance(props, dict) else {}


def save_proposals(root, props):
    write_json(proposals_path(root), {"version": VERSION, "updated": now_iso(), "proposals": props})


def next_proposal_id(props, now):
    day = now.strftime("%Y%m%d")
    prefix = "P-%s-" % day
    n = 0
    for pid in props:
        if pid.startswith(prefix):
            try:
                n = max(n, int(pid[len(prefix):]))
            except ValueError:
                pass
    return "%s%03d" % (prefix, n + 1)


def normalize_skill_file(raw):
    """目标文件必须是 skill 目录内的相对路径；拒绝绝对路径与 .. 逃逸。"""
    p = raw.strip().replace("\\", "/")
    if not p or p.startswith("/") or re.match(r"^[A-Za-z]:", p):
        return None
    parts = [x for x in p.split("/") if x]
    if not parts or any(x in ("..", ".") for x in parts):
        return None
    return "/".join(parts)


def cmd_propose(a):
    root = project_root(a.project_root)
    ensure_rsi(root)
    props = load_proposals(root)
    body = a.body
    if a.body_file:
        try:
            body = Path(a.body_file).read_text(encoding="utf-8")
        except OSError as e:
            print("ERROR: 读取 --body-file 失败：%s" % e, file=sys.stderr)
            return 1
    if not body or not body.strip():
        print("ERROR: 需要 --body 或 --body-file 提供提案正文", file=sys.stderr)
        return 1
    body = redact(body)   # 提案会长期留在 .claude/rsi/，同样不能落盘密钥
    now = datetime.now()
    pid = next_proposal_id(props, now)
    created = now_iso()
    evidence = [x.strip() for x in (a.evidence or "").split(",") if x.strip()]
    files = []
    for raw in (a.files or "").split(","):
        raw = raw.strip()
        if not raw:
            continue
        norm = normalize_skill_file(raw)
        if norm is None:
            print("ERROR: 非法目标文件（必须是 skill 内相对路径，不能 .. 或绝对路径）：%r" % raw,
                  file=sys.stderr)
            return 1
        files.append(norm)
    header = [
        "# %s · %s" % (pid, a.title.strip()),
        "",
        "- skill: %s" % a.skill,
        "- severity: %s" % a.severity,
        "- status: proposed",
        "- created: %s" % created,
        "- evidence: %s" % (", ".join(evidence) if evidence else "(none)"),
        "- target files: %s" % (", ".join(files) if files else "(none)"),
        "",
        "---",
        "",
    ]
    md_path = rsi_home(root) / "proposals" / (pid + ".md")
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text("\n".join(header) + body.strip() + "\n", encoding="utf-8", newline="\n")
    props[pid] = {
        "id": pid,
        "skill": a.skill,
        "title": a.title.strip(),
        "severity": a.severity,
        "status": "proposed",
        "created": created,
        "updated": created,
        "evidence": evidence,
        "files": files,
        "body_path": rel_to(root, md_path),
    }
    save_proposals(root, props)
    append_ledger(root, {"event": "proposal_created", "id": pid, "skill": a.skill,
                         "title": a.title.strip(), "severity": a.severity, "evidence": evidence})
    print("proposal %s written to %s" % (pid, md_path))
    return 0


def cmd_decide(a):
    root = project_root(a.project_root)
    props = load_proposals(root)
    pid = a.proposal.strip()
    prop = props.get(pid)
    if not prop:
        print("ERROR: 找不到提案 %s" % pid, file=sys.stderr)
        return 1
    now = now_iso()
    status = a.decision
    if a.decision == "approved" and a.apply:
        status = "applied"
        prop["applied_at"] = now
        if a.files:
            prop["applied_files"] = [x.strip() for x in a.files.split(",") if x.strip()]
        if a.verify:
            prop["verify"] = a.verify
    prop["status"] = status
    prop["updated"] = now
    if a.note:
        prop["note"] = a.note
    save_proposals(root, props)
    append_ledger(root, {"event": "decision", "id": pid, "skill": prop.get("skill"),
                         "decision": a.decision, "status": status,
                         "apply": bool(a.apply), "note": a.note,
                         "files": prop.get("applied_files") or [], "verify": a.verify})
    print("proposal %s -> %s" % (pid, status))
    if status == "applied":
        print("提示：验证通过后可用 `rsi.py lesson add` 把这次可复用的经验记入经验库。")
    return 0


# ------------------------------------------------------------------ 经验库（lessons）

def lessons_path(root):
    return rsi_home(root) / "lessons.json"


def load_lessons(root):
    data = read_json(lessons_path(root), {"version": VERSION, "lessons": []})
    items = data.get("lessons") if isinstance(data, dict) else []
    return items if isinstance(items, list) else []


def save_lessons(root, lessons):
    write_json(lessons_path(root), {"version": VERSION, "updated": now_iso(), "lessons": lessons})


def cmd_lesson(a):
    root = project_root(a.project_root)
    ensure_rsi(root)
    lessons = load_lessons(root)
    if a.action == "list":
        items = [x for x in lessons if not a.skill or x.get("skill") == a.skill]
        if a.json:
            print(json.dumps({"lessons": items}, ensure_ascii=False, indent=2))
        elif not items:
            print("lessons: 0")
        else:
            for x in items:
                print("- [%s] %s · 当 %s → %s（证据：%s；置信度：%s）"
                      % (x.get("id"), x.get("skill"), x.get("cue"), x.get("lesson"),
                         x.get("evidence") or "-", x.get("confidence")))
        return 0
    # add
    if not a.skill or not a.cue or not a.lesson:
        print("ERROR: lesson add 需要 --skill --cue --lesson", file=sys.stderr)
        return 1
    day = datetime.now().strftime("%Y%m%d")
    n = sum(1 for x in lessons if str(x.get("id", "")).startswith("L-%s-" % day))
    lid = "L-%s-%03d" % (day, n + 1)
    entry = {
        "id": lid,
        "skill": a.skill,
        "cue": redact(a.cue).strip(),
        "lesson": redact(a.lesson).strip(),
        "evidence": redact(a.evidence or "").strip(),
        "confidence": a.confidence,
        "proposal": a.proposal or None,
        "created": now_iso(),
    }
    lessons.append(entry)
    save_lessons(root, lessons)
    append_ledger(root, {"event": "lesson_added", "id": lid, "skill": a.skill,
                         "cue": entry["cue"], "confidence": entry["confidence"]})
    print("lesson %s recorded for %s" % (lid, a.skill))
    return 0


def skill_dir_for(root, skill):
    return Path(root) / SKILLS_REL / skill


def cmd_snapshot(a):
    root = project_root(a.project_root)
    src = skill_dir_for(root, a.skill)
    if not src.exists():
        print("ERROR: 目标 skill 目录不存在：%s" % src, file=sys.stderr)
        return 1
    home = ensure_rsi(root)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    tag = a.proposal.strip() or "manual"
    dest = home / "backups" / a.skill / ("%s-%s" % (stamp, tag))
    n = 2
    while dest.exists():
        dest = home / "backups" / a.skill / ("%s-%s-%d" % (stamp, tag, n))
        n += 1
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest, symlinks=True)
    backup_rel = rel_to(root, dest)
    props = load_proposals(root)
    prop = props.get(a.proposal.strip()) if a.proposal.strip() else None
    if prop:
        prop["backup"] = backup_rel
        prop["updated"] = now_iso()
        save_proposals(root, props)
    append_ledger(root, {"event": "snapshot", "skill": a.skill,
                         "proposal": a.proposal.strip() or None, "backup": backup_rel})
    print("snapshot %s -> %s" % (a.skill, backup_rel))
    return 0


def cmd_rollback(a):
    root = project_root(a.project_root)
    props = load_proposals(root)
    pid = a.proposal.strip()
    prop = props.get(pid)
    if not prop:
        print("ERROR: 找不到提案 %s" % pid, file=sys.stderr)
        return 1
    skill = prop.get("skill") or ""
    backup_rel = prop.get("backup")
    if not skill or not backup_rel:
        print("ERROR: 提案 %s 没有备份记录，无法回滚" % pid, file=sys.stderr)
        return 1
    backup = (Path(root) / backup_rel).resolve()
    backups_root = (rsi_home(root) / "backups").resolve()
    if backups_root not in backup.parents:
        print("ERROR: 备份路径不在 .claude/rsi/backups/ 内，拒绝回滚：%s" % backup_rel, file=sys.stderr)
        return 1
    if not backup.is_dir():
        print("ERROR: 备份目录不存在：%s" % backup_rel, file=sys.stderr)
        return 1
    target = skill_dir_for(root, skill)
    if target.is_symlink():
        target.unlink()
    elif target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(backup, target, symlinks=True)
    prop["status"] = "rolled_back"
    prop["updated"] = now_iso()
    save_proposals(root, props)
    append_ledger(root, {"event": "rollback", "id": pid, "skill": skill, "backup": backup_rel})
    print("rolled back %s from %s" % (skill, backup_rel))
    return 0


# ------------------------------------------------------------------ 报告

def format_run_md(r):
    lines = []
    head = "#### %s · %s · %s" % (r.get("id"), r.get("skill"), r.get("source"))
    lines.append(head)
    meta = []
    if r.get("started"):
        meta.append("开始 %s" % r["started"])
    meta.append("时长 %.1fs" % float(r.get("duration_s") or 0))
    meta.append("工具 %d 次" % int(r.get("tool_calls") or 0))
    meta.append("错误 %d 次" % int(r.get("error_count") or 0))
    meta.append("状态 %s" % r.get("status"))
    lines.append("- " + " · ".join(meta))
    if r.get("args"):
        lines.append("- 参数: %s" % r["args"])
    tools = r.get("tools") or {}
    if tools:
        lines.append("- 工具明细: " + ", ".join("%s×%d" % (k, v) for k, v in tools.items()))
    toks = r.get("tokens") or {}
    if toks.get("llm_calls"):
        total_in = int(toks.get("input") or 0) + int(toks.get("cache_read") or 0) + int(toks.get("cache_creation") or 0)
        lines.append("- token: 输入约 %d（其中缓存读 %d） · 输出 %d · LLM 调用 %d 次"
                     % (total_in, int(toks.get("cache_read") or 0), int(toks.get("output") or 0), int(toks.get("llm_calls") or 0)))
    for err in (r.get("errors") or [])[:5]:
        lines.append("- 错误 [%s @L%s]: %s" % (err.get("tool"), err.get("line"), err.get("snippet")))
    if r.get("error_count", 0) > 5:
        lines.append("- ……另有 %d 条错误见 runs.json" % (r["error_count"] - 5))
    if r.get("final_text"):
        lines.append("- 收尾回复: %s" % r["final_text"])
    fu = r.get("follow_up")
    if fu:
        flags = ", ".join(fu.get("flags") or []) or "none"
        lines.append("- 后续用户输入 [%s]: %s（L%s）" % (flags, fu.get("text"), fu.get("line")))
    flags = r.get("flags") or []
    if flags:
        lines.append("- 信号: %s" % ", ".join(flags))
    lines.append("- 证据: %s:%s" % (r.get("transcript"), r.get("line")))
    return "\n".join(lines)


def build_report(root, skill=None, include_self=False, scope="project"):
    runs = list(load_runs(root).values())
    runs.sort(key=lambda r: r.get("started") or "", reverse=True)
    if skill:
        runs = [r for r in runs if r.get("skill") == skill]
    elif not include_self:
        runs = [r for r in runs if r.get("skill") != SELF_SKILL]

    by_skill = {}
    for r in runs:
        by_skill.setdefault(r.get("skill") or "?", []).append(r)

    stats = {}
    for s, rs in sorted(by_skill.items()):
        stats[s] = {
            "runs": len(rs),
            "tool_calls": sum(int(r.get("tool_calls") or 0) for r in rs),
            "runs_with_errors": sum(1 for r in rs if r.get("error_count")),
            "runs_with_correction": sum(1 for r in rs if "user_correction" in (r.get("flags") or [])),
            "runs_open": sum(1 for r in rs if r.get("status") == "open"),
            "latest": rs[0].get("started") if rs else None,
        }

    findings = collect_doctor(root, skill, scope, include_self=True)
    props = load_proposals(root)
    prop_list = [p for p in props.values() if not skill or p.get("skill") == skill]
    prop_list.sort(key=lambda p: p.get("created") or "", reverse=True)
    lessons = [x for x in load_lessons(root) if not skill or x.get("skill") == skill]

    return {
        "generated": now_iso(),
        "project_root": str(root),
        "scope": scope,
        "skill_filter": skill,
        "stats": stats,
        "runs": runs,
        "doctor": findings,
        "proposals": prop_list,
        "lessons": lessons,
    }


def report_markdown(rep):
    out = []
    out.append("# skills-rsi 复盘报告")
    out.append("")
    out.append("- 生成时间: %s" % rep["generated"])
    out.append("- 项目: %s" % rep["project_root"])
    if rep.get("skill_filter"):
        out.append("- 过滤 skill: %s" % rep["skill_filter"])
    out.append("")
    out.append("## 一、执行概览")
    out.append("")
    if not rep["stats"]:
        out.append("（还没有执行记录：先运行 `rsi.py scan --session all`）")
    else:
        out.append("| skill | 运行次数 | 工具调用 | 含错误运行 | 用户纠正 | 未闭合窗口 | 最近一次 |")
        out.append("|---|---|---|---|---|---|---|")
        for s, st in rep["stats"].items():
            out.append("| %s | %d | %d | %d | %d | %d | %s |"
                       % (s, st["runs"], st["tool_calls"], st["runs_with_errors"],
                          st["runs_with_correction"], st["runs_open"], st["latest"] or "-"))
    out.append("")
    out.append("## 二、各 skill 执行明细")
    out.append("")
    by_skill = {}
    for r in rep["runs"]:
        by_skill.setdefault(r.get("skill") or "?", []).append(r)
    if not by_skill:
        out.append("（无）")
    for s, rs in sorted(by_skill.items()):
        out.append("### %s（%d 次）" % (s, len(rs)))
        out.append("")
        for r in rs[:20]:
            out.append(format_run_md(r))
            out.append("")
    out.append("## 三、静态体检（doctor）")
    out.append("")
    if not rep["doctor"]:
        out.append("（无发现）")
    else:
        for f in rep["doctor"]:
            out.append("- [%s][%s] %s: %s" % (f["severity"], f["code"], f["skill"], f["message"]))
    out.append("")
    out.append("## 四、提案与决策")
    out.append("")
    if not rep["proposals"]:
        out.append("（暂无提案）")
    else:
        for p in rep["proposals"]:
            out.append("- %s [%s] %s · %s · 证据: %s"
                       % (p.get("id"), p.get("status"), p.get("skill"), p.get("title"),
                          ", ".join(p.get("evidence") or []) or "-"))
            if p.get("note"):
                out.append("  - 备注: %s" % p["note"])
            if p.get("backup"):
                out.append("  - 备份: %s" % p["backup"])
            if p.get("body_path"):
                out.append("  - 正文: %s" % p["body_path"])
    out.append("")
    out.append("## 五、经验库（lessons）")
    out.append("")
    if not rep.get("lessons"):
        out.append("（暂无经验；一次改进落地并验证通过后，用 `rsi.py lesson add` 记录可复用经验）")
    else:
        for x in rep["lessons"]:
            out.append("- [%s] %s · 当 %s → %s（证据：%s；置信度：%s）"
                       % (x.get("id"), x.get("skill"), x.get("cue"), x.get("lesson"),
                          x.get("evidence") or "-", x.get("confidence")))
    out.append("")
    out.append("> 提示：任何对 skill 文件的修改都必须先向用户展示提案并获得明确同意；"
               "改前 `snapshot`，改后验证，失败 `rollback`。")
    return "\n".join(out) + "\n"


def cmd_report(a):
    root = project_root(a.project_root)
    ensure_rsi(root)
    rep = build_report(root, a.skill, include_self=a.include_self)
    if a.format == "json":
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(report_markdown(rep), end="")
    return 0


# ------------------------------------------------------------------ status


def cmd_status(a):
    root = project_root(a.project_root)
    runs = load_runs(root)
    props = load_proposals(root)
    state = read_json(rsi_home(root) / "state.json", {}) or {}
    pending = [p for p in props.values() if p.get("status") == "proposed"]
    out = {
        "project_root": str(root),
        "rsi_home": str(rsi_home(root)),
        "transcripts_dir": str(transcript_dir_for(root)),
        "runs": len(runs),
        "skills_with_runs": sorted({r.get("skill") for r in runs.values() if r.get("skill")}),
        "proposals": len(props),
        "pending_proposals": [p.get("id") for p in pending],
        "last_scan": state.get("last_scan"),
    }
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for k, v in out.items():
            print("%s: %s" % (k, v))
    return 0


# ------------------------------------------------------------------ CLI


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project-root", default=None,
                        help="项目根目录（默认从当前目录向上查找 .git/.claude）")
    p = argparse.ArgumentParser(prog="rsi.py", description="hoppinzq-skills-rsi: 复盘 skill 执行记录并产出改进提案")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan", parents=[common], help="解析会话转录，提取 skill 执行记录")
    s.add_argument("--session", default="latest", help="latest | all | <sessionId 前缀>")
    s.add_argument("--transcript", default=None, help="直接指定转录 .jsonl 文件")
    s.add_argument("--include-self", action="store_true", help="也记录 hoppinzq-skills-rsi 自身")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_scan)

    r = sub.add_parser("report", parents=[common], help="汇总执行记录 / 体检 / 提案")
    r.add_argument("--skill", default=None)
    r.add_argument("--format", choices=["markdown", "json"], default="markdown")
    r.add_argument("--include-self", action="store_true")
    r.set_defaults(func=cmd_report)

    d = sub.add_parser("doctor", parents=[common], help="静态体检 .claude/skills")
    d.add_argument("--skill", default=None)
    d.add_argument("--scope", choices=["project", "all"], default="project")
    d.add_argument("--json", action="store_true")
    d.set_defaults(func=cmd_doctor)

    pr = sub.add_parser("propose", parents=[common], help="登记一条改进提案")
    pr.add_argument("--skill", required=True)
    pr.add_argument("--title", required=True)
    pr.add_argument("--severity", choices=["P0", "P1", "P2"], default="P2")
    pr.add_argument("--body", default=None)
    pr.add_argument("--body-file", default=None)
    pr.add_argument("--evidence", default="", help="逗号分隔的 run id / 文件:行")
    pr.add_argument("--files", default="", help="逗号分隔的目标文件")
    pr.set_defaults(func=cmd_propose)

    de = sub.add_parser("decide", parents=[common], help="记录用户对提案的决策")
    de.add_argument("proposal")
    de.add_argument("--decision", choices=["approved", "rejected", "wontfix", "deferred"], required=True)
    de.add_argument("--note", default="")
    de.add_argument("--apply", action="store_true", help="与 --decision approved 一起用：标记已落地")
    de.add_argument("--files", default="")
    de.add_argument("--verify", default="")
    de.set_defaults(func=cmd_decide)

    sn = sub.add_parser("snapshot", parents=[common], help="备份目标 skill")
    sn.add_argument("--skill", required=True)
    sn.add_argument("--proposal", default="")
    sn.set_defaults(func=cmd_snapshot)

    rb = sub.add_parser("rollback", parents=[common], help="从快照恢复目标 skill")
    rb.add_argument("proposal")
    rb.set_defaults(func=cmd_rollback)

    ls = sub.add_parser("lesson", parents=[common], help="记录/查看可复用的经验（cue → lesson）")
    ls.add_argument("action", choices=["add", "list"])
    ls.add_argument("--skill", default=None)
    ls.add_argument("--cue", default=None, help="适用触发条件（当……）")
    ls.add_argument("--lesson", default=None, help="可复用的做法")
    ls.add_argument("--evidence", default="", help="证据：run id / 提案 id / 文件:行")
    ls.add_argument("--confidence", choices=["high", "medium", "low"], default="medium")
    ls.add_argument("--proposal", default=None)
    ls.add_argument("--json", action="store_true")
    ls.set_defaults(func=cmd_lesson)

    st = sub.add_parser("status", parents=[common], help="显示数据路径与统计")
    st.add_argument("--json", action="store_true")
    st.set_defaults(func=cmd_status)
    return p


def main(argv=None):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())