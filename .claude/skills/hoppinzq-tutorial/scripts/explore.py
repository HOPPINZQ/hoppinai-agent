#!/usr/bin/env python3
"""可探索地图（explore 套件）的检查，check.py、shot.py 与 perf.py 跑不了这些：这类页面没有 beat，
按自己的时钟运行，所以没有可跳转的 ?beat=N&t=T。这里的检查通过页面的 window.MAP 驱动它。

    uv run --with playwright python explore.py check http://localhost:8765/<book>/ [--browsers chromium,firefox]
    uv run --with playwright python explore.py shots http://localhost:8765/<book>/ --out books/<book>/review/shots [--size 1512x982]
    uv run --with playwright python explore.py perf  http://localhost:8765/<book>/ [--out books/<book>/review/perf.txt]
    uv run --with playwright python explore.py narration http://localhost:8765/<book>/ content/<book>/narration.en.json

check   在每个浏览器里：页面错误、缺失文件（404）、控制台错误与警告（套件自己的检查会打印到这里：
        路线里点名而 PLACES 里没有的地点、事件里点名而 STATES 里没有的 state、要发光而地图文件里没有的
        区域）；然后播放每一年的影片，像读者那样点开每张卡片（?speed=8 加速等待与行走；片段仍会播到结尾），
        再用真实点击打开每个人物卡片与每个带环地点的卡片：检查它的片段是否播放，或卡片本就没有片段
        （Listen 隐藏，影片留出一段阅读时间）。任何页面错误或缺失文件都以退出码 1 结束。
shots   开始、每张事件卡片显示时、以及每年结束时（整张地图、人物站位）的截图，加上每张地点卡片：
        OUT/<year>_<n>.png。用它们检查卡片下方的标签、站在海里的人物、落在事件旁边的镜头。
perf    Firefox 在镜头移动时的帧时间（requestAnimationFrame）：从全景到每个事件特写再返回，以及一年的
        行走与跟随镜头。打印中位数、p95、最大帧时间与超过 50 ms 的帧数；标准是中位数低于 20 ms。
        机器状态和页面本身一样影响结果：别的任务空闲时再跑。
没用套件、按 explore.md 手工画的页面（一条时间线、一张示意图）没有 window.MAP。这些命令就只跑不需要
套件的内容：check 给出页面错误、缺失文件、控制台消息，以及页面点名的每个 <audio>/<video> 文件是否加载，
在每个浏览器里各跑一遍；shots 按 --size 截一张、再截一张整页；perf 记录页面静止 12 秒的 Firefox 帧时间。
每项都会说明自己跳过了哪些检查以及原因；narration 读取套件的 EVENTS，因此直接停止。页面自己的卡片与
停留点就由页面自己检查（在它自己的短 Playwright 脚本里逐个点击）。

narration  把卡片文字（事件 '<year>-e<n>'、人物 '<year>-<person>'、地点 'place-<key>'）写进旁白文件的
        beats，保留其他键（engine、voice、rate），这样 tts.py 或 eleven.py 念的正是卡片上的字；改过文字后
        重跑，随后的配音步骤只会重做改动过的片段。
"""
import argparse, asyncio, json, statistics, sys
from pathlib import Path
from playwright.async_api import async_playwright
from browsers import LOAD_FAILED, answers, exe, firefox, missing
from perf import load

READY = "() => window.MAP && document.body.classList.contains('ready')"
SKIPPED = "已跳过（需要 explore 套件提供的 window.MAP）：{}"
STATE = """() => ({ film: !!MAP.film, walking: MAP.walking, year: MAP.year,
  card: (e => e && !e.hidden ? e.querySelector('h2').textContent : null)(document.querySelector('#event')) })"""
VOICE = "() => { const v = document.querySelector('#voice'); return { src: v.currentSrc || v.getAttribute('src') || '', paused: v.paused, err: v.error && v.error.code }; }"


async def open_page(b, url, cur, size=(1512, 982)):
    pg = await b.new_page(viewport={"width": size[0], "height": size[1]})
    pg.on("pageerror", lambda e: cur["errs"].append(str(e).splitlines()[0]))
    pg.on("console", lambda m: m.type in ("error", "warning", "info") and LOAD_FAILED not in m.text
          and cur["cons"].append(f"{m.type}: {m.text}"))
    missing(pg, cur["miss"].append)
    r = await pg.goto(url)
    if not r or not r.ok:   # the page itself missing: nothing else to check
        cur["errs"].append(f"{url} 未能加载")
        return pg, None
    try:   # the kit, and a page drawn fresh that follows explore.md, set body.ready once the page can be used
        await pg.wait_for_function("() => document.body.classList.contains('ready')", timeout=15000)
    except Exception:
        if await pg.evaluate("!!window.MAP"):
            cur["errs"].append("页面没有进入就绪状态：window.MAP 在，但 body.ready 从未被设置")
            return pg, None
        cur["cons"].append("注意：body.ready 从未被设置，所以检查在 15 秒后才开始（explore.md：手工画的页面要自己设置它）")
    return pg, await pg.evaluate("!!window.MAP")


MEDIA = """async () => {
  const MIME = { mp3: 'audio/mpeg', ogg: 'audio/ogg', oga: 'audio/ogg', opus: 'audio/ogg', m4a: 'audio/mp4', aac: 'audio/aac', wav: 'audio/wav',
                 mp4: 'video/mp4', m4v: 'video/mp4', webm: 'video/webm', ogv: 'video/ogg', mov: 'video/quicktime' };
  const els = [...document.querySelectorAll('audio[src], video[src], source[src]')];
  const srcs = [...new Map(els.map(e => [e.src, (e.closest('video') ? 'video' : 'audio')])).entries()];
  return Promise.all(srcs.map(([u, kind]) => new Promise(done => {
    const m = document.createElement(kind), type = MIME[(u.split(/[?#]/)[0].split('.').pop() || '').toLowerCase()] || '';
    const t = setTimeout(() => done([u, 'no metadata after 10 s']), 10000);
    m.preload = 'metadata'; m.muted = true;
    m.onloadedmetadata = () => { clearTimeout(t); done([u, 'ok']); };
    m.onerror = () => { clearTimeout(t); done([u, type && !m.canPlayType(type) ? `ok (this browser cannot play ${type}; another may)`
                                                    : `error ${m.error && m.error.code}: does not load or decode`]); };
    m.src = u; }))); }"""


async def play_year(pg, on_card=None, step=0.4):
    """把正在播放的影片跑完，每张卡片出现时像读者那样点击它。"""
    seen = []
    for _ in range(int(240 / .1)):
        s = await pg.evaluate(STATE)
        if not s["film"]:
            return seen
        if s["card"] and (not seen or seen[-1] != s["card"]):
            seen.append(s["card"])
            await pg.wait_for_timeout(step * 1000)
            if on_card:
                await on_card(len(seen), s["card"])
            await pg.evaluate("() => MAP.next()")
        await pg.wait_for_timeout(100)
    raise RuntimeError(f"{s['year']} 年的影片在 240 秒内没有结束")


async def clip_of(pg, id_, voiced):
    await pg.wait_for_timeout(600)
    v = await pg.evaluate(VOICE)
    if id_ not in voiced:
        return f"{id_}：没有片段（“倾听”已隐藏）"
    ok = v["src"].endswith(f"/{id_}.mp3") and not v["paused"] and not v["err"]
    return f"{id_}：{'播放正常' if ok else '无法播放'}（{v['src'].rsplit('/', 1)[-1] or '没有 src'}，paused={v['paused']}，error={v['err']}）"


async def check(a):
    bad = 0
    async with async_playwright() as p:
        for name in a.browsers.split(","):
            b = await (p.firefox.launch(**firefox()) if name == "firefox" else p.chromium.launch(**exe()))
            cur = {"errs": [], "cons": [], "miss": []}
            pg, ok = await open_page(b, a.url + "?speed=8", cur)
            lines = []
            if ok is not None:
                media = await pg.evaluate(MEDIA)
                lines += [f"媒体 {u.rsplit('/', 1)[-1]}：{st}" + ("" if st.startswith("ok") else "  <- 无法加载") for u, st in media]
            if ok is False:
                lines.append(SKIPPED.format("各年的影片、人物与地点卡片及其片段"))
            if ok:
                first, last, voiced = await pg.evaluate("[MAP.first, MAP.last, MAP.voiced]")
                await pg.click("#begin")
                cards = await play_year(pg)
                lines.append(f"{first}：{len(cards)} 张卡片")
                for y in range(first + 1, last + 1):
                    await pg.evaluate("() => MAP.go(1)")
                    cards = await play_year(pg)
                    lines.append(f"{y}：{len(cards)} 张卡片")
                await pg.evaluate("() => MAP.go(-1)"); await pg.wait_for_timeout(3000)   # back a year: the walk back
                await pg.evaluate("() => MAP.go(1)"); await pg.wait_for_timeout(500)
                await pg.keyboard.press("Escape"); await pg.wait_for_function("() => !MAP.film", timeout=20000)
                people = await pg.evaluate("Object.keys(PEOPLE)")
                for w in people:
                    await pg.evaluate("() => document.querySelectorAll('.card .close').forEach(c => !c.closest('[hidden]') && c.click())")
                    await pg.click(f"#people button:nth-child({people.index(w) + 1})")
                    lines.append("人物 " + await clip_of(pg, f"{last}-{w}", voiced))
                for key in await pg.evaluate("MAP.spots()"):
                    await pg.evaluate("() => document.querySelectorAll('.card .close').forEach(c => !c.closest('[hidden]') && c.click())")
                    await pg.wait_for_timeout(300)
                    await pg.click(f"#spots .spot[data-key='{key}']")
                    lines.append("地点 " + await clip_of(pg, f"place-{key}", voiced))
            await b.close()
            print(f"== {name}：{len(cur['errs'])} 个页面错误，{len(cur['miss'])} 个缺失文件，{len(cur['cons'])} 条控制台消息")
            for e in cur["errs"]: print("  页面错误", e)
            for m in sorted(set(cur["miss"])): print("  " + m)
            for m in cur["cons"]: print("  " + m)
            for l in lines: print("  " + l)
            bad += len(cur["errs"]) + len(cur["miss"]) + sum("无法播放" in l or "无法加载" in l for l in lines)
    sys.exit(1 if bad else 0)


async def shots(a):
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    w, h = (int(v) for v in a.size.split("x"))
    async with async_playwright() as p:
        b = await p.chromium.launch(**exe())
        cur = {"errs": [], "cons": [], "miss": []}
        pg, ok = await open_page(b, a.url + "?speed=8", cur, (w, h))
        if ok is None:
            sys.exit("; ".join(cur["errs"]))
        await pg.screenshot(path=out / "start.png")
        if not ok:
            await pg.screenshot(path=out / "whole.png", full_page=True)
            await b.close()
            for e in cur["errs"] + sorted(set(cur["miss"])): print("  ", e)
            print(f"截图已写入 {out}/：start.png（窗口）、whole.png（整页）；" + SKIPPED.format("每年的卡片与地点卡片"))
            return
        first, last = await pg.evaluate("[MAP.first, MAP.last]")
        await pg.click("#begin")
        for y in range(first, last + 1):
            if y > first:
                await pg.evaluate("() => MAP.go(1)")

            async def snap(n, title, y=y):
                await pg.wait_for_timeout(700)   # the camera has landed, the card slid in
                await pg.screenshot(path=out / f"{y}_{n}.png")
            await play_year(pg, snap, step=.9)
            await pg.wait_for_timeout(1500)
            await pg.screenshot(path=out / f"{y}_end.png")
        for key in await pg.evaluate("MAP.spots()"):
            await pg.evaluate(f"() => {{ document.querySelectorAll('.card .close').forEach(c => !c.closest('[hidden]') && c.click()); MAP.openPlace({key!r}); }}")
            await pg.wait_for_timeout(500)
            await pg.screenshot(path=out / f"place-{key}.png")
        await b.close()
    for e in cur["errs"] + sorted(set(cur["miss"])): print("  ", e)
    print(f"截图已写入 {out}/：start.png、<year>_<n>.png（每张事件卡片）、<year>_end.png、place-<key>.png")


FRAMES = """async ms => { const d = []; let last = performance.now(), on = true;
  const loop = now => { d.push(now - last); last = now; if (on) requestAnimationFrame(loop); }; requestAnimationFrame(loop);
  await new Promise(r => setTimeout(r, ms)); on = false; return d.slice(2); }"""


async def perf(a):
    rows = []
    async with async_playwright() as p:
        b = await p.firefox.launch(**firefox())
        cur = {"errs": [], "cons": [], "miss": []}
        pg, ok = await open_page(b, a.url, cur)
        if ok is None:
            sys.exit("; ".join(cur["errs"]))
        if not ok:   # a page drawn fresh: its frame times as it stands
            rows.append(("页面静止 12 秒", await pg.evaluate(f"({FRAMES})(12000)")))
        else:
            await pg.evaluate("() => MAP.begin()")
            await pg.evaluate("() => { document.querySelector('#voice').muted = true; }")
            spots = await pg.evaluate("Object.values(EVENTS).flat().map(e => [e.at[1], e.at[2]])")
            for lon, lat in spots[: a.moves]:
                js = f"""async () => {{ const t = FRAMES_PROMISE(3000); await MAP.cam(MAP.viewFor([MAP.xy({lon}, {lat})], 'left', 430), 1300);
                        await MAP.cam(MAP.home(), 1300); return t; }}"""
                rows.append((f"镜头移到 {lon:.2f},{lat:.2f} 再返回", await pg.evaluate(js.replace("FRAMES_PROMISE", f"({FRAMES})"))))
            await pg.evaluate("() => MAP.replay()")   # the first year's film: its events and walks, camera and all, at speed 1
            rows.append(("第一年的影片 12 秒", await pg.evaluate(f"({FRAMES})(12000)")))
        await b.close()
    alld = [x for _, d in rows for x in d]
    lines = [load()]
    for k, d in rows + [("all", alld)]:
        d = sorted(d); n = len(d)
        lines.append(f"{k:40s} 中位数 {statistics.median(d):5.1f}  p95 {d[int(n * .95)]:5.1f}  最大 {d[-1]:6.1f}  >50ms {sum(x > 50 for x in d)}  （{n} 帧）")
    verdict = "低于" if statistics.median(alld) < 20 else "超出"
    lines.append(f"中位数 {statistics.median(alld):.1f} ms：{verdict} 20 ms 标准")
    if not ok:
        lines.append(SKIPPED.format("镜头移动与一年的行走") + "；要看页面自身的运动，请在计时时从页面启动它（页面自己的 hook）")
    for e in cur["errs"]: lines.append("PAGE ERROR " + e)
    print("\n".join(lines))
    if a.out:
        Path(a.out).write_text(f"Firefox（Playwright），1512x982，{a.url}\n" + "\n".join(lines) + "\n", encoding='utf-8')


async def narration(a):
    async with async_playwright() as p:
        b = await p.chromium.launch(**exe())
        cur = {"errs": [], "cons": [], "miss": []}
        pg, ok = await open_page(b, a.url, cur)
        if not ok:
            sys.exit("; ".join(cur["errs"]) or "narration 读取 explore 套件的 EVENTS、YEARS 与 PLACE_CARDS，而这个页面没有 "
                     "window.MAP：请手工编写手工画的页面的旁白文件（core/sound.md）")
        beats = await pg.evaluate("""() => { const o = {};
          for (const [y, evs] of Object.entries(EVENTS)) evs.forEach((e, i) => { o[`${y}-e${i + 1}`] = e.text; });
          for (const [y, cards] of Object.entries(YEARS)) for (const [w, c] of Object.entries(cards)) o[`${y}-${w}`] = c.text;
          for (const [k, c] of Object.entries(typeof PLACE_CARDS !== 'undefined' ? PLACE_CARDS : {})) o[`place-${k}`] = c.text;
          return o; }""")
        await b.close()
    f = Path(a.file)
    doc = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"engine": "edge", "voice": "en-GB-RyanNeural", "rate": "-4%"}
    old = doc.get("beats", {})
    doc["beats"] = beats
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    changed = [k for k in beats if old.get(k) != beats[k]]
    gone = [k for k in old if k not in beats]
    print(f"{f}：{len(beats)} 个片段，{len(changed)} 个新增或改动" + (f"；删去 {', '.join(gone)}" if gone else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["check", "shots", "perf", "narration"])
    ap.add_argument("url", help="页面地址，例如 http://localhost:8765/<book>/")
    ap.add_argument("file", nargs="?", help="narration：要写出的 narration.<lang>.json")
    ap.add_argument("--browsers", default="chromium,firefox")
    ap.add_argument("--out", help="shots：目录（必填）；perf：保存数字的文件")
    ap.add_argument("--size", default="1512x982", help="shots：窗口尺寸，例如竖屏手机用 390x844")
    ap.add_argument("--moves", type=int, default=6, help="perf：要计时的特写数量（默认 6）")
    a = ap.parse_args()
    a.url = a.url.split("?")[0].rstrip("/") + "/"
    if a.what == "shots" and not a.out:
        sys.exit("shots：必须给 --out（每次审片用独立目录）")
    if a.what == "narration" and not a.file:
        sys.exit("narration：请指定旁白文件，例如 content/<book>/narration.en.json")
    answers(a.url)
    asyncio.run({"check": check, "shots": shots, "perf": perf, "narration": narration}[a.what](a))


if __name__ == "__main__":
    main()
