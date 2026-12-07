#!/usr/bin/env python3
"""把画在纯色键控背景（洋红）上的图像模型图片切成透明纸片：纸偶部件与道具。

    uv run --with pillow --with numpy --with scipy python cutout.py books/<book>/art/gen/doc-body.png --out site/<book>/img/cast
    uv run --with pillow --with numpy --with scipy python cutout.py books/<book>/art/gen/props.png --out site/<book>/img/props \\
        --split --names sign,notebook,cigar --sheet books/<book>/review/props.jpg

图像模型画不出透明，所以让它把角色或道具画在一种它们都不用的纯色上（多数角色用洋红 #ff00ff；粉色或紫色
角色用绿色），再在这里抠出来。键色默认取图片边缘的颜色（可用 --key HEX 指定）。每个边缘像素都从键色里反混，
而不只是做阈值：它的 alpha 来自离键色的距离，颜色里也去掉了键色，所以深色布景上不会留下粉边或白边。每张图
变成一个纸片；加 --split 时每个独立形状各成一个纸片（一张道具表、分开画的一个头和一副身体：让模型分开画，
比事后拆分一个图形更便宜），按行从左到右编号并打印中心点，下次运行就能用 --names 按这个顺序命名。小于
--min 像素的形状（默认 1500，噪声斑点）会被丢弃并计数。

写出 OUT/<name>.webp（裁到纸片）与 OUT/pieces.json：每个纸片的来源、它在源图里的框 [x, y, w, h]，以及脚点
（底部中点，按纸片自身像素），站着角色的构建器就把它钉在这里。--sheet 会写一张对照表，把每个纸片分别放在
深色、浅色与棋盘格底上，并标出名字和尺寸：每批之后都看一眼，检查深色底上的彩边、洞，以及变成半透明的部件。

会说明它做不到的事：边缘不是一种纯色的图片会停下来并列出找到的颜色；碰到图片边缘的纸片被画框切掉了
（让它周围多留些空间）；内部有半透明斑块的纸片含接近键色的颜色（洋红上的紫色外套；加 --split 时仍能找到并
命名该纸片）：换一种键色重新生成。--selftest 会在合成图上检查 --split。
"""
import argparse, json, pathlib, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd

LO, HI = 60, 170   # distance from the key (0-441) at which a pixel starts to count, and where it is wholly the figure's


def border_key(p):
    """The flat colour round the picture's edge, or a stop naming what was there instead."""
    edge = np.concatenate([p[:3].reshape(-1, 3), p[-3:].reshape(-1, 3), p[:, :3].reshape(-1, 3), p[:, -3:].reshape(-1, 3)])
    k = np.median(edge, axis=0)
    near = (np.linalg.norm(edge - k, axis=1) < 40).mean()
    if near < .8:
        sys.exit(f"图片边缘不是一种纯色（只有 {near:.0%} 接近 {hexs(k)}）：请让模型给出一直延伸到每条边的纯色键控"
                 "背景，或用 --key 指定")
    return k


hexs = lambda c: '#%02x%02x%02x' % tuple(int(round(v)) for v in c)


def unkey(p, k):
    """RGBA float array: alpha from the distance to the key, colour with the key unmixed out of every edge pixel."""
    d = np.linalg.norm(p - k, axis=2)
    a = np.clip((d - LO) / (HI - LO), 0, 1)
    c = (p - (1 - a[..., None]) * k) / np.maximum(a[..., None], 1e-3)
    return np.dstack([np.clip(c, 0, 255), a * 255])


def pieces(rgba, split, least):
    """[(mask, box)] of the picture's pieces, in rows left to right; and how many specks were dropped."""
    solid = rgba[..., 3] > 128
    if not split:
        return ([solid | (rgba[..., 3] > 8)] if solid.any() else []), 0
    # a piece drawn near the key (purple on magenta) is half see-through all over, with no solid pixel: it is found by its
    # faint body and then warned about as see-through, as without --split, rather than dropped
    body = rgba[..., 3] > 24
    # padded so that closing does not eat 4 px off a piece at the picture's edge (scipy erodes from a border of 0)
    lab, n = nd.label(nd.binary_closing(np.pad(body, 5), iterations=4)[5:-5, 5:-5])
    found, specks = [], 0
    for i, sl in enumerate(nd.find_objects(lab), 1):
        m = lab == i
        if m.sum() < least: specks += 1; continue
        found.append(nd.binary_dilation(m, iterations=3) & (rgba[..., 3] > 8))   # the soft edge round it too
    rows = max(1, rgba.shape[0] // 6)   # pieces whose centres lie within a sixth of the height count as one row
    cy = lambda m: np.argwhere(m)[:, 0].mean()
    found.sort(key=lambda m: (int(cy(m) // rows), np.argwhere(m)[:, 1].mean()))
    return found, specks


def checker(w, h, s=16):
    im = Image.new('RGB', (w, h), (205, 205, 205)); d = ImageDraw.Draw(im)
    for y in range(0, h, s):
        for x in range((y // s) % 2 * s, w, 2 * s): d.rectangle([x, y, x + s - 1, y + s - 1], fill=(250, 250, 250))
    return im


def sheet(made, path):
    """Each piece on dark, light and checked ground, one row a piece, its name and size above."""
    T = 220
    rows = []
    for name, im in made:
        t = im.copy(); t.thumbnail((T, T))
        row = Image.new('RGB', (3 * (T + 12) + 12, T + 34), (40, 40, 40))
        ImageDraw.Draw(row).text((12, 6), f'{name}  {im.width}x{im.height}', fill=(255, 230, 120))
        for k, ground in enumerate((Image.new('RGB', (T, T), (27, 27, 27)), Image.new('RGB', (T, T), (242, 239, 230)), checker(T, T))):
            ground.paste(t, ((T - t.width) // 2, (T - t.height) // 2), t)
            row.paste(ground, (12 + k * (T + 12), 26))
        rows.append(row)
    S = Image.new('RGB', (rows[0].width, sum(r.height for r in rows)), (40, 40, 40))
    y = 0
    for r in rows: S.paste(r, (0, y)); y += r.height
    path.parent.mkdir(parents=True, exist_ok=True); S.convert('RGB').save(path, quality=88)
    print('对照表', path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src', nargs='+', type=pathlib.Path, help='画在纯色键控背景上的图片')
    ap.add_argument('--out', type=pathlib.Path, required=True, help='存放纸片与 pieces.json 的目录（必填）')
    ap.add_argument('--key', help='键色，写成 #rrggbb（默认取图片边缘的颜色）')
    ap.add_argument('--split', action='store_true', help='每个独立形状各成一个纸片（一张道具表）')
    ap.add_argument('--names', help='用逗号分隔的纸片名字，按打印顺序对应（仅一张图片）')
    ap.add_argument('--min', type=int, default=1500, help='丢弃小于这么多像素的形状（默认 1500）')
    ap.add_argument('--sheet', type=pathlib.Path, help='把纸片放在深色、浅色与棋盘格底上的对照表')
    a = ap.parse_args()
    names = a.names.split(',') if a.names else None
    if names and len(a.src) > 1: ap.error('--names 只能为一张图片的纸片命名')
    a.out.mkdir(parents=True, exist_ok=True)
    jf = a.out / 'pieces.json'
    meta = json.loads(jf.read_text(encoding='utf-8')) if jf.exists() else {}
    made, bad = [], 0
    for src in a.src:
        p = np.asarray(Image.open(src).convert('RGB')).astype(float)
        k = np.array([int(a.key.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)], float) if a.key else border_key(p)
        rgba = unkey(p, k)
        found, specks = pieces(rgba, a.split, a.min)
        if not found: print(f'{src.name}：里面除了键色 {hexs(k)} 什么都没有'); bad += 1; continue
        if names and len(names) != len(found):
            print(f'{src.name}：有 {len(found)} 个纸片，却给了 {len(names)} 个名字：下面会列出纸片编号；请给全部命名')
            names = None
        H, W = rgba.shape[:2]
        for i, m in enumerate(found):
            name = names[i] if names else src.stem if len(found) == 1 else f'{src.stem}-{i + 1}'
            ys, xs = np.nonzero(m)
            x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
            piece = rgba.copy(); piece[~m, 3] = 0
            piece = piece[y0:y1, x0:x1]
            im = Image.fromarray(piece.astype(np.uint8), 'RGBA')
            im.save(a.out / f'{name}.webp', quality=92)
            solid = piece[..., 3] > 250
            feet = [round(float(np.nonzero(solid[-1] if solid[-1].any() else piece[-1, :, 3] > 8)[0].mean()), 1), int(y1 - y0)]
            meta[name] = {'source': src.name, 'box': [int(x0), int(y0), int(x1 - x0), int(y1 - y0)], 'feet': feet}
            warn = []
            if x0 == 0 or y0 == 0 or x1 == W or y1 == H: warn.append('碰到图片边缘：被画框切掉了？请让它周围多留些空间')
            inner = nd.binary_erosion(piece[..., 3] > 8, iterations=6)
            holes = (inner & (piece[..., 3] < 200)).sum() / max(1, inner.sum())
            if holes > .005: warn.append(f'内部有 {holes:.1%} 是半透明：颜色接近键色 {hexs(k)}；请换一种键色重新生成')
            print(f'{name:16s} 来自 {src.name}：中心 {(x0 + x1) / 2:.0f},{(y0 + y1) / 2:.0f}  框 {x0},{y0} {x1 - x0}x{y1 - y0}'
                  + ''.join(f'\n  警告 {w}' for w in warn))
            bad += bool(warn); made.append((name, im))
        if specks: print(f'{src.name}：丢弃了 {specks} 个小于 --min {a.min} px 的斑点')
    jf.write_text(json.dumps(meta, indent=1), encoding='utf-8')
    print(f'{len(made)} 个纸片已写入 {a.out}（pieces.json）')
    if a.sheet and made: sheet(made, a.sheet)
    sys.exit(1 if bad else 0)


def selftest():
    """--split keeps a piece drawn near the key and the edge row of a piece at the picture's edge."""
    p = np.zeros((400, 800, 3)); p[:] = (255, 0, 255)
    p[150:400, 250:351] = (30, 60, 200)   # down to the bottom edge
    p[100:251, 500:651] = (200, 60, 180)  # purple on magenta: no pixel over alpha 128
    p[50:151, 50:151] = (240, 200, 40)
    found, _ = pieces(unkey(p, border_key(p)), True, 1500)
    assert len(found) == 3, f'找到 {len(found)} 个纸片，不是 3 个'
    assert any(np.nonzero(m)[0].max() == 399 for m in found), '贴边纸片的最底一行丢了'
    print('cutout.py 自检通过：（接近键色的纸片能找到，贴边纸片保留最底一行）')


if __name__ == '__main__':
    selftest() if sys.argv[1:] == ['--selftest'] else main()
