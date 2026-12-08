# -*- coding: utf-8 -*-
import re
from pathlib import Path

root = Path(r"D:/myProject/github/hoppinai-agent/tutorial-lab/agent-01-baseloop-tutorial/app/public/films").resolve()


def stat(d):
    p = root / d
    fs = [x for x in p.rglob("*") if x.is_file()]
    return len(fs), sum(x.stat().st_size for x in fs)


for d in ["agent-01-baseloop", "lib", "audio", "audio/bgm"]:
    n, s = stat(d)
    print(f"{d}: files={n} bytes={s} ({s/1024/1024:.2f} MiB)")

missing = []
seen_css = set()


def check_file(p, ref):
    if not p.is_file():
        missing.append((str(p), ref))
    return p


def scan_css(p, ref):
    p = check_file(p, ref)
    if not p.is_file() or p.suffix.lower() != ".css" or p in seen_css:
        return
    seen_css.add(p)
    text = p.read_text(encoding="utf-8", errors="replace")
    for u in re.findall(r"url\(([^)]+)\)", text):
        u = u.strip().strip("'\"")
        u = re.split(r"[?#]", u, 1)[0]
        if not u or u.startswith(("#", "?", "//", "/")) or re.match(r"^[a-z][a-z0-9+.-]*:", u, re.I):
            continue
        scan_css((p.parent / u.replace("\\", "/")).resolve(), u)


for html in ["agent-01-baseloop/ch01/index.html", "agent-01-baseloop/index.html"]:
    hp = (root / html).resolve()
    base = hp.parent
    text = hp.read_text(encoding="utf-8")
    refs = re.findall(r"(?:src|href)=[\"']([^\"']+)", text)
    rel = [r for r in refs if r and not r.startswith(("#", "?", "//", "/"))
           and not re.match(r"^[a-z][a-z0-9+.-]*:", r, re.I)]
    print(html, "relative refs", len(rel))
    for r in rel:
        if "${" in r:
            print("  dynamic/template (skipped):", r)
            continue
        p = (base / r.replace("\\", "/")).resolve()
        if p.is_dir():
            print("  dir ok:", r, "->", p.name or "films/")
        elif p.suffix.lower() == ".css":
            print("  file ok:", r)
            scan_css(p, r)
        else:
            check_file(p, r)
            print("  file", "ok:" if p.is_file() else "MISSING:", r)
    for m in re.findall(r"music\(\s*['\"]([^'\"]+)", text):
        check_file((base / m).resolve(), "music(" + m + ")")
        print("  music", "ok:" if (base / m).resolve().is_file() else "MISSING:", m)

print("missing", len(missing))
for p, r in missing:
    print("MISSING", r, "->", p)
ch01 = (root / "agent-01-baseloop/ch01/index.html").read_text(encoding="utf-8")
series = (root / "agent-01-baseloop/index.html").read_text(encoding="utf-8")
print("bridge tags ch01", ch01.count("embed-bridge.js"))
print("bridge tags series", series.count("embed-bridge.js"))