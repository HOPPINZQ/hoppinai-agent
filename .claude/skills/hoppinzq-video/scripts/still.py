#!/usr/bin/env python3
"""找出一章课文片里某个 beat 的舞台不动的那些时段：每 STEP 秒跳一次 beat 并比较画面。

    uv run --with playwright --with pillow still.py ch15 --url http://localhost:8765/science/ [beat ...] [--min 3]

逐个课文 beat 打印至少 --min 秒、且相邻画面差异小于 --thr 的时段（平均绝对像素差，0-255，在舞台的一张小灰度图上算）。
在绘本片里，测量时会关掉套件的手部抖动（从书的 lib/ 里调用的 `jit`，不是相机的晃动）与曝光闪烁；场景自己的 `jit`
（下雪、颤动）照常工作，所以剩下的就是实际播放的影片，只是去掉了手抖。
默认值：课文片 0.03，绘本片 1.5；呼吸的木偶和演戏的木偶分别是什么样，见
references/picture-books/puppets.md（Seeing your own work）。运动条和洋葱皮看不出"什么都没动"，这个能。
一段静止值得看一眼，并不自动算错：一个停住不动的瞬间也可能是对的。
--hold-cam（用 paperCam 场景的绘本片）在比较每对画面时把相机固定在初看的位置（它的视角、晃动与对焦；被 cam.move
移动过的层仍会动），所以在一个其它都不动的画面上做平移或推镜也算静止：只有相机在动不算演戏。
--tsv FILE 把每个测量步（beat、时间、差异）写出来，用来读一个场景的"水平"或给它最静的时段排序。
片子的 ask beat（CHAPTER.film：找个东西听一听的停一停、读者点发的镜头）与其它 beat 一样测量，测到页面开始等待
（P.end）为止；页面等待时画的东西不算。课文片的问题 beat 会跳过，并在输出里点名。
"""
import argparse, asyncio, io
from playwright.async_api import async_playwright
from PIL import Image, ImageChops, ImageStat
from browsers import answers, firefox

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("chapter"); ap.add_argument("beats", nargs="*")
ap.add_argument("--url", required=True, help="通过 HTTP 提供服务的书，例如 http://localhost:8765/<book>/")
ap.add_argument("--step", type=float, default=1); ap.add_argument("--min", type=float, default=3)
ap.add_argument("--thr", type=float)
ap.add_argument("--hold-cam", action="store_true"); ap.add_argument("--tsv")
a = ap.parse_args()
URL = a.url.rstrip("/") + f"/{a.chapter}/"
# The kit's hand jitter is jit() called from a puppet in the book's lib/ (cast.js, paper.js); the camera's shake is
# jit() from cam.apply, and scenes call jit() for layout and acting (ch01's snowflakes, ch06's trembling dog): those
# keep their values. ponytail: tells callers apart by the stack (slow, measuring only); a kit flag would be cheaper.
STEADY = r"""(() => {
  if (typeof jit !== 'function') return false;
  const j0 = jit;
  window.jit = (f, k) => {
    const at = new Error().stack.split('\n').find(l => /https?:/.test(l)) || '';
    return /\/lib\/[^/]+\.js/.test(at) && !/\bapply\b/.test(at) ? 0 : j0(f, k);
  };
  if (typeof FLICKER !== 'undefined') FLICKER.style.display = 'none';
  // --hold-cam: every paperCam is posed at window.HOLDCAM (when set) instead of the frame's time
  if (typeof paperCam === 'function' && !paperCam.held) {
    const pc = paperCam;
    window.paperCam = Object.assign((...a) => { const c = pc(...a), ap = c.apply; c.apply = (q, f) => ap(q, f, window.HOLDCAM ?? q); return c; }, { held: true });
  }
  return true;
})()"""

async def main():
    answers(URL)
    async with async_playwright() as p:
        b = await p.firefox.launch(**firefox())
        pg = await b.new_page(viewport={"width": 1600, "height": 960}, reduced_motion="reduce")
        await pg.goto(URL + "?beat=0&t=0"); await pg.wait_for_timeout(800)
        ids = await pg.evaluate("BEATS.map(b => b.id)")
        asks = await pg.evaluate("BEATS.map(b => !!b.ask && !CHAPTER.film)")   # a film's ask beat plays a scene first
        film = await pg.evaluate(STEADY)
        thr = a.thr if a.thr is not None else (1.5 if film else .03)
        r = await pg.evaluate("(() => { const r = document.getElementById('stage').getBoundingClientRect(); return {x: r.x, y: r.y, width: r.width, height: r.height}; })()")
        tsv = [] if a.tsv else None
        for i, bid in enumerate(ids):
            if asks[i] or (a.beats and bid not in a.beats): continue
            await pg.evaluate(f"seek({i}, false)"); await pg.wait_for_timeout(200)
            dur = await pg.evaluate("P.end")   # the whole beat: a picture book's `pre` and the tail after the speech
            async def frame(t, cam=None):
                hold = "null" if cam is None else cam   # the clock skips a frame it drew last: draw another one first
                await pg.evaluate(f"window.HOLDCAM = {hold}; evalTo({t + .25}); P.t = {t}; evalTo({t})"); await pg.wait_for_timeout(40)
                return Image.open(io.BytesIO(await pg.screenshot(clip=r))).convert("L").resize((400, round(400 * r["height"] / r["width"])))   # the stage's shape, upright too
            prev, diffs, t = None, [], 0.0
            while t <= dur + 1e-6:
                if a.hold_cam:   # both frames of the pair seen through the camera of the first
                    if t > 0: diffs.append((t, ImageStat.Stat(ImageChops.difference(await frame(t - a.step, t - a.step), await frame(t, t - a.step))).mean[0]))
                else:
                    im = await frame(t)
                    if prev is not None: diffs.append((t, ImageStat.Stat(ImageChops.difference(prev, im)).mean[0]))
                    prev = im
                t += a.step
            if tsv is not None: tsv.extend(f"{bid}\t{t1 - a.step:.2f}\t{d:.2f}" for t1, d in diffs)
            runs, start = [], None
            for t1, d in diffs + [(t, 99)]:
                if d < thr and start is None: start = t1 - a.step
                if d >= thr and start is not None:
                    if min(t1 - a.step, dur) - start >= a.min: runs.append((start, min(t1 - a.step, dur)))
                    start = None
            print(f"{bid:11s} 时长 {dur:5.1f}  静止： " + (", ".join(f"{s:.0f}-{e:.0f}s" for s, e in runs) or "-"), flush=True)
        skipped = [bid for i, bid in enumerate(ids) if asks[i] and (not a.beats or bid in a.beats)]
        if tsv: open(a.tsv, "w", encoding="utf-8").write("beat\tt\tdiff\n" + "\n".join(tsv) + "\n")
        if skipped: print(f"跳过了问题 beat（课文片的问题）：{', '.join(skipped)}")
        await b.close()

asyncio.run(main())
