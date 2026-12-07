#!/usr/bin/env python3
"""check_clay.py：检查一章的黏土图片（claykit.py 的 WebP 与它们的清单 window.CLAY）是否加载、解码并符合记录。

    uv run --with playwright python3 check_clay.py http://localhost:8765/<book>/ch01/ [--browser chromium|firefox|webkit]
    uv run --with playwright python3 check_clay.py --selftest     # 一本编造的书：一张坏图、一张缺图、一张尺寸不对的图

打开页面（由 serve.py 提供）并在以下情况失败，逐项点名：
  - 页面请求的文件缺失（HTTP 400 及以上）或请求失败，或页面抛出错误；
  - 清单中的某张图片无法加载或解码，或像素与条目不符：条带宽度不是 n 个等宽帧，或某一帧的形状不是条目的
    w × h（任何密度下都不行：--scale 200 是页面尺寸的两倍）；
  - 在任意 beat 的开始、中间与结束（整段长度：预卷与停留）画到舞台上的图片无法解码，或条带显示了 n 之外的帧；
  - 某 beat 在跳到中间（?beat=N&t=S）与以每秒 60 步播放到中间时，可见的黏土图片不同（每张图的位置、每条
    条带显示的帧）。
它不评价外观或运动：那由书自己的检查来量（site/physics-clay/make/check_ch09.py）。
有任何问题都以 1 退出。从其他脚本调用：watch(pg, sink) 之后 problems = await check_clay.assets(pg)。
"""
import argparse, asyncio, functools, http.server, json, math, pathlib, sys, tempfile, threading
from browsers import answers, exe, firefox, missing

# 清单中的每张图片，按页面的方式加载并解码：{name: [url, 原始宽, 原始高] 或 [url, 错误]}
LOAD = r"""async () => {
  const base = CLAY.base || new URL('../img/clay/', location.href).href, out = {};
  await Promise.all(Object.keys(CLAY.img).map(async name => {
    const im = new Image(), url = base + name + '.webp';
    im.src = url;
    try { await Promise.race([im.decode(), new Promise((_, no) => setTimeout(() => no(new Error('timed out')), 15000))]);
      out[name] = [url, im.naturalWidth, im.naturalHeight]; }
    catch (e) { out[name] = [url, String(e.message || e)]; }
  }));
  return out;
}"""
# 某一时刻舞台上的图片：每个 <image> 的 [href, x, y, w, h]（条带：它们的窗口），以及每条条带的帧
STAGE = r"""([i, t, stepped]) => {
  seek(i, false);
  if (stepped) for (let u = 0; u < t; u += 1 / 60) evalTo(u);
  P.t = t; evalTo(t);
  const st = document.getElementById('stage').getBoundingClientRect(), k = SW / st.width, out = [], bad = [];
  for (const e of scene.querySelectorAll('image')) {
    const href = new URL(e.getAttribute('href'), document.baseURI).href, v = e.parentNode;
    let hidden = false;   // 没人看得见的图片（自身或上层 group 的 opacity 为 0）可以停在任何帧：只检查它是否能解码
    for (let n = e; n && n !== scene.ownerSVGElement; n = n.parentNode) { const cs = getComputedStyle(n); if (+cs.opacity === 0 || cs.display === 'none') hidden = true; }
    if (hidden) { out.push([href, 'hidden']); continue; }
    const r = (v.tagName === 'svg' ? v : e).getBoundingClientRect();
    out.push([href, ...[r.left - st.left, r.top - st.top, r.width, r.height].map(x => Math.round(x * k * 10) / 10)]);
    if (v.tagName === 'svg') {
      const name = href.replace(/.*\/|\.webp$/g, ''), m = CLAY.img[name], f = parseFloat(v.getAttribute('viewBox')) / (m ? m.w : 1);
      out.push(['frame', name, f]);
      if (m && (Math.abs(f - Math.round(f)) > 1e-6 || f < 0 || f >= m.n)) bad.push(`${name} 显示第 ${f} 帧，共 ${m.n} 帧`);
    }
  }
  return [out, bad];
}"""


def watch(pg, sink):
    """把缺失文件、失败请求与页面错误报告给 sink（在 goto 之前调用）。"""
    missing(pg, sink)
    # 跳转会取消上一次音频请求（WebKit 把它记为 'other'）；被中止的图片仍算失败。
    audio = lambda r: r.resource_type == 'media' or r.url.split('?')[0].endswith(('.mp3', '.m4a', '.ogg', '.wav'))
    pg.on('requestfailed', lambda r: None if audio(r) and r.failure in ('net::ERR_ABORTED', 'NS_BINDING_ABORTED', 'cancelled')
          else sink(f'请求失败（{r.failure}，{r.resource_type}）：{r.url}'))
    pg.on('pageerror', lambda e: sink(f'页面错误：{e}'))


async def assets(pg):
    """清单中图片的问题：每一张无法加载或解码，或与条目不符的图片。"""
    if not await pg.evaluate("typeof CLAY === 'object' && !!CLAY.img"):
        return ['没有带 img 的 window.CLAY：页面在此检查之前没有加载黏土清单（../img/clay/clay.js）']
    man, got, out = await pg.evaluate('CLAY.img'), await pg.evaluate(LOAD), []
    if not man: return ['黏土清单里没有图片']
    for name, m in man.items():
        if any(not isinstance(m.get(k), (int, float)) or not math.isfinite(m[k]) for k in ('w', 'h', 'x', 'y')) or min(m.get('w', 0), m.get('h', 0)) <= 0 or not isinstance(m.get('n', 1), int) or m.get('n', 1) < 1:
            out.append(f'{name}: 清单中的矩形或帧数无效：{m}'); continue
        url, *r = got[name]
        if len(r) == 1:
            out.append(f'{name}: {url} 未能加载或解码（{r[0]}）'); continue
        w, h = r; n = m.get('n', 1)
        # Blender 对每一边各自取整（1000x101 在 50% 下是 500x50），所以要在某个密度下两边都相差不超过 1 px
        lo, hi = max((w / n - 1) / m['w'], (h - 1) / m['h']), min((w / n + 1) / m['w'], (h + 1) / m['h'])
        if w % n or lo > hi:
            out.append(f'{name}: {url} 为 {w}x{h} px，在任何单一密度下都不是 {m["w"]}x{m["h"]} 的 {n} 帧')
    return out


async def stage(pg):
    """beat 画出的内容的问题：无法解码的图片、超出范围的条带帧、跳转与播放到同一时刻却不相同。
    返回 (问题列表, 检查过的时刻数)。"""
    if await pg.evaluate("typeof BEATS === 'undefined'"):
        return ['没有 BEATS：这不是 beat 章节，所以只检查了清单'], 0
    try: await pg.wait_for_function('P.gen > 0', timeout=30000)   # 启动已开始一个 beat（黏土页面在图片解码后才启动）
    except Exception: return ['页面在 30 秒内没有启动（没有 beat 开始）：clayBoot 或 clayReady 是否被拒绝？'], 0
    # 每个 beat 在屏幕上的整段长度，按引擎实际运行：预卷、旁白、越过它的补间与停留
    beats = await pg.evaluate("BEATS.map((b, i) => { seek(i, false); return [b.id, P.end]; })")
    out, urls, moments = [], set(), 0
    for i, (bid, dur) in enumerate(beats):
        for t in (0.3, dur / 2, max(0.3, dur - 0.2)):
            (pics, bad), moments = await pg.evaluate(STAGE, [i, t, False]), moments + 1
            out += [f'{bid} at {t:.1f} s: {b}' for b in bad]
            urls |= {p[0] for p in pics if p[0] != 'frame'}
            if t == dur / 2 and pics != (await pg.evaluate(STAGE, [i, t, True]))[0]:
                out.append(f'{bid} 在 {t:.1f} 秒：跳转与播放到同一时刻的黏土图片不同（姿势或位置读取了播放状态，而不是从 t 推出）')
    bad = await pg.evaluate("""async urls => (await Promise.all(urls.map(async u => { const im = new Image(); im.src = u;
      try { await im.decode(); return null; } catch { return u; } }))).filter(Boolean)""", sorted(urls))
    return out + [f'舞台画出的 {u} 未能解码' for u in bad], moments


async def check(url, browser):
    answers(url)
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        b = await (p.chromium.launch(**exe()) if browser == 'chromium' else p.firefox.launch(**firefox()) if browser == 'firefox' else p.webkit.launch())
        pg = await b.new_page(viewport={'width': 1600, 'height': 960})
        errs = []
        watch(pg, errs.append)
        await pg.goto(url); await pg.wait_for_load_state('load')
        found = await assets(pg)
        if found: st, moments = [], 0
        else: st, moments = await stage(pg)
        await b.close()
    problems = errs + found + st
    for x in problems: print('  ' + x)
    print(f'check_clay（{browser}）：{url}：{len(problems)} 个问题；检查了清单图片与 {moments} 个 beat 时刻')
    return not problems


def selftest():
    """一本有六张图片的书：好的、两帧都好的条带、两侧取整不一致的宽扁裁切、一张无法解码、一张缺失、一张
    条目写了别的尺寸。检查必须且只能点名后三张。"""
    from playwright.async_api import async_playwright
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp); (root / 'b/img/clay').mkdir(parents=True); (root / 'b/ch01').mkdir()
        man = {'img': {'good': {'w': 20, 'h': 10, 'x': 0, 'y': 0}, 'pair': {'w': 10, 'h': 10, 'x': 0, 'y': 0, 'n': 2},
                       'bad': {'w': 20, 'h': 10, 'x': 0, 'y': 0}, 'gone': {'w': 20, 'h': 10, 'x': 0, 'y': 0},
                       'wrong': {'w': 40, 'h': 10, 'x': 0, 'y': 0},
                       'flat': {'w': 1000, 'h': 101, 'x': 0, 'y': 0}}}
        (root / 'b/img/clay/clay.js').write_text('window.CLAY = ' + json.dumps(man) + ";\nif (document.currentScript) CLAY.base = document.currentScript.src.replace(/[^/]*$/, '');\n", encoding='utf-8')
        (root / 'b/ch01/index.html').write_text('<!doctype html><meta charset="utf-8"><script src="../img/clay/clay.js"></script>', encoding='utf-8')
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a): pass
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=tmp))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f'http://127.0.0.1:{srv.server_address[1]}/b/ch01/'

        async def run():
            async with async_playwright() as p:
                b = await p.chromium.launch(**exe()); pg = await b.new_page()
                import base64
                async def webp(w, h):
                    u = await pg.evaluate("""([w, h]) => { const c = document.createElement('canvas'); c.width = w; c.height = h;
                      const g = c.getContext('2d'); g.fillStyle = '#c96'; g.fillRect(0, 0, w, h); return c.toDataURL('image/webp'); }""", [w, h])
                    data = base64.b64decode(u.split(',', 1)[1])
                    assert data[:4] == b'RIFF', 'this Chromium made no WebP for the fixture'
                    return data
                data = await webp(20, 10)
                for n in ('good', 'pair', 'wrong'): (root / f'b/img/clay/{n}.webp').write_bytes(data)
                (root / 'b/img/clay/flat.webp').write_bytes(await webp(500, 50))   # 1000x101 在 50% 下：每边各自向下取整
                (root / 'b/img/clay/bad.webp').write_bytes(b'RIFF\x10\x00\x00\x00WEBPnot a picture')
                errs = []
                watch(pg, errs.append)
                await pg.goto(url)
                found = await assets(pg)
                blocked = await b.new_page()
                failed = []
                watch(blocked, failed.append)
                await blocked.route('**/*.webp', lambda route: route.abort())
                await blocked.goto(url)
                absent = await assets(blocked)
                assert {x.split(':')[0] for x in absent} == set(man['img']), absent
                assert any('请求失败' in e for e in failed), failed
                await b.close()
                return errs, found
        errs, found = asyncio.run(run())
        srv.shutdown()
    named = {x.split(':')[0] for x in found}
    assert named == {'bad', 'gone', 'wrong'}, found
    assert any('gone.webp' in e and '404' in e for e in errs), errs
    print('check_clay 自检通过：缺失/无法解码/尺寸不符都被点名；好图、条带与取整裁切通过；中止全部图片请求会让每个资产都失败')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('url', nargs='?')
    ap.add_argument('--browser', default='chromium', choices=['chromium', 'firefox', 'webkit'])
    ap.add_argument('--selftest', action='store_true')
    a = ap.parse_args()
    if a.selftest: selftest()
    elif not a.url: ap.error('请给出章节 URL，或使用 --selftest')
    else: sys.exit(0 if asyncio.run(check(a.url, a.browser)) else 1)
