#!/usr/bin/env python3
"""把做好的 hoppinzq-video 网页书（site/<book>/）打包成给 LMS 用的 SCORM 1.2 或 2004 zip。

    python3 scorm.py site/<book>                          # SCORM 2004 4th edition，只上报完成 -> dist/
    python3 scorm.py site/<book> --version 1.2            # SCORM 1.2，给较老的 LMS
    python3 scorm.py site/<book> --mastery 80             # 另在 80% 上报通过/未通过
    python3 scorm.py site/<book> --title "PSY101: Motivation" --out OUT

包会启动 launch.html，它打开一个 SCORM 会话，在 frame 里跑这本书。每个书页都会加上 scorm-bridge.js 上报进度。
site 目录本身不改。页面从 site/ 里书旁边的位置加载的文件（如课文封面用的书架 ../lib/books.css）会按相对
书的同一位置打包并点名；缺失或位于 site/ 之外则中止。

追踪：
  completion  每一章的完成卡都已到达
  score       所有章快问快答与练习的首次作答（每章取最好一次），0-100
  objectives  每章一个（ch01、ch02、……），各有自己的状态与分数
  --mastery   书完结后，另按这个分数上报通过/未通过
"""
import argparse
import json
import re
import sys
import zipfile
from html import escape
from pathlib import Path
from xml.sax.saxutils import quoteattr

RUNTIME = Path(__file__).resolve().parent.parent / 'assets' / 'scorm'
BRIDGE = 'scorm-bridge.js'
ENGINE_TAG = re.compile(r'(<script src="\.\./lib/engine\.js"></script>)')
CHARSET_TAG = re.compile(r'(<meta charset="utf-8">)', re.I)
# Audio and images are already compressed; zipping them again only costs time.
STORED = {'.mp3', '.m4a', '.ogg', '.mp4', '.webm', '.png', '.jpg', '.jpeg', '.webp', '.gif', '.woff', '.woff2'}


def chapters(site: Path):
    """[{n, title}] for every chapter folder, read from the chapter's CHAPTER constant."""
    out = []
    for d in sorted(site.glob('ch[0-9][0-9]')):
        page = d / 'index.html'
        if not page.is_file():
            continue
        html = page.read_text(encoding='utf-8')
        m = re.search(r'const CHAPTER\s*=\s*\{[^}]*?number:\s*(\d+)[^}]*?title:\s*(["\'])(.*?)(?<!\\)\2', html)
        if not m:
            sys.exit(f'{page}：没有带 number 与 title 的 CHAPTER 常量')
        out.append({'n': int(m.group(1)), 'title': m.group(3).replace("\\'", "'").replace('\\"', '"')})
    if not out:
        sys.exit(f'{site}：没有章目录（ch01/index.html，……）')
    nums = [c['n'] for c in out]
    if len(set(nums)) != len(nums):
        sys.exit(f'{site}：两章共用同一个 CHAPTER.number：{nums}')
    return out   # numbers need not start at 1: a book may keep its source's numbering (ch09, ch10, ...)


LINK = re.compile(r'''(?:src|href)=["']([^"'#?]+)''')


def outside(site: Path, rel: str, html: str):
    """Relative files a page loads or links to that lie outside the book folder (they won't be in the package)."""
    out = set()
    for ref in LINK.findall(html):
        if re.match(r'^[a-z][a-z0-9+.-]*:|^//|^/', ref, re.I):
            continue   # absolute URLs and site-root paths: not files of this book
        target = (site / rel).parent.joinpath(ref).resolve()
        if site not in target.parents and target != site:
            out.add(ref)
    return out


CSS_URL = re.compile(r"""url\(\s*['"]?([^'")#?]+)""")


def shared(site: Path, target: Path, why: str, files: dict):
    """A file a page loads from beside the book (the shelf's ../lib/books.css, which the lesson covers use) goes into
    the package at the same place relative to the book, with the files its CSS names, so the book opens in the LMS as it
    does on the site. One outside the site folder, or missing, stops the run: the package would load a page with a hole."""
    top = site.parent
    if top not in target.parents:
        sys.exit(f'{why}，位于站点目录 {top} 之外：请把它复制进书目录，并让页面指向它')
    if not target.is_file():
        sys.exit(f'{why}，但它缺失（{target}）：在 LMS 里页面会加载不到它；请补上或去掉该链接')
    name = target.relative_to(top).as_posix()   # book/ is the book folder in the zip, so ../x is x
    if name in files:
        return
    files[name] = target.read_bytes()
    print(f'{why}，来自书旁边：打包为 {name}')
    if target.suffix == '.css':
        for ref in CSS_URL.findall(files[name].decode('utf-8', 'replace')):
            if not re.match(r'^[a-z][a-z0-9+.-]*:|^//|^/', ref, re.I):
                shared(site, target.parent.joinpath(ref).resolve(), f'{name} 用到 {ref}', files)


def progress_key(site: Path):
    """The progressKey the contents page passes to Contents.book(), if any (an older book's own localStorage key)."""
    m = re.search(r'progressKey:\s*(["\'])(.*?)\1', (site / 'index.html').read_text(encoding='utf-8'))
    return m.group(2) if m else None


def book_title(site: Path):
    m = re.search(r'<title>(.*?)</title>', (site / 'index.html').read_text(encoding='utf-8'), re.S)
    return m.group(1).strip() if m else site.name


def with_bridge(rel: str, html: str):
    """The page with scorm-bridge.js added, or None if it isn't a book page."""
    if rel == 'index.html':
        out, k = CHARSET_TAG.subn(rf'\1\n<script src="{BRIDGE}"></script>', html, count=1)
    elif re.fullmatch(r'ch\d\d/index\.html', rel):
        out, k = ENGINE_TAG.subn(rf'\1\n<script src="../{BRIDGE}"></script>', html, count=1)
    else:
        return None
    if k != 1:
        sys.exit(f'{rel}：找不到插入 {BRIDGE} 的位置（页面结构可能变了）')
    return out


def manifest(book, title, version, mastery, files):
    ident = re.sub(r'[^A-Za-z0-9_.-]', '-', f'hoppinzq-video.{book}')
    t = escape(title)
    file_list = '\n'.join(f'      <file href={quoteattr(f)}/>' for f in files)
    if version == '1.2':
        mastery_xml = f'\n        <adlcp:masteryscore>{mastery}</adlcp:masteryscore>' if mastery is not None else ''
        return f'''<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="{ident}" version="1"
  xmlns="http://www.imsproject.org/xsd/imscp_rootv1p1p2"
  xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_rootv1p2"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
  xsi:schemaLocation="http://www.imsproject.org/xsd/imscp_rootv1p1p2 imscp_rootv1p1p2.xsd http://www.imsglobal.org/xsd/imsmd_rootv1p2p1 imsmd_rootv1p2p1.xsd http://www.adlnet.org/xsd/adlcp_rootv1p2 adlcp_rootv1p2.xsd">
  <metadata>
    <schema>ADL SCORM</schema>
    <schemaversion>1.2</schemaversion>
  </metadata>
  <organizations default="org">
    <organization identifier="org">
      <title>{t}</title>
      <item identifier="item_book" identifierref="res_book" isvisible="true">
        <title>{t}</title>{mastery_xml}
      </item>
    </organization>
  </organizations>
  <resources>
    <resource identifier="res_book" type="webcontent" adlcp:scormtype="sco" href="launch.html">
{file_list}
    </resource>
  </resources>
</manifest>
'''
    seq = ''
    if mastery is not None:
        seq = f'''
        <imsss:sequencing>
          <imsss:objectives>
            <imsss:primaryObjective objectiveID="book" satisfiedByMeasure="true">
              <imsss:minNormalizedMeasure>{mastery / 100:.2f}</imsss:minNormalizedMeasure>
            </imsss:primaryObjective>
          </imsss:objectives>
        </imsss:sequencing>'''
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<manifest identifier="{ident}" version="1"
  xmlns="http://www.imsglobal.org/xsd/imscp_v1p1"
  xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_v1p3"
  xmlns:adlseq="http://www.adlnet.org/xsd/adlseq_v1p3"
  xmlns:adlnav="http://www.adlnet.org/xsd/adlnav_v1p3"
  xmlns:imsss="http://www.imsglobal.org/xsd/imsss"
  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
  xsi:schemaLocation="http://www.imsglobal.org/xsd/imscp_v1p1 imscp_v1p1.xsd http://www.adlnet.org/xsd/adlcp_v1p3 adlcp_v1p3.xsd http://www.adlnet.org/xsd/adlseq_v1p3 adlseq_v1p3.xsd http://www.adlnet.org/xsd/adlnav_v1p3 adlnav_v1p3.xsd http://www.imsglobal.org/xsd/imsss imsss_v1p0.xsd">
  <metadata>
    <schema>ADL SCORM</schema>
    <schemaversion>2004 4th Edition</schemaversion>
  </metadata>
  <organizations default="org">
    <organization identifier="org">
      <title>{t}</title>
      <item identifier="item_book" identifierref="res_book" isvisible="true">
        <title>{t}</title>{seq}
      </item>
    </organization>
  </organizations>
  <resources>
    <resource identifier="res_book" type="webcontent" adlcp:scormType="sco" href="launch.html">
{file_list}
    </resource>
  </resources>
</manifest>
'''


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('book', type=Path, help='做好的书，例如 site/motivation')
    ap.add_argument('--version', choices=['1.2', '2004'], default='2004', help='SCORM 版本（默认 2004 4th edition；较老的 LMS 用 1.2）')
    ap.add_argument('--mastery', type=int, metavar='PCT', help='及格分 0-100；不给则只上报已完成，不报通过/未通过')
    ap.add_argument('--title', help='LMS 里显示的标题（默认：书封面的 <title>）')
    ap.add_argument('--out', type=Path, default=Path('dist'), help='输出目录（默认 dist/）')
    a = ap.parse_args()
    if a.mastery is not None and not 0 <= a.mastery <= 100:
        ap.error('--mastery 必须在 0 到 100 之间')

    site = a.book.resolve()
    slug = site.name
    if not (site / 'index.html').is_file():
        sys.exit(f'{site}：没有 index.html；请先做好这本书')
    chs = chapters(site)
    title = a.title or book_title(site)

    # Everything that goes in the zip: {path in zip: bytes}.
    files = {}
    for f in sorted(site.rglob('*')):
        if not f.is_file():
            continue
        rel = f.relative_to(site).as_posix()
        if rel.startswith('.') or '/.' in rel or rel.endswith(('.bak', '.tmp')) or '.bak-' in rel:
            continue
        data = f.read_bytes()
        if rel.endswith('.html'):
            for ref in sorted(outside(site, rel, data.decode('utf-8'))):
                target = (site / rel).parent.joinpath(ref).resolve()
                if ref.endswith('/') or target.is_dir() or target.suffix == '.html':   # a link out (the shelf), not a file it loads
                    print(f'警告：{rel} 链接到 {ref}，落在书之外；在 LMS 里这个链接点不到', file=sys.stderr)
                else:
                    shared(site, target, f'{rel} uses {ref}', files)
            patched = with_bridge(rel, data.decode('utf-8'))
            if patched is not None:
                data = patched.encode('utf-8')
        files['book/' + rel] = data
    files['book/' + BRIDGE] = (RUNTIME / BRIDGE).read_bytes()
    files['scorm-host.js'] = (RUNTIME / 'scorm-host.js').read_bytes()
    cfg = {'book': slug, 'title': title, 'version': a.version, 'mastery': a.mastery, 'chapters': chs,
           'progressKey': progress_key(site)}
    launch = (RUNTIME / 'launch.html').read_text(encoding='utf-8')
    config = json.dumps(cfg, ensure_ascii=False).replace('<', chr(92) + 'u003c')   # no '</script>' inside the script
    launch = launch.replace('__TITLE__', escape(title)).replace('__CONFIG__', config)
    files['launch.html'] = launch.encode('utf-8')
    files['imsmanifest.xml'] = manifest(slug, title, a.version, a.mastery,
                                         sorted(k for k in files if k != 'imsmanifest.xml')).encode('utf-8')

    a.out.mkdir(parents=True, exist_ok=True)
    zpath = a.out / f'{slug}-scorm{a.version.replace(".", "")}.zip'
    with zipfile.ZipFile(zpath, 'w') as z:
        # The manifest goes first; some LMS importers look for it at the start of the archive.
        for name in ['imsmanifest.xml'] + sorted(k for k in files if k != 'imsmanifest.xml'):
            kind = zipfile.ZIP_STORED if Path(name).suffix.lower() in STORED else zipfile.ZIP_DEFLATED
            z.writestr(name, files[name], compress_type=kind)
    size = zpath.stat().st_size / 1e6
    print(f'{zpath}（{size:.1f} MB，SCORM {a.version}，{len(chs)} 章，'
          f'{"及格分 " + str(a.mastery) + "%" if a.mastery is not None else "仅上报完成"}）')


if __name__ == '__main__':
    main()
