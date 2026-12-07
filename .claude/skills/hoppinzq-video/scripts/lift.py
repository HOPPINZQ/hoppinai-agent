#!/usr/bin/env python3
"""从扫描的纸本墨线书（故事书自己的插图）里抠出角色、布景与文字，供纸偶动画使用。

    uv run --with pillow --with numpy --with opencv-python-headless python lift.py MANIFEST.json [MORE.json ...]
        --pages books/<book>/pages --out site/<book>/img [--only NAME ...] [--sheet books/<book>/review/lift]
    ... lift.py grid PAGE.png OUT.jpg [--box X0,Y0,X1,Y1] [--step 100]     # 带坐标网格的裁剪图，用来读坐标

坐标是 --pages 里页面图像的页面像素（PNG 以清单的 "page" 命名，例如 p05.png）；从 `grid` 裁剪图上读出。
每张图都会调平：亮度达到或超过 `levels[1]` 的变成书的纸张颜色（扫描污点与下一页透印会被去掉），达到或低于
`levels[0]` 的变成墨色，中间是柔和过渡，这样来自不同页面、不同扫描的纸片能彼此匹配。

清单（可给多个；后面的会增补并替换前面同名条目）：

    {"paper": [239, 232, 214], "ink": [30, 26, 22], "levels": [80, 190], "res": 2.5, "setRes": 2,
     "pieces": {
       "man": {"page": "p05", "scale": 0.5, "poly": [[x, y], ...], "mask": "auto", "close": 9,
               "anchor": [x, y],                                   纸偶的摆放点（默认底部中点）
               "faces": -1,                                        画朝哪边（-1 左，1 右），记进 cut.js
               "erase": [[[x, y], ...]],                           先涂成纸的区域（多余的小猫、一个字）
               "holes": [[[x, y], ...]],                           从轮廓中挖掉的区域（手臂与身体之间的纸）
               "shadow": 0.38,                                     烘焙投影的强度（0：无；"ink" 纸片为 0）；
                                                                   有分件的纸片每个分件各一张影子图（sf），
                                                                   cut.js 把它画在所有分件之下，随各自分件移动
               "parts": {"legF": {"poly": [...], "cap": [...], "pivot": [x, y]}, ...},
                       或 {"frac": [x0, y0, x1, y1], "capFrac": [...], "pivotFrac": [x, y]}：按图形自身包围盒
                       的比例给框（0, 0 是左上，1, 1 是右下），适合小猫拆成 legF、legH、tail、head 这类
                       不用读坐标的小图形；先看对照表确认
                       "under": "fill" 让身体在分件后方保留完整（修补），这样从外套上抬起的手臂不会留下纸洞
               "order": ["legB", "legF", "body", "armF"]}},        绘制顺序，从后到前（"body" 是没有被任何分件取走的部分）
     "sets": {
       "house": {"page": "p05", "box": [x0, y0, x1, y1], "world": [x, y, w], "erase": [...], "fill": [...],
                 "layers": [{"name": "band", "poly": [...], "k": 0.9}, ...], "base": {"name": "page", "k": 1}}}}

pieces：`scale` 是每页面像素对应的世界像素，默认 900 / 页面高度，也就是用整页做布景时的比例，所以把角色放回
它自己页面的布景里不需要再缩放。`mask` 为 "auto"（默认）时取图形轮廓：`poly` 内的墨（围着图形的一圈松散套索），
用 `close` 页面像素闭运算让轮廓封口，并填掉内部的洞，这样外套或脸里的米色纸保持不透明，布景不会透出来。
当图形站在画好的背景上时用 "poly"（此时套索就是剪裁线，要画得贴身），文字与线条画用 "ink"，让它们漂浮而纸透明。
分件取自己 `poly` 内的轮廓；`cap` 是身体保留时它额外复制的区域（外套下大腿的顶端，这样摆动的腿不会在胯部张开
一个洞）。每个纸片写成 OUT/cut/<name>.webp，有分件时写成 <name>-<part>.webp，分辨率是每世界像素 res 像素
（所以 2 倍特写仍然清晰），并列在 OUT/cut/cut.js 的 window.CUT[name] =
{w, h, ax, ay, page, pa, sc, parts: [{n, f, x, y, w, h, px, py}]} 里，单位为世界像素（页面像素乘 scale）：
x, y 是分件以纸片左上角为原点的框，px, py 是同一坐标系里的轴心，ax, ay 是锚点（pa：页面像素里的锚点，
sc：比例），这样角色能精确放回它在自己页面布景里站的位置。没有分件的纸片只有一个分件 "body"。布景的第一个图层
带 `page`（{pages: [[name, width]], s, x0, y0, wx, wy}：world = w + (page - x0)·s），是从页面像素到布景
世界像素的同一映射。

sets：`box`（页面像素）从页面上裁出（给一个页面列表，例如 ["p06", "p07"]，会先把它们并排放好，跨页成为一张宽图，
框从左页开始算），并按世界坐标 [x, y]、宽度 w 摆放（默认：适配 900 像素画框高度并居中于 800）。`erase` 多边形
涂成纸（空白纸上的手写字、从空白纸上抠出的图形）；`fill` 多边形从周围修补（从画好的背景上抠出的图形；
在更好的补丁出现前的替代品）。`pad` [x, y] 世界像素的空白纸会加在底图四周（默认 [300, 60]）：页面比画框窄，
镜头会看到边缘之外的纸。`patch` [{"file": "patch.png", "poly": [...]}] 在修补之后把给定图片（与页面或跨页同尺寸）
贴进每个多边形，用于图像模型已画好的洞。每个图层是清理后图片在它多边形内的部分（外面透明，保留自己的纸），
底图是其余部分，图层原来的位置换成纯纸（这样移动的图层不会露出洞；`keepUnder`: true 则保留那里的画，用于
小视差）；图层按列出顺序写在底图前方。写出 OUT/sets/<set>/<layer>.webp 与 -soft.webp，分辨率是每世界像素
`res` 像素，并把该布景合并进 OUT/sets/sets.js（paperCam 清单），保留其他布景。--sheet 每次运行写一张对照表
（纸片放在灰底上，勾出分件，标出轴心与锚点），用之前先看：SHEET/pieces.jpg，带 --only 时是
SHEET/pieces-<names>.jpg，所以局部运行不会覆盖整次运行的对照表。

运行时会点名它做不到的事：多边形超出页面、某个分件没有取到墨、纸片轮廓远大于它的墨（轮廓没封口：调大 `close`
或把 poly 画紧些）、页面不存在；对自动遮罩还有：轮廓沿着套索走（把天空或地面的排线带进来了，或浅色图形在深色
背景上，auto 无法切：目前还没有种子遮罩）、轮廓未闭合（轮廓几乎全是墨，而 4 倍 `close` 填进大量纸：图形会变
半透明；目前还没有封口线），并指出涉及哪些分件。用不同分件重新抠出的纸片会删掉旧图片，并逐个点名。
"""
import argparse, hashlib, json, pathlib, re, sys, tempfile
try:
    import fcntl
except ImportError:   # Windows: no flock, so runs into one book are not serialised (said when it matters)
    fcntl = None
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import cv2


def grid(src, out, box, step):
    im = Image.open(src).convert('RGB')
    x0, y0, x1, y1 = box or (0, 0, im.width, im.height)
    im = im.crop((x0, y0, x1, y1)); k = 1600 / max(im.size);   # small crops are enlarged, for precise points
    im = im.resize((round(im.width * k), round(im.height * k)))
    d = ImageDraw.Draw(im)
    for v in range((x0 // step + 1) * step, x1, step):
        X = (v - x0) * k; d.line([(X, 0), (X, im.height)], fill=(230, 40, 40) if v % (step * 5) == 0 else (240, 140, 140), width=1)
        d.text((X + 2, 2), str(v), fill=(200, 0, 0))
    for v in range((y0 // step + 1) * step, y1, step):
        Y = (v - y0) * k; d.line([(0, Y), (im.width, Y)], fill=(40, 90, 230) if v % (step * 5) == 0 else (140, 160, 240), width=1)
        d.text((2, Y + 2), str(v), fill=(0, 0, 200))
    im.save(out, quality=85); print(out, im.size, f'1 px = {1 / k:.2f} 页面像素')


class Book:
    def __init__(self, m, pages):
        self.paper = np.array(m.get('paper', [239, 232, 214]), float); self.ink = np.array(m.get('ink', [30, 26, 22]), float)
        self.levels = m.get('levels', [80, 190]); self.pages = pathlib.Path(pages); self.cache = {}

    def page(self, name):
        names = name if isinstance(name, list) else [name]
        key = '+'.join(names)
        if key not in self.cache:
            ims = []
            for n in names:
                f = self.pages / f'{n}.png'
                if not f.exists(): sys.exit(f'未知页面 {n!r}：没有 {f}')
                ims.append(np.asarray(Image.open(f).convert('L'), float))
            h = min(i.shape[0] for i in ims)
            self.cache[key] = np.concatenate([i[:h] for i in ims], axis=1)
        return self.cache[key]

    def tone(self, lum, levels=None):
        """luminance -> ink amount t (0 paper, 1 ink)."""
        lo, hi = levels or self.levels
        return np.clip((hi - lum) / (hi - lo), 0, 1) ** .85

    def rgb(self, t):
        return (self.paper[None, None] + (self.ink - self.paper)[None, None] * t[..., None]).clip(0, 255)


def poly_mask(shape, poly, ox=0, oy=0):
    m = np.zeros(shape, np.uint8)
    if poly: cv2.fillPoly(m, [np.round(np.array(poly, float) - [ox, oy]).astype(np.int32)], 1)
    return m.astype(bool)


def check_poly(where, poly, W, H):
    p = np.array(poly, float)
    if p.ndim != 2 or len(p) < 3: sys.exit(f'{where}：多边形至少需要 3 个 [x, y] 点')
    if (p[:, 0] < -2).any() or (p[:, 1] < -2).any() or (p[:, 0] > W + 2).any() or (p[:, 1] > H + 2).any():
        print(f'警告 {where}：多边形超出页面（{W}x{H}）；已裁剪', file=sys.stderr)


def silhouette(t, region, close, mode):
    if mode == 'poly': return region
    if mode == 'ink': return region & (t > 0.02)
    ink = ((t > 0.25) & region).astype(np.uint8)
    if close > 0:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * close + 1, 2 * close + 1))
        ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, k)
    # fill holes: everything not reachable from the border through non-ink
    inv = (1 - ink).astype(np.uint8); h, w = inv.shape
    pad = np.pad(inv, 1, constant_values=1); ff = np.zeros((h + 4, w + 4), np.uint8)
    cv2.floodFill(pad, ff, (0, 0), 2)
    filled = (pad[1:-1, 1:-1] != 2) & region
    n, lab, st, _ = cv2.connectedComponentsWithStats(filled.astype(np.uint8), 8)
    if n > 2:   # drop specks far smaller than the figure
        big = st[1:, cv2.CC_STAT_AREA].max()
        keep = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] >= big * 0.02]
        filled = np.isin(lab, keep)
    return filled


def audit_auto(name, P, t, region, sil, x0, y0):
    """Say where an auto mask likely went wrong, naming the piece or part: the silhouette runs along the lasso (ink
    beyond the figure was taken in: sky or ground hatching, or a light figure on dark ground), or a much larger `close`
    fills much more paper (an outline left open, so the paper inside shows the set through). lift.py has no seal or seed
    option yet, so the way out is a tighter poly, holes, or "mask": "poly"."""
    edge = region & ~cv2.erode(region.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    if edge.sum() and (sil & edge).sum() > 0.25 * edge.sum():
        dark = ((t > 0.25) & region).sum() / region.sum()
        why = '浅色图形在深色背景上？（auto 会保留深色背景）' if dark > 0.6 else \
              '把图形之外的墨（天空、地面、旁边的元素）带了进来'
        print(f'警告 {name}：轮廓沿着 {(sil & edge).sum() / edge.sum():.0%} 的套索走：{why}；'
              f'把那里的 poly 画紧些，或改用 "mask": "poly"', file=sys.stderr)
    # see-through: the silhouette is little more than its ink, and closing 4x wider gaps adds much paper inside it
    close = P.get('close', 9); big = 4 * close
    ink = sil & (t > 0.25)
    if sil.sum() > 200 and ink.sum() > 0.85 * sil.sum():
        wide = silhouette(t, region, big, 'auto'); added = wide & ~sil
        if added.sum() > 0.5 * sil.sum():
            parts = {pn: poly_mask(sil.shape, D['poly'], x0, y0) for pn, D in P.get('parts', {}).items() if 'poly' in D}
            where = [pn for pn, own in parts.items() if (added & own).sum() > 0.25 * max(1, (sil & own).sum())]
            print(f'警告 {name}：轮廓似乎没有闭合{"（在 " + "、".join(where) + "）" if where else ""}：'
                  f'轮廓几乎全是墨，而把间隙从 {close} px 闭到 {big} px 会让面积增加 '
                  f'{added.sum() / sil.sum():.1f} 倍，里面的纸会变成半透明；请调大 "close"，'
                  f'或改用 "mask": "poly" 描边（若是深色图形、本身就有开放形状，忽略此警告）', file=sys.stderr)


def lift_piece(book, name, P, res, out, sheet):
    lum = book.page(P['page']).copy(); H, W = lum.shape
    for e in P.get('erase', []): check_poly(f'{name} erase', e, W, H); lum[poly_mask(lum.shape, e)] = 255
    poly = P.get('poly') or [[0, 0], [W, 0], [W, H], [0, H]]
    check_poly(f'{name} poly', poly, W, H)
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    x0, y0, x1, y1 = max(0, int(min(xs)) - 4), max(0, int(min(ys)) - 4), min(W, int(max(xs)) + 5), min(H, int(max(ys)) + 5)
    L = lum[y0:y1, x0:x1]; t = book.tone(L, P.get('levels'))
    region = poly_mask(L.shape, poly, x0, y0)
    mode = P.get('mask', 'auto')
    sil = silhouette(t, region, P.get('close', 9), mode)
    for h in P.get('holes', []): check_poly(f'{name} hole', h, W, H); sil &= ~poly_mask(L.shape, h, x0, y0)
    if mode == 'auto':
        inked = ((t > 0.25) & region).sum()
        if inked and sil.sum() > 12 * inked:
            print(f'警告 {name}：轮廓是它墨迹的 {sil.sum() / inked:.0f} 倍；轮廓可能没有闭合'
                  f'（调大 "close"、把 poly 画紧些，或改用 "mask": "poly"）', file=sys.stderr)
        audit_auto(name, P, t, region, sil, x0, y0)
    alpha = (t if mode == 'ink' else sil.astype(float)) * sil
    alpha = cv2.GaussianBlur(alpha.astype(np.float32), (3, 3), 0.7) if mode != 'ink' else alpha
    rgb = book.rgb(t)
    s = P.get('scale', 900 / H); px_per = s * res   # default: the scale of a set that fits its page to the frame's height
    parts_def = {pn: dict(D) for pn, D in P.get('parts', {}).items()}
    taken = np.zeros(L.shape, bool); parts = {}
    ys_, xs_ = np.nonzero(alpha > 0.05)
    if len(xs_):   # "frac" parts: boxes in fractions of the figure's own box, so a cat splits without reading coordinates
        fx0, fy0, fw, fh = x0 + xs_.min(), y0 + ys_.min(), xs_.max() - xs_.min() + 1, ys_.max() - ys_.min() + 1
        at = lambda u, v: [fx0 + u * fw, fy0 + v * fh]
        for pn, D in parts_def.items():
            if 'frac' in D:
                a0, b0, a1, b1 = D['frac']; D['poly'] = [at(a0, b0), at(a1, b0), at(a1, b1), at(a0, b1)]
            if 'capFrac' in D:
                a0, b0, a1, b1 = D['capFrac']; D['cap'] = [at(a0, b0), at(a1, b0), at(a1, b1), at(a0, b1)]
            if 'pivotFrac' in D: D['pivot'] = at(*D['pivotFrac'])
    for pn, D in parts_def.items():
        if 'poly' not in D: print(f'警告 {name}.{pn}：没有 "poly" 或 "frac"；跳过该分件', file=sys.stderr); continue
        check_poly(f'{name}.{pn}', D['poly'], W, H)
        own = poly_mask(L.shape, D['poly'], x0, y0)
        cap = poly_mask(L.shape, D.get('cap'), x0, y0)
        # the part reaches 3 page px past its cut line, under or over the body, so the two never show a pale seam
        lap = cv2.dilate(own.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
        a = alpha * (lap | cap)
        if a.sum() < 20: print(f'警告 {name}.{pn}：该分件没有取到墨（poly 没对准图形？）', file=sys.stderr)
        parts[pn] = (a, D.get('pivot'))
        taken |= own
    # "under": "fill" on a part keeps the body whole behind it, inpainted from the body round it, so an arm that swings
    # out leaves the coat behind it drawn instead of a hole of paper. A stand-in: on a hatched coat it is a grey smear
    # (woman5's bodice), so it suits a plain coat or a small lift; a hatched one wants a painted patch
    under = np.zeros(L.shape, bool)
    for pn, D in parts_def.items():
        if D.get('under') == 'fill' and 'poly' in D: under |= poly_mask(L.shape, D['poly'], x0, y0)
    body_rgb = rgb
    if under.any():
        m = (under & sil).astype(np.uint8)   # only under the part: the body round it keeps Gág's own pixels
        body_rgb = cv2.inpaint(rgb.astype(np.uint8), m, 9, cv2.INPAINT_TELEA).astype(float)
    parts['body'] = (alpha * ~(taken & ~under), P.get('pivot'))
    order = P.get('order') or ([n for n, D in parts_def.items() if D.get('cap')] + ['body'] + [n for n, D in parts_def.items() if not D.get('cap')])
    for n in parts:
        if n not in order: print(f'警告 {name}：分件 {n} 不在 "order" 里；放在最后画', file=sys.stderr); order.append(n)
    ys_, xs_ = np.nonzero(alpha > 0.05)
    if not len(xs_): print(f'警告 {name}：没有抠出任何东西（轮廓为空）', file=sys.stderr); return None
    bx0, by0 = xs_.min(), ys_.min(); bw, bh = xs_.max() - bx0 + 1, ys_.max() - by0 + 1
    anc = P.get('anchor') or [x0 + bx0 + bw / 2, y0 + by0 + bh]
    entry = {'w': round(float(bw * s), 1), 'h': round(float(bh * s), 1), 'ax': round(float((anc[0] - x0 - bx0) * s), 1), 'ay': round(float((anc[1] - y0 - by0) * s), 1),
             'page': P['page'], 'pa': [round(float(anc[0]), 1), round(float(anc[1]), 1)], 'sc': s, 'parts': []}
    if 'faces' in P: entry['faces'] = P['faces']   # -1: drawn looking left (cut.js turns a walking crowd by it)
    (out / 'cut').mkdir(parents=True, exist_ok=True)
    one = len(parts) == 1
    shadow = P.get('shadow', 0.38 if mode != 'ink' else 0)
    for pn in order:
        a, piv = parts[pn]
        yy, xx = np.nonzero(a > 0.02)
        if not len(xx): continue
        cx0, cy0, cx1, cy1 = xx.min(), yy.min(), xx.max() + 1, yy.max() + 1
        src = body_rgb if pn == 'body' else rgb
        rgba = np.dstack([src[cy0:cy1, cx0:cx1], a[cy0:cy1, cx0:cx1] * 255]).astype(np.uint8)
        im = Image.fromarray(rgba, 'RGBA')
        im = im.resize((max(1, round(im.width * px_per)), max(1, round(im.height * px_per))), Image.LANCZOS)
        fn = f'{name}.webp' if one else f'{name}-{pn}.webp'
        sf = None
        if shadow:   # a soft drop shadow, as the paper filter gives a drawn piece
            pd = round(8 * res); size = (im.width + 2 * pd, im.height + 2 * pd)
            a8 = Image.new('L', size, 0); a8.paste(im.getchannel('A'), (pd + round(2.5 * res), pd + round(3.5 * res)))
            a8 = a8.filter(ImageFilter.GaussianBlur(2.2 * res)).point(lambda v: int(v * shadow))
            base = Image.new('RGBA', size, (42, 22, 8, 0)); base.putalpha(a8)
            cx0 -= pd / px_per; cy0 -= pd / px_per; cx1 += pd / px_per; cy1 += pd / px_per
            if one: base.alpha_composite(im, (pd, pd)); im = base
            else:   # each part's shadow is its own picture, drawn under every part (cut.js), so a cut edge never shows
                sf = f'{name}-{pn}-sh.webp'; base.save(out / 'cut' / sf, quality=80, method=6)
                im = base.copy(); im.putalpha(0); im.alpha_composite(Image.fromarray(rgba, 'RGBA').resize((im.width - 2 * pd, im.height - 2 * pd), Image.LANCZOS), (pd, pd))
        im.save(out / 'cut' / fn, quality=90, method=6)
        piv = piv or [x0 + (cx0 + cx1) / 2, y0 + (cy0 + cy1) / 2]
        r = lambda v: round(float(v), 1)
        entry['parts'].append({'n': pn, 'f': fn, 'x': r((cx0 - bx0) * s), 'y': r((cy0 - by0) * s), 'w': r((cx1 - cx0) * s),
                               'h': r((cy1 - cy0) * s), 'px': r((piv[0] - x0 - bx0) * s), 'py': r((piv[1] - y0 - by0) * s),
                               **({'sf': sf} if sf else {})})
    if sheet is not None:
        tile = Image.new('RGB', (round(bw * s) + 20, round(bh * s) + 40), (150, 150, 150))
        d = ImageDraw.Draw(tile)
        for p in entry['parts']:
            pim = Image.open(out / 'cut' / p['f']).resize((max(1, round(p['w'])), max(1, round(p['h']))))
            tile.paste(pim, (round(p['x']) + 10, round(p['y']) + 30), pim)
        for p in entry['parts']:
            if len(entry['parts']) > 1: d.rectangle([p['x'] + 10, p['y'] + 30, p['x'] + p['w'] + 10, p['y'] + p['h'] + 30], outline=(0, 90, 200))
            d.ellipse([p['px'] + 6, p['py'] + 26, p['px'] + 14, p['py'] + 34], outline=(220, 0, 0), width=2)
        d.line([entry['ax'] + 2, entry['ay'] + 30, entry['ax'] + 18, entry['ay'] + 30], fill=(0, 160, 0), width=3)
        d.text((4, 4), f"{name} {entry['w']:.0f}x{entry['h']:.0f}", fill=(0, 0, 0))
        sheet.append(tile)
    # a piece re-lifted with other parts (a cat split into legs) leaves its old pictures behind: remove them, and say so
    keep = {p['f'] for p in entry['parts']} | {p['sf'] for p in entry['parts'] if p.get('sf')}
    # ponytail: a part name is one word, so 'man-old.webp' of a piece 'man-old' would count as a part of 'man'
    own = re.compile(re.escape(name) + r'(-[A-Za-z0-9]+)?(-sh)?\.webp')
    for f in (out / 'cut').glob(f'{name}*.webp'):
        if own.fullmatch(f.name) and f.name not in keep: f.unlink(); print(f'已删除 {f.name}（不再是 {name} 的分件）')
    return entry


def lift_set(book, name, S, res, out):
    lum = book.page(S['page']).copy(); H, W = lum.shape
    for e in S.get('erase', []): check_poly(f'{name} erase', e, W, H); lum[poly_mask(lum.shape, e)] = 255
    t = book.tone(lum, S.get('levels'))
    fills = S.get('fill', [])
    if fills:
        m = np.zeros(lum.shape, np.uint8)
        for f in fills: check_poly(f'{name} fill', f, W, H); m |= poly_mask(lum.shape, f).astype(np.uint8)
        ys_, xs_ = np.nonzero(m); g = 40   # inpaint only round the holes: the whole page takes minutes
        a0, b0, a1, b1 = max(0, ys_.min() - g), max(0, xs_.min() - g), ys_.max() + g, xs_.max() + g
        t8 = (t * 255).astype(np.uint8); t8[a0:a1, b0:b1] = cv2.inpaint(t8[a0:a1, b0:b1], m[a0:a1, b0:b1], 9, cv2.INPAINT_TELEA)
        t = t8.astype(float) / 255
    rgb = book.rgb(t)
    for p in S.get('patch', []):
        src = np.asarray(Image.open(p['file']).convert('L').resize((W, H)), float)
        m = poly_mask(lum.shape, p['poly'])
        m = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 3)[..., None]
        rgb = rgb * (1 - m) + book.rgb(book.tone(src, S.get('levels'))) * m
    x0, y0, x1, y1 = S.get('box', [0, 0, W, H])
    wx, wy, ww = [*(S.get('world') or []), None, None, None][:3]   # [x, y] alone: w is fitted, as with no world
    if ww is None:
        ww = (x1 - x0) * 900 / (y1 - y0)
        wx, wy = 800 - ww / 2 if wx is None else wx, 0 if wy is None else wy
    s = ww / (x1 - x0)
    taken = np.zeros(lum.shape, bool); made = []
    for Lr in S.get('layers', []):
        check_poly(f"{name}.{Lr['name']}", Lr['poly'], W, H)
        m = poly_mask(lum.shape, Lr['poly']); made.append((Lr, m)); taken |= m
    base = S.get('base', {'name': 'page', 'k': 1})
    keep_base = S.get('keepUnder', False)   # True: the base keeps what layers cover (for small parallax)
    entries, files = [], []
    px_, py_ = [round(v / s) for v in S.get('pad', [300, 60])]   # paper round the page, in page px: the frame is wider than a page
    under = rgb.copy()
    if not keep_base: under[taken] = book.paper   # what the layers cover is plain paper in the base, never a hole
    for Lr, m in [(base, np.ones(lum.shape, bool))] + made:
        a = cv2.GaussianBlur(m.astype(np.float32), (3, 3), 0.8)
        rgba = np.dstack([under if Lr is base else rgb, a * 255])[y0:y1, x0:x1]
        if Lr is base and (px_ or py_):
            pad = np.zeros((rgba.shape[0] + 2 * py_, rgba.shape[1] + 2 * px_, 4)); pad[...] = [*book.paper, 255]
            pad[py_:py_ + rgba.shape[0], px_:px_ + rgba.shape[1]] = rgba; rgba = pad
        yy, xx = np.nonzero(rgba[..., 3] > 3)
        if not len(xx): print(f"警告 {name}.{Lr['name']}：图层在框内是空的", file=sys.stderr); continue
        cx0, cy0, cx1, cy1 = (xx.min(), yy.min(), xx.max() + 1, yy.max() + 1) if Lr is not base else (0, 0, rgba.shape[1], rgba.shape[0])
        im = Image.fromarray(rgba[cy0:cy1, cx0:cx1].astype(np.uint8), 'RGBA')
        im = im.resize((round((cx1 - cx0) * s * res), round((cy1 - cy0) * s * res)), Image.LANCZOS)
        if Lr is base: cx0 -= px_; cy0 -= py_; cx1 -= px_; cy1 -= py_
        files.append((Lr['name'], im))
        entries.append({'name': Lr['name'], 'k': Lr.get('k', 1), 'box': [round(float(wx + cx0 * s), 1), round(float(wy + cy0 * s), 1), round(float((cx1 - cx0) * s), 1), round(float((cy1 - cy0) * s), 1)],
                        'soft': True, **({'stage': True} if Lr.get('stage') else {})})
    d = out / 'sets' / name; d.mkdir(parents=True, exist_ok=True)
    for f in d.glob('*.webp'): f.unlink()
    for n, im in files:
        im.save(d / f'{n}.webp', quality=88, method=6)
        im.filter(ImageFilter.GaussianBlur(5 * res)).save(d / f'{n}-soft.webp', quality=78, method=6)
    pages = S['page'] if isinstance(S['page'], list) else [S['page']]
    entries[0]['paper'] = '#%02x%02x%02x' % tuple(int(v) for v in book.paper)   # paperCam lays the set on a sheet of it
    entries[0]['page'] = {'pages': [[n, book.page(n).shape[1]] for n in pages], 's': round(float(s), 5), 'x0': int(x0), 'y0': int(y0), 'wx': round(float(wx), 2), 'wy': round(float(wy), 2)}
    print('布景', name, [(e['name'], e['box']) for e in entries], f'（页面像素 × {s:.3f}）')
    return entries


def main():
    if len(sys.argv) > 1 and sys.argv[1] == 'grid':
        ap = argparse.ArgumentParser(); ap.add_argument('cmd'); ap.add_argument('src'); ap.add_argument('out')
        ap.add_argument('--box', help='裁剪框 X0,Y0,X1,Y1'); ap.add_argument('--step', type=int, default=100, help='网格间距（默认 100）'); a = ap.parse_args()
        return grid(a.src, a.out, [int(v) for v in a.box.split(',')] if a.box else None, a.step)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('manifests', nargs='+', help='一个或多个清单 JSON（后面的增补前面的）'); ap.add_argument('--pages', required=True, help='页面图片目录（必填）'); ap.add_argument('--out', required=True, help='输出目录，通常是 site/<书>/img（必填）')
    ap.add_argument('--only', nargs='+', help='只处理这些纸片或布景'); ap.add_argument('--sheet', help='对照表的输出目录')
    a = ap.parse_args()
    m = {}
    for f in a.manifests:
        d = json.loads(pathlib.Path(f).read_text(encoding='utf-8'))
        for k, v in d.items():
            m[k] = {**m.get(k, {}), **v} if isinstance(v, dict) and k in ('pieces', 'sets') else v
    out = pathlib.Path(a.out)
    # several workers may lift into one book at once: one run at a time, so no run's cut.js or sets.js is lost
    key = hashlib.md5(str(out.resolve()).encode()).hexdigest()[:10]
    lock = open(pathlib.Path(tempfile.gettempdir()) / f'lift-{key}.lock', 'w', encoding='utf-8')
    if fcntl:
        fcntl.flock(lock, fcntl.LOCK_EX)
    else:
        print('注意：本系统没有文件锁（fcntl）：同一本书同一时间只跑一个 lift.py，否则一次运行会丢掉另一次的 cut.js/sets.js 条目')
    book = Book(m, a.pages); res = m.get('res', 2.5); set_res = m.get('setRes', 2)
    want = lambda n: not a.only or n in a.only
    cut_js = out / 'cut' / 'cut.js'
    cut = json.loads(cut_js.read_text(encoding='utf-8').split('=', 1)[1].strip().rstrip(';')) if cut_js.exists() else {}
    sheet = [] if a.sheet else None
    for n, P in m.get('pieces', {}).items():
        if want(n):
            e = lift_piece(book, n, P, res, out, sheet)
            if e: cut[n] = e; print('纸片', n, f"{e['w']:.0f}x{e['h']:.0f}", [p['n'] for p in e['parts']])
    if cut:
        cut_js.parent.mkdir(parents=True, exist_ok=True)
        cut_js.write_text('window.CUT = ' + json.dumps(cut, separators=(',', ':')) + ';\n', encoding='utf-8')
    sets_js = out / 'sets' / 'sets.js'
    sets = json.loads(sets_js.read_text(encoding='utf-8').split('=', 1)[1].strip().rstrip(';')) if sets_js.exists() else {}
    for n, S in m.get('sets', {}).items():
        if want(n):
            sets[n] = lift_set(book, n, S, S.get('res', set_res), out)
            sets_js.parent.mkdir(parents=True, exist_ok=True)
            sets_js.write_text('window.SETS = ' + json.dumps(sets) + ';\n', encoding='utf-8')
    if a.only:
        for n in a.only:
            if n not in m.get('pieces', {}) and n not in m.get('sets', {}): print(f'警告 --only {n}：没有这个纸片或布景', file=sys.stderr)
    if sheet:
        W = 1800; rows, row, x, h = [], [], 0, 0
        for t in sheet:
            if x + t.width > W and row: rows.append((row, h)); row, x, h = [], 0, 0
            row.append((x, t)); x += t.width + 6; h = max(h, t.height)
        rows.append((row, h))
        S = Image.new('RGB', (W, sum(h for _, h in rows) + 6 * len(rows)), (120, 120, 120)); y = 0
        for r, h in rows:
            for x, t in r: S.paste(t, (x, y))
            y += h + 6
        p = pathlib.Path(a.sheet); p.mkdir(parents=True, exist_ok=True)
        f = p / ('pieces-' + '-'.join(a.only) + '.jpg' if a.only else 'pieces.jpg')   # --only: never over the whole run's sheet
        S.save(f, quality=85); print('对照表', f)


if __name__ == '__main__':
    main()
