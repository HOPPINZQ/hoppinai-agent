#!/usr/bin/env python3
"""片子嵌入的浏览器 e2e：真的建立桥握手、真的解锁声音。

    # 桥握手（父页还没做好时的退化自测页；自己起一个同源服务器）
    uv run --python 3.11 --with playwright python assets/film_e2e.py \
        --workdir D:/tmp/tutlab/agent-02-tooluse-tutorial --slug agent-02-tooluse --chapter ch01

    # 父页（hoppinzq-read app）已经做好时：打开它，点 FilmEmbed 的播放
    uv run --python 3.11 --with playwright python assets/film_e2e.py --app-url http://127.0.0.1:3000 --chapter ch01

    # tutorial.py embed 的浏览器兜底：读 ?lengths 的权威 BEATS 与 SND.len
    uv run --python 3.11 --with playwright python assets/film_e2e.py \
        lengths --url http://127.0.0.1:PORT/agent-02-tooluse/ch01/index.html --out /tmp/beats.json

断言（e2e）：
  1. 收到 ready，beats 非空，durations 是数组；
  2. 点播放后 state.playing === true，且 afail === false、ctx === 'running'（声音真的解锁了）；
  3. seek 到某个 beat 后 state.id 命中该幕；
  4. pause 后 state.playing === false。

声音检查故意不使用 Chromium 的 --autoplay-policy=no-user-gesture-required：那会让
“声音解锁”变成假绿。桥派发合成 click，引擎的 soundUnlock 不检查 isTrusted；如果浏览器的
策略仍然拒绝，本脚本会失败并打印 ctx / afail / 控制台，而不是静默通过。

必须在同源下跑：桥的 post() 与 message 监听都锁 location.origin，跨源托管会让桥双向失效。
本脚本的退化自测页与 iframe 由同一个 app/public 服务器提供；--app-url 也请用 dev 3000 或
preview 4173 的同源地址。静默章（audio 目录里没有旁白 MP3）不要求 ctx==='running'；
ctx==='none' 不是异常，只有 afail 才说明声音失败。
"""
import argparse
import asyncio
import functools
import json
import os
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.async_api import async_playwright

HOST_SENTINEL = '/__film_e2e_host__.html'

# Installed before the app's own scripts when --app-url is used: FilmEmbed may create its iframe
# at any moment, and ready must not race the listener.
APP_LISTENER = """() => {
  window.__msgs = []; window.__lastState = null; window.__pageErrors = [];
  addEventListener('message', e => {
    if (e.origin !== location.origin) return;
    const d = e.data;
    if (!d || d.source !== 'tutorial-film') return;
    window.__msgs.push(d);
    if (d.evt === 'state') window.__lastState = d;
  });
  addEventListener('error', e => window.__pageErrors.push(String(e.message || e)));
  window.__tutSend = (cmd, extra) => {
    const f = document.querySelector('iframe');
    if (!f || !f.contentWindow) throw new Error('no iframe');
    f.contentWindow.postMessage(Object.assign({source: 'tutorial-host', cmd}, extra || {}), location.origin);
  };
}"""


def launch_opts():
    """CHROME 指定已安装的 Edge/Chrome；不加自动播放豁免，声音必须自己解锁。"""
    opts = {'args': ['--no-sandbox', '--disable-dev-shm-usage']}
    path = os.environ.get('CHROME')
    if path:
        opts['executable_path'] = path
    return opts


def host_html(slug, chapter):
    return f"""<!doctype html>
<html lang="zh"><meta charset="utf-8">
<link rel="icon" href="data:,">
<title>film e2e host</title>
<style>
  body {{ font: 16px/1.5 system-ui, sans-serif; margin: 24px; background:#26221b; color:#f2ead8; }}
  #play {{ font: 600 18px system-ui; padding: 12px 26px; border-radius: 99px; border:0; cursor:pointer; }}
  #film {{ display:block; width: min(960px, 100%); height: 540px; margin-top: 18px; border:0; background:#111; }}
  pre {{ max-height: 180px; overflow:auto; background:#111; padding:10px; }}
</style>
<button id="play">播放</button>
<pre id="log"></pre>
<script>
  window.__msgs = [];
  window.__lastState = null;
  window.__pageErrors = [];
  addEventListener('message', e => {{
    if (e.origin !== location.origin) return;
    const d = e.data;
    if (!d || d.source !== 'tutorial-film') return;
    window.__msgs.push(d);
    if (d.evt === 'state') window.__lastState = d;
    document.getElementById('log').textContent = JSON.stringify(window.__msgs.slice(-2), null, 1);
  }});
  addEventListener('error', e => window.__pageErrors.push(String(e.message || e)));
  function send(cmd, extra) {{
    const f = document.getElementById('film');
    if (!f || !f.contentWindow) throw new Error('no iframe');
    f.contentWindow.postMessage(Object.assign({{ source: 'tutorial-host', cmd }}, extra || {{}}), location.origin);
  }}
  window.__send = send;
  window.__tutSend = send;
  const f = document.createElement('iframe');
  f.id = 'film';
  f.allow = 'autoplay; fullscreen';
  f.src = '/films/{slug}/{chapter}/index.html';
  document.getElementById('play').onclick = () => send('play');
  document.body.append(f);
</script>
</html>
"""


class Host(SimpleHTTPRequestHandler):
    def __init__(self, *a, slug='', chapter='', **k):
        self._slug = slug
        self._chapter = chapter
        super().__init__(*a, **k)

    def do_GET(self):
        if self.path.split('?', 1)[0] == '/favicon.ico':
            self.send_response(204)
            self.end_headers()
            return
        if self.path.split('?', 1)[0] == HOST_SENTINEL:
            body = host_html(self._slug, self._chapter).encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def log_message(self, *a):
        pass


def start_host(root, slug, chapter):
    handler = functools.partial(Host, directory=str(root), slug=slug, chapter=chapter)
    srv = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


async def wait_ready(pg, timeout=15):
    await pg.wait_for_function("window.__msgs && window.__msgs.some(m => m.evt === 'ready')",
                               timeout=timeout * 1000)
    return await pg.evaluate("window.__msgs.find(m => m.evt === 'ready')")


async def send_and_wait(pg, send_js, pred_js, timeout=10, label=''):
    n = await pg.evaluate("window.__msgs.length")
    await pg.evaluate(send_js)
    await pg.wait_for_function(
        f"window.__msgs.length > {n} && ({pred_js})", timeout=timeout * 1000)
    return await pg.evaluate("window.__lastState")


async def diagnostics(pg):
    return await pg.evaluate("""({
      last: window.__lastState,
      msgs: (window.__msgs || []).slice(-8),
      errors: window.__pageErrors || [],
      audio: (() => { try { return { state: SND.ctx && SND.ctx.state, afail: P.afail,
                                   playing: P.playing, i: P.i, t: P.t }; } catch (e) { return { error: String(e) }; } })()
    })""")


async def e2e(a):
    wd = Path(a.workdir).expanduser().resolve()
    slug = a.slug or (wd / 'tutorial.json').is_file() and json.loads(
        (wd / 'tutorial.json').read_text(encoding='utf-8')).get('id')
    if not slug:
        raise SystemExit('--slug 缺失，且 tutorial.json 里没有 id')
    root = wd / 'app' / 'public'
    chapter = a.chapter or 'ch01'
    # A chapter with no narration MP3 is silent by design. For it, ctx==='none' is not a
    # failure; only a chapter that really has audio must reach ctx==='running'.
    audio_dir = root / 'films' / slug / chapter / 'audio'
    has_audio = audio_dir.is_dir() and any(audio_dir.glob('*/*.mp3'))
    srv = None
    if a.app_url:
        url = a.app_url.rstrip('/') + '/'
    else:
        if not (root / 'films' / slug / chapter / 'index.html').is_file():
            raise SystemExit(f'找不到 {root / "films" / slug / chapter / "index.html"}：先跑 tutorial.py embed')
        # The server root is app/public, so the film is at /films/<slug>/<chapter>/.
        srv, port = start_host(root, slug, chapter)
        url = f'http://127.0.0.1:{port}{HOST_SENTINEL}'
    say = print
    ok = True

    async with async_playwright() as p:
        browser = await p.chromium.launch(**launch_opts())
        pg = await browser.new_page(viewport={'width': 1180, 'height': 900})
        pg.set_default_timeout(20000)
        console = []
        pg.on('console', lambda m: m.type in ('error', 'warning') and console.append(f'{m.type}: {m.text}'))
        pg.on('pageerror', lambda e: console.append(f'pageerror: {e}'))
        try:
            if a.app_url:
                # The app's FilmEmbed is still being written by another branch. The listener is
                # installed before any app script so an early ready cannot be missed; then click
                # the first plausible play control (the iframe may be created on that click).
                await pg.add_init_script(APP_LISTENER)
                await pg.goto(url)
                # FilmEmbed is lazy by design: the iframe does not exist until the poster's
                # play button is clicked. Click first, then wait for the iframe.
                clicked = False
                for sel in ('[data-film-embed] button', '.film-embed button',
                            'button:has-text("播放")', '[aria-label*="播放"]', 'button'):
                    try:
                        loc = pg.locator(sel).first
                        if await loc.is_visible():
                            await loc.click()
                            clicked = True
                            say(f'已点击 FilmEmbed 播放控件：{sel}')
                            break
                    except Exception:
                        pass
                if not clicked:
                    say('WARN: 找不到 FilmEmbed 的播放按钮（父页尚未完成）；等 iframe 出现后直接发 play')
                await pg.wait_for_selector('iframe', timeout=10000)
                ready = await wait_ready(pg)
            else:
                await pg.goto(url)
                ready = await wait_ready(pg)
        except Exception as e:
            say(f'FAIL: 没收到 ready：{e}')
            say(json.dumps(await diagnostics(pg), ensure_ascii=False, indent=2)[:4000])
            ok = False
            await browser.close()
            if srv:
                srv.shutdown()
            return 1

        beats = ready.get('beats') or []
        durations = ready.get('durations')
        say(f"ready: beats={len(beats)} durations={'array' if isinstance(durations, list) else 'MISSING'} "
            f"exact={ready.get('durationsExact')}")
        if not beats:
            say('FAIL: ready.beats 为空')
            ok = False
        if not isinstance(durations, list):
            say('FAIL: ready.durations 不是数组')
            ok = False

        try:
            pred = ("window.__lastState && window.__lastState.playing === true && "
            "window.__lastState.afail === false"
            + (" && window.__lastState.ctx === 'running'" if has_audio else ""))
            st = await send_and_wait(pg, "window.__tutSend('play')", pred,
                                     timeout=a.timeout, label='play')
            say(f"play: playing={st.get('playing')} afail={st.get('afail')} ctx={st.get('ctx')} "
                f"(chapter {'has' if has_audio else 'has no'} audio)")
            # Let a rejected audio.play() surface before declaring sound unlocked.
            await pg.wait_for_timeout(600)
            st = await pg.evaluate("window.__lastState")
            if st.get('afail') is not False:
                say(f"FAIL: 播放后 afail={st.get('afail')}（声音没有解锁）")
                ok = False
            if has_audio and st.get('ctx') != 'running':
                say(f"FAIL: 播放后 AudioContext={st.get('ctx')}（有旁白的片子应为 running）")
                ok = False

            target = a.beat or (beats[min(2, len(beats) - 1)].get('id') if beats else None)
            if target:
                st = await send_and_wait(pg, f"window.__tutSend('seek', {{beat: {json.dumps(target)}, t: 1}})",
                                         f"window.__lastState && window.__lastState.id === {json.dumps(target)}",
                                         timeout=a.timeout, label='seek')
                say(f"chip/seek {target}: state.id={st.get('id')}")
                if st.get('id') != target:
                    say(f'FAIL: seek 后 id={st.get("id")}，应为 {target}')
                    ok = False
            else:
                say('FAIL: 没有可用的 beat id')
                ok = False

            # Exercise pause from a playing state, then assert it.
            await send_and_wait(pg, "window.__tutSend('play')",
                                "window.__lastState && window.__lastState.playing === true",
                                timeout=a.timeout, label='play-again')
            st = await send_and_wait(pg, "window.__tutSend('pause')",
                                     "window.__lastState && window.__lastState.playing === false",
                                     timeout=a.timeout, label='pause')
            say(f"pause: playing={st.get('playing')}")
            if st.get('playing') is not False:
                say('FAIL: pause 后 playing 仍为 true')
                ok = False
        except Exception as e:
            say(f'FAIL: 握手断言失败：{e}')
            say(json.dumps(await diagnostics(pg), ensure_ascii=False, indent=2)[:4000])
            ok = False

        if console:
            say('控制台：')
            for line in console[-20:]:
                say('  ' + line)
        await browser.close()

    if srv:
        srv.shutdown()
    if not ok:
        return 1
    say('film_e2e 全绿：ready / play+afail=false+ctx=running / chip id / pause')
    return 0


async def lengths(a):
    async with async_playwright() as p:
        browser = await p.chromium.launch(**launch_opts())
        pg = await browser.new_page(viewport={'width': 1600, 'height': 960})
        pg.set_default_timeout(30000)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        url = a.url + ('&lengths' if '?' in a.url else '?lengths')
        await pg.goto(url)
        try:
            await pg.wait_for_function(
                "typeof BEATS !== 'undefined' && typeof SND !== 'undefined'", timeout=30000)
            data = await pg.evaluate(
                "({beats: BEATS.map(b => ({id: b.id, title: b.title, pre: b.pre || 0})), "
                "durations: SND.len.slice()})")
        except Exception as e:
            raise SystemExit(f'?lengths 页没有给出 BEATS/SND.len：{e}\n页面错误：{errs[:5]}')
        await browser.close()
    if not data.get('beats'):
        raise SystemExit('?lengths 页的 BEATS 为空')
    if a.out:
        Path(a.out).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f"{len(data['beats'])} 幕 -> {a.out}")
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    if errs:
        print('页面错误：', '; '.join(errs[:5]), file=sys.stderr)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd')
    p = sub.add_parser('lengths', help='读 ?lengths 页的权威 BEATS 与 SND.len')
    p.add_argument('--url', required=True, help='章页 URL（不含 ?lengths）')
    p.add_argument('--out', help='写 JSON 的路径（默认 stdout）')

    p = sub.add_parser('e2e', help='父页/退化自测页上的桥握手')
    p.add_argument('--workdir', required=True)
    p.add_argument('--slug')
    p.add_argument('--chapter', default='ch01')
    p.add_argument('--beat', help='要命中的幕 id（默认第三幕或最后一幕）')
    p.add_argument('--app-url', help='hoppinzq-read app 的地址；不给则使用同源自测页')
    p.add_argument('--timeout', type=float, default=15)
    # `film_e2e.py --workdir ...` without a subcommand keeps working as e2e.
    args = list(argv if argv is not None else sys.argv[1:])
    if args and args[0] not in ('lengths', 'e2e', '-h', '--help'):
        args.insert(0, 'e2e')
    elif not args:
        args = ['e2e']
    a = ap.parse_args(args)
    if a.cmd == 'lengths':
        return asyncio.run(lengths(a))
    return asyncio.run(e2e(a))


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)