#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sync_upstream.py — hoppinzq-tutorial 的 vendoring 治理（纯标准库）。

本 skill 把两个上游 skill 的内容**扁平**合进自己的根目录（不建 vendor/ 子树，
这样 video 文档里的 `SKILL/scripts/xxx.py`、`engine.py` 找 `../engine` 等路径
都能原样照用）。因此哪些文件归谁、哪些允许本地改，必须有一份机器可读的账本：
`vendor/UPSTREAM.json` 由本脚本生成，不手写。

三类文件：

  pristine  上游副本，逐字节跟随上游；`--apply` 直接覆盖，不做本地保留。
  forked    本 skill 拥有（4 个）；同步时只比较「上游自 fork 以来是否变过」，
            永远不覆盖本地内容。底本存放在 `vendor/base/<相对路径>`。
  其余      本 skill 新增、无上游的文件（SKILL.md、tutorial 脚本等），不在账本里。

子命令（默认 --check）：

  --check    pristine 逐字节比对（filecmp.cmp(shallow=False)）；forked 只拿
             UPSTREAM.json 里的 baseSha256 与上游当前哈希比。有漂移/缺失/
            forked 上游变化 → exit 1。
  --apply    只覆盖 pristine，刷新 UPSTREAM.json 的 sha256 与 syncedAt；
             forked 一律不动。
  --rebase   把 forked 文件的上游底本存进 vendor/base/ 并写 baseSha256。
             若底本已存在且上游变了，只打印 git merge-file 命令（脚本自己
             绝不执行合并），需人工合并后用 --rebase --force 接受新底本。
  --selftest 在临时目录造小上游，跑通 check → 漂移 → apply → rebase → 合并告警。

上游默认取本 skill 的兄弟目录 ../hoppinzq-video 与 ../hoppinzq-read，
可用 --video-skill / --read-skill 覆盖；上游不存在时直接报错退出。
"""

from __future__ import annotations

import argparse
import datetime
import difflib
import filecmp
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MANIFEST_REL = "vendor/UPSTREAM.json"
BASE_DIR_REL = "vendor/base"

# 上游 references/ 整棵树在本 skill 里放到 references/video/。
VIDEO_REFERENCES_PREFIX = "references/"
# 来自 read 的固定文件；read 的 scripts/sync_app_snapshot.py 与 SKILL.md 不接管。
READ_TOP_FILES = {
    "references/content-guide.md",
    "references/example-book.json",
    "scripts/style_selftest.py",
    "scripts/validate_book.py",
}
READ_APP_PREFIX = "assets/sylvaread-app/"

# 本 skill 拥有、同步时只报漂移绝不覆盖的四个文件。
# 值 = (origin, 上游相对路径)
FORKED = {
    "assets/sylvaread-app/src/types/bookSchema.ts": ("read", "assets/sylvaread-app/src/types/bookSchema.ts"),
    "assets/sylvaread-app/src/components/ArticleRenderer.tsx": (
        "read",
        "assets/sylvaread-app/src/components/ArticleRenderer.tsx",
    ),
    "scripts/validate_book.py": ("read", "scripts/validate_book.py"),
    "references/schema.md": ("read", "references/schema.md"),
}

# 本 skill 新增、没有上游的文件。它们出现在 pristine 根目录附近是正常的，
# 不应被当成「上游已删除」或「未登记文件」。
LOCAL_ONLY_EXACT = {
    ".gitignore",  # skill 自己跑出来的缓存规则
    "SKILL.md",
    "NOTICE.md",
    "references/tutorial.md",
    "scripts/tutorial.py",
    "scripts/film_selftest.py",
    "scripts/sync_upstream.py",
    "assets/sylvaread-app/src/components/FilmEmbed.tsx",
    "assets/embed-bridge.js",
    "assets/film_e2e.py",
    "assets/workdir.gitignore",
}
LOCAL_ONLY_PREFIXES = (
    "references/tutorial",  # references/tutorial*.md（未来可能有 tutorial/ 目录）
    "vendor/",              # UPSTREAM.json + vendor/base/
)

SKIP_DIRS = {"__pycache__", "node_modules", ".git", ".idea", "dist"}


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------

def utcnow() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def iter_files(root: str) -> list[str]:
    """返回 root 下所有文件的 POSIX 相对路径，跳过缓存/依赖目录。"""
    out: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            rel = os.path.relpath(os.path.join(dirpath, name), root)
            out.append(rel.replace(os.sep, "/"))
    return out


def posix_abs(path: str) -> str:
    """绝对路径 + 正斜杠；打印给 Git Bash 用户的命令用。"""
    return os.path.abspath(path).replace(os.sep, "/")


def is_local_only(rel: str) -> bool:
    if rel in LOCAL_ONLY_EXACT:
        return True
    return any(rel.startswith(p) for p in LOCAL_ONLY_PREFIXES)


def diffstat(old_path: str, new_path: str) -> tuple[int, int] | None:
    """统计两份文本的增删行数；二进制或读不了时返回 None。"""
    try:
        with open(old_path, "r", encoding="utf-8") as f:
            old = f.read().splitlines()
        with open(new_path, "r", encoding="utf-8") as f:
            new = f.read().splitlines()
    except (UnicodeDecodeError, OSError):
        return None
    sm = difflib.SequenceMatcher(None, old, new, autojunk=False)
    added = removed = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "replace":
            removed += i2 - i1
            added += j2 - j1
        elif tag == "delete":
            removed += i2 - i1
        elif tag == "insert":
            added += j2 - j1
    return added, removed


def engine_ref(video_root: str) -> str:
    """从上游 scripts/engine.py 的 DEFAULT 读出引擎 ref。"""
    p = os.path.join(video_root, "scripts", "engine.py")
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return "unknown"
    m = re.search(r"^\s*DEFAULT\s*=\s*['\"]([^'\"]+)['\"]", text, re.MULTILINE)
    return m.group(1) if m else "unknown"


# --------------------------------------------------------------------------
# 上游 → 本地 的映射（扁平布局）
# --------------------------------------------------------------------------

def _video_local(rel: str) -> str | None:
    if rel.startswith("engine/"):
        return rel
    if rel.startswith("assets/templates/") or rel.startswith("assets/scorm/"):
        return rel
    if rel.startswith(VIDEO_REFERENCES_PREFIX):
        # 上游 references/ 整棵树放到 references/video/，避免与 read 的
        # references/*.md 在同一层撞名。
        return "references/video/" + rel[len(VIDEO_REFERENCES_PREFIX):]
    if rel.startswith("scripts/"):
        rest = rel[len("scripts/"):]
        # 只接管 scripts/*.py（不含子目录），且不含 read 的两个脚本。
        if rest and "/" not in rest and rest.endswith(".py") and rest not in {
            "style_selftest.py",
            "validate_book.py",
        }:
            return rel
    return None


def _read_local(rel: str) -> str | None:
    if rel in READ_TOP_FILES:
        return rel
    if rel.startswith(READ_APP_PREFIX):
        return rel
    return None


def build_entries(video_root: str, read_root: str) -> dict[str, dict]:
    """扫描上游，返回 {本地相对路径: {kind, origin, upstream}}。

    扁平布局把两个上游放进同一命名空间，所以这里必须拒绝「同一本地路径来自
    两个上游」——否则后扫描的一方会静默盖掉前一方。
    """
    entries: dict[str, dict] = {}

    def add(local: str, rec: dict) -> None:
        prev = entries.get(local)
        if prev and prev["kind"] == "pristine":
            raise SystemExit(
                "ERROR: 上游路径冲突：%s 同时来自 %s:%s 与 %s:%s。\n"
                "       扁平布局无法同时容纳，请调整 _video_local/_read_local 的映射。"
                % (local, prev["origin"], prev["upstream"], rec["origin"], rec["upstream"]))
        entries[local] = rec

    for rel in iter_files(video_root):
        local = _video_local(rel)
        if local:
            add(local, {"kind": "pristine", "origin": "video", "upstream": rel})

    for rel in iter_files(read_root):
        local = _read_local(rel)
        if local:
            add(local, {"kind": "pristine", "origin": "read", "upstream": rel})

    # forked 覆盖 read 的 pristine 记录（本 skill 拥有，内容不再要求一致）。
    for local, (origin, upstream) in FORKED.items():
        entries[local] = {"kind": "forked", "origin": origin, "upstream": upstream}

    return dict(sorted(entries.items()))


def upstream_root(origin: str, video_root: str, read_root: str) -> str:
    return video_root if origin == "video" else read_root


# --------------------------------------------------------------------------
# 账本
# --------------------------------------------------------------------------

def manifest_path(skill_root: str) -> str:
    return os.path.join(skill_root, MANIFEST_REL)


def load_manifest(skill_root: str) -> dict | None:
    p = manifest_path(skill_root)
    if not os.path.isfile(p):
        return None
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"ERROR: 读不了 {p}: {exc}（删掉它后重新 --apply 或 --rebase）")
    if not isinstance(data, dict):
        raise SystemExit(f"ERROR: {p} 格式不对（顶层应为对象）")
    return data


def _base_file(skill_root: str, rel: str) -> str:
    return os.path.join(skill_root, BASE_DIR_REL, rel.replace("/", os.sep))


def known_base_sha(skill_root: str, rel: str, manifest: dict | None) -> str | None:
    """底本哈希：优先 vendor/base 里的实际文件（--rebase --force 后它才是真相），
    文件不存在时才回退到账本里记的值。"""
    b = _base_file(skill_root, rel)
    if os.path.isfile(b):
        return sha256_file(b)
    if manifest:
        rec = (manifest.get("files") or {}).get(rel) or {}
        if rec.get("baseSha256"):
            return rec["baseSha256"]
    return None


def write_manifest(skill_root: str, video_root: str, entries: dict[str, dict],
                   manifest: dict | None, touch_synced: bool) -> str:
    """按当前上游映射与本地文件状态重写 UPSTREAM.json。"""
    now = utcnow()
    files: dict[str, dict] = {}
    for rel, e in entries.items():
        rec = {"kind": e["kind"], "origin": e["origin"], "upstream": e["upstream"]}
        local = os.path.join(skill_root, rel.replace("/", os.sep))
        rec["sha256"] = sha256_file(local) if os.path.isfile(local) else None
        if e["kind"] == "forked":
            base_sha = known_base_sha(skill_root, rel, manifest)
            if base_sha:
                rec["baseSha256"] = base_sha
        files[rel] = rec

    data = {
        "generatedAt": now,
        "engineRef": engine_ref(video_root),
        "files": files,
    }

    # --apply 才刷新 syncedAt（表示 pristine 最后一次与上游对齐的时间）。
    if touch_synced:
        data["syncedAt"] = now
    elif manifest and manifest.get("syncedAt"):
        data["syncedAt"] = manifest["syncedAt"]

    p = manifest_path(skill_root)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, p)
    return p


# --------------------------------------------------------------------------
# --check
# --------------------------------------------------------------------------

def cmd_check(skill_root: str, video_root: str, read_root: str) -> int:
    entries = build_entries(video_root, read_root)
    manifest = load_manifest(skill_root)
    problems = 0

    print(f"上游: video={video_root}")
    print(f"      read ={read_root}")
    print(f"托管文件: {len(entries)} 个（pristine "
          f"{sum(1 for e in entries.values() if e['kind'] == 'pristine')} / forked "
          f"{sum(1 for e in entries.values() if e['kind'] == 'forked')}）")
    if manifest is None:
        print("账本: vendor/UPSTREAM.json 不存在（forked 底本未登记，先跑 --rebase）")
    else:
        print(f"账本: {MANIFEST_REL}（generatedAt={manifest.get('generatedAt')}，"
              f"syncedAt={manifest.get('syncedAt', '—')}）")
    print("")

    for rel, e in entries.items():
        up = os.path.join(upstream_root(e["origin"], video_root, read_root),
                          e["upstream"].replace("/", os.sep))
        loc = os.path.join(skill_root, rel.replace("/", os.sep))

        if not os.path.isfile(up):
            print(f"MISSING-UPSTREAM  {rel}  ← 上游 {e['origin']}:{e['upstream']} 不存在")
            problems += 1
            continue

        if e["kind"] == "pristine":
            if not os.path.isfile(loc):
                print(f"MISSING  {rel}  （本地缺失，--apply 可补齐）")
                problems += 1
            elif not filecmp.cmp(loc, up, shallow=False):
                stat = diffstat(loc, up)
                detail = f"（本地→上游 +{stat[0]} -{stat[1]} 行）" if stat else ""
                print(f"DRIFT    {rel}  ← 与上游 {e['origin']}:{e['upstream']} 不一致{detail}")
                problems += 1
            continue

        # forked：从不比较内容，只问「上游自 fork 以来变过没有」。
        if not os.path.isfile(loc):
            print(f"MISSING  {rel}  （forked 本地文件缺失）")
            problems += 1
            continue
        base_sha = known_base_sha(skill_root, rel, manifest)
        up_sha = sha256_file(up)
        if not base_sha:
            print(f"NO-BASE  {rel}  （forked 底本未登记，先跑 --rebase）")
            problems += 1
            continue
        if base_sha != up_sha:
            base = _base_file(skill_root, rel)
            stat = diffstat(base, up) if os.path.isfile(base) else None
            detail = f"，底本→上游 +{stat[0]} -{stat[1]} 行" if stat else ""
            print(f"FORK-BASE-CHANGED  {rel}{detail}")
            print("    上游自 fork 以来已变化，需人工三方合并（脚本不会覆盖本文件）：")
            print(f"    git merge-file {shlex.quote(posix_abs(loc))} "
                  f"{shlex.quote(posix_abs(base))} {shlex.quote(posix_abs(up))}")
            problems += 1

    # 未登记、也不在已知本地新增清单里的文件：只提示，不算失败。
    unknown: list[str] = []
    for rel in iter_files(skill_root):
        if rel in entries or is_local_only(rel):
            continue
        unknown.append(rel)
    if unknown:
        print("")
        print("提示：以下文件既不在上游映射里，也不在已知本地新增清单里（未计入退出码）：")
        for rel in unknown:
            print(f"  ?  {rel}")

    print("")
    if problems:
        print(f"结果：{problems} 处需要处理。")
        return 1
    print("结果：一致。")
    return 0


# --------------------------------------------------------------------------
# --apply
# --------------------------------------------------------------------------

def cmd_apply(skill_root: str, video_root: str, read_root: str) -> int:
    entries = build_entries(video_root, read_root)
    manifest = load_manifest(skill_root)
    copied = 0

    for rel, e in entries.items():
        if e["kind"] != "pristine":
            continue  # forked 永不动
        up = os.path.join(upstream_root(e["origin"], video_root, read_root),
                          e["upstream"].replace("/", os.sep))
        loc = os.path.join(skill_root, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(loc), exist_ok=True)
        if not os.path.isfile(loc) or not filecmp.cmp(loc, up, shallow=False):
            shutil.copy2(up, loc)
            copied += 1

    p = write_manifest(skill_root, video_root, entries, manifest, touch_synced=True)
    print(f"--apply：覆盖/补齐 pristine {copied} 个；forked 未动；账本已更新 {p}")
    return 0


# --------------------------------------------------------------------------
# --rebase
# --------------------------------------------------------------------------

def cmd_rebase(skill_root: str, video_root: str, read_root: str, force: bool) -> int:
    entries = build_entries(video_root, read_root)
    manifest = load_manifest(skill_root)
    written: list[str] = []
    blocked: list[str] = []

    print("--rebase：为 forked 文件登记上游底本（不执行合并）")
    for rel, e in entries.items():
        if e["kind"] != "forked":
            continue
        origin_root = upstream_root(e["origin"], video_root, read_root)
        up = os.path.join(origin_root, e["upstream"].replace("/", os.sep))
        loc = os.path.join(skill_root, rel.replace("/", os.sep))
        base = _base_file(skill_root, rel)

        if not os.path.isfile(up):
            print(f"  ERROR  {rel}：上游缺少 {e['origin']}:{e['upstream']}")
            blocked.append(rel)
            continue
        if not os.path.isfile(loc):
            print(f"  ERROR  {rel}：本地 forked 文件不存在")
            blocked.append(rel)
            continue

        up_sha = sha256_file(up)
        old_base_sha = known_base_sha(skill_root, rel, manifest)

        if os.path.isfile(base) and old_base_sha and old_base_sha != up_sha and not force:
            stat = diffstat(base, up)
            detail = f"（+{stat[0]} -{stat[1]} 行）" if stat else ""
            print(f"  MERGE-NEEDED  {rel}{detail}")
            print("    上游底本已变化，需人工三方合并：")
            print(f"      git merge-file {shlex.quote(posix_abs(loc))} "
                  f"{shlex.quote(posix_abs(base))} {shlex.quote(posix_abs(up))}")
            print("    合并并验证后，用 --rebase --force 接受新底本。")
            blocked.append(rel)
            continue

        os.makedirs(os.path.dirname(base), exist_ok=True)
        shutil.copy2(up, base)
        written.append(rel)
        action = "接受新底本" if force else "写入底本"
        print(f"  OK  {rel}  → {BASE_DIR_REL}/{rel}（{action}，sha256={up_sha[:12]}…）")

    p = write_manifest(skill_root, video_root, entries, manifest, touch_synced=False)
    print(f"--rebase：底本已写 {len(written)} 个，待人工合并 {len(blocked)} 个；账本 {p}")
    return 1 if blocked else 0


# --------------------------------------------------------------------------
# --selftest
# --------------------------------------------------------------------------

def _wt(path: str, data: bytes | str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "wb" if isinstance(data, bytes) else "w"
    kwargs = {} if isinstance(data, bytes) else {"encoding": "utf-8", "newline": "\n"}
    with open(path, mode, **kwargs) as f:
        f.write(data)


def _selftest_files(video: str, read: str) -> None:
    """造一个极小的两上游。映射规则与真实 skill 相同。"""
    _wt(os.path.join(video, "engine", "engine.js"), "// engine\nconst REVIEW_KEY = 'v:review:';\n")
    _wt(os.path.join(video, "engine", "vendor", "mathjax.js"), "// mathjax stub\n")
    _wt(os.path.join(video, "scripts", "engine.py"),
        "DEFAULT = 'DozenTwelve/Papermorph@engine-v2.16'\nprint('engine')\n")
    _wt(os.path.join(video, "scripts", "check.py"), "print('check')\n")
    _wt(os.path.join(video, "references", "core", "engine.md"), "# engine\n")
    _wt(os.path.join(video, "assets", "templates", "book.html"), "<html>book</html>\n")
    _wt(os.path.join(video, "assets", "scorm", "launch.html"), "<html>scorm</html>\n")

    _wt(os.path.join(read, "references", "content-guide.md"), "# guide\n")
    _wt(os.path.join(read, "references", "example-book.json"), '{"title":"demo"}\n')
    _wt(os.path.join(read, "references", "schema.md"), "# schema v1\n")
    _wt(os.path.join(read, "scripts", "style_selftest.py"), "print('style')\n")
    _wt(os.path.join(read, "scripts", "validate_book.py"), "print('validate')\n")
    _wt(os.path.join(read, "assets", "sylvaread-app", "index.html"), "<html>reader</html>\n")
    _wt(os.path.join(read, "assets", "sylvaread-app", "src", "types", "bookSchema.ts"),
        "export type Book = { title: string };\n")
    _wt(os.path.join(read, "assets", "sylvaread-app", "src", "components", "ArticleRenderer.tsx"),
        "export const ArticleRenderer = () => null;\n")


class _Selftest:
    def __init__(self) -> None:
        self.failures: list[str] = []

    def check(self, cond: bool, msg: str) -> None:
        if cond:
            print(f"  ok  {msg}")
        else:
            print(f"  FAIL  {msg}")
            self.failures.append(msg)

    def run(self, script: str, skill: str, video: str, read: str, *args: str) -> tuple[int, str]:
        cmd = [sys.executable, "-I", script,
               "--skill-root", skill, "--video-skill", video, "--read-skill", read, *args]
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        proc = subprocess.run(cmd, cwd=os.path.dirname(skill), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = proc.stdout.decode("utf-8", errors="replace")
        return proc.returncode, out

    def done(self) -> int:
        if self.failures:
            print(f"\nSELFTEST FAIL（{len(self.failures)} 个断言失败）")
            return 1
        print("\nSELFTEST PASS")
        return 0


def cmd_selftest() -> int:
    t = _Selftest()
    script = os.path.abspath(__file__)
    tmp = tempfile.mkdtemp(prefix="tutorial-sync-selftest-")
    try:
        video = os.path.join(tmp, "video")
        read = os.path.join(tmp, "read")
        skill = os.path.join(tmp, "skill")
        _selftest_files(video, read)

        # 用映射把上游铺成本地初始状态，再加一个已知的本地新增文件。
        sys.path.insert(0, os.path.dirname(script))
        entries = build_entries(video, read)
        t.check(len(entries) == 15, f"映射得到 15 个托管文件（实际 {len(entries)}）")
        t.check(sum(1 for e in entries.values() if e["kind"] == "forked") == 4,
                "forked 恰好 4 个")
        for rel, e in entries.items():
            root = upstream_root(e["origin"], video, read)
            src = os.path.join(root, e["upstream"].replace("/", os.sep))
            dst = os.path.join(skill, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
        _wt(os.path.join(skill, "SKILL.md"), "---\nname: selftest\n---\n")
        _wt(os.path.join(skill, "assets", "embed-bridge.js"), "// local only\n")

        # 0) 首次 --rebase 播种 4 个 forked 底本；此后 --check 才有比较基准。
        code, out = t.run(script, skill, video, read, "--rebase")
        t.check(code == 0, "首次 --rebase exit 0")
        seeded = [rel for rel in FORKED if os.path.isfile(_base_file(skill, rel))]
        t.check(len(seeded) == 4, f"首次 --rebase 写入 4 个底本（实际 {len(seeded)}）")

        # 1) 初始一致
        code, out = t.run(script, skill, video, read, "--check")
        t.check(code == 0, "初始 --check exit 0")
        t.check("结果：一致" in out, "初始 --check 输出「一致」")

        # 2) 改一个字节 → 点名 + exit 1
        _wt(os.path.join(skill, "engine", "engine.js"), "// engine\n// DRIFT\n")
        code, out = t.run(script, skill, video, read, "--check")
        t.check(code == 1, "漂移后 --check exit 1")
        t.check("engine/engine.js" in out, "漂移后 --check 点名 engine/engine.js")

        # 3) --apply 恢复一致
        code, out = t.run(script, skill, video, read, "--apply")
        t.check(code == 0, "--apply exit 0")
        t.check(filecmp.cmp(os.path.join(skill, "engine", "engine.js"),
                            os.path.join(video, "engine", "engine.js"), shallow=False),
                "--apply 后 pristine 与上游逐字节一致")
        code, out = t.run(script, skill, video, read, "--check")
        t.check(code == 0, "--apply 后 --check exit 0")
        t.check("engine/engine.js" not in out, "--apply 后输出不再点名漂移文件")

        # 4) forked 底本登记
        code, out = t.run(script, skill, video, read, "--rebase")
        t.check(code == 0, "--rebase exit 0")
        bases = []
        for rel in FORKED:
            b = _base_file(skill, rel)
            if os.path.isfile(b):
                bases.append(rel)
        t.check(len(bases) == 4, f"vendor/base 下恰好 4 个底本（实际 {len(bases)}）")
        mp = manifest_path(skill)
        with open(mp, "r", encoding="utf-8") as f:
            man = json.load(f)
        t.check(man.get("engineRef") == "DozenTwelve/Papermorph@engine-v2.16",
                "账本 engineRef 来自上游 engine.py 的 DEFAULT")
        t.check(sum(1 for r in man["files"].values() if r.get("kind") == "forked") == 4,
                "账本里 forked 4 条")
        t.check(sum(1 for r in man["files"].values() if r.get("kind") == "pristine") == 11,
                "账本里 pristine 11 条")
        t.check(all(r.get("baseSha256") for r in man["files"].values()
                    if r.get("kind") == "forked"), "4 个 forked 都写了 baseSha256")

        # 5) --apply 永不覆盖 forked
        forked_local = os.path.join(skill, "assets", "sylvaread-app", "src", "types", "bookSchema.ts")
        _wt(forked_local, "// LOCAL FORK\n")
        code, out = t.run(script, skill, video, read, "--apply")
        with open(forked_local, "r", encoding="utf-8") as f:
            still = f.read()
        t.check(code == 0 and "LOCAL FORK" in still, "--apply 不覆盖 forked 本地内容")

        # 6) fork 之后上游又变了 → 报「需人工合并」，且 rebase 不覆盖旧底本
        _wt(os.path.join(read, "assets", "sylvaread-app", "src", "types", "bookSchema.ts"),
            "// UPSTREAM MOVED\n")
        code, out = t.run(script, skill, video, read, "--check")
        t.check(code == 1, "上游 forked 变化后 --check exit 1")
        t.check("需人工三方合并" in out, "输出含「需人工三方合并」")
        t.check("bookSchema.ts" in out, "输出点名 bookSchema.ts")
        t.check("git merge-file" in out, "输出给出 git merge-file 命令")
        base_before = _base_file(skill, "assets/sylvaread-app/src/types/bookSchema.ts")
        with open(base_before, "r", encoding="utf-8") as f:
            base_text = f.read()
        code, out = t.run(script, skill, video, read, "--rebase")
        with open(base_before, "r", encoding="utf-8") as f:
            base_after = f.read()
        t.check(code == 1, "未 --force 的 --rebase 遇到上游变化 exit 1")
        t.check(base_text == base_after, "--rebase 不擅自覆盖旧底本")
        t.check("MERGE-NEEDED" in out, "--rebase 报 MERGE-NEEDED")

        # 7) 人工确认后 --rebase --force 接受新底本
        code, out = t.run(script, skill, video, read, "--rebase", "--force")
        t.check(code == 0, "--rebase --force exit 0")
        code, out = t.run(script, skill, video, read, "--check")
        t.check(code == 0, "接受新底本后 --check exit 0")

        return t.done()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _require_upstream(path: str, label: str, sentinel: str, subdirs: tuple[str, ...]) -> str:
    path = os.path.abspath(path)
    if not os.path.isdir(path):
        raise SystemExit(f"ERROR: {label} 不存在或不是目录: {path}")
    if not os.path.exists(os.path.join(path, sentinel.replace("/", os.sep))):
        raise SystemExit(f"ERROR: {path} 不像 {label}（缺 {sentinel}）")
    for sub in subdirs:
        if not os.path.isdir(os.path.join(path, sub.replace("/", os.sep))):
            raise SystemExit(f"ERROR: {path} 不像完整的 {label}（缺目录 {sub}/）；"
                             "上游不完整时拒绝静默通过")
    return path


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    ap = argparse.ArgumentParser(
        description="hoppinzq-tutorial 上游 vendoring 治理（默认 --check）")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="比对上游（默认）")
    mode.add_argument("--apply", action="store_true", help="覆盖 pristine 并刷新账本")
    mode.add_argument("--rebase", action="store_true", help="登记 forked 上游底本")
    mode.add_argument("--selftest", action="store_true", help="跑内置自测")
    ap.add_argument("--force", action="store_true",
                    help="与 --rebase 连用：人工合并后接受新底本")
    ap.add_argument("--skill-root", default=None,
                    help="本 skill 根目录（默认：脚本所在目录的上一级）")
    ap.add_argument("--video-skill", default=None,
                    help="video 上游根（默认：兄弟目录 ../hoppinzq-video）")
    ap.add_argument("--read-skill", default=None,
                    help="read 上游根（默认：兄弟目录 ../hoppinzq-read）")
    args = ap.parse_args(argv)

    if args.selftest:
        return cmd_selftest()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    skill_root = os.path.abspath(args.skill_root or os.path.dirname(script_dir))
    siblings = os.path.dirname(skill_root)

    video = _require_upstream(
        args.video_skill or os.path.join(siblings, "hoppinzq-video"),
        "video 上游", "engine/engine.js",
        ("engine", "scripts", "references", "assets/templates", "assets/scorm"))
    read = _require_upstream(
        args.read_skill or os.path.join(siblings, "hoppinzq-read"),
        "read 上游", "assets/sylvaread-app/index.html",
        ("references", "scripts", "assets/sylvaread-app"))

    if args.apply:
        return cmd_apply(skill_root, video, read)
    if args.rebase:
        return cmd_rebase(skill_root, video, read, force=args.force)
    if args.force:
        raise SystemExit("ERROR: --force 只能与 --rebase 连用")
    return cmd_check(skill_root, video, read)


if __name__ == "__main__":
    sys.exit(main())