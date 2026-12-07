#!/usr/bin/env python3
"""在几种浏览器里检查各章节的页面错误、控制台消息和 beat 长度：评审前的那一轮检查。

    uv run --with playwright python check.py ch03 [ch04 ...] --url http://localhost:8765/<book>/ [--browsers chromium,firefox]

在每个浏览器里都会打开每个 beat（?beat=N），并在它的中点和最后一帧各画一次，这样构建 beat 时的错误和它各帧函数里的错误都会
显现，并各自带上来自哪个 beat。分别打印页面错误、页面请求过而服务器缺少的文件（缺少的文件 (404)：URL，与 shot.py 的写法一致；
两者任一都会让退出码为 1）、控制台错误，以及控制台警告，其中已知无害的会标出：Chromium 的 "GPU stall due to ReadPixels"
（preserveDrawingBuffer，导出需要它）、Firefox 里 three.js 的着色器信息警告，以及 Firefox 的 "downloadable font: download
failed ... status=2152398850"（NS_BINDING_ABORTED：下一个 ?beat= 在字体加载完之前就打开了；字体在下一页会加载，重跑就干净了）。
这些标为无害的会照常打印，但不影响结果；其它状态的字体错误则是真的缺字体或字体坏了。

在那两帧以及每条字幕行的中点，开着字幕，还会检查舞台：被画面边缘切掉的文字（一半在图里、一半在图外：标题太宽放不下、标签被挤出）
以及用 d 做补间动画（被画出来）却没有为"被画出来"准备好的路径（没有 pathLength：在它上面 put(e, { d }) 什么也画不出来，所以要用
path(..., { d: 0 }) 生成）都算错误；字幕下方有文字（标签落进了字幕占用的条带）算警告，因为开着字幕的读者读不到它（提问 beat 上不算，
那里的字幕会移到问题卡上方）。穿边而过的文字（快摇、滑入的标题：下一个 .05 s 内移动超过 2 px）属于路过，不计入；它停在哪里要
在之后的某一帧检查。某个物件上的字是被特写故意裁掉的（说话人背后的海报、单人镜头边缘的屏幕），会在文字或它的组上带 data-cut，
不计入。

加载时还会检查播放器的调色板：--chalk 压在 --board 和 --page 上对比度低于 3 算错误（封面的标题和播放按钮会看不见），并且会点名
除 book.css 之外设置了部分调色板的样式表。

控制台错误也算错误，但标为无害的除外：套件把拼错的名字（表情包、图标、音频、嘴型）或放不下的文字写成一条点名它的控制台错误，
并临时顶上别的东西，页面仍能播放；控制台警告用于提示需要判断的地方（一张图漂到了边缘、致谢压得太低）。

然后从第一个浏览器里，取每个 beat 的配音长度（pre + 它的音频）与真实长度（P.end）对照。一个 beat 跑到它最后一个补间加上停留时间
（0.6 s，或页面 <html data-hold> 的值，从引擎的 HOLD 读取），所以超过 D 的补间或 clockRun 会悄悄把它拉长：超出配音 + HOLD 的部分
会被打印，超过 1 s 时标出（没有带 beat 的 D 的助手：clockRun(f, 0, { tail: true }) 会跑到结尾，永不拉长它）。本应同样长的镜像
beat 也会在这里显示出来。静音 beat（{ dur: s }，没有音频）把它的 dur 当作配音长度并如此标注。
"""
import argparse, asyncio, re, sys
from playwright.async_api import async_playwright
from browsers import LOAD_FAILED, answers, exe, firefox, missing, not_beats

HARMLESS = re.compile(r"GPU stall due to ReadPixels|THREE\.WebGLProgram|WEBGL_debug_renderer_info is deprecated"
                      r"|downloadable font: download failed.*status=2152398850")   # NS_BINDING_ABORTED: a seek cut the load off
HOLD = .6   # the engine's default, for a page whose engine predates HOLD
# the player's palette, once a chapter: words in --chalk on --board (the stage, the cover's title) and --board on --chalk
# (the Play button) must read; a stylesheet other than book.css setting part of the set (an episode's own <style>
# darkening --board and leaving --chalk) is named, since that is how the palette came apart
PALETTE = r"""() => {
  const SET = ['--page', '--board', '--panel', '--edge', '--chalk', '--dim', '--faint'], out = [];
  const css = getComputedStyle(document.documentElement), c = document.createElement('canvas').getContext('2d');
  const rgb = v => { c.fillStyle = '#000'; c.fillStyle = v; c.fillRect(0, 0, 1, 1); return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3); };
  const lum = v => { const [r, g, b] = rgb(v).map(x => { x /= 255; return x <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; };
  const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + .05) / (y + .05); };
  const v = n => css.getPropertyValue(n).trim();
  for (const ground of ['--board', '--page']) {
    const r = ratio(v('--chalk'), v(ground));
    if (v('--chalk') && v(ground) && r < 3) out.push(['error', `--chalk（${v('--chalk')}）压在 ${ground}（${v(ground)}）上的对比度只有 ${r.toFixed(1)}：封面的标题、播放按钮和舞台上的字都看不清；调色板是一整套（lib/book.css），要一起改它的颜色`]);
  }
  for (const sh of document.styleSheets) {
    let rules; try { rules = [...sh.cssRules]; } catch { continue; }
    const file = sh.href ? sh.href.split('/').slice(-2).join('/') : '本章自己的 <style>';
    if (/(^|\/)(book|engine)\.css$/.test(file)) continue;
    const set = SET.filter(n => rules.some(r => r.style && r.style.getPropertyValue(n)));
    if (set.length && set.length < SET.length) out.push(['warning', `${file} 设置了 ${set.join(' ')}，却没有设置 ${SET.filter(n => !set.includes(n)).join(' ')}：播放器的调色板是一整套；在 lib/book.css 里整套设置`]);
  }
  return out;
}"""
# the stage looked over at one frame: [[kind, beat-free message]], kind 'error' or 'warning'
LOOK = r"""async (t) => {
  setCaptions(true, false); if (!P.started) hideCover();
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));   // ui() puts the frame's caption up
  const st = document.getElementById('stage'), m = st.getScreenCTM(), k = m.a, out = [], seen = new Set();
  const F = { l: m.e, t: m.f, r: m.e + SW * k, b: m.f + SH * m.d };
  const cap = document.getElementById('caption'), C = cap && !cap.hidden && cap.textContent.trim() ? cap.getBoundingClientRect() : null;
  const shown = e => { let o = 1;
    for (let n = e; n && n !== st; n = n.parentElement) { const s = getComputedStyle(n);
      if (s.display === 'none' || s.visibility === 'hidden') return 0; o *= +s.opacity; }
    return o * +getComputedStyle(e).fillOpacity; };
  const clipped = e => { for (let n = e; n && n !== st; n = n.parentElement) if (n.hasAttribute('clip-path') || n.hasAttribute('mask') || n.hasAttribute('data-cut')) return true; return false; };   // data-cut: cropped on purpose
  const say = (kind, msg) => { if (!seen.has(msg)) { seen.add(msg); out.push([kind, msg]); } };
  const cut = [];   // [text, its box, the message]: an error only if the text is still there .05 s later
  for (const e of st.querySelectorAll('text')) {
    const str = e.textContent.trim(); if (!str || shown(e) < .5) continue;
    const b = e.getBoundingClientRect(); if (!b.width) continue;
    // a line typed word by word (film.js say()) is a group of one-word texts: name the line
    const up = e.parentElement, line = up && up !== st && up.children.length > 1 && [...up.children].every(c => c.tagName === 'text') ? up.textContent.replace(/\s+/g, ' ').trim() : str;
    const name = JSON.stringify(line.length > 40 ? line.slice(0, 39) + '…' : line);
    const inside = b.right > F.l && b.left < F.r && b.bottom > F.t && b.top < F.b;
    const over = { 左: (F.l - b.left) / k, 右: (b.right - F.r) / k, 上: (F.t - b.top) / k, 下: (b.bottom - F.b) / k };
    const [side, px] = Object.entries(over).sort((a, c) => c[1] - a[1])[0];
    if (inside && px > 2 && !clipped(e)) cut.push([e, b, `文字 ${name} 超出画面${side}边 ${Math.round(px)} px：把它调小、缩短，或往里挪`]);
    if (inside && C && !BEATS[P.i].ask && b.right > C.left + 2 && b.left < C.right - 2 && b.bottom > C.top + 2 && b.top < C.bottom - 2)
      say('warning', `文字 ${name} 在字幕下面：开着字幕时读不到；把舞台自己的字留在字幕条带上方（这里 y 约为 ${Math.round((C.top - F.t) / k)}）`);
  }
  // a text moving through the edge (a whip pan, a title sliding in) is passing: one that moved over 2 px in .05 s is left;
  // where it comes to rest is a later frame, looked over in its turn (the frames go forward, so this step costs nothing)
  if (cut.length) {
    const t2 = Math.min(t + .05, P.end); P.t = t2; evalTo(t2);
    const texts = [...st.querySelectorAll('text')];   // found again by their words: a page drawn from strings makes new ones each frame
    for (const [e, b, msg] of cut) if (texts.some(x => x.textContent === e.textContent && (c => Math.max(Math.abs(c.left - b.left), Math.abs(c.top - b.top), Math.abs(c.width - b.width)) / k <= 2)(x.getBoundingClientRect())))
      say('error', msg);
  }
  for (const e of st.querySelectorAll('*')) if (e._st && e._st.d !== undefined && !e.hasAttribute('pathLength') && shown(e) > 0)
    say('error', `<${e.tagName}> 用 d 做补间（要被画出来）却没有 pathLength，所以它会整段显示而不是被画出来：用 path(parent, d, attrs, { d: 0 }) 生成它`);
  return out;
}"""


async def chapter(pg, cur, url):
    """[(beat id, voice length, real length)]; page errors and console messages land in cur."""
    cur.update(beat="（加载）", errs=[], cons=[], miss=[], look=[], hold=HOLD)
    await pg.goto(f"{url}?beat=0&t=0"); await pg.wait_for_timeout(500)
    if msg := await not_beats(pg, url):
        if not cur["errs"]: cur["errs"].append(("（加载）", msg))   # else the page stopped at load: its own errors say why
        return []
    try:
        for kind, msg in await pg.evaluate(PALETTE): cur["look"].append((kind, "（加载）", msg))
    except Exception:
        pass   # a page that did not load says why below
    try:
        cur["hold"] = await pg.evaluate(f"typeof HOLD === 'number' ? HOLD : {HOLD}")
        ids = await pg.evaluate("BEATS.map(b => b.id)")
    except Exception as e:
        cur["errs"].append(("（加载）", f"页面没有加载：{str(e).splitlines()[0]}")); return []
    rows = []
    for i, bid in enumerate(ids):
        cur["beat"] = bid
        await pg.goto(f"{url}?beat={i}&t=0"); await pg.wait_for_timeout(300)
        try:
            end, pre, dur, quiet = await pg.evaluate("[P.end, BEATS[P.i].pre || 0, TIMINGS[BEATS[P.i].id].dur, !!TIMINGS[BEATS[P.i].id].silent]")
        except Exception as e:
            cur["errs"].append((bid, str(e).splitlines()[0])); continue
        # the middle and the last frame, then the middle of each caption line, where the stage is looked over again
        try:
            cues = await pg.evaluate("(() => { const b = BEATS[P.i], c = captionCues(b.id).map(c => c[0] + (b.pre || 0)); return c.map((t, k) => (t + (c[k + 1] ?? P.end)) / 2); })()")
        except Exception:
            cues = []
        for t in sorted([end / 2, end - .05] + [c for c in cues if 0 < c < end - .1]):   # forward: evalTo cannot go back
            try:
                await pg.evaluate(f"P.t = {t}; evalTo({t})")
            except Exception as e:
                cur["errs"].append((f"{bid} t={t:.2f}", str(e).splitlines()[0])); continue
            try:
                for kind, msg in await pg.evaluate(LOOK, t): cur["look"].append((kind, f"{bid} t={t:.2f}", msg))
            except Exception as e:
                cur["look"].append(("warning", bid, f"无法检查舞台：{str(e).splitlines()[0]}"))
        rows.append((bid + (" (silent)" if quiet else ""), pre + dur, end))
    return rows


def summary(items):
    """Each distinct message once: count and the first beat it came from."""
    out = {}
    for beat, msg in items:
        n, first = out.get(msg, (0, beat)); out[msg] = (n + 1, first)
    return [f"{msg[:300]}  ({'x%d，' % n if n > 1 else ''}首次出现于 {first})" for msg, (n, first) in out.items()]


async def main(a):
    bad, lengths = 0, {}
    async with async_playwright() as p:
        for name in a.browsers.split(","):
            b = await (p.firefox.launch(**firefox()) if name == "firefox"
                       else p.chromium.launch(**exe()) if name == "chromium" else p.webkit.launch())
            pg = await b.new_page(viewport={"width": 1600, "height": 960}, reduced_motion="reduce")
            pg.set_default_timeout(120000)   # a loaded machine renders slowly; it is not an error
            cur = {}
            pg.on("pageerror", lambda e: cur["errs"].append((cur["beat"], str(e))))
            pg.on("console", lambda m: m.type in ("error", "warning") and not m.location.get("url", "").endswith("/favicon.ico")
                  and not m.text.startswith(LOAD_FAILED) and cur["cons"].append((m.type, cur["beat"], m.text)))
            missing(pg, lambda s: cur["miss"].append((cur["beat"], s)))   # counted as errors, as shot.py does
            for ch in a.chapters:
                url = f"{a.url}{ch}/"
                answers(url)
                rows = await chapter(pg, cur, url)
                lengths.setdefault(ch, (rows, cur.get("hold", HOLD)))
                errs, miss = summary(cur["errs"]), summary(cur["miss"])
                cerr = summary((bt, t) for k, bt, t in cur["cons"] if k == "error")
                warn = summary((bt, t) for k, bt, t in cur["cons"] if k == "warning")
                lerr = summary((bt, t) for k, bt, t in cur["look"] if k == "error")
                lwarn = summary((bt, t) for k, bt, t in cur["look"] if k == "warning")
                print(f"== {name} {ch}：{len(errs)} 个页面错误，{len(miss)} 个缺失文件，{len(cerr)} 个控制台错误，{len(warn)} 个控制台警告，"
                      f"{len(lerr)} 个舞台问题，{len(lwarn)} 个字幕问题")
                for e in errs: print("  页面错误    ", e)
                for e in miss: print("  缺失        ", e)
                for e in cerr: print("  控制台错误  ", ("[无害] " if HARMLESS.search(e) else "") + e)
                for w in warn: print("  警告        ", ("[无害] " if HARMLESS.search(w) else "") + w)
                for e in lerr: print("  舞台        ", e)
                for w in lwarn: print("  字幕        ", w)
                bad += len(errs) + len(miss) + len(lerr) + sum(not HARMLESS.search(e) for e in cerr)
            await b.close()
    for ch, (rows, hold) in lengths.items():
        if not rows: continue
        print(f"== {ch} 的 beat 长度：配音（pre + 音频）与真实长度（P.end），超出配音 + {hold:g} s 停留的部分")
        for bid, voice, end in rows:
            over = end - voice - hold
            print(f"  {bid:14s} 配音 {voice:6.2f}  真实 {end:6.2f}  {over:+6.2f}" + ("  <- 被拉长了：有补间或 clockRun 超过了 D" if over > 1 else ""))
        print(f"  全片 {sum(e for _, _, e in rows):.2f} s")
    return 1 if bad else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("chapters", nargs="+", help="--url 下的章节文件夹，例如 ch03")
    ap.add_argument("--url", required=True, help="已启动服务的书：http://localhost:8765/<book>/")
    ap.add_argument("--browsers", default="chromium,firefox", help="逗号分隔：chromium、firefox、webkit")
    a = ap.parse_args(); a.url = a.url.rstrip("/") + "/"
    sys.exit(asyncio.run(main(a)))
