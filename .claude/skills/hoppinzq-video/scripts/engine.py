#!/usr/bin/env python3
"""把 hoppinzq-video 的引擎复制进各本书，或检查各本里的副本是否一致。

    python3 engine.py site/history                 # 一本书
    python3 engine.py site                         # site/ 下每一本（凡有 lib/engine.js 的目录）
    python3 engine.py site --check                 # 只报告不一致的副本；有不一致时退出码 1
    python3 engine.py site --from ../my-engine     # 用本地引擎目录（自己的分支或正在改的那份）
    python3 engine.py site --from you/fork@main    # 用 GitHub 仓库里某个 tag/分支/提交的 engine/
    python3 engine.py site/stats --latex           # 同时复制 MathJax（章节里用了 TX() 的书）

引擎默认随本 skill 一起发行，就在 skill 根目录的 engine/ 里，离线可用；其次才看当前目录或
书本目录的上层有没有 engine/（上游仓库的工作副本）；两处都没有时，才退回 DEFAULT 指向的
最新 release 并按需下载，缓存放在 ~/.cache/hoppinzq-video/（可用 $XDG_CACHE_HOME 改）。
下载 release 时优先取随 release 附带的 engine 小包（上游命名为 papermorph-engine-vX.Y.tar.gz，
由 `git archive -o papermorph-engine-vX.Y.tar.gz engine-vX.Y engine` 生成），没有就退回整仓
tarball（几百 MB，只读到 engine/ 就停）。实际用到的来源会打印出来。

    python3 engine.py --selftest                   # 用本机起的小服务器测两条下载路径（不联网）

每本书在 lib/ 里留一份完整副本，所以它单独也能运行；要改引擎请改来源再同步，不要改副本。
lib/book.css 是这本书自己的设置，会覆盖引擎默认值；它由默认文件生成，之后不再被覆盖。
MathJax（engine/vendor/mathjax）只装进用 --latex 建的书；此后 lib/mathjax.js 与其他文件同样保持同步。
"""
import argparse, filecmp, os, shutil, sys, tarfile, tempfile, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent   # 本 skill 目录；内置引擎在 HERE/engine/

DEFAULT = 'DozenTwelve/Papermorph@engine-v2.16'   # 上游默认来源：内置引擎缺失时才用
OWN = 'book.css'
PACK = 'https://github.com/{repo}/releases/download/{ref}/papermorph-{ref}.tar.gz'   # 只含 engine/，约 1 MB
TARBALL = 'https://codeload.github.com/{repo}/tar.gz/{ref}'   # 整个仓库，数百 MB
LATEX = {'vendor/mathjax/tex-svg-full.js': 'mathjax.js', 'vendor/mathjax/LICENSE': 'mathjax-LICENSE.txt'}


def unpack(url, out, depth):
    """把 url 处 tar.gz 里的 engine/ 文件写入 out（engine/ 是每个成员路径的第 `depth` 段）；服务器没有这个
    文件时返回 False。"""
    seen = False
    try:
        # 边下边读，绝不在内存里保留整包；tarball 按路径顺序把同一目录的文件排在一起，所以第一个
        # 越过 engine/ 的路径就是结束
        with urllib.request.urlopen(url, timeout=60) as r, tarfile.open(fileobj=r, mode='r|gz') as tar:
            for m in tar:
                parts = m.name.split('/')
                inside = len(parts) > depth + 1 and parts[depth] == 'engine'
                if seen and not inside and len(parts) > depth and parts[depth] not in ('', 'engine'):
                    break
                if m.isfile() and inside:
                    seen = True
                    dst = out.joinpath(*parts[depth + 1:])
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(tar.extractfile(m).read())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        sys.exit(f'无法下载 {url}：{e}')
    except (OSError, tarfile.TarError) as e:
        sys.exit(f'无法下载 {url}：{e}')
    return True


def fetch(spec: str) -> Path:
    repo, _, ref = spec.partition('@')
    # release tag 永不改变，所以它的引擎会保留：下一本书无需重新下载
    cache = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'hoppinzq-video' / repo.replace('/', '-') / ref \
        if ref.startswith('engine-v') else None
    if cache and (cache / 'engine.js').exists():
        print(f'引擎 {spec} 取自缓存 {cache}', file=sys.stderr)
        return cache
    out = Path(tempfile.mkdtemp(prefix='hoppinzq-engine-'))
    keep = f'; kept in {cache}' if cache else ''
    if cache:   # 是 release：先取它附带的仅含引擎的小包
        url = PACK.format(repo=repo, ref=ref)
        print(f'正在下载 {url}{keep}', file=sys.stderr, flush=True)
    if not cache or not unpack(url, out, 0):
        if cache:
            print(f'release {ref} 没有 papermorph-{ref}.tar.gz，改从整仓 tarball 取 engine/', file=sys.stderr)
        url = TARBALL.format(repo=repo, ref=ref or 'main')
        print(f'正在下载 {url} 以取其 engine/（边下边读，读到 engine/ 之后即停止；engine/ 排在仓库庞大的 site/ 之前；'
              f'慢速网络下可能需要一分钟）{keep}', file=sys.stderr, flush=True)
        if not unpack(url, out, 1):   # <repo>-<ref>/engine/<path>
            sys.exit(f'无法下载 {url}：没找到（{spec} 得是一个仓库，以及它里面的 tag、分支或提交）')
    if not (out / 'engine.js').exists():
        sys.exit(f'{spec} 里没有 engine/engine.js')
    if cache:
        try:   # 要么完整要么不写：写了一半的缓存会被当成引擎
            cache.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(out, tmp := cache.with_name(cache.name + f'.{os.getpid()}'))
            os.replace(tmp, cache)
        except OSError as e:
            print(f'注意：引擎没有写入缓存（{e}）；下一本书会重新下载', file=sys.stderr)
    return out


def source(spec, target):
    if spec is None:   # 先用 skill 内置的 engine/，再看当前目录与书本的上层（上游工作副本）
        local = [d / 'engine' for d in (HERE, Path.cwd(), *target.resolve().parents) if (d / 'engine' / 'engine.js').exists()]
        spec = str(local[0]) if local else DEFAULT
        print(f'引擎来源: {spec}', file=sys.stderr)
    path = Path(spec)
    if path.is_dir():
        if not (path / 'engine.js').exists():
            sys.exit(f'{path} 里没有 engine.js')
        return path
    return fetch(spec)


def books(target: Path):
    if (target / 'lib' / 'engine.js').exists():
        return [target]
    found = sorted(p.parent.parent for p in target.glob('*/lib/engine.js'))
    if not found and (target / 'lib').is_dir() and any((target / 'lib').iterdir()):   # e.g. site/ with the bookshelf's lib/, before any book exists (an empty lib/ is a new book's)
        sys.exit(f'{target}/lib 里没有 engine.js，其下的书目录也都没有：请直接说明书本目录')
    return found or [target]   # or a new book


def selftest():
    """用本机服务模拟：带仅含引擎小包的 release、不带小包的 release、一个分支，以及缓存。"""
    import contextlib, functools, http.server, io, threading
    global PACK, TARBALL
    tmp = Path(tempfile.mkdtemp(prefix='hoppinzq-engine-test-'))
    os.environ['XDG_CACHE_HOME'] = str(tmp / 'cache')

    def tgz(path, files):
        path.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(path, 'w:gz') as tar:
            for name, text in files:
                info, data = tarfile.TarInfo(name), text.encode()
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))

    tgz(tmp / 'www/rel/engine-v9.1/papermorph-engine-v9.1.tar.gz', [('engine/engine.js', 'pack'), ('engine/vendor/m.js', 'm')])
    for ref in ('engine-v9.1', 'engine-v9.0', 'main'):
        tgz(tmp / f'www/code/{ref}.tar.gz', [(f'r-{ref}/README.md', ''), (f'r-{ref}/engine/engine.js', 'tarball ' + ref),
                                             (f'r-{ref}/engine/vendor/m.js', 'm'), (f'r-{ref}/site/x.js', 'site')])
    quiet = type('Quiet', (http.server.SimpleHTTPRequestHandler,), {'log_message': lambda *a: None})
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(quiet, directory=tmp / 'www'))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_port}'
    PACK, TARBALL = base + '/rel/{ref}/papermorph-{ref}.tar.gz', base + '/code/{ref}.tar.gz'

    def run(spec):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            out = fetch(spec)
        return out, (out / 'engine.js').read_text(encoding='utf-8'), err.getvalue()

    try:
        out, js, err = run('o/r@engine-v9.1')
        assert js == 'pack' and (out / 'vendor/m.js').exists() and '/code/' not in err, err
        out, js, err = run('o/r@engine-v9.0')
        assert js == 'tarball engine-v9.0' and '没有 papermorph-engine-v9.0.tar.gz' in err and not (out / 'site').exists(), err
        out, js, err = run('o/r@engine-v9.1')
        assert js == 'pack' and '取自缓存' in err and '正在下载' not in err, err
        out, js, err = run('o/r@main')
        assert js == 'tarball main' and '/rel/' not in err and '存入' not in err, err
    finally:
        server.shutdown()
        shutil.rmtree(tmp)
    print('引擎自检通过：release 小包、没有小包时回退整仓并说明、分支、缓存命中。')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('target', type=Path, help='一本书的目录，或放着许多书的目录')
    ap.add_argument('--from', dest='src', metavar='DIR|OWNER/REPO@REF', help=f'引擎来源（默认用 skill 内置的 engine/，否则 {DEFAULT}）')
    ap.add_argument('--check', action='store_true', help='只报告不一致的副本')
    ap.add_argument('--latex', action='store_true', help='同时复制 MathJax，供 TX() 公式')
    a = ap.parse_args()
    engine = source(a.src, a.target)
    shared = sorted(p for p in engine.iterdir() if p.suffix in ('.js', '.css') and p.name != OWN)
    stale = []
    for book in books(a.target):
        lib = book / 'lib'
        pairs = [(src, lib / src.name) for src in shared]
        if a.latex or (lib / 'mathjax.js').exists():
            pairs += [(engine / src, lib / dst) for src, dst in LATEX.items()]
        for src, dst in pairs:
            if dst.exists() and filecmp.cmp(src, dst, shallow=False):
                continue
            stale.append(dst)
            if not a.check:
                lib.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
        if not (lib / OWN).exists():
            stale.append(lib / OWN)
            if not a.check:
                shutil.copyfile(engine / OWN, lib / OWN)
    verb = '不一致' if a.check else '已更新'
    for p in stale:
        print(f'{verb}: {p}')
    if not stale:
        print('所有引擎副本都一致' if a.check else '无需更新')
    sys.exit(1 if a.check and stale else 0)


if __name__ == '__main__':
    selftest() if sys.argv[1:] == ['--selftest'] else main()
