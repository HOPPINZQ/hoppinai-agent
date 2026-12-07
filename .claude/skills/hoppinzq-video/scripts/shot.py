#!/usr/bin/env python3
"""为评审截取某一章各 beat 的截图，外加每四张一张的拼图；还有切点图和干净的定格图。

    uv run --with playwright --with pillow shot.py ch07 --out OUT                      # 每个 beat 在 1.2 s（开头）和结尾各一张
    uv run --with playwright --with pillow shot.py ch07 --out OUT --moments mid        # 再加上每个 beat 的中点
    uv run --with playwright --with pillow shot.py ch07 --out OUT 3:end 5:4.5 scene2:mid  # 指定时刻
    uv run --with playwright --with pillow shot.py ch01 --out OUT --cuts               # 绘本片的切点图
    uv run --with playwright --with pillow shot.py ch01 --out OUT --cuts scene3        # 只看进出 scene3 的切点
    uv run --with playwright --with pillow shot.py ch01 --out books/<book>/review/stills 2:9 --webp 1400 --name still-ch01   # 把 .webp 复制到 site/<book>/img/
    ... --url http://localhost:8765/<book>/ [--query tags]

一个时刻写作 BEAT:TIME。BEAT 是该 beat 在 BEATS 里从 0 开始的序号（播放器显示的是 BEAT+1）或它的 id；
TIME 是 beat 时钟上的秒数，open（1.2 s）、mid（beat 的一半）或 end（beat 的最后一帧，P.end - 0.05：
下一个 beat 从它切走的那个画面）。写入 OUT/chNN_bII_T.png 与 OUT/chNN_sheet_T_K.png（2x2，半尺寸；先看拼图）。
--out 是必填的：每次评审给它自己的文件夹（books/<book>/review/...）。

  --clean     只要舞台本身：没有播放条、字幕、卡片或注释，裁到舞台（1600x900，带 <html data-stage="portrait">
              的书是 900x1600）
  --cuts [BEAT ...]  切点图，OUT/chNN_cuts.jpg：对每个 beat 边界，把该 beat 的最后一帧紧挨着下一个 beat 的
              第一帧（干净版），一个边界一行；带 beats 时只取进出这些 beat 的边界（OUT/chNN_cuts_BEAT.jpg）。
              留意位置、姿态、光线和屏幕方向的跳变
  --webp W    再把每张截图按舞台形状存成宽 W 的 WebP（隐含 --clean）：系列页的一张定格或一张封面
              （stories.md：宽 1400）；--name NAME 把它命名为 OUT/NAME.webp（只能有一个时刻）

页面请求过而服务器缺少的文件会被点名（缺少的文件 (404)：URL），并让退出码为 1；截图仍然会拍。配音还不存在时
（为分镜准备关键帧），语音脚本自己的文件（audio/<lang>/timings.js、mouths.js、shots.js）改为在一条说明里点名，
不计为错误。加载时其它任何页面错误都会在截图之前中止运行。
Math.random 从种子跑（--seed，默认 1；0 表示用浏览器自己的），所以一个随机画题目的页面每次截图、每次运行都显示同样的数；
--seed 2 显示另一次抽取。
--query 追加到页面的查询串（tags：竖屏片子导出时显示的来源与 AI 标签）。用 ?beat=N&t=0，然后把 beat 时钟设到那个时刻，
像播放会走到那里一样，并等待舞台上的图片解码完。页面以 reduced motion 运行，这会停掉按墙钟走的纯 CSS 动效（页面交叉淡入、
卡片滑入、吉祥物）：无论机器多忙，截图都是同一幅画面，所以同时跑多个（并行的场景 worker）是安全的。
"""
import argparse, asyncio, io, re
# Math.random as mulberry32 from a seed, run before the page's scripts
SEEDED = """(() => { let s = SEED >>> 0; Math.random = () => { s = s + 0x6D2B79F5 >>> 0; let t = s;
  t = Math.imul(t ^ t >>> 15, t | 1); t ^= t + Math.imul(t ^ t >>> 7, t | 61); return ((t ^ t >>> 14) >>> 0) / 4294967296; }; })()"""
import sys
from pathlib import Path
from playwright.async_api import async_playwright
from browsers import IMAGES_READY, LOAD_FAILED, answers, exe, missing, not_beats
from PIL import Image, ImageDraw

VOICE_FILES = re.compile(r"/audio/[\w-]+/(timings|mouths|shots)\.js$")
CLEAN = """#bar, #caption, #ui, #soundNote, #help, #cover, .paused-mark { display: none !important; }
#frame { border-radius: 0 !important; box-shadow: none !important; }"""


async def main(a):
    a.out.mkdir(parents=True, exist_ok=True)
    answers(f"{a.url}{a.chapter}/index.html")
    async with async_playwright() as p:
        b = await p.chromium.launch(**exe())
        pg = await b.new_page(viewport={"width": 1600, "height": 960}, reduced_motion="reduce")
        if a.seed:   # every load draws the same numbers: a random question shows the same values in every shot
            await pg.add_init_script(SEEDED.replace("SEED", str(a.seed)))
        errs, miss = [], []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        # a desktop browser ($CHROME) also asks the server for /favicon.ico, which is not the book's
        pg.on("console", lambda m: m.type == "error" and not m.location.get("url", "").endswith("/favicon.ico")
              and not m.text.startswith(LOAD_FAILED) and errs.append(m.text))
        missing(pg, miss.append)   # a missing file is named, and the shots are still taken
        base = f"{a.url}{a.chapter}/index.html?{a.query + '&' if a.query else ''}"
        await pg.goto(base + "beat=0&t=0"); await pg.wait_for_timeout(500)
        if msg := await not_beats(pg, base, errs):
            print(msg); await b.close(); return 1
        if errs:
            print("有页面错误，所以不截图：", *errs, *miss, sep="\n  "); await b.close(); return 1
        ids = await pg.evaluate("BEATS.map(b => b.id)")
        SW, SH = await pg.evaluate("[SW, SH]")   # 1600 x 900, or 900 x 1600 upright
        await pg.set_viewport_size({"width": SW + 40, "height": SH + 100})   # the page then draws the stage at scale 1

        async def grab(i, t, clean):
            """The picture of beat i at t (seconds, open, mid, end) as an RGB image, and the time used."""
            await pg.goto(f"{base}beat={i}&t=0"); await pg.wait_for_timeout(300)
            end = await pg.evaluate("P.end")
            sec = {"open": 1.2, "end": end - .05, "mid": end / 2}.get(t)
            sec = float(t) if sec is None else sec
            await pg.evaluate(f"P.t = {sec}; evalTo({sec})")
            if clean: await pg.add_style_tag(content=CLEAN)
            await pg.evaluate(IMAGES_READY); await pg.wait_for_timeout(450)
            clip = await pg.evaluate("(() => { const r = document.getElementById('stage').getBoundingClientRect(); return {x: r.x, y: r.y, width: r.width, height: r.height}; })()") if clean else None
            im = Image.open(io.BytesIO(await pg.screenshot(clip=clip))).convert("RGB")
            return (im.resize((SW, SH), Image.LANCZOS) if clean else im), sec   # stage pixels = stage coordinates

        def beat(s):
            if s.isdigit() and int(s) < len(ids): return int(s)
            if s in ids: return ids.index(s)
            sys.exit(f"没有 beat {s!r}：给出 0 到 {len(ids) - 1} 之间的序号，或 {', '.join(ids)} 之一")

        groups, clean = {}, a.clean or bool(a.webp)
        specs = a.specs or ([] if a.cuts is not None else [f"{i}:{t}" for t in ("open", "end", *a.moments) for i in range(len(ids))])
        if a.name and not a.webp: sys.exit("--name 是给 --webp 定格图命名的：请同时给出 --webp")
        if a.name and len(specs) != 1: sys.exit("--name 只为一个时刻命名：请正好给出一个 BEAT:TIME")
        for s in specs:
            if ":" not in s: sys.exit(f"{s!r}：一个时刻要写成 BEAT:TIME，例如 {s}:open 或 {s}:end")
            i, t = s.rsplit(":", 1); i = beat(i)
            im, _ = await grab(i, t, clean)
            f = a.out / f"{a.chapter}_b{i:02d}_{t}.png"
            im.save(f)
            groups.setdefault(t, []).append(f)
            if a.webp:
                w = a.out / f"{a.name or f.stem}.webp"
                im.resize((a.webp, round(a.webp * SH / SW)), Image.LANCZOS).save(w, quality=88); print("定格图", w)
        if a.cuts is not None:
            rows, only, cw, chh = [], {beat(s) for s in a.cuts}, SW // 2, SH // 2   # each frame at half size
            for i in range(len(ids) - 1):
                if only and not only & {i, i + 1}: continue
                (x, tx), (y, ty) = await grab(i, "end", True), await grab(i + 1, "0.05", True)
                pair = Image.new("RGB", (2 * cw + 8, chh), (20, 30, 27))
                for k, (im, label) in enumerate(((x, f"{ids[i]} 结束 t={tx:.2f}"), (y, f"{ids[i + 1]} 开始 t={ty:.2f}"))):
                    pair.paste(im.resize((cw, chh)), (k * (cw + 8), 0)); ImageDraw.Draw(pair).text((k * (cw + 8) + 8, 6), label, fill=(255, 230, 120))
                rows.append(pair)
            if rows:
                S = Image.new("RGB", (2 * cw + 8, (chh + 8) * len(rows)), (20, 30, 27))
                for k, r in enumerate(rows): S.paste(r, (0, k * (chh + 8)))
                f = a.out / f"{a.chapter}_cuts{''.join('_' + ids[i] for i in sorted(only))}.jpg"
                S.save(f, quality=86); print("切点图", f)
        # pieces a picture book bakes in the browser: missing from img/puppets/baked.js (key hash = its file name there)
        live = await pg.evaluate("typeof bakedJobs === 'undefined' ? [] : [...bakedJobs.keys()].map(k => { const i = k.indexOf('|'), "
                                 "html = k.slice(i + 1); return [keyHash(k), k.slice(0, i), (html.match(/data-p=\"([^\"]+)\"/) || [])[1] "
                                 "|| html.replace(/\\s+/g, ' ').slice(0, 70)]; })")
        await b.close()
    if live:
        print(f"有 {len(live)} 个纸片在页面里现场烘焙了：请运行 bake_puppets.py。纸片（hash、box x y w h、data-p 或它 SVG 的开头）：")
        for h, box, svg in live: print(f"  {h}  {box:18}  {svg}")
    for t, fs in groups.items():
        if len(fs) < 2: continue
        w, h = (d // 2 for d in Image.open(fs[0]).size)   # half size
        for k in range(0, len(fs), 4):
            sheet = Image.new("RGB", (2 * w, 2 * h), "black")
            for j, f in enumerate(fs[k:k + 4]):
                sheet.paste(Image.open(f).resize((w, h)), ((j % 2) * w, (j // 2) * h))
            sheet.save(a.out / f"{a.chapter}_sheet_{t}_{k // 4}.png")
    # before the voice (a storyboard's key frames) the voice scripts' files do not exist yet: a note, not an error
    voice = [m for m in miss if VOICE_FILES.search(m)]
    if voice:
        print(f"还没配音，所以这些文件缺失（由 tts.py 或 eleven.py、mouths.py 与 join.py 写入）："
              f"{', '.join(sorted({m.rsplit('/', 1)[-1] for m in voice}))}；各 beat 按页面给出的长度运行了")
    errs += [m for m in miss if m not in voice]
    print("错误：", sorted(set(errs))[:8] or "无", "| 截图在", a.out)
    return 1 if errs else 0


if __name__ == "__main__":
    # Captured output (a pipe) uses the system code page on Windows; page errors may be any language.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("chapter", help="--url 下的章节文件夹，例如 ch07")
    ap.add_argument("specs", nargs="*",
                    help="时刻写作 BEAT:TIME；BEAT 是 BEATS 里从 0 开始的序号（播放器显示 BEAT+1）或 beat id，"
                         "TIME 是秒数、open、mid 或 end；例如 3:end 5:4.5（默认：每个 beat 的 open 与 end）")
    ap.add_argument("--moments", nargs="*", default=[], choices=["mid"], help="为每个 beat 增加的额外时刻")
    ap.add_argument("--url", required=True, help="通过 HTTP 提供服务的书，例如 http://localhost:8765/<book>/")
    ap.add_argument("--out", type=Path, required=True, help="放截图的文件夹，例如 books/<book>/review/chNN-shots")
    ap.add_argument("--clean", action="store_true", help="只要舞台本身，没有播放器界面")
    ap.add_argument("--cuts", nargs="*", metavar="BEAT", help="切点图：每个 beat 的最后一帧紧挨着下一个 beat 的第一帧；"
                    "带 beats 时只取进出这些 beat 的切点")
    ap.add_argument("--webp", type=int, metavar="W", help="再把每张截图按舞台形状存成宽 W 的 WebP（干净版）")
    ap.add_argument("--name", help="那张 --webp 定格图的文件名（不含 .webp）")
    ap.add_argument("--query", default="", help="额外的页面查询串，例如 tags")
    ap.add_argument("--seed", type=int, default=1, help="Math.random 的种子，每次加载都相同（默认 1；0：用浏览器自己的）")
    a = ap.parse_intermixed_args()   # moments after the options too, as the examples above write them
    a.url = a.url if a.url.endswith("/") else a.url + "/"
    sys.exit(asyncio.run(main(a)))
