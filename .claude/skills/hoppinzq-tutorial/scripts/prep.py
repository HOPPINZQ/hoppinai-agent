#!/usr/bin/env python3
"""找到的或生成的图片 -> 纪录片用的两种处理（或短视频的满版），外加 img/art.js（给页面用的尺寸）。

    uv run --with pillow --with numpy python prep.py books/<book>/art/prep.json --src books/<book>/art/found --out site/<book>/img
    ... [--ink 243,237,224] [--paper 243,237,224] [--art chNN-art.js]

line:  浅色纸上的深色线 -> 透明底上的墨色线条（纸面扣掉），裁到墨迹。最亮的通道决定，所以彩色的图书馆印章会随纸面
       一起扣掉，浅的铜版印痕与污渍仍算纸面。inset（0.09 = 每边 9 %）把印在边缘的铜版印记从墨迹框边缘削掉。比白暗的
       纸（图片中部最亮的十分之一低于 215：灰色或带色调的纸、发暗的扫描）先提亮到白，运行时也会说明；不提亮的话，
       纸面会变成一层蒙在片子底色上的灰雾。提亮会抹掉全部线条（以墨为主的画稿）时不做，并打印 WARNING；白边里面的
       灰色也一样，它可能是扫描仪留白里的灰纸（请裁掉扫描的边），也可能是白纸上的灰色画稿。--selftest 检查这些情况。
print: 任意图片 -> 纸色边框与烘焙好的柔和阴影，比图片略大；边缘的接近黑色的扫描垫板先裁掉（每边绝不超过 6 %）。
full:  图片原样，无边框，最大到其最长边（竖屏短视频的满版图）；带透明的图片保留 alpha。

清单是 JSON：[[name, file, mode, max side], ...]，line 条目后面可以再跟 [inset, [r, g, b]]（它自己的墨色，例如浅色
地图用深色线）。文件相对于 --src（绝对路径原样通过）。写出 OUT/<name>.webp（质量 88）并更新 OUT/art.js，
window.ART = {name: [w, h]}；其他名字的条目保留，所以几份清单（每个来源目录一份）可以写进同一个 art.js。--ink 与
--paper 默认是纪录片套件 CREAM 的米色。

--art 指定 OUT 里的尺寸文件（默认 art.js）。用别的名字时加入 ART，由这一集的页面在 art.js 之后加载：同时制作的
系列各集各自保留尺寸文件（--art ch03-art.js），谁也不会改写共用的那份。写成 `const ART = {...}` 的旧 art.js（某部
片子自己的）也能读，并改写成 window.ART；某一集的文件对两种都会追加。
"""
import argparse, json, pathlib, re, sys
import numpy as np
from PIL import Image, ImageFilter

CREAM = (243, 237, 224)


def ink(rgb, colour=CREAM):
    """RGB picture or array -> RGBA: dark lines in `colour`, paper transparent (shared with frames.py)."""
    a = np.asarray(rgb, float).max(axis=2)   # brightest channel: coloured stamps drop out with the paper
    # paper -> 0, ink -> 255, with a soft knee so hatching keeps its weight; light plate marks and stains stay paper
    alpha = np.clip((190 - a) / (190 - 60), 0, 1) ** .8 * 255
    im = Image.new("RGBA", (a.shape[1], a.shape[0]), tuple(colour) + (0,))
    im.putalpha(Image.fromarray(alpha.astype("uint8")))
    return im


PAPER_WHITE = 215   # a line drawing's paper under this is levelled to white first


def middle(v):
    h, w = v.shape
    return v[h // 10: h - h // 10, w // 10: w - w // 10] if h > 9 and w > 9 else v


def paper_of(v):
    """A drawing's paper, the light tenth of the middle of the picture; and the same once edge rows and columns that are
    nearly all white are cut off, which differs when the white is a scanner's margin round grey paper, or white paper
    round a grey drawing: the two cannot be told apart from the pixels."""
    def inner(white):   # first and last index that is not white
        keep = np.flatnonzero(~white)
        return (keep[0], keep[-1] + 1) if keep.size else (0, len(white))
    (r0, r1), (c0, c1) = inner(v.mean(1) >= 250), inner(v.mean(0) >= 250)
    return float(np.percentile(middle(v), 90)), float(np.percentile(middle(v[r0:r1, c0:c1]), 90))


def ink_box(rgba):
    return rgba.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()


def level_paper(im, paper):
    """The picture with paper of this lightness (0-255) made white: shared with frames.py, which measures a clip's paper once."""
    return Image.fromarray(np.clip(np.asarray(im, float) * 250 / max(paper, 1), 0, 255).astype("uint8"))


def line(src, side, inset=0, colour=CREAM, name=""):
    im = Image.open(src).convert("RGB")
    paper, inside = paper_of(np.asarray(im).max(axis=2))
    rgba = None
    if 60 < paper < PAPER_WHITE:   # grey or tinted paper would come out as a haze of ink over the whole picture (under 60 it is ink)
        rgba = ink(level_paper(im, paper), colour)
        if ink_box(rgba):
            print(f"{name}：纸面是灰色（255 中的 {paper:.0f}）：取线前先提亮到白；"
                  "请看结果，如果线条随之变淡，请手动整平扫描图")
        elif np.asarray(im).max(axis=2).std() > 8:   # something on it, so what looked like paper was the drawing: mostly ink
            print(f"{name}：WARNING 把纸面（255 中的 {paper:.0f}）提亮到白会抹掉所有线条，所以没有提亮；"
                  "如果它的纸面显示成一层雾，请手动整平扫描图")
            rgba = None
        else:
            return None   # a blank grey scan, all one tone: no lines either way
    elif 100 < inside < PAPER_WHITE:   # under 100 it is ink, not paper
        print(f"{name}：WARNING 白边里包着灰色（255 中的 {inside:.0f}）：扫描仪白边里的灰纸会出来一个灰雾框，"
              "请把扫描图裁到纸面；白纸上的灰色画稿则保持原样即可")
    rgba = rgba or ink(im, colour)
    box = ink_box(rgba)
    if not box:
        return None
    if inset:   # shave a printed plate mark off the edges of the ink box
        dx, dy = int((box[2] - box[0]) * inset), int((box[3] - box[1]) * inset)
        box = (box[0] + dx, box[1] + dy, box[2] - dx, box[3] - dy)
    rgba = rgba.crop(box)
    rgba.thumbnail((side, side), Image.LANCZOS)
    return rgba


def print_(src, side, paper=CREAM, border=16, pad=40):
    im = Image.open(src).convert("RGB")
    g = np.asarray(im.convert("L"), float)   # trim a near-black scanner mat at the edges (never more than 6 % a side)
    def edge(means):
        n, lim = len(means), int(len(means) * .06)
        a = next((i for i in range(lim) if means[i] > 30), lim); b = next((i for i in range(lim) if means[n - 1 - i] > 30), lim)
        return a, n - b
    (y0, y1), (x0, x1) = edge(g.mean(1)), edge(g.mean(0))
    im = im.crop((x0, y0, x1, y1))
    im.thumbnail((side, side), Image.LANCZOS)
    w, h = im.size[0] + 2 * border, im.size[1] + 2 * border
    W, H = w + 2 * pad, h + 2 * pad
    sh = Image.new("L", (W, H), 0); sh.paste(150, (pad + 8, pad + 14, pad + 8 + w, pad + 14 + h))
    sh = sh.filter(ImageFilter.GaussianBlur(14))
    out = Image.new("RGBA", (W, H), (20, 4, 6, 0)); out.putalpha(sh)
    card = Image.new("RGBA", (w, h), tuple(paper) + (255,)); card.paste(im, (border, border))
    out.alpha_composite(card, (pad, pad))
    return out


def rgb(s):
    return tuple(int(v) for v in s.split(","))


def selftest():
    """Paper found and dropped in the cases that have gone wrong: grey paper (NASA's drawing, 145), grey paper inside
    white scan padding, a dim scan (95), and left alone: ink over most of white paper, mid-grey strokes on uneven paper."""
    import tempfile
    def run(a):
        f = pathlib.Path(d) / "t.png"; Image.fromarray(a.astype(np.uint8)).save(f)
        return line(f, 1000)
    with tempfile.TemporaryDirectory() as d:
        a = np.full((200, 300, 3), 145); a[95:105, :] = 20; a[:, 145:155] = 20
        al = np.asarray(run(a).getchannel("A")); assert al[10, 10] < 10 and al[100, 10] > 200, "灰纸"
        a = np.full((200, 300, 3), 255); a[20:180, 30:270] = 145; a[95:105, 30:270] = 20
        im = run(a); assert im.size[1] <= 12, f"白边里的灰纸留下了一个 {im.size} 的框"
        a = np.full((200, 300, 3), 95); a[95:105, :] = 20; a[:, 145:155] = 20
        al = np.asarray(run(a).getchannel("A")); assert al[10, 10] < 10 and al[100, 10] > 150, "发暗的扫描"
        a = np.full((200, 300, 3), 255); a[95:105, 30:270] = 120; a[98:102, 145:155] = 20   # a grey stroke on white paper
        im = run(a); assert im.size == (240, 10), f"白纸上的灰色笔画变成了 {im.size}"
        a = np.full((200, 300, 3), 255); a[20:180, :] = 20; a[90:110, 140:160] = 0   # ink of two shades over the middle
        assert run(a).size[1] >= 160, "中部较深的墨迹被提亮抹掉了"
        a = np.full((200, 300, 3), 255); a[20:180, :] = 120   # mostly mid-grey: kept as it is
        assert run(a) is not None, "以灰为主的画稿被丢掉了"
        a = np.full((200, 300, 3), 145)   # a blank grey scan: nothing to draw
        assert run(a) is None, "空白灰色扫描却给出了图片"
        for r0, r1 in ((40, 160), (20, 180)):   # ink over most of white paper, up to all of its middle
            a = np.full((200, 300, 3), 255); a[r0:r1, :] = 20
            al = np.asarray(run(a).getchannel("A")); assert al.max() > 200 and al.mean() > 200, f"白纸第 {r0}-{r1} 行上的墨迹"
        a = np.tile(np.linspace(220, 255, 300), (200, 1))[..., None].repeat(3, 2); a[60:100, :] = 120
        im = run(a); assert im is not None and np.asarray(im.getchannel("A")).max() > 100, "不均匀纸上的中灰笔画"
    print("prep.py 自检：通过（灰色、带白边与发暗的纸都被扣掉；墨重的与灰色画稿保留；空白扫描跳过）")


def main():
    if sys.argv[1:] == ["--selftest"]: return selftest()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("list", help="JSON 清单 [name, file, mode, side, (inset, [r,g,b])]")
    ap.add_argument("--src", default=".", help="清单里的文件所在的目录")
    ap.add_argument("--out", required=True, help="本书的 img 目录，例如 site/<book>/img")
    ap.add_argument("--ink", type=rgb, default=CREAM, help="线条颜色 r,g,b")
    ap.add_argument("--paper", type=rgb, default=CREAM, help="印刷边框颜色 r,g,b")
    ap.add_argument("--art", default="art.js", help="OUT 里的尺寸文件（默认 art.js）；用别的名字会加入 window.ART")
    a = ap.parse_args()
    src, out = pathlib.Path(a.src), pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    jf = out / a.art
    t = jf.read_text(encoding="utf-8") if jf.exists() else ""
    sizes = json.loads(re.findall(r"\{[^{}]*\}", t)[-1]) if t else {}   # the flat sizes object of any of the formats
    for name, f, mode, side, *rest in json.loads(pathlib.Path(a.list).read_text(encoding="utf-8")):
        if mode == "line":
            im = line(src / f, side, rest[0] if rest else 0, rest[1] if len(rest) > 1 else a.ink, name)
            if im is None:
                print(f"{name}：WARNING {f} 里没有线条（是浅色纸上的深色线条吗？），已跳过"); continue
        elif mode == "print":
            im = print_(src / f, side, a.paper)
        elif mode == "full":
            im = Image.open(src / f)
            im = im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB")
            im.thumbnail((side, side), Image.LANCZOS)
        else:
            raise SystemExit(f"{name}：mode {mode!r} 不是 line、print 或 full")
        im.save(out / f"{name}.webp", quality=88, method=5)
        sizes[name] = [im.width, im.height]
        print(name, mode, im.width, im.height)
    data = json.dumps(sizes, separators=(",", ":"))
    # an episode's file also works after an old `const ART` art.js, which window.ART does not see
    jf.write_text(f"window.ART = {data};\n" if a.art == "art.js" else f"window.ART = Object.assign(typeof ART === 'object' ? ART : {{}}, {data});\n", encoding="utf-8")
    print(len(sizes), "张图片在", jf)


if __name__ == "__main__":
    main()
