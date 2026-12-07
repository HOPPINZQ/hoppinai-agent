#!/usr/bin/env python3
"""把图像模型生成的图片放进绘本：按 JSON 清单摆放手绘布景与抠出的道具。

    uv run --with pillow python painted.py books/<book>/art/painted.json site/<book>

用清单里的手绘图层替换布景（bake_sets.py）的 SVG 草图。对清单里的每个布景，各图层写到
SITE/img/sets/<set>/<layer>.webp，并附一张模糊的 <layer>-soft.webp 供特写，同时替换 sets.js 里该布景的条目。
整幅图片会缩放到 1600x900 的画框，并用镜像、模糊的边缘（`pad`）向外扩，这样晃动或推拉的镜头不会看到图外；
`cut` 图层是一张透明图片，裁到不透明部分，按左 x、底 y 与宽度摆放，好让角色站在它后面。图层的 `k` 是草图里
的视差系数（省略时为 1，即纸偶所在平面）。补边默认镜像图片边缘；图层写 "edge": "stretch" 时改为重复最外层
像素（用于边缘附近的东西，比如邮筒，否则会出现两次）。招牌与板子上的字（模型会留白）由本脚本写到图片上。
每完成一个布景就重写 sets.js，所以某个布景失败时，它之前的布景已完成，其余保留旧文件与旧条目。道具写到
SITE/img/props/<name>.webp。先运行 bake_sets.py（它会重写 sets.js）；任何改动之后重跑本脚本。清单里的路径
相对于清单文件。

    {
      "frame": [1600, 900], "pad": [60, 34],                       （可选，以上为默认值）
      "fonts": {"sign": "/System/Library/Fonts/STHeiti Medium.ttc"},   （一个路径，或 {"path": ..., "index": 0}；可选）
      "sets": {
        "street": [
          {"name": "bg", "file": "bg-street.png",
           "words": [{"x": 584, "y": 449, "size": 60, "text": "营业中", "colour": "#f6d68a", "font": "sign"}]},
          {"name": "cart", "file": "cart.png", "cut": {"x": 1010, "bottom": 800, "width": 470}},
          {"name": "wall", "file": "wall.png", "box": [0, 0, 1600, 900], "k": 0.85}     （世界像素里的框：x, y, w, h）
        ]},
      "props": {"bun": "p-bun.png"}                                  （最长边 800 px）
    }

既没有 `cut` 也没有 `box` 的图层是整幅画面。"stage": true 让纸偶默认站在该图层前方（paperCam 的 `after`）；
没有这个标记时，它们站在第一个 k 为 1 的图层前方。`font` 指定 `fonts` 里的一个条目，或直接是一个路径；都没有时
用找到的第一个支持中日韩文字的系统字体（macOS 的 Hiragino/PingFang/STHeiti，Windows 的 YaHei，
Linux 的 Noto/WenQuanYi）。
"""
import json, pathlib, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SYSTEM_FONTS = [('/System/Library/Fonts/STHeiti Medium.ttc', 0), ('/System/Library/Fonts/PingFang.ttc', 0),
                ('/System/Library/Fonts/Hiragino Sans GB.ttc', 0), ('C:/Windows/Fonts/msyh.ttc', 0),
                ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 0), ('/usr/share/fonts/truetype/wqy/wqy-microhei.ttc', 0),
                ('/System/Library/Fonts/Helvetica.ttc', 0), ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 0)]


def load_font(spec, size, base):
    path, idx = (spec['path'], spec.get('index', 0)) if isinstance(spec, dict) else (spec, 0)
    p = pathlib.Path(path).expanduser()
    p = p if p.is_absolute() else base / p
    return ImageFont.truetype(str(p), size, index=idx)


def default_font(size):
    for path, idx in SYSTEM_FONTS:
        if pathlib.Path(path).exists():
            said(f'没有指定 "font" 的文字：使用 {path}')
            return ImageFont.truetype(path, size, index=idx)
    said('没有指定 "font" 的文字：找不到系统字体，只能用 PIL 的小号默认字体（仅拉丁字母）：请在清单里给一个 "fonts" 条目')
    return ImageFont.load_default()


def said(msg, _seen=set()):   # once a run
    if msg not in _seen: _seen.add(msg); print(msg)


def missing_glyphs(font, text):
    """The letters of text the font draws as its empty box (.notdef): a Chinese sign in Helvetica comes out as boxes."""
    box = lambda c: (lambda m: (m.size, bytes(m)))(font.getmask(c))
    tofu = box('\U0010fffd')   # a private-use letter no font has
    return sorted({c for c in text if not c.isspace() and box(c) == tofu})


def words(im, items, ox, oy, fonts, base):
    d = ImageDraw.Draw(im)
    for w in items:
        f = w.get('font')
        spec = fonts.get(f, f) if f else None
        font = load_font(spec, w['size'], base) if spec else default_font(w['size'])
        if miss := missing_glyphs(font, w['text']):
            said(f"警告 {w['text']!r}：它的字体（{spec or '默认字体'}）没有 {''.join(miss)!r}，会画成方框：请给它一个"
                 "含这些字的字体（清单里的 \"fonts\"，例如中文用 Noto CJK 字体）")
        d.text((w['x'] - ox, w['y'] - oy), w['text'], fill=w.get('colour', '#ffffff'), font=font, anchor='mm')


def padded(im, pad, edge='mirror'):
    px, py = pad; W, H = im.size
    if edge == 'stretch':   # the outermost pixels repeated outwards (columns, then rows), softened
        out = Image.new('RGBA', (W + 2 * px, H + 2 * py)); out.paste(im, (px, py))
        out.paste(im.crop((0, 0, 1, H)).resize((px, H)), (0, py)); out.paste(im.crop((W - 1, 0, W, H)).resize((px, H)), (W + px, py))
        out.paste(out.crop((0, py, W + 2 * px, py + 1)).resize((W + 2 * px, py)), (0, 0))
        out.paste(out.crop((0, py + H - 1, W + 2 * px, py + H)).resize((W + 2 * px, py)), (0, py + H))
        out = out.filter(ImageFilter.GaussianBlur(12)); out.paste(im, (px, py)); return out
    out = Image.new('RGBA', (W + 2 * px, H + 2 * py))
    out.paste(im.transpose(Image.FLIP_LEFT_RIGHT).transpose(Image.FLIP_TOP_BOTTOM).resize((W + 2 * px, H + 2 * py)).filter(ImageFilter.GaussianBlur(12)))
    for dx, dy, flip, box in [(-px, 0, Image.FLIP_LEFT_RIGHT, (0, 0, px, H)), (W, 0, Image.FLIP_LEFT_RIGHT, (W - px, 0, W, H)),
                              (0, -py, Image.FLIP_TOP_BOTTOM, (0, 0, W, py)), (0, H, Image.FLIP_TOP_BOTTOM, (0, H - py, W, H))]:
        out.paste(im.crop(box).transpose(flip).filter(ImageFilter.GaussianBlur(3)), (dx + px, dy + py))
    out.paste(im, (px, py)); return out


def tight(im):   # crop a cut-out to its opaque part
    return im.crop(im.getchannel('A').point(lambda v: 255 if v > 20 else 0).getbbox())


def main(manifest, site):
    mp = pathlib.Path(manifest).resolve(); base = mp.parent
    m = json.loads(mp.read_text(encoding='utf-8'))
    W, H = m.get('frame', [1600, 900]); pad = m.get('pad', [60, 34]); fonts = m.get('fonts', {})
    sets_js = pathlib.Path(site) / 'img/sets/sets.js'
    sets = json.loads(sets_js.read_text(encoding='utf-8').split('=', 1)[1].strip().rstrip(';')) if sets_js.exists() else {}
    missing = [L['file'] for layers in m.get('sets', {}).values() for L in layers if not (base / L['file']).exists()]
    missing += [src for src in m.get('props', {}).values() if not (base / src).exists()]
    if missing: sys.exit(f'缺少图片（没有改动任何文件）：{missing}')
    for name, layers in m.get('sets', {}).items():
        out = sets_js.parent / name
        entry, made = [], []   # every layer is made before the set's old files go, so a failure leaves the set whole
        for L in layers:
            im = Image.open(base / L['file']).convert('RGBA')
            if 'cut' in L:
                c = L['cut']; im = tight(im); im = im.resize((c['width'], round(im.height * c['width'] / im.width)), Image.LANCZOS)
                b = [c['x'], c['bottom'] - im.height, c['width'], im.height]; words(im, L.get('words', []), b[0], b[1], fonts, base)
            elif 'box' in L:
                b = L['box']; im = im.resize((b[2], b[3]), Image.LANCZOS); words(im, L.get('words', []), b[0], b[1], fonts, base)
            else:
                im = im.resize((W, H), Image.LANCZOS); words(im, L.get('words', []), 0, 0, fonts, base)
                im = padded(im, pad, L.get('edge', 'mirror')); b = [-pad[0], -pad[1], W + 2 * pad[0], H + 2 * pad[1]]
            made.append((L['name'], im))
            entry.append({'name': L['name'], 'k': L.get('k', 1), 'box': b, 'soft': True, **({'stage': True} if L.get('stage') else {})})
            print('布景', name, '图层', L['name'], b)
        out.mkdir(parents=True, exist_ok=True)
        for f in out.glob('*.webp'): f.unlink()
        for n, im in made:
            im.save(out / f'{n}.webp', quality=88, method=6)
            im.filter(ImageFilter.GaussianBlur(6)).save(out / f'{n}-soft.webp', quality=80, method=6)
        sets[name] = entry   # sets.js follows each finished set, so a later failure leaves files and entries in step
        tmp = sets_js.with_suffix('.tmp'); tmp.write_text('window.SETS = ' + json.dumps(sets) + ';\n', encoding='utf-8'); tmp.replace(sets_js)
    props = pathlib.Path(site) / 'img/props'; props.mkdir(parents=True, exist_ok=True)
    for name, src in m.get('props', {}).items():
        im = tight(Image.open(base / src).convert('RGBA')); im.thumbnail((800, 800), Image.LANCZOS)
        im.save(props / f'{name}.webp', quality=88, method=6); print('道具', name, im.size)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print(__doc__); sys.exit(0 if sys.argv[1:] in (['-h'], ['--help']) else 2)
    main(*sys.argv[1:3])
