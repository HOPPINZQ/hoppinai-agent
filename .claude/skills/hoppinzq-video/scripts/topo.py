#!/usr/bin/env python3
"""可探索地图的数据（explore 套件）：把 Natural Earth 的形状投影、共享边界后，写成一份 TopoJSON 文件。

    python3 topo.py site/<book>/data/map.topo.json --iso ITA,SMR,VAT,FRA,CHE,AUT,SVN,HRV --bbox 5,36,19.5,47.5 \
        --keep name,region,adm0_a3 --dissolve region --cone 38,46,42,12.5
    python3 topo.py site/<book>/data/map.topo.json --layer 50m_admin_0_countries --keep NAME,ADM0_A3 --bbox -12,34,42,62 --cone 40,60,50,15

为 assets/templates/explore/lib/explore.js 写出一个带三个对象的 Topology：
  areas    保留下来的每个形状（默认是 admin-1 的省/州；加 --layer 50m_admin_0_countries 则是国家），
           带 --keep 指定的属性：lib/states.js 据此把它们归并成地图的各个 state
  land     把它们全部合并成一条外轮廓：它的弧线就是页面绘制的海岸线
  regions  加 --dissolve FIELD 时，把 FIELD 值相同的区域合并成一个以该值命名的形状（{name}）：
           事件的 glow 点亮的就是它
坐标是兰伯特等角圆锥投影（GRS80；--cone LAT1,LAT2,LAT0,LON0：两条标准纬线与原点，取值应覆盖地图自身的
纬度范围）下的米，量化后（--q，默认全图 100000 步）写入文件，键名写 "projection"，页面据此用同一种方式投影
它自己的地点。两个区域之间的每条边界都是一条两者共用的弧线，只抽稀一次（--tol 米，默认 250），所以简化后
相邻区域仍然相接，页面也只在两组交界处画线。

--bbox LON0,LAT0,LON1,LAT1 保留有任何点落在框内的形状（但不裁剪它们）；--iso 按国家保留（ISO 3166 alpha-3，
'adm0_a3'/'ADM0_A3'）。只取外环：形状内部的湖泊在这里算陆地。形状是今天的边界与海岸（Natural Earth，公有
领域）；另一个世纪的地图在 lib/states.js 里重新分组，并在来源中说明它近似到什么程度。运行时会打印有多少条
边界是共享的：两个来源用不同点画出的边界不会共享，会显示成两条线，所以所有区域要取自同一个 --layer。

Natural Earth 的 GeoJSON 来自 geo.py 的缓存（~/.cache/hoppinzq-video/ne，只下载一次）或 --ne DIR。
"""
import argparse, json, math, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import geo   # noqa: E402  (Natural Earth download and cache, Douglas-Peucker)


def lambert(lat1, lat2, lat0, lon0):
    """(经度, 纬度) -> 以米为单位的 (x 向东, y 向北)；公式与 explore.js 的 lambert() 相同。"""
    a, f, r = 6378137, 1 / 298.257222101, math.pi / 180
    e = math.sqrt(f * (2 - f))
    m = lambda p: math.cos(r * p) / math.sqrt(1 - e * e * math.sin(r * p) ** 2)
    t = lambda p: math.tan(math.pi / 4 - r * p / 2) / ((1 - e * math.sin(r * p)) / (1 + e * math.sin(r * p))) ** (e / 2)
    n = (math.log(m(lat1)) - math.log(m(lat2))) / (math.log(t(lat1)) - math.log(t(lat2))) if lat1 != lat2 else math.sin(r * lat1)
    F = m(lat1) / (n * t(lat1) ** n)
    rho = lambda p: a * F * t(p) ** n

    def xy(lon, lat):
        th = n * r * (lon - lon0)
        return rho(lat) * math.sin(th), rho(lat0) - rho(lat) * math.cos(th)
    return xy


def rings_of(geom):
    if not geom:
        return []
    polys = geom['coordinates'] if geom['type'] == 'MultiPolygon' else [geom['coordinates']]
    return [p[0] for p in polys]


def build(pieces):
    """pieces: [[由整数 (x, y) 组成的闭合环]] -> (弧线点列表, 每个形状的环以带符号的弧线索引表示)。"""
    nb = {}   # 点 -> 它在所经过的每个环上的无序相邻点对
    for rings in pieces:
        for ring in rings:
            n = len(ring) - 1
            for i in range(n):
                p, a, b = ring[i], ring[i - 1], ring[i + 1]
                nb.setdefault(p, set()).add((a, b) if a <= b else (b, a))
    junction = {p for p, s in nb.items() if len(s) > 1}
    arcs, index, out = [], {}, []

    def arc_id(pts):
        k = tuple(pts)
        if k in index:
            return index[k]
        r = k[::-1]
        if r in index:
            return ~index[r]
        index[k] = len(arcs); arcs.append(list(pts))
        return index[k]

    for rings in pieces:
        mine = []
        for ring in rings:
            pts = ring[:-1]
            cuts = [i for i, p in enumerate(pts) if p in junction]
            if not cuts:   # 不与其他环相接的环：一条闭合弧线，从最小点开始，好让副本也能匹配
                s = pts.index(min(pts))
                pts = pts[s:] + pts[:s]
                mine.append([arc_id(pts + [pts[0]])])
                continue
            s = cuts[0]
            pts = pts[s:] + pts[:s]
            cuts = [i - s for i in cuts] + [len(pts)]
            pts = pts + [pts[0]]
            mine.append([arc_id(pts[cuts[k]:cuts[k + 1] + 1]) for k in range(len(cuts) - 1)])
        out.append(mine)
    return arcs, out


def dissolve(arcs, rings):
    """一组环（带符号的弧线索引）的外轮廓：只被其中一个环使用的弧线，首尾相连成环。"""
    used = {}
    for ring in rings:
        for i in ring:
            used.setdefault(i if i >= 0 else ~i, []).append(i)
    edge = [s[0] for s in used.values() if len(s) == 1]
    ends = lambda i: (arcs[i][0], arcs[i][-1]) if i >= 0 else (arcs[~i][-1], arcs[~i][0])
    start = {}
    for i in edge:
        start.setdefault(ends(i)[0], []).append(i)
    out, left = [], set(edge)
    for i in edge:
        if i not in left:
            continue
        ring, j, first = [], i, ends(i)[0]
        while j is not None:
            left.discard(j); ring.append(j)
            e = ends(j)[1]
            if e == first:
                break
            j = next((k for k in start.get(e, []) if k in left), None)
        out.append(ring)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out', help='要写出的 .topo.json，例如 site/<book>/data/map.topo.json')
    ap.add_argument('--layer', default='10m_admin_1_states_provinces', help='Natural Earth 图层（默认 10m_admin_1_states_provinces）')
    ap.add_argument('--iso', help='只保留这些国家，ISO alpha-3，逗号分隔')
    ap.add_argument('--bbox', help='LON0,LAT0,LON1,LAT1：保留有任何点落在框内的形状')
    ap.add_argument('--keep', default='name,adm0_a3', help='每个区域要保留的属性（默认 name,adm0_a3）')
    ap.add_argument('--dissolve', metavar='FIELD', help='另外写出 regions：把 FIELD 相同的区域各合并成一条形状')
    ap.add_argument('--cone', required=True, help='兰伯特圆锥投影的 LAT1,LAT2,LAT0,LON0，例如意大利用 38,46,42,12.5')
    ap.add_argument('--tol', type=float, default=250, help='简化到误差不超过这么多米（默认 250）')
    ap.add_argument('--q', type=int, default=100000, help='全图的量化步数（默认 100000）')
    ap.add_argument('--ne', help="存放 Natural Earth GeoJSON 文件的目录，代替下载")
    a = ap.parse_args()

    iso = set(a.iso.split(',')) if a.iso else None
    box = [float(v) for v in a.bbox.split(',')] if a.bbox else None
    keep = a.keep.split(',')
    cone = [float(v) for v in a.cone.split(',')]
    if len(cone) != 4 or (box and len(box) != 4):
        sys.exit('--cone 需要 LAT1,LAT2,LAT0,LON0，--bbox 需要 LON0,LAT0,LON1,LAT1')
    xy = lambert(*cone)
    feats = []
    for f in geo.features(a, a.layer):
        p = f['properties']
        if iso and geo.iso(p) not in iso and p.get('adm0_a3') not in iso and p.get('ADM0_A3') not in iso:
            continue
        rings = [r for r in rings_of(f['geometry']) if len(r) >= 4]
        if box and not any(box[0] <= x <= box[2] and box[1] <= y <= box[3] for r in rings for x, y, *_ in r):
            continue
        if rings:
            feats.append((p, rings))
    if not feats:
        sys.exit('--iso 与 --bbox 在 ' + a.layer + ' 中没有匹配到任何形状')
    missing = [k for k in keep if all(k not in p for p, _ in feats)]
    if missing:
        sys.exit(f'--keep：没有任何区域带 {", ".join(missing)}；这个图层有的属性例如 {", ".join(sorted(feats[0][0])[:40])}')

    proj = [[[xy(lon, lat) for lon, lat, *_ in r] for r in rings] for _, rings in feats]
    xs = [x for rs in proj for r in rs for x, _ in r]; ys = [y for rs in proj for r in rs for _, y in r]
    x0, y0 = min(xs), min(ys)
    s = max(max(xs) - x0, max(ys) - y0) / (a.q - 1)
    pieces = []
    for rs in proj:
        out = []
        for r in rs:
            q = []
            for x, y in r:
                p = (round((x - x0) / s), round((y - y0) / s))
                if not q or q[-1] != p:
                    q.append(p)
            if q[0] != q[-1]:
                q.append(q[0])
            if len(q) >= 4:
                out.append(q)
        pieces.append(out)
    arcs, prings = build(pieces)
    uses = {}
    for rs in prings:
        for r in rs:
            for i in r:
                uses[i if i >= 0 else ~i] = uses.get(i if i >= 0 else ~i, 0) + 1
    shared = sum(1 for v in uses.values() if v > 1)
    thin = [geo.dp(arc, a.tol / s) if len(arc) > 2 else arc for arc in arcs]

    def geom(rings, props=None):
        g = {'type': 'MultiPolygon', 'arcs': [[r] for r in rings]} if rings else {'type': None}
        if props is not None:
            g['properties'] = props
        return g
    objects = {
        'areas': {'type': 'GeometryCollection', 'geometries': [geom(r, {k: p.get(k) for k in keep}) for (p, _), r in zip(feats, prings)]},
        'land': {'type': 'GeometryCollection', 'geometries': [geom(dissolve(arcs, [r for rs in prings for r in rs]))]},
    }
    if a.dissolve:
        groups = {}
        for (p, _), rs in zip(feats, prings):
            if p.get(a.dissolve):
                groups.setdefault(p[a.dissolve], []).extend(rs)
        if not groups:
            sys.exit(f'--dissolve：没有任何区域带 {a.dissolve} 值')
        objects['regions'] = {'type': 'GeometryCollection', 'geometries': [geom(dissolve(arcs, rs), {'name': k}) for k, rs in groups.items()]}

    def delta(arc):
        out, px, py = [], 0, 0
        for x, y in arc:
            out.append([x - px, y - py]); px, py = x, y
        return out
    topo = {'type': 'Topology', 'transform': {'scale': [s, s], 'translate': [x0, y0]},
            'projection': {'lambert': cone, 'source': f'Natural Earth {a.layer} (public domain)'},
            'objects': objects, 'arcs': [delta(t) for t in thin]}
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(topo, separators=(',', ':')), encoding='utf-8')
    npts = sum(len(t) for t in thin)
    print(f'{out}：{len(feats)} 个区域，{len(arcs)} 条弧线（{shared} 条共享边界），{npts} 个点，'
          f'{out.stat().st_size // 1024} KB' + (f'，{len(objects["regions"]["geometries"])} 个大区' if a.dissolve else ''))
    print('这些形状是今天的边界与海岸（Natural Earth）：请在来源中说明 lib/states.js 近似到什么程度')
    if shared == 0 and len(feats) > 1:
        print('警告：没有共享边界——这些区域互不相接，或来自点坐标不同的数据源')


if __name__ == '__main__':
    main()
