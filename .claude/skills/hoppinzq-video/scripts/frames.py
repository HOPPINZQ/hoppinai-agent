#!/usr/bin/env python3
"""把生成的 clip（video.py）做成一张精灵图上的墨线帧，处理方式与 prep.py 的 line 模式相同。

    uv run --with pillow --with numpy python frames.py books/<book>/art/video/chained.mp4 chained --out site/<book>/img
    ... [--fps 12] [--side 560] [--cols 10] [--ink 243,237,224]

每帧等比缩放到 side x side（16:9 的 clip得到 560 x 315 的格子），纸面做成透明、线条画成 --ink（灰色或米色纸先整体提亮到白，
整段 clip 只用一个系数，运行时打印该系数，与 prep.py 处理画稿一样），再按每行 --cols 张排开。WebP 每边最多 16383 px，
所以会超出的图先停下脚本，并说明能放下多少帧。写出 OUT/<name>-sheet.webp（质量 80），并把 <name>: {fw, fh, cols, n, fps}
加进 OUT/frames.js（window.FRAMES），纪录片套件的 anim() 按 beat 时钟播放它。需要 ffmpeg。clip 要短：12 fps、560 px 的
5 秒 clip 约 4 MB。
"""
import argparse, json, math, pathlib, subprocess
import numpy as np
from PIL import Image
from prep import CREAM, PAPER_WHITE, ink, ink_box, level_paper, paper_of, rgb

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("src"); ap.add_argument("name")
ap.add_argument("--out", required=True, help="本书的 img 目录，例如 site/<book>/img")
ap.add_argument("--fps", type=int, default=12); ap.add_argument("--side", type=int, default=560); ap.add_argument("--cols", type=int, default=10)
ap.add_argument("--ink", type=rgb, default=CREAM, help="线条颜色 r,g,b")
a = ap.parse_args()
def run(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError:
        raise SystemExit(f"{cmd[0]} 未安装或不在 PATH 上，而这一步需要它：请安装 ffmpeg（brew install ffmpeg、apt install ffmpeg、winget install ffmpeg）后重跑")
    if r.returncode: raise SystemExit(r.stderr.decode(errors="replace").strip() or f"{cmd[0]} 失败")
    return r.stdout
info = json.loads(run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:format=duration", "-of", "json", a.src]))
w, h = info["streams"][0]["width"], info["streams"][0]["height"]
fw, fh = (a.side, max(1, round(a.side * h / w))) if w >= h else (max(1, round(a.side * w / h)), a.side)
cols = a.cols
def fits(n):   # a WebP is at most 16383 px a side
    if cols * fw > 16383: raise SystemExit(f"{cols} 列、每列 {fw} px 超过了 WebP 的 16383 px：请把 --cols 设为 {16383 // fw} 或更小")
    if -(-n // cols) * fh > 16383: raise SystemExit(f"{n} 帧超过了 WebP 的 16383 px：最多放得下 {cols * (16383 // fh)} 帧；请缩短 clip，或调低 --fps 或 --side")
fits(math.ceil(float(info["format"]["duration"]) * a.fps))
raw = run(["ffmpeg", "-v", "error", "-i", a.src, "-vf", f"fps={a.fps},scale={fw}:{fh}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
fr = np.frombuffer(raw, np.uint8).reshape(-1, fh, fw, 3)
n = len(fr); fits(n); rows = -(-n // cols)
# grey or cream paper (a video model's usual) would be a haze of ink over every cell: as prep.py does for a drawing, it
# is levelled to white, by one factor for the whole clip (measured on its first frames) so the frames do not flicker
paper = float(np.median([paper_of(f.max(axis=2))[0] for f in fr[:5]]))
level = 60 < paper < PAPER_WHITE
if level and not ink_box(ink(level_paper(fr[0], paper), a.ink)) and fr[0].max(axis=2).std() > 8:
    print(f"WARNING 把纸面（255 中的 {paper:.0f}）提亮到白会抹掉所有线条，所以没有提亮；"
          "如果纸面显示成一层雾，请手动提亮这段 clip（ffmpeg 的 curves 或 eq 滤镜）")
    level = False
elif level:
    print(f"纸面是灰色（255 中的 {paper:.0f}）：每帧取线前都先提亮到白；请看精灵图的效果")
sheet = Image.new("RGBA", (cols * fw, rows * fh), tuple(a.ink) + (0,))
for i, f in enumerate(fr):
    sheet.paste(ink(level_paper(f, paper) if level else f, a.ink), ((i % cols) * fw, (i // cols) * fh))
out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
dst = out / f"{a.name}-sheet.webp"; sheet.save(dst, quality=80, method=5)
jf = out / "frames.js"
t = jf.read_text(encoding="utf-8") if jf.exists() else ""
data = json.loads(t[t.index("{", t.index("window.FRAMES")):t.rindex("}") + 1]) if t else {}
data[a.name] = {"fw": fw, "fh": fh, "cols": cols, "n": n, "fps": a.fps}
jf.write_text("window.FRAMES = " + json.dumps(data) + ";\n", encoding="utf-8")
print(n, "帧 ->", dst, round(dst.stat().st_size / 1e6, 2), "MB")
