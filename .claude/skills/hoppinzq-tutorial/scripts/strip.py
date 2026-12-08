#!/usr/bin/env python3
"""把某一章各 beat 的画面渲染到拼图上，从 beat 时钟取帧：分镜拼图与运动条。

    uv run --with playwright --with pillow --with numpy strip.py ch12 OUT [specs ...] [--sheet NAME] --url URL [--browser chromium] [--query tags]

    push:2.3,dir,end    指定 beat 'push' 的几个时刻：beat 时钟上的秒数、一个旁白 mark（dir、dir+0.5、
                        合并场景里的 s04.ba1）、整个 beat 的 mid 或 end
    push/0.25           运动条：在整个 beat 上每 0.25 s 一帧（只写 push 时：每 1 s）
    push/0.25@w         再给这个 beat 一段运动 WebP（0.25 s 步长）
    push/0.2@o          再叠一张洋葱皮：把运动条的各帧叠在同一张图上，越后面的越浓；
                        残影间距均匀说明速度均匀，残影挤在一起说明慢入或慢出
    push:4..6/0.2@o     用 beat 的一段区间代替整个 beat（端点可以是 mark：dir..dir+1.5）。洋葱皮
                        只在同一个镜头内才读得懂：给它那个镜头的区间，绝不要跨切点
    walk:2..5/0.1@o@c   @c：关掉相机。每一帧都按场景自己的取景画（绘本片的 paperCam 用
                        它的基础视角，不平移、不缩放、不晃动），所以同一个场景里的跟拍或切点不再
                        移动背景：踩稳的脚是一个清晰的残影，滑动的脚则拖成一片
    --sheet storyboard  把所有帧放进一张拼图 OUT/storyboard.jpg（布局优先的分镜）

若整个 beat 的运动条第一帧几乎是单一纯色（一个用划过或淡入开场的 beat），当步长为 0.2 s 或更大时，
改在 0.2 s 处取那一帧，并如此标注。
不给 --sheet 时，每个 beat 得到 OUT/strip_<beat>.jpg（洋葱皮 OUT/onion_<beat>.jpg，运动 OUT/motion_<beat>.webp）；
带时刻或区间的 spec 也会把它们写进文件名，OUT/strip_<beat>_<moments>.jpg（strip_push_4..6.jpg），所以区间
永远不会覆盖整个 beat 的运动条。每帧上方灰色条带里标着 "beat t"（标在图外，免得标签被读成画面边缘的一部分），
按 1/3 大小显示，一行四帧。默认用 Firefox：它是最慢的常见浏览器，也是判断时该用的那个。--url 是书的服务地址；
--query 追加到页面的查询串（tags：竖屏片子导出时显示的来源与 AI 标签）。
"""
import argparse, asyncio, io, re, sys
from pathlib import Path
from playwright.async_api import async_playwright
from browsers import IMAGES_READY, answers, exe, firefox
from PIL import Image, ImageDraw

def labelled(im, text):
    """The frame under a grey band holding its label, so no label covers the picture or looks like part of it."""
    out = Image.new("RGB", (im.width, im.height + 18), (70, 70, 70)); out.paste(im, (0, 18))
    ImageDraw.Draw(out).text((6, 3), text, fill=(255, 230, 120)); return out

def sheet(ims, path, cols=4):
    cols = min(cols, len(ims)); W, H = ims[0].size
    S = Image.new("RGB", (W * cols, H * ((len(ims) + cols - 1) // cols)), (20, 30, 27))
    for k, im in enumerate(ims): S.paste(im, ((k % cols) * W, (k // cols) * H))
    S.save(path, quality=84)

CAMERA_OFF = r"""() => {   // paperCam: a set layer is image > layer g > world > view; base view = no transforms
  for (const im of scene.querySelectorAll('image[href*="img/sets/"]')) {
    const layer = im.parentNode, view = layer.parentNode.parentNode;
    layer.removeAttribute('transform'); view.removeAttribute('transform');
  }
}"""

def mean_diff(a, b):
    import numpy as np
    return float(np.abs(np.asarray(a.convert("L"), dtype=np.float32) - np.asarray(b.convert("L"), dtype=np.float32)).mean())

def blank(im):
    """Mostly one flat colour: 85 % of the pixels within 6 grey levels of the median (a clip's edge may peek in)."""
    import numpy as np
    g = np.asarray(im.convert("L"), dtype=np.float32)
    return float((np.abs(g - np.median(g)) <= 6).mean()) >= .85

def onion_skin(ims):
    """Frames over a common background: what stays still is the per-pixel median; what moved is painted from
    each frame, earliest faintest."""
    import numpy as np
    F = np.stack([np.asarray(im, dtype=np.float32) for im in ims]); bg = np.median(F, axis=0); out = bg.copy()
    for k, f in enumerate(F):
        moved = np.abs(f - bg).max(axis=2) > 24
        a = .25 + .75 * k / max(len(F) - 1, 1)
        out[moved] = out[moved] * (1 - a) + f[moved] * a
    return Image.fromarray(out.astype(np.uint8))

async def main(a):
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    answers(f"{a.url}{a.chapter}/")
    async with async_playwright() as p:
        b = await (p.firefox.launch(**firefox()) if a.browser == "firefox" else p.chromium.launch(**exe()))
        pg = await b.new_page(viewport={"width": 1600, "height": 960}, reduced_motion="reduce")   # no wall-clock CSS motion
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(f"{a.url}{a.chapter}/?{a.query + '&' if a.query else ''}beat=0&t=0"); await pg.wait_for_timeout(800)
        sw, sh = await pg.evaluate("[SW, SH]")   # the stage at scale 1, 1600 x 900 or 900 x 1600 upright
        await pg.set_viewport_size({"width": sw + 40, "height": sh + 100})
        at = {"i": -1, "t": 0.0}
        cam = {"off": False}
        async def shot(t, scale):
            if t < at["t"]:   # tweens that have finished stay finished: going back needs the beat rebuilt
                await pg.evaluate(f"seek({at['i']}, false)")
            at["t"] = t
            await pg.evaluate(f"P.t = {t}; evalTo({t})")
            if cam["off"]: await pg.evaluate(CAMERA_OFF)
            await pg.evaluate(IMAGES_READY); await pg.wait_for_timeout(60)
            r = await pg.evaluate("(() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()")
            im = Image.open(io.BytesIO(await pg.screenshot(clip={"x": r[0], "y": r[1], "width": r[2], "height": r[3]}))).convert("RGB")
            return im.resize((im.width // scale, im.height // scale))
        allims = []
        for spec in a.specs:
            m = re.fullmatch(r"(.+?)((?:@[woc])*)", spec); spec, flags = m[1], m[2]
            webp, onion, cam["off"] = "@w" in flags, "@o" in flags, "@c" in flags
            m = re.fullmatch(r"([^:/]+)(?::([^/]+))?(?:/([\d.]+))?", spec)
            if not m or (m[2] and m[3] and ".." not in m[2]): sys.exit(f"错误的 spec {spec!r}")
            bid, moments, step = m.groups()
            tag = bid + ("_" + re.sub(r"[^\w.,+-]", "-", moments) if moments else "")   # a range or moments: their own file
            i = await pg.evaluate(f"BEATS.findIndex(b => b.id === '{bid}')")
            if i < 0: sys.exit(f"没有 beat {bid!r}")
            tm = await pg.evaluate(f"TIMINGS['{bid}']") or {}   # a beat not voiced yet has no marks
            await pg.evaluate(f"seek({i}, false)"); await pg.wait_for_timeout(300); at.update(i=i, t=0.0)
            dur, pre = await pg.evaluate("[P.end, BEATS[P.i].pre || 0]")   # the whole beat; marks start after `pre`
            def when(x):
                mk = re.fullmatch(r"([A-Za-z_][\w.]*?)([+-][\d.]+)?", x)
                if x in ("mid", "end"): return dur / 2 if x == "mid" else dur - .05
                if mk and mk[1] in tm.get("marks", {}): return pre + tm["marks"][mk[1]] + float(mk[2] or 0)
                if mk: sys.exit(f"{bid} 里没有 mark {mk[1]!r}")
                return float(x)
            st = float(step or 1)
            t0, t1 = (when(x) for x in moments.split("..")) if moments and ".." in moments else (0, dur)
            ts = ([when(x) for x in moments.split(",")] if moments and ".." not in moments
                  else [t0 + k * st for k in range(int((t1 - t0) / st + 1e-6) + 1)])
            ims, raw = [], []
            for k, t in enumerate(ts):
                im = await shot(t, 3)
                if k == 0 and not moments and st >= .2 and blank(im):   # empty until the first shot swipes or fades in
                    t = ts[0] = .2; im = await shot(t, 3)
                raw.append(im)
                ims.append(labelled(im, f"{bid} t={t:.2f}"))
            if onion:
                cuts = [f"{ts[k]:.2f}" for k in range(1, len(raw)) if mean_diff(raw[k - 1], raw[k]) > 30]
                if cuts: print(f"  {bid}：画面在 t={', '.join(cuts)} 处跳变（是切点还是平移？）：洋葱皮会把几个镜头"
                               "混在一起；给它一个镜头的区间，或加 @c 处理平移")
                skin = onion_skin([await shot(t, 2) for t in ts] if len(ts) > 1 else raw)
                skin = labelled(skin, f"{bid} 洋葱皮 t={ts[0]:.2f}..{ts[-1]:.2f}，{len(ts)} 帧{', 相机已关' if cam['off'] else ''}")
                skin.save(out / f"onion_{tag}.jpg", quality=86)
            if a.sheet: allims += ims
            else: sheet(ims, out / f"strip_{tag}.jpg")
            if webp:
                fr, t = [], t0
                while t <= t1 + 1e-6:
                    fr.append(await shot(t, 2)); t += .25
                fr[0].save(out / f"motion_{tag}.webp", save_all=True, append_images=fr[1:], duration=250, loop=0, quality=60)
            print(tag, len(ims), "帧")
        if a.sheet and allims: sheet(allims, out / f"{a.sheet}.jpg"); print("拼图", out / f"{a.sheet}.jpg")
        await b.close()
    if errs: print("页面错误：", errs); return 1
    return 0

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("chapter"); ap.add_argument("out"); ap.add_argument("specs", nargs="+")
    ap.add_argument("--sheet"); ap.add_argument("--url", required=True, help="通过 HTTP 提供服务的书，例如 http://localhost:8765/<book>/")
    ap.add_argument("--browser", default="firefox", choices=["firefox", "chromium"])
    ap.add_argument("--query", default="", help="额外的页面查询串，例如 tags")
    a = ap.parse_args(); a.url = a.url.rstrip("/") + "/"
    sys.exit(asyncio.run(main(a)))
