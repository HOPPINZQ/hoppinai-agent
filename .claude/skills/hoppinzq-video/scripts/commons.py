#!/usr/bin/env python3
"""从 Wikimedia Commons 取公有领域图片与音乐录音：搜索、预览、下载并做许可检查。

    python3 commons.py search "ship of fools engraving" [-n 12]               # OK/XX、尺寸、[许可]、标题
    python3 commons.py search "La Folia" --audio [-n 15]                       # OK/XX、时长、[许可]、标题 | 艺术家
    python3 commons.py preview "File:A.jpg" "File:B.jpg" --out books/<book>/art/preview   # 700 px 缩略图，0.jpg、1.jpg ...
    python3 commons.py get "File:Title.jpg" bosch.jpg --out books/<book>/art/found [--page 3]
    python3 commons.py get "File:Title.ogg" m1-folia --audio --out books/<book>/music   # 会自动补上文件的扩展名
    python3 commons.py credits site/<book>/index.html books/<book>/art/found/SOURCES.tsv books/<book>/music/SOURCES.tsv

只下载公有领域（public domain）与 CC0 的文件：许可（Commons 的 LicenseShortName）必须以 "public domain"、
"cc0" 或 "pd" 开头（PDM-owner 也算），否则脚本拒绝。CC BY 等需要署名的许可不在自动下载之列：它们要求把
作者写在成品里，必须人工核对，不能当作可随便使用的素材。带限制（商标、肖像权）的文件仍会下载，但会给出
警告：可以自由复制，不等于可以展示某个标志或某个在世的人。每次下载都会向来源日志写一行（--sources，默认
OUT/SOURCES.tsv，带表头；同名文件的新下载会替换旧行）：文件、Commons 标题（及页码）、许可、作者（或来源）、
文件页 URL、限制、致谢对象（常是收藏机构）、许可 URL、作品年代。日志里的 URL 不带查询串（下载链接的
payment_id 或 sig 会随据此生成的致谢一起发布出去），日期会去掉 Commons 隐藏的 Wikidata 编码。Commons 只提供
标准宽度：1920 px 以内的 JPEG、PNG、GIF 与 WebP 给原图，更宽的给 1920 px 渲染图；SVG、DjVu 与 PDF 给
1920 px 渲染图（--page 选择扫描件的一页），TIFF 给它拥有的最大标准宽度（1500 px 的 TIFF 取 1280 px）。名字的
扩展名必须与实际提供的格式一致（SVG 用 .png；留空则自动补上）。录音给原始文件。预览（小缩略图）跳过许可
检查：它们只用于挑选，不用于成片。

credits 从来源日志在系列页上写出片子的"来源与致谢"一节：一个日志一个列表（图片列表用 Pictures，录音日志用
Music；LOG=标题 可命名），一行一条（标题链到来源、作者、许可链到条款）。首次运行会在 </main> 之后加上这一节、
在 </style> 之前加上样式，并留一段要手写的说明（旁白的事实依据、配音、字体）；之后只重写列表，所以每次
下载后重跑它。不带日志运行则只加空的一节（new_book.py 为纪录片这么做）。

录音：一首曲子可能已有几百年，而它的某次录音仍受保护。Commons 按欧盟规则把一些 1950–60 年代的录音
（Karajan、Walter）标为公有领域；在美国它们保护到 2067 年，所以要避开。安全的有：表演者自己发布的录音
（PDM-owner、CC0）、Musopen，以及美国政府乐队的录音（美国海军陆战队乐队、空军乐队）。
"""
import argparse, html, json, os, re, subprocess, sys, urllib.error, urllib.parse, urllib.request

API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "papermorph/1.0 (https://github.com/DozenTwelve/Papermorph)"}   # Commons asks for a contact


def api(**p):
    p.update(format="json", action="query")
    return json.load(urllib.request.urlopen(urllib.request.Request(API + "?" + urllib.parse.urlencode(p), headers=UA), timeout=60))


def fetch(url, path, timeout=120):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        data = r.read()   # all of it first: a broken download leaves no half file
    with open(path, "wb") as f:
        f.write(data)


ok = lambda lic: bool(re.match(r"(public domain|cc0|pd)", lic.strip(), re.I))
licence = lambda ii: ii.get("extmetadata", {}).get("LicenseShortName", {}).get("value", "?")
meta = lambda ii, k: ii.get("extmetadata", {}).get(k, {}).get("value", "")
strip = lambda s, n=70: tidy(re.sub(r" (?=[,.;:])", "", " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s or "")).split())))[:n]


def tidy(s):
    """A sources-log field fit to publish: a URL's query and fragment cut (a download link's payment_id or sig), and
    Commons' hidden Wikidata date code dropped ("1924 date QS:P571,+1924-00-00T00:00:00Z/9" -> "1924")."""
    s = re.sub(r"(https?://[^\s?#]+)[?#]\S*", r"\1", s)
    return re.sub(r"\s*(?:date\s+)?QS:P\d+\S*", "", s).strip()
IMG = dict(prop="imageinfo", iiprop="url|size|extmetadata|mime", iiurlwidth=1920)
AUD = dict(prop="imageinfo", iiprop="url|size|extmetadata|mime|mediatype")
RAW = ("image/jpeg", "image/png", "image/gif", "image/webp")   # served as the original up to 1920 px
VECTOR = ("image/svg+xml", "image/vnd.djvu", "application/pdf")   # rendered at 1920 px whatever their nominal size
HEAD = "file\ttitle\tlicence\tauthor\tsource\trestrictions\tcredit\tlicence url\tdate\n"   # the sources log's columns
NOTE = "（公有领域的曲子不等于公有领域的录音：核对演奏者与年份，见 --help）"


def search(q, n, audio):
    d = api(generator="search", gsrsearch=q + (" filetype:audio" if audio else ""), gsrnamespace=6, gsrlimit=n or (15 if audio else 12), **(AUD if audio else IMG))
    pages = [p for p in d.get("query", {}).get("pages", {}).values() if p.get("imageinfo")]
    if not pages:
        print("没有结果")
    for p in sorted(pages, key=lambda p: p.get("index", 0)):
        ii = p["imageinfo"][0]; lic = licence(ii); tag = "OK" if ok(lic) else "XX"
        if audio:
            print(f"{tag} {ii.get('duration', 0):6.0f} 秒 [{lic}] {p['title']} | {strip(meta(ii, 'Artist'))}")
        else:
            print(f"{tag} {ii['width']}x{ii['height']} [{lic}] {p['title']}{' (' + meta(ii, 'Restrictions') + ')' if meta(ii, 'Restrictions') else ''}")
    if audio:
        print(NOTE, file=sys.stderr)


def get(title, name, out, sources, page, audio):
    params = AUD if audio else dict(IMG, iiurlparam=f"page{page}-1920px") if page else IMG
    p = next(iter(api(titles=title, **params)["query"]["pages"].values()))
    if not p.get("imageinfo"):
        sys.exit(f"没有这个文件：{title}")
    ii = p["imageinfo"][0]; lic = licence(ii); mime = ii.get("mime", "?")
    if not ok(lic):
        sys.exit(f"拒绝许可 {lic}：只接受公有领域、CC0 或 PD；CC BY 等需要署名的许可不能自动使用")
    if audio and ii.get("mediatype") != "AUDIO":
        sys.exit(f"{title} 是 {mime}，不是录音")
    if not audio and not (mime in RAW or mime in VECTOR or mime == "image/tiff"):
        sys.exit(f"{title} 是 {mime}，不是图片" + ("（是录音？加上 --audio）" if ii.get("mediatype") == "AUDIO" else ""))
    if audio:
        url = ii["url"]
    elif mime in RAW and ii["width"] <= 1920 and not page:
        url = ii["url"]
    elif not ii.get("thumburl"):
        sys.exit(f"Commons 没有提供 {title} 的渲染图")
    else:   # the API's thumb width is unreliable (a PDF page came at 500 px): ask for 1920 px where it can be drawn
        url = ii["thumburl"]
        if mime in VECTOR:
            url = re.sub(r"/((?:lossy-|lossless-)?page\d+-)?\d+px-(?=[^/]*$)", r"/\g<1>1920px-", url, 1)
    ext = os.path.splitext(urllib.parse.urlparse(url).path)[1].lower().replace(".jpeg", ".jpg")
    base, want = os.path.splitext(name)
    if audio or not want:
        name += ext
    elif want.lower().replace(".jpeg", ".jpg") != ext:
        sys.exit(f"Commons 提供 {title} 的格式是 {ext}：请命名为 {base}{ext}")
    rights = meta(ii, "Restrictions")
    if rights:
        print(f"警告 {title} 带限制（{rights}）：许可只覆盖版权；不要把它当作品牌或某人的代言来展示", file=sys.stderr)
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, name)
    fetch(url, path, 300 if audio else 120)
    log = sources or os.path.join(out, "SOURCES.tsv")
    rows = [l for l in open(log, encoding="utf-8")] if os.path.exists(log) else []
    rows = [HEAD] + [l for l in rows if l.split("\t", 1)[0] not in (name, "file")]   # a new download of a name replaces its row
    rows.append("\t".join([name, p["title"] + (f" (page {page})" if page else ""), lic,
                           strip(meta(ii, "Artist") or meta(ii, "Credit"), 200) or "?", tidy(ii.get("descriptionurl", "")), rights,
                           strip(meta(ii, "Credit"), 200), meta(ii, "LicenseUrl"), strip(meta(ii, "DateTimeOriginal"), 60)]) + "\n")
    with open(log, "w", encoding="utf-8") as f:
        f.writelines(rows)
    if audio:
        print("已保存", path, lic, url); print(NOTE, file=sys.stderr)
    else:   # the saved file's own size (ffprobe reads pictures too)
        wh = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", path],
                            capture_output=True, text=True).stdout.strip()
        print("已保存", path, wh or "?", lic, url)


def preview(titles, out):
    os.makedirs(out, exist_ok=True)
    for i, t in enumerate(titles):
        ii = (next(iter(api(titles=t, prop="imageinfo", iiprop="url|mime", iiurlwidth=700)["query"]["pages"].values())).get("imageinfo") or [{}])[0]
        if not ii.get("thumburl") or not (ii["mime"] in RAW or ii["mime"] in VECTOR or ii["mime"] == "image/tiff"):
            print("没有图片：", t, file=sys.stderr); continue
        fn = os.path.join(out, f"{i}.jpg"); fetch(ii["thumburl"], fn); print(fn, t)


CREDITS_CSS = """  .credits { max-width: 1180px; margin: 0 auto; padding: 8px 24px 70px; color: var(--soft); font-size: 15px; line-height: 1.6; }
  .credits h3 { margin: 18px 0 6px; font-size: 14px; letter-spacing: .04em; text-transform: uppercase; color: var(--ink); }
  .credits ul { margin: 0; padding-left: 18px; columns: 2 340px; }
"""
CREDITS = """<section class="credits" id="credits">
  <h2>来源与致谢</h2>
  <!-- 手写：旁白的事实依据（films.md 的「核对事实」）、配音、生成的图片 -->
  <p>旁白依据 SOURCES 撰写。配音：VOICE。字体：Oswald 与 EB Garamond（SIL Open Font License，<code>lib/fonts/</code>）。</p>
  <!-- credits lists: commons.py credits 从这里写到结束标记，内容取自 SOURCES.tsv；重跑它，不要手改 -->
  <!-- /credits lists -->
</section>
"""
START, END = "<!-- credits lists:", "<!-- /credits lists -->"


def credits(page, logs):
    """The credits section's lists from the sources logs (see the top of this file)."""
    esc = lambda x: html.escape(x, quote=True)
    link = lambda text, url: f'<a href="{esc(url)}">{esc(text)}</a>' if url.startswith("http") else esc(text)
    out = []
    for arg in logs:
        log, _, head = arg.partition("=")
        if not os.path.exists(log):
            sys.exit(f"credits：没有来源日志 {log}")
        rows = [dict(zip(HEAD.rstrip("\n").split("\t"), l.rstrip("\n").split("\t"))) for l in open(log, encoding="utf-8") if l.strip()]
        rows = [r for r in rows if r.get("file") != "file"]
        if not rows:
            print(f"credits：{log} 没有数据行：不为它生成列表", file=sys.stderr); continue
        audio = all(os.path.splitext(r["file"])[1].lower() in (".ogg", ".oga", ".opus", ".mp3", ".wav", ".flac", ".m4a") for r in rows)
        items = []
        for r in rows:
            title = re.sub(r"^File:", "", r.get("title", "")).strip() or r["file"]
            title = re.sub(r"\.(jpe?g|png|gif|webp|tiff?|svg|djvu|pdf|ogg|oga|opus|mp3|wav|flac|m4a)(?= \(page|$)", "", title, flags=re.I).replace("_", " ")
            who = [x for x in (r.get("author", ""), r.get("credit", "")) if x and x != "?"]
            who = who[:1] + [x for x in who[1:] if x not in who[0]]   # the collection only where it adds to the author
            lic = r.get("licence", "") or "?"
            items.append("    <li>" + ", ".join([link(title, r.get("source", "")), *map(esc, who), link(lic, r.get("licence url", ""))]) + "</li>")
        out.append(f"  <h3>{esc(head or ('音乐' if audio else '图片'))}</h3>\n  <ul>\n" + "\n".join(items) + "\n  </ul>")
    s = open(page, encoding="utf-8").read()
    if START not in s:   # the first run: the section, empty, and its style
        if "</main>" not in s or "</style>" not in s:
            sys.exit(f"credits：{page} 既没有致谢一节，也没有可用来插入的 </main> 与 </style>")
        s = s.replace("</style>", CREDITS_CSS + "</style>", 1).replace("</main>", "</main>\n" + CREDITS.rstrip("\n"), 1)
        print(f"credits：已在 {page} 加上这一节；第一段说明请手写")
    a = s.index(START); a = s.index("-->", a) + 3; b = s.index(END, a)
    s = s[:a] + "\n" + "".join(x + "\n" for x in out) + "  " + s[b:]
    open(page, "w", encoding="utf-8").write(s)
    print(f"credits：{page}：{len(out)} 个列表共 {sum(x.count('<li>') for x in out)} 行")


ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
sub = ap.add_subparsers(dest="cmd", required=True)
s = sub.add_parser("search"); s.add_argument("query", help="搜索词"); s.add_argument("-n", type=int, help="结果数（默认 12，带 --audio 时 15）"); s.add_argument("--audio", action="store_true", help="搜索录音而不是图片")
g = sub.add_parser("get"); g.add_argument("title", help="Commons 标题，例如 File:Title.jpg"); g.add_argument("name", help="保存的文件名"); g.add_argument("--out", required=True, help="保存目录（必填）")
g.add_argument("--sources", help="来源日志（默认 OUT/SOURCES.tsv）"); g.add_argument("--page", help="扫描件的页码"); g.add_argument("--audio", action="store_true", help="下载录音")
v = sub.add_parser("preview"); v.add_argument("titles", nargs="+", help="Commons 标题"); v.add_argument("--out", required=True, help="预览图输出目录（必填）")
c = sub.add_parser("credits"); c.add_argument("page", help="系列页（site/<book>/index.html）")
c.add_argument("logs", nargs="*", help="来源日志，每个写成 LOG 或 LOG=标题")
a = ap.parse_args()
try:
    if a.cmd == "search": search(a.query, a.n, a.audio)
    elif a.cmd == "get": get(a.title, a.name, a.out, a.sources, a.page, a.audio)
    elif a.cmd == "credits": credits(a.page, a.logs)
    else: preview(a.titles, a.out)
except urllib.error.HTTPError as e:
    sys.exit("Commons 限流了；请稍后重试" if e.code == 429 else f"HTTP {e.code} {e.reason}：{e.url}")
except (urllib.error.URLError, TimeoutError) as e:
    sys.exit(f"网络错误：{getattr(e, 'reason', e)}")
