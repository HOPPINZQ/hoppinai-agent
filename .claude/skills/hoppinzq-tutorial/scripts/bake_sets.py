#!/usr/bin/env python3
"""把绘本的 SVG 布景草图烘焙成 WebP 图层（外加一张模糊的 -soft 副本，供浅景深使用）。

    uv run --with playwright --with pillow python bake_sets.py books/<book>/art/sets.js site/<book> [SET ...] [--ref DIR]

SETS.JS（模板：assets/templates/picture-book/sets.js）定义 window.SETS = {setName: () => [layer, ...]} 与
window.SET_DEFS（含纸张滤镜的 SVG <defs> 字符串）。一个图层是 {name, k, box: [x, y, w, h]（世界像素）,
scale, svg, soft?, stage?}：k 是视差系数（1 = 纸偶所在平面），scale 是每世界像素对应的位图像素数，soft:
false 跳过模糊副本，stage: true 使它成为纸偶站在其前方的图层（paperCam 默认的 `after`）。写出
SITE/img/sets/<set>/<layer>.webp、<layer>-soft.webp 以及 paper.js 读取的摆放清单
SITE/img/sets/sets.js。清单会保留它已经列出的每个布景：不给 SET 名字时只烘焙尚未列入的布景（已列入的
可能后来被手绘覆盖过），给了 SET 名字则这些布景重新烘焙。--ref DIR 还会把每个已烘焙布景的各图层合成一张
1600x900 的图片，写成 DIR/ref-<set>.png。

草图本身就是一种成品外观（免费），也是图像模型重绘时的构图参考（把 --ref 图片交给 paint.py，再用
painted.py 把结果放进来）。需要 Playwright 的 Chromium。
"""
import asyncio, base64, io, json, pathlib, sys
from PIL import Image
from playwright.async_api import async_playwright
from browsers import exe

JS = """async ([name, i, soft]) => {
  const L = SETS[name]()[i], [x, y, w, h] = L.box, s = L.scale || 1;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${w * s}" height="${h * s}" viewBox="${x} ${y} ${w} ${h}">${window.SET_DEFS || ''}${L.svg}</svg>`;
  const img = new Image(); img.src = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }));
  await img.decode();
  const c = document.createElement('canvas'); c.width = w * s; c.height = h * s;
  const g = c.getContext('2d'); if (soft) g.filter = `blur(${5 * s}px)`; g.drawImage(img, 0, 0);
  return c.toDataURL('image/png');
}"""


async def main(sets_js, site, only, ref):
    out = pathlib.Path(site) / 'img/sets'; old = out / 'sets.js'
    man = json.loads(old.read_text(encoding='utf-8').split('=', 1)[1].rstrip().rstrip(';')) if old.exists() else {}
    async with async_playwright() as p:
        b = await p.chromium.launch(**exe()); pg = await b.new_page()
        await pg.add_script_tag(path=str(pathlib.Path(sets_js).resolve()))
        known = await pg.evaluate('Object.keys(SETS)')
        if set(only) - set(known): sys.exit(f'{sets_js} 里没有：{sorted(set(only) - set(known))}')
        names = only or [n for n in known if n not in man]
        if not names: print('所有布景都已在清单里：要重新烘焙的请点名')
        for n in names:
            frame = Image.new('RGBA', (1600, 900))
            layers = await pg.evaluate(f'SETS[{json.dumps(n)}]().map(l => ({{name: l.name, k: l.k, box: l.box, soft: l.soft !== false, ...(l.stage ? {{stage: true}} : {{}})}}))')
            (out / n).mkdir(parents=True, exist_ok=True)
            for i, L in enumerate(layers):
                for soft in ([False, True] if L['soft'] else [False]):
                    png = await pg.evaluate(JS, [n, i, soft])
                    f = out / n / (L['name'] + ('-soft' if soft else '') + '.webp')
                    im = Image.open(io.BytesIO(base64.b64decode(png.split(',')[1]))); im.save(f, quality=86, method=6)
                    print(f.relative_to(out), f.stat().st_size // 1024, 'KB')
                    if not soft:
                        x, y, w, h = map(round, L['box']); lay = im.convert('RGBA').resize((w, h)); frame.paste(lay, (x, y), lay)
            man[n] = layers
            if ref:
                pathlib.Path(ref).mkdir(parents=True, exist_ok=True); frame.convert('RGB').save(pathlib.Path(ref) / f'ref-{n}.png')
        old.write_text('window.SETS = ' + json.dumps(man) + ';\n', encoding='utf-8')
        await b.close()


if __name__ == '__main__':
    args, ref = sys.argv[1:], None
    if '--ref' in args:
        k = args.index('--ref'); ref = args[k + 1]; del args[k:k + 2]
    if len(args) < 2:
        print(__doc__); sys.exit(0 if args in (['-h'], ['--help']) else 2)
    asyncio.run(main(args[0], args[1], args[2:], ref))
