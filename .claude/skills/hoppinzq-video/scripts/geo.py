#!/usr/bin/env python3
"""地图套件的数据：来自 Natural Earth（公有领域）的国家、地区、城市，以及某城市的经纬度细节。

    python3 geo.py site/<book>/img                                   # img/geo-lite.js：世界、首都与大城市
    python3 geo.py site/<book>/img --regions CHN,ITA:region          # 再加中国各省、意大利各大区
    python3 geo.py site/<book>/img --detail Wuhan=114.27,30.58,1.5   # 再加某点周围 1.5 度内的河流、湖泊与建成区
    python3 geo.py site/<book>/img --cities Codogno=9.705,45.16,Bergamo   # 再加指定地点（名字，或 名字=经度,纬度）
    uv run --with pillow python3 geo.py site/<book>/img --globe site/<book>/lib   # 再加地球：three.js 与 night.webp

写出 window.GEO_LITE，供 assets/templates/maps/lib/map.js（paperMap、globeShot）使用：lod[0] 是 110m 国家，用于远景；
lod[1] 是 50m 数据抽到 0.02 度，用于近景；两者都以 ISO 3166 alpha-3 为键（'CHN'、'FRA'，也含 'ATA' 南极洲）；
regions[ISO][name] 是按英文名（'Hubei'）索引的 0.02 度 admin-1 区域；名字后加冒号可改按 Natural Earth 的另一个
字段合并（ITA:region 给出意大利的 20 个大区，如 'Lombardia'，而不是它的 110 个省；装了 shapely 时，用
uv run --with shapely，每个大区会合并成一条外轮廓，否则大区内部仍会显示省界）；cities 为 {名字: [经度, 纬度]}；
detail[name] 为 10m 精度下的 {c: 中心, lakes, urban, rivers}。各环用
增量编码的整数（百分之一度，detail 为万分之一度）。只取外环：洞是湖泊，海面自然露出。
数据是今天的世界：海岸线（Flevoland 已成陆、Haarlemmermeer 已排干）、边界与建成区；geo.py 每次运行都会说明，
另一个世纪的影片要把变化之处重画（films.md 的 Maps 一节）。
只有世界约 400 KB；每加一组区域或一处 detail 都会增大，所以只请求影片用到的部分。

Natural Earth 的 GeoJSON 从 github.com/nvkelso/natural-earth-vector 下载一次，存到 ~/.cache/hoppinzq-video/ne
（10m 区域文件 39 MB，detail 文件 40 MB）；已有文件时也可用 --ne DIR 直接读取。
--globe 还会写出 LIB/vendor/three.module.js、three.core.js 与 three.LICENSE（three.js r186，MIT），并把 NASA
Black Marble 2016 的图写成 IMG/night.webp（公有领域；--night-width 8192 px，即影片所用尺寸，4096 更轻）；这一步
需要 Pillow（见上面的 uv 命令）。在影片的来源里要署名：图片 "Black Marble 2016, NASA Earth Observatory, public
domain"；地图 "Natural Earth, public domain"。
"""
import argparse, json, pathlib, sys, urllib.request

NE = 'https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/'
THREE = 'https://cdn.jsdelivr.net/npm/three@0.186.1/'
NIGHT = 'https://eoimages.gsfc.nasa.gov/images/imagerecords/144000/144898/BlackMarble_2016_3km.jpg'
CACHE = pathlib.Path.home() / '.cache/hoppinzq-video/ne'


def get(url, dst):
    if not dst.exists():
        print('正在下载', url, file=sys.stderr)
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix('.part')
        with urllib.request.urlopen(url, timeout=120) as r, open(tmp, 'wb') as fh:
            while b := r.read(1 << 20):
                fh.write(b)
        tmp.rename(dst)
    return dst


def features(a, name):
    f = pathlib.Path(a.ne) / f'ne_{name}.geojson' if a.ne else get(NE + f'ne_{name}.geojson', CACHE / f'ne_{name}.geojson')
    return json.loads(f.read_text(encoding='utf-8'))['features']


def iso(p):   # 法国和挪威在 Natural Earth 里的 ISO_A3 是 -99；它们的 _EH 代码才是对的
    for k in ('ISO_A3', 'ISO_A3_EH', 'ADM0_A3', 'adm0_a3'):
        if p.get(k) and p[k] != '-99':
            return p[k]


def dp(pts, tol):   # 对 [(经度, 纬度)] 做 Douglas-Peucker 抽稀
    if tol <= 0 or len(pts) < 4:
        return pts
    if pts[0] == pts[-1]:   # 闭合环：在最远点处切开，否则所有点都落在长度为 0 的弦上
        x0, y0 = pts[0]
        m = max(range(len(pts)), key=lambda i: (pts[i][0] - x0) ** 2 + (pts[i][1] - y0) ** 2)
        return dp(pts[:m + 1], tol) + dp(pts[m:], tol)[1:]
    keep, stack = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy, best, bi = bx - ax, by - ay, -1, -1
        L = (dx * dx + dy * dy) ** .5 or 1e-12
        for i in range(a + 1, b):
            x, y = pts[i]
            d = abs(dy * (x - ax) - dx * (y - ay)) / L
            if d > best:
                best, bi = d, i
        if best > tol:
            keep.add(bi); stack += [(a, bi), (bi, b)]
    return [pts[i] for i in sorted(keep)]


def enc(line, tol, q=100, least=4):
    # 南极洲的环沿极点从经度 180 跑到 -180：丢掉这些点，否则边界会画出一道接缝
    pts = dp([tuple(p[:2]) for p in line if p[1] > -89.99], tol)
    out, px, py = [], 0, 0
    for x, y in pts:
        qx, qy = round(x * q), round(y * q)
        if out and qx == px and qy == py:
            continue
        out += [qx - px, qy - py]; px, py = qx, qy
    return out if len(out) >= 2 * least else None


def outer(geom):
    if not geom:
        return []
    return [p[0] for p in (geom['coordinates'] if geom['type'] == 'MultiPolygon' else [geom['coordinates']])]


def layer(feats, tol, key, keep=lambda p: True):
    out = {}
    for f in feats:
        p = f['properties']
        if keep(p):
            out.setdefault(key(p), []).extend(r for r in (enc(r, tol) for r in outer(f['geometry'])) if r)
    return out


def detail(a, lon, lat, deg):
    box = lambda x, y: abs(x - lon) <= deg and abs(y - lat) <= deg
    near = lambda r: any(box(x, y) for x, y, *_ in r)
    rings = lambda name: [r for f in features(a, name) for o in outer(f['geometry']) if near(o)
                          for r in [enc(o, .0005, 10000)] if r]
    rivers = []
    for f in features(a, '10m_rivers_lake_centerlines'):
        g = f['geometry']
        if not g:
            continue
        for ln in (g['coordinates'] if g['type'] == 'MultiLineString' else [g['coordinates']]):
            run = []   # 框内的各段，每段多带一个框外点，好让它接到画框边缘
            for i, p in enumerate(ln):
                if box(*p[:2]):
                    if not run and i:
                        run.append(ln[i - 1])
                    run.append(p)
                elif run:
                    run.append(p); rivers.append(run); run = []
            if run:
                rivers.append(run)
    return {'lakes': rings('10m_lakes'), 'urban': rings('10m_urban_areas'),
            'rivers': [r for r in (enc(r, .0005, 10000, 2) for r in rivers) if r]}


def globe(lib, img, width):
    from PIL import Image
    # 压缩版构建，按模块导入时使用的文件名保存（three.module.min.js 会导入 ./three.core.js）
    for f, name in (('build/three.module.min.js', 'three.module.js'), ('build/three.core.min.js', 'three.core.js'), ('LICENSE', 'three.LICENSE')):
        get(THREE + f, lib / 'vendor' / name)
    jpg = get(NIGHT, CACHE.parent / 'BlackMarble_2016_3km.jpg')
    Image.MAX_IMAGE_PIXELS = None
    im = Image.open(jpg).convert('RGB').resize((width, width // 2), Image.LANCZOS)
    im.save(img / 'night.webp', quality=82, method=5)
    print(lib / 'vendor', 'three.js r186;', img / 'night.webp', im.size)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0], epilog=__doc__.split('\n', 2)[2],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('img', help="书本的 img/ 目录：geo-lite.js 会写在这里")
    ap.add_argument('--regions', default='', help='要加入 admin-1 区域的 ISO 代码（CHN,ITA:region,USA）')
    ap.add_argument('--detail', action='append', default=[], metavar='NAME=LON,LAT,DEG',
                    help='该点周围 DEG 度内的河流、湖泊与建成区（可重复）')
    ap.add_argument('--cities', default='', help='更多地点：Natural Earth 里的名字，或 名字=经度,纬度')
    ap.add_argument('--min-pop', type=float, default=5e6, help='除首都外，人口达到这个数的城市也会加入（默认 5e6）')
    ap.add_argument('--ne', help='存放 Natural Earth GeoJSON 文件的目录，用它们代替下载')
    ap.add_argument('--globe', metavar='LIB', help="书本的 lib/：同时获取 three.js 并生成 img/night.webp")
    ap.add_argument('--night-width', type=int, default=8192)
    a = ap.parse_args()
    img = pathlib.Path(a.img)
    img.mkdir(parents=True, exist_ok=True)

    geo = {'lod': [layer(features(a, '110m_admin_0_countries'), 0, iso), layer(features(a, '50m_admin_0_countries'), .02, iso)]}
    want = dict((c.split(':') + [''])[:2] for c in a.regions.split(',') if c)   # ISO -> 用来合并的字段
    if want:
        geo['regions'], parts, fields = {}, {}, {}
        for f in features(a, '10m_admin_1_states_provinces'):
            p = f['properties']
            if p.get('adm0_a3') in want and f['geometry']:
                fields.setdefault(p['adm0_a3'], set()).update(k for k, v in p.items() if v not in (None, ''))
                key = p.get(want[p['adm0_a3']]) or p.get('name_en') or p['name']
                parts.setdefault(p['adm0_a3'], {}).setdefault(key, []).append(f['geometry'])
        try:
            from shapely.geometry import mapping, shape
            from shapely.ops import unary_union
            union = lambda gs: [mapping(unary_union([shape(g).buffer(0) for g in gs]))] if len(gs) > 1 else gs
        except ImportError:
            union = lambda gs: gs
            if any(want.values()):
                print('未安装 shapely：合并后的大区仍会保留内部边界', file=sys.stderr)
        for c, keys in parts.items():
            geo['regions'][c] = {k: [r for g in union(gs) for r in (enc(r, .02) for r in outer(g)) if r] for k, gs in keys.items()}
        if miss := [c for c in want if c not in geo['regions']]:
            sys.exit(f'没有 {miss} 的区域：请用 adm0_a3 代码（CHN、ITA、USA）')
        for c, field in want.items():   # 字段名拼错会退回成每省一个区域，而且不作声
            if field and field not in fields[c]:
                sys.exit(f'{c}:{field}: {c} 没有任何区域带 {field!r} 字段，因此合并不会发生；它的区域字段例如 '
                         + ', '.join(sorted(k for k in fields[c] if k in ('region', 'region_cod', 'type_en', 'gn_region', 'name', 'name_en'))
                                     or sorted(fields[c])[:12]))

    # 名字，或 名字=经度,纬度（按同样的逗号切分："Codogno=9.705" + "45.16" 会重新拼回）
    names, parts, raw = {}, [s.strip() for s in a.cities.split(',') if s.strip()], []
    i = 0
    while i < len(parts):
        n, eq, v = parts[i].partition('=')
        if eq and i + 1 < len(parts):
            names[n] = [float(v), float(parts[i + 1])]; i += 2
        else:
            raw.append(parts[i]); i += 1
    best = {}
    for f in features(a, '10m_populated_places_simple'):
        p = f['properties']
        n = p['nameascii'] if p['nameascii'] in raw else p['name'] if p['name'] in raw else None
        n = n or (p['nameascii'] if p.get('adm0cap') or p['pop_max'] >= a.min_pop else None)
        if n and p['pop_max'] > best.get(n, (-1,))[0]:
            best[n] = (p['pop_max'], round(p['longitude'], 3), round(p['latitude'], 3))
    geo['cities'] = {n: [v[1], v[2]] for n, v in sorted(best.items())} | names
    if miss := [n for n in raw if n not in best]:
        print('不在 Natural Earth 中（请写成 名字=经度,纬度）：', ', '.join(miss), file=sys.stderr)

    for d in a.detail:
        n, _, v = d.partition('=')
        try:
            lon, lat, deg = (float(x) for x in v.split(','))
        except ValueError:
            sys.exit(f'--detail {d}: 请写成 NAME=LON,LAT,DEG，例如 Wuhan=114.27,30.58,1.5（DEG：以该点为圆心、向外多少度）')
        geo.setdefault('detail', {})[n] = {'c': [lon, lat], **detail(a, lon, lat, deg)}

    out = img / 'geo-lite.js'
    out.write_text('// 由 geo.py 从 Natural Earth（公有领域）生成：经纬度环，增量编码的整数（1/100 度，\n'
                   '// detail 为 1/10000）；lod[0] 110m、lod[1] 50m（0.02 度），regions 为 admin-1，cities 为 [经度, 纬度]\n'
                   'window.GEO_LITE = ' + json.dumps(geo, separators=(',', ':')) + ';\n', encoding='utf-8')
    pts = lambda L: sum(len(r) // 2 for rs in L.values() for r in rs)
    print(out, f'{out.stat().st_size // 1024} KB:', '点数 110m', pts(geo['lod'][0]), '50m', pts(geo['lod'][1]),
          *(f'{c} {len(v)} 个区域' for c, v in geo.get('regions', {}).items()), '城市', len(geo['cities']),
          *(f'detail {n}' for n in geo.get('detail', {})))
    for c, v in geo.get('regions', {}).items():   # region() 与 hatch() 传入的名字：这里没有的名字不会点亮任何区域
        print(f'{c} 区域名：', ', '.join(sorted(v)))
    print('海岸线、边界与建成区都是今天的（Natural Earth）：另一个世纪的影片要把变化之处当作 paperMap 的 '
          'areas 重画（films.md 的 Maps: another century）', file=sys.stderr)
    if a.globe:
        globe(pathlib.Path(a.globe), img, a.night_width)


if __name__ == '__main__':
    main()
