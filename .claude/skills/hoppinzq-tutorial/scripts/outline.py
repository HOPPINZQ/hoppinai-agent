#!/usr/bin/env python3
"""从 PDF 书签起草 sections.json（一本书的页码地图）。

    uv run --with pymupdf outline.py book.pdf                 # 显示书签树
    uv run --with pymupdf outline.py book.pdf --level 2 -o sections.json

--level 是标记章的那一层书签深度（先看一遍书签树）。往上一层的父书签（单元、部分）记为每章的
"unit"；单元的标题页放在它第一章的开头，而 "chapter_start" 保留章本身开始的那一页。第一章之前的页成为
"00_front"；最后一章自身书签范围之后的页成为 "99_back"。每一页 PDF 都正好落在一个 section 里，
按 PDF 页序编号（从 1 起），而不是按印刷页码。若某章书签指向它相邻书签之间的页之外（目标错了，例如
第 1 页），就把它移到该空隙里正文含它标题的第一页（标题在 "Chapter N:" 之后；前一章提到它的页也算），
或直接丢掉、让前一章顺势延续；两种情况都会告警点名：请手工核对该章各页。两章落在同一页时以“请手工修正”停下。

没有可用的章书签时，用 split_pages.py book.pdf --pages 1-12 渲染目录页，再据这些页写 sections.json。
它的 JSON 数组覆盖每一页 PDF 一次：
[{"folder":"00_front","title":"前置内容","start":1,"end":12},
 {"folder":"ch01","title":"章标题","start":13,"end":40,"unit":"第一部分"}, ...]
按实际 PDF 调整边界；start/end 是包含在内的 PDF 页码。
"""
import argparse
import json
import re
import sys
from pathlib import Path

import pymupdf

FLAT_PDF_HINT = ("用 split_pages.py book.pdf --pages 1-12 渲染目录页，"
                 "再据这些页写 sections.json（schema 见 outline.py --help）。")


def repair(chapters, doc):
    """Chapter bookmarks outside the longest run of rising pages (a wrong target): moved to the first page between
    their neighbours whose text holds the title, or dropped (the chapter before runs on). Each repair is a warning."""
    pages = [p for _, _, p in chapters]
    best = []   # best[k]: the longest run of pages that ends at bookmark k, never falling (two on a page: fix by hand)
    for k, p in enumerate(pages):
        best.append(max((best[j] for j in range(k) if pages[j] <= p), key=len, default=[]) + [k])
    keep = set(max(best, key=len))
    out = []
    for k, (i, title, page) in enumerate(chapters):
        if k in keep:
            out.append((i, title, page)); continue
        lo = out[-1][2] if out else 0
        hi = next((pages[j] for j in range(k + 1, len(pages)) if j in keep), len(doc) + 1)
        key = " ".join(re.sub(r"^\s*(chapter|ch\.?)?\s*\d+[.:]?\s*", "", title, flags=re.I).split()).lower()
        found = next((p for p in range(lo + 1, hi) if key and key in " ".join(doc[p - 1].get_text().split()).lower()), None)
        if found:
            print(f"警告：书签 {title!r} 指向第 {page} 页，落在 {lo}-{hi} 之外：已放到第 {found} 页——"
                  f"该范围内第一页正文含它标题的页。请核对。", file=sys.stderr)
            out.append((i, title, found))
        else:
            print(f"警告：书签 {title!r} 指向第 {page} 页，落在 {lo}-{hi} 之外，而该范围内没有一页含它的标题："
                  "已丢掉，前一章顺势延续。请核对。", file=sys.stderr)
    return out


def main():
    # Captured output (a pipe) uses the system code page on Windows; bookmark titles may be any language.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--level", type=int, help="章所在的书签深度；省略则打印书签树")
    ap.add_argument("-o", "--output", type=Path, help="在这里写 sections.json（默认：打印）")
    a = ap.parse_args()
    doc = pymupdf.open(a.pdf)
    toc = doc.get_toc()                     # [level, title, page]
    n = len(doc)
    if not toc:
        sys.exit(f"没有书签。{FLAT_PDF_HINT}")
    if a.level is None:
        for lv, title, page in toc:
            print(f"{'  ' * (lv - 1)}[{lv}] p{page}  {title}")
        if len(toc) < 2:
            print(f"\n{n} 页，只有一个书签：它没有把书分成章。{FLAT_PDF_HINT}")
        else:
            print(f"\n{n} 页。用 --level N 重跑（N 是条目即章的那层深度）。")
        return

    chapters = [(i, t, p) for i, (lv, t, p) in enumerate(toc) if lv == a.level and p >= 1]
    if not chapters:
        sys.exit(f"第 {a.level} 层没有书签。")
    chapters = repair(chapters, doc)
    # The first bookmark after the last chapter that is not inside it (an index, appendix, ...) ends the chapters.
    last_i = chapters[-1][0]
    after = next((p for lv, t, p in toc[last_i + 1:] if lv <= a.level and p > chapters[-1][2]), n + 1)

    def parent(i):
        for lv, t, p in reversed(toc[:i]):
            if lv < a.level:
                return t, p
        return None, None

    sections, starts = [], []
    for k, (i, title, page) in enumerate(chapters):
        unit, upage = parent(i)
        first_in_unit = unit is not None and (k == 0 or parent(chapters[k - 1][0])[0] != unit)
        start = upage if first_in_unit and upage < page else page
        starts.append(start)
        s = {"folder": f"ch{k + 1:02d}", "title": title, "start": start, "end": None, "chapter_start": page}
        if unit:
            s["unit"] = unit
        sections.append(s)
    for k, s in enumerate(sections):
        s["end"] = (starts[k + 1] if k + 1 < len(starts) else after) - 1
    if starts[0] > 1:
        sections.insert(0, {"folder": "00_front", "title": "前置内容", "start": 1, "end": starts[0] - 1})
    if after <= n:
        sections.append({"folder": "99_back", "title": "后置内容", "start": after, "end": n})
    for s in sections:
        if s["end"] < s["start"]:
            sys.exit(f"{s['folder']} 的页码范围不对（{s['start']}-{s['end']}）；书签乱序了吗？请手工修正。")
    text = json.dumps(sections, ensure_ascii=False, indent=2) + "\n"
    if a.output:
        a.output.write_text(text, encoding="utf-8")
        print(f"{len(sections)} 个分节，{sum(1 for s in sections if s['folder'].startswith('ch'))} 章 -> {a.output}")
    else:
        print(text)
    if len(chapters) < 2:
        sys.stdout.flush()                  # keep the hint after the result when both streams are captured
        print(f"第 {a.level} 层只有一章。如果这本书还有更多章，说明它的书签没标出来。"
              f"{FLAT_PDF_HINT}", file=sys.stderr)


if __name__ == "__main__":
    main()