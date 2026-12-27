#!/usr/bin/env python3
"""将一本书卷与一组片子编排、搬运并嵌入同一个交付目录。

    python scripts/tutorial.py new   agent-02-tooluse --repo D:/.../hoppinzq-module-agent-02-tooluse --mode both --workdir D:/tmp/tutlab
    python scripts/tutorial.py embed agent-02-tooluse --from D:/.../papermorph/site/agent-02-tooluse --workdir D:/tmp/tutlab/agent-02-tooluse-tutorial
    python scripts/tutorial.py check agent-02-tooluse --workdir ... [--browser]
    python scripts/tutorial.py build agent-02-tooluse --workdir ...
    python scripts/tutorial.py export agent-02-tooluse --workdir ...

工作目录布局（new 生成）：

    <id>-tutorial/
      app/                         hoppinzq-read 阅读器快照；node_modules 装在这里
      app/src/data/imported-books/<id>.book.json
      app/public/films/            片子镜像（入库）
      site/ books/ content/ tools/ 片子制作源与证据
      export/                      可选 MP4
      tutorial.json                唯一 manifest
      .gitignore

embed 是「镜像 + 选择性搬运 + 闭包」：public/films/ 与 site/ 保持同一相对结构，不改写任何
相对路径。唯一改 HTML 的地方是注入 embed-bridge.js；--isolate 是唯一允许改写路径的逃生门。
分幕清单里的 beats[].at 是幕内秒（取该幕的 pre，即旁白开始点），与桥的 seek(beat, t) 口径一致。

只依赖 Python 标准库。浏览器相关的检查通过 `uv run --with playwright` 子进程执行。

app/ 的依赖必须用 `npm install --legacy-peer-deps`：快照里的 esbuild ^0.25.0 与 vite@8
的 peer（^0.27 || ^0.28）冲突，裸 npm install 会 ERESOLVE。package.json 是上游快照，
不在编排器里改；new 只提示，build 在 node_modules 缺失时自己带这个 flag 安装。
"""
import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

SCHEMA = '1.0.0'
SKILL = Path(__file__).resolve().parent.parent
ASSETS = SKILL / 'assets'
SCRIPTS = SKILL / 'scripts'
APP_SNAPSHOT = ASSETS / 'sylvaread-app'
BRIDGE = ASSETS / 'embed-bridge.js'
BRIDGE_NAME = 'embed-bridge.js'
WORKDIR_GITIGNORE = ASSETS / 'workdir.gitignore'

BUILTIN_GITIGNORE = """node_modules/
dist/
export/
tools/ffmpeg/
.DS_Store
*.log
.env*
!.env.example
"""

DEFAULT_GITIGNORE_FALLBACK = BUILTIN_GITIGNORE

# 控制台（Windows 是 GBK）不要相信中文回显；文件本身一律 UTF-8。
def say(*a):
    print(*a)


def warn(*a):
    print('WARN:', *a, file=sys.stderr)


def err(*a):
    print('ERROR:', *a, file=sys.stderr)


def die(msg, code=1):
    err(msg)
    raise SystemExit(code)


# ---------- files ----------

def read_bytes(p):
    return Path(p).read_bytes()


def read_text(p):
    return Path(p).read_text(encoding='utf-8')


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def write_bytes(p, data):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp-' + str(os.getpid()))
    tmp.write_bytes(data)
    os.replace(tmp, p)


def write_text(p, text):
    write_bytes(p, text.encode('utf-8'))


def write_json(p, obj):
    write_text(p, json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def load_json(p):
    return json.loads(read_text(p))


def posix(p):
    return Path(p).resolve().as_posix()


def now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')


def rel_posix(p, root):
    return Path(p).resolve().relative_to(Path(root).resolve()).as_posix()


def tree_files(root):
    root = Path(root)
    return sorted((p for p in root.rglob('*') if p.is_file()), key=lambda p: rel_posix(p, root))


def tree_digest(root):
    h = hashlib.sha256()
    for p in tree_files(root):
        h.update(rel_posix(p, root).encode('utf-8') + b'\0')
        h.update(bytes.fromhex(sha_file(p)))
    return h.hexdigest()


def copy_tree_missing(src, dst):
    """Copy every file under src that is absent under dst. Existing files are never overwritten:
    a rerun must not destroy a book or an app edit."""
    made = 0
    for p in tree_files(src):
        rel = Path(p).relative_to(src)
        target = Path(dst) / rel
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
        made += 1
    return made


# ---------- manifest ----------

def manifest_path(wd):
    return Path(wd) / 'tutorial.json'


def load_manifest(wd):
    p = manifest_path(wd)
    if not p.is_file():
        die(f'{p} 不存在：先用 tutorial.py new 建工作目录')
    return load_json(p)


def save_manifest(wd, man):
    write_json(manifest_path(wd), man)


def repo_head(repo):
    try:
        r = subprocess.run(['git', '-C', str(repo), 'rev-parse', 'HEAD'],
                           capture_output=True, text=True, encoding='utf-8', errors='replace')
        return r.stdout.strip() or None if r.returncode == 0 else None
    except OSError:
        return None


def app_state(wd, prev=None):
    app = Path(wd) / 'app'
    return {
        'dir': 'app',
        'port': 3000,
        'depsInstalled': (app / 'node_modules').is_dir(),
        'build': (prev or {}).get('build') or {'status': 'not-built'},
    }


def resolve_workdir(a, for_new=False):
    base = Path(getattr(a, 'workdir', '.') or '.').expanduser().resolve()
    if for_new:
        if base.name.endswith('-tutorial') or (base / 'tutorial.json').is_file():
            return base
        return base / f'{a.name}-tutorial'
    if (base / 'tutorial.json').is_file():
        return base
    alt = base / f'{a.name}-tutorial'
    if (alt / 'tutorial.json').is_file():
        return alt
    die(f'{base} 里没有 tutorial.json；用 tutorial.py new {a.name} 建工作目录')


# ---------- child environment ----------

def child_env():
    env = os.environ.copy()
    env['PYTHONIOENCODING'] = 'utf-8'
    env.setdefault('UV_INDEX_URL', 'https://pypi.tuna.tsinghua.edu.cn/simple')
    ff = SKILL.parents[2] / 'papermorph' / 'tools' / 'ffmpeg'
    if (ff / 'ffmpeg.exe').is_file() or (ff / 'ffmpeg').is_file():
        # The ffmpeg build this repo uses; the /d/... spelling first, as the skill's Windows notes say.
        parts = [ff.as_posix()]
        if os.name == 'nt':
            parts.append(str(ff))
        env['PATH'] = os.pathsep.join(parts + [env.get('PATH', '')])
    if not env.get('CHROME'):
        for cand in (
            Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'),
            Path(r'C:\Program Files\Microsoft\Edge\Application\msedge.exe'),
            Path(r'C:\Program Files\Google\Chrome\Application\chrome.exe'),
        ):
            if cand.is_file():
                env['CHROME'] = str(cand)
                break
    return env


def run(cmd, cwd=None, env=None, timeout=1800):
    say('$', ' '.join(str(x) for x in cmd))
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env or child_env(),
                          capture_output=True, text=True, encoding='utf-8', errors='replace',
                          timeout=timeout)


def print_child(r, tail=80):
    out = ((r.stdout or '') + (r.stderr or '')).rstrip()
    if not out:
        return
    lines = out.splitlines()
    if len(lines) > tail:
        print('\n'.join(lines[:tail // 2] + [f'... 省略 {len(lines) - tail} 行 ...'] + lines[-(tail - tail // 2):]))
    else:
        print(out)


def which(tool):
    return shutil.which(tool)


# ---------- tiny HTTP server (same semantics as scripts/serve.py) ----------

class NoStore(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Accept-Ranges', 'bytes')
        super().end_headers()

    def log_message(self, *a):
        pass


def start_server(root, port=0):
    srv = ThreadingHTTPServer(('127.0.0.1', port), lambda *a, **k: NoStore(*a, directory=str(root), **k))
    srv.daemon_threads = True
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, srv.server_address[1]


# ---------- HTML references and closure ----------

SCRIPT_TAG = re.compile(r'<script\b[^>]*\bsrc\s*=\s*["\']([^"\']+)["\'][^>]*>', re.I)
SCRIPT_BLOCK = re.compile(r'<script\b[^>]*>.*?</script>', re.S | re.I)
STYLE_BLOCK = re.compile(r'<style\b[^>]*>(.*?)</style>', re.S | re.I)
STYLE_ATTR = re.compile(r'\bstyle\s*=\s*["\']([^"\']*)["\']', re.I)
ATTR = re.compile(r'\b(?:src|href|poster)\s*=\s*["\']([^"\']+)["\']', re.I)
CSS_URL = re.compile(r"""url\(\s*['"]?([^'")#?]+)""")
# A data: URI can contain its own url(#filter) inside an SVG (contents.css's grain texture does).
# Strip the whole url(data:...) span before looking for files: the inner url is not a local file.
CSS_DATA_URL = re.compile(r"""url\(\s*(['"])data:.*?\1\s*\)""", re.S | re.I)
CSS_DATA_URL_BARE = re.compile(r"""url\(\s*data:[^)]*\)""", re.I)
COMMENT = re.compile(r'<!--.*?-->', re.S)
INLINE_SCRIPT = re.compile(r'<script\b(?![^>]*\bsrc\s*=)[^>]*>(.*?)</script>', re.S | re.I)
MUSIC_CALL = re.compile(r"""\bmusic\(\s*(['"])([^'"]+)\1""")
SFX_CALL = re.compile(r"""\bsfx\([^)]*?,\s*(['"])([\w.-]+)\1\s*[,)]""")
# engine.js does: new URL('volume.js', document.currentScript.src). A static HTML/CSS scan
# cannot see it; missing it makes check.py report films/lib/volume.js 404 on every beat.
NEW_URL = re.compile(r"""new\s+URL\(\s*(['"])([^'"]+)\1\s*,\s*document\.currentScript\.src""")

ENGINE_TAG = re.compile(
    r'(<script\b[^>]*\bsrc\s*=\s*["\'](?:\.\./)+lib/engine\.js["\'][^>]*>\s*</script>)', re.I)
BRIDGE_TAG = re.compile(r'<script\b[^>]*\bsrc\s*=\s*["\'][^"\']*embed-bridge\.js["\'][^>]*>', re.I)


def is_local_ref(ref):
    ref = ref.strip()
    if not ref or ref.startswith('#'):
        return False
    if re.match(r'^[a-z][a-z0-9+.-]*:', ref, re.I) or ref.startswith('//') or ref.startswith('/'):
        return False
    # `${...}`, esc(...) etc. are inline JavaScript, not file references.
    return not any(ch in ref for ch in '${}() \t\r\n')


def html_refs(html):
    """Relative files a page loads or links to. Inline <script> bodies are removed before the
    attribute scan: a series page builds href="${e.ch}/" in a template literal, which is not a
    file and must not become a closure entry."""
    html = COMMENT.sub('', html)
    script_srcs = SCRIPT_TAG.findall(html)
    rest = SCRIPT_BLOCK.sub('', html)
    refs = script_srcs + ATTR.findall(rest)
    css = '\n'.join(STYLE_BLOCK.findall(html) + STYLE_ATTR.findall(html))
    refs += css_url_refs(css)
    out = []
    for r in refs:
        if is_local_ref(r) and r not in out:
            out.append(r)
    return out


def css_url_refs(text):
    """url(...) candidates in CSS, after dropping data: URIs whole (their payload may hold an
    SVG-internal url(#filter), which is not a file reference)."""
    text = CSS_DATA_URL.sub('', text)
    text = CSS_DATA_URL_BARE.sub('', text)
    return CSS_URL.findall(text)


def css_refs(text):
    out = []
    for r in css_url_refs(text):
        if is_local_ref(r) and r not in out:
            out.append(r)
    return out


def inject_bridge(html):
    """Add the bridge after lib/engine.js. Returns (html, added); raises when the page has no
    engine tag at all, because a silent no-op would leave the host waiting for ready forever."""
    if BRIDGE_TAG.search(html):
        return html, False
    m = ENGINE_TAG.search(html)
    if not m:
        raise ValueError('找不到 <script src=".../lib/engine.js"></script> 插入点')
    return html[:m.end()] + '\n<script src="../../embed-bridge.js"></script>' + html[m.end():], True


def isolate_html(html, depth):
    """The only allowed path rewrite. A chapter at depth 1 (ch01/) changes ../../lib/ to
    ../lib/; a page at the book root changes ../lib/ to lib/. lib/ is copied into the book."""
    if depth >= 1:
        return html.replace('../../lib/', '../lib/')
    return html.replace('../lib/', 'lib/')


class Closure:
    def __init__(self, src_book, src_site, isolate=False):
        self.book = Path(src_book).resolve()
        self.site = Path(src_site).resolve()
        self.isolate = isolate
        self.shared = {}          # rel to site root -> source Path
        self.inside_missing = []  # (page rel, ref)

    def add_shared(self, target, why):
        target = target.resolve()
        if self.site not in target.parents and target != self.site:
            raise ValueError(f'{why} 位于站点目录 {self.site} 之外：{target}')
        if not target.is_file():
            raise FileNotFoundError(f'{why} 缺失：{target}')
        rel = target.relative_to(self.site).as_posix()
        if rel in self.shared:
            return
        self.shared[rel] = target
        if target.suffix.lower() == '.css':
            text = target.read_text(encoding='utf-8', errors='replace')
            for ref in css_refs(text):
                self.add_shared(target.parent / unquote(ref), f'{rel} 用到 {ref}')
        elif target.suffix.lower() == '.js':
            # A copied library may load a companion with a literal next to itself.
            text = target.read_text(encoding='utf-8', errors='replace')
            for _, ref in NEW_URL.findall(text):
                self.add_shared(target.parent / unquote(ref), f'{rel} 运行时加载 {ref}')

    def check_target(self, page_path, ref, display, kind='引用'):
        target = (Path(page_path).parent / unquote(ref)).resolve()
        if target.is_dir():
            return
        try:
            target.relative_to(self.book)
            inside = True
        except ValueError:
            inside = False
        if inside:
            if not target.exists():
                if self.isolate:
                    # The page was rewritten to ../lib/ (or lib/): that file is about to come
                    # from site/lib into <book>/lib, so it is not a hole.
                    lib_in_book = self.book / 'lib'
                    try:
                        sub = target.relative_to(lib_in_book)
                    except ValueError:
                        sub = None
                    if sub is not None and (self.site / 'lib' / sub).is_file():
                        return
                self.inside_missing.append((display, ref))
            return
        if target.name == BRIDGE_NAME and target.parent == self.site:
            return                            # our bridge, written by embed itself
        self.add_shared(target, f'{display} {kind} {ref}')

    def scan_html(self, html, page_path, display):
        for ref in html_refs(html):
            self.check_target(page_path, ref, display)
        # Inline scripts carry things a static HTML scan cannot see: a book's music() file
        # (agent-01 uses ../../audio/bgm/part1.mp3) and sfx() names (audio/sfx/<name>.mp3).
        for body in INLINE_SCRIPT.findall(html):
            for _, ref in MUSIC_CALL.findall(body):
                self.check_target(page_path, ref, display, 'music()')
            for _, name in SFX_CALL.findall(body):
                self.check_target(page_path, f'audio/sfx/{name}.mp3', display, 'sfx()')
            for _, ref in NEW_URL.findall(body):
                self.check_target(page_path, ref, display, 'new URL()')


def engine_drift(src_site):
    a = Path(src_site) / 'lib' / 'engine.js'
    b = SKILL / 'engine' / 'engine.js'
    if not a.is_file() or not b.is_file():
        return None
    sa, sb = read_bytes(a), read_bytes(b)
    if sa == sb:
        return {'path': 'lib/engine.js', 'sourceSha256': sha_bytes(sa),
                'skillSha256': sha_bytes(sb), 'identical': True, 'changedLines': 0}
    la = sa.decode('utf-8', 'replace').replace('\r\n', '\n').split('\n')
    lb = sb.decode('utf-8', 'replace').replace('\r\n', '\n').split('\n')
    changed = sum(1 for x, y in zip(la, lb) if x != y) + abs(len(la) - len(lb))
    return {'path': 'lib/engine.js', 'sourceSha256': sha_bytes(sa),
            'skillSha256': sha_bytes(sb), 'identical': False, 'changedLines': changed,
            'note': 'site/lib/engine.js 按字节原样搬运；与 skill/engine 的差异只记录，不修。'}


# ---------- beats ----------

BEAT_ANCHOR = re.compile(
    r"(?m)^[ \t]*\['([a-z0-9-]+)',\s*'((?:\\.|[^'])*)',\s*\(m,\s*D\)\s*=>")
BEAT_TAIL = re.compile(r'\},\s*\{([^{}]*)\}\s*\]')
JS_CONST = re.compile(r'(?m)^\s*(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(-?(?:\d+\.?\d*|\.\d+))\s*;')


def js_number(expr, consts):
    expr = (expr or '').strip().strip(',').strip()
    if not expr:
        return None
    if re.fullmatch(r'-?(?:\d+\.?\d*|\.\d+)', expr):
        return float(expr)

    class Calc(ast.NodeVisitor):
        def visit_Expression(self, node):
            return self.visit(node.body)

        def visit_Constant(self, node):
            if isinstance(node.value, (int, float)):
                return float(node.value)
            raise ValueError

        def visit_Name(self, node):
            if node.id in consts:
                return consts[node.id]
            raise ValueError

        def visit_UnaryOp(self, node):
            v = self.visit(node.operand)
            if isinstance(node.op, ast.USub):
                return -v
            if isinstance(node.op, ast.UAdd):
                return v
            raise ValueError

        def visit_BinOp(self, node):
            a, b = self.visit(node.left), self.visit(node.right)
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            if isinstance(node.op, ast.Div):
                return a / b
            raise ValueError

    try:
        return float(Calc().visit(ast.parse(expr, mode='eval')))
    except Exception:
        return None


def parse_timings(path):
    if not Path(path).is_file():
        return None
    text = read_text(path)
    i, j = text.find('{'), text.rfind('}')
    if i < 0 or j < i:
        return None
    try:
        return json.loads(text[i:j + 1])
    except json.JSONDecodeError:
        return None


def static_beats(html, timings):
    """Returns (beats, ok). A beat is resolvable when TIMINGS has a clip length for it, or when
    its fourth slot declares { dur: s } (a silent beat: no MP3 and no TIMINGS entry needed).
    A stale TIMINGS key with no beat is only a warning, per the film contract."""
    consts = {m.group(1): float(m.group(2)) for m in JS_CONST.finditer(html)}
    hits = list(BEAT_ANCHOR.finditer(html))
    if not hits:
        return None, False
    out, ok = [], True
    for k, m in enumerate(hits):
        chunk = html[m.start():hits[k + 1].start() if k + 1 < len(hits) else len(html)]
        tail = BEAT_TAIL.findall(chunk)
        pre = 0.0
        declared = None
        if tail:
            pm = re.search(r'(?:^|,)\s*pre\s*:\s*([^,}]+)', tail[-1])
            if pm:
                v = js_number(pm.group(1), consts)
                pre = v if v is not None else 0.0
            dm = re.search(r'(?:^|,)\s*dur\s*:\s*([^,}]+)', tail[-1])
            if dm:
                declared = js_number(dm.group(1), consts)
        bid, title = m.group(1), m.group(2).replace("\\'", "'").replace('\\"', '"')
        tm = (timings or {}).get(bid)
        if tm and isinstance(tm.get('dur'), (int, float)):
            voice = float(tm['dur'])
        elif declared is not None:
            voice = declared          # silent beat: the declared dur stands in for its clip
        else:
            voice, ok = 0.0, False
        out.append({'id': bid, 'title': title, 'pre': round(pre, 3), 'dur': round(pre + voice, 3)})
    return out, ok


def chapter_language(chapter_html, chapter_dir):
    m = re.search(r"""\blanguage\s*:\s*['"](\w+)['"]""", chapter_html)
    if m:
        return m.group(1)
    found = sorted(Path(chapter_dir).glob('audio/*/timings.js'))
    return found[0].parent.name if found else 'en'


def find_timings_path(chapter_dir, lang):
    p = Path(chapter_dir) / 'audio' / lang / 'timings.js'
    if p.is_file():
        return p
    found = sorted(Path(chapter_dir).glob('audio/*/timings.js'))
    return found[0] if found else None


def uv_python(args, timeout=900):
    uv = which('uv')
    if not uv:
        raise RuntimeError('没有 uv：浏览器路径需要 `uv run --python 3.11 --with playwright`')
    cmd = [uv, 'run', '--python', '3.11', '--with', 'playwright', 'python'] + [str(x) for x in args]
    r = run(cmd, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f'uv 子进程失败（{r.returncode}）：\n{(r.stdout or "")[-2000:]}\n{(r.stderr or "")[-2000:]}')
    return r


def browser_beats(src_site, src_book, chapter, workdir):
    """Authoritative fallback: open ?lengths with Playwright, read BEATS and SND.len. Runs in a
    subprocess because tutorial.py itself stays standard-library-only."""
    srv, port = start_server(src_site)
    out = Path(workdir) / 'tools' / f'.embed-lengths-{os.getpid()}-{chapter.name}.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        url = f'http://127.0.0.1:{port}/{src_book.name}/{chapter.name}/index.html'
        uv_python([ASSETS / 'film_e2e.py', 'lengths', '--url', url, '--out', out])
        data = load_json(out)
        beats = []
        lens = data.get('durations') or []
        for i, b in enumerate(data.get('beats') or []):
            dur = lens[i] if i < len(lens) and isinstance(lens[i], (int, float)) else 0
            beats.append({'id': b['id'], 'title': b.get('title') or '',
                          'pre': round(float(b.get('pre') or 0), 3), 'dur': round(float(dur), 3)})
        return beats
    finally:
        srv.shutdown()
        try:
            out.unlink()
        except OSError:
            pass


def chapter_beats(src_book, chapter, workdir, src_site):
    html = read_text(Path(chapter) / 'index.html')
    lang = chapter_language(html, chapter)
    tpath = find_timings_path(chapter, lang)
    timings = parse_timings(tpath) if tpath else None
    static, resolvable = static_beats(html, timings)
    if static and resolvable:
        if timings is not None:
            extra = set(timings) - {b['id'] for b in static}
            if extra:
                warn(f'{chapter.name}：TIMINGS 里有 BEATS 不存在的旧键 {", ".join(sorted(extra))}'
                     '（改过旁白的残留，只警告）')
        return static, lang, False, 'static'
    why = '静态解析零命中，或某幕既没有 TIMINGS 也没有声明 { dur }'
    try:
        got = browser_beats(src_site, src_book, chapter, workdir)
        if got:
            return got, lang, True, 'browser'
        why += '；浏览器也没有返回幕'
    except Exception as e:
        why += f'；浏览器路径失败：{str(e).splitlines()[0] if str(e) else e}'
    warn(f'{chapter.name}：{why}；写 beats: []，片子照嵌（chips 会禁用）')
    return [], lang, False, 'none'


# ---------- new ----------

def book_scaffold(name, repo, title):
    today = datetime.now().date().isoformat()
    stack = []
    if (Path(repo) / 'pom.xml').is_file():
        stack.append('Java 17')
    return {
        'schemaVersion': '1.0.0',
        'id': name,
        'slug': name,
        'title': title or f'{Path(repo).name} 源码精读',
        'subtitle': '',
        'repoName': Path(repo).name,
        'languageStack': stack,
        'license': '',
        'updatedAt': today,
        'summary': '',
        'quickMetrics': {'filesAnalyzed': 0, 'coreModules': 0, 'readingTimeMinutes': 0, 'entryPoints': []},
        'chapters': [],
        'fileTree': [],
        'glossary': [],
        'entryGuide': {'prerequisites': [], 'setupSteps': []},
    }


def cmd_new(a):
    repo = Path(a.repo).expanduser().resolve()
    if not repo.is_dir():
        die(f'--repo {repo} 不是目录')
    wd = resolve_workdir(a, for_new=True)
    wd.mkdir(parents=True, exist_ok=True)
    for d in ('site', 'books', 'content', 'tools', 'export'):
        (wd / d).mkdir(exist_ok=True)

    if not APP_SNAPSHOT.is_dir():
        die(f'缺少阅读器快照：{APP_SNAPSHOT}')
    copied = copy_tree_missing(APP_SNAPSHOT, wd / 'app')
    (wd / 'app' / 'src' / 'data' / 'imported-books').mkdir(parents=True, exist_ok=True)

    book_path = wd / 'app' / 'src' / 'data' / 'imported-books' / f'{a.name}.book.json'
    if not book_path.exists():
        write_json(book_path, book_scaffold(a.name, repo, a.title))
        say(f'书卷骨架：{book_path}（正文按 references/granularity.md 的 zread 页面清单/粒度补写）')
    else:
        say(f'书卷已存在，保留：{book_path}')

    gi = wd / '.gitignore'
    if not gi.exists():
        data = read_bytes(WORKDIR_GITIGNORE) if WORKDIR_GITIGNORE.is_file() else BUILTIN_GITIGNORE.encode('utf-8')
        write_bytes(gi, data)
        say(f'.gitignore：{gi}' + ('' if WORKDIR_GITIGNORE.is_file() else '（assets/workdir.gitignore 不存在，使用内置模板）'))

    man = load_json(manifest_path(wd)) if manifest_path(wd).is_file() else {
        'schemaVersion': SCHEMA,
        'films': [],
        'app': app_state(wd),
        'upstream': {'skill': 'hoppinzq-tutorial', 'engine': 'engine/engine.js'},
        'trackSite': None,
    }
    man['schemaVersion'] = SCHEMA
    man['id'] = a.name
    if a.mode:
        man['mode'] = a.mode
    else:
        man.setdefault('mode', 'both')
    man['repo'] = {'path': posix(repo), 'head': repo_head(repo)}
    if a.export_mp4 or 'exportMp4Default' not in man:
        man['exportMp4Default'] = bool(a.export_mp4)
    man['app'] = app_state(wd, man.get('app'))
    man.setdefault('films', [])
    man.setdefault('upstream', {'skill': 'hoppinzq-tutorial', 'engine': 'engine/engine.js'})
    man.setdefault('trackSite', None)
    man['granularity'] = 'zread'
    save_manifest(wd, man)

    say(f'工作目录：{wd}')
    say(f'  app/ 快照 {copied} 个文件（已有文件不覆盖）')
    say('  下一步：npm install --legacy-peer-deps（在 app/ 里；new 不装依赖）')
    say('  注意：必须带 --legacy-peer-deps。esbuild ^0.25.0 与 vite@8 的 peer 冲突，裸 install 会 ERESOLVE。')
    say(f'  先写页面清单：books/{a.name}/plan.md（zread 粒度：20–24 页，每页 8–14 节 + 每节 sources 行号）')
    say(f'  然后：python scripts/tutorial.py embed {a.name} --from <site/书目录> --workdir {wd}')


# ---------- embed ----------

def film_manifest(slug, src_book, src_site, drift, files, generated_at, bridge_ok):
    meta = {
        'schemaVersion': SCHEMA,
        'slug': slug,
        'generatedAt': generated_at,
        'bridge': {
            'file': BRIDGE_NAME,
            'version': bridge_version() if bridge_ok else 'missing',
            'sha256': sha_file(BRIDGE) if bridge_ok else None,
            'available': bool(bridge_ok),
        },
        'sources': {'book': posix(src_book), 'site': posix(src_site)},
        'engineDrift': drift,
        'files': files,
    }
    return meta


def bridge_version():
    if not BRIDGE.is_file():
        return 'missing'
    m = re.search(r'tutorial-embed-bridge\s+([0-9][\w.\-]*)', read_text(BRIDGE))
    return m.group(1) if m else 'unknown'


def old_film(man, slug, chapter_dir):
    for f in man.get('films') or []:
        if f.get('videoBook') == slug and f.get('chapterDir') == chapter_dir:
            return f
    return None


def install_tree(tmp, dest):
    """Windows cannot rename onto a non-empty directory: move the old tree aside, swap, delete."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        tmp.rename(dest)
        return
    old = dest.with_name(dest.name + '.old')
    if old.exists():
        shutil.rmtree(old)
    dest.rename(old)
    try:
        tmp.rename(dest)
    except Exception:
        old.rename(dest)
        raise
    shutil.rmtree(old)


def same_tree(a, b):
    fa, fb = tree_files(a), tree_files(b)
    ra = [rel_posix(p, a) for p in fa]
    rb = [rel_posix(p, b) for p in fb]
    if ra != rb:
        return False
    return all(sha_file(x) == sha_file(y) for x, y in zip(fa, fb))


def cmd_embed(a):
    wd = resolve_workdir(a)
    man = load_manifest(wd)
    slug = a.slug or man['id']
    src = Path(a.from_dir).expanduser().resolve() if a.from_dir else (wd / 'site' / man['id']).resolve()
    if not src.is_dir():
        die(f'找不到片子源目录 {src}：用 --from <site/书目录>，或先把制作源放在 {wd / "site" / man["id"]}')
    chapters = sorted(d for d in src.glob('ch[0-9][0-9]') if (d / 'index.html').is_file())
    if not chapters:
        die(f'{src} 里没有 chNN/index.html：这不是一本书')
    src_site = src.parent
    films_root = wd / 'app' / 'public' / 'films'
    dest = films_root / slug
    tmp = films_root / (slug + '.tmp')

    closure = Closure(src, src_site, isolate=a.isolate)
    bridge_ok = BRIDGE.is_file() and BRIDGE.stat().st_size > 0
    if not bridge_ok:
        warn(f'桥文件缺失或为空：{BRIDGE}。片子照嵌，但 chips/深链会退化为定格帧（degraded）。')
    staged = {}          # rel in book -> bytes
    staged_source = {}   # rel in book -> source Path (HTML keeps its source; isolate lib points at site/lib)
    bridge_added = []
    for p in tree_files(src):
        rel = Path(p).relative_to(src)
        data = read_bytes(p)
        if p.suffix.lower() == '.html':
            text = data.decode('utf-8')
            if a.isolate:
                text = isolate_html(text, len(rel.parts) - 1)
            if bridge_ok and (ENGINE_TAG.search(text) or BRIDGE_TAG.search(text)):
                try:
                    text, added = inject_bridge(text)
                except ValueError as e:
                    die(f'{rel.as_posix()}：{e}')
                if added:
                    bridge_added.append(rel.as_posix())
            data = text.encode('utf-8')
            try:
                closure.scan_html(text, p, rel.as_posix())
            except (ValueError, FileNotFoundError) as e:
                die(str(e))
        staged[rel] = data
        staged_source[rel] = p

    if a.isolate:
        libsrc = src_site / 'lib'
        if libsrc.is_dir():
            for p in tree_files(libsrc):
                rel = Path('lib') / Path(p).relative_to(libsrc)
                if rel not in staged:
                    staged[rel] = read_bytes(p)
                    staged_source[rel] = p

    if closure.inside_missing:
        closure.inside_missing = closure.inside_missing[:20]
        die('书内静态引用缺失：' + '; '.join(f'{p} -> {r}' for p, r in closure.inside_missing))

    drift = engine_drift(src_site)

    # Conflict check before anything is written: a shared file another book put there with
    # different bytes is never silently replaced.
    for rel, source in sorted(closure.shared.items()):
        target = films_root / rel
        if target.is_file() and sha_file(target) != sha_file(source):
            die(f'共享位冲突：{target} 已存在且字节不同。\n'
                f'  正常布局下多本书共用 films/{rel}；拒绝覆盖。\n'
                f'  若这本书必须带自己的 lib，加 --isolate：章页的 ../../lib/ 会改写成 ../lib/，并把 lib 拷进书内。')

    # Build the bridge-injected book tree in <slug>.tmp, then swap it in.
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    for rel, data in staged.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    old_meta_path = dest / 'films-manifest.json'
    old_meta = load_json(old_meta_path) if old_meta_path.is_file() else None
    generated_at = old_meta.get('generatedAt') if old_meta else None
    files = []
    for rel in sorted(staged):
        src_file = staged_source.get(rel)
        files.append({
            'path': f'{slug}/{rel.as_posix()}',
            'scope': 'film',
            'sha256': sha_bytes(staged[rel]),
            'bytes': len(staged[rel]),
            'source': posix(src_file) if src_file else None,
            'bridge': rel.suffix.lower() == '.html' and rel.as_posix() in bridge_added,
            'isolate': bool(a.isolate),
        })
    for rel in sorted(closure.shared):
        source = closure.shared[rel]
        files.append({
            'path': rel,
            'scope': 'shared',
            'sha256': sha_file(source),
            'bytes': source.stat().st_size,
            'source': posix(source),
        })
    if bridge_ok:
        files.append({
            'path': BRIDGE_NAME,
            'scope': 'shared',
            'sha256': sha_file(BRIDGE),
            'bytes': BRIDGE.stat().st_size,
            'source': posix(BRIDGE),
            'version': bridge_version(),
        })
    files.sort(key=lambda f: f['path'])
    meta = film_manifest(slug, src, src_site, drift, files,
                         generated_at or now_iso(), bridge_ok)
    write_json(tmp / 'films-manifest.json', meta)

    # Per-file sha match means a rerun changes nothing on disk.
    unchanged = dest.is_dir() and same_tree(tmp, dest)
    shared_writes = []
    for rel, source in sorted(closure.shared.items()):
        target = films_root / rel
        shared_writes.append((target, read_bytes(source)))
    bridge_same = (not bridge_ok) or (
        (films_root / BRIDGE_NAME).is_file() and
        sha_file(films_root / BRIDGE_NAME) == sha_file(BRIDGE))
    if unchanged and bridge_same and all(t.is_file() and sha_file(t) == sha_bytes(d)
                                         for t, d in shared_writes):
        shutil.rmtree(tmp)
        say(f'全部 sha256 命中，未改动：{dest}')
    else:
        for target, data in shared_writes:
            if target.is_file() and target.read_bytes() == data:
                continue
            write_bytes(target, data)
        if bridge_ok and not bridge_same:
            write_bytes(films_root / BRIDGE_NAME, read_bytes(BRIDGE))
        install_tree(tmp, dest)
        say(f'已换入：{dest}')

    # Beats and per-chapter manifest entries, after the tree exists.
    old_at = {f.get('chapterDir'): f.get('embeddedAt') for f in man.get('films') or []}
    film_entries = []
    for ch in chapters:
        beats, lang, exact, how = chapter_beats(src, ch, wd, src_site)
        digest = tree_digest(dest / ch.name)
        prev = old_film(man, slug, ch.name)
        export_mp4 = (prev or {}).get('exportMp4', bool(a.export_mp4 or man.get('exportMp4Default')))
        film_entries.append({
            'chapterId': ch.name,
            'videoBook': slug,
            'chapterDir': ch.name,
            'source': 'existing' if a.from_dir else 'generated',
            'srcSite': posix(src_site),
            'lang': lang,
            'status': 'embedded',
            'exportMp4': bool(export_mp4),
            'beats': beats,
            'durationsExact': exact,
            'sha256': digest,
            'engineDrift': drift,
            'embeddedAt': (prev or {}).get('embeddedAt') if prev and prev.get('sha256') == digest else now_iso(),
            'beatsParsedBy': how,
            'checks': (prev or {}).get('checks'),
        })
        say(f'{ch.name}: beats={len(beats)} lang={lang} 解析={how} durationsExact={exact} sha256={digest[:12]}')

    man['films'] = [f for f in man.get('films') or [] if f.get('videoBook') != slug] + film_entries
    man['films'].sort(key=lambda f: (f.get('videoBook') or '', f.get('chapterDir') or ''))
    man['trackSite'] = posix(src_site)
    man['upstream'] = {
        'skill': 'hoppinzq-tutorial',
        'engine': 'engine/engine.js',
        'engineSha256': sha_file(SKILL / 'engine' / 'engine.js') if (SKILL / 'engine' / 'engine.js').is_file() else None,
        'site': posix(src_site),
    }
    man['app'] = app_state(wd, man.get('app'))
    save_manifest(wd, man)

    say('')
    say(f'闭包逃逸（从 site 根按同一相对位拷入 public/films/）：{len(closure.shared)} 个')
    for rel in sorted(closure.shared):
        say(f'  {rel}  <- {posix(closure.shared[rel])}')
    if unchanged:
        say('桥注入：无需改动（幂等：章页里已有一处 embed-bridge.js）')
    else:
        say(f'桥注入：新增 {len(bridge_added)} 个章页' + (f'（{", ".join(bridge_added)}）' if bridge_added else '（已存在）'))
    if drift:
        say(f'引擎 drift：{drift["changedLines"]} 行差异，按字节原样搬运'
            + ('（相同）' if drift['identical'] else f'（{drift.get("note", "")}）'))
    return 0


# ---------- check ----------

def validate_supports_public_root():
    r = subprocess.run([sys.executable, str(SCRIPTS / 'validate_book.py'), '--help'],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    return '--public-root' in (r.stdout or '') + (r.stderr or '')


def cmd_check(a):
    wd = resolve_workdir(a)
    man = load_manifest(wd)
    failures = []
    checks = {'at': now_iso(), 'validated': None, 'lint': None, 'browser': None, 'e2e': None}

    book_json = wd / 'app' / 'src' / 'data' / 'imported-books' / f'{man["id"]}.book.json'
    if book_json.is_file():
        cmd = [sys.executable, str(SCRIPTS / 'validate_book.py'), str(book_json), '--repo', man['repo']['path']]
        public_root = wd / 'app' / 'public'
        if validate_supports_public_root():
            cmd += ['--public-root', str(public_root)]
        else:
            warn('vendored validate_book.py 不接受 --public-root：本次跳过片子资源闭包校验'
                 '（契约里写了 --public-root，但脚本现版本没有这个参数）')
        r = run(cmd)
        print_child(r)
        checks['validated'] = {'ok': r.returncode == 0, 'publicRoot': validate_supports_public_root()}
        if r.returncode != 0:
            failures.append('validate_book')
    else:
        warn(f'没有书卷 JSON：{book_json}')
        checks['validated'] = {'ok': False, 'error': 'book json missing'}
        failures.append('validate_book:missing')

    books = sorted({f.get('videoBook') for f in man.get('films') or [] if f.get('videoBook')})
    if not books:
        die('manifest 里没有 films：先跑 embed')
    content = wd / 'content' / man['id']
    brief = wd / 'books' / man['id']
    lint_ok = True
    for book in books:
        target = wd / 'app' / 'public' / 'films' / book
        if not target.is_dir():
            failures.append(f'lint:{book} missing')
            lint_ok = False
            continue
        cmd = [sys.executable, str(SCRIPTS / 'lint.py'), str(target)]
        if content.is_dir():
            cmd += ['--content', str(content)]
        if brief.is_dir():
            cmd += ['--brief', str(brief)]
        r = run(cmd)
        print_child(r)
        if r.returncode != 0:
            failures.append(f'lint:{book}')
            lint_ok = False
    checks['lint'] = {'ok': lint_ok}

    # The bridge is reported as its own conclusion, never a hard failure: without it the film
    # is still watchable (the renderer's degraded state), chips are disabled, and deep links
    # fall back to ?beat=N&t=S still frames.
    films_root = wd / 'app' / 'public' / 'films'
    bridge_file = films_root / BRIDGE_NAME
    bridge_file_ok = bridge_file.is_file() and bridge_file.stat().st_size > 0
    injected = total = 0
    for book in books:
        for ch in sorted((films_root / book).glob('ch[0-9][0-9]')):
            page = ch / 'index.html'
            if not page.is_file():
                continue
            total += 1
            if BRIDGE_TAG.search(read_text(page)):
                injected += 1
    checks['bridge'] = {'file': bridge_file_ok, 'injected': injected, 'chapters': total}
    if bridge_file_ok and total and injected == total:
        say(f'桥：{injected}/{total} 章已注入，public/films/{BRIDGE_NAME} 存在')
    else:
        say(f'桥：{injected}/{total} 章注入；public/films/{BRIDGE_NAME} '
            f'{"存在" if bridge_file_ok else "缺失"}。片子仍可看，chips 禁用、深链退化为定格帧（degraded）。')

    if a.browser:
        film = (man.get('films') or [])[0]
        book = film.get('videoBook') or man['id']
        chapters = list(a.chapters) if a.chapters else [
            f.get('chapterDir') for f in man.get('films') or []
            if f.get('videoBook') == book and f.get('chapterDir')]
        uv = which('uv')
        if not chapters:
            failures.append('browser:no chapters')
        elif not uv:
            failures.append('browser:uv missing')
            checks['browser'] = {'ok': False, 'error': 'uv missing'}
        else:
            srv, port = start_server(wd / 'app' / 'public')
            try:
                url = f'http://127.0.0.1:{port}/films/{book}/'
                full = [uv, 'run', '--python', '3.11', '--with', 'playwright', 'python',
                        str(SCRIPTS / 'check.py')] + chapters + ['--url', url, '--browsers', 'chromium']
                r = run(full, timeout=1800)
                print_child(r)
                checks['browser'] = {'ok': r.returncode == 0, 'url': url, 'chapters': chapters}
                if r.returncode != 0:
                    failures.append('browser:check')
                e2e = run([uv, 'run', '--python', '3.11', '--with', 'playwright', 'python',
                           str(ASSETS / 'film_e2e.py'), '--workdir', str(wd), '--slug', book,
                           '--chapter', chapters[0]], timeout=900)
                print_child(e2e)
                checks['e2e'] = {'ok': e2e.returncode == 0, 'chapter': chapters[0]}
                if e2e.returncode != 0:
                    failures.append('browser:film_e2e')
            finally:
                srv.shutdown()

    for f in man.get('films') or []:
        f['checks'] = checks
    man['app'] = app_state(wd, man.get('app'))
    save_manifest(wd, man)
    if failures:
        err('check 失败：' + ', '.join(failures))
        return 1
    say('check 全绿（文风/结构、lint' + ('、浏览器、桥握手' if a.browser else '') + '）')
    return 0


# ---------- build ----------

def local_relative_refs(root):
    """(file, ref) pairs under root whose relative target cannot be resolved on disk."""
    missing = []
    for p in tree_files(root):
        if p.suffix.lower() not in ('.html', '.htm', '.css'):
            continue
        text = read_text(p)
        refs = html_refs(text) if p.suffix.lower() in ('.html', '.htm') else css_refs(text)
        for ref in refs:
            target = (p.parent / unquote(ref)).resolve()
            if target.is_dir():
                continue
            if not target.exists():
                missing.append((p, ref))
    return missing


def cmd_build(a):
    wd = resolve_workdir(a)
    man = load_manifest(wd)
    app = wd / 'app'
    npm = which('npm')
    if not npm:
        die('没有 npm')
    if not (app / 'node_modules').is_dir():
        say('node_modules 不存在：先 npm install --legacy-peer-deps'
            '（esbuild ^0.25.0 与 vite@8 的 peer 冲突；裸 install 会 ERESOLVE，这不是网络问题）')
        r = run([npm, 'install', '--legacy-peer-deps'], cwd=app, timeout=3600)
        print_child(r)
        if r.returncode != 0:
            die('npm install --legacy-peer-deps 失败。先看上面的 ERESOLVE / peer 冲突，'
                '再查网络或镜像；不要去掉 --legacy-peer-deps。')
    r = run([npm, 'run', 'build'], cwd=app, timeout=1800)
    print_child(r)
    checks = {'status': 'failed', 'at': now_iso()}
    if r.returncode != 0:
        man['app'] = app_state(wd, man.get('app'))
        man['app']['build'] = checks
        save_manifest(wd, man)
        return 1

    src = app / 'public' / 'films'
    dst = app / 'dist' / 'films'
    bad = []
    if not dst.is_dir():
        bad.append(f'{dst} 不存在')
    else:
        for p in tree_files(src):
            rel = Path(p).relative_to(src)
            q = dst / rel
            if not q.is_file():
                bad.append(f'缺文件：{rel.as_posix()}')
            elif sha_file(p) != sha_file(q):
                bad.append(f'sha256 不同：{rel.as_posix()}')
        for p, ref in local_relative_refs(dst):
            bad.append(f'{p.relative_to(dst).as_posix()} 引用 {ref}，dist/films 里没有')
    checks = {'status': 'ok' if not bad else 'failed', 'at': now_iso(),
              'outDir': 'dist', 'filmsChecked': len(tree_files(src)) if src.is_dir() else 0}
    if bad:
        checks['missing'] = bad[:40]
        for b in bad[:40]:
            err(b)
    man['app'] = app_state(wd, man.get('app'))
    man['app']['build'] = checks
    save_manifest(wd, man)
    if bad:
        return 1
    say(f"build 通过：dist/films 逐文件 sha256 命中（{checks['filmsChecked']} 个文件）")
    return 0


# ---------- export ----------

def cmd_export(a):
    wd = resolve_workdir(a)
    man = load_manifest(wd)
    entries = [f for f in man.get('films') or [] if f.get('exportMp4') is True]
    if not entries:
        die('manifest 里没有 exportMp4=true 的片子：intake 时选了不导出 MP4。\n'
            '  要改就改 tutorial.json 里对应 films[] 条目的 exportMp4 为 true，再重跑 export。')
    uv = which('uv')
    if not uv:
        die('没有 uv：export.py 需要 `uv run --with playwright --with numpy`')
    out_root = wd / 'export'
    out_root.mkdir(exist_ok=True)
    srv, port = start_server(wd / 'app' / 'public')
    failed = []
    try:
        for f in entries:
            book, ch = f.get('videoBook'), f.get('chapterDir')
            if not book or not ch:
                failed.append(f'{f.get("chapterId")}: videoBook/chapterDir 缺失')
                continue
            cmd = [uv, 'run', '--python', '3.11', '--with', 'playwright', '--with', 'numpy',
                   'python', str(SCRIPTS / 'export.py'), ch,
                   '--url', f'http://127.0.0.1:{port}/films/{book}/',
                   '--out', str(out_root / book)]
            r = run(cmd, timeout=3600)
            print_child(r)
            ok = r.returncode == 0 and (out_root / book / f'{ch}.mp4').is_file()
            f['export'] = {'status': 'done' if ok else 'failed', 'at': now_iso(),
                           'file': f'export/{book}/{ch}.mp4' if ok else None}
            if not ok:
                failed.append(f'{book}/{ch}')
    finally:
        srv.shutdown()
        man['app'] = app_state(wd, man.get('app'))
        save_manifest(wd, man)
    if failed:
        err('export 失败：' + ', '.join(failed))
        return 1
    say(f'export 完成：{len(entries)} 支')
    return 0


# ---------- CLI ----------

def add_common(p):
    p.add_argument('name', help='书/片子的 id，例如 agent-02-tooluse')
    p.add_argument('--workdir', default='.', help='工作目录（new 时是父目录，其它子命令是 <id>-tutorial）')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('new', help='建工作目录：app 快照 + site/books/content/tools + manifest')
    add_common(p)
    p.add_argument('--repo', required=True, help='目标仓库根目录')
    p.add_argument('--mode', choices=['book', 'film', 'both'], default=None,
                   help='book / film / both（重跑时省略则保留 manifest 里的值）')
    p.add_argument('--title', help='书卷标题（只用于初始骨架）')
    p.add_argument('--export-mp4', action='store_true', help='intake 选择：顺手导出 MP4（默认不导出）')

    p = sub.add_parser('embed', help='把片子镜像进 app/public/films/：闭包 + 桥 + 分幕清单')
    add_common(p)
    p.add_argument('--from', dest='from_dir', help='现成的 site/<书> 目录（复用已有片子）')
    p.add_argument('--slug', help='public/films/ 下的目录名（默认使用 id）')
    p.add_argument('--isolate', action='store_true',
                   help='共享 lib 冲突时的逃生门：把章页的 ../../lib/ 改写成 ../lib/ 并把 lib 拷进书内')
    p.add_argument('--export-mp4', action='store_true', help='新条目的 exportMp4 默认值')

    p = sub.add_parser('check', help='validate_book + lint，可选浏览器 check.py + 桥握手 film_e2e.py')
    add_common(p)
    p.add_argument('--browser', action='store_true', help='起临时本地服务（系统分配空闲端口），跑 check.py 与 film_e2e.py')
    p.add_argument('--chapters', nargs='*', help='只检查这些章（默认按 manifest）')

    p = sub.add_parser('build', help='npm run build + 断言 dist/films 闭包齐全')
    add_common(p)

    p = sub.add_parser('export', help='只导出 manifest 里 exportMp4=true 的片子')
    add_common(p)

    a = ap.parse_args(argv)
    fn = {'new': cmd_new, 'embed': cmd_embed, 'check': cmd_check,
          'build': cmd_build, 'export': cmd_export}[a.cmd]
    return fn(a)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)