#!/usr/bin/env python3
"""按页码地图抽取一本书，或在地图还没定之前预览一段页码。

    uv run --with pymupdf split_pages.py book.pdf --sections sections.json --out book_pages
    uv run --with pymupdf split_pages.py book.pdf --list            # 只检查地图
    uv run --with pymupdf split_pages.py book.pdf --only ch05       # 只做一节
    uv run --with pymupdf split_pages.py book.pdf --text-only        # 只要文本层，不要图
    uv run --with pymupdf split_pages.py book.pdf --pages 1-12       # preview/，不需要 sections.json

每个 section 目录还会得到 text.md：PDF 自带的文本层，逐页整理。先读它；只有图、版式或文本层弄错的
文字才去开页面图片（比看图片便宜得多）。扫描版的书没有文本层，text.md 出来是空的。

文件按 PDF 页序命名为 page_NNNN.png（从 1 起），从不按印刷页码。脚本会拒绝有缺口或重叠的地图，
也会拒绝覆盖已有的图片或 text.md（里面可能有手打的文字），除非给了 --overwrite。这些页只是作者私人
参考，绝不会随站点发布。
"""
import argparse
import json
import re
import sys
from pathlib import Path

import pymupdf


def main():
    # Captured output (a pipe) uses the system code page on Windows; section titles may be any language.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--sections", type=Path, default=Path("sections.json"))
    ap.add_argument("--out", type=Path, default=Path("book_pages"))
    ap.add_argument("--dpi", type=int, default=150)
    ap.add_argument("--list", action="store_true", help="打印地图后停下")
    ap.add_argument("--only", nargs="+", help="只渲染这些 section 目录")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--text-only", action="store_true", help="只写 text.md，跳过图片")
    ap.add_argument("--pages", help="预览一页或一段连续页码（如 3 或 1-12），与地图无关")
    a = ap.parse_args()
    with pymupdf.open(a.pdf) as doc:
        if a.pages:
            match = re.fullmatch(r"(\d+)(?:-(\d+))?", a.pages)
            if not match:
                ap.error("--pages 需要一页或一段页码，如 3 或 1-12")
            start, end = int(match[1]), int(match[2] or match[1])
            if not 1 <= start <= end <= len(doc):
                ap.error(f"--pages 必须在 1-{len(doc)} 之内且升序")
            if a.only:
                ap.error("预览用 --pages，按地图做分节用 --only")
            sections = [{"folder": "preview", "title": f"第 {start}-{end} 页", "start": start, "end": end}]
        else:
            sections = json.loads(a.sections.read_text(encoding="utf-8-sig"))   # PowerShell 5.1 writes a BOM
            nxt, seen = 1, set()
            for s in sections:
                f, st, en = s["folder"], s["start"], s["end"]
                if not f or "/" in f or "\\" in f or f in (".", "..") or f in seen:
                    ap.error(f"目录名非法或重复：{f!r}")
                if st != nxt or en < st or en > len(doc):
                    ap.error(f"页码必须连续、不重叠：{f}（{st}-{en}），应以 {nxt} 开始")
                seen.add(f)
                nxt = en + 1
            if nxt != len(doc) + 1:
                ap.error(f"地图止于第 {nxt - 1} 页；PDF 共有 {len(doc)} 页")
            if a.only:
                unknown = set(a.only) - seen
                if unknown:
                    ap.error(f"未知的 section 目录：{', '.join(sorted(unknown))}")
        print(f"{len(doc)} 页，{len(sections)} 个 section，{a.dpi} dpi")
        if a.list:
            for s in sections:
                print(f'{s["folder"]}: {s["start"]}-{s["end"]}  {s["title"]}')
            return
        todo = [s for s in sections if not a.only or s["folder"] in a.only]
        kept = made = 0
        for s in todo:
            d = a.out / s["folder"]
            d.mkdir(parents=True, exist_ok=True)
            text = [f"## page {p}\n\n{doc[p - 1].get_text().strip()}\n" for p in range(s["start"], s["end"] + 1)]
            md = d / "text.md"   # kept unless --overwrite: it may hold text typed in by hand (a scanned book)
            if a.overwrite or not md.exists():
                md.write_text(f"# {s['title']}\n\n" + "\n".join(text), encoding="utf-8")
            if a.text_only:
                continue
            for p in range(s["start"], s["end"] + 1):
                target = d / f"page_{p:04d}.png"
                if target.exists() and not a.overwrite:
                    kept += 1; continue
                made += 1
                tmp = target.with_suffix(".tmp")     # never leave half an image behind
                tmp.write_bytes(doc[p - 1].get_pixmap(dpi=a.dpi, colorspace=pymupdf.csRGB, alpha=False).tobytes("png"))
                tmp.replace(target)
            print(f'{s["folder"]}: {s["start"]}-{s["end"]} 完成', flush=True)
        manifest_dir = a.out / "preview" if a.pages else a.out
        mf = manifest_dir / "manifest.json"
        old = json.loads(mf.read_text(encoding="utf-8")).get("dpi") if mf.exists() else None
        dpi = a.dpi
        if kept:   # pages already there stay at the size they were made at, which may not be --dpi
            dpi = a.dpi if old == a.dpi else (old or "unknown") if not made else "mixed"
            print(f"已有 {kept} 页按原样保留{f'（当时按 {old} dpi 做的）' if old and old != a.dpi else ''}；"
                  "--overwrite 会重新渲染它们" + (f"：manifest 里写的是 dpi {dpi!r}" if dpi != a.dpi else ""), flush=True)
        manifest = {"source": a.pdf.name, "page_count": len(doc), "dpi": dpi,
                    "page_numbering": "按 PDF 页序从 1 起，不按印刷页码",
                    "filename_pattern": "page_{pdf_page:04d}.png", "sections": sections}
        mf.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()