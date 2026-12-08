#!/usr/bin/env python3
"""竖屏片子安全框之外的文字——手机端信息流会把标题、字幕和按钮画在舞台上方。

    uv run --with playwright python safe.py chNN --url http://localhost:8765/<book>/ [--query tags] [--step 0.25]

在 beat 时钟上每隔 --step 秒对每个 beat 采样（按 strip.py 设置的那样），列出在 900 x 1600 舞台的 x 50-810、
y 130-1290 之外、连续两次采样都看到的每段文字（只在一帧里滑过边缘的字不列出；原地滚动的数字，counter() 或滚动的
数字，会列出，尽管其文字每次采样都在变），每个 beat 每段文字只列一次，附第一次越界的时间与它的框。beat 的最后一帧
总会采样。框是文字的轮廓（不含描边），上下各去掉高度的 20 %（大写字母约占字体高度中间 60 %）；文字不透明度（连同
所有父元素）超过 0.5 才算。--query 会加到页面的 query 上（tags：显示来源与 AI 标签，与 export.py 在竖屏片子上
显示的一样）。任何文字越界时退出码为 1，脚本可以依赖它。
"""
import argparse, asyncio, sys
from playwright.async_api import async_playwright
from browsers import answers, exe

BOX = (50, 810, 130, 1290)   # x0, x1, y0, y1 on the 900 x 1600 stage
JS = """([x0, x1, y0, y1]) => { const st = document.getElementById('stage'), r = st.getBoundingClientRect(), k = SW / r.width, out = [];
  const ids = window.__safeIds = window.__safeIds || new WeakMap();   // each text element's number, to follow it across samples
  for (const e of st.querySelectorAll('text')) {
    if (!ids.has(e)) ids.set(e, ids.size = (ids.size || 0) + 1);
    let o = 1; for (let n = e; n && n !== st; n = n.parentElement) o *= +getComputedStyle(n).opacity;
    if (o < .5 || !e.textContent.trim()) continue;
    const b = e.getBoundingClientRect(); if (b.width < 1) continue;   // in a panel not shown
    const l = (b.left - r.left) * k, rt = (b.right - r.left) * k, t = (b.top - r.top) * k, bt = (b.bottom - r.top) * k, h = bt - t;
    if (l < x0 || rt > x1 || t + .2 * h < y0 || bt - .2 * h > y1) out.push([ids.get(e), e.textContent.trim(), `[${l|0}-${rt|0}, ${t|0}-${bt|0}]`]);
  } return out; }"""


async def main(a):
    url = f"{a.url}{a.chapter}/"
    answers(url)
    q = a.query + "&" if a.query else ""
    async with async_playwright() as p:
        b = await p.chromium.launch(**exe())
        pg = await b.new_page(viewport={"width": 940, "height": 1700}, reduced_motion="reduce")
        await pg.goto(f"{url}?{q}beat=0&t=0"); await pg.wait_for_timeout(500)
        n, sw, sh = await pg.evaluate("[BEATS.length, SW, SH]")
        if sw > sh: sys.exit(f"{url} 是横版舞台（{sw} x {sh}）；安全框是给竖屏片子的")
        bad = 0
        for i in range(n):
            await pg.goto(f"{url}?{q}beat={i}&t=0"); await pg.wait_for_timeout(300)
            bid, end = await pg.evaluate("[BEATS[P.i].id, P.end]")
            prev, seen = {}, {}
            for t in [k * a.step for k in range(int((end - .05) / a.step) + 1)] + [end - .05]:
                await pg.evaluate(f"P.t = {t}; evalTo({t})")
                cur = {k: (text, box) for k, text, box in await pg.evaluate(JS, BOX)}   # k: a word's index, not the beat's i
                for k, (text, box) in cur.items():   # out twice running: still in place, or a number rolling in place
                    if k in prev and (prev[k][1] == box or prev[k][0] != text): seen.setdefault(k, (round(t, 2), f"{text} {box}"))
                prev = cur
            for t, s in seen.values(): print(f"{bid:10s} t={t:5.2f}  {s}"); bad += 1
        await b.close()
    print(bad, "段文字在安全框 x %d-%d, y %d-%d 之外" % BOX)
    return 1 if bad else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("chapter", help="章目录（在 --url 之下），例如 ch03")
    ap.add_argument("--url", required=True, help="用 HTTP 提供的书，例如 http://localhost:8765/<book>/")
    ap.add_argument("--query", default="", help="额外的页面 query，例如 tags")
    ap.add_argument("--step", type=float, default=.25, help="两次采样之间的秒数（默认 0.25）")
    a = ap.parse_args(); a.url = a.url.rstrip("/") + "/"
    sys.exit(asyncio.run(main(a)))
