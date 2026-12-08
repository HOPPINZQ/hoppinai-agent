#!/usr/bin/env python3
"""找开场空白：旁白已经开口，画面却还是空的。

    python3 SKILL/scripts/serve.py 8765 site &
    uv run --with playwright check_blank.py site/<book> --url http://localhost:8765/<book>/    # 每一章
    uv run --with playwright check_blank.py site/history ch05 ch06 --url http://localhost:8765/history/
    LIMIT=0.6 uv run --with playwright check_blank.py site/<book> --url ...                     # 更严格

book_dir 里放着 chNN 目录；--url 是这个目录在 HTTP 上的地址。对每个课文节拍（问题节拍跳过），
若画面在节拍开头附近持续空白超过 LIMIT 秒（默认 1），就打印：章、节拍序号、节拍 id、空白起、空白止、秒数。
否则打印一行说没有找到。找到东西时退出码为 1。
课文片工具：绘本片的手绘布景始终在台上，所以绘本章（加载了 paper.js）会跳过并说明；
它的开场请用 strip.py 与 still.py 检查。
"""
import argparse, asyncio, os, sys
from pathlib import Path
from playwright.async_api import async_playwright
from browsers import answers, exe

LIMIT = float(os.environ.get("LIMIT", "1.0"))
PROBE = r"""
(i) => {
  seek(i, false);
  const b = BEATS[i], tm = TIMINGS[b.id], pre = b.pre || 0, first = pre + (tm.cues[0] || [0])[0];   // the speech starts `pre` s in
  const visible = () => {   // drawn leaves whose opacity, multiplied up to the scene, is above .05
    let n = 0;
    for (const e of scene.querySelectorAll('text,path,circle,rect,ellipse,line,polygon,image')) {
      if (e.closest('.qlayer')) continue;
      let o = 1, x = e;
      while (x && x !== scene) { o *= +(x.getAttribute('opacity') ?? 1); if (x.style && x.style.visibility === 'hidden') o = 0; x = x.parentNode; }
      const r = e.getBoundingClientRect();
      if (o >= .05 && (r.width >= 2 || r.height >= 2)) n++;
    }
    return n;
  };
  const out = [];
  for (let t = 0; t <= Math.min(P.end, pre + 12); t += .2) { P.t = t; evalTo(t); out.push([+t.toFixed(1), visible()]); }
  return { id: b.id, ask: !!b.ask, first, dur: P.end, out };
}
"""


async def main(book: Path, chapters, url):
    found, checked = [], []
    for ch in chapters:
        answers(f"{url}{ch}/index.html")
    async with async_playwright() as p:
        browser = await p.chromium.launch(**exe())
        pg = await browser.new_page(viewport={"width": 1600, "height": 960})
        for ch in chapters:
            await pg.goto(f"{url}{ch}/index.html?beat=0&t=0"); await pg.wait_for_timeout(300)
            if await pg.evaluate("typeof jit === 'function'"):
                print(f"{ch}：绘本片，已跳过（check_blank 用于课文片；请用 strip.py 与 still.py）"); continue
            checked.append(ch)
            for i in range(await pg.evaluate("BEATS.length")):
                r = await pg.evaluate(PROBE, i)
                if r["ask"] or r["id"] == "finish":
                    continue
                empty = [t for t, c in r["out"] if c == 0]
                if not empty or empty[0] >= 3:
                    continue
                start = max(empty[0], r["first"])
                end = next((t for t, c in r["out"] if t > empty[0] and c > 0), r["dur"])
                if end - start > LIMIT:
                    found.append((ch, i, r["id"], round(start, 1), round(end, 1), round(end - start, 1)))
        await browser.close()
    for row in found:
        print(*row)
    if not found and checked: print(f"{', '.join(checked)} 里没有开场空白")
    return 1 if found else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("book_dir", type=Path)
    ap.add_argument("chapters", nargs="*")
    ap.add_argument("--url", required=True, help="这本书在 HTTP 上的地址，如 http://localhost:8765/<book>/")
    a = ap.parse_args()
    if not a.book_dir.is_dir():
        ap.error(f"书目录不存在：{a.book_dir}")
    chs = a.chapters or sorted(d.name for d in a.book_dir.glob("ch[0-9][0-9]") if d.is_dir())
    if not chs:
        ap.error(f"{a.book_dir} 里没有章目录")
    missing = [ch for ch in chs if not (a.book_dir / ch / "index.html").is_file()]
    if missing:
        ap.error(f"找不到章页面：{', '.join(missing)}")
    sys.exit(asyncio.run(main(a.book_dir, chs, a.url if a.url.endswith("/") else a.url + "/")))