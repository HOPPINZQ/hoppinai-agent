#!/usr/bin/env python3
"""Build a 01-05-style five-beat film page from a JSON spec.

    python tools/make_film.py tools/specs/agent-06-compact.json

Writes content/<slug>/ch01/narration.zh.json, books/<slug>/style.json, books/<slug>/storyboard.md,
site/<slug>/ch01/index.html and site/<slug>/index.html. The page uses the same film.js/paper kit as 01-05
and the marks open:hook / flow:a,b,c,d / run:ask,tool,out / code:c1,c2,c3 / end:end.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # papermorph/


def js(v):
    return json.dumps(v, ensure_ascii=False)


def h(v):
    return (str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def lines_js(pairs):
    return "[" + ",".join("[" + js(a) + "," + js(b) + "]" for a, b in pairs) + "]"


def narration(spec):
    beats = spec["narration"]
    order = ["open", "flow", "deep", "run", "code", "end"]
    return {
        "engine": "edge",
        "voice": "zh-CN-YunxiNeural",
        "rate": "-4%",
        "beats": {k: beats[k] for k in order},
    }


def style(spec):
    return {
        "schema": 1,
        "tier": "documentary",
        "book": {"title": spec["title"], "slug": spec["slug"], "language": "zh",
                 "readers": "有 Java 基础、想看清 Agent 机制的开发者", "pilot": "ch01"},
        "words": [
            "对 " + spec["module"] + " 生成演示视频",
            "横屏纪录片，约 2 分钟，接在 " + spec["prev"] + " 后面。",
            spec["words"],
            "视觉：沿用 01-05 的纸面技术笔记——暖纸底、墨线、等宽代码、红印章。",
            "预算：全免费。Edge 中文配音、代码与图示全部用 SVG 绘制、复用 01 的公共领域巴赫大提琴。",
            "旁白：云希 · 男声（zh-CN-YunxiNeural）。",
            "工程文件放在仓库内 papermorph/，新建 " + spec["num"] + " 目录；更早的 books/site 只读复用，不覆盖。",
        ],
        "angle": spec["angle"],
        "look": {
            "palette": {"ground": "#f2ead8", "ink": "#26221b", "captions": "#6e6456", "accent": "#b23a26",
                        "panel": "#e9dfc9", "paper": "#fffaf0", "stamp": "#9c3524"},
            "fonts": {"key words": "SimHei 600 / Oswald 600", "quotes and captions": "SimSun / EB Garamond",
                      "code": "Cascadia Mono / Consolas"},
            "pictures": "no found photographs: mechanism cards, terminal records and code lines drawn as ink on ruled paper",
        },
        "voice": {"engine": "edge", "voice": "zh-CN-YunxiNeural", "rate": "-4%"},
        "music": "public-domain solo strings or piano, one quiet bed under the film; reuse the approved Bach Cello Suite No. 1 Prelude bed from agent-01-baseloop and fade in the ending",
        "pacing": {"minutes": 2, "turns": "five turns; one idea or one picture every two to four seconds"},
        "engine": {"source": "DozenTwelve/Papermorph", "ref": "engine-v2.16"},
        "models": {"script": "deepseek-v4.1-flash", "pictures": "deepseek-v4.1-flash",
                   "beats": "deepseek-v4.1-flash", "checks": "deepseek-v4.1-flash", "director": "deepseek-v4.1-flash"},
        "approved": [],
    }


def storyboard(spec):
    rows = [
        ("1", "open", spec["narration"]["open"], spec["open"]["picture"], spec["open"]["source"]),
        ("2", "flow", spec["narration"]["flow"], spec["flow"]["picture"], spec["flow"]["source"]),
        ("3", "deep", spec["narration"]["deep"], spec["deep"]["picture"], spec["deep"]["source"]),
        ("4", "run", spec["narration"]["run"], spec["run"]["picture"], spec["run"]["source"]),
        ("5", "code", spec["narration"]["code"], spec["code"]["picture"], spec["code"]["source"]),
        ("6", "end", spec["narration"]["end"], spec["end"]["picture"], spec["end"]["source"]),
    ]
    out = [f"# {spec['title']} — storyboard", "",
           f"Film: `site/{spec['slug']}/ch01/` · language zh · 1600 × 900 · documentary · 约 3 分钟",
           f"Angle: {spec['angle']}", "Look: 纸面技术笔记（暖纸、横格、墨线、等宽代码、红印章）。", "",
           "| # | beat | 旁白（说什么） | 画面（看到什么） | 来源 |", "|---|---|---|---|---|"]
    for r in rows:
        out.append("| " + " | ".join(x.replace("|", "\\|") for x in r) + " |")
    out += ["", "## Sources / facts", ""]
    out += ["- " + s for s in spec["facts"]]
    out += ["- 旁白 Edge `zh-CN-YunxiNeural`，rate `-4%`；音频由 `tools/" + spec["slug"] + "/make_tts.py` 直接生成 MP3 与 `timings.js`（本机无 ffmpeg）。",
            "- 音乐：复用 01 的巴赫大提琴（160.56 s），在尾声淡出，赶在音轨循环之前。"]
    return "\n".join(out) + "\n"


def chapter_html(spec):
    o = spec["open"]
    f = spec["flow"]
    dp = spec["deep"]
    r = spec["run"]
    c = spec["code"]
    e = spec["end"]
    open_lines = "".join(
        f"T(card, {js(x)}, {{ x: -card._w / 2 + 30, y: -card._h / 2 + 96 + {i} * 38, size: 20, font: SER, fill: COL.chalk }});\n    "
        for i, x in enumerate(o["lines"]))
    boxes = []
    xs = [220, 580, 940, 1300]
    marks = ["a", "b", "c", "d"]
    for i, (label, desc) in enumerate(f["boxes"]):
        descs = desc.split("\n")
        desc_js = "".join(
            f"T(b{i}, {js(d)}, {{ x: -130, y: -30 + {j} * 28, size: 16, font: SER, fill: COL.dim }});\n      "
            for j, d in enumerate(descs))
        boxes.append(
            f"const b{i} = paperCard(p, {{ x: {xs[i]}, y: 400, w: 300, h: 260, t0: m('{marks[i]}') - .3 }});\n"
            f"    T(b{i}, {js(label)}, {{ x: -130, y: -92, size: 20, font: MONO, fill: COL.chalk, weight: 600 }});\n"
            f"    {desc_js}\n"
        )
        if i < len(f["boxes"]) - 1:
            boxes.append(
                f"inkArrow(p, [[{xs[i] + 150}, 400], [{xs[i + 1] - 150}, 400]], m('{marks[i]}') + .35, "
                f"{{ w: 2.4, color: HOT }});\n    ")
    term_lines = []
    for i, (text, color) in enumerate(r["lines"]):
        fill = {"ink": "COL.chalk", "hot": "HOT", "dim": "COL.dim"}[color]
        term_lines.append(
            f"line({js(text)}, {i}, 1.0 + {i} * 1.05, 1.0 + {i} * 1.05 + .8, {fill});\n    ")
    rows = []
    for i, (k, v) in enumerate(r["rows"]):
        rows.append(
            f"const row{i} = T(card, {js(k + '  ' + v)}, {{ x: -card._w / 2 + 26, y: -card._h / 2 + 90 + {i} * 48, "
            f"size: 16, font: MONO, fill: {('HOT' if i == 0 else 'COL.chalk')}, o: 0 }});\n"
            f"    show(row{i}, m('out') + {i} * .25, .4);\n    ")
    cards = []
    cxs = [320, 800, 1280]
    for i, card in enumerate(c["cards"]):
        lines = card["lines"]
        code_js = "".join(
            f"T(card{i}, {js(t)}, {{ x: -card{i}._w / 2 + 24, y: -card{i}._h / 2 + 84 + {j} * 34, size: 14, "
            f"font: MONO, fill: {('HOT' if j == card.get('hot') else 'COL.chalk')} }});\n      "
            for j, t in enumerate(lines))
        hot = card.get("hot", 0)
        cards.append(
            f"const card{i} = paperCard(p, {{ x: {cxs[i]}, y: 430, w: 440, h: 440, t0: {0.8 + i * .2} }});\n"
            f"    T(card{i}, {js(card['title'])}, {{ x: -card{i}._w / 2 + 24, y: -card{i}._h / 2 + 38, size: 18, font: SER, fill: SOFT }});\n"
            f"    {code_js}\n"
            f"    const u{i} = path(card{i}, 'M-196 {-136 + hot * 34 + 16} H196', {{ stroke: HOT, 'stroke-width': 2.2 }}, {{ d: 0 }});\n"
            f"    draw(u{i}, m('c{i + 1}') - .2, .5);\n    ")
    deep_cards = []
    for i, (label, desc) in enumerate(dp["cards"]):
        dl = "".join(
            f"T(dc{i}, {js(x)}, {{ x: -dc{i}._w / 2 + 26, y: -dc{i}._h / 2 + 96 + {j} * 32, size: 16, font: SER, fill: COL.chalk }});\n      "
            for j, x in enumerate(desc.split("\n")))
        deep_cards.append(
            f"const dc{i} = paperCard(p, {{ x: {cxs[i]}, y: 440, w: 440, h: 400, t0: m('d{i + 1}') - .3 }});\n"
            f"    T(dc{i}, {js(label)}, {{ x: -dc{i}._w / 2 + 26, y: -dc{i}._h / 2 + 42, size: 20, font: MONO, fill: HOT, weight: 600 }});\n"
            f"    {dl}\n")
    cmd = "".join(
        f"typeText(g, {js(x)}, {{ x: -g._w / 2 + 32, y: -g._h / 2 + 82 + {i} * 34, size: 20, t0: {3.0 + i * 1.6}, t1: {4.6 + i * 1.6} }});\n    "
        for i, x in enumerate(e["command"]))
    return f"""<!doctype html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(spec["title"])}</title>
<link rel="stylesheet" href="../../lib/engine.css">
<link rel="expect" href="#bar" blocking="render">
</head>
<body>
<!-- {h(spec["title"])} — {h(spec["module"])} 演示片。纸面技术笔记。 -->
<script src="../../lib/engine.js"></script>
<script src="../../lib/film.js"></script>
<script src="audio/zh/timings.js"></script>
<script src="../img/art.js"></script>
<script>
'use strict';
const CHAPTER = {{ number: 1, title: {js(spec["title"])}, minutes: 2, language: 'zh', lead: false }};
const OPEN_PRE = 5.0;

const BEATS = [
  ['open', '片头', (m, D) => {{
    const p = panel(0);
    ruled(p);
    const t = key(p, {js(spec["title"])}, 800, 292, .7, {{ size: 82 }});
    const sub = T(p, {js(spec["subtitle"])}, {{ x: 800, y: 348, size: 22, font: SER, fill: SOFT, anchor: 'middle', o: 0 }});
    show(sub, 1.2, .6);
    hide(t, m('hook') - 1.0, .6); hide(sub, m('hook') - 1.0, .6);

    const row = G(p, {{ x: 800, y: 72, o: 0 }});
    for (let i = 0; i < 25; i++) {{
      const x = -624 + i * 52;
      mk('line', {{ x1: x, y1: -14, x2: x, y2: 14, stroke: i === {spec["scale"]} ? HOT : COL.faint, 'stroke-width': i === {spec["scale"]} ? 5 : 2.4 }}, row);
      T(row, String(i + 1).padStart(2, '0'), {{ x, y: 36, size: 15, font: MONO, fill: i === {spec["scale"]} ? HOT : COL.dim, anchor: 'middle' }});
    }}
    tw(row, {{ o: 1 }}, m('hook') - .9, .7, out);
    const rl = T(p, {js("01 —— " + spec["num"] + " · 同一个循环")}, {{ x: 800, y: 132, size: 21, font: SER, fill: SOFT, anchor: 'middle', o: 0 }});
    show(rl, m('hook') - .6, .6);

    const card = paperCard(p, {{ x: 800, y: 450, w: 760, h: 300, t0: .9 }});
    T(card, {js(o["cardTitle"])}, {{ x: -card._w / 2 + 30, y: -card._h / 2 + 42, size: 24, font: MONO, fill: COL.chalk, weight: 600 }});
    {open_lines}
    const st = stamp(p, {js(o["stamp"])}, 1200, 620, m('hook') + .4);
  }}, {{ pre: OPEN_PRE }}],

  ['flow', '机制', (m, D) => {{
    const p = panel(0);
    ruled(p);
    const hd = T(p, {js(f["title"])}, {{ x: 800, y: 142, size: 24, font: SER, fill: SOFT, anchor: 'middle', o: 0 }});
    show(hd, .8, .6);
    {''.join(boxes)}
    tag(p, {js(f["tag"])}, 800, 654, m('d') + .7, {{ anchor: 'middle', size: 19, fill: HOT }});
  }}, {{ pre: 1.0 }}],

  ['deep', '深入', (m, D) => {{
    const p = panel(0);
    ruled(p);
    const hd = T(p, {js(dp["title"])}, {{ x: 800, y: 160, size: 24, font: SER, fill: SOFT, anchor: 'middle', o: 0 }});
    show(hd, .8, .6);
    {''.join(deep_cards)}
    tag(p, {js(dp["tag"])}, 800, 654, m('d3') + .6, {{ anchor: 'middle', size: 19, fill: HOT }});
  }}, {{ pre: 1.0 }}],

  ['run', '运行', (m, D) => {{
    const p = panel(0);
    ruled(p);
    const g = term(p, {{ x: 560, y: 430, w: 900, h: 470, t0: .8, title: {js(r["termTitle"])} }});
    const X = -g._w / 2 + 26, Y = i => -g._h / 2 + 72 + i * 36;
    const line = (s, i, t0, t1, fill) => typeText(g, s, {{ x: X, y: Y(i), size: 15, fill, t0, t1 }});
    {''.join(term_lines)}
    const card = paperCard(p, {{ x: 1270, y: 430, w: 440, h: 470, t0: 1.0 }});
    T(card, {js(r["cardTitle"])}, {{ x: -card._w / 2 + 24, y: -card._h / 2 + 40, size: 21, font: MONO, fill: COL.chalk, weight: 600 }});
    {''.join(rows)}
    stamp(g, {js(r["stamp"])}, g._w / 2 - 220, g._h / 2 - 40, 1.0 + {len(r["lines"])} * 1.05 + .6, {{ size: 17 }});
    tag(p, {js(r["tag"])}, 800, 92, m('out') + .4, {{ anchor: 'middle', size: 16, fill: COL.dim }});
  }}, {{ pre: 1.0 }}],

  ['code', '代码', (m, D) => {{
    const p = panel(0);
    ruled(p);
    {''.join(cards)}
    tag(p, {js(c["note"])}, 800, 160, m('c3') + .6, {{ anchor: 'middle', size: 18, fill: HOT }});
  }}, {{ pre: 1.0 }}],

  ['end', '尾声', (m, D) => {{
    const p = panel(0);
    ruled(p);
    key(p, {js(spec["title"])}, 800, 270, .7, {{ size: 82 }});
    tag(p, {js(spec["subtitle"])}, 800, 326, 1.4, {{ anchor: 'middle', size: 21 }});
    const g = term(p, {{ x: 800, y: 468, w: 1240, h: 150, t0: 2.2, title: 'bash' }});
    {cmd}
    tag(p, {js(e["next"])}, 800, 658, m('end') + 1.6, {{ anchor: 'middle', size: 20, fill: HOT }});
  }}, {{ pre: .8, minDur: 11.0 }}],
].map(([id, title, run, extra]) => ({{ id, title, run, ...extra }}));

window.MUSIC_UP_IN_PRE = ['open'];
window.MUSIC_OFF = {{ end: t => t > Math.max(1, (TIMINGS.end?.dur ?? 10) - 3) }};
music('../../audio/bgm/part1.mp3', ['open', 'flow', 'deep', 'run', 'code', 'end'], .32, 3);

Promise.all(['600 40px Oswald', '500 40px Oswald', 'italic 400 40px "EB Garamond"', '400 40px "EB Garamond"']
  .map(f => document.fonts.load(f))).then(boot);
</script>
</body>
</html>"""


def cover_html(spec):
    e = spec["end"]
    return f"""<!doctype html>
<html lang="zh">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(spec["title"])}</title>
<meta name="description" content="{h(spec["lede"])}">
<link rel="stylesheet" href="../lib/book.css">
<style>
  :root {{ --ink: #26221b; --soft: #6e6456; --paper: #f2ead8; --card: #fffaf0; --line: #d8cbb1; --accent: #b23a26;
    --on-ink: #fff6e0; --ink-hover: #4a3826; --shadow: #4a33182e; --select: #b23a2633;
    --ui: "Avenir Next", "Segoe UI", "Helvetica Neue", Arial, sans-serif; --serif: "Iowan Old Style", Palatino, Georgia, serif; color-scheme: light; }}
  * {{ box-sizing: border-box; }}
  html, body {{ overflow-x: clip; }}
  body {{ margin: 0; background: var(--paper); color: var(--ink); font: 18px/1.6 var(--ui); }}
  ::selection {{ background: var(--select); }}
  a {{ color: var(--accent); }}
  a:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 3px; border-radius: 4px; }}
  h1, h2 {{ text-wrap: balance; overflow-wrap: break-word; min-width: 0; }} p {{ text-wrap: pretty; }}
  .hero {{ display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr); gap: 40px; align-items: center; max-width: 1180px; margin: 0 auto; padding: 48px 24px 40px; }}
  .cover {{ display: block; border-radius: 10px; }}
  .cover img {{ display: block; width: 100%; height: auto; border-radius: 10px; box-shadow: 0 14px 40px var(--shadow); }}
  h1 {{ margin: 0 0 8px; font: 700 clamp(34px, 4.6vw, 56px)/1.05 var(--serif); }}
  .lede {{ margin: 0; font-size: 20px; color: var(--soft); }}
  .action {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; margin: 24px 0 0; color: var(--soft); font-size: 16px; }}
  .watch {{ display: inline-flex; align-items: center; gap: 10px; padding: 14px 26px; border-radius: 99px; background: var(--ink); color: var(--on-ink); font-weight: 600; text-decoration: none; white-space: nowrap; }}
  .watch:hover {{ background: var(--ink-hover); }}
  .seen {{ color: var(--accent); font-style: normal; }}
  main {{ max-width: 1180px; margin: 0 auto; padding: 8px 24px 80px; }}
  .credits {{ max-width: 1180px; margin: 0 auto; padding: 8px 24px 70px; color: var(--soft); font-size: 15px; line-height: 1.6; }}
  .credits h3 {{ margin: 18px 0 6px; font-size: 14px; letter-spacing: .04em; text-transform: uppercase; color: var(--ink); }}
  .credits ul {{ margin: 0; padding-left: 18px; columns: 2 340px; }}
</style>
</head>
<body>
<header class="hero">
  <a class="cover" href="ch01/" tabindex="-1"><img src="img/cover.webp" width="1400" height="788" alt="{h(spec["alt"])}"></a>
  <div>
    <h1>{h(spec["title"])}</h1>
    <p class="lede">{h(spec["lede"])}</p>
    <p class="action"><a class="watch" href="ch01/"><svg viewBox="0 0 11 13" aria-hidden="true"><path d="M0 0l11 6.5L0 13z"/></svg>观看影片</a>
      <span>约 2 分半</span> <em class="seen" id="seen" hidden>✓ 已看</em></p>
  </div>
</header>
<main></main>
<section class="credits" id="credits">
  <h2>Sources and credits</h2>
  <p>{h(spec["credits"])}</p>
  <h3>Music</h3>
  <ul>
    <li><a href="https://commons.wikimedia.org/wiki/File:Bach_Cello_Suite_1_Prelude_(BWV_1007)_Played_by_Chris.ogg">Bach Cello Suite 1 Prelude (BWV 1007) Played by Chris</a>, Fopseh, Own work, <a href="http://creativecommons.org/publicdomain/zero/1.0/deed.en">CC0</a></li>
  </ul>
</section>
<script>
'use strict';
const key = getComputedStyle(document.documentElement).getPropertyValue('--progress-key').trim().replace(/^["']|["']$/g, '')
  || 'animebook:progress:' + new URL('.', location.href).pathname;
let done = [];
try {{ done = JSON.parse(localStorage.getItem(key) || '{{}}').done || []; }} catch {{}}
if (done.includes(1)) document.getElementById('seen').hidden = false;
</script>
</body>
</html>"""


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    spec = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    slug = spec["slug"]
    (ROOT / "content" / slug / "ch01").mkdir(parents=True, exist_ok=True)
    (ROOT / "books" / slug).mkdir(parents=True, exist_ok=True)
    (ROOT / "site" / slug / "ch01").mkdir(parents=True, exist_ok=True)
    (ROOT / "site" / slug / "img").mkdir(parents=True, exist_ok=True)
    (ROOT / "content" / slug / "ch01" / "narration.zh.json").write_text(
        json.dumps(narration(spec), ensure_ascii=False, indent=2), encoding="utf-8")
    (ROOT / "books" / slug / "style.json").write_text(
        json.dumps(style(spec), ensure_ascii=False, indent=2), encoding="utf-8")
    (ROOT / "books" / slug / "storyboard.md").write_text(storyboard(spec), encoding="utf-8")
    (ROOT / "site" / slug / "ch01" / "index.html").write_text(chapter_html(spec), encoding="utf-8")
    (ROOT / "site" / slug / "index.html").write_text(cover_html(spec), encoding="utf-8")
    print("wrote", slug)


if __name__ == "__main__":
    main()