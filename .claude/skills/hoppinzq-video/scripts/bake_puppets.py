#!/usr/bin/env python3
"""把绘本用到的每个纸片（纸偶与道具，每一章的每个场景）烘焙成位图。

    python3 SKILL/scripts/serve.py 8765 site &
    uv run --with playwright --with pillow python bake_puppets.py site/<book> [--url http://localhost:8765/<book>/] [--clean]

否则页面会在启动时对每个纸片跑一遍纸张滤镜。本脚本用 ?bake 打开书的每个 chNN（忽略已有的位图），跳到它的
最后一拍（这会构建它之前的每个场景，从而每个纸片只被请求一次），并把每个纸片存成
SITE/img/puppets/<hash>.webp，列在 paper.js 读取的 baked.js（window.BAKED）里。改过纸偶或道具的画法、或
加了一章之后运行它。纸片靠它的画与包围盒来识别，而文字或被旋转纸片的包围盒在不同浏览器里不一样，所以页面
会在 Chromium 与 Firefox 里各打开一次，两套结果都保留。已经烘焙过的纸片不会重新编码，本次没有产出的文件
也会保留（可能是别的章节或更早一次运行做的）；--clean（在改了纸张滤镜本身之后用）会重新编码每个纸片，
然后删掉没有章节再需要的文件。--url 默认是 http://localhost:8765/ 下的这本书。页面出错会打印出来并以
退出码 1 结束：抛出错误之后的场景一个纸片都没请求，页面会在运行时现场烘焙它们。
"""
import argparse, base64, io, json, pathlib, sys
from PIL import Image
from playwright.sync_api import sync_playwright
from browsers import answers, exe, firefox

READY = """async () => {
  let n = -1; while (bakedJobs.size !== n) { n = bakedJobs.size; await Promise.all([...bakedJobs.values()]); await new Promise(r => setTimeout(r, 300)); }
  const out = [];
  for (const [key, url] of bakedReady) { const blob = await (await fetch(url)).blob();
    out.push([keyHash(key), await new Promise(r => { const f = new FileReader(); f.onload = () => r(f.result); f.readAsDataURL(blob); })]); }
  return out; }"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('site', help='书的目录（site/<书>）')
    ap.add_argument('--url', help='书在本地服务器上的地址（默认 http://localhost:8765/<书>/）')
    ap.add_argument('--clean', action='store_true', help='重新编码每个纸片，并删掉没有章节再需要的文件')
    a = ap.parse_args()
    site = pathlib.Path(a.site); out = site / 'img/puppets'
    url = (a.url or f'http://localhost:8765/{site.resolve().name}/').rstrip('/') + '/'
    got, clean, errs = {}, a.clean, []
    chs = sorted(d.name for d in site.glob('ch[0-9][0-9]'))
    if not chs: sys.exit(f'{site}：没有 chNN 目录：请给出 site/ 下的书本目录')
    for ch in chs: answers(f'{url}{ch}/')
    with sync_playwright() as p:
        for kind in (p.chromium, p.firefox):
            try:
                b = kind.launch(**exe()) if kind is p.chromium else kind.launch(**firefox())
            except Exception as e:   # Playwright's Firefox may not run on this system: the Chromium pieces still stand
                if kind is p.chromium: raise
                print(f'{kind.name} 没有启动，Firefox 的少量纸片将由页面在运行时烘焙：', str(e).splitlines()[0])
                if clean: print('--clean 已关闭：之前烘焙的 Firefox 纸片会保留'); clean = False
                continue
            pg = b.new_page(viewport={'width': 1600, 'height': 900})
            pg.on('pageerror', lambda e, k=kind.name: errs.append(f'{k} {pg.url}: {e}'))
            for ch in chs:
                pg.goto(f'{url}{ch}/?bake', timeout=600000)
                last = pg.evaluate('BEATS.length - 1')
                pg.goto(f'{url}{ch}/?bake&beat={last}&t=0.1', timeout=600000)
                got.update(pg.evaluate(READY))
                print(kind.name, ch, '第', last, '拍，累计', len(got), '个纸片', flush=True)
            b.close()
    out.mkdir(parents=True, exist_ok=True)
    man_path = out / 'baked.js'
    man = {}
    if man_path.exists() and not clean:
        man = {h: f for h, f in json.loads(man_path.read_text(encoding='utf-8').split('=', 1)[1].rstrip().rstrip(';')).items() if (out / f).exists()}
    new = 0
    for h, data in got.items():
        f = out / f'{h}.webp'
        if h in man and not clean: continue   # the same key is the same drawing: re-encoding only adds noise
        Image.open(io.BytesIO(base64.b64decode(data.split(',')[1]))).save(f, quality=88, method=6)
        man[h] = f.name; new += 1
    man_path.write_text('window.BAKED = ' + json.dumps(man) + ';\n', encoding='utf-8')
    if clean:   # only now, so the site never lists a file that is gone
        for f in out.glob('*.webp'):
            if f.name not in man.values(): f.unlink()
    print(len(got), '个纸片被请求，', new, '个已编码，', len(man), '个已列入，', sum((out / f).stat().st_size for f in man.values()) // 1024, 'KB')
    if errs:   # a scene that threw asked for no pieces after it: those are missing here, and baked live by the page
        print('页面错误（出错场景之后的纸片没有烘焙）：', *errs[:10], sep='\n  ')
        sys.exit(1)


if __name__ == '__main__':
    main()
