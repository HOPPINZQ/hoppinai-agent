/*shorts.js：竖屏短片套件，用于手机信息流中的竖屏影片（<html data-stage="portrait">，900 x 1600）。
   这是书自己的副本：颜色来自 lib/book.css（下面的 --dark、--light、--red 等），字体来自
   lib/fonts.css；影片自己的部件
   （演员尺寸、反复出现的卡片、地图）放进书的第二个文件，在本文件之后加载。
   在 engine.js、timings.js 与 icons.js 之后加载；章节定义 CHAPTER 与 BEATS（用 shortsBeat 映射的普通元组），
   调用引擎的 music()，再调用 startShorts()。每个辅助函数都是 beat 时钟的纯函数，所以
   暂停、跳转、?beat=N&t=S 与 export.py 的结果一致。音效使用引擎的 sfx()；BEAT_ID 让辅助函数能调用它。 */
'use strict';
/* ---------- 外观 ----------
   满幅，一个镜头一个想法，每个镜头 1–3 秒。
   平台会在 900 x 1600 舞台的顶部 120 px 与底部 300 px 上绘制界面，并在 y 700 到 1300 之间的右侧 90 px 放按钮：
   文字保持在 x 50..810、y 130..1290 内。图片可以从这些区域下面穿过。 */
// 这两种字体都没有阿拉伯字母：阿拉伯语单词会使用它后面的字体
const SANS = '"Oswald", "Arial Narrow", "Segoe UI", "SF Arabic", "Geeza Pro", "Noto Sans Arabic", sans-serif',
  SERIF = '"EB Garamond", Georgia, "Noto Naskh Arabic", "Traditional Arabic", "Times New Roman", serif';
const TEXT_CTX = document.createElement('canvas').getContext('2d');
// 调色板：lib/book.css 可以把每一项设为自定义属性（--dark: #0b0d11），按 #rrggbb 读取；否则用这些默认值
const shortsColour = (name, d) => { TEXT_CTX.fillStyle = d; TEXT_CTX.fillStyle = bookSetting('--' + name) || d; return TEXT_CTX.fillStyle; };
const DARK = shortsColour('dark', '#1f1b16'), RED = shortsColour('red', '#c8281e'), TEAL = shortsColour('teal', '#2f6f73'),
  LIGHT = shortsColour('light', '#ece4d3'), MUTED = shortsColour('muted', '#8a7d68'), MARK = shortsColour('mark', '#ffd23f'),
  SEA = shortsColour('sea', '#123c44');
const CX = 450, W = 900, H = 1600;
const inkW = (str, size, font = SANS, weight = 600) => { TEXT_CTX.font = `${weight} ${size}px ${font}`; return TEXT_CTX.measureText(str).width; };
const rect = (p, x, y, w, h, attrs = {}) => mk('rect', { x, y, width: w, height: h, ...attrs }, p);
const ramp01 = (t, a, b) => Math.min(1, Math.max(0, (t - a) / (b - a)));
const smooth = q => q * q * (3 - 2 * q);
function seeded(seed) { return () => (seed = (seed * 16807) % 2147483647) / 2147483647; }
// 抠图人物在 1000 高时的宽度，按文件名索引：书里填入，Object.assign(MEME, { 'meme-cook': 672 })
const MEME = {};
// 抠图在 h 高时的宽度；MEME 里没有的名字会按名字提示一次，并按高度的 0.6 顶替
const MEME_MISSED = new Set();
function memeW(name, h) {
  if (MEME[name]) return MEME[name] * h / 1000;
  if (!MEME_MISSED.has(name)) { MEME_MISSED.add(name); console.error(`meme '${name}': no width in MEME: the book sets each cut-out's width at 1000 tall, Object.assign(MEME, { '${name}': 600 })`); }
  return .6 * h;
}
// 一个梗图从左到右穿过画面，然后是一群快速掠过的同类（更小、更高表示更远）：
// 第一个在 t0 出发，持续 `cross` 秒，高 h，脚在 y；随后 n 个从 t0 + after 开始
function swarm(g, name, t0, { h = 560, y = 1500, cross = 1.6, n = 16, after = 1.3, seed = 7, hmin = 300, ymin = 1180 } = {}) {
  const w = memeW(name, h);
  const e = meme(g, name, -w / 2 - 40, y, h, t0, { rise: 0, dur: .01 });
  tw(e, { x: W + w / 2 + 40 }, t0, cross, lin); sfx(BEAT_ID, t0 + .1, 'whoosh', .6);
  const R = seeded(seed);
  for (let i = 0; i < n; i++) {
    const t1 = t0 + after + i * .12 + R() * .08, far = R(), hh = hmin + (1 - far) * (h - hmin), ww = memeW(name, hh);
    const f = meme(g, name, -ww / 2 - 20, ymin + (1 - far) * (y - ymin), hh, t1, { rise: 0, dur: .01 });
    tw(f, { x: W + ww / 2 + 20 }, t1, .55 + far * .35, lin);
    if (i % 4 === 0) sfx(BEAT_ID, t1, 'whoosh', .35);
  }
}

// 一个镜头：从 t0 到 t1 显示在屏幕上的全画幅 group，前后都是硬切；`whip` 带运动模糊滑入。
let fxN = 0;
function shot(p, t0, t1, { bg, whip = false, swipe = false } = {}) {
  const g = G(p, { o: 0 });
  // 只在镜头滑入期间开启模糊：滤镜一直挂着会让之后每一帧都付出代价（Firefox 尤其明显）
  const blur = (q, b, sd) => { b.setAttribute('stdDeviation', sd); if (q < 1) g.setAttribute('filter', `url(#${b.parentNode.id})`); else g.removeAttribute('filter'); };
  g._on = [t0, t1 === undefined ? Infinity : t1 + .29];   // 镜头的窗口；paperMap() 默认就在这个窗口内绘制
  if (bg) rect(g, -20, -20, W + 40, H + 40, { fill: bg });
  if (t0 <= .01) put(g, { o: 1 }); else show(g, t0, .01, lin);   // beat 的第一个镜头在第一帧就已就位
  // 旧镜头一直留到新镜头滑入完成（whip、swipe），这样后面不会透出任何东西
  if (t1 !== undefined) hide(g, t1 + .28, .01, lin);
  if (whip) {
    const id = 'whip' + (++fxN), f = mk('filter', { id, x: '-30%', y: 0, width: '160%', height: '100%' }, mk('defs', {}, g));
    const b = mk('feGaussianBlur', { stdDeviation: '0 0' }, f);
    prog(q => { put(g, { x: W * .6 * (1 - q) }); blur(q, b, `${(1 - q) * 60} 0`); }, t0, .26, out);
    sfx(BEAT_ID, t0, 'whoosh', .5);
  }
  if (swipe) {   // 信息流向上滑：下一段从底部升起，沿运动方向带模糊
    const id = 'swp' + (++fxN), f = mk('filter', { id, x: 0, y: '-30%', width: '100%', height: '160%' }, mk('defs', {}, g));
    const b = mk('feGaussianBlur', { stdDeviation: '0 0' }, f);
    prog(q => { put(g, { y: H * (1 - q) }); blur(q, b, `0 ${(1 - q) * 50}`); }, t0, .2, out);
    sfx(BEAT_ID, t0, 'whoosh', swipe === 'quiet' ? .18 : .4);
  }
  return g;
}
let BEAT_ID = '';   // 正在构建的 beat，供辅助函数调用 sfx()
// 一张满幅图片，在 t0..t1 间从 s0 缓慢推到 s1（并漂移 dx、dy）。若漂移超过推镜留出的余量（横向
// W (s1 - 1) / 2，纵向 H (s1 - 1) / 2），画面边缘就会露出来：漂移会被限制在余量内，
// 控制台会给出能全程漂移所需的 s1
function photo(g, name, t0, t1, { s0 = 1.02, s1 = 1.1, dx = 0, dy = 0, dim = 0, ai = true } = {}) {
  const mx = W * (s1 - 1) / 2, my = H * (s1 - 1) / 2;
  if (Math.abs(dx) > mx + .5 || Math.abs(dy) > my + .5) {
    console.warn(`photo '${name}': a drift of ${dx}, ${dy} at s1 ${s1} would show the frame's edge, so it stops at ${Math.round(Math.sign(dx) * Math.min(Math.abs(dx), mx))}, ${Math.round(Math.sign(dy) * Math.min(Math.abs(dy), my))}: s1 ${(1 + Math.max(2 * Math.abs(dx) / W, 2 * Math.abs(dy) / H)).toFixed(3)} lets it drift all the way`);
    dx = Math.max(-mx, Math.min(mx, dx)); dy = Math.max(-my, Math.min(my, dy));
  }
  const im = G(g, { x: CX, y: H / 2, s: s0 });
  mk('image', { href: `../img/${name}.webp`, x: -W / 2, y: -H / 2, width: W, height: H, preserveAspectRatio: 'xMidYMid slice' }, im);
  tw(im, { s: s1, x: CX + dx, y: H / 2 + dy }, t0, t1 - t0, lin);
  if (dim) rect(g, 0, 0, W, H, { fill: '#000', opacity: dim });
  if (ai) srcTag(g, translate('aiIllustration'), 50, 150, t0);
  return im;
}
// 一张实拍照片，满幅并缓慢推镜（opts 同 photo()），标注来源而不是“AI illustration”
function found(g, name, source, t0, t1, opts = {}) {
  const im = photo(g, name, t0, t1, { ...opts, ai: false });
  srcTag(g, source, 50, 150, t0);
  return im;
}
// 图片的 [宽, 高]，来自 ART（img/art.js，由 prep.py 生成）。ART 里没有的名字（手工添加或改过尺寸的图）
// 会按名字警告一次，并按画框尺寸顶替，这样它的 beat 仍能绘制，check.py 也会列出这条警告
const ART_MISSED = new Set();
function artSize(name) {
  if (typeof ART !== 'undefined' && ART[name]) return ART[name];   // 在 beat 构建时查找：art.js 可能在套件之后才加载
  if (!ART_MISSED.has(name)) { ART_MISSED.add(name); console.warn(`no '${name}' in ART (img/art.js): prep.py writes each picture's size there; one made by hand needs its [width, height]`); }
  return [W, H];
}
// 按 ART（img/art.js）确定尺寸的图片：以 (x, y) 为中心，高 h（或宽 w）像素；在 t0 从下方 dy 升起，若
// t0 未定义则一开始就在。重点在文字本身的图（标牌、标题）这样整张放入，而不是满幅
function plate(g, name, x, y, { h, w, t0, dy = 60, r = 0 } = {}) {
  const [iw, ih] = artSize(name), k = w ? w / iw : h / ih, e = G(g, { x, y: t0 === undefined ? y : y + dy, r, o: t0 === undefined ? 1 : 0 });
  mk('image', { href: `../img/${name}.webp`, x: -iw * k / 2, y: -ih * k / 2, width: iw * k, height: ih * k }, e);
  if (t0 !== undefined) tw(e, { y, o: 1 }, t0, .35, out);
  e._x = x; e._y = y;
  return e;
}
// 一张比画框大的横图，由相机移动：keys [t, fx, fy, s]，图片上的点 (fx, fy)（按宽高的比例）在缩放 s 时位于
// 画框中心；关键帧之间缓动，第一帧从 0 起保持。任何边缘都不会露出（ART 提供尺寸）
function wide(g, name, keys) {
  const [iw, ih] = artSize(name), k = Math.max(H / ih, W / iw), Ws = iw * k, Hs = ih * k;
  const im = G(g, {});
  mk('image', { href: `../img/${name}.webp`, x: -Ws / 2, y: -Hs / 2, width: Ws, height: Hs }, im);
  const clamp = (v, size, frame) => size < frame ? frame / 2 : Math.min(size / 2, Math.max(frame - size / 2, v));
  const at = ([, fx, fy, s]) => ({ x: clamp(CX - s * (fx - .5) * Ws, Ws * s, W), y: clamp(H / 2 - s * (fy - .5) * Hs, Hs * s, H), s });
  put(im, at(keys[0]));
  keys.slice(1).forEach((key, i) => { const t = keys[i][0]; tw(im, at(key), t, key[0] - t, io); });
  return im;
}
// 左上角的小灰标签：来源或“AI illustration”；用 ?tags 显示（export.py 也是这样显示），这样正在制作的片段
// 保持干净，而标注调用仍留在原位。长标签会缩小以在 x 810 之内结束；同一镜头同一位置的第二个标签
// （AI 图片与数字来源）会叠在第一个下面。{ always: true } 也会在页面里显示它：用于观众需要读到的单位或
// 来源（数字下方的 mm Hg）
const TAGS = new URLSearchParams(location.search).has('tags');
function srcTag(g, str, x, y, t0, { always = false } = {}) {
  if (!TAGS && !always) return G(g, { o: 0 });
  str = str.toUpperCase();
  const at = g._tags || (g._tags = {}), n = at[x + ',' + y] = (at[x + ',' + y] || 0) + 1;
  // 底框贴合绘出的文字：letter-spacing（.06em）会在每个字符后增加这些宽度；为 Gecko 留 4 px 余量。
  // 阿拉伯字母连写，所以阿拉伯语标签不加字距
  const ls = isRTL(str) ? 0 : .06, textW = size => inkW(str, size, SANS, 500) + str.length * size * ls;
  const size = Math.min(20, 20 * (806 - x - 20) / textW(20)), w = textW(size) + 20;
  const e = G(g, { x, y: y + (n - 1) * 38, o: 0 });
  rect(e, 0, -22, w, 30, { fill: 'rgba(20,18,15,.55)', rx: 3 });
  T(e, str, { x: 10, y: 0, size, fill: '#f0ebe0', font: SANS, weight: 500 }).setAttribute('letter-spacing', `${ls}em`);
  show(e, t0, .2, lin);
  return e;
}
// 大号窄体大写字母弹出（一两个词）；stroke：在图片上也能读清的深色描边。比 maxW 宽的词会缩小以放下：
// 660 能让居中的词连同描边留在安全框（safe box，x 50-810）内
function word(g, str, x, y, t0, { size = 120, fill = DARK, anchor = 'middle', stroke, dur = .22, from = .82, maxW = 660 } = {}) {
  size = Math.min(size, size * maxW / inkW(str.toUpperCase(), size));
  const e = G(g, { x, y, s: from, o: 0 });
  const t = T(e, str.toUpperCase(), { x: 0, y: 0, size, fill, font: SANS, weight: 600, anchor });
  if (stroke) { t.setAttribute('stroke', stroke); t.setAttribute('stroke-width', size / 14); t.setAttribute('paint-order', 'stroke'); t.setAttribute('stroke-linejoin', 'round'); }
  if (t0 <= .01) put(e, { s: 1, o: 1 }); else tw(e, { s: 1, o: 1 }, t0, dur, out);   // 在 beat 的第一帧就已就位
  e._w = inkW(str.toUpperCase(), size);
  return e;
}
// 标签：实心底块上的大写文字（Vox 的 MARY / JESUS 式小条）；不是 `chip`，后者是引擎自带的
function label(g, str, x, y, t0, { size = 40, fill = DARK, colour = LIGHT, anchor = 'middle', pad = 18 } = {}) {
  const w = inkW(str.toUpperCase(), size, SANS, 600) + pad * 2, x0 = anchor === 'middle' ? -w / 2 : anchor === 'end' ? -w : 0;
  const e = G(g, { x, y, s: .85, o: 0 });
  rect(e, x0, -size * .95, w, size * 1.3, { fill, rx: 4 });
  T(e, str.toUpperCase(), { x: x0 + pad, y: 0, size, fill: colour, font: SANS, weight: 600 });
  if (t0 <= .01) put(e, { s: 1, o: 1 }); else tw(e, { s: 1, o: 1 }, t0, .18, out);   // 在 beat 的第一帧就已就位
  return e;
}
// 把一句话的几行做成叠放的小条，依次弹出
function band(g, lines, y, t0, { size = 64, fill = DARK, colour = LIGHT, step = .25, lh = 1.3 } = {}) {
  lines.forEach((l, i) => label(g, l, CX, y + i * size * lh, t0 + i * step, { size, fill, colour }));
}
// 在 [x, y, w, h] 后面扫过一道黄色记号，方向与页面阅读方向一致：右起（阿拉伯语）页面上从右往左
function marker(g, x, y, w, h, t0, dur = .3) {
  const r = rect(g, x, y, 0, h, { fill: MARK }), rtl = document.documentElement.dir === 'rtl';
  prog(q => { r.setAttribute('width', w * q); if (rtl) r.setAttribute('x', x + w * (1 - q)); }, t0, dur, out);
  return r;
}
// icons.js 里没有的图标名会提示一次，并列出相近的名字，同时画一个空方块
const ICON_MISSED = new Set();
function iconMissed(name) {
  if (ICON_MISSED.has(name)) return; ICON_MISSED.add(name);
  const stem = name.replace(/-fill$/, '').split('-')[0], near = Object.keys(ICONS).filter(k => k.includes(stem)).slice(0, 8);
  console.error(`ico '${name}': not in ICONS (lib/icons.js, Phosphor's fill set)${near.length ? `; near it: ${near.join(', ')}` : ''}`);
}
// 一个 Phosphor 图标（fill 字重），边长 size px，以 (x, y) 为中心
function ico(g, name, x, y, size, fill, t0, { from = .5, dur = .25 } = {}) {
  const e = G(g, { x, y, s: from, o: 0 });
  const sv = mk('svg', { x: -size / 2, y: -size / 2, width: size, height: size, viewBox: '0 0 256 256', fill }, e);
  if (!ICONS[name]) iconMissed(name);
  sv.innerHTML = ICONS[name] || '<rect x="48" y="48" width="160" height="160" rx="24" fill="none" stroke="currentColor" stroke-width="16"/>';
  if (t0 === undefined) put(e, { s: 1, o: 1 }); else tw(e, { s: 1, o: 1 }, t0, dur, out);
  return e;
}
// 一个梗图抠图，高 h，脚在 (x, y)；从下方升起
function meme(g, name, x, y, h, t0, { flip = false, rise = 260, dur = .35 } = {}) {
  const w = memeW(name, h), e = G(g, { x, y: y + rise, o: 0 });
  const im = mk('image', { href: `../img/${name}.webp`, x: -w / 2, y: -h, width: w, height: h }, e);
  if (flip) im.setAttribute('transform', 'scale(-1,1)');
  if (t0 <= .01 && rise === 0) put(e, { y, o: 1 }); else tw(e, { y, o: 1 }, t0, dur, out);   // 在 beat 第一帧时已经站好
  e._y = y;
  return e;
}
// 一枚盖章般砸下的橡皮图章
function stamp(g, str, x, y, t0, { size = 110, colour = RED, r = -9 } = {}) {
  const w = inkW(str, size) + 60, e = G(g, { x, y, r, s: 1.7, o: 0 });
  rect(e, -w / 2, -size * .85, w, size * 1.2, { fill: 'none', stroke: colour, 'stroke-width': size / 11, rx: 10 });
  T(e, str, { y: size * .3, size, fill: colour, font: SANS, weight: 600, anchor: 'middle' });
  tw(e, { s: 1, o: 1 }, t0, .16, out);
  sfx(BEAT_ID, t0, 'bang', 1.4);
  return e;
}
// 在 dur 内计数到 n 的数字；最后一个值比 maxW 宽时像 word() 一样缩小
function counter(g, n, x, y, t0, { size = 90, fill = DARK, anchor = 'middle', dur = 1.1, pre = '', ticks = true, maxW = 660 } = {}) {
  const fmt = v => Math.round(v).toLocaleString(document.documentElement.lang || 'en');   // 按页面语言写成 1,000 / 1.000 / ١٬٠٠٠
  size = Math.min(size, size * maxW / inkW(pre + fmt(n), size));
  const t = T(g, pre + '0', { x, y, size, fill, font: SANS, weight: 600, anchor, o: 0 });
  show(t, t0, .1, lin);
  prog(q => { t.textContent = pre + fmt(n * q); }, t0, dur, out);
  if (ticks) for (let k = 0; k < 6; k++) sfx(BEAT_ID, t0 + k * dur / 6, 'tick', .45);
  return t;
}
// 一张手机形状的卡片，里面放图片（圆角、黑边）
function phoneCard(g, x, y, w, h, img) {
  const e = G(g, { x, y }), id = 'pc' + (++fxN);
  rect(e, -w / 2 - 10, -h / 2 - 10, w + 20, h + 20, { rx: 34, fill: DARK });
  mk('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 26 }, mk('clipPath', { id }, mk('defs', {}, e)));
  const im = mk('image', { href: `../img/${img}.webp`, x: -w / 2, y: -h / 2, width: w, height: h, preserveAspectRatio: 'xMidYMid slice' }, e);
  im.setAttribute('clip-path', `url(#${id})`);
  return e;
}
// 白色叠加文字，像旅行 vlog 给自己加字幕那样
const vlog = (g, str, y, t0) => word(g, str, CX, y, t0, { size: 96, fill: '#fff', stroke: '#000' });
// 画面先于声音：每个 cue 比对应的词早 LEAD 秒落下，这样当听到那个词时，切换（以及它 0.2 秒的滑动）已经完成。
// 在词本身处才切换会显得迟。
const LEAD = .22;

/* ---------- 图表与卡片 ---------- */
// 图标网格：n 个，每行 cols 个，从 (x, y) 开始，格边长 c，在 dur 内依次弹出
function icons(g, name, n, cols, x, y, c, colour, t0, dur = .8) {
  const out = [];
  for (let i = 0; i < Math.ceil(n); i++) {
    const e = ico(g, name, x + (i % cols) * c + c / 2, y + Math.floor(i / cols) * c + c / 2, c * .86, colour, t0 + dur * i / Math.ceil(n), { from: .3, dur: .14 });
    out.push(e);
  }
  return out;
}
// 从基线长出的条形：向上（v > 0）或向下（v < 0），每单位 k px
function bar(g, x, base, w, v, k, colour, t0, dur = .5) {
  const b = rect(g, x, base, w, 0, { fill: colour });
  prog(q => { const h = Math.abs(v) * k * q; b.setAttribute('y', v > 0 ? base - h : base); b.setAttribute('height', h); }, t0, dur, out);
  return b;
}
// 裁成矩形的一张图片
function clipImg(g, name, x, y, w, h, rx = 0) {
  const id = 'ci' + (++fxN);
  mk('rect', { x, y, width: w, height: h, rx }, mk('clipPath', { id }, mk('defs', {}, g)));
  mk('image', { href: `../img/${name}.webp`, x, y, width: w, height: h, preserveAspectRatio: 'xMidYMid slice' }, g).setAttribute('clip-path', `url(#${id})`);
}
/* 一个墨色价签 */
function priceTag(p, x, y, str, t0, colour = DARK) {
  const g = G(p, { x, y, o: 0, r: -4, s: 1.2 }), w = inkW(str, 80, SERIF, 500) + 90;
  path(g, `M0 0L40 -56H${w}V56H40Z`, { fill: '#f6f1e6', stroke: colour, 'stroke-width': 5 });
  mk('circle', { cx: 36, cy: 0, r: 11, fill: 'none', stroke: colour, 'stroke-width': 5 }, g);
  T(g, str, { x: 66, y: 26, size: 80, fill: colour, font: SERIF, weight: 500 });
  tw(g, { o: 1, s: 1 }, t0, .2, out);
  return g;
}

/* ---------- 系列卡片与结尾卡片（可选） ----------
   系列可以说明这一集处在什么位置：钩子之后几秒调用 seriesLit()，让本集的 tile 在其余 tile 中亮起；结尾调用
   seriesEnd()，点名下一集（设置了 CHAPTER.next 时）与来源。两者都不必需：单独的短片没有系列卡片，结尾卡片
   就是它的标题与来源。这些做法收集自 Madness、Pandemic 与 Apollo 13 三部短片（每本书的 lib/ 都有自己的一份，
   画法各不相同）。书在自己的文件里填 SERIES：Object.assign(SERIES, { title: 'Apollo 13', sub: 'Three short films',
   episodes: [['The Ship', 'tile-ship'], ['The Fix', 'tile-fix'], …] })，每集是一个标题与 img/ 里的一张图
   （它最强画面裁成的竖幅）。 */
const SERIES = { title: '', sub: '', episodes: [] };
// 按集数计算 tile 的尺寸与中心：三集以内一行，否则两三列
function seriesGrid() {
  const n = SERIES.episodes.length, cols = n <= 3 ? n : n === 4 ? 2 : 3, rows = Math.ceil(n / cols);
  const h = Math.min(390, (760 - 30 * (rows - 1)) / rows), w = Math.min(h * .565, (720 - 24 * (cols - 1)) / cols);
  return { w, h, at: SERIES.episodes.map((_, i) => [CX + (i % cols - (cols - 1) / 2) * (w + 24), 890 + (Math.floor(i / cols) - (rows - 1) / 2) * (h + 30)]) };
}
function seriesNamed(what, n) {
  if (!SERIES.episodes.length) throw new Error(`${what}: SERIES.episodes is empty: Object.assign(SERIES, { title, sub, episodes: [[title, picture], …] }) in the series' own file`);
  if (!(n >= 1 && n <= SERIES.episodes.length)) throw new Error(`${what}: episode ${n}, but SERIES has ${SERIES.episodes.length} (1..${SERIES.episodes.length})`);
}
// 一集的 tile（i 从 0 起）：它的图片、编号与标题；显示之前隐藏
function seriesTile(g, i, x, y, w = 220, h = 390) {
  const [title, pic] = SERIES.episodes[i], c = G(g, { x, y, o: 0 });
  rect(c, -w / 2 - 4, -h / 2 - 4, w + 8, h + 8, { rx: 16, fill: DARK });
  if (pic) clipImg(c, pic, -w / 2, -h / 2, w, h, 12);
  rect(c, -w / 2, h / 2 - 70, w, 70, { fill: DARK, opacity: .82 });
  T(c, String(i + 1), { x: -w / 2 + 16, y: -h / 2 + 62, size: 64, fill: LIGHT, font: SANS, weight: 600 });
  const t = title.toUpperCase(), size = Math.min(36, 36 * (w - 24) / inkW(t, 36));
  T(c, t, { x: 0, y: h / 2 - 24, size, fill: LIGHT, font: SANS, weight: 600, anchor: 'middle' });
  return c;
}
// 系列卡片：标题、每集的 tile，在 tLit 时第 n 集（从 1 起）亮起、其余变暗。卡片在 `push` 秒内缓慢推近：
// 一张静止两秒的平板卡片会被测成死帧（still.py）
function seriesLit(s, t0, n, tLit, { push = 3 } = {}) {
  seriesNamed('seriesLit', n);
  const card = G(s, { x: CX, y: H / 2 }), g = G(card, { x: -CX, y: -H / 2 });
  tw(card, { s: 1.05 }, t0, push, lin);
  word(g, SERIES.title, CX, 330, t0, { size: 120, fill: LIGHT });
  if (SERIES.sub) { const e = T(g, SERIES.sub.toUpperCase(), { x: CX, y: 400, size: 34, fill: MUTED, font: SANS, weight: 500, anchor: 'middle', o: 0 });
    e.setAttribute('letter-spacing', '.14em'); show(e, t0 + .1, .25, lin); }
  sfx(BEAT_ID, t0, 'thud', 1);
  const { w, h, at } = seriesGrid();
  const tiles = at.map(([x, y], i) => { const c = seriesTile(g, i, x, y, w, h); put(c, { y: y + 80 }); tw(c, { o: 1, y }, t0 + .2 + i * .1, .3, out); return c; });
  const [x, y] = at[n - 1];
  const rim = put(rect(g, x - w / 2 - 10, y - h / 2 - 10, w + 20, h + 20, { rx: 22, fill: 'none', stroke: MARK, 'stroke-width': 9 }), { o: 0 });
  show(rim, tLit, .15, lin); sfx(BEAT_ID, tLit, 'tick', 1.2);
  tiles.forEach((c, i) => { if (i !== n - 1) tw(c, { o: .3 }, tLit, .3); });
  return tiles;
}
// 结尾卡片：设置了 CHAPTER.next 时，在“下一集”下放下一集的 tile；否则放本集的 tile，标题为系列名
// （系列最后一集），没有系列时放短片自己的标题；然后是来源，一行一条，太长时缩小
// （{ credits: ['Story: …', 'Pictures: …', 'Music: …'] }），并缓慢推镜，避免成为静止帧
function seriesEnd(s, t0, n = CHAPTER.number, { credits = [], push = 3.2, next = 'Next' } = {}) {   // next：下一集上方那个词，用影片的语言
  const series = SERIES.episodes.length > 0;
  if (series) seriesNamed('seriesEnd', n);
  const onward = series && CHAPTER.next && n < SERIES.episodes.length;
  word(s, onward ? next : series ? SERIES.title : CHAPTER.title, CX, 330, t0, { size: 120, fill: onward ? MARK : LIGHT });
  if (series) {
    const c = seriesTile(s, onward ? n : n - 1, CX, 690);
    put(c, { s: .9 }); tw(c, { o: 1, s: 1.1 }, t0 + .1, .4, out);
    tw(c, { s: 1.22 }, t0 + .5, push, lin);
    sfx(BEAT_ID, t0 + .1, 'whoosh', .5);
  }
  credits.forEach((l, i) => {
    const size = Math.min(30, 30 * 700 / inkW(l, 30, SERIF, 400));
    const e = T(s, l, { x: CX, y: (series ? 1050 : 520) + i * 48, size, fill: MUTED, font: SERIF, weight: 400, anchor: 'middle', o: 0 });
    if (!isRTL(l)) e.setAttribute('font-style', 'italic');
    show(e, t0 + .4 + i * .12, .3, lin);
  });
}

// 把 beat 元组转成引擎的 beat：为辅助函数提供 BEAT_ID 的音效，并让每个 cue 早 LEAD 秒。
const shortsBeat = ([id, title, run, extra]) => ({ id, title, lead: false, ...extra,
  run: (m, D) => { BEAT_ID = id; return run((k, off = 0) => Math.max(0, m(k, off) - LEAD), D); } });

// 量文字之前字体必须已就位
const startShorts = () => Promise.all(['600 40px Oswald', '500 40px Oswald', 'italic 400 40px "EB Garamond"', '400 40px "EB Garamond"', '500 40px "EB Garamond"']
  .map(f => document.fonts.load(f))).then(boot);
