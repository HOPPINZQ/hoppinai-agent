#!/usr/bin/env python3
"""在 Firefox 里测某一章每个 beat 的帧耗时：时钟按墙钟走（不放音频），每个 beat 从三个时刻（开头、中间、接近结尾）
各测 2 s，外加每个 beat 的转场。打印平均 / p95 / 最大帧耗时以及超过 50 ms 的帧数；最差的放最后。课文片的问题 beat
（随堂小测、练习）会跳过并点名；片子的互动 beat 和绘本片的"听一听找一找"场景照常计时，因为读者在看的时候画面仍在动。
什么都没测到的一次运行以 1 退出。

    uv run --with playwright perf.py ch11 [OUT.txt] --url http://localhost:8765/<book>/ [--ref ch00:map@3]
    uv run --with playwright perf.py ch01 --beat scene8 [--window 0.5]   # 用短窗口把某个 beat 从头到尾测一遍

每一行还会标出它最慢那一帧在 beat 时钟上的时间（worst @t），这样一个慢窗口就能指出该看哪个时刻。2 s 的窗口只能说明
beat 的哪一部分慢；--beat BEAT（id 或序号）会用连续的 --window 秒窗口（默认 0.5）从 0 测到该 beat 的结尾，按时间顺序
打印，所以费时的那一段会显示它从哪里开始、到哪里结束（一个特写、切到黑场、一个出现的图层）：然后隐藏或简化那里屏幕上的东西。

这些数字测的是机器本身，和页面一样多：上面其它的导出或 agent 会把每一帧的耗时翻倍。运行会在前后打印负载均值和核数，
负载超过核数时给出警告。--ref CH:BEAT[@T] 在运行前后各测一个参考时刻（同一本书第 CH 章的 beat id 或序号，T 秒，默认它的
中点），例如在一台安静的机器上测过的 beat：拿它来对照本章的数字。
"""
import argparse, asyncio, os, sys
from playwright.async_api import async_playwright
from browsers import answers, firefox, not_beats
SETUP = r"""
() => { window.__d = []; let last = performance.now();
  const loop = now => { window.__d.push([now - last, P.t]); last = now; requestAnimationFrame(loop); }; requestAnimationFrame(loop); }
"""
RUN = r"""
async ([i, t, ms]) => {
  seek(i, true); P.afail = true; P.audio && P.audio.pause(); P.t = t < 0 ? P.end + t : t;
  await new Promise(r => setTimeout(r, 300)); window.__d = [];
  await new Promise(r => setTimeout(r, ms));
  const w = window.__d.slice(1), d = w.map(x => x[0]).sort((a, b) => a - b), n = d.length;
  if (!n) return { mean: ms, p95: ms, max: ms, over50: 1, at: P.t };   // not one frame drawn: one frame as long as the window
  const worst = w.reduce((a, b) => b[0] > a[0] ? b : a, [0, 0]);   // the slowest frame and the beat time it drew
  return { mean: +(d.reduce((a, b) => a + b, 0) / n).toFixed(1), p95: +d[Math.floor(n * .95)].toFixed(1), max: +d[n - 1].toFixed(1),
           over50: d.filter(x => x > 50).length, at: +worst[1].toFixed(2) };
}
"""
def load():
    if not hasattr(os, "getloadavg"): return "此系统（Windows）无法读取负载均值：请在机器空闲时测量"
    l1, l5, _ = os.getloadavg(); n = os.cpu_count()
    return f"负载均值 {l1:.1f}（1 分钟）、{l5:.1f}（5 分钟），共 {n} 核" + (
        "  警告：机器很忙，帧耗时会偏高；用 --ref 对照，或等空闲时再测" if l1 > n else "")


async def page(b, url):
    pg = await b.new_page(viewport={"width": 1512, "height": 982})
    pg.errs = []; pg.on("pageerror", lambda e: pg.errs.append(str(e)))
    await pg.goto(url); await pg.wait_for_timeout(800)
    await pg.evaluate(SETUP)
    return pg


async def reference(b, base, ref):
    ch, _, bt = ref.partition(":"); bt, _, t = bt.partition("@")
    pg = await page(b, f"{base}{ch}/?beat=0&t=0")
    i = await pg.evaluate(f"BEATS.findIndex((b, i) => b.id === {bt!r} || String(i) === {bt!r})")
    if i < 0: sys.exit(f"--ref：{ch} 里没有 beat {bt!r}")
    t = float(t) if t else await pg.evaluate(f"((BEATS[{i}].pre || 0) + TIMINGS[BEATS[{i}].id].dur) / 2")
    v = await pg.evaluate(RUN, [i, t, 2000]); await pg.close()
    return f"参考 {ref} @{t:.1f}：平均 {v['mean']:5.1f}  p95 {v['p95']:5.1f}  最大 {v['max']:6.1f}  >50ms {v['over50']}"


ROW = lambda k, v: f"{k:28s} 平均 {v['mean']:5.1f}  p95 {v['p95']:5.1f}  最大 {v['max']:6.1f}  >50ms {v['over50']}  最慢 @{v['at']:.2f}"


async def one_beat(ch, base, beat, win):
    """--beat: the beat from 0 to its end in back-to-back windows of win s, in time order."""
    answers(f"{base}{ch}/"); print(load(), flush=True)
    async with async_playwright() as p:
        b = await p.firefox.launch(**firefox())
        pg = await page(b, f"{base}{ch}/?beat=0&t=0")
        if msg := await not_beats(pg, f"{base}{ch}/", pg.errs): sys.exit(msg)
        i = await pg.evaluate(f"BEATS.findIndex((b, i) => b.id === {beat!r} || String(i) === {beat!r})")
        if i < 0: sys.exit(f"--beat：{ch} 里没有 beat {beat!r}（{', '.join(await pg.evaluate('BEATS.map(b => b.id)'))}）")
        await pg.evaluate(f"seek({i}, true)"); end = await pg.evaluate("P.end")
        t = 0.0
        while t < end - .05:
            v = await pg.evaluate(RUN, [i, max(0, t - .3), round(win * 1000)])   # RUN lets the clock run 0.3 s before it times
            print(ROW(f"{beat} {t:5.2f}-{min(end, t + win):5.2f}", v) + ("  <-" if v["over50"] else ""), flush=True)
            t += win
        await b.close()
    print(load())


async def main(ch, out, base, ref):
    answers(f"{base}{ch}/")
    head = [load()]; print(head[0], flush=True)
    async with async_playwright() as p:
        b = await p.firefox.launch(**firefox())
        if ref: head.append(await reference(b, base, ref) + " (before)"); print(head[-1], flush=True)
        pg = await page(b, f"{base}{ch}/?beat=0&t=0")
        if msg := await not_beats(pg, f"{base}{ch}/", pg.errs): sys.exit(msg)
        # a lesson's question card waits for an answer; a film's ask (CHAPTER.film) and a listen-and-find scene keep moving
        beats = await pg.evaluate("BEATS.map(b => [b.id, !!b.ask && !CHAPTER.film && !/findWords/.test(String(b.ask)), "
                                  "(b.pre || 0) + TIMINGS[b.id].dur])")
        res, skipped = [], [bid for bid, q, _ in beats if q]
        if skipped: print(f"未计时的提问 beat：{', '.join(skipped)}（perf.py --beat ID 可单独测一个）", flush=True)
        for i, (bid, ask, dur) in enumerate(beats):
            if ask: continue
            for t in (.3, dur / 2, dur - 2.2):
                res.append((f"{bid} @{t:.1f}", await pg.evaluate(RUN, [i, t, 2000])))
            if i < len(beats) - 1: res.append((f"{bid} -> next", await pg.evaluate(RUN, [i, -1.0, 2200])))
        if ref: head.append(await reference(b, base, ref) + " (after)")
        await b.close()
    head.append(load())
    res.sort(key=lambda r: (r[1]["over50"], r[1]["mean"]))
    lines = [ROW(k, v) for k, v in res]
    txt = "\n".join(lines); print(txt); print("\n".join(head[1 if not ref else 2:]))
    if out: open(out, "w", encoding="utf-8").write(f"Firefox（Playwright），1512x982，{ch}\n" + "\n".join(head) + "\n" + txt + "\n")
    if not res: sys.exit(f"{ch}：没有给任何 beat 计时（共 {len(beats)} 个 beat，全是提问 beat）：用 --beat ID 测一个")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("chapter"); ap.add_argument("out", nargs="?"); ap.add_argument("--url", required=True, help="书的地址，例如 http://localhost:8765/<book>/")
    ap.add_argument("--ref", metavar="CH:BEAT[@T]", help="运行前后各测一次的参考时刻，例如 ch00:map@3")
    ap.add_argument("--beat", help="改为用短窗口把这个 beat（id 或序号）从头到尾测一遍")
    ap.add_argument("--window", type=float, default=.5, help="--beat 的窗口长度，单位 s（默认 0.5）")
    a = ap.parse_args()
    if a.beat is not None: asyncio.run(one_beat(a.chapter, a.url.rstrip("/") + "/", a.beat, a.window))
    else: asyncio.run(main(a.chapter, a.out, a.url.rstrip("/") + "/", a.ref))
