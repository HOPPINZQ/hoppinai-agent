/* map.js：地图套件，把纸地图与夜间地球放在同一个视图上，既用于竖屏短片（900 x 1600），也用于横屏
   纪录片（1600 x 900）：舞台就是引擎的 SW x SH。与各套件一样，它是 beat 时钟的纯函数。
   在 engine.js 与 ../img/geo-lite.js（geo.py）之后、章节之前加载；地球（lib/globe.js、lib/vendor/ 里的
   three.js 与 img/night.webp，同样来自 geo.py --globe）用 loadGlobe() 加载。可与 shorts.js 或 film.js 并用；
   它只使用引擎的辅助函数和自己的颜色。

   一个 view 是 { lon, lat, H, dx, dy, roll }：画面中心对应的点，地球半径按 450 / H 舞台像素表示（1.15 是
   整个世界，.42 是中国，.1 是意大利这样的国家，.02 是一个省，.003 是一座城市），画框按 dx、dy 像素平移，
   按 roll 度顺时针旋转。地球与纸地图接受同一个 view(t)，所以镜头可以从一个无缝交给另一个：把两者放进同一
   镜头，用几十分之一秒淡入地图组，并各给一个 `on`。

   paperMap(p, D, view, opts) -> M     这个面板里的纸地图；opts 全部可选：
     lit(iso, t) -> 0..1                点亮一个国家（iso 同 geo-lite.js：ISO 3166 alpha-3，'CHN'、'ITA'、'ATA'）
     litFill: MAP_COL.hot               点亮区域与大区的填充色：一种颜色，或 (key, t) => 颜色，用来混合多种或在
                                        故事转折时切换（t => mix(MAP_COL.hot, MAP_COL.dim, ramp01(t, 4, 5)))
     region(name, t, iso) -> 0..1       点亮一个大区（'Hubei'、'Lombardia'：geo.py --regions CHN,ITA:region）
                                        名字与 geo.py 打印的一致（'North Holland'，不是 'Noord-Holland'）。某个
                                        lit、region 或 hatch 在整个 beat 中都没点亮任何东西时，控制台会报错并列出
                                        数据里有的键；regions 条目不在数据里也一样
     regions: true | ['CHN']            画出数据中所有大区的边界（true），或只画这些国家的
     hatch(key, t) -> 0..1              在国家（iso）或大区（name）上盖墨色网纹：一道命令、一次封锁、不是影片
                                        主题色的东西
     areas: [[shape, at, style]]        自定义区域：shape 为 iso（'ITA'）、'ITA/Lombardia'，或 [lon, lat] 的环
                                        （mapCircle(ll, km) 就是这样一个环）；at 是时间（在 .35 秒内显示）或
                                        (t) -> 0..1；style { fill: 'hatch' | 颜色 | (t) => 颜色 | null,
                                        line: MAP_COL.ink | null, width: 3 }
     detail: 'Wuhan' | true             由 geo.py --detail 裁出的一处地点的河流、湖泊与建成区，随着视图收近
                                        淡入（H 从 .22 到 .06）；建成区在点亮的国家与大区之下，河流与湖泊在其上，
                                        全部位于标记之下
     urban: false                       不画建成区（今天的：1637 年的 Schiphol），保留河流与湖泊
     dots: [[lon, lat, t0, r = 7, colour]]   在 t0 弹出的圆点，半径 r px，颜色为 MAP_COL.hot 或 colour：一种
                                        颜色或 (t) => 颜色（稍后压灰：t => mix(MAP_COL.hot, MAP_COL.dim,
                                        ramp01(t, 4, 4.5))；ramp01 是 shorts 套件的，span01 是 documentary 套件的）
     routes: [[a, b, t0, dur = .8, style]]   从 [lon, lat] 的 a 画到 b 的弧线；到达 b 时落下一个圆点。
                                        style { colour: MAP_COL.hot 或 (t) => 颜色, width: 3.5, dash: [10, 8],
                                        via: [[lon, lat]...]（绕过海角的航线：一条穿过它们的线）, dot: false
                                        （不画落点）, t1（从那时起在 .4 秒内淡出：一条停止的商路） }；
                                        不是主题的东西用墨色：{ colour: MAP_COL.ink, dash: [10, 8] }
     cities: [[name, t0, side, t1, label]]   一个墨点与一个标签（CITIES；side 为 'l' 或 'r'，默认 'r'），给了
                                        t1 时在 t1 淡出（镜头拉远：会挤在一起的城镇；null 或省略则保留）；
                                        label 是影片实际显示的文字，不取 CITIES 里的名字时使用（另一语言的
                                        影片：['Cairo', 2, 'r', null, 'القاهرة']）；标签保持在安全框（safe box）
                                        内，城市移出安全框时隐藏，自己那侧会盖住已有标签时换到另一侧，两侧都会
                                        盖住时隐藏（并在控制台说明）
     labelSize: 36 · safe: [x0, y0, x1, y1]（shorts 竖屏为 50,150,810,1290；横屏为 60,60,SW-60,SH-230）
     on: [t0, t1]                       只在这段时间内绘制，之外隐藏（跳转到之后不会留下旧帧）。默认：p 是
                                        shorts 的 shot() 时用该镜头的窗口，否则用整个 beat。被盖住的图层
                                        （交接后的地球、后续镜头下的地图）不应绘制：Firefox 会为每块绘制的
                                        canvas 付出代价
     bg: MAP_COL.night | null           圆盘周围的地面（null：透明）· px: 每个舞台 px 对应 1 个 canvas px
   M = { g, view(t), xy(ll, t) -> [x, y] 舞台 px，在地球背面时为 null }：在 M.g 之上用 M.xy 画自己的标记。
   只有地图上的东西变化时才重绘：视图保持不动且没有标记弹出时，每帧没有开销；视图不动时投影形状会缓存。
   标签、圆点与路线可以在任何时刻开始。请通过 view(t) 移动地图，绝不要缩放它上层的 group：Gecko 会在被缩放的
   父元素下重新栅格化 canvas。
   在页面地址加 ?mapgrid（配合 ?beat=N&t=S，或 shot.py --query mapgrid）会在每张纸地图上画出安全框（safe box）、
   视图（lon, lat, H）与 CITIES 里的每个地点及其名字，不论它的 t0：在构建 beat 之前规划视图时，可看命名地点落在
   哪里。灰色地点在安全框外，标签会被隐藏。

   mapBand(p, str, x, y, t0, { size: 64, sub, anchor, ground: COL.board, fill: COL.chalk, t1 }) -> g   一两个词
                                        放在影片地面色带上（用调色板里的 board 与 chalk），叠在地图上仍可读：
                                        标题、一个数字、一个名字；`sub` 是它下面更小的一行
   globeShot(p, D, view, dotsOn, arcsOn, { on })   这里的夜间地球（整部影片一个 WebGL canvas，移入每个 beat）；
                                        标记来自 Globe.clearMarks() / Globe.dot(lon, lat) / Globe.arc(a, b)；
                                        dotsOn(i, t)、arcsOn(i, t) -> 0..1；view 可以额外带 gain（城市灯光，1.6）
                                        与 dotScale。on 同 paperMap
   loadGlobe() -> Promise              加载 lib/globe.js 与它的贴图：loadGlobe().then(startShorts)（或 boot）；
                                        有文件缺失时会在控制台点名并正常 resolve，Globe 什么也不画（Globe.missing）
   mapXY(ll, v) -> [x, y] | null       把经度/纬度换算成某视图的舞台 px（地球与地图相同），在远侧时为 null
   mapKeys([[t, lon, lat, H, dx, dy]...], ease = io) -> view(t)   按关键帧运动的相机，关键帧之间缓动，第一帧
                                        从 0 起保持，最后一帧之后保持；lon 走最短方向，H 均匀变化
   mapRings(key) -> [[lon, lat]...][]   一个国家（'ITA'）或大区（'ITA/Lombardia'）的外轮廓，供 areas 或 SVG 使用
   mapCircle([lon, lat], km) -> ring   地面上一个圆，供 areas 使用
   CITIES {name: [lon, lat]}           来自 geo-lite.js（首都、大城市、geo.py --cities）
   MAP_COL                              land、sea、ink、line、night、hot（标记；book.css 的 --red）、mark、dim、
                                        urban、river：每一项在设置时取自 book.css 的 --map-<name>
                                        （--map-land: #ece3cd） */
'use strict';
const { paperMap, mapBand, globeShot, loadGlobe, mapXY, mapKeys, mapRings, mapCircle, CITIES, MAP_COL } = (() => {
  const DEG = Math.PI / 180, R0 = Math.min(SW, SH) / 2;   // H = 1 时的地球半径，舞台像素
  const X = document.createElement('canvas').getContext('2d');
  const css = (k, d) => { X.fillStyle = d; X.fillStyle = bookSetting(k) || d; return X.fillStyle; };
  const MAP_COL = { land: css('--map-land', '#ece3cd'), sea: css('--map-sea', '#bfcac6'), ink: css('--map-ink', '#2b2520'),
    line: css('--map-line', '#9a8a70'), night: css('--map-night', '#04060a'), hot: css('--map-hot', css('--red', '#c8281e')),
    mark: css('--map-mark', css('--mark', '#f4c430')), dim: css('--map-dim', '#6f6a62'), urban: css('--map-urban', '#cdb995'), river: css('--map-river', '#8fa9ad') };
  // Oswald 没有阿拉伯字母：阿拉伯语标签会使用它后面的字体
  const FONT = bookSetting('--map-font') || '"Oswald", "Arial Narrow", "Segoe UI", "SF Arabic", "Geeza Pro", "Noto Sans Arabic", sans-serif';
  const PORTRAIT = SH > SW, SAFE = PORTRAIT ? [50, 150, 810, 1290] : [60, 60, SW - 60, SH - 230];
  const clamp01 = v => Math.min(1, Math.max(0, v)), ramp = (t, a, b) => clamp01((t - a) / (b - a));
  const within = (t, on) => !on || (t >= on[0] && t <= on[1]);
  // 窗口之外的图层要隐藏，而不是留着它最后画的那一帧（跳转过去就会看到它）
  const shown = (e, v) => { const d = v ? '' : 'none'; if (e.style.display !== d) e.style.display = d; return v; };
  const GRID = new URLSearchParams(location.search).has('mapgrid');
  // shorts 的 shot() 把窗口记在它的 group 上：其中的地图或地球默认使用这个 `on`
  const shotOn = p => { for (let e = p; e && e.nodeType === 1; e = e.parentNode) if (e._on) return e._on; };

  /* ---------- 数据 ---------- */
  const unpack = (rs, q = 100) => rs.map(r => {   // 增量整数 -> {lam, cphi, sphi, c: 中心单位向量, rad}
    const n = r.length / 2, lam = new Float32Array(n), cphi = new Float32Array(n), sphi = new Float32Array(n);
    let x = 0, y = 0, cx = 0, cy = 0, cz = 0;
    for (let i = 0; i < n; i++) {
      x += r[2 * i]; y += r[2 * i + 1];
      lam[i] = x / q * DEG; const f = y / q * DEG; cphi[i] = Math.cos(f); sphi[i] = Math.sin(f);
      cx += cphi[i] * Math.cos(lam[i]); cy += cphi[i] * Math.sin(lam[i]); cz += sphi[i];
    }
    const l = Math.hypot(cx, cy, cz) || 1; cx /= l; cy /= l; cz /= l;
    let rad = 0;
    for (let i = 0; i < n; i++) rad = Math.max(rad, Math.acos(Math.min(1, cphi[i] * Math.cos(lam[i]) * cx + cphi[i] * Math.sin(lam[i]) * cy + sphi[i] * cz)));
    return { n, lam, cphi, sphi, c: [cx, cy, cz], rad };
  });
  const GL = window.GEO_LITE || { lod: [{}, {}], cities: {} };
  if (!window.GEO_LITE) console.error('map.js: no GEO_LITE; load ../img/geo-lite.js (made by geo.py) before map.js');
  const each = (o, f) => Object.fromEntries(Object.entries(o || {}).map(([k, v]) => [k, f(v)]));
  let DATA;
  const data = () => DATA || (DATA = {
    lod: GL.lod.map(L => each(L, rs => unpack(rs))),
    regions: each(GL.regions, R => each(R, rs => unpack(rs))),
    detail: each(GL.detail, d => ({ lakes: unpack(d.lakes, 1e4), urban: unpack(d.urban, 1e4), rivers: unpack(d.rivers, 1e4) })),
  });
  const decode = (rs, q = 100) => rs.map(r => { const o = []; let x = 0, y = 0; for (let i = 0; i < r.length; i += 2) { x += r[i]; y += r[i + 1]; o.push([x / q, y / q]); } return o; });
  const rawShape = key => { const [c, n] = key.split('/'); return n ? GL.regions?.[c]?.[n] : GL.lod[1][c] || GL.lod[0][c]; };
  function mapRings(key) {
    const rs = rawShape(key);
    if (!rs) throw new Error(`mapRings: no ${key} in geo-lite.js`);
    return decode(rs);
  }
  const mapCircle = ([lon, lat], km) => [...Array(48)].map((_, i) => { const a = i / 48 * 2 * Math.PI; return [lon + km / 111.2 / Math.cos(lat * DEG) * Math.cos(a), lat + km / 111.2 * Math.sin(a)]; });
  // 手工给出的经纬度环，按数据同样的方式打包，使投影方式一致
  const pack = rings => unpack((typeof rings[0][0] === 'number' ? [rings] : rings).map(r => {
    const o = []; let px = 0, py = 0; for (const [x, y] of r) { const qx = Math.round(x * 1e4), qy = Math.round(y * 1e4); o.push(qx - px, qy - py); px = qx; py = qy; } return o; }), 1e4);

  /* ---------- 视图 ---------- */
  function mapXY([lon, lat], v) {
    const k = R0 / v.H, dl = (lon - v.lon) * DEG, f = lat * DEG, f0 = v.lat * DEG;
    if (Math.sin(f0) * Math.sin(f) + Math.cos(f0) * Math.cos(f) * Math.cos(dl) < 0) return null;
    let x = Math.cos(f) * Math.sin(dl), y = Math.cos(f0) * Math.sin(f) - Math.sin(f0) * Math.cos(f) * Math.cos(dl);
    if (v.roll) { const c = Math.cos(v.roll * DEG), s = Math.sin(v.roll * DEG); [x, y] = [x * c + y * s, y * c - x * s]; }
    return [SW / 2 + (v.dx || 0) + k * x, SH / 2 + (v.dy || 0) - k * y];
  }
  function mapKeys(K, ease = io) {
    return t => {
      let i = 0; while (i < K.length - 2 && t > K[i + 1][0]) i++;
      const [t0, l0, f0, h0, x0 = 0, y0 = 0] = K[i], [t1, l1, f1, h1, x1 = 0, y1 = 0] = K[Math.min(i + 1, K.length - 1)];
      const q = t1 > t0 ? ease(ramp(t, t0, t1)) : 1, dl = ((l1 - l0) % 360 + 540) % 360 - 180;   // 走最短方向
      return { lon: l0 + dl * q, lat: f0 + (f1 - f0) * q, H: h0 * (h1 / h0) ** q, dx: x0 + (x1 - x0) * q, dy: y0 + (y1 - y0) * q };
    };
  }

  /* ---------- 纸地图 ---------- */
  // 在颜色里正片叠底一层纸纹，做成固定在 canvas 上的图案：只烘焙一次，之后每帧零开销（每帧在整个 canvas 上
  // 混合纸纹会让 Firefox 多花 7 ms）
  const GRAIN = {};
  let NOISE;
  function grained(ctx, colour) {
    if (!NOISE) {
      NOISE = document.createElement('canvas'); NOISE.width = NOISE.height = 256;
      const x = NOISE.getContext('2d'), im = x.createImageData(256, 256);
      let s = 11; const R = () => (s = (s * 16807) % 2147483647) / 2147483647;
      for (let i = 0; i < im.data.length; i += 4) { const v = 255 - R() * R() * 70; im.data[i] = im.data[i + 1] = im.data[i + 2] = v; im.data[i + 3] = 255; }
      x.putImageData(im, 0, 0);
    }
    if (!GRAIN[colour]) {
      const c = document.createElement('canvas'); c.width = c.height = 256;
      const x = c.getContext('2d'); x.fillStyle = colour; x.fillRect(0, 0, 256, 256);
      x.globalCompositeOperation = 'multiply'; x.globalAlpha = .5; x.drawImage(NOISE, 0, 0);
      GRAIN[colour] = c;
    }
    return ctx.createPattern(GRAIN[colour], 'repeat');
  }
  function hatchPattern(ctx) {
    const tile = document.createElement('canvas'); tile.width = tile.height = 12;
    const tc = tile.getContext('2d'); tc.strokeStyle = MAP_COL.ink; tc.lineWidth = 2.6;
    tc.beginPath(); tc.moveTo(-3, 15); tc.lineTo(15, -3); tc.moveTo(-3, 3); tc.lineTo(3, -3); tc.moveTo(9, 15); tc.lineTo(15, 9); tc.stroke();
    return ctx.createPattern(tile, 'repeat');
  }
  const measure = (str, size) => { X.font = `600 ${size}px ${FONT}`; return X.measureText(str).width; };
  const backEase = typeof back === 'function' ? back : out;

  function paperMap(p, D, view, { lit, litFill, region, regions = false, hatch, areas = [], detail, dots = [], routes = [],
    cities = [], urban = true, labelSize = 36, safe = SAFE, on = shotOn(p), bg = MAP_COL.night, px = 1 } = {}) {
    const fillOf = typeof litFill === 'function' ? litFill : () => litFill || MAP_COL.hot;
    const colAt = (c, t) => typeof c === 'function' ? c(t) : c;
    const geo = data();
    const g = G(p, {}), fo = mk('foreignObject', { x: 0, y: 0, width: SW, height: SH }, g);
    const cv = document.createElement('canvas'); cv.width = SW * px; cv.height = SH * px;
    cv.style.cssText = `width:${SW}px;height:${SH}px;display:block`;
    fo.appendChild(cv);
    const ctx = cv.getContext('2d'), land = grained(ctx, MAP_COL.land), sea = grained(ctx, MAP_COL.sea), hatchFill = hatchPattern(ctx);
    const lab = G(g, {});
    // 一座城市：[geo-lite.js 里的名字, t0, side, t1, 显示的文字]；文字默认取名字，所以另一语言的影片可以用
    // geo-lite 的名字查找，并显示自己的写法：['Cairo', 2, 'l', null, 'القاهرة']
    const labels = cities.map(([name, t0, side = 'r', t1, shown = name]) => {
      if (!CITIES[name]) throw new Error(`paperMap: no city ${name} in geo-lite.js (geo.py --cities); a label in the film's language goes fifth: [name, t0, side, t1, label]`);
      const e = G(lab, { o: 0 }), w = measure(shown.toUpperCase(), labelSize);
      const tx = T(e, shown.toUpperCase(), { x: 0, y: 0, size: labelSize, fill: MAP_COL.ink, font: FONT, weight: 600, anchor: 'start' });
      tx.setAttribute('stroke', MAP_COL.land); tx.setAttribute('stroke-width', labelSize / 5); tx.setAttribute('paint-order', 'stroke'); tx.setAttribute('stroke-linejoin', 'round');
      return { e, name, ll: CITIES[name], t0, t1, side, w };
    });
    // 标签每帧按视图摆放（开销小：put() 只写有变化的部分），所以跳转与播放到的同一帧一致；按列表顺序，
    // 各自先放在自己那侧，再试另一侧，若会盖住更早的标签就隐藏
    const said = new Set();
    const OFF = { x: -999, y: -999, o: 0 };   // 把隐藏的标签停在固定位置，保证跳转与播放的同一帧一致
    function placeLabels(s, a, t) {
      const boxes = [];
      labels.forEach((l, i) => {
        const P = mapXY(l.ll, s);   // canvas 会随 roll 旋转；mapXY 把标签的点一起转，文字本身保持竖直
        if (!a[i] || !P || P[0] < safe[0] || P[0] > safe[2] || P[1] < safe[1] || P[1] > safe[3]) return put(l.e, OFF);
        const y = Math.max(safe[1] + labelSize * .8, Math.min(safe[3], P[1] + labelSize * .3));
        const at = side => { let x = side === 'l' ? P[0] - 14 - l.w : P[0] + 14;
          if (x + l.w > safe[2]) x = P[0] - 14 - l.w; if (x < safe[0]) x = P[0] + 14;
          return Math.max(safe[0], Math.min(safe[2] - l.w, x)); };
        const hit = x => boxes.find(b => x < b.x1 + 6 && x + l.w > b.x0 - 6 && y - labelSize * .8 < b.y1 && y + labelSize * .25 > b.y0);
        const x = [at(l.side), at(l.side === 'l' ? 'r' : 'l')].find(x => !hit(x));
        if (x === undefined) {
          const b = hit(at(l.side));
          if (!said.has(l.name + b.name)) { said.add(l.name + b.name); console.warn(`paperMap: label ${l.name} hidden from ${t.toFixed(1)} s, on top of ${b.name}: give one an end (t1, the fourth item of its cities entry)`); }
          return put(l.e, OFF);
        }
        boxes.push({ name: l.name, x0: x, x1: x + l.w, y0: y - labelSize * .8, y1: y + labelSize * .25 });
        put(l.e, { x, y, o: a[i] });
      });
    }
    const rkeys = regions === true ? Object.keys(geo.regions) : regions || [];
    const regionSets = Object.entries(geo.regions).flatMap(([c, R]) => Object.entries(R).map(([n, rs]) => ({ c, n, rs })));
    const rlost = rkeys.filter(c => !geo.regions[c]);
    if (rlost.length) console.error(`paperMap: regions ${rlost.join(', ')} not in geo-lite.js, which has regions of ${Object.keys(geo.regions).join(', ') || 'no country (geo.py --regions)'}`);
    // 在 lit、region 或 hatch 里拼错的名字不会点亮任何东西，也不作声：在整个 beat 上逐个试，若全都没亮过，
    // 就把数据里的键列出来
    const nothing = (f, names, what) => {
      const span = isFinite(D) && D > 0 ? D : 10;
      for (let i = 0; i <= 24; i++) { const t = span * i / 24; if (names.some(([n, c]) => f(n, t, c) > 0)) return; }
      const ns = names.map(([n]) => n);
      console.error(`paperMap: ${what} lights nothing in ${span.toFixed(1)} s: its keys are ${ns.slice(0, 40).join(', ')}${ns.length > 40 ? ` … (${ns.length})` : ''}`);
    };
    const isos = [...new Set([...Object.keys(geo.lod[0]), ...Object.keys(geo.lod[1])])].map(c => [c]);
    if (typeof lit === 'function') nothing(lit, isos, 'lit');
    if (typeof region === 'function') nothing(region, regionSets.map(R => [R.n, R.c]), 'region');
    if (typeof hatch === 'function') nothing(hatch, [...isos, ...regionSets.map(R => [R.n])], 'hatch');
    const AREAS = areas.map(([shape, at, style = {}]) => {
      const rs = typeof shape === 'string'
        ? (shape.includes('/') ? geo.regions[shape.split('/')[0]]?.[shape.split('/')[1]] : geo.lod[1][shape] || geo.lod[0][shape]) : pack(shape);
      if (!rs) throw new Error(`paperMap: no area ${shape} in geo-lite.js`);
      return { rs, a: typeof at === 'function' ? at : t => ramp(t, at, at + .35), fill: 'fill' in style ? style.fill : 'hatch',
        line: 'line' in style ? style.line : MAP_COL.ink, width: style.width ?? 3 };
    });
    const details = detail === true ? Object.values(geo.detail) : detail ? [geo.detail[detail]] : [];
    if (details.some(d => !d)) throw new Error(`paperMap: no detail ${detail} in geo-lite.js (geo.py --detail)`);
    const vf = t => ({ lon: 0, lat: 0, H: 1.15, ...view(t) });

    // 把环投影成视图 v 的 Path2D；open：河流，不闭合
    function addRing(P, r, v, open) {
      const { l0, sf0, cf0, k, cx, cy } = v;
      let lx = 1e9, ly = 1e9;
      for (let i = 0; i < r.n; i++) {
        const dl = r.lam[i] - l0, cdl = Math.cos(dl), cp = r.cphi[i], sp = r.sphi[i];
        let x = cp * Math.sin(dl), y = cf0 * sp - sf0 * cp * cdl;
        if (sf0 * sp + cf0 * cp * cdl < 0) { const l = Math.hypot(x, y) || 1; x /= l; y /= l; }   // 远侧：压到圆盘边缘
        const Xp = cx + k * x, Yp = cy - k * y;
        if (!i) { P.moveTo(Xp, Yp); lx = Xp; ly = Yp; }
        else if (Math.abs(Xp - lx) + Math.abs(Yp - ly) > 1 || i === r.n - 1) { P.lineTo(Xp, Yp); lx = Xp; ly = Yp; }   // 不足一像素：丢弃
      }
      if (!open) P.closePath();
    }
    const visible = (r, v) => {
      const d = Math.acos(Math.max(-1, Math.min(1, r.c[0] * v.ex + r.c[1] * v.ey + r.c[2] * v.ez)));
      return d - r.rad < v.reach && r.rad * v.k > .6;
    };
    // 视图不动时缓存投影形状：点亮一个国家淡入只需一次填充，不必重新投影
    let cacheSig, cache;
    const shape = (id, rs, v, open) => {
      if (!cache.has(id)) { const P = new Path2D(); for (const r of rs || []) if (visible(r, v)) addRing(P, r, v, open); cache.set(id, P); }
      return cache.get(id);
    };

    let drawn = null;   // canvas 上内容的签名：没变化就不重画
    clockRun(t => {
      if (!shown(g, within(t, on))) return;
      const s = vf(t), k = R0 / s.H;
      const L = k > 900 ? geo.lod[1] : geo.lod[0], keys = Object.keys(L);
      const pop = (t0, d = .25) => { const q = ramp(t, t0, t0 + d); return q && backEase(q); };
      const vals = {
        lit: lit ? keys.map(c => clamp01(lit(c, t))) : [],
        reg: region ? regionSets.map(R => clamp01(region(R.n, t, R.c))) : [],
        hat: hatch ? [...keys, ...regionSets.map(R => R.n)].map(c => clamp01(hatch(c, t))) : [],
        area: AREAS.map(A => clamp01(A.a(t))),
        det: details.length ? ramp(k, R0 / .22, R0 / .06) : 0,
        route: routes.map(([, , t0, dur = .8]) => ramp(t, t0, t0 + dur) + pop(t0 + dur)),
        rfade: routes.map(([, , , , st]) => st?.t1 == null ? 1 : 1 - ramp(t, st.t1, st.t1 + .4)),
        rcol: routes.map(([, , , , st]) => colAt(st?.colour ?? MAP_COL.hot, t)),
        areac: AREAS.map(A => colAt(A.fill, t)),
        dot: dots.map(d => pop(d[2])),
        dotc: dots.map(d => typeof d[4] === 'function' ? d[4](t) : d[4]),
        lab: labels.map(l => ramp(t, l.t0, l.t0 + .3) * (l.t1 == null ? 1 : 1 - ramp(t, l.t1, l.t1 + .4))),
      };
      vals.litc = keys.map((c, i) => vals.lit[i] ? fillOf(c, t) : 0);   // 填充色也算进签名：颜色变化会触发重绘
      vals.regc = regionSets.map((R, i) => vals.reg[i] ? fillOf(R.n, t) : 0);
      placeLabels(s, vals.lab, t);
      const vsig = [s.lon, s.lat, s.H, s.dx || 0, s.dy || 0, s.roll || 0].map(n => n.toPrecision(9)).join();   // 相对精度：H .006 已经是一座城市
      const sig = vsig + JSON.stringify(vals);
      if (sig === drawn) return;
      drawn = sig;
      const l0 = s.lon * DEG, f0 = s.lat * DEG;
      const v = { l0, sf0: Math.sin(f0), cf0: Math.cos(f0), k, cx: SW / 2 + (s.dx || 0), cy: SH / 2 + (s.dy || 0),
        ex: Math.cos(f0) * Math.cos(l0), ey: Math.cos(f0) * Math.sin(l0), ez: Math.sin(f0) };
      const diag = Math.hypot(SW / 2 + Math.abs(s.dx || 0), SH / 2 + Math.abs(s.dy || 0));
      v.reach = diag >= k ? Math.PI / 2 : Math.asin(diag / k);
      if (vsig !== cacheSig) { cacheSig = vsig; cache = new Map(); }
      ctx.setTransform(px, 0, 0, px, 0, 0);
      if (bg) { ctx.fillStyle = bg; ctx.fillRect(0, 0, SW, SH); } else ctx.clearRect(0, 0, SW, SH);
      // roll：顺时针，与地球相机和 mapXY 的转向一致
      if (s.roll) { ctx.translate(v.cx, v.cy); ctx.rotate(s.roll * DEG); ctx.translate(-v.cx, -v.cy); }
      const disc = new Path2D(); disc.arc(v.cx, v.cy, k, 0, 2 * Math.PI);
      ctx.fillStyle = sea; ctx.fill(disc);
      ctx.save(); ctx.clip(disc);
      const all = shape('all', keys.flatMap(c => L[c]), v);
      ctx.fillStyle = land; ctx.fill(all);
      ctx.strokeStyle = MAP_COL.line; ctx.lineWidth = 1; ctx.lineJoin = 'bevel'; ctx.stroke(all);   // 圆形连接：10 ms 描边里的大头
      if (vals.det && urban) for (const [j, d] of details.entries()) {   // 在点亮的国家之下，绝不弄脏它们
        ctx.globalAlpha = .8 * vals.det; ctx.fillStyle = MAP_COL.urban; ctx.fill(shape('du' + j, d.urban, v)); ctx.globalAlpha = 1;
      }
      const fillA = (P, a, f) => { if (a > 0) { ctx.globalAlpha = a * .85; ctx.fillStyle = f; ctx.fill(P); ctx.globalAlpha = 1; } };
      keys.forEach((c, i) => vals.lit[i] && fillA(shape('c' + c, L[c], v), vals.lit[i], vals.litc[i]));
      regionSets.forEach((R, i) => vals.reg[i] && fillA(shape('r' + R.c + R.n, R.rs, v), vals.reg[i], vals.regc[i]));
      if (rkeys.length) {
        const P = shape('borders', regionSets.filter(R => rkeys.includes(R.c)).flatMap(R => R.rs), v);
        ctx.setLineDash([4, 3]); ctx.lineWidth = .9; ctx.strokeStyle = MAP_COL.line; ctx.stroke(P); ctx.setLineDash([]);
      }
      if (vals.det) for (const [j, d] of details.entries()) {
        ctx.globalAlpha = vals.det; ctx.fillStyle = sea; const lk = shape('dl' + j, d.lakes, v); ctx.fill(lk);
        ctx.strokeStyle = MAP_COL.river; ctx.lineJoin = 'round'; ctx.lineWidth = 1; ctx.stroke(lk);
        ctx.lineWidth = Math.min(5, k / 4000); ctx.lineCap = 'round'; ctx.stroke(shape('dr' + j, d.rivers, v, true));
        ctx.globalAlpha = 1; ctx.lineJoin = 'bevel';
      }
      const hatchA = (P, a) => { if (a > 0) { ctx.globalAlpha = a * .7; ctx.fillStyle = hatchFill; ctx.fill(P); ctx.globalAlpha = a * .12; ctx.fillStyle = MAP_COL.ink; ctx.fill(P); ctx.globalAlpha = 1; } };
      if (hatch) {
        keys.forEach((c, i) => vals.hat[i] && hatchA(shape('c' + c, L[c], v), vals.hat[i]));
        regionSets.forEach((R, i) => vals.hat[keys.length + i] && hatchA(shape('r' + R.c + R.n, R.rs, v), vals.hat[keys.length + i]));
      }
      AREAS.forEach((A, i) => {
        const a = vals.area[i]; if (!a) return;
        const P = shape('a' + i, A.rs, v);
        const f = vals.areac[i];
        if (f === 'hatch') hatchA(P, a); else if (f) fillA(P, a / .85, f);
        if (A.line) { ctx.globalAlpha = a; ctx.strokeStyle = A.line; ctx.lineWidth = A.width; ctx.lineJoin = 'round'; ctx.stroke(P); ctx.globalAlpha = 1; ctx.lineJoin = 'bevel'; }
      });
      ctx.restore();
      // 标记按舞台 px 绘制，所以在任何缩放下都保持大小
      const xy = ll => mapXY(ll, { ...s, roll: 0 });
      ctx.save(); ctx.clip(disc);   // 越过圆盘边缘的弧线会漂在太空里
      ctx.lineCap = 'round';
      routes.forEach(([a, b, t0, dur = .8, { width = 3.5, dash, via = [], dot = true } = {}], ri) => {
        const q = ramp(t, t0, t0 + dur), P = [a, ...via, b].map(xy), colour = vals.rcol[ri];
        if (!q || !vals.rfade[ri] || P.some(x => !x)) return;
        ctx.globalAlpha = vals.rfade[ri];
        // 每条腿走一段平缓的弧（高度为长度的四分之一；经过 via 点时为其八分之一），采样后
        // 只画前 q 比例的点
        const S = [P[0]];
        P.slice(1).forEach((B, i) => { const A = P[i], lift = Math.hypot(B[0] - A[0], B[1] - A[1]) * (via.length ? .08 : .25),
          mx = (A[0] + B[0]) / 2, my = (A[1] + B[1]) / 2 - lift, n = via.length ? 16 : 24;
          for (let j = 1; j <= n; j++) { const u = j / n; S.push([(1 - u) ** 2 * A[0] + 2 * u * (1 - u) * mx + u * u * B[0], (1 - u) ** 2 * A[1] + 2 * u * (1 - u) * my + u * u * B[1]]); } });
        ctx.strokeStyle = colour; ctx.lineWidth = width; ctx.setLineDash(dash || []);
        ctx.beginPath(); ctx.moveTo(...S[0]);
        for (let i = 1; i <= (S.length - 1) * q; i++) ctx.lineTo(...S[i]);
        ctx.stroke(); ctx.setLineDash([]);
        if (q >= 1 && dot) dotAt(P[P.length - 1], 7 * pop(t0 + dur), colour, vals.rfade[ri]);
        ctx.globalAlpha = 1;
      });
      ctx.restore();
      dots.forEach(([lon, lat, , r = 7], i) => { const P = xy([lon, lat]); if (P) dotAt(P, r * vals.dot[i], vals.dotc[i]); });
      ctx.fillStyle = MAP_COL.ink;
      labels.forEach((l, i) => {
        const P = xy(l.ll), a = vals.lab[i];
        if (P && a) { ctx.globalAlpha = a; ctx.beginPath(); ctx.arc(P[0], P[1], 5, 0, 2 * Math.PI); ctx.fill(); ctx.globalAlpha = 1; }
      });
      if (GRID) drawGrid(s, xy);
    }, D, { tail: true });
    // ?mapgrid：画出安全框（safe box）、视图，以及 CITIES 里每个地点在此视图下的位置，便于规划
    function drawGrid(s, xy) {
      ctx.strokeStyle = MAP_COL.hot; ctx.lineWidth = 2; ctx.setLineDash([12, 8]);
      ctx.strokeRect(safe[0], safe[1], safe[2] - safe[0], safe[3] - safe[1]); ctx.setLineDash([]);
      ctx.font = `600 22px ${FONT}`; ctx.textBaseline = 'middle';
      for (const [name, ll] of Object.entries(CITIES)) {
        const P = xy(ll); if (!P || P[0] < 0 || P[0] > SW || P[1] < 0 || P[1] > SH) continue;
        const inside = P[0] >= safe[0] && P[0] <= safe[2] && P[1] >= safe[1] && P[1] <= safe[3];
        ctx.fillStyle = inside ? MAP_COL.ink : MAP_COL.dim;
        ctx.beginPath(); ctx.arc(P[0], P[1], 4, 0, 2 * Math.PI); ctx.fill();
        ctx.fillText(`${name} ${P[0].toFixed(0)},${P[1].toFixed(0)}`, P[0] + 8, P[1]);
      }
      ctx.fillStyle = MAP_COL.hot; ctx.textBaseline = 'top';
      ctx.fillText(`lon ${s.lon.toFixed(3)} lat ${s.lat.toFixed(3)} H ${s.H.toPrecision(3)}` + (s.dx || s.dy ? ` dx ${s.dx || 0} dy ${s.dy || 0}` : ''), safe[0] + 8, safe[1] + 8);
      ctx.textBaseline = 'alphabetic';
    }
    function dotAt([x, y], r, colour = MAP_COL.hot, a = 1) {
      if (r <= 0) return;
      ctx.fillStyle = colour; ctx.globalAlpha = a; ctx.beginPath(); ctx.arc(x, y, r, 0, 2 * Math.PI); ctx.fill();
      ctx.globalAlpha = .25 * a; ctx.beginPath(); ctx.arc(x, y, r * 2.2, 0, 2 * Math.PI); ctx.fill(); ctx.globalAlpha = 1;
    }
    return { g, view: vf, xy: (ll, t) => mapXY(ll, vf(t)) };
  }

  // 放在影片地面色带上的文字，叠在纸地图上仍可读（奶油色文字会在陆地上消失）；以 (x, y) 居中，或按
  // 'start' / 'end' 停靠，下面可有一行更小的 `sub`；在 t0 淡入，给了 t1 时在 t1 淡出
  function mapBand(p, str, x, y, t0, { size = 64, sub, anchor = 'middle', ground = COL.board, fill = COL.chalk, o = .94, t1 } = {}) {
    str = str.toUpperCase();
    const ls = isRTL(str) ? 0 : .02;   // 阿拉伯字母连写：字间不加间距
    const w = Math.max(measure(str, size) * (1 + ls), sub ? measure(sub, size * .42) : 0) + size * .9, g = G(p, { x, y, o: 0 });
    const x0 = anchor === 'middle' ? -w / 2 : anchor === 'end' ? -w : 0;
    mk('rect', { x: x0, y: -size * 1.02, width: w, height: size * 1.32 + (sub ? size * .62 : 0), fill: ground, opacity: o }, g);
    T(g, str, { x: x0 + w / 2, y: 0, size, fill, font: FONT, weight: 600, anchor: 'middle' }).setAttribute('letter-spacing', `${ls}em`);
    if (sub) T(g, sub, { x: x0 + w / 2, y: size * .66, size: size * .42, fill: COL.dim, font: FONT, anchor: 'middle' });
    g._w = w; tw(g, { o: 1 }, t0, .35, out);
    if (t1 != null) hide(g, t1, .4);
    return g;
  }

  /* ---------- 地球 ---------- */
  function globeShot(p, D, view, dotsOn, arcsOn, { on = shotOn(p) } = {}) {
    if (!window.Globe) throw new Error('globeShot: the globe is not loaded; start the chapter with loadGlobe().then(...)');
    const g = Globe.mount(p);
    clockRun(t => shown(g, within(t, on)) && Globe.draw({ H: 1.15, ...view(t) }, dotsOn && (i => dotsOn(i, t)), arcsOn && (i => arcsOn(i, t))), D, { tail: true });
    return g;
  }
  // 加载失败的地球会逐个文件说明，影片继续播放：之后每个 globeShot() 都不显示内容
  const HERE = document.currentScript?.src || location.href;
  const loadGlobe = () => import('./globe.js').then(() => new Promise(r => { (function w() { window.GLOBE_READY ? r() : setTimeout(w, 30); })(); }))
    .catch(async e => {
      const files = ['globe.js', 'vendor/three.module.js', 'vendor/three.core.js'];
      const gone = (await Promise.all(files.map(f => fetch(new URL(f, HERE), { method: 'HEAD' }).then(r => !r.ok, () => true)))).map((g, i) => g && 'lib/' + files[i]).filter(Boolean);
      console.error(`map.js: the globe did not load (${gone.length ? 'missing ' + gone.join(', ') + ': geo.py --globe <book>/lib makes them' : e.message}); its shots stay empty`);
      const none = () => {};   // 一个什么都不画的 Globe，让章节自己的 Globe.dot() 调用与 globeShot() 仍能运行
      window.Globe = { missing: true, draw: none, dot: none, arc: none, vec: none, clearMarks: none, mount: p => G(p, {}) };
    });

  return { paperMap, mapBand, globeShot, loadGlobe, mapXY, mapKeys, mapRings, mapCircle, CITIES: GL.cities, MAP_COL };
})();
