/* 一个用于地图的小型 TopoJSON 读取器：绝对坐标弧线、供 SVG 的环路径，以及每条弧线属于谁。
   坐标保持文件里的量化整数；页面在地图 group 上放一个变换，就得到千米。 */
'use strict';
const Topo = (() => {
  // 弧线表示为扁平绝对整数数组 [x0, y0, x1, y1, ...]
  function decode(topo) {
    return topo.arcs.map(a => {
      const out = new Int32Array(a.length * 2);
      let x = 0, y = 0;
      a.forEach(([dx, dy], i) => { x += dx; y += dy; out[2 * i] = x; out[2 * i + 1] = y; });
      return out;
    });
  }

  // matrix(a b c d e f)：把量化整数换算成向东、向南的千米（SVG 的 y 向下）
  function matrix(topo) {
    const [sx, sy] = topo.transform.scale, [tx, ty] = topo.transform.translate;
    return [sx / 1000, 0, 0, -sy / 1000, tx / 1000, -ty / 1000];
  }

  const unwrap = i => (i < 0 ? ~i : i);

  // 一个环（弧线索引，负值表示反向）表示为闭合子路径：先绝对起点，再相对步进
  function pathOf(arcs, idx) {
    const pts = [];
    for (const i of idx) {
      const a = arcs[unwrap(i)], n = a.length / 2;
      for (let k = 0; k < n; k++) {
        const j = i < 0 ? n - 1 - k : k;
        if (pts.length && k === 0) continue;   // 共用的端点
        pts.push(a[2 * j], a[2 * j + 1]);
      }
    }
    let px = pts[0], py = pts[1];
    const out = [];
    for (let k = 1; k < pts.length / 2; k++) { out.push(pts[2 * k] - px, pts[2 * k + 1] - py); px = pts[2 * k]; py = pts[2 * k + 1]; }
    return `M${pts[0]} ${pts[1]}l` + out.join(' ') + 'z';
  }

  // 一组多边形的所有环合成一条路径；给了 min 时，宽度小于 min 单位的环不画
  function rings(arcs, polys, min = 0) {
    let d = '';
    for (const poly of polys) for (const r of poly) if (!min || across(arcs, r) >= min) d += pathOf(arcs, r);
    return d;
  }
  function across(arcs, idx) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const i of idx) { const a = arcs[unwrap(i)]; for (let k = 0; k < a.length; k += 2) { x0 = Math.min(x0, a[k]); x1 = Math.max(x1, a[k]); y0 = Math.min(y0, a[k + 1]); y1 = Math.max(y1, a[k + 1]); } }
    return Math.max(x1 - x0, y1 - y0);
  }

  // 更粗糙地绘制弧线（Douglas-Peucker，误差在 tol 单位内）；每条弧线保留两端，所以相邻区域仍相接
  function simplify(arcs, tol) {
    return arcs.map(a => {
      const n = a.length / 2;
      if (n <= 2) return a;
      const keep = new Uint8Array(n), todo = [[0, n - 1]];
      keep[0] = keep[n - 1] = 1;
      while (todo.length) {
        const [i, j] = todo.pop(), ax = a[2 * i], ay = a[2 * i + 1], dx = a[2 * j] - ax, dy = a[2 * j + 1] - ay, L = Math.hypot(dx, dy);
        let far = -1, most = tol;
        for (let k = i + 1; k < j; k++) {   // 到两端连线的距离；两端重合时（一个小岛）取到端点的距离
          const px = a[2 * k] - ax, py = a[2 * k + 1] - ay, d = L ? Math.abs(px * dy - py * dx) / L : Math.hypot(px, py);
          if (d > most) { most = d; far = k; }
        }
        if (far > 0) { keep[far] = 1; todo.push([i, far], [far, j]); }
      }
      const out = [];
      for (let k = 0; k < n; k++) if (keep[k]) out.push(a[2 * k], a[2 * k + 1]);
      return Int32Array.from(out);
    });
  }

  // 一个几何对象的多边形表示为 [[环, ...], ...]；每个环是弧线索引列表
  const polygons = g => (g.type === 'Polygon' ? [g.arcs] : g.type === 'MultiPolygon' ? g.arcs : []);

  // 一组单条弧线作为开放线条（用于边界）
  function lines(arcs, ids) {
    let d = '';
    for (const id of ids) {
      const a = arcs[id], n = a.length / 2;
      if (n < 2) continue;
      d += `M${a[0]} ${a[1]}l`;
      const out = [];
      for (let k = 1; k < n; k++) out.push(a[2 * k] - a[2 * k - 2], a[2 * k + 1] - a[2 * k - 1]);
      d += out.join(' ');
    }
    return d;
  }

  // 弧线 id -> 把它作为一条边的几何对象（按列表下标）
  function owners(geoms) {
    const m = new Map();
    geoms.forEach((g, gi) => {
      for (const poly of polygons(g)) for (const r of poly) for (const i of r) {
        const id = unwrap(i), l = m.get(id);
        if (!l) m.set(id, [gi]); else if (!l.includes(gi)) l.push(gi);
      }
    });
    return m;
  }

  // 最大环的包围盒中心，量化单位：大区名字可以放的地方
  function centre(arcs, g) {
    let best = null;
    for (const poly of polygons(g)) {
      let x0 = 1e12, y0 = 1e12, x1 = -1e12, y1 = -1e12;
      for (const i of poly[0]) { const a = arcs[unwrap(i)]; for (let k = 0; k < a.length; k += 2) { x0 = Math.min(x0, a[k]); x1 = Math.max(x1, a[k]); y0 = Math.min(y0, a[k + 1]); y1 = Math.max(y1, a[k + 1]); } }
      const area = (x1 - x0) * (y1 - y0);
      if (!best || area > best.area) best = { area, c: [(x0 + x1) / 2, (y0 + y1) / 2] };
    }
    return best.c;
  }

  return { decode, matrix, polygons, rings, simplify, lines, owners, centre };
})();
