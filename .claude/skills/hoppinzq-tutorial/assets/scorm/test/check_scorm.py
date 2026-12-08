#!/usr/bin/env python3
"""在无头浏览器里对 mock LMS 做一次 SCORM 包的端到端检查。

    uv run --with playwright SKILL/assets/scorm/test/check_scorm.py dist/<book>-scorm2004.zip
    uv run --with playwright SKILL/assets/scorm/test/check_scorm.py dist/<book>-scorm12.zip
    uv run --with playwright SKILL/assets/scorm/test/check_scorm.py --selftest   # 新建一本课文书，两个版本都测

不需要服务器：检查从 zip 与 mock-lms.html 自行应答每个请求，并像许多 LMS 文件服务器那样对目录 URL
返回 404。它检查会话能打开、点章卡能打开该章课文（目录链接被改写）、到达完成卡会把该章上报给 LMS，
以及清掉书的 localStorage 后重新加载能从该章的勾选处恢复。不生成文件。浏览器标签页崩溃时，
检查会说明当时进行到哪一步。

--selftest 在临时目录里用 new_book.py 新建一本课文书（在仓库内运行时用仓库的 engine/），
给它的旁白节拍填入静音计时代替配音，再用 scorm.py 分别按 2004 与 1.2 打包并检查两个包。
"""
import asyncio
import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import urlparse, unquote

from playwright.async_api import async_playwright

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[2] / "scripts"
ORIGIN = "http://lms.hoppinzq-video.test"


class Crashed(Exception):
    pass


async def main(zpath):
    z = zipfile.ZipFile(zpath)
    names = set(z.namelist())
    version = "1.2" if "adlcp_rootv1p2" in z.read("imsmanifest.xml").decode() else "2004"
    cfg = json.loads(z.read("launch.html").decode().split("PAPERMORPH_SCORM_CONFIG = ", 1)[1].split(";\n", 1)[0])
    first = cfg["chapters"][0]["n"]
    errors = []
    step = ["打开 mock LMS"]

    async def answer(route):
        path = unquote(urlparse(route.request.url).path)
        if path == "/mock-lms.html":
            return await route.fulfill(path=HERE / "mock-lms.html")
        name = path.removeprefix("/pkg/")
        if path.startswith("/pkg/") and name in names:
            kind = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".mp3": "audio/mpeg",
                    ".json": "application/json", ".png": "image/png", ".webp": "image/webp", ".svg": "image/svg+xml"}
            return await route.fulfill(body=z.read(name), content_type=kind.get(Path(name).suffix, "application/octet-stream"))
        await route.fulfill(status=404, body="")   # folder URLs included, as on many LMS file servers

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        page = await browser.new_page(viewport={"width": 1600, "height": 960})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and not m.text.startswith("Failed to load resource") and errors.append(m.text))
        page.on("response", lambda r: r.status >= 400 and not r.url.endswith("/favicon.ico") and errors.append(f"{r.status} {r.url}"))
        page.on("crash", lambda _: errors.append(Crashed(step[0])))
        try:
            await steps(page, version, first, step, answer)
        except Exception:
            crash = next((e for e in errors if isinstance(e, Crashed)), None)
            if crash:   # Playwright's own error ("Target crashed") does not say where
                raise Crashed(f"SCORM {version} 失败：浏览器标签页在“{crash}”时崩溃") from None
            raise
        await browser.close()
    assert not errors, errors
    print("通过：没有页面错误")


async def steps(page, version, first, step, answer):
    await page.route(f"{ORIGIN}/**", answer)
    await page.goto(f"{ORIGIN}/mock-lms.html?pkg=pkg&v={version}&reset")

    book = lambda: page.frame_locator("#sco").frame_locator("#book")
    await book().locator(".ch").first.wait_for(state="attached")
    log = await page.evaluate("LOG.join('\\n')")
    assert ("Initialize(\"\") -> true" in log) or ("LMSInitialize(\"\") -> true" in log), "会话没有打开"
    print(f"通过：SCORM {version} 会话已打开，目录已显示")

    step[0] = "从封面进入目录（Open the book）"
    await book().locator("#cover .btn.go").click()   # "Open the book", as a learner does
    step[0] = f"从章卡打开第 {first} 章"
    await book().locator(f"#ch{first:02d}").click()
    lesson = None
    for _ in range(100):
        lesson = page.frame(url=lambda u: f"/ch{first:02d}/index.html" in u)
        if lesson and await lesson.evaluate("typeof P === 'object' && typeof BEATS === 'object'"):
            break
        await page.wait_for_timeout(100)
    assert lesson, "章卡没有打开它的课文（目录链接没被改写？）"
    print(f"通过：第 {first} 章通过目录链接打开")

    step[0] = f"把第 {first} 章播放到完成卡"
    await lesson.click("#cover")
    await lesson.evaluate("seek(BEATS.length - 1, false)")
    await page.wait_for_timeout(800)
    cmi = await page.evaluate("CMI")
    state = json.loads(cmi.get("cmi.suspend_data", "{}") or "{}")
    assert first in state.get("done", []), f"没有上报完成：suspend_data {cmi.get('cmi.suspend_data')!r}"
    status = "cmi.objectives.0.completion_status" if version == "2004" else "cmi.objectives.0.status"
    assert cmi.get(status) == "completed", f"objective 0：{cmi.get(status)!r}"
    print(f"通过：完成卡已上报：suspend_data {cmi['cmi.suspend_data']}，objective 0 已完成")

    # Resume must come from the LMS alone, as on another device: clear the book's localStorage first.
    step[0] = "重新加载 LMS 以恢复"
    await page.evaluate("document.getElementById('sco').contentWindow.document.getElementById('book').contentWindow.localStorage.clear()")
    await page.goto(f"{ORIGIN}/mock-lms.html?pkg=pkg&v={version}")
    await book().locator(f"#ch{first:02d}.done").wait_for(state="attached", timeout=10000)
    print("通过：恢复——重新加载后该章的勾选又回来了")


def selftest():
    """A new lesson book with silent timings (3 s a beat, marks spread through it), packaged and checked as both versions."""
    repo = HERE.parents[5]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        # engine.py looks for engine/ in the working folder: run from the repository to test its engine, not a release
        cwd = repo if (repo / "engine" / "engine.js").is_file() else root
        subprocess.run([sys.executable, SCRIPTS / "new_book.py", "lesson", "scormtest", "--lang", "en", "--root", root],
                       cwd=cwd, check=True, stdout=subprocess.DEVNULL)
        beats = json.loads((root / "content/scormtest/ch01/narration.en.json").read_text(encoding="utf-8"))["beats"]
        timings = {}
        for id, text in beats.items():
            marks = re.findall(r"\[\[(\w+)\]\]", text if isinstance(text, str) else text["text"])
            timings[id] = {"dur": 3, "marks": {m: round(3 * (k + 1) / (len(marks) + 1), 2) for k, m in enumerate(marks)},
                           "cues": [], "silent": True}
        audio = root / "site/scormtest/ch01/audio/en"
        audio.mkdir(parents=True, exist_ok=True)
        (audio / "timings.js").write_text("window.TIMINGS = " + json.dumps(timings) + ";\n", encoding="utf-8")
        for version, name in (("2004", "scorm2004"), ("1.2", "scorm12")):
            subprocess.run([sys.executable, SCRIPTS / "scorm.py", root / "site/scormtest", "--version", version,
                            "--out", root / "dist"], check=True, stdout=subprocess.DEVNULL)
            asyncio.run(main(root / f"dist/scormtest-{name}.zip"))


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        target = selftest
    elif len(sys.argv) == 2:
        target = lambda: asyncio.run(main(sys.argv[1]))
    else:
        sys.exit(__doc__)
    try:
        target()
    except Crashed as e:
        sys.exit(str(e))
