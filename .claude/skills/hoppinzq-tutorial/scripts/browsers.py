"""脚本启动哪一个 Chromium：Playwright 自带的，还是 $CHROME 指定的那个。

    from browsers import answers, exe, firefox
    b = await p.chromium.launch(**exe())       # 或 sync_api
    b = await p.firefox.launch(**firefox())    # 不用点击也能放出声音
    answers(f"{url}{chapter}/")                # 打开之前调用：服务器或路径错了就给出直白的提示并停止
    missing(pg, errs.append)                   # 页面请求过而服务器缺少的每个文件，按它的 URL 报告
    await pg.evaluate(IMAGES_READY)            # 截图之前：舞台上的每张图都已加载并解码

在 Playwright 自带构建跑不起来的地方（某些 Linux 发行版），把 CHROME 设为已安装的 Chrome、Chromium、Brave 或 Edge，
例如 CHROME=/snap/bin/brave。这样的浏览器还会带上无头页面在那里需要的参数：不用沙箱（容器里）、共享内存回退，以及
不用点击就能出声（书要放音频）。不设置时什么都不变，所以一台机器上的评审和另一台的一致。
"""
import os, sys, urllib.error, urllib.request

INSTALL = "uv run --with playwright playwright install chromium firefox"


def _no_browser(kind, e, tb):
    """Every script here imports this file, so one hook turns Playwright's long traceback for a browser it has not
    downloaded yet into the command that downloads it."""
    if "Executable doesn't exist" in str(e):
        at = next((ln.split(" at ", 1)[1] for ln in str(e).splitlines() if "Executable doesn't exist at" in ln), "?")
        sys.stderr.write(f"没有安装 Playwright 的浏览器（找不到 {at}）。\n安装它：{INSTALL}\n"
                         "或者把 CHROME 设为已安装的 Chrome、Chromium、Brave 或 Edge，供 Chromium 那几轮使用。\n")
        return   # the exit status stays 1, as for any uncaught error
    _prev(kind, e, tb)


_prev, sys.excepthook = sys.excepthook, _no_browser   # chained: tts.py's hook names a missing ffmpeg

ARGS = ["--no-sandbox", "--disable-dev-shm-usage", "--autoplay-policy=no-user-gesture-required"]


def exe():
    """kwargs for p.chromium.launch(...): $CHROME with its flags, or {} for Playwright's bundled browser."""
    path = os.environ.get("CHROME")
    return {"executable_path": path, "args": ARGS} if path else {}


def firefox():
    """kwargs for p.firefox.launch(...): sound plays without a click, as the books need."""
    return {"firefox_user_prefs": {"media.autoplay.default": 0}}


# Chromium's console line for a missing file names no file; missing() names it, so this line is dropped
LOAD_FAILED = "Failed to load resource"
# Waits (up to 5 s) until every picture on the stage is loaded and decoded: a set's <image> on a busy machine would
# otherwise be shot before it is drawn. An SVG <image> has no decode() everywhere, so its file is decoded by an Image
IMAGES_READY = r"""() => Promise.race([new Promise(r => setTimeout(r, 5000)), Promise.all(
  [...document.querySelectorAll('#stage image, #stage img')].map(e => {
    const src = e.currentSrc || e.getAttribute('href') || e.getAttribute('xlink:href');
    if (!src) return;
    const im = new Image(); im.src = new URL(src, document.baseURI).href;
    return im.decode().catch(() => {});
  }))])"""


# A page with no BEATS is not a beat chapter: an explorable map (the explore kit) runs on its own clock, with nothing to seek
NO_BEATS = "typeof BEATS === 'undefined'"
NOT_BEATS = ("{url}：没有 BEATS，所以不是 beat 章节{explore}；check.py、shot.py 和 perf.py 都要跳转 beat，无法在它上面运行。"
             "可探索地图用 explore.py check、shots 和 perf 检查（references/explore/explore.md）")


async def not_beats(pg, url, errs=()):
    """The message for a page with no BEATS, or None for a beat chapter. errs: the page errors caught at load; a page
    that stopped at load (a clash with an engine global, a syntax error) has no BEATS either, and its first error is
    the one to name, not the missing BEATS that follows from it."""
    if not await pg.evaluate(NO_BEATS):
        return None
    if errs:
        return (f"{url}：页面在加载时就停了，所以没有 BEATS。它的页面错误如下，按出现先后：\n  "
                + "\n  ".join(dict.fromkeys(map(str, errs))))
    explore = await pg.evaluate("!!window.MAP")
    return NOT_BEATS.format(url=url, explore="（它有 window.MAP：是一张可探索地图）" if explore else "")


def missing(pg, sink):
    """Report each request the server answers with 400 or more as 'missing file (404): URL' to sink. check.py and
    shot.py both use it, so a missing file reads the same in both and counts as an error in both."""
    pg.on("response", lambda r: r.status >= 400 and not r.url.endswith("/favicon.ico")
          and sink(f"缺少的文件 ({r.status})：{r.url}"))


def answers(url):
    """Stop with a plain message unless url answers 200: another tree's server on the port, or a wrong book path, would
    otherwise surface later as an unrelated page error (ReferenceError: SW is not defined)."""
    try:
        urllib.request.urlopen(url, timeout=10).close()
    except urllib.error.HTTPError as e:
        # the book answers but not the chapter: a chapter name that is not in the book, not a wrong server
        parts = url.split("?")[0].removesuffix("index.html").rstrip("/").rsplit("/", 1)
        if e.code == 404 and len(parts) == 2 and parts[0].count("/") > 2 and _ok(parts[0] + "/"):
            sys.exit(f"{url} 返回 404，但 {parts[0]}/ 能访问：这本书没有 {parts[1]}（章节名就是它的文件夹名 chNN）")
        sys.exit(f"{url} 返回 {e.code}：那个端口上的服务器提供的是这本书的 site 吗？（serve.py PORT site）")
    except OSError as e:
        sys.exit(f"{url} 没有响应（{getattr(e, 'reason', e)}）：用 serve.py PORT site 启动预览")


def _ok(url):
    try:
        urllib.request.urlopen(url, timeout=10).close(); return True
    except OSError:
        return False
