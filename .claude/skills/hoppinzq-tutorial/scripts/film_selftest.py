#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""film_selftest.py — film_embed 校验分支的自测（纯标准库，与 validate_book.py 同目录）。

用真片子 papermorph/site/agent-02-tooluse 做 fixture：按镜像规则拷进临时
app/public/films/agent-02-tooluse/（该片是共享 lib 布局，章内引用 ../../lib/…，所以
public/films/lib 也要从 papermorph/site/lib 拷；BGM 是章内本地的），再造一本只含
一个 film_embed block 的最小书卷。正例断言 0 ERROR，反例逐条断言命中对应检查；
最后复跑金标准书与 style_selftest，证明没动规则集合、没污染金标准。

退出码: 0 = 全部通过；1 = 有失败项。
"""

import atexit
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(os.path.dirname(SKILL)))  # .claude/skills/<skill> → 仓库根
VALIDATE = os.path.join(HERE, "validate_book.py")
STYLE = os.path.join(HERE, "style_selftest.py")
EXAMPLE = os.path.join(SKILL, "references", "example-book.json")
FILM_SRC = os.environ.get("FILM_SRC") or os.path.join(REPO, "papermorph", "site", "agent-02-tooluse")
LIB_SRC = os.environ.get("FILM_LIB_SRC") or os.path.join(REPO, "papermorph", "site", "lib")


def synthetic_fixture():
    """papermorph/site 在本仓库已移除时的兜底 fixture：只造 validate 会核验的那几样。
    布局与真片子一致（章内 ../../lib/ 引用共享 lib），幕 id 与 BEATS 常量保持一致。"""
    root = tempfile.mkdtemp(prefix="film-fixture-")
    atexit.register(lambda: shutil.rmtree(root, ignore_errors=True))
    lib = os.path.join(root, "lib")
    book = os.path.join(root, "agent-02-tooluse")
    ch = os.path.join(book, CH)
    audio = os.path.join(ch, "audio", "zh")
    os.makedirs(lib)
    os.makedirs(audio)
    os.makedirs(os.path.join(book, "img"))
    with open(os.path.join(lib, "engine.css"), "w", encoding="utf-8") as f:
        f.write("/* synthetic fixture engine.css */\n")
    with open(os.path.join(book, "img", "cover.webp"), "wb") as f:
        f.write(b"\x00" * 2048)
    beats = "\n".join(
        "  ['%s', '%s', (m, D) => {}, { pre: 0.5 }]," % (bid, title) for bid, title in BEATS)
    html = """<!doctype html>
<html lang="zh">
<head>
<meta charset="utf-8">
<title>%s</title>
<link rel="stylesheet" href="../../lib/engine.css">
</head>
<body>
<script>
'use strict';
const CHAPTER = { number: 1, title: '六件工具，一个循环', minutes: 2, language: 'zh', lead: false };
const BEATS = [
%s
].map(([id, title, run, extra]) => ({ id, title, run, ...extra }));
</script>
</body>
</html>
""" % (SLUG, beats)
    with open(os.path.join(ch, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)
    timings = "window.TIMINGS = {\n" + ",\n".join(
        '  "%s": { "dur": 19.5, "marks": {}, "cues": [] }' % bid for bid, _ in BEATS) + "\n};\n"
    with open(os.path.join(audio, "timings.js"), "w", encoding="utf-8") as f:
        f.write(timings)
    for bid, _ in BEATS:
        with open(os.path.join(audio, bid + ".mp3"), "wb") as f:
            f.write(b"\xff\xfb\x90\x00" * 512)
    return book, lib


def ensure_fixture():
    """FILM_SRC/LIB_SRC 缺失时退回内置合成 fixture（并打印说明）。"""
    global FILM_SRC, LIB_SRC
    if os.path.isdir(FILM_SRC) and os.path.isdir(LIB_SRC):
        return
    print("… 未找到 papermorph/site fixture，改用内置合成 fixture（validate 核验项相同）")
    FILM_SRC, LIB_SRC = synthetic_fixture()
SLUG = "agent-02-tooluse"
CH = "ch01"
BEATS = [
    ("open", "片头"), ("tools", "六件工具"), ("search", "搜内容"),
    ("bash", "护栏"), ("run", "真实运行"), ("code", "代码"), ("end", "尾声"),
]
FAILS = []


def check(desc, cond, detail=""):
    if cond:
        print("✓ %s" % desc)
    else:
        FAILS.append(desc)
        print("✗ %s" % desc)
        if detail:
            for line in detail.rstrip().splitlines()[-12:]:
                print("    " + line)


def tail(out, n=12):
    return "\n".join(out.rstrip().splitlines()[-n:])


def error_counts(out):
    """从摘要行取 (结构 ERROR, 文风 ERROR)；格式变了返回 None。"""
    m = re.search(r"结构: ERROR (\d+) · WARN (\d+).*?文风: ERROR (\d+) · WARN (\d+)", out, re.S)
    return (int(m.group(1)), int(m.group(3))) if m else None


# ---------------------------------------------------------------- fixture
def make_app(td, with_lib=True):
    """临时 app/：public/films/<slug>/ + public/films/lib + src/data/imported-books/。"""
    app = os.path.join(td, "app")
    public = os.path.join(app, "public")
    films = os.path.join(public, "films")
    os.makedirs(films)
    shutil.copytree(FILM_SRC, os.path.join(films, SLUG))
    if with_lib:
        shutil.copytree(LIB_SRC, os.path.join(films, "lib"))
    bookdir = os.path.join(app, "src", "data", "imported-books")
    os.makedirs(bookdir)
    return app, public, bookdir


def film_block(**over):
    blk = {
        "type": "film_embed",
        "title": "六件工具，一个循环",
        "src": "films/%s/%s/index.html" % (SLUG, CH),
        "caption": "两分半演示：工具从一件扩到六件，循环一行没改。",
        "poster": "films/%s/img/cover.webp" % SLUG,
        "durationSeconds": 141,
        "height": 900,
        "credit": "画面与旁白来自 hoppinzq-module-agent-02-tooluse。",
        "beats": [{"id": bid, "title": title, "at": 0.5} for bid, title in BEATS],
    }
    blk.update(over)
    return blk


def make_book(block=None):
    return {
        "schemaVersion": "1.0.0",
        "id": "film-embed-selftest",
        "slug": "film-embed-selftest",
        "title": "片子嵌入自测",
        "subtitle": "用 agent-02 的工具清单演示片验证 film_embed",
        "repoName": "agent-02-tooluse",
        "languageStack": ["JavaScript"],
        "license": "MIT",
        "updatedAt": "2026-12-08",
        "summary": "把 agent-02 的工具清单演示片嵌进书卷，核验片子资源闭包、幕序与时长。",
        "quickMetrics": {"filesAnalyzed": 1, "coreModules": 1, "readingTimeMinutes": 1, "entryPoints": []},
        "chapters": [{
            "id": "ch-film",
            "title": "演示片",
            "articles": [{
                "id": "film",
                "slug": "film",
                "chapterTitle": "演示片",
                "title": "六件工具的演示片",
                "subtitle": "工具从一件扩到六件，循环一行没改",
                "readingMinutes": 1,
                "viewsLabel": "演示片",
                "scopeLabel": "适用: 自测",
                "updatedAt": "2026-12-08",
                "leadSummary": "先看两分半演示，再回到源码核对工具清单与护栏。",
                "relatedFiles": [],
                "sections": [{
                    "id": "sec-film",
                    "title": "章内演示",
                    "level": 2,
                    "blocks": [block or film_block()],
                }],
            }],
        }],
        "fileTree": [],
        "glossary": [],
        "entryGuide": {
            "prerequisites": [],
            "setupSteps": [{"title": "打开书卷", "command": "npm run dev", "note": "在阅读器里点播放"}],
        },
    }


def write_book(path, book):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(book, f, ensure_ascii=False, indent=2)


def run_validate(book_path, public_root=None):
    # 自测 fixture 与金标准是「schema/文风」最小书卷，不是 zread 粒度产物：
    # 显式关闭粒度闸，只验证 film_embed 分支与文风回归。
    cmd = [sys.executable, VALIDATE, book_path, "--granularity", "standard"]
    if public_root:
        cmd += ["--public-root", public_root]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def run_script(path, args=None):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.run([sys.executable, path] + (args or []), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def patch_chapter(public, old, new):
    path = os.path.join(public, "films", SLUG, CH, "index.html")
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    if old not in text:
        raise AssertionError("fixture 里找不到要替换的片段: %r" % old)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.replace(old, new, 1))


def inject_silent_beat(public):
    """在 BEATS 末尾插一个第四槽 { dur: 2 } 的静默幕（无旁白、无 mp3）。"""
    path = os.path.join(public, "films", SLUG, CH, "index.html")
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    anchor = "].map(([id, title, run, extra])"
    if anchor not in text:
        raise AssertionError("fixture 里找不到 BEATS 的 ].map 收尾")
    line = "  ['silent', '定格', (m, D) => {}, { dur: 2 }],\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.replace(anchor, line + anchor, 1))


def add_stale_timings_key(public):
    """给 timings.js 加一个不在 BEATS 里的旧键（tts.py 不替删旧文件时的真实残留）。"""
    path = os.path.join(public, "films", SLUG, CH, "audio", "zh", "timings.js")
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    old = "window.TIMINGS = {"
    if old not in text:
        raise AssertionError("fixture timings.js 里找不到 window.TIMINGS = {")
    new = old + '\n "stale": {\n  "dur": 9.0\n },'
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.replace(old, new, 1))


# ---------------------------------------------------------------- cases
def case_positive():
    with tempfile.TemporaryDirectory(prefix="film-positive-") as td:
        _, public, bookdir = make_app(td)
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, make_book())
        rc, out = run_validate(bp, public)
        counts = error_counts(out)
        check("正例：真片子镜像 + 最小书卷 → 0 ERROR（结构/文风都是 0）",
              rc == 0 and counts == (0, 0), "rc=%d counts=%s\n%s" % (rc, counts, tail(out)))
        check("正例：桥 script tag 缺失只给 WARN（真片子没有 embed-bridge.js）",
              "embed-bridge.js" in out and "WARN" in out and rc == 0, tail(out))

        # 不传 --public-root，走 imported-books 路径推断
        rc2, out2 = run_validate(bp)
        check("推断：省略 --public-root 时从 app/src/data/imported-books 上跳找到 public/",
              rc2 == 0 and "无法核验片子资源" not in out2 and error_counts(out2) == (0, 0), tail(out2))


def case_silent_beat():
    with tempfile.TemporaryDirectory(prefix="film-silent-") as td:
        _, public, bookdir = make_app(td)
        inject_silent_beat(public)
        blk = film_block()
        blk["beats"] = list(blk["beats"]) + [{"id": "silent", "title": "定格", "at": 0.5}]
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, make_book(blk))
        rc, out = run_validate(bp, public)
        check("正例：第四槽 { dur: 2 } 的静默幕（无 mp3、无 timings 条目）→ 0 ERROR",
              rc == 0 and error_counts(out) == (0, 0), "rc=%d\n%s" % (rc, tail(out)))


def case_stale_timings_key():
    with tempfile.TemporaryDirectory(prefix="film-stale-") as td:
        _, public, bookdir = make_app(td)
        add_stale_timings_key(public)
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, make_book())
        rc, out = run_validate(bp, public)
        check("兼容：TIMINGS 多一个旧键 → 只 WARN（残留旧 mp3），不阻断",
              rc == 0 and "stale" in out and "WARN" in out and error_counts(out) == (0, 0),
              "rc=%d\n%s" % (rc, tail(out)))


def case_src_missing():
    with tempfile.TemporaryDirectory(prefix="film-src-missing-") as td:
        _, public, bookdir = make_app(td)
        book = make_book(film_block(src="films/%s/ch99/index.html" % SLUG))
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, book)
        rc, out = run_validate(bp, public)
        check("反例：src 指向不存在的章 → ERROR「片子入口 … 不存在」",
              rc == 1 and "片子入口" in out and "不存在" in out, "rc=%d\n%s" % (rc, tail(out)))


def case_lib_not_copied():
    with tempfile.TemporaryDirectory(prefix="film-no-lib-") as td:
        _, public, bookdir = make_app(td, with_lib=False)  # 故意不搬共享 lib
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, make_book())
        rc, out = run_validate(bp, public)
        check("反例：逃逸到书外的 ../../lib/engine.css 没搬 → ERROR「在 public/films/ 中不存在」",
              rc == 1 and "../../lib/engine.css" in out and "不存在" in out, "rc=%d\n%s" % (rc, tail(out)))


def case_escape_beyond_films():
    with tempfile.TemporaryDirectory(prefix="film-escape-") as td:
        _, public, bookdir = make_app(td)
        patch_chapter(public, 'href="../../lib/engine.css"', 'href="../../../escape.css"')
        with open(os.path.join(public, "escape.css"), "w", encoding="utf-8") as f:
            f.write("body{}\n")
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, make_book())
        rc, out = run_validate(bp, public)
        check("反例：引用逃出 public/films/ 根 → ERROR「逃逸到 films/ 根之外」",
              rc == 1 and "逃逸到 films/ 根之外" in out, "rc=%d\n%s" % (rc, tail(out)))


def case_empty_mp3():
    with tempfile.TemporaryDirectory(prefix="film-mp3-") as td:
        _, public, bookdir = make_app(td)
        mp3 = os.path.join(public, "films", SLUG, CH, "audio", "zh", "open.mp3")
        with open(mp3, "wb"):
            pass
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, make_book())
        rc, out = run_validate(bp, public)
        check("反例：幕 mp3 是空文件 → ERROR「open.mp3 是空文件」",
              rc == 1 and "open.mp3" in out and "空文件" in out, "rc=%d\n%s" % (rc, tail(out)))


def case_beats_fewer():
    with tempfile.TemporaryDirectory(prefix="film-beats-missing-") as td:
        _, public, bookdir = make_app(td)
        blk = film_block()
        blk["beats"] = [b for b in blk["beats"] if b["id"] != "end"]
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, make_book(blk))
        rc, out = run_validate(bp, public)
        check("反例：beats 少一项 → ERROR「beats 与片子章内 BEATS 不一致：缺少 ['end']」",
              rc == 1 and "beats 与片子章内 BEATS 不一致" in out and "缺少" in out and "end" in out,
              "rc=%d\n%s" % (rc, tail(out)))


def case_beats_extra():
    with tempfile.TemporaryDirectory(prefix="film-beats-extra-") as td:
        _, public, bookdir = make_app(td)
        blk = film_block()
        blk["beats"] = list(blk["beats"]) + [{"id": "ghost", "title": "幽灵幕", "at": 0.5}]
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, make_book(blk))
        rc, out = run_validate(bp, public)
        check("反例：beats 多一项 → ERROR「beats 与片子章内 BEATS 不一致：多出 ['ghost']」",
              rc == 1 and "beats 与片子章内 BEATS 不一致" in out and "多出" in out and "ghost" in out,
              "rc=%d\n%s" % (rc, tail(out)))


def case_at_out_of_range():
    with tempfile.TemporaryDirectory(prefix="film-at-") as td:
        _, public, bookdir = make_app(td)
        blk = film_block()
        blk["beats"] = [dict(b) for b in blk["beats"]]
        blk["beats"][0]["at"] = 999
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, make_book(blk))
        rc, out = run_validate(bp, public)
        check("反例：beats[].at 越界 → 只 WARN（退出码仍 0）",
              rc == 0 and "WARN" in out and "at=999.00s 超出" in out and "估计时长" in out,
              "rc=%d\n%s" % (rc, tail(out)))


def case_bad_timings():
    with tempfile.TemporaryDirectory(prefix="film-timings-") as td:
        _, public, bookdir = make_app(td)
        with open(os.path.join(public, "films", SLUG, CH, "audio", "zh", "timings.js"),
                  "w", encoding="utf-8") as f:
            f.write("window.TIMINGS = {oops")
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, make_book())
        rc, out = run_validate(bp, public)
        check("反例：timings.js 损坏 → ERROR「timings.js 无法解析」",
              rc == 1 and "timings.js 无法解析" in out, "rc=%d\n%s" % (rc, tail(out)))


def case_language_mismatch():
    with tempfile.TemporaryDirectory(prefix="film-lang-") as td:
        _, public, bookdir = make_app(td)
        patch_chapter(public, "language: 'zh'", "language: 'en'")
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, make_book())
        rc, out = run_validate(bp, public)
        check("反例：CHAPTER.language 与 audio/<lang>/ 不符 → ERROR「audio/en/ 不存在」",
              rc == 1 and "audio/en" in out and "不存在" in out, "rc=%d\n%s" % (rc, tail(out)))


def case_leading_slash():
    with tempfile.TemporaryDirectory(prefix="film-slash-") as td:
        _, public, bookdir = make_app(td)
        book = make_book(film_block(
            src="/films/%s/%s/index.html" % (SLUG, CH),
            poster="/films/%s/img/cover.webp" % SLUG,
        ))
        bp = os.path.join(bookdir, "film.book.json")
        write_book(bp, book)
        rc, out = run_validate(bp, public)
        check("约定：src/poster 带前导斜杠 → 仍接受，但两者都 WARN",
              rc == 0 and "src 以 / 开头" in out and "poster 以 / 开头" in out,
              "rc=%d\n%s" % (rc, tail(out)))


def case_gold():
    rc, out = run_validate(EXAMPLE)
    check("回归：references/example-book.json 仍 0 ERROR 0 WARN",
          rc == 0 and error_counts(out) == (0, 0), "rc=%d\n%s" % (rc, tail(out)))
    rc2, out2 = run_script(STYLE)
    check("回归：style_selftest.py 仍全部通过（规则集合未被改动）",
          rc2 == 0 and "自测全部通过" in out2, "rc=%d\n%s" % (rc2, tail(out2, 6)))


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    ensure_fixture()

    print("—— 正例：真片子镜像 ——")
    case_positive()
    case_silent_beat()
    print("—— 兼容：旧 timings 残留 ——")
    case_stale_timings_key()
    print("—— 反例：每种失败都必须被点名 ——")
    case_src_missing()
    case_lib_not_copied()
    case_escape_beyond_films()
    case_empty_mp3()
    case_beats_fewer()
    case_beats_extra()
    case_at_out_of_range()
    case_bad_timings()
    case_language_mismatch()
    case_leading_slash()
    print("—— 回归：金标准与文风规则 ——")
    case_gold()

    print("=" * 46)
    if FAILS:
        print("✗ film_selftest 失败 %d 项" % len(FAILS))
        for name in FAILS:
            print("  - " + name)
        sys.exit(1)
    print("✓ film_selftest 全部通过（正例 4 · 反例 9 · 兼容 1 · 约定 1 · 回归 2）")
    sys.exit(0)


if __name__ == "__main__":
    main()