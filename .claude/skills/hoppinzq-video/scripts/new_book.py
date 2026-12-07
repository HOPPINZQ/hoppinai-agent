#!/usr/bin/env python3
"""为一种片子开一套目录：引擎、套件文件与工作目录。

    python3 new_book.py lesson history                 # 课文片：封面与目录，ch01 来自课文模板
    python3 new_book.py picture jokes                  # 绘本片：系列页、纸质套件、scene1、sets.js
    python3 new_book.py picture fox --painted          # 手绘风：加 painted.json（painted.py 的清单）
    python3 new_book.py documentary film               # 纪录片：film.js 套件 + 放致谢的系列页
    python3 new_book.py shorts short --maps            # 竖屏短视频，这里带地图套件（纪录片也能用 --maps）
    python3 new_book.py lesson motion --clay           # 除 scroll/explore 外任意档，再加黏土套件（Blender 出图）
    python3 new_book.py scroll story                   # 滚动页：scroll.js 套件与四步示例，不跑引擎
    python3 new_book.py explore italy                  # 可探索地图：探索套件与示例（不用引擎、没有章节）
    python3 new_book.py lesson stats --chapter 9 --lang ja --root ~/work
    python3 new_book.py --selftest                     # 使用者先写的文件会被保留（不需要引擎）

在放着 site/、books/、content/、tools/ 的那一层运行（或用 --root 指定）。已有 site/<书>/ 时拒绝执行，所以绝不覆盖已有
工作；要做一本已有的书，就从它自己的文件接着来。某一步失败时（engine.py 既没网络也没有本地 engine/），刚建的
site/<书>/ 会被删掉，好让重跑成立。引擎来自 engine.py（就近用仓库里的 engine/，本 fork 已内置在 SKILL/engine/）。
slug 决定目录名与访问路径，所以只能是小写字母、数字与连字符（"../x" 或 "My Book" 会被拦下并建议一个改法）。
--chapter N 从第 N 章开始（CHAPTER.number 为 N，暂时没有 next）；已有书的下一章，是复制最后一章的目录并改 CHAPTER
（见 references/core/publish.md）。
它只复制与新建；打印出来的下一步是配音、音效、烘焙（绘本片的声音步骤还会同时写进 tools/<书>/audio.sh，本 skill 的路径
已经填好）。它也会把该档的 style.json 模板拷进 books/<书>/——那是风格那轮对话要填的文件（core/style.md）。books/、
content/ 里已有的文件（先写好的旁白、已有的 style.json）会被保留，输出里会点名。
可探索地图（explore）是一个页面：site/<书>/index.html，用它自己的播放器（lib/explore.js），不是引擎：不跑 engine.py、
没有章节目录；它的旁白文件是 content/<书>/narration.<lang>.json，由 explore.py 从页面卡片填出来。绘本片与纪录片的系列页
会显示 img/cover.webp，这一步不会自己生成它：输出里说了怎么做（用 shot.py 截一帧）。
"""
import argparse, json, re, shlex, shutil, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
T = HERE.parent / 'assets' / 'templates'
PB, DK, SK, MK, SC, EK = T / 'picture-book', T / 'documentary', T / 'shorts', T / 'maps', T / 'scroll', T / 'explore'


# Languages written right to left: their pages say dir="rtl" from the first paint (the engine would set it after loading,
# a scroll or explore page has no engine to do it). The engine keeps the stage and the player bar left to right.
RTL = {'ar', 'he', 'fa', 'ur'}
# A one-language Edge voice for the book's language, written into the narration file and style.json in place of the
# kit's English one (core/sound.md, Voices); a language not listed keeps the English voice, and the output says so.
VOICES = {'ar': 'ar-SA-HamedNeural', 'ru': 'ru-RU-DmitryNeural', 'zh': 'zh-CN-YunxiNeural', 'ja': 'ja-JP-KeitaNeural',
          'de': 'de-DE-ConradNeural', 'fr': 'fr-FR-HenriNeural', 'es': 'es-ES-AlvaroNeural'}


def base(lang: str) -> str:
    return lang.lower().split('-')[0]


def with_lang(html: str, lang: str) -> str:
    """把套件的 <html lang="en"> 改成本书的语言；右起语言再加 dir="rtl"。"""
    return html.replace('lang="en"', f'lang="{lang}"' + (' dir="rtl"' if base(lang) in RTL else ''))


def set_voice(narration: Path, style: Path, lang: str, fresh_style: bool):
    """把本书的语言写进旁白文件（音色）与刚拷来的 style.json（language 与 voice）。"""
    voice = VOICES.get(base(lang))
    n = json.loads(narration.read_text(encoding='utf-8'))
    if voice and n.get('engine', 'edge') == 'edge':
        n['voice'] = voice
        narration.write_text(json.dumps(n, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    else:
        print(f"注意：{narration.name} 保留套件的英文音色 {n.get('voice')!r}：跑 tts.py 之前先选一个 {lang} "
              f"的音色（edge-tts --list-voices）并写进去", file=sys.stderr)
    if n.get('voices'):   # 角色各自的音色（绘本片里的孩子与爸爸）：这里没有表能替他们配音
        cast = ', '.join(f"{who} {v.get('voice')!r}" for who, v in n['voices'].items())
        print(f"注意：{narration.name} 里的 'voices' 还是套件的英文音色（{cast}）：跑 tts.py 之前，"
              f"请给每个角色写本书语言（{lang}；edge-tts --list-voices）的音色", file=sys.stderr)
    style_language(style, lang, fresh_style)


def style_language(style: Path, lang: str, fresh_style: bool):
    """The book's language and its voice (when VOICES has one and the kit's style.json names one) in a style.json
    just copied; a style.json the book already had is left as it is."""
    voice = VOICES.get(base(lang))
    if fresh_style:
        s = re.sub(r'("language":\s*)"en"', rf'\1"{lang}"', style.read_text(encoding='utf-8'), count=1)
        if voice:
            s = re.sub(r'("voice":\s*\{[^}]*?"voice":\s*)"[^"]*"', rf'\1"{voice}"', s, count=1)
        style.write_text(s, encoding='utf-8')


def copy(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dst)


def keep_or_copy(src: Path, dst: Path) -> bool:
    """A kit file into books/, content/ or tools/, where the user may already have written one (a script written before
    the folder): an existing file is kept, and said so. True when it copied."""
    if dst.exists():
        print(f'kept {dst} (already there): the kit\'s {src.name} was not copied over it', file=sys.stderr)
        return False
    copy(src, dst)
    if dst.name == 'style.json':   # the kit's slug is an example's (madness, jokes): this book's is its folder's name
        dst.write_text(re.sub(r'("slug":\s*)"[^"]*"', lambda m: f'{m[1]}"{dst.parent.name}"', dst.read_text(encoding='utf-8'), count=1), encoding='utf-8')
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('kind', choices=['lesson', 'picture', 'documentary', 'shorts', 'scroll', 'explore'], help='做哪一档')
    ap.add_argument('book', help='书的 slug，例如 agent-03-todo')
    ap.add_argument('--chapter', type=int, default=1, help='样章的章号（默认 1）')
    ap.add_argument('--lang', default='zh', help="本书语言代码（本 fork 默认 zh）：决定旁白文件名、音频目录、<html lang>（ar/he/fa/ur 再加 dir=\"rtl\"）与 CHAPTER.language，并在 VOICES 有该项时为该语言挑一个 Edge 音色（zh 用 zh-CN-YunxiNeural 云希）")
    ap.add_argument('--maps', action='store_true', help='加上地图套件（纪录片与短视频）')
    ap.add_argument('--painted', action='store_true', help='绘本片用手绘外观：加 painted.json（painted.py 的清单）')
    ap.add_argument('--clay', action='store_true', help='加黏土套件：lib/clay.js，以及要用 Blender 渲染的 books/<书>/art/clay/scene.py（references/core/clay.md）')
    ap.add_argument('--root', default='.', help='放着 site/、books/、content/、tools/ 的目录（默认当前目录）')
    a = ap.parse_args()
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', a.book):   # it names folders and URLs: "../x" would land outside site/
        fix = re.sub(r'[^a-z0-9]+', '-', a.book.lower()).strip('-') or 'my-book'
        sys.exit(f'{a.book!r}：slug 只能用小写字母、数字与连字符（它决定目录与访问路径 /{fix}/）；试试 {fix}')
    if a.chapter < 1: sys.exit(f'--chapter {a.chapter}：章号从 1 开始数')

    root = Path(a.root).expanduser().resolve()
    ch = f'ch{a.chapter:02d}'
    site, work, content = root / 'site' / a.book, root / 'books' / a.book, root / 'content' / a.book / ch
    if a.kind == 'explore':   # one page, no chapters
        content = root / 'content' / a.book
    if site.exists():
        sys.exit(f'{site} 已存在：从它自己的文件接着做，或换一个 slug')
    if a.maps and a.kind not in ('documentary', 'shorts'):
        sys.exit('--maps 只用于纪录片与短视频')
    if a.painted and a.kind != 'picture':
        sys.exit('--painted 只用于绘本片')
    if a.clay and a.kind in ('scroll', 'explore'):
        sys.exit('--clay 只用于跑引擎的档（lesson、picture、documentary、shorts）')
    try:
        if a.kind == 'scroll': start_scroll(a, root, site, work)
        else: (explore if a.kind == 'explore' else start)(a, root, ch, site, work, content)
    except BaseException:
        shutil.rmtree(site, ignore_errors=True)   # a half-made site/<book>/ would block the rerun
        raise


def start(a, root, ch, site, work, content):
    for d in (site / 'lib', site / 'img', site / ch, content, root / 'tools' / a.book):
        d.mkdir(parents=True, exist_ok=True)
    # engine.py first: it refuses a lib/ that already holds files but no engine
    if subprocess.run([sys.executable, str(HERE / 'engine.py'), str(site)]).returncode:
        sys.exit(f'engine.py 失败；{site} 已删除，引擎可用后重跑')
    narration = content / f'narration.{a.lang}.json'
    style = work / 'style.json'   # the tier's template, the start of the style conversation (core/style.md)
    fresh_style = keep_or_copy({'lesson': T, 'picture': PB, 'documentary': DK, 'shorts': SK}[a.kind] / 'style.json', style)
    fresh_narration = True

    if a.lang == 'en':   # 本 fork 的套件示例旁白与占位文案是中文（默认就是中文书）
        print("注意：本 fork 的套件示例旁白与模板占位文案是中文；做英文书时把 narration 与章节页里的示例文字改回英文。", file=sys.stderr)

    if a.kind == 'lesson':
        for d in ('chapters', 'images/inbox'):
            (work / d).mkdir(parents=True, exist_ok=True)
        copy(T / 'book.html', site / 'index.html')
        copy(T / 'unit-art.js', site / 'unit-art.js')
        copy(T / 'chapter.html', site / ch / 'index.html')
        fresh_narration = keep_or_copy(T / 'narration.en.json', narration)
    elif a.kind == 'picture':
        for d in (site / 'img' / 'puppets', work / 'art', site / ch / 'audio' / 'sfx'):
            d.mkdir(parents=True, exist_ok=True)
        copy(PB / 'series.html', site / 'index.html')
        for f in (PB / 'lib').glob('*.js'):
            copy(f, site / 'lib' / f.name)
        copy(PB / 'chapter.html', site / ch / 'index.html')
        copy(PB / 'scene1.js', site / ch / 'scene1.js')
        keep_or_copy(PB / 'sets.js', work / 'art' / 'sets.js')
        if a.painted:   # painted.py's manifest: only a painted look places generated pictures
            keep_or_copy(PB / 'painted.json', work / 'art' / 'painted.json')
        fresh_narration = keep_or_copy(PB / 'narration.en.json', narration)
        (site / 'img' / 'puppets' / 'baked.js').write_text('window.BAKED = {};\n')   # until bake_puppets.py runs
    else:
        (work / 'art' / ('found' if a.kind == 'documentary' else '')).mkdir(parents=True, exist_ok=True)
        (work / 'music').mkdir(exist_ok=True)   # the recordings and their music/SOURCES.tsv (films.md, The folder)
        kit = DK if a.kind == 'documentary' else SK
        copy(kit / 'lib', site / 'lib')   # over engine.py's lib/, its book.css replacing the default
        if a.kind == 'shorts':
            copy(DK / 'lib' / 'fonts.css', site / 'lib' / 'fonts.css')
            copy(DK / 'lib' / 'fonts', site / 'lib' / 'fonts')
            (site / ch / 'audio' / 'sfx').mkdir(parents=True, exist_ok=True)
        else:
            copy(PB / 'series.html', site / 'index.html')   # a single film is a series of one
            if subprocess.run([sys.executable, str(HERE / 'commons.py'), 'credits', str(site / 'index.html')], stdout=subprocess.DEVNULL).returncode:
                sys.exit('commons.py credits 没能在系列页里加上致谢一节')
        copy(kit / 'chapter.html', site / ch / 'index.html')
        fresh_narration = keep_or_copy(kit / 'narration.en.json', narration)
        (site / 'img' / 'art.js').write_text('window.ART = {};\n')   # prep.py fills it
        if a.maps:
            for f in (MK / 'lib').glob('*.js'):
                copy(f, site / 'lib' / f.name)

    if a.clay:   # the page-side loader, and a scene that finds this kit wherever the Skill is installed
        copy(T / 'clay' / 'lib' / 'clay.js', site / 'lib' / 'clay.js')
        (work / 'art' / 'clay').mkdir(parents=True, exist_ok=True)
        scene, dst = (T / 'clay' / 'scene.py').read_text(encoding='utf-8'), work / 'art' / 'clay' / 'scene.py'
        if dst.exists():
            print(f'保留 {dst}（已存在）：没有用套件的 scene.py 覆盖它', file=sys.stderr)
        else:
            dst.write_text(scene.replace("KIT = ''", f'KIT = {str(HERE)!r}', 1), encoding='utf-8')

    if fresh_style:   # the kit's sample slug ("madness", "jokes") is this book's
        style.write_text(re.sub(r'("slug":\s*)"[^"]*"', rf'\1"{a.book}"', style.read_text(encoding='utf-8'), count=1), encoding='utf-8')
    if a.chapter != 1:   # the template is chapter 1, and a short's points on to ch02: this one has no next yet
        page = site / ch / 'index.html'
        page.write_text(re.sub(r"(const CHAPTER = \{ number: )1,", rf"\g<1>{a.chapter},", page.read_text(encoding='utf-8'), count=1)
                        .replace(", next: '../ch02/' }", " }", 1), encoding='utf-8')
    if a.lang != 'en':   # the pages name the book's language: <html lang>, CHAPTER.language and the audio/<lang>/ paths
        for f in (site / 'index.html', *(site / ch).glob('*.*')):
            if f.is_file() and f.suffix in ('.html', '.js'):
                s = f.read_text(encoding='utf-8')
                f.write_text(with_lang(s, a.lang).replace("language: 'en'", f"language: '{a.lang}'")
                             .replace('audio/en/', f'audio/{a.lang}/'), encoding='utf-8')
        if fresh_narration:
            set_voice(narration, style, a.lang, fresh_style)
        else:   # the book's own narration file: its voice stands
            style_language(style, a.lang, fresh_style)

    q = lambda p: shlex.quote(str(p.relative_to(root) if p.is_relative_to(root) else p))   # a path with spaces still pastes
    S, A = q(HERE), site / ch / 'audio' / a.lang
    print(f'\n{a.kind} 的书已建好：{q(site)}/（样章 {ch}），style.json 模板在 {q(style)}；下一步：')
    print(f'  uv run --with edge-tts python3 {S}/tts.py {q(narration)} {q(A)}')
    if a.kind == 'picture':
        sh = root / 'tools' / a.book / 'audio.sh'
        if keep_or_write(sh, audio_sh(root, a.book, ch, a.lang)):
            sh.chmod(0o755)
        print(f'  sh {q(sh)}   # 示例那一集的整套声音：tts.py、level.py、mouths.py、join.py、sfx.py；'
              '把这一集的场景写进它的 join.py 那一行')
        print('  然后是 bake_sets.py、各场次、bake_puppets.py（references/picture-books/stories.md）')
    if a.kind == 'shorts':
        print(f'  uv run --with numpy python3 {S}/sfx.py {q(site / ch / "audio" / "sfx")} whoosh bang tick thud')
    if a.clay:
        print(f'  blender --background --factory-startup --python-exit-code 1 --python {q(work / "art" / "clay" / "scene.py")} -- --draft   # 先看 PNG，再去掉 --draft 重跑一遍')
        print(f'  章节页要在 engine.js 之后加载 ../img/clay/clay.js 与 ../lib/clay.js（{q(T / "clay" / "example.html")} 给了一幕的例子）')
    if a.maps:
        print(f'  python3 {S}/geo.py {q(site / "img")}   # the paper map\'s data; add --regions, --detail as the film needs')
        print(f'  uv run --with pillow python3 {S}/geo.py {q(site / "img")} --globe {q(site / "lib")}   # only if a beat uses the globe')
        print('  然后把章节页里地图那几行的注释去掉')
    print(f'  python3 {S}/serve.py 8765 site   # 然后打开 http://localhost:8765/{a.book}/{ch}/（端口被占就换一个）')
    if a.kind == 'documentary':
        print(f'  每次下载之后刷新系列页的致谢：python3 {S}/commons.py credits {q(site / "index.html")} '
              f'{q(work / "art" / "found" / "SOURCES.tsv")} {q(work / "music" / "SOURCES.tsv")}')
    if a.kind in ('picture', 'documentary'):   # the series page's header picture: no step makes it on its own
        print(f'  之后再做系列页的 img/cover.webp（它存在之前 <img> 是注释着的）：uv run --with playwright --with pillow '
              f'python {S}/shot.py {ch} --out {q(work / "review" / "stills")} 幕:秒 --webp 1400 --name cover '
              f'--url http://localhost:8765/{a.book}/，再拷到 {q(site / "img")}/')



def keep_or_write(dst: Path, text: str) -> bool:
    """针对就地生成的文件（不是拷贝来的）的 keep_or_copy。"""
    if dst.exists():
        print(f'保留 {dst}（已存在）：没有覆盖', file=sys.stderr)
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text, encoding='utf-8')
    return True


def audio_sh(root, book, ch, lang):
    """绘本片的声音命令清单（stories.md 的书目录一节），本 skill 的路径已经填好。"""
    q = lambda x: shlex.quote(str(x))
    return f"""#!/bin/sh
# The sound of {book} {ch}, from the narration file: rerun it after any change to the narration (stories.md, Sound).
# As written it voices the kit's sample episode; put this episode's scenes and clips in the join.py line.
set -e
SKILL={q(HERE.parent)}
cd {q(root)}
BOOK={q(book)}; A="site/$BOOK/{ch}/audio/{lang}"; N="content/$BOOK/{ch}/narration.{lang}.json"
uv run --with edge-tts python "$SKILL/scripts/tts.py" "$N" "$A"
python3 "$SKILL/scripts/level.py" "$A"/*.mp3
python3 "$SKILL/scripts/mouths.py" "$N" "$A"
python3 "$SKILL/scripts/join.py" "$A" scene1=s01,s02,s02b,s03 --words "$N"
uv run --with numpy python "$SKILL/scripts/sfx.py" "site/$BOOK/{ch}/audio/sfx" knock chime room   # the sample's knock, the find stop's chime, the room-tone bed
"""


def start_scroll(a, root, site, work):
    """滚动页跑在引擎之外：不跑 engine.py、没有章节、没有旁白（references/films/scroll.md）。"""
    if a.chapter != 1:
        print('--chapter 被忽略：滚动页是一整个页面，不分章', file=sys.stderr)
    for f in ('index.html', 'story.js', 'lib', 'img'):
        copy(SC / f, site / f)
    copy(DK / 'lib' / 'fonts.css', site / 'lib' / 'fonts.css')
    copy(DK / 'lib' / 'fonts', site / 'lib' / 'fonts')
    fresh_style = keep_or_copy(SC / 'style.json', work / 'style.json')
    if a.lang != 'en':
        style_language(work / 'style.json', a.lang, fresh_style)   # its language only: a scroll page has no voice
        f = site / 'index.html'
        f.write_text(with_lang(f.read_text(encoding='utf-8'), a.lang), encoding='utf-8')
    q = lambda p: shlex.quote(str(p.relative_to(root) if p.is_relative_to(root) else p))
    S = q(HERE)
    print(f'\n滚动页已建好：{q(site)}/（四步示例：index.html、story.js），style.json 模板在 '
          f'{q(work / "style.json")}；下一步：')
    print(f'  python3 {S}/serve.py 8765 site   # 然后打开 http://localhost:8765/{a.book}/（端口被占就换一个）')
    print(f'  uv run --with playwright python3 {q(SC / "e2e.py")} http://localhost:8765/{a.book}/ '
          f'--out {q(work / "review" / "scroll")}')
    print(f'  用本书自己的地图数据覆盖示例的 img/geo-lite.js：python3 {S}/geo.py {q(site / "img")} [--regions ...] [--cities ...]')
    print(f'  故事里没有世界地图时：等示例的地图场景删干净后，去掉 {q(site / "img" / "geo-lite.js")}（75 KB）与 index.html 里那行 <script>')


def explore(a, root, ch, site, work, content):
    """可探索地图：整份拷贝套件的页面、播放器与示例数据；它跑在任何配音步骤之前。"""
    for d in (content, work / 'review', root / 'tools' / a.book):
        d.mkdir(parents=True, exist_ok=True)
    shutil.copytree(EK, site, ignore=shutil.ignore_patterns('style.json'))
    fresh_style = keep_or_copy(EK / 'style.json', work / 'style.json')
    nar_file, voice = content / f'narration.{a.lang}.json', VOICES.get(base(a.lang))
    if a.lang != 'en':
        style_language(work / 'style.json', a.lang, fresh_style)
        if nar_file.exists():
            pass   # the book's own choice stands
        elif voice:   # explore.py narration fills in the beats and keeps these keys
            nar_file.write_text(json.dumps({'engine': 'edge', 'voice': voice, 'rate': '-4%'}, indent=2) + '\n', encoding='utf-8')
        else:
            print(f"注意：explore.py 会用英文音色新建 {nar_file.name}：跑 tts.py 之前，先选一个 {a.lang} 的音色"
                  f"（edge-tts --list-voices）写进去", file=sys.stderr)
    audio = site / 'audio' / a.lang
    audio.mkdir(parents=True, exist_ok=True)
    (audio / 'timings.js').write_text('window.TIMINGS = {};\n')   # until tts.py or eleven.py writes the clips: cards hold a reading time
    page = site / 'index.html'
    s = page.read_text(encoding='utf-8')
    page.write_text(with_lang(s, a.lang).replace('audio/en/', f'audio/{a.lang}/'), encoding='utf-8')
    q = lambda p: shlex.quote(str(p.relative_to(root) if p.is_relative_to(root) else p))
    S, url, nar = q(HERE), f'http://localhost:8765/{a.book}/', content / f'narration.{a.lang}.json'
    print(f'\n可探索页已建好：{q(site)}/（示例是 1859-1861 的意大利，要换掉它的数据），style.json 模板在 {q(work / "style.json")}；下一步：')
    print(f'  python3 {S}/serve.py 8765 site   # 然后打开 {url}（端口被占就换一个）')
    print(f'  python3 {S}/topo.py {q(site / "data" / "map.topo.json")} --iso ... --bbox ... --keep ... --cone ...   # 本书自己的地图')
    print(f'  uv run --with playwright python {S}/explore.py narration {url} {q(nar)}')
    print(f'  uv run --with edge-tts python3 {S}/tts.py {q(nar)} {q(audio)}')
    print(f'  uv run --with playwright python {S}/explore.py check {url}   # 然后是截图与帧时（references/explore/explore.md）')


def selftest():
    """A script and a style.json written before the folder survive new_book.py, for every kind (film #5: a documentary's
    narration file was once replaced by the kit's sample). The engine step is stubbed: this checks the copying only."""
    import tempfile, types
    real_run = subprocess.run
    # the engine step stubbed; commons.py credits (a documentary's credits section) runs for real
    subprocess.run = lambda *a, **k: real_run(*a, **k) if str(a[0][1]).endswith('commons.py') else types.SimpleNamespace(returncode=0)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for kind in ('lesson', 'picture', 'documentary', 'shorts', 'scroll', 'explore'):
                book, mine = f'b-{kind}', '{"mine": true}\n'
                nar = root / 'content' / book / ('' if kind == 'explore' else 'ch01') / 'narration.ja.json'
                own = [root / 'books' / book / 'style.json']
                own += [] if kind == 'scroll' else [nar]
                for f in own:
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_text(mine, encoding='utf-8')
                sys.argv = ['new_book.py', kind, book, '--lang', 'ja', '--root', tmp]
                main()
                for f in own:
                    assert f.read_text(encoding='utf-8') == mine, f'{kind}: {f} was overwritten'
                assert (root / 'site' / book).is_dir(), kind
            # a slug that would leave site/ stops; --chapter N numbers the page and points nowhere yet; a picture book's audio.sh
            for bad in ('../evil', 'Bad Slug'):
                sys.argv = ['new_book.py', 'lesson', bad, '--root', tmp]
                try: main(); raise AssertionError(f'{bad!r} was taken as a slug')
                except SystemExit as e: assert 'slug 只能用' in str(e), e
            assert not (root / 'evil').exists()
            sys.argv = ['new_book.py', 'shorts', 'b-two', '--chapter', '2', '--root', tmp]; main()
            page = (root / 'site' / 'b-two' / 'ch02' / 'index.html').read_text(encoding='utf-8')
            assert 'number: 2,' in page and "next: '../ch02/'" not in page, 'ch02 kept the template\'s number or next'
            assert '"slug": "b-two"' in (root / 'books' / 'b-two' / 'style.json').read_text(encoding='utf-8'), '套件的 slug 没被换掉'
            series = (root / 'site' / 'b-documentary' / 'index.html').read_text(encoding='utf-8')
            assert '<section class="credits"' in series and '<!-- /credits lists -->' in series, 'the documentary\'s series page has no credits section'
            sh = (root / 'tools' / 'b-picture' / 'audio.sh').read_text(encoding='utf-8')
            assert f'SKILL={shlex.quote(str(HERE.parent))}' in sh and 'narration.ja.json' in sh and 'audio/ja"' in sh, sh
    finally:
        subprocess.run = real_run
    print('new_book 自检通过：各档都会保留已存在的旁白文件与 style.json；非法 slug 被拦；--chapter N；audio.sh；纪录片系列页的致谢一节')


if __name__ == '__main__':
    selftest() if sys.argv[1:] == ['--selftest'] else main()
