#!/usr/bin/env python3
"""以实时速度在无头浏览器里播放一章，记录每一次声音开始和每一行字幕及其 beat 时间，并为每个事件记一帧：
不用耳朵，用眼睛核对声音与画面。

    uv run --with playwright --with pillow playlog.py ch01 --out OUT --url http://localhost:8765/<book>/
    ... --rate 1.5          播快一点（音效和配音跟着加速；beat 时间不变）
    ... --from scene3       从那个 beat 开始（从 0 编号或 id），而不是从头
    ... --to scene3         到那个 beat 结束就停，而不是到结尾（--from scene3 --to scene3：只播一场）

打印并写入 OUT/chNN_playlog.txt（一行一个事件）与 OUT/chNN_playlog.jpg（每个事件所在 beat 时间点的舞台，带标签，
一行四张）：

    scene1     0.60  voice  en/scene1.mp3
    scene1     1.12  line   Every afternoon, the old man plays chess in the park.
    scene1     8.41  sfx    clack   vol 0.50

    scene1     0.00  music  theme 进   gain 0.40
    scene7    33.20  music  theme 出 (MUSIC_OFF)   gain 0.40

voice/sfx/bgm：某个音频文件开始播放（它所在的 audio/ 子文件夹决定种类；vol 是开始播放时元素的音量，滑块在 1）。
music：引擎 music() 的某条音轨在片子下面进来或出去（一个不在它列表里的 beat，或一个 MUSIC_OFF 时刻），带它的 music()
gain；引擎会在某个 beat 下把它压到 30%，在 MUSIC_UP_IN_PRE 前奏里以及片子等读者时压到 70%。line：字幕变了（运行时
字幕是开着的）。一个音效在同一时刻列了两次就播两次。看每一帧：咔哒声是否落在棋子落下的那一帧、吸溜声是否在杯子到嘴边时、
某句台词是否在该角色嘴动时？音效只在正常播放时触发，跳转时永远不触发，所以才要真的播放这一章而不是跳着测。用 Chromium；
如果它放不出声音，引擎就按墙钟跑，日志也会说明（这时时间仍是 beat 时间）。有页面错误，或在结尾之前播放卡住时，退出码为 1
（页面在等读者会说明，但不算失败）。
"""
import argparse, asyncio, io, sys
from pathlib import Path
from playwright.async_api import async_playwright
from browsers import answers, exe
from PIL import Image, ImageDraw

HOOK = r"""
window.__log = [];
try { localStorage.setItem('captions', '1'); } catch {}
const play0 = HTMLMediaElement.prototype.play;
HTMLMediaElement.prototype.play = function () {
  try {
    const engineMusic = typeof SND !== 'undefined' && SND.bgm.some(m => m.a === this);   // logged below, from its state
    if (this.paused && !this.muted && !engineMusic && typeof P !== 'undefined' && P.playing) {   // a real start (not a resume of a playing clip, not the silent unlock)
      const src = decodeURI(new URL(this.currentSrc || this.src, location.href).pathname).replace(/^.*?\/audio\//, '');
      __log.push({ kind: /^sfx\//.test(src) ? 'sfx' : /^bgm\//.test(src) ? 'bgm' : 'voice', what: src.replace(/^(sfx|bgm)\//, '').replace(/\.mp3$/, ''),
                   i: P.i, t: P.t, vol: this.volume });
    }
  } catch {}
  return play0.apply(this, arguments);
};
// the engine's effects play through Web Audio, not an element
const start0 = AudioBufferSourceNode.prototype.start;
AudioBufferSourceNode.prototype.start = function () {
  try { if (this._sfx && P.playing) __log.push({ kind: 'sfx', what: this._sfx, i: P.i, t: P.t, vol: this._vol }); } catch {}
  return start0.apply(this, arguments);
};
// the engine's music (music()): its element starts once and plays on (the first, muted play() unlocks it), so each
// track is logged when it comes in under the film or goes out, a MUSIC_OFF moment included
const musicWas = new Map();
setInterval(() => {
  try {
    if (typeof SND === 'undefined' || !P.playing) return;
    const id = BEATS[P.i]?.id, off = !!window.MUSIC_OFF?.[id]?.(P.t);
    for (const m of SND.bgm) {
      const on = !!m.cur;
      if (on === (musicWas.get(m) || false)) continue;
      musicWas.set(m, on);
      const name = decodeURI(new URL(m.n, location.href).pathname).replace(/^.*\//, '').replace(/\.mp3$/, '');
      __log.push({ kind: 'music', what: `${name} ${on ? '进' : '出'}${!on && off ? ' (MUSIC_OFF)' : ''}`, i: P.i, t: P.t, vol: m.gain });
    }
  } catch {}
}, 40);
addEventListener('DOMContentLoaded', () => {
  const c = document.getElementById('caption'); if (!c) return;
  let last = '';
  new MutationObserver(() => { const s = c.hidden ? '' : c.textContent.trim();
    if (s && s !== last && P.playing) __log.push({ kind: 'line', what: s, i: P.i, t: P.t }); last = s; })
    .observe(c, { childList: true, characterData: true, subtree: true, attributes: true });
});
"""


async def main(a):
    a.out.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        x = exe(); x["args"] = list({*x.get("args", []), "--autoplay-policy=no-user-gesture-required"})
        b = await p.chromium.launch(**x)
        pg = await b.new_page(viewport={"width": 1600, "height": 960}, reduced_motion="reduce")
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.add_init_script(HOOK)
        url = f"{a.url}{a.chapter}/index.html"
        answers(url)
        await pg.goto(url); await pg.wait_for_timeout(1000)
        ids = await pg.evaluate("BEATS.map(b => b.id)")
        cw, ch = 400, round(400 * await pg.evaluate("SH / SW"))   # a frame 400 wide, in the stage's shape (upright too)
        def beat(s):
            if s.isdigit() and int(s) < len(ids): return int(s)
            if s in ids: return ids.index(s)
            sys.exit(f"没有 beat {s!r}：给出 0 到 {len(ids) - 1} 之间的序号，或 {', '.join(ids)} 之一")
        first, last = beat(a.start), beat(a.end) if a.end else len(ids) - 1
        if last < first: sys.exit(f"--to {a.end} 在 --from {a.start} 之前")
        total = await pg.evaluate(f"BEATS.slice({first}, {last + 1}).reduce((s, b) => s + (b.pre || 0) + TIMINGS[b.id].dur + 1, 0)")
        if first: await pg.goto(f"{url}?beat={first}&t=0"); await pg.wait_for_timeout(1000)
        await pg.keyboard.press("Space"); await pg.wait_for_timeout(200)   # a real key press: the browser lets it start sound
        if a.rate != 1: await pg.evaluate(f"typeof setSpeed === 'function' ? setSpeed({a.rate}) : (P.rate = {a.rate})")
        print(f"正在播放 {a.chapter}，从 {ids[first]} 到 {ids[last]}，约 {total / a.rate:.0f} s", flush=True)
        waited, stop, stalled = 0, f"P.done || P.waiting || P.i > {last}", False
        while not await pg.evaluate(stop) and waited < total / a.rate + 30:
            await pg.wait_for_timeout(250); waited += .25
        log, afail = await pg.evaluate(f"[__log.filter(e => e.i <= {last}), P.afail]")
        if not await pg.evaluate(f"P.done || P.i > {last}"):
            i, wait = await pg.evaluate("[P.i, !!P.waiting]"); stalled = not wait
            print(f"停在 {ids[i]}，还没到 {ids[last]} 的结尾：" + (
                f"页面在那里等读者（一个问题、片子的 ask，比如听一听找一找的停一停）；"
                f"--from {ids[i + 1]} 可以从它之后接着播" if wait and i + 1 < len(ids) else
                "页面在那里等读者" if wait else "它卡住了（时钟不再走动）"))
        # the frames: each beat rebuilt once and its clock run forward, as playback reaches it
        shots = []
        await pg.add_style_tag(content=".paused-mark { display: none !important; }")   # the frames are taken paused
        for e in sorted(log, key=lambda e: (e["i"], e["t"])):
            if not shots or shots[-1][0]["i"] != e["i"]:
                await pg.evaluate(f"seek({e['i']}, false)")
            await pg.evaluate(f"P.t = {e['t']}; evalTo({e['t']})"); await pg.wait_for_timeout(120)
            r = await pg.evaluate("(() => { const r = document.getElementById('stage').getBoundingClientRect(); return {x: r.x, y: r.y, width: r.width, height: r.height}; })()")
            shots.append((e, Image.open(io.BytesIO(await pg.screenshot(clip=r))).convert("RGB").resize((cw, ch))))
        await b.close()
    lines = [f"{ids[e['i']]:10} {e['t']:6.2f}  {e['kind']:5}  {e['what']}" + (f"   vol {e['vol']:.2f}" if e['kind'] == 'sfx' else f"   gain {e['vol']:.2f}" if e['kind'] == 'music' else '') for e, _ in shots]
    if afail: lines.append("说明：这个浏览器里没有放出声音；时钟按墙钟走了")
    (a.out / f"{a.chapter}_playlog.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    if shots:
        S = Image.new("RGB", (4 * cw, ch * ((len(shots) + 3) // 4)), (20, 30, 27))
        for k, (e, im) in enumerate(shots):
            d = ImageDraw.Draw(im); label = f"{ids[e['i']]} {e['t']:.2f} {e['kind']} {e['what'][:40]}"
            d.rectangle((0, 0, 7 * len(label) + 8, 16), fill=(0, 0, 0)); d.text((4, 3), label, fill=(255, 230, 120))
            S.paste(im, ((k % 4) * cw, (k // 4) * ch))
        S.save(a.out / f"{a.chapter}_playlog.jpg", quality=84)
    print(f"{len(shots)} 个事件 | 日志与帧在 {a.out}" + (f" | 页面错误：{errs[:5]}" if errs else ""))
    return 1 if errs or stalled else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("chapter", help="--url 下的章节文件夹，例如 ch01")
    ap.add_argument("--out", type=Path, required=True, help="放日志和帧的文件夹")
    ap.add_argument("--url", required=True, help="通过 HTTP 提供服务的书，例如 http://localhost:8765/<book>/")
    ap.add_argument("--rate", type=float, default=1, help="播放速度（播放器提供 .75、1、1.25、1.5）")
    ap.add_argument("--from", dest="start", default="0", help="第一个 beat，从 0 编号或 id")
    ap.add_argument("--to", dest="end", help="最后一个 beat，从 0 编号或 id（默认：最后一个）")
    a = ap.parse_args()
    a.url = a.url if a.url.endswith("/") else a.url + "/"
    sys.exit(asyncio.run(main(a)))
