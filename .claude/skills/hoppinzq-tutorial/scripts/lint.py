#!/usr/bin/env python3
"""对一本书的各个章节做快速静态检查，不用浏览器：在交付那轮之前、每次改动之后运行。

    python3 lint.py site/<book>                 # 每一章
    python3 lint.py site/<book> ch12 ch13       # 指定几章
    python3 lint.py site/<book> --content content/<book> --brief books/<book>

错误（退出码 1）：
  global    章节或它加载的某个 lib 文件里的顶层名字（const a = 1, b = 2 里的每个名字）也被引擎或它的另一个脚本
            声明了；第二个 const/let/class 会让页面脚本停下，第二个 function 会悄悄替换掉一个
  syntax    页面加载的某个脚本，或内联 <script>，无法解析（node --check）：一个吞掉本行剩余内容的 // 注释、一个
            没闭合的花括号；浏览器那一整段脚本都不会运行。没有 Node 时会警告说没有解析任何脚本
  math      本章用了 lib/math.js 里的数学助手，却没有在 engine.js 之后加载它
  beat      某个 beat id 在 audio/<lang>/timings.js 里没有条目，或没有 MP3（静音 beat，在第四格里写 { dur: s }，
            两者都不需要）
  mark      m('name') 不是任何 beat 的 mark；旁白里的 [[...]] 不是 mark（[[two words]]、[[a-b]]），会被念出来
  stale     旁白文本与 timings.js 不一致，或旁白的 [[mark]] 在那边缺失：再跑一次 tts.py
  style     style.json 不是合法 JSON，或缺 schema、tier、book、words、look 或 voice
  sound     sfx(beat, t, 'name') 指向的 audio/sfx/<name>.mp3 不存在，或 music('file') 指向的文件不存在（只查
            本章自己脚本里的调用；注释掉的调用、运行时拼出来的名字以及书自己的库里的调用不查）
  path      命令行点名的章节没有 index.html；一个 chNN 文件夹都没有则直接停止运行
  word      找个东西停一停（findWords）要播放的音频缺失：某个 thing 的（clip:，否则 w-<word>）、某个 ask 的问题
            （它的 clip:）与它的 again（默认 r-<word>）、这个停一停的结尾（q-done）与 there（q-there）两句、
            每次找到后的 audio/sfx/chime.mp3；或者某个 ask 的词不是任何 thing 的词。每段音频都是一行旁白，
            形式为 "w-<word>": "<word>"，由 tts.py 配音
没有点名章节时，另一个文件夹里声明了自己 BEATS 的页面（特别版，special-ch22/index.html）会被当成一章检查并点名；
本书其它加载 engine.js 的页面（横幅、海报、草稿页）只做 global 与 syntax 检查：这类页面同样会在加载时停下，
而对其跑 shot.py 只会点出第一个错误。
警告：页面顶层名字是引擎挂在 window 上的某个声音属性（sfx music SFX
  SFX_BED BGM MUSIC_OFF MUSIC_UP_IN_PRE MUSIC_UP MUSIC_LEVELS：const BGM = .4 会把引擎的列表对 export.py 的混音
  藏起来）；某章调用了 findWords() 却没有 CHAPTER.film 为 true，或它的 things 与 asks 没有把 word
  与 clip 写成字面量（word: 'bird'，clip: 'q-bird'；用 .map 拼出来的 ask 列表不行），这些音频没有检查；
  某个 beat 的 m('name') 不在该 beat 自己的 marks 里（由共享助手构建的 beat 可能误导这一项）；
  timings.js 里有旁白中缺少的 mark（手工加的：下一次 tts.py 或 eleven.py 运行会丢掉它，所以只属于页面的时间
  应写进页面）；某章里认不出任何 beat；没有旁白文件可供对照。
--content 默认为 content/<book>（当它不存在而 content/chNN 存在时用 content/：第一本书的旧布局），--brief 默认为
books/<book>。这两个文件夹都被 git 忽略，所以在缺少它们的 git worktree 里会从主检出（该 worktree 的 git common dir）
取用，并给出说明。ElevenLabs 的音频标签如 [whispers] 不计入旁白文本。
"""
import argparse, json, re, shutil, subprocess, sys, tempfile, unicodedata
from pathlib import Path

DECL = re.compile(r'(?<![\w$.])(?:async\s+)?(function\*?|const|let|var|class)\s+([A-Za-z_$][\w$]*)')
KW = re.compile(r'(?<![\w$.])(const|let|var)\s+')
NEXT = re.compile(r',\s*([A-Za-z_$][\w$]*)\s*=(?!=)')   # a later declarator: , name =
SRC = re.compile(r'<script\s+src="([^"]+)"')
INLINE = re.compile(r'<script>(.*?)</script>', re.S)
BEAT = re.compile(r"\[\s*'(\w+)'\s*,\s*(['\"`])(?:\\.|(?!\2).)*\2\s*,\s*(?:\(\s*(?:m\b|\))|m\s*=>)")   # ['id', 'title', (m, D) =>
SFXCALL = re.compile(r"""(?<![\w$.])sfx\(\s*(?:'[^']*'|"[^"]*"|[\w$.\[\]]+)\s*,\s*[^'"`\n]*?,\s*['"]([\w.-]+)['"]\s*[,)]""")   # a literal name only
MUSICCALL = re.compile(r"""(?<![\w$.])music\(\s*['"]([^'"]+)['"]""")
MCALL = re.compile(r"(?<![\w$.])m\(\s*'(\w+)'\s*[,)]")
MARK = re.compile(r'\[\[(\w+)\]\]')
SAY = re.compile(r'\{\{([^|{}]+)\|([^{}]+)\}\}')   # {{shown|spoken}} (tts.py's): the page shows "shown"
TAG = re.compile(r'(?<!\[)\[[^\[\]]+\](?!\])')   # an ElevenLabs v4 audio tag, [whispers]: performed, not in captions (eleven.py's)
WINDOW_PROPS = {'sfx', 'music', 'SFX', 'SFX_BED', 'BGM', 'MUSIC_OFF', 'MUSIC_UP_IN_PRE', 'MUSIC_UP', 'MUSIC_LEVELS'}   # set on window by engine.js, not declared
ENGINE_FILES = {'engine.js', 'math.js', 'volume.js', 'contents.js', 'units.js'}
LOCAL = re.compile(r'[,(]\s*([A-Za-z_$][\w$]*)\s*=(?![=>])')   # a, name = … or (p, name = 1): declared in a list
PARAMS = re.compile(r'function\s*[\w$]*\s*\(([^)]*)\)|\(([^()]*)\)\s*=>|([A-Za-z_$][\w$]*)\s*=>')   # parameters
METHOD = re.compile(r'^\s*([A-Za-z_$][\w$]*)\s*\([^()]*\)\s*\{', re.M)   # name(a, b) { … } in an object
OWN_BEATS = re.compile(r'(?<![\w$.])(?:const|let|var)\s+BEATS\b')   # a page with beats of its own, wherever its folder
DESTRUCT = re.compile(r'(?:const|let|var)\s*([\[{][^;]*?[\]}])\s*(?:=|of\b|in\b)')   # const {a, b: c, d = 1} = …, for (const [x, y] of …)
DKEY = re.compile(r'[A-Za-z_$][\w$]*\s*:|=[^,\]}]*')   # in a pattern, a key (b: c declares c) and a default (= 1) declare nothing
FIND = re.compile(r'(?<![\w$.])(?<!function )findWords\s*\(')   # a call, not the engine's definition
OBJ = re.compile(r'\{[^{}]*\}')   # an object literal with no object inside: a thing { g, word: 'bird', … } or an ask
USE = re.compile(r'(?<![\w$.])([A-Za-z_$][\w$]*)(?![\w$])(?!\s*:)')   # a name, not a property or an object key


def depth0(text):
    """The code with strings, templates, comments and regex literals blanked, and a mask of brace depth 0."""
    out, top, depth, i, n = list(text), [False] * len(text), 0, 0, len(text)
    stack = []   # open template literals: brace depth at each ${
    prev = ''    # last significant character, to tell a regex from a division
    def blank(a, b):
        for k in range(a, b):
            if out[k] != '\n':
                out[k] = ' '
    while i < n:
        c = text[i]
        if c in '\'"':
            j = i + 1
            while j < n and text[j] != c and text[j] != '\n':
                j += 2 if text[j] == '\\' else 1
            blank(i + 1, j); i = j + 1; prev = 'a'; continue
        if c == '`' or (c == '}' and stack and stack[-1] == depth):
            if c == '}':
                stack.pop()
            j = i + 1
            while j < n and text[j] != '`' and not (text[j] == '$' and text[j + 1:j + 2] == '{'):
                j += 2 if text[j] == '\\' else 1
            blank(i + 1, j)
            if j < n and text[j] == '$':
                stack.append(depth); i = j + 2; prev = '('; continue
            i = j + 1; prev = 'a'; continue
        if c == '/' and text[i + 1:i + 2] == '/':
            j = text.find('\n', i); j = n if j < 0 else j
            blank(i, j); i = j; continue
        if c == '/' and text[i + 1:i + 2] == '*':
            j = text.find('*/', i + 2); j = n if j < 0 else j + 2
            blank(i, j); i = j; continue
        if c == '/' and (prev in '(,=:[!&|?{};+-*%<>~^' or prev == ''):
            j, cls = i + 1, False
            while j < n and text[j] != '\n' and (text[j] != '/' or cls):
                if text[j] == '\\': j += 1
                elif text[j] == '[': cls = True
                elif text[j] == ']': cls = False
                j += 1
            blank(i + 1, j); i = j + 1; prev = 'a'; continue
        if c in '{([':
            depth += 1
        elif c in '})]':
            depth -= 1
        top[i] = depth == 0
        if not c.isspace():
            prev = 'a' if (c.isalnum() or c in '_$') else c
            if c.isalpha():   # keywords after which a slash starts a regex
                w = re.match(r'[A-Za-z]+', text[i:]).group(0)
                if w in ('return', 'typeof', 'case', 'in', 'of', 'new', 'delete', 'void', 'throw', 'else', 'do'):
                    prev = '('
                top[i:i + len(w)] = [depth == 0] * len(w)
                i += len(w); continue
        i += 1
    return ''.join(out), top


def decls(text):
    """Top-level declarations of a script: name, kind and line, every declarator of const a = 1, b = 2 included."""
    code, top = depth0(text)
    out = [(m.group(2), m.group(1), m.start()) for m in DECL.finditer(code) if top[m.start()]]
    for m in KW.finditer(code):
        if not top[m.start()]:
            continue
        i, n = m.end(), len(code)   # to the statement's end: ';' at depth 0, or a line break not ending in ',' or an operator
        while i < n and not (top[i] and (code[i] == ';' or code[i] == '\n' and not code[m.end():i].rstrip().endswith(
                (',', '=', '?', ':', '(', '+', '-', '&&', '||')))):
            i += 1
        seg = ''.join(c if top[k] else ' ' for k, c in enumerate(code[m.end():i], m.end()))   # nested code blanked
        out += [(d.group(1), m.group(1), m.end() + d.start(1)) for d in NEXT.finditer(seg)]
    return [(name, kind, code.count('\n', 0, at) + 1) for name, kind, at in sorted(out, key=lambda d: d[2])]


def slots(code, start):
    """The top-level slots of the array literal opening at code[start] ('['), in code with strings and comments blanked."""
    depth, out, last = 0, [], start + 1
    for k in range(start, len(code)):
        c = code[k]
        if c in '([{':
            depth += 1
        elif c in ')]}':
            depth -= 1
            if depth == 0:
                return out + [code[last:k]]
        elif c == ',' and depth == 1:
            out.append(code[last:k]); last = k + 1
    return out


def timings(path):
    t = path.read_text(encoding='utf-8')
    T = json.loads(t[t.index('{'):t.rindex('}') + 1])
    shots = path.with_name('shots.js')   # join.py's joined scenes: TIMINGS.scene = {...};
    if shots.exists():
        for m in re.finditer(r'^TIMINGS\.(\w+) = (\{.*\});$', shots.read_text(encoding='utf-8'), re.M):
            T[m.group(1)] = json.loads(m.group(2))
    return T


def words(s):
    # a pair's shown form is the page's, taken whole (so "{{[2]|two}}" reads 2); marks and audio tags come out elsewhere.
    # Replace in place rather than joining parts with spaces: an inline Chinese respelling ({{还|环}}) is glued to its
    # neighbours in both the narration and the caption, so an inserted space would make the same words look different.
    s = SAY.sub(lambda m: m.group(1), s)
    s = TAG.sub(' ', MARK.sub('', s))
    return re.sub(r'[^\w]+', ' ', s).lower().split()


def page_globals(page, html, err):
    """Every top-level name of the scripts a page loads, in order: a second declaration is an error. Returns the
    names seen (name -> (file, kind)), the book's own code (not the engine's) and the files it loaded."""
    ch = page.parent
    inline = '\n'.join(INLINE.findall(html))
    seen, own, files = {}, [inline], []   # own: the chapter's code and the book's scripts, not the engine's
    for src in SRC.findall(html) + ['(chapter)']:
        if src == '(chapter)':
            text, name = inline, 'chapter'
        else:
            f = (ch / src).resolve()
            if f.suffix != '.js' or not f.exists() or f.name in ('timings.js', 'mathjax.js'):   # MathJax declares no globals
                continue
            text, name = f.read_text(encoding='utf-8'), f.name
            files.append(f)
            if (f.parent.name != 'lib' or f.name not in ENGINE_FILES) and not f.name.endswith('.min.js'):   # a vendored library is not the book's code
                own.append(text)
        for ident, kind, line in decls(text):
            if ident in seen:
                first, k0 = seen[ident]
                what = '替换了' if kind.startswith('function') and k0.startswith('function') else '重新声明了'
                err('global', f'{name}:{line} {what} {first} 的 {ident}')
            else:
                seen[ident] = (name, kind)
    return seen, own, files


NODE = {}   # file -> node --check's first message (None when it parses), so a lib file shared by chapters runs once


def node_check(f, label, err, warn):
    """A syntax error stops the whole script in the browser (a stray // that swallows the rest of a line, a brace
    left open), which the regex checks here cannot see: node --check parses it as the browser would."""
    if 'node' not in NODE:
        NODE['node'] = shutil.which('node')
        if not NODE['node']:
            warn('syntax', '没有安装 node，所以没有解析任何脚本：语法错误会被放过（装好 Node 才会检查）')
    if not NODE['node']:
        return
    if f not in NODE:
        r = subprocess.run([NODE['node'], '--check', str(f)], capture_output=True, text=True)
        lines = [x for x in r.stderr.splitlines() if x.strip()]
        where = next((x for x in lines if re.search(r':\d+$', x)), '')
        what = next((x for x in lines if re.match(r'\w*Error\b', x)), lines[-1] if lines else '无法解析')
        NODE[f] = None if r.returncode == 0 else f"{what}，位于第 {where.rsplit(':', 1)[-1] or '?'} 行"
    if NODE[f]:
        err('syntax', f'{label}：{NODE[f]}；浏览器会在那里停下这一整段脚本')


def syntax(page, html, files, err, warn):
    """node --check on each script the page loads and on each inline <script>."""
    for f in files:
        if not f.name.endswith('.min.js'):
            node_check(f, f.name, err, warn)
    with tempfile.TemporaryDirectory() as tmp:
        for k, body in enumerate(INLINE.findall(html)):
            if body.strip():
                f = Path(tmp) / f'{k}.js'; f.write_text(body, encoding='utf-8')
                node_check(f, f'{page.name} <script> #{k + 1}', err, warn)
                NODE.pop(f, None)   # temp names repeat between pages


def lint_page(page, label, out):
    """A page beside the chapters that loads the engine (a banner, a poster, a scratch page): its globals and syntax."""
    err = lambda kind, msg: out.append(('E', kind, f'{label}: {msg}'))
    warn = lambda kind, msg: out.append(('W', kind, f'{label}: {msg}'))
    html = re.sub(r'<!--.*?-->', '', page.read_text(encoding='utf-8'), flags=re.S)
    _, _, files = page_globals(page, html, err)
    syntax(page, html, files, err, warn)


def lint_chapter(ch, content, out):
    err = lambda kind, msg: out.append(('E', kind, f'{ch.name}: {msg}'))
    warn = lambda kind, msg: out.append(('W', kind, f'{ch.name}: {msg}'))
    html = re.sub(r'<!--.*?-->', '', (ch / 'index.html').read_text(encoding='utf-8'), flags=re.S)   # a commented-out <script> loads nothing
    inline = '\n'.join(INLINE.findall(html))
    seen, own, files = page_globals(ch / 'index.html', html, err)
    syntax(ch / 'index.html', html, files, err, warn)
    # the engine's window properties (sound), which a page's own top-level name hides from the engine and export.py
    if 'engine.js' in {Path(x).name for x in SRC.findall(html)}:
        for ident in sorted(WINDOW_PROPS & set(seen)):
            name, kind = seen[ident]
            if name not in ENGINE_FILES:
                warn('global', f"{name} 声明了 {ident}（{kind}），它是引擎声音系统的 window 属性：引擎的 "
                     f"sfx()/music() 列表和 export.py 的混音会漏掉它（旧书自己的播放器是故意这么做的）；给它改个名")
    # maths helpers used without math.js (they left engine.js after the engine-v1 tag)
    math = (ch / '../lib/math.js').resolve()
    loaded = {Path(s).name for s in SRC.findall(html)}
    if 'engine.js' in loaded and 'math.js' not in loaded and math.exists():
        names = {d[0] for d in decls(math.read_text(encoding='utf-8'))} - set(seen)
        code = [depth0(text)[0] for text in own]
        local = {m.group(2) for c in code for m in DECL.finditer(c)} | {n for c in code for n in LOCAL.findall(c)}
        local |= {n for c in code for n in METHOD.findall(c)}
        local |= {n for c in code for d in DESTRUCT.findall(c) for n in re.findall(r'[A-Za-z_$][\w$]*', DKEY.sub(' ', d))}
        local |= {n for c in code for p in PARAMS.findall(c) for n in re.findall(r'[A-Za-z_$][\w$]*', ''.join(p))}
        used = sorted({w for c in code for w in USE.findall(c)} & names - local)
        if used:
            err('math', f"用了 lib/math.js 里的 {', '.join(used)}：请在 engine.js 之后紧接着加载 ../lib/math.js")
    # sound files the page names: sfx(beat, t, 'name') plays audio/sfx/name.mp3, music('file') a file beside the page
    # the chapter's own code: a book library's sfx() plays only in the chapters that call its helper
    here = [inline] + [(ch / x).read_text(encoding='utf-8') for x in SRC.findall(html)
                       if (ch / x).suffix == '.js' and (ch / x).exists() and (ch / x).resolve().parent == ch.resolve() and Path(x).name != 'timings.js']
    code = '\n'.join(re.sub(r'(?<![:\\])//[^\n]*', '', re.sub(r'/\*.*?\*/', '', c, flags=re.S)) for c in here)   # not commented out
    names = {('sfx', f'audio/sfx/{n}.mp3') for n in SFXCALL.findall(code)} | {('music', f) for f in MUSICCALL.findall(code)}
    for kind, f in sorted(names):
        if not (ch / f).exists():
            err('sound', f'{kind}() 指向 {f}，但文件不存在' + ('（用 sfx.py 生成）' if kind == 'sfx' else ''))
    # beats, audio, marks
    lang = (re.search(r"""language:\s*['"](\w+)['"]""", inline) or [None, 'en'])[1]
    tpath = ch / 'audio' / lang / 'timings.js'
    starts = [(m.start(), m.group(1)) for m in BEAT.finditer(inline)]
    ids = [b for _, b in starts]
    code = depth0(inline)[0]
    silent = {b for pos, b in starts if len(s := slots(code, pos)) > 3 and re.search(r'\bdur\s*:', s[3])}   # { dur: s }: no clip
    if not tpath.exists() and not (ids and set(ids) <= silent):
        return err('beat', f'没有 audio/{lang}/timings.js')
    T = timings(tpath) if tpath.exists() else {}
    if not ids:
        warn('beat', "认不出任何 beat（应为 ['id', 'title', (m, D) => …]）；没有检查 marks")
    for b in ids:
        if b in silent and b not in T:
            continue
        if b not in T:
            err('beat', f'beat {b} 没有 timings')
        elif not (ch / 'audio' / lang / f'{b}.mp3').exists():
            err('beat', f'beat {b} 没有 MP3')
    every = {k for v in T.values() for k in v.get('marks', {})}
    for i, (pos, b) in enumerate(starts):
        body = inline[pos:starts[i + 1][0] if i + 1 < len(starts) else len(inline)]
        for k in sorted(set(MCALL.findall(body))):
            if k not in every:
                err('mark', f"beat {b} 里的 m('{k}') 不是任何 beat 的 mark")
            elif b in T and k not in T[b].get('marks', {}):
                warn('mark', f"beat {b} 里的 m('{k}') 不在它自己的 marks 里")
    # listen and find (findWords): every clip a stop can play exists, and every word asked for is a thing's
    if any(FIND.search(depth0(c)[0]) for c in own):
        if not re.search(r'\bfilm\s*[:=]\s*true', inline):
            warn('word', '调用了 findWords()，但 CHAPTER.film 不是 true：本章会按课文片播放，没有音乐或音效')
        clips, things, asks, loose = {}, set(), set(), 0   # clip -> what plays it
        for c in own:
            code = depth0(c)[0]
            def lit(at, o, key):   # the string literal after key: in the object o at code[at], or None
                k = re.search(rf'(?<![\w$.]){key}\s*:\s*([\'"`])', o)
                return k and c[at + k.end():c.index(k.group(1), at + k.end())]
            for m in OBJ.finditer(code):   # { … word: … }: a thing (it has g:) or an ask
                o, at = m.group(0), m.start()
                if not re.search(r'(?<![\w$.])word\s*:', o):
                    continue
                w = lit(at, o, 'word')
                thing = re.search(r'(?<![\w$.])g\s*:', o)
                if not w:
                    loose += 1; continue
                bare = ''.join(c for c in w.lower() if not unicodedata.category(c).startswith('M') and c != 'ـ')
                slug = re.sub(r'[\W_]+', '-', bare).strip('-')   # as the engine names it: no vowel marks, no ـ
                if thing:
                    things.add(w)
                    clips.setdefault(lit(at, o, 'clip') or 'w-' + slug, f'东西 "{w}"')
                else:   # an ask: its question (no default) and the short one again
                    asks.add(w)
                    q = lit(at, o, 'clip')
                    if q: clips.setdefault(q, f'针对 "{w}" 的提问')
                    elif re.search(r'(?<![\w$.])clip\s*:', o): loose += 1
                    else: err('word', f'针对 "{w}" 的提问没有 clip:（它的问题，例如 clip: \'q-{slug}\'）')
                    clips.setdefault(lit(at, o, 'again') or 'r-' + slug, f'针对 "{w}" 的提问（again）')
            for m in FIND.finditer(code):   # the stop's own lines: findWords(things, asks, done, { end, there })
                args = slots(code, m.end() - 1)
                opts, at = (args[3], m.end() + sum(len(x) + 1 for x in args[:3])) if len(args) > 3 else ('', 0)
                for key, dflt in (('end', 'q-done'), ('there', 'q-there')):
                    name = lit(at, opts, key) or dflt
                    clips.setdefault(name, f'findWords {key}' + ('（默认）' if name == dflt else ''))
        for name, who in clips.items():
            if not (ch / 'audio' / lang / f'{name}.mp3').exists():
                err('word', f'{who} 要播放 audio/{lang}/{name}.mp3，但文件不存在：在旁白里加上 "{name}": "<它那句话>"，再跑 tts.py')
        if not (ch / 'audio' / 'sfx' / 'chime.mp3').exists():
            err('word', 'findWords 每找到一个东西后会播放 audio/sfx/chime.mp3，但文件不存在（音效由 sfx.py 生成）')
        for w in sorted(asks - things) if things and not loose else []:
            err('word', f'findWords 问的是 "{w}"，但本章没有任何东西的 word 是 \'{w}\'')
        if loose:
            warn('word', f"调用 findWords() 时有 {loose} 个东西或提问的 word 或 clip "
                         "没有写成字面量（word: 'bird'，clip: 'q-bird'）：它们的音频没有检查，也没有把提问与东西对照")
    # narration against the generated audio
    nar = content / ch.name / f'narration.{lang}.json'
    if nar.exists():
        N = json.loads(nar.read_text(encoding='utf-8-sig')).get('beats', {})
        for b, text in N.items():
            said = text['text'] if isinstance(text, dict) else text   # the marks are in what is said
            if isinstance(text, dict):   # a beat with a speaker; its caption is the subtitle when it has one
                text = text.get('sub') or text['text']
            if b not in T:
                err('stale', f'旁白 beat {b} 没有 timings')
                continue
            said_marks, timed = set(MARK.findall(said)), set(T[b].get('marks', {}))
            if bad := re.search(r'\[\[[^\]]*\]?\]?|\]\]', MARK.sub('', said)):
                err('mark', f"beat {b}：{bad.group(0)!r} 不是 [[mark]]（mark 的名字只能有字母、数字和 _）：配音会把它念出来，"
                            "字幕也会显示它")
            if said_marks - timed:
                err('stale', f"beat {b}：旁白里的 marks {', '.join(sorted(said_marks - timed))} 不在 timings.js 里")
            if timed - said_marks:
                warn('mark', f"beat {b}：marks {', '.join(sorted(timed - said_marks))} 只在 timings.js 里有（手工加的？"
                             "下次配音运行会丢掉它们：只属于页面的时间应写进页面）")
            cues = ' '.join(c[1] for c in T[b].get('cues', []))
            if cues and words(text) != words(cues):
                err('stale', f'beat {b}：旁白文本与生成的音频不一致')
    else:
        warn('stale', f'{nar} 没有旁白：未检查旁白（用 --content 指定）')


def lint_style(brief, out):
    p = brief / 'style.json'
    if not p.exists():
        return
    try:
        s = json.loads(p.read_text(encoding='utf-8'))
    except ValueError as e:
        return out.append(('E', 'style', f'style.json：{e}'))
    missing = [k for k in ('schema', 'tier', 'book', 'words', 'look', 'voice') if k not in s]
    if missing:
        out.append(('E', 'style', f'style.json 缺少 {", ".join(missing)}'))


def main_checkout(root):
    """The main checkout when root is a git worktree (its git common dir's parent), else None."""
    try:
        d = subprocess.run(['git', '-C', str(root), 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                           capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    m = Path(d).parent
    return m if m.resolve() != root.resolve() else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('book', type=Path, help='site/ 里的书文件夹')
    ap.add_argument('chapters', nargs='*', help='chNN（默认：全部）')
    ap.add_argument('--content', type=Path)
    ap.add_argument('--brief', type=Path)
    a = ap.parse_args()
    root, slug = a.book.resolve().parent.parent, a.book.resolve().name
    legacy = not (root / 'content' / slug).is_dir() and any((root / 'content').glob('ch[0-9]*'))   # the first book's content/chNN
    content = a.content or root / 'content' / ('' if legacy else slug)
    brief = a.brief or root / 'books' / slug
    main_root = main_checkout(root) if not (a.content and a.brief) else None
    for name, d in (('content', content), ('books', brief)):
        if not d.is_dir() and main_root and (main_root / name / slug).is_dir():   # git-ignored, so absent in a worktree
            d = main_root / name / slug
            print(f'说明：{name}/{slug} 不在这个 worktree 里：改用主检出里的 {d}')
            content, brief = (d, brief) if name == 'content' else (content, d)
    chs = [a.book / c for c in a.chapters] if a.chapters else sorted(a.book.glob('ch[0-9]*'))
    out, pages = [], []
    if not a.chapters:   # the book's other pages that load the engine; one with its own BEATS (a special edition) is a chapter
        for page in sorted(a.book.rglob('*.html')):
            if page.parent in chs or page == a.book / 'index.html' or 'engine.js' not in page.read_text(encoding='utf-8'):
                continue
            if page.name == 'index.html' and OWN_BEATS.search(page.read_text(encoding='utf-8')):
                chs.append(page.parent); print(f'说明：{page.parent.relative_to(a.book).as_posix()} 有 BEATS：按一章检查')
            else:
                pages.append(page)
    if not chs:
        sys.exit(f'{a.book}：这里没有 chNN 文件夹' + (
            '：没有章节的页面（滚动故事或可探索地图）不归 lint 管：用滚动套件的 e2e.py 或 explore.py check 检查它'
            if (a.book / 'index.html').exists() else '：这是 site/ 里的书文件夹吗？'))
    for ch in chs:
        if (ch / 'index.html').exists():
            lint_chapter(ch, content, out)
        else:
            out.append(('E', 'path', f'{ch}：没有 index.html（章节名写错了？）'))
    for page in pages:   # a clash or a syntax error stops them too
        lint_page(page, page.relative_to(a.book).as_posix(), out)
    lint_style(brief, out)
    for level, kind, msg in out:
        print(f'{"错误" if level == "E" else "警告"} {kind:6} {msg}')
    n = sum(level == 'E' for level, _, _ in out)
    print(f'{len(chs)} 章：{n} 个错误，{len(out) - n} 个警告')
    sys.exit(1 if n else 0)


if __name__ == '__main__':
    main()
