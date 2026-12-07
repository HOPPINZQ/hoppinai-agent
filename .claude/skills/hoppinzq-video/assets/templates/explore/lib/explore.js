/* 一张可探索的地图（hoppinzq-video 的 explore 套件，来自 The Map Redrawn 与 Time of the Magicians）。每年在
   地图上播放它的事件（相机、图钉、卡片、点亮一个大区），然后人物沿各自的路线行走；地图本身随故事改变
   状态（哪些区域属于哪个国家、省份或领地）；带卡片的地点可以点击。
   本文件在每本书里都相同；书自己的内容都是数据：
     lib/states.js   ATLAS（地图文件与显示方式）、STATES、PALETTES、KIND_COLOR
     lib/story.js    INTRO、PEOPLE、PLACES、START、YEARS，以及可选的 PLACE_CARDS、RENAMED、WORDS
     lib/events.js   EVENTS
     lib/sprite.js   figureSprite(id)：行走的人物怎么画
     audio/<lang>/timings.js（tts.py、eleven.py）：有哪些片段；或 lib/voiced.js（VOICED、MUSIC）
   它按自己的时钟运行（定时器与 requestAnimationFrame），不是引擎的 beat 时钟：不能跳转，不能导出。
   世界单位是同一个兰伯特圆锥投影上的千米；SVG 的 y 向下。结尾的 window.MAP 供 explore.py 使用。 */
'use strict';
(async () => {
  const NS = 'http://www.w3.org/2000/svg';
  const $ = s => document.querySelector(s);
  const svg = $('#map'), params = new URLSearchParams(location.search);
  // 数据文件里的可选名字（顶层 const 不在 window 上，所以逐个用 typeof 询问）
  /* global ATLAS, PALETTES, KIND_COLOR, PLACE_CARDS, RENAMED, WORDS */
  const A = Object.assign({ topo: 'data/map.topo.json', areas: 'areas', regions: 'regions', regionKey: 'name', rotate: [0, 0] }, typeof ATLAS !== 'undefined' ? ATLAS : {});
  const LANG = document.documentElement.lang || 'en', CLIP = id => `audio/${LANG}/${id}.mp3`;
  const SAY = Object.assign({ listen: '▶ 倾听', pause: '❚❚ 暂停', open: '打开人物卡片', openPlace: '打开地点卡片', gone: name => `${name} 已不在图上；卡片会说明原因` }, typeof WORDS !== 'undefined' ? WORDS : {});
  const CARDS = typeof PLACE_CARDS !== 'undefined' ? PLACE_CARDS : {}, RENAME = typeof RENAMED !== 'undefined' ? RENAMED : {};
  const el = (tag, attrs = {}, parent) => {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    if (parent) parent.appendChild(e);
    return e;
  };
  const YEAR_KEYS = Object.keys(YEARS).map(Number), FIRST = Math.min(...YEAR_KEYS), LAST = Math.max(...YEAR_KEYS), WHO = Object.keys(PEOPLE);
  const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const SPEED = +params.get('speed') || 1;   // ?speed=4 plays the film four times faster (for checks)
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

  /* ---------- 定时器：每一处等待都有计数，停止的场景不会留下任何东西 ---------- */
  const timers = new Set(), frames = new Set(), waits = new Set();   // waits：影片正在等待的东西；wake() 会结束它们全部
  const wake = () => { for (const f of [...waits]) f(); };
  function later(fn, ms) { const t = setTimeout(() => { timers.delete(t); fn(); }, ms); timers.add(t); return t; }
  function raf(fn) { const f = requestAnimationFrame(t => { frames.delete(f); fn(t); }); frames.add(f); return f; }
  function cancelAll() { for (const t of timers) clearTimeout(t); for (const f of frames) cancelAnimationFrame(f); timers.clear(); frames.clear(); }
  let film = null, epoch = 0;   // film：正在播放的年份 { y, skip }；每次停止场景时 epoch 改变

  // 影片可以被唤醒的一段等待；这一年在跳过时立即结束
  function hold(ms) {
    return new Promise(r => {
      if (film?.skip) return r();
      const done = () => { clearTimeout(t); timers.delete(t); waits.delete(done); r(); }, t = setTimeout(done, ms / SPEED);
      timers.add(t); waits.add(done);
    });
  }

  /* ---------- 地图数据 ---------- */
  const topo = await fetch(A.topo).then(r => { if (!r.ok) throw new Error(`explore: no map file ${A.topo} (${r.status}): make it with topo.py`); return r.json(); });
  if (!topo.objects[A.areas]) throw new Error(`explore: ${A.topo} has no object '${A.areas}' (it has ${Object.keys(topo.objects).join(', ')}): set ATLAS.areas`);
  const PORTRAIT = innerWidth <= 700 && innerHeight > 520;   // 竖放的手机
  // ATLAS.rotate：[宽屏上的角度, 竖屏手机上的角度]，顺时针；把狭长的国家转成横贯屏幕
  const ROT = (params.has('rot') ? +params.get('rot') : PORTRAIT ? A.rotate[1] : A.rotate[0]) * Math.PI / 180, COS = Math.cos(ROT), SIN = Math.sin(ROT);
  const arcs = Topo.decode(topo), M = (m => [COS * m[0], SIN * m[0], -SIN * m[3], COS * m[3], COS * m[4] - SIN * m[5], SIN * m[4] + COS * m[5]])(Topo.matrix(topo));
  const toKm = q => [M[0] * q[0] + M[2] * q[1] + M[4], M[1] * q[0] + M[3] * q[1] + M[5]];   // 文件量化单位 -> 屏幕上的千米
  const toQ = p => { const det = M[0] * M[3] - M[1] * M[2], x = p[0] - M[4], y = p[1] - M[5]; return [(M[3] * x - M[2] * y) / det, (M[0] * y - M[1] * x) / det]; };
  const domGeoms = topo.objects[A.areas].geometries, provGeoms = topo.objects[A.regions]?.geometries || [];
  // 地图的每一块（一个领地、一个省）是一个区域；states.js 对它们分组。d：这一块在文件里的属性
  const domains = domGeoms.map(g => ({ ...g.properties }));
  const owner = Topo.owners(domGeoms);
  const nbr = domGeoms.map(() => new Set());   // 相邻的区域
  for (const gs of owner.values()) if (gs.length === 2) { nbr[gs[0]].add(gs[1]); nbr[gs[1]].add(gs[0]); }

  /* 投影：建图时所用的投影，GRS80 上的兰伯特等角圆锥投影（topo.py 把它写进文件） */
  const cone = A.lambert || topo.projection?.lambert;
  if (!cone) throw new Error(`explore: ${A.topo} names no projection: set ATLAS.lambert [lat1, lat2, lat0, lon0]`);
  const xy = (() => {
    const [p1, p2, p0, l0] = cone, a = 6378137, f = 1 / 298.257222101, e = Math.sqrt(f * (2 - f)), r = Math.PI / 180;
    const mm = p => Math.cos(r * p) / Math.sqrt(1 - e * e * Math.sin(r * p) ** 2);
    const tt = p => Math.tan(Math.PI / 4 - r * p / 2) / ((1 - e * Math.sin(r * p)) / (1 + e * Math.sin(r * p))) ** (e / 2);
    const n = p1 === p2 ? Math.sin(r * p1) : (Math.log(mm(p1)) - Math.log(mm(p2))) / (Math.log(tt(p1)) - Math.log(tt(p2)));
    const F = mm(p1) / (n * tt(p1) ** n), rho = p => a * F * tt(p) ** n;
    return (lon, lat) => { const th = n * r * (lon - l0), x = rho(lat) * Math.sin(th) / 1000, y = -(rho(p0) - rho(lat) * Math.cos(th)) / 1000; return [COS * x - SIN * y, SIN * x + COS * y]; };
  })();
  const P = {};   // 路线停留点与带卡片的地点，已投影；第五项为 true：在图外，但保持在画框内（placeOff）
  for (const [key, [name, lon, lat, side, off]] of Object.entries(PLACES)) P[key] = { key, name, side: side || 'r', off: !!off, p: xy(lon, lat), p0: xy(lon, lat) };   // p0：它真正所在的位置；p 可能被移动，以留在屏幕上
  for (const k of Object.keys(CARDS)) if (!P[k]) console.error(`story.js: PLACE_CARDS.${k}: no place '${k}' in PLACES`);
  for (const [k, [, to]] of Object.entries(RENAME)) for (const key of [k, to]) if (!P[key]) console.error(`story.js: RENAMED.${k}: no place '${key}' in PLACES`);

  /* ---------- 检查：说明故事要求、而地图做不到的事情 ---------- */
  const where = { [FIRST - 1]: { ...START } };   // where[y][w]：第 y 年末停留的地点
  const gone = { [FIRST - 1]: {} };   // gone[y][w]：第 y 年不在图上；卡片的 gone: true 在此后每一年都成立
  const isGone = (y, w) => !!gone[y]?.[w];
  for (let y = FIRST; y <= LAST; y++) {
    where[y] = {}; gone[y] = {};
    for (const w of WHO) {
      const c = YEARS[y]?.[w];
      gone[y][w] = !!c?.gone || gone[y - 1][w];
      if (!c) { console.error(`story.js: ${y} has no card for ${w}`); where[y][w] = where[y - 1][w]; continue; }
      for (const k of [...c.route, c.at]) if (!P[k]) console.error(`story.js: ${y} ${w}: no place '${k}' in PLACES`);
      if (c.route.length && c.route.at(-1) !== c.at) console.error(`story.js: ${y} ${w}: route ends at ${c.route.at(-1)}, card says ${c.at}`);
      where[y][w] = c.at;
    }
    if (!EVENTS[y]?.length) console.error(`events.js: no EVENTS[${y}]`);
    for (const e of EVENTS[y] || []) if (e.state && !STATES.some(s => s.id === e.state)) console.error(`events.js: ${y}: no state '${e.state}'`);
  }
  const stateEnd = y => { let id = STATES[0].id; for (let k = FIRST; k <= y; k++) for (const e of EVENTS[k]) if (e.state) id = e.state; return id; };

  /* ---------- 地图图层 ---------- */
  const geo = el('g', { id: 'geo', transform: `matrix(${M.join(' ')})` }, svg);   // 文件量化单位 -> 千米
  // 每个形状两份：文件里的原样，以及相机移动时用的粗略版（约 1 km，2 km 以下的小岛不画）；
  // 文件单位下的 ATLAS.rough [容差, 最小小岛] 与 ATLAS.coastCell 可手工设置它们
  const unit = topo.transform.scale[0], [tol, islet] = A.rough || [1000 / unit, 2000 / unit], cell = A.coastCell || 50000 / unit;
  const rough = Topo.simplify(arcs, tol), shape = polys => [Topo.rings(arcs, polys), Topo.rings(rough, polys, islet)];
  // 陆地：文件自带的外轮廓（topo.py 会写一条），否则用所有区域；它的海岸线是只属于一个区域的弧线
  const landGeoms = topo.objects.land?.geometries || domGeoms;
  if (!topo.objects.land) console.warn(`explore: ${A.topo} has no land object: the coast is drawn from the areas' outer edges`);
  const landD = shape(landGeoms.flatMap(Topo.polygons));
  const landEl = el('path', { class: 'land', d: landD[0] }, geo);
  const isLand = p => landEl.isPointInFill(new DOMPoint(...toQ(p)));
  const domG = el('g', {}, geo);
  const domD = domGeoms.map(g => shape(Topo.polygons(g)));
  const domEl = domD.map(d => { const p = el('path', { class: 'dom', d: d[0] }, domG); el('title', {}, p); return p; });
  // 大区线（带 provinceLines 的 state）：两个大区之间的弧线
  const provOwner = Topo.owners(provGeoms);
  const provLines = el('path', { class: 'prov', d: Topo.lines(arcs, [...provOwner].filter(([, g]) => g.length === 2).map(([id]) => id)) }, geo);
  const bordKept = el('path', { class: 'bord' }, geo), bordGone = el('path', { class: 'bord gone' }, geo), bordNew = el('path', { class: 'bord new' }, geo);
  const glowG = el('g', {}, geo);
  // 海岸线切成短线段，每段是约 50 km 方格内的海岸：Firefox 会对路径经过的每个栅格瓦片描一次边，
  // 整条海岸作为一条路径时，每次画地图要花约 150 ms
  const coastCells = new Map();
  for (const [id, gs] of Topo.owners(landGeoms)) {
    if (gs.length > 1) continue;   // 两个区域之间：是边界，不是海岸
    const a = arcs[id], k = `${Math.floor(a[0] / cell)},${Math.floor(a[1] / cell)}`;
    coastCells.set(k, [...coastCells.get(k) || [], id]);
  }
  const coastD = [...coastCells.values()].map(ids => [Topo.lines(arcs, ids), Topo.lines(rough, ids)]);
  const coastEl = coastD.map(d => el('path', { class: 'coast', d: d[0] }, geo));
  // 相机移动时：只用粗略形状，不画任何细线。Firefox 在视图每次变化时都会重画整张地图；
  // 用完整的 220,000 个点加线条时，一帧要 150-200 ms。相机停下后全部恢复。
  let lite = false;
  function setLite(on) {
    if (on === lite) return;
    lite = on; svg.classList.toggle('lite', on);
    const k = on ? 1 : 0;
    domEl.forEach((p, i) => p.setAttribute('d', domD[i][k]));
    coastEl.forEach((p, i) => p.setAttribute('d', coastD[i][k]));
    landEl.setAttribute('d', landD[k]);
  }
  // 纸纹：烘焙进一张小瓦片，再正片叠底到整张地图上
  const tile = document.createElement('canvas'); tile.width = tile.height = 160;
  const tc = tile.getContext('2d'), grain = tc.createImageData(160, 160);
  for (let i = 0; i < grain.data.length; i += 4) { const v = 205 + Math.random() * 50; grain.data[i] = v; grain.data[i + 1] = v * .98; grain.data[i + 2] = v * .94; grain.data[i + 3] = 255; }
  tc.putImageData(grain, 0, 0);
  $('#paper').style.backgroundImage = `url(${tile.toDataURL()})`;
  const defs = el('defs', {}, svg);
  const trails = el('g', { id: 'trails' }, svg);
  for (const w of WHO) {   // 足迹尽头的箭头，用行走者的颜色
    const m = el('marker', { id: `arrow-${w}`, viewBox: '0 0 10 10', refX: 5, refY: 5, markerWidth: 3, markerHeight: 3, orient: 'auto' }, defs);
    el('path', { d: 'M0,1L10,5L0,9z', fill: PEOPLE[w].color }, m);
  }
  const spotsG = el('g', { id: 'spots' }, svg);   // 带卡片的地点（PLACE_CARDS），按屏幕尺寸绘制
  const labelsG = el('g', { id: 'labels' }, svg), pinsG = el('g', { id: 'pins' }, svg), figsG = el('g', { id: 'figs' }, svg);

  /* ---------- 地图 state：区域的分组，随故事重新上色、重新画线 ---------- */
  // 颜色来自 states.js：PALETTES 按名字（state 指定一个；第一个是默认）供没有自己颜色的 group 使用，
  // KIND_COLOR 供所有区域共享同一个 `kind` 属性的 group 使用
  const PAL = typeof PALETTES !== 'undefined' ? PALETTES : { default: ['#d3a88f', '#a2b7b2', '#cdc597', '#b9aabb', '#a9bb98', '#97aac0', '#d8b682', '#cba0a0', '#bbbfa6', '#a3bec8'] };
  const KINDS = typeof KIND_COLOR !== 'undefined' ? KIND_COLOR : {};
  for (const s of STATES) if (s.palette && !PAL[s.palette]) console.error(`states.js: state ${s.id}: no palette '${s.palette}' in PALETTES`);
  const built = {};   // state id -> { of: 每个区域的 group, groups, borders: 不同 group 之间的弧线 }
  function buildState(s) {
    const byKey = new Map(), groups = [], of = [];
    domains.forEach((d, i) => {
      const g = s.group(d);
      let G = byKey.get(g.key);
      if (!G) { G = { key: g.key, name: g.name, color: g.color, kind: g.kind, kinds: new Set(), nbr: new Set() }; byKey.set(g.key, G); groups.push(G); }
      G.kinds.add(d.kind); of[i] = G;
    });
    nbr.forEach((set, i) => { for (const j of set) if (of[j] !== of[i]) of[i].nbr.add(of[j]); });
    // 没有颜色的 group 从调色板取色，连接最多的先取，各自避开邻居已经用掉的颜色
    const pal = PAL[s.palette] || Object.values(PAL)[0], used = new Map(pal.map(c => [c, 0]));
    // 所有区域同属一种 kind 且有 KIND_COLOR 的 group 保留该颜色；混合 kind 的 group 用调色板
    for (const g of groups) { g.kind ||= g.kinds.size === 1 ? [...g.kinds][0] : null; if (!g.color && g.kind != null && KINDS[g.kind]) g.color = KINDS[g.kind]; }
    for (const g of groups.filter(g => !g.color).sort((a, b) => b.nbr.size - a.nbr.size)) {
      const near = new Set([...g.nbr].map(n => n.color));
      g.color = pal.filter(c => !near.has(c)).sort((a, b) => used.get(a) - used.get(b))[0] || pal[groups.indexOf(g) % pal.length];
      used.set(g.color, (used.get(g.color) || 0) + 1);
    }
    const borders = new Set();
    for (const [id, gs] of owner) if (gs.length === 2 && of[gs[0]] !== of[gs[1]]) borders.add(id);
    return { of, groups, borders };
  }
  let stateId = null, shownBorders = null, settleTimer = 0;
  // 切换到稳定的边界集合：只留持续存在的线，不残留淡出中的线
  function commitBorders() {
    if (settleTimer) { clearTimeout(settleTimer); timers.delete(settleTimer); settleTimer = 0; }
    if (!shownBorders) return;
    bordKept.setAttribute('d', Topo.lines(arcs, shownBorders)); bordGone.setAttribute('d', ''); bordNew.setAttribute('d', '');
  }
  // 切到一个 state：填充色淡变为新 group 的颜色；合并部分之间的线淡出，新线淡入
  function setState(id, animate) {
    const s = STATES.find(x => x.id === id);
    if (!s || id === stateId) return;
    built[id] ||= buildState(s);
    const b = built[id];
    commitBorders();
    domEl.forEach((p, i) => {
      p.style.transition = animate && !reduced ? '' : 'none';
      p.style.fill = p.style.stroke = b.of[i].color;
      p.firstChild.textContent = `${b.of[i].name}`;
    });
    if (animate && shownBorders && !reduced) {
      const keep = [...b.borders].filter(a => shownBorders.has(a)), gone = [...shownBorders].filter(a => !b.borders.has(a)), add = [...b.borders].filter(a => !shownBorders.has(a));
      bordKept.setAttribute('d', Topo.lines(arcs, keep)); bordGone.setAttribute('d', Topo.lines(arcs, gone)); bordNew.setAttribute('d', Topo.lines(arcs, add));
      // 消失（或出现）的线在任何缩放下都用朱红画出，然后淡去；其余的线保持墨色
      bordGone.style.transition = bordNew.style.transition = 'none'; bordGone.style.opacity = 1; bordNew.style.opacity = 0;
      for (const p of [bordGone, bordNew]) { p.style.display = ''; p.style.strokeOpacity = 1; p.style.strokeWidth = '1px'; }
      void bordNew.getBoundingClientRect();
      bordGone.style.transition = bordNew.style.transition = ''; bordGone.style.opacity = 0; bordNew.style.opacity = 1;
      shownBorders = b.borders; settleTimer = later(commitBorders, 2800);
    } else { shownBorders = b.borders; commitBorders(); }
    provLines.classList.toggle('off', !s.provinceLines);
    // 大区域很少的 state 在任何缩放下都保留线条（s.lines，0 到 1，可手工设置）
    stateId = id; lineFloor = s.lines ?? (b.groups.length <= 120 ? .55 : 0); lineStyle();
    const cap = $('#mapstate');
    if (!cap) return;
    cap.textContent = s.label;
    if (s.note) { const n = document.createElement('span'); n.className = 'note'; n.textContent = s.note; cap.append(n); }
  }

  /* 为事件点亮一个大区（地图文件里的对象，ATLAS.regions，由 ATLAS.regionKey 命名）：填充它的外轮廓，
     盖在区域颜色之上 */
  const provEl = {};
  function glow(name, on) {
    if (!provEl[name]) {
      const g = provGeoms.find(g => g.properties?.[A.regionKey] === name);
      if (!g) { console.error(`events.js: no region '${name}' in ${A.topo} (object ${A.regions}, by ${A.regionKey})`); return null; }
      provEl[name] = { g, p: el('path', { class: 'glow', d: Topo.rings(arcs, Topo.polygons(g)) }, glowG), c: Topo.centre(arcs, g) };
    }
    provEl[name].p.classList.toggle('on', on);
    return provEl[name];
  }

  /* ---------- 人物：每人一个 sprite、一个名牌，以及键盘焦点环 ---------- */
  const F = {}, leadG = el('g', {}, figsG);
  for (const w of WHO) {
    const who = PEOPLE[w];
    const lead = el('g', { class: 'lead' }, leadG);   // 从地点连到人物所站位置的细线
    el('line', { x1: 0, y1: 0, x2: 0, y2: 0, stroke: who.color }, lead); el('circle', { r: 2.6, fill: who.color }, lead);
    const g = el('g', { class: 'fig idle', tabindex: 0, role: 'button' }, figsG);
    const inner = el('g', {}, g);   // 身体，随相机缩放；名牌不缩放
    const bob = el('g', { class: 'bob' }, inner), sway = el('g', { class: 'sway' }, bob), flip = el('g', {}, sway);
    const sp = figureSprite(w), art = el('g', {}, flip);
    art.innerHTML = sp.markup;
    const ring = el('rect', { class: 'ring', rx: 6 }, inner);
    const tag = el('g', { class: 'tag' }, g), tr = el('rect', { rx: 3 }, tag), tt = el('text', {}, tag);
    tt.textContent = who.short;
    g.addEventListener('click', e => { e.stopPropagation(); openPerson(w); });
    g.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openPerson(w); } });
    F[w] = { g, inner, lead, bob, flip, art, sp, ring, tag, tr, tt, pos: P[START[w]].p.slice(), off: [0, 0], tagShift: [0, 0], box: null };
    const b = document.createElement('button');
    b.textContent = who.short; b.style.setProperty('--c', who.color);
    b.addEventListener('click', () => openPerson(w, b));
    $('#people').appendChild(b);
  }

  /* ---------- 带卡片的地点：一个可点击的圆点；它的卡片与片段（'place-<key>'）讲述那里发生的事 ---------- */
  // PLACE_CARDS[key]: { text, title?, from?, to?（它显示的年份区间）, pic? }
  const spots = Object.entries(CARDS).filter(([k]) => P[k]).map(([key, c]) => {
    const g = el('g', { class: 'spot off', 'data-key': key, tabindex: 0, role: 'button', 'aria-label': `${c.title || P[key].name}: ${SAY.openPlace}` }, spotsG);
    el('circle', { class: 'halo', r: 13 }, g); el('circle', { class: 'dot', r: 6 }, g);
    g.addEventListener('click', e => { e.stopPropagation(); openPlace(key); });
    g.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openPlace(key); } });
    return { key, c, g, at: P[key].p };
  });
  const spotOn = (c, y) => (c.from ?? -Infinity) <= y && y <= (c.to ?? Infinity);

  /* ---------- 视图：屏幕显示地图的哪一部分 ---------- */
  let view = [0, 0, 1, 1], home = view;   // [x, y, 宽, 高]，单位千米
  const W = () => svg.clientWidth, H = () => svg.clientHeight;
  const Kpx = () => view[2] / W();   // 每个屏幕像素对应多少千米
  let FHN = 65, FHX = 110, FH = FHN;   // 人物的屏幕高度：全图视图为 FHN，随放大增长到 FHX
  const narrow = () => W() <= 700 && H() > 520;   // 竖放的手机：卡片放在地图下方
  function setView(v) {
    view = v; svg.setAttribute('viewBox', v.join(' '));
    FH = Math.min(FHX, FHN * Math.sqrt(home[2] / v[2]));
    lineStyle(); rescale();
  }
  // group 之间的线随放大出现：全图视图没有，靠近时完整。大区域很少的 state 在任何缩放下
  // 都保留轮廓（lineFloor）。
  let lineFloor = 0;
  function lineStyle() {
    const t = Math.max(lineFloor, clamp((home[2] / view[2] - 1.3) / 2, 0, 1));
    bordKept.style.display = t < .02 ? 'none' : ''; bordKept.style.strokeOpacity = (.62 * t).toFixed(2); bordKept.style.strokeWidth = (.45 + .4 * t).toFixed(2) + 'px';
  }

  /* 地图在屏幕上的可用框：相机可以在不压住控件或卡片的地方取景 */
  const rectOf = s => $(s).getBoundingClientRect();
  let sheetH = 0;   // 下一个事件将要显示的底部面板高度，px（由 sheetFor 量出）
  function freeRect(side) {
    const w = W(), h = H();
    let top = rectOf('#yearbar').bottom + 4, bottom = h - 8, left = 0, right = w;
    if (narrow()) {   // 年份牌之下，人物（及其上方的重播按钮）或卡片面板之上
      top = rectOf('#top').bottom + 8;
      bottom = side === 'bottom' ? h - sheetH - 14 : rectOf('#people').top - 58;
    } else { bottom = h - 56; if (!side) top = rectOf('#top').bottom + 16; }   // 全图取景避开提示文字
    if (side === 'bottom' && !narrow()) bottom = h * .5 - 10;
    if (side === 'left') left = Math.min(460, w * .4) + 40;
    if (side === 'right') right = w - Math.min(460, w * .4) - 40;
    return [left, top, right, bottom];
  }
  // 让这些点（千米）位于可用框中央的视图，在点允许的范围内尽量近
  function viewFor(pts, side, kmWide) {
    const [l, t, r, b] = freeRect(side), fw = r - l, fh = b - t, xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const s = Math.min(fw / Math.max(x1 - x0, 1) / 1.1, fh / Math.max(y1 - y0, 1) / 1.1, fw / kmWide);   // px per km
    const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    return [cx - (l + fw / 2) / s, cy - (t + fh / 2) / s, W() / s, H() / s];
  }
  // 全图取景：ATLAS.frame，即必须容纳的 [lon, lat] 点；否则用图上的每个地点
  const FRAME = (A.frame || Object.values(PLACES).filter(p => !p[4]).map(p => [p[1], p[2]])).map(([lo, la]) => xy(lo, la));
  function fit() {
    const w = W(), h = H();
    [FHN, FHX] = narrow() ? [40, 64] : h < 520 ? [34, 52] : [50, 84];
    home = viewFor(FRAME, null, 0);
    placeOff();
    if (!film && !walking && !zoomed) setView(home); else setView(view);
    for (const wh of WHO) sizeFigure(wh);
    standIn(); layout();
  }
  let zoomed = false;   // 相机处于特写
  // 图外的地点（PLACES 条目第五项为 true：海外人物的 'America'）是海上的一个标记。如果全图取景能显示它的
  // 真实位置，并且四周留得下名字与人物，它就放在那里；否则移到画框内最近的、能满足这些条件的位置。
  function placeOff() {
    for (const a of Object.values(P).filter(p => p.off)) {
      const [l, t, r, b] = freeRect(null), k = home[2] / W(), mx = 70, my = 90;
      // 宽屏上人物卡片在右下角：让标记留在它能盖到的高度之上
      const px = clamp((a.p0[0] - home[0]) / k, l + mx, r - mx), py = clamp((a.p0[1] - home[1]) / k, t + my, narrow() ? b - 30 : Math.min(b - 30, H() * .6));
      a.p[0] = home[0] + px * k; a.p[1] = home[1] + py * k;
    }
  }

  /* 相机：把视图缓动到另一个；wake() 会直接跳到终点 */
  let camRun = 0;
  function cam(to, ms) {
    const from = view.slice(), id = ++camRun, ep = epoch;
    zoomed = to !== home;
    svg.classList.add('cam'); setLite(true);
    const end = () => { if (id === camRun) { setView(to); svg.classList.remove('cam'); if (!walking) setLite(false); layout(); } };
    if (reduced || film?.skip || !ms) { end(); return Promise.resolve(); }
    return new Promise(r => {
      const t0 = performance.now(), ms2 = ms / SPEED;
      const done = () => { waits.delete(done); end(); r(); };
      waits.add(done);
      (function tick(now) {
        if (!waits.has(done) || ep !== epoch) return;
        const q = Math.min(1, (now - t0) / ms2), e = q < .5 ? 4 * q * q * q : 1 - (-2 * q + 2) ** 3 / 2;
        // 缩放按对数变化，长距离移动也更均匀；中心线性滑动
        const w = Math.exp(Math.log(from[2]) + (Math.log(to[2]) - Math.log(from[2])) * e), h = w * H() / W();
        const cx = (from[0] + from[2] / 2) + ((to[0] + to[2] / 2) - (from[0] + from[2] / 2)) * e, cy = (from[1] + from[3] / 2) + ((to[1] + to[3] / 2) - (from[1] + from[3] / 2)) * e;
        setView([cx - w / 2, cy - h / 2, w, h]);
        if (q < 1) raf(tick); else done();
      })(t0);
    });
  }

  /* ---------- 摆放按屏幕尺寸绘制的东西：人物、图钉、标签 ---------- */
  function sizeFigure(w) {
    const f = F[w], s = FHX / 252;   // 按最大尺寸绘制；相机再把 group 缩小
    f.art.setAttribute('transform', `scale(${s}) translate(-60,${-f.sp.feet})`);
    f.hw = f.sp.width * s / 2 + 2;   // 身体宽度的一半，px
    f.ring.setAttribute('x', -f.hw - 4); f.ring.setAttribute('y', -FHX - 24); f.ring.setAttribute('width', 2 * f.hw + 8); f.ring.setAttribute('height', FHX + 28);
    f.tw = f.tt.getComputedTextLength() + 12;
    f.tr.setAttribute('x', -f.tw / 2); f.tr.setAttribute('y', 0); f.tr.setAttribute('width', f.tw); f.tr.setAttribute('height', 15);
    f.tt.setAttribute('x', 0); f.tt.setAttribute('y', 11.5);
  }
  const labels = [];   // { g, t, at: [x, y] 千米, w, h px, box: 摆放后的世界框 }
  function makeLabel(cls, text, at, parent) {
    const g = el('g', { class: `lab ${cls}` }, parent || labelsG), t = el('text', {}, g);
    t.textContent = text;
    const L = { g, t, at, box: null, cls: cls.split(' ')[0] };
    measure(L); labels.push(L);
    return L;
  }
  // 名字的尺寸，以及文字相对它 x、y 的位置
  function measure(L) {
    const x = +L.t.getAttribute('x') || 0, y = +L.t.getAttribute('y') || 0, bb = L.t.getBBox();
    Object.assign(L, { w: bb.width + 2, h: bb.height, bx: bb.x - x, by: bb.y - y });
  }
  function dropLabel(L) { L.g.remove(); labels.splice(labels.indexOf(L), 1); }
  function rescale() {
    const k = Kpx();
    for (const w of WHO) setFig(w, k);
    trails.style.setProperty('--k', k.toFixed(4));
    for (const p of spots) p.g.setAttribute('transform', `translate(${p.at[0].toFixed(2)},${p.at[1].toFixed(2)}) scale(${k.toFixed(4)})`);
    for (const p of pinList) p.g.setAttribute('transform', `translate(${p.at[0].toFixed(2)},${p.at[1].toFixed(2)}) scale(${k.toFixed(4)})`);
    for (const L of labels) L.g.setAttribute('transform', `translate(${L.at[0].toFixed(2)},${L.at[1].toFixed(2)}) scale(${k.toFixed(4)})`);
  }
  // 人物位于地点加上散开偏移后的位置，按相机缩放；引导线把它连到地点
  function setFig(w, k = Kpx()) {
    const f = F[w], x = f.pos[0] + f.off[0], y = f.pos[1] + f.off[1], ks = k.toFixed(4);
    f.g.setAttribute('transform', `translate(${x.toFixed(2)},${y.toFixed(2)}) scale(${ks})`);
    f.inner.setAttribute('transform', `scale(${(FH / FHX).toFixed(4)})`);
    f.tag.setAttribute('transform', `translate(${f.tagShift[0]},${(f.tagShift[1] - FH - 24).toFixed(1)})`);
    f.lead.setAttribute('transform', `translate(${f.pos[0].toFixed(2)},${f.pos[1].toFixed(2)}) scale(${ks})`);
    const l = f.lead.firstChild; l.setAttribute('x2', (f.off[0] / k).toFixed(1)); l.setAttribute('y2', (f.off[1] / k).toFixed(1));
  }
  function place(w, bobY = 0, tilt = 0) {
    const f = F[w];
    setFig(w);
    f.bob.setAttribute('transform', `translate(0,${bobY.toFixed(2)}) rotate(${tilt.toFixed(2)})`);
    f.g.setAttribute('aria-label', `${PEOPLE[w].name}, ${year}, ${P[where[year][w]].name}: ${SAY.open}`);
  }
  const face = (w, dx) => { if (Math.abs(dx) > .001) F[w].flip.setAttribute('transform', dx < 0 ? 'scale(-1,1)' : ''); };

  /* ---------- 行走 ---------- */
  const len = (a, b) => Math.hypot(b[0] - a[0], b[1] - a[1]);
  // 第 y 年走过的点，从 w 在第 y-1 年末所站的位置开始
  // （已消失的人物不走；同一地点的重复停留，如江户与东京，只算一次）
  function routeOf(y, w) {
    if (isGone(y, w)) return [P[where[y - 1][w]].p];
    const keys = [where[y - 1][w], ...YEARS[y][w].route].filter((k, i, a) => i === 0 || k !== a[i - 1]);
    return keys.map(k => P[k].p).filter((p, i, a) => i === 0 || len(p, a[i - 1]) > .5);
  }
  // 折线上距起点 d 千米处的点，以及它的前进方向
  function at(pts, d) {
    for (let i = 1; i < pts.length; i++) {
      const L = len(pts[i - 1], pts[i]);
      if (d <= L || i === pts.length - 1) { const q = L ? Math.min(1, d / L) : 1; return [[pts[i - 1][0] + (pts[i][0] - pts[i - 1][0]) * q, pts[i - 1][1] + (pts[i][1] - pts[i - 1][1]) * q], pts[i][0] - pts[i - 1][0]]; }
      d -= L;
    }
    return [pts[0].slice(), 0];
  }
  const total = pts => pts.slice(1).reduce((s, p, i) => s + len(pts[i], p), 0);
  const partial = (pts, d) => { const o = [pts[0]]; for (let i = 1; i < pts.length; i++) { const L = len(pts[i - 1], pts[i]); if (d >= L) { o.push(pts[i]); d -= L; } else { o.push(at([pts[i - 1], pts[i]], d)[0]); break; } } return o; };
  const dpath = pts => 'M' + pts.map(p => p[0].toFixed(1) + ',' + p[1].toFixed(1)).join('L');

  /* 同一城镇的人向海上散开：每组站在离岸处，避开陆地，并用一条细引导线连到地点。
     返回每个人物相对其地点的偏移（千米）。 */
  const DIRS = [0, 180, 45, 135, -45, -135, 90, -90, 22, 158, -22, -158, 68, 112, -68, -112].map(a => a * Math.PI / 180);
  function fanOffsets(y) {
    const k = home[2] / W(), r = FHN * k * 1.5, gap = FHN * k * .7, groups = [], out = {}, [fl, ft, fr, fb] = freeRect(null);
    for (const w of WHO) out[w] = [0, 0];
    for (const w of WHO.filter(w => !isGone(y, w))) {   // 已消失的人物不占位置
      const p = P[where[y][w]].p, g = groups.find(g => g.some(v => len(P[where[y][v]].p, p) < FHN * k * 2));
      if (g) g.push(w); else groups.push([w]);
    }
    for (const ws of groups) {
      ws.sort((a, b) => WHO.indexOf(a) - WHO.indexOf(b));
      const c = [0, 1].map(i => ws.reduce((s, w) => s + P[where[y][w]].p[i], 0) / ws.length);
      let best = null;
      for (const a of DIRS) {
        const pos = ws.map((w, i) => { const t = (i - (ws.length - 1) / 2) * gap; return [c[0] + Math.cos(a) * r - Math.sin(a) * t, c[1] + Math.sin(a) * r + Math.cos(a) * t]; });
        // 脚、腰、头三点都落在海上时才算一分
        // 会站到屏幕外或年份牌下的人物，会对这个方向扣分
        const score = pos.reduce((s, p) => {
          const px = (p[0] - home[0]) / k, py = (p[1] - home[1]) / k, hw = FHN * .45;
          return s + [0, .5, 1].filter(h => !isLand([p[0], p[1] - h * FHN * k])).length - (px - hw < fl || px + hw > fr || py - FHN - 22 < ft || py + 4 > H() - 8 ? 6 : 0);
        }, 0);
        if (!best || score > best.score) best = { score, pos };
      }
      ws.forEach((w, i) => { const p = P[where[y][w]].p; out[w] = [best.pos[i][0] - p[0], best.pos[i][1] - p[1]]; });
    }
    return out;
  }
  // 让每个人站在第 y 年末留下的位置，不播放行走
  let standing = FIRST - 1;
  function standAt(y) {
    standing = y;
    const off = fanOffsets(y);
    for (const w of WHO) {
      const f = F[w], out = isGone(y, w);
      f.pos = P[where[y][w]].p.slice(); f.off = off[w]; f.gone = out;
      f.g.classList.toggle('gone', out); f.lead.classList.toggle('gone', out);
      place(w);
    }
  }
  const standIn = () => { if (!walking) standAt(standing); };

  function drawTrails(y, old) {
    trails.replaceChildren();
    for (const w of WHO) {
      const pts = routeOf(y, w);
      if (pts.length < 2) continue;
      const g = el('g', { class: 'route' + (old ? ' old' : ''), 'data-w': w }, trails), d = old ? dpath(pts) : 'M0,0';
      el('path', { class: 'case', d }, g);   // 虚线下的纸色边，让线越过边界时仍清楚
      el('path', { class: 'trail', d, stroke: PEOPLE[w].color, 'marker-end': `url(#arrow-${w})` }, g);
    }
  }
  const setTrail = (g, pts) => { if (g) for (const p of g.children) p.setAttribute('d', dpath(pts)); };
  const fullTrails = (y, old) => { drawTrails(y, old); for (const g of trails.children) setTrail(g, routeOf(y, g.dataset.w)); };

  /* 让众人沿路线行走。items: [{ w, pts, off0, off1 }] 同时出发；follow：相机跟随第一个人。
     每一段都缓入缓出，每个停留点稍作休息。所有人到达（或 wake()）时 resolve。 */
  let walking = false;
  const legTime = l => clamp(l * 4, 700, 2200);
  const REST = 250;
  function walkFigs(items, follow) {
    const ep = epoch;
    walking = true;
    const rows = items.map(it => {
      const legs = it.pts.slice(1).map((q, i) => len(it.pts[i], q)), durs = legs.map(legTime), L = legs.reduce((a, b) => a + b, 0);
      const T = durs.reduce((a, b) => a + b, 0) + REST * Math.max(0, legs.length - 1);
      return { ...it, legs, durs, L, T, trail: trails.querySelector(`[data-w="${it.w}"]`) };
    });
    for (const r of rows) F[r.w].g.classList.remove('idle');
    if (follow) setLite(true);
    return new Promise(res => {
      let t0 = 0, vw = null, last = 0;
      const end = () => {
        waits.delete(end); walking = false; setLite(false);
        for (const r of rows) {
          const f = F[r.w]; f.pos = r.pts.at(-1).slice(); f.off = r.off1; place(r.w); f.g.classList.add('idle'); setTrail(r.trail, r.fwd ? r.pts : r.out);
        }
        res();
      };
      waits.add(end);
      const go = () => {
        if (!waits.has(end) || ep !== epoch) return;
        if (reduced) return end();
        t0 = last = performance.now(); raf(tick);
      };
      if (follow) cam(followView(rows[0]), 700).then(go); else go();
      function tick(now) {
        if (!waits.has(end) || ep !== epoch) return;
        const dt = now - last; last = now;
        let busy = false;
        for (const r of rows) {
          // 此刻走到了路线的哪里：每一段都缓动，段与段之间有休息
          const elapsed = (now - t0) * SPEED;
          let t = elapsed, d = 0, moving = false;
          for (let i = 0; i < r.legs.length; i++) {
            if (t < r.durs[i]) { const q = t / r.durs[i]; d += r.legs[i] * (q < .5 ? 2 * q * q : 1 - (-2 * q + 2) ** 2 / 2); moving = true; break; }
            t -= r.durs[i]; d += r.legs[i];
            if (i + 1 < r.legs.length) { if (t < REST) break; t -= REST; }
          }
          const e = Math.min(1, elapsed / r.T), f = F[r.w], [p, dx] = at(r.pts, d), ph = d / (Kpx() * FH * .22);
          f.pos = p; f.off = r.off0.map((o, i) => o + (r.off1[i] - o) * e);
          face(r.w, dx);
          place(r.w, moving ? -Math.abs(Math.sin(ph)) * FH * .035 : 0, moving ? Math.sin(ph) * 1.5 : 0);
          setTrail(r.trail, r.fwd ? partial(r.pts, d) : partial(r.out, r.L - d));
          if (elapsed < r.T + 250) busy = true;
        }
        if (follow) {   // 相机缓动跟随第一个行走者；中心保持在可用框内
          const f = F[rows[0].w], target = followView({ w: rows[0].w, mid: [f.pos[0] + f.off[0], f.pos[1] + f.off[1] - Kpx() * FH * .5] });
          const a = 1 - Math.exp(-dt / 140);
          vw = view.map((v, k) => v + (target[k] - v) * a);
          setView(vw);
        }
        if (busy) raf(tick); else end();
      }
    });
  }
  // 跟随镜头：宽到能看见行走者要去哪里，行走者位于可用框中央
  function followView(r) {
    const f = F[r.w], mid = r.mid || [f.pos[0] + f.off[0], f.pos[1] + f.off[1] - Kpx() * FH * .5];
    return viewFor([mid], null, narrow() ? 380 : 900);
  }

  /* ---------- 标签：一趟布局摆好场景需要的每个名字，彼此不重叠，也不压住上层内容 ---------- */
  let onPlaces = new Set();   // 今年被点名的路线停留点
  const overlap = (a, b) => Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) * Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
  const overlaps = (b, list) => list.reduce((s, o) => s + overlap(b, o), 0);
  const SIDES = {   // 名字的框相对其点，单位 px：由 (w, h) 得到 [左边缘 x, 上边缘 y]
    r: (w, h) => [8, -h / 2], l: (w, h) => [-8 - w, -h / 2], t: (w, h) => [-w / 2, -h - 7], b: (w, h) => [-w / 2, 8],
    tr: (w, h) => [6, -h - 5], tl: (w, h) => [-6 - w, -h - 5], br: (w, h) => [6, 7], bl: (w, h) => [-6 - w, 7],
    t2: (w, h) => [-w / 2, -2 * h - 9], b2: (w, h) => [-w / 2, h + 9], c: (w, h) => [-w / 2, -h / 2],
    cu: (w, h) => [-w / 2, -h * 1.7], cd: (w, h) => [-w / 2, h * .7],
    r2: (w, h) => [26, -h / 2], l2: (w, h) => [-26 - w, -h / 2], r3: (w, h) => [26, 4], l3: (w, h) => [-26 - w, 4],
  };
  // 页面盖在地图上的控件，单位千米，好让名字避开它们
  function screenBoxes() {
    const k = Kpx(), sr = svg.getBoundingClientRect(), out = [];
    for (const s of ['#yearbar', '#mapstate', '#north', '#brand', '#corner', '#people', '#event:not([hidden])', '#person:not([hidden])', '#place:not([hidden])', '#credits:not([hidden])', '#intro:not([hidden])',
      '#filmbar:not([hidden])', '#move:not([hidden])', '#replay:not([hidden])', '#hint']) {
      const e = $(s);
      if (!e || getComputedStyle(e).opacity === '0' || getComputedStyle(e).visibility === 'hidden') continue;
      const r = e.getBoundingClientRect();
      if (!r.width) continue;
      out.push([view[0] + (r.left - sr.left - 4) * k, view[1] + (r.top - sr.top - 4) * k, view[0] + (r.right - sr.left + 4) * k, view[1] + (r.bottom - sr.top + 4) * k]);
    }
    return out;
  }
  function layout() {
    const k = Kpx(), v = view, ui = screenBoxes(), solid = ui.slice();
    const out = b => b[0] < v[0] || b[1] < v[1] || b[2] > v[0] + v[2] || b[3] > v[1] + v[3];   // 在屏幕外
    const showFigs = !document.body.classList.contains('film'), live = showFigs ? WHO.filter(w => !F[w].gone) : [];   // 已消失的人物没有框、名牌或地名
    const fx = w => F[w].pos[0] + F[w].off[0], fy = w => F[w].pos[1] + F[w].off[1], hw = f => f.hw * FH / FHX;
    for (const w of live) { const f = F[w], x = fx(w), y = fy(w); f.box = [x - hw(f) * k, y - FH * k, x + hw(f) * k, y + 3 * k]; solid.push(f.box); }
    // 圆点：人物站在上面，图钉标记事件
    const dots = {};
    for (const key of onPlaces) { const [x, y] = P[key].p; dots[key] = [x - 4 * k, y - 4 * k, x + 4 * k, y + 4 * k]; }
    for (const p of pinList) { const [x, y] = p.at; solid.push([x - 8 * k, y - 8 * k, x + 8 * k, y + 8 * k]); }
    if (showFigs) for (const p of spots) if (spotOn(p.c, year)) { const [x, y] = p.at; solid.push([x - 8 * k, y - 8 * k, x + 8 * k, y + 8 * k]); }
    const tags = [];
    for (const w of live) {   // 名牌：头顶、旁边、更高处或脚下，找没有人物、名牌或面板的位置
      const f = F[w], x = fx(w), y = fy(w), top0 = -FH - 24, sh = f.tw * .6 + 4;
      const others = solid.filter(b => b !== f.box).concat(tags);
      const opts = [[0, top0], [-sh, top0], [sh, top0], [0, top0 - 17], [-sh, top0 - 17], [sh, top0 - 17], [0, top0 - 34], [-sh, top0 - 34], [sh, top0 - 34], [-2 * sh, top0], [2 * sh, top0], [0, top0 - 51], [0, top0 + 14], [-sh, top0 + 14], [sh, top0 + 14], [0, 8], [-sh, 8], [sh, 8]];
      let best = null;
      for (const [dx, top] of opts) {
        const b = [x + (dx - f.tw / 2) * k, y + top * k, x + (dx + f.tw / 2) * k, y + (top + 15) * k], cost = overlaps(b, others) + (out(b) || overlaps(b, ui) ? 1e9 : 0);
        if (!best || cost < best.cost) best = { cost, dx, top, b };
        if (!cost) break;
      }
      f.tagShift = [best.dx, best.top - top0];
      f.tag.classList.toggle('off', best.cost > 0);   // 面板、人物与其他名牌周围没有空位：不放名牌（颜色与图例会指明他们）
      tags.push(best.b);
    }
    // 名字按重要程度排序：事件地点、点亮的大区、有人站立的地点，最后是只路过的地点
    const stand = new Set(live.map(w => where[standing][w]));
    const order = [...labels.filter(L => L.cls === 'pinname'), ...labels.filter(L => L.cls === 'region'),
      ...labels.filter(L => L.cls === 'city' && stand.has(L.key)), ...labels.filter(L => L.cls === 'city' && !stand.has(L.key))];
    const placed = [];
    for (const L of order) {
      const must = L.cls === 'pinname';   // 事件名字总要显示；其余可以让位
      if (L.cls === 'city' && (!showFigs || !onPlaces.has(L.key))) { L.g.classList.add('drop'); L.box = null; continue; }
      const sides = L.cls === 'city' ? [L.side, 'r', 'l', 'b', 't', 'br', 'bl', 'tr', 'tl', 'r2', 'l2']
        : L.cls === 'region' ? ['c', 'cu', 'cd', 't', 'b'] : ['t', 'tr', 'tl', 't2', 'b', 'r', 'l'];
      const obstacles = solid.concat(tags, placed, Object.entries(dots).filter(([key]) => key !== L.key).map(([, b]) => b));
      let best = null;
      for (const s of sides) {
        const [ox, oy] = SIDES[s](L.w, L.h), b = [L.at[0] + ox * k, L.at[1] + oy * k, L.at[0] + (ox + L.w) * k, L.at[1] + (oy + L.h) * k];
        const cost = overlaps(b, obstacles) + (out(b) || overlaps(b, ui) ? 1e9 : 0);
        if (!best || cost < best.cost) best = { cost, ox, oy, b };
        if (!cost) break;
      }
      const drop = best.cost >= 1e9 || (best.cost > 0 && !must);   // 绝不压在面板下；必须显示的名字只给其他名字让位
      L.g.classList.toggle('drop', drop);
      L.t.setAttribute('x', best.ox - L.bx); L.t.setAttribute('y', best.oy - L.by);
      L.box = drop ? null : best.b;
      if (!drop) placed.push(best.b);
      if (must && best.cost > 0) console.info(`labels: no clear room for ${L.t.textContent}`);
    }
    rescale();
  }

  // 当前年份的路线停留点（地图上的城市名）
  for (const p of Object.values(P)) { const L = makeLabel('city drop', p.name, p.p); L.key = p.key; L.side = p.side; }
  function showYear(y) {
    year = y;
    $('#year').textContent = y;
    $('#prev').disabled = y <= FIRST; $('#next').disabled = y >= LAST;
    $('#replay span').textContent = y;
    // RENAMED: { edo: [1869, 'tokyo'] }：同一个地点，从那一年起改用另一个名字
    const on = new Set(), nm = k => (RENAME[k] && y >= RENAME[k][0] ? RENAME[k][1] : k);
    WHO.forEach((w, i) => {
      const out = isGone(y, w);
      const chip = $('#people').children[i];   // 图例小条保留并可打开卡片，画成空心：人物不在图上
      chip?.classList.toggle('gone', out); if (chip) chip.title = out ? SAY.gone(PEOPLE[w].short) : '';
      if (out) return;
      on.add(nm(where[y - 1][w])); for (const k of YEARS[y][w].route) on.add(nm(k)); on.add(nm(where[y][w]));
    });
    for (const p of spots) { const shown = spotOn(p.c, y); p.g.classList.toggle('off', !shown); if (shown) on.add(nm(p.key)); }
    onPlaces = on;
    document.dispatchEvent(new CustomEvent('year', { detail: y }));   // 音乐在监听：它的音轨取决于年份
  }

  /* ---------- 卡片 ---------- */
  const evCard = $('#event'), voice = $('#voice');
  let opener = null;
  const dialogs = () => [...document.querySelectorAll('#person, #place, #credits')];
  const openDialog = () => dialogs().find(c => !c.hidden);
  let peeked = false;   // 相机已让开，避免人物面版盖住人物
  function closeCards(restore = true) {
    if (!film) stopVoice();   // 人物的片段随卡片一起结束
    for (const c of dialogs()) c.hidden = true;
    if (peeked) { peeked = false; if (restore) cam(home, 400); }
    document.body.classList.remove('card-open', 'credits-open');
    if (opener && document.contains(opener)) opener.focus?.();
    opener = null;
    layout();
  }
  function openCard(card, from) {
    for (const c of dialogs()) if (c !== card) c.hidden = true;
    opener = from || document.activeElement; card.hidden = false; card.tabIndex = -1; card.focus();
    document.body.classList.add('card-open');
    document.body.classList.toggle('credits-open', card.id === 'credits');
    layout();
  }
  // 显示年份里某个人物的卡片
  function openPerson(w, from) {
    if (film || walking) return;
    const c = YEARS[year][w], card = $('#person'), who = PEOPLE[w];
    card.style.setProperty('--c', who.color);
    const portrait = card.querySelector('.head img');
    portrait.onload = () => layout();   // 肖像到达后卡片尺寸会变
    portrait.hidden = !who.img;   // PEOPLE[w].img：卡片的肖像，如果有
    if (who.img) portrait.src = who.img;
    card.querySelector('h2').textContent = who.name;
    const jp = card.querySelector('.jp');   // 第二行名字（用其自身文字写的名字），如果页面有
    if (jp) jp.textContent = who.jp || '';
    card.querySelector('.where').textContent = `${year} · ${c.place}`;
    card.querySelector('.text').textContent = c.text;
    openCard(card, from || F[w].g);
    // 手机上底部面板会盖住地图底部：如果人物站在那里，把地图上移，直到它不被面板挡住
    if (narrow() && !F[w].gone) {
      const k = Kpx(), sr = svg.getBoundingClientRect(), f = F[w], feet = (f.pos[1] + f.off[1] - view[1]) / k;
      const room = card.getBoundingClientRect().top - sr.top - 12, headRoom = feet - FH - 24 - (rectOf('#top').bottom - sr.top + 6);
      const dy = Math.min(feet - room, headRoom);
      if (dy > 1) { peeked = true; cam([view[0], view[1] + dy * k, view[2], view[3]], 450); }
    }
    speak(`${year}-${w}`, card);
  }
  // 地点的卡片：标题、年份、正文、图片（如果有）以及它的片段
  function openPlace(key, from) {
    const card = $('#place'), p = spots.find(s => s.key === key);
    if (film || walking || !card || !p) return;
    card.querySelector('h2').textContent = p.c.title || P[key].name;
    card.querySelector('.where').textContent = `${year} · ${P[key].name}`;
    card.querySelector('.text').textContent = p.c.text;
    const fig = card.querySelector('figure');
    if (fig) { fig.hidden = !p.c.pic; if (p.c.pic) { const im = fig.querySelector('img'); im.onload = () => layout(); im.src = p.c.pic; } }
    openCard(card, from || p.g);
    speak(`place-${key}`, card);
  }
  for (const c of document.querySelectorAll('.card')) {
    c.querySelector('.close')?.addEventListener('click', () => closeCards());
    c.addEventListener('click', e => e.stopPropagation());
  }
  $('#credits-open').addEventListener('click', e => { e.stopPropagation(); openCard($('#credits'), e.currentTarget); });

  /* ---------- 声音：有列出的旁白片段就播它，否则留一段阅读时间；有音轨就放音乐 ---------- */
  // 存在的片段：lib/voiced.js 的 VOICED，否则 audio/<lang>/timings.js 里的全部片段（tts.py 与 eleven.py 写出）
  const VOICED = new Set(window.VOICED || Object.keys(window.TIMINGS || {}));
  const readMs = text => clamp(1800 + text.length * 55, 2400, 12000);
  // 播放卡片的片段，卡片上有“倾听 / 暂停”按钮；没有片段的卡片不显示按钮
  const playBtns = [...document.querySelectorAll('.card .play')];
  function speak(id, card) {
    const btn = card.querySelector('.play');
    stopVoice(); btn.hidden = !VOICED.has(id);
    if (btn.hidden) return;
    voice.src = CLIP(id); voice.play().catch(() => {});
  }
  for (const b of playBtns) b.addEventListener('click', () => { if (voice.paused) { if (voice.ended) voice.currentTime = 0; voice.play().catch(() => {}); } else voice.pause(); });
  for (const ev of ['play', 'pause', 'ended', 'emptied']) voice.addEventListener(ev, () => { for (const b of playBtns) b.textContent = voice.paused ? SAY.listen : SAY.pause; });
  function stopVoice() { voice.onended = voice.onerror = null; voice.pause(); voice.removeAttribute('src'); voice.load(); }
  // 影片中卡片的旁白：片段播到结尾，或按文字阅读所需时间暂停
  function narrate(id, text) {
    if (!VOICED.has(id)) return hold(readMs(text));
    return new Promise(r => {
      if (film?.skip) return r();
      let t = 0;
      const done = () => { clearTimeout(t); timers.delete(t); waits.delete(done); voice.onended = voice.onerror = null; r(); };
      const late = () => { if (t) return; console.warn(`film: clip ${id} did not play`); t = setTimeout(done, readMs(text) / SPEED); timers.add(t); };   // 只调用一次：onerror 与被拒绝的 play() 都会调用它
      waits.add(done);
      voice.onended = done; voice.onerror = late;
      voice.src = CLIP(id);
      voice.play().catch(err => { if (err.name !== 'AbortError') late(); });
    });
  }
  // 音乐：每个时代一条音轨（window.MUSIC: [{ from: year, src }]，循环），跨入另一个时代时交叉淡化；
  // 旁白期间压低（播放片段时 duck），能用 Web Audio 就用（iPhone 会忽略 audio 元素的音量）
  const bgm = $('#bgm'), eras = (window.MUSIC || []).slice().sort((a, b) => a.from - b.from);
  const BGM = +(params.get('bgm') ?? .45), DUCK = .3, FADE = 1.2;   // ?bgm= 按耳朵调电平
  let musicOn = true, actx = null, gain = null, fading = 0, swapT = 0;
  bgm.loop = true;
  if (!eras.length) $('#music').hidden = true;   // 没有音轨（window.MUSIC）：不显示音乐按钮
  const eraFor = y => eras.filter(e => e.from <= y).pop() || eras[0];
  function level() {
    const v = fading ? 0 : BGM * (!voice.paused && !voice.ended ? DUCK : 1);
    if (gain) gain.gain.setTargetAtTime(v, actx.currentTime, fading ? FADE / 4 : .25); else bgm.volume = Math.min(1, v);
  }
  for (const ev of ['play', 'pause', 'ended']) voice.addEventListener(ev, level);
  function startMusic() {   // 在第一次点击时启动：浏览器只允许点击后播放声音
    if (!eras.length) return;
    if (!actx) {
      try { actx = new AudioContext(); gain = actx.createGain(); actx.createMediaElementSource(bgm).connect(gain).connect(actx.destination); }
      catch (err) { console.warn('music: no Web Audio, the volume steps instead', err); actx = gain = null; }
      level();
    }
    actx?.resume();
    if (!bgm.getAttribute('src')) bgm.src = eraFor(year).src;
    if (musicOn && bgm.paused) bgm.play().catch(() => {});
  }
  // 新的时代：淡出旧音轨，从头开始新音轨，再淡入
  document.addEventListener('year', e => {
    const want = eraFor(e.detail)?.src;
    if (!want || !bgm.getAttribute('src') || bgm.getAttribute('src') === want) return;
    clearTimeout(swapT); fading = 1; level();
    swapT = setTimeout(() => {
      bgm.src = eraFor(year).src; fading = 0; level();
      if (musicOn) bgm.play().catch(() => {});
    }, gain && !reduced ? FADE * 1000 : 0);
  });
  $('#music').addEventListener('click', e => {
    e.stopPropagation(); musicOn = !musicOn; e.currentTarget.setAttribute('aria-pressed', musicOn);
    if (musicOn) startMusic(); else bgm.pause();
  });

  /* ---------- 影片：新的一年在地图上播放它的事件，然后人物继续行走 ---------- */
  const pinList = [];   // { g, at, label, region }
  // 事件的图钉：落在它的地点，名字在旁边
  function pin(ev, k) {
    const [name, lon, lat] = ev.at, at = xy(lon, lat);
    const g = el('g', { class: 'pin' }, pinsG), d = el('g', { class: 'drop' }, g);
    el('circle', { class: 'pulse', r: 8 }, d); el('circle', { class: 'dot', r: 6.5 }, d);
    const p = { g, at, label: makeLabel('pinname', name, at) };
    pinList.push(p);
    return p;
  }
  function clearPins(fade) {
    for (const p of pinList.splice(0)) {
      if (labels.includes(p.label)) dropLabel(p.label);
      p.g.classList.add('gone');
      if (fade && !reduced) later(() => p.g.remove(), 700); else p.g.remove();
    }
    if (!fade || reduced) pinsG.replaceChildren();   // 仍在淡出的旧图钉：一次停止取消了它们的定时器
    for (const L of [...labels].filter(L => L.cls === 'region')) dropLabel(L);
    for (const g of glowG.children) g.classList.remove('on');
  }
  function showEvent(y, i, e, side) {
    const fig = evCard.querySelector('figure'), img = fig.querySelector('img');
    evCard.className = `card ${side}`;
    evCard.querySelector('h2').textContent = e.title;
    fig.hidden = e.pic === false;
    if (!fig.hidden) { img.onerror = () => { console.error(`events: no ${e.pic}`); fig.hidden = true; }; img.src = e.pic; }
    fig.querySelector('figcaption').textContent = (e.caption || `${e.at[0]}, ${y}`).replace(/–/g, '\u2060–\u2060');   // 年份区间内不换行
    evCard.querySelector('.text').textContent = e.text;
  }
  // 手机上：在不可见时填好卡片并量尺寸，让相机把地点留在面板上方
  async function sheetFor(y, i, e, side, live) {
    showEvent(y, i, e, side);
    if (e.pic) await evCard.querySelector('img').decode().catch(() => {});   // 图片自身的高度也算
    if (!live()) return 0;   // 期间被停止：这张卡片可能已属于更新的影片
    evCard.style.animation = 'none'; evCard.style.visibility = 'hidden'; evCard.hidden = false;
    const r = evCard.getBoundingClientRect();
    evCard.hidden = true; evCard.style.animation = evCard.style.visibility = '';
    return Math.ceil(r.height + (H() - r.bottom));
  }
  async function playYear(y) {
    const run = film = { y, skip: false, ep: epoch };
    const live = () => film === run;
    document.body.classList.add('film'); document.body.classList.remove('moves');
    $('#filmbar').hidden = false; $('#replay').hidden = true;
    clearPins(false); trails.replaceChildren();
    const yr = $('#year'); yr.classList.remove('pop'); void yr.offsetWidth; yr.classList.add('pop');
    layout();
    await hold(700);   // 人物淡出
    if (!live()) return;
    const evs = EVENTS[y];
    for (let i = 0; i < evs.length && live() && !run.skip; i++) {
      const e = evs[i], spot = xy(e.at[1], e.at[2]);
      // 卡片放在屏幕远离该地点的一侧；手机上放在下方
      let side = narrow() ? 'bottom' : (spot[0] - home[0]) / home[2] > .5 ? 'left' : 'right';
      if (side === 'bottom') { const sh = await sheetFor(y, i, e, side, live); if (!live() || run.skip) break; sheetH = sh; }
      await cam(viewFor([spot], side, e.state ? 1500 : 430), 1300);   // 地图变化时取景更宽，才能看清
      if (!live() || run.skip) break;
      if (e.state) setState(e.state, true);
      const p = pin(e);
      const gl = e.glow && glow(e.glow, true);
      if (gl) makeLabel('region', e.glow, toKm(gl.c));
      showEvent(y, i, e, side); evCard.hidden = false; evCard.scrollTop = 0;
      layout();
      await hold(300);
      if (!live()) return;   // 已停止：声音与卡片归更新的影片所有
      await narrate(`${y}-e${i + 1}`, e.text);
      if (!live()) return;
      await hold(700);
      if (!live()) return;
      evCard.hidden = true;
      for (const L of labels.filter(L => L.cls === 'region')) dropLabel(L);
      if (gl) glow(e.glow, false);
      p.g.classList.add('past'); dropLabel(p.label);
    }
    if (!live()) return;
    await moves(run);
    if (live()) endFilm();
  }

  // 人物回来；今年有行程的人依次在相机跟随的特写中走完
  async function moves(run) {
    const y = run.y, live = () => film === run;
    evCard.hidden = true;
    clearPins(true);
    document.body.classList.replace('film', 'moves');
    setState(stateEnd(y), true);
    await cam(home, 1100);
    if (!live()) return;
    standAt(y - 1);
    const off0 = Object.fromEntries(WHO.map(w => [w, F[w].off])), off1 = fanOffsets(y);
    drawTrails(y, false);
    layout();
    const movers = WHO.filter(w => total(routeOf(y, w)) > 1);
    await hold(800);
    for (const w of movers) {
      if (!live() || run.skip) break;
      for (const v of WHO) F[v].g.classList.toggle('aside', v !== w);   // 一人行走时，其他人退到一旁
      const cap = $('#move');
      cap.style.setProperty('--c', PEOPLE[w].color);
      cap.querySelector('b').textContent = PEOPLE[w].short;
      cap.querySelector('span').textContent = [where[y - 1][w], ...YEARS[y][w].route].filter((k, i, a) => i === 0 || k !== a[i - 1]).map(k => P[k].name).join(document.documentElement.dir === 'rtl' ? ' ← ' : ' → ');   // 与页面阅读方向一致  
      cap.hidden = false;
      await walkFigs([{ w, pts: routeOf(y, w), off0: off0[w], off1: off1[w], fwd: true }], true);
      cap.hidden = true;
      await hold(300);
    }
    for (const v of WHO) F[v].g.classList.remove('aside');
    if (!live()) return;
    $('#move').hidden = true;
    standAt(y); fullTrails(y);   // 没走的人（或这一年被跳过）站在这一年的终点
  }
  // 影片结束：相机回到全图；人物可以点击
  function endFilm() {
    const run = film;
    clearFilmUi(true);
    film = null;
    zoomed = false;
    const to = cam(home, reduced || run.skip ? 0 : 1100);
    $('#replay').hidden = false;
    to.then(() => { layout(); });
  }
  // 影片放到屏幕上的东西都撤走；由调用者决定人物接下来做什么
  function clearFilmUi(fade) {
    evCard.hidden = true; $('#filmbar').hidden = true; $('#move').hidden = true;
    document.body.classList.remove('film', 'moves');
    for (const v of WHO) F[v].g.classList.remove('aside');
    clearPins(fade);
    for (const g of glowG.children) g.classList.remove('on');
  }
  // 立即停止一切：不留等待，不播片段，相机停在原处
  function stopAll() {
    epoch++; camRun++; wake(); cancelAll(); walking = false; zoomed = false;
    film = null; stopVoice();
    commitBorders();
    clearFilmUi(false);
    svg.classList.remove('cam'); setLite(false);
  }
  const nextStep = () => { if (film) { voice.pause(); wake(); } };   // 影片中点击：进入下一张卡片或下一个行走者
  function skip() { if (film) { film.skip = true; voice.pause(); wake(); } }
  evCard.addEventListener('click', nextStep);
  $('#skip').addEventListener('click', e => { e.stopPropagation(); skip(); });

  /* ---------- 在年份间移动 ---------- */
  let year = FIRST, begun = false;
  function begin() {
    if (begun) return false;
    begun = true; $('#intro').hidden = true; startMusic(); layout();
    svg.focus({ preventScroll: true });   // 方向键与 Tab 从这里开始生效；不显示焦点环
    return true;
  }
  // 在任何内容播放之前，场景保持 `from` 年末的样子
  function resetScene(from, to) {
    stopAll();
    closeCards(false);
    clearPins(false); trails.replaceChildren();
    for (const w of WHO) { F[w].g.classList.add('idle'); F[w].g.classList.remove('aside'); }
    setView(home);
  }
  function go(d) {
    const to = year + d;
    if (!begun || to < FIRST || to > LAST) return;
    const from = year;
    resetScene(from, to);
    showYear(to);
    $('#replay').hidden = true;
    if (d > 0) { standAt(from); setState(stateEnd(from), false); playYear(to); }
    else backTo(from, to);
  }
  // 往回走：地图状态恢复，人物沿他们离开的那一年倒走
  async function backTo(from, to) {
    const ep = epoch;
    standAt(from); setState(stateEnd(to), true);
    fullTrails(from, true); layout();
    const off1 = fanOffsets(to), items = WHO.filter(w => total(routeOf(from, w)) > 1)
      .map(w => ({ w, pts: routeOf(from, w).slice().reverse(), out: routeOf(from, w), off0: F[w].off, off1: off1[w], fwd: false }));
    if (items.length) await walkFigs(items, false);
    if (ep !== epoch) return;
    standAt(to); fullTrails(to, false); layout();
    $('#replay').hidden = false;
  }
  function replay() {
    if (!begun) return;
    const y = year;
    resetScene(y - 1, y);
    showYear(y); standAt(y - 1); setState(stateEnd(y - 1), false); playYear(y);
  }
  $('#begin').addEventListener('click', e => { e.stopPropagation(); begin(); replay(); });
  $('#replay').addEventListener('click', e => { e.stopPropagation(); replay(); });
  $('#prev').addEventListener('click', e => { e.stopPropagation(); go(-1); });
  $('#next').addEventListener('click', e => { e.stopPropagation(); go(1); });
  svg.addEventListener('click', e => {
    if (film) return nextStep();
    if (openDialog()) closeCards();
  });
  document.addEventListener('keydown', e => {
    if (e.altKey || e.metaKey || e.ctrlKey) return;
    const dlg = openDialog() || (!$('#intro').hidden && $('#intro'));
    if (e.key === 'Tab' && dlg) {   // 焦点留在打开的卡片内
      const f = [...dlg.querySelectorAll('button, a[href]')].filter(x => !x.disabled && x.offsetParent);
      if (!f.length) return;
      const i = f.indexOf(document.activeElement);
      if (e.shiftKey && i <= 0) { e.preventDefault(); f.at(-1).focus(); } else if (!e.shiftKey && (i === -1 || i === f.length - 1)) { e.preventDefault(); f[0].focus(); }
    } else if (e.key === 'Escape') { if (openDialog()) closeCards(); else if (film) skip(); }
    else if (e.key === 'ArrowRight') go(1);
    else if (e.key === 'ArrowLeft') go(-1);
    else if (film && (e.key === ' ' || e.key === 'Enter') && !e.target.closest?.('button')) { e.preventDefault(); nextStep(); }
  });
  // 指北标记，只在图被旋转时绘制
  if (ROT) {
    const n = $('#north'); n.removeAttribute('hidden');
    n.firstChild.setAttribute('transform', `rotate(${ROT * 180 / Math.PI})`);
    const t = n.querySelector('text'); t.setAttribute('x', 20 * SIN); t.setAttribute('y', -20 * COS + 4);
  }
  // 转动手机改变地图自身的旋转，而它在加载时已固定：作为一次新访问重新开始
  addEventListener('resize', () => { if (!params.has('rot') && PORTRAIT !== (innerWidth <= 700 && innerHeight > 520)) location.reload(); else fit(); });
  // 名字按它实际显示的字体测量：字体就绪时一次，之后有字体到达时再一次（字体只在文字第一次需要时才加载，
  // 所以 ready 可能早于标签的字体）；若没有东西在动，就重新布局
  document.fonts?.ready.then(() => { labels.forEach(measure); fit(); });
  document.fonts?.addEventListener('loadingdone', () => {
    labels.forEach(measure); for (const w of WHO) sizeFigure(w);
    if (!film && !walking) layout();
  });

  /* ---------- 开始：标题面板下是 1868，影片等待“开始” ---------- */
  $('#intro-h').textContent = INTRO.title; $('#intro .sub').textContent = INTRO.sub; $('#intro .text').textContent = INTRO.text;
  $('#title').firstChild.textContent = INTRO.title + ' '; $('#title span').textContent = INTRO.sub;
  for (const list of Object.values(EVENTS)) for (const e of list) if (e.pic) new Image().src = e.pic;   // 卡片图片在轮到它们之前就备好
  setState(STATES[0].id, false);
  showYear(FIRST);
  fit();
  standAt(FIRST - 1);
  $('#begin').disabled = false; $('#begin').focus();
  document.body.classList.add('ready');
  // 供检查使用：引擎的把手，以及仍在等待之物的计数
  window.MAP = {
    go, skip, replay, next: nextStep, begin, setState, openPerson, openPlace, cam, viewFor, xy, F, P, where, view: () => view, home: () => home,
    spots: () => spots.filter(p => spotOn(p.c, year)).map(p => p.key), first: FIRST, last: LAST, voiced: [...VOICED],
    get year() { return year; }, get film() { return film; }, get walking() { return walking; }, get state() { return stateId; },
    pending: () => ({ timers: timers.size, frames: frames.size, waits: waits.size, audio: !voice.paused }),
  };
})();
