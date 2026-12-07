/* scroll.js：滚动页套件。画面是一个数字 P = k + f 的纯函数：步骤 k（从 0 起，按页面顺序）与
   走到该步的进度 f，只从 scrollY 读出。canvas 上的每个标记都在 P 的某个窗口内淡入、生长或移动，
   所以一步的最后一帧就是下一步的第一帧，往回滚动会把一切倒放。只有 P 或画布尺寸变化时才重绘。

   页面自己的脚本（story.js）负责绘制：它调用一次 scrollStory(draw)，draw(P) 用下面的辅助函数画出该 P 的
   每个场景。步骤按顺序取页面里的 <section class="step" data-key="…">；at('key', f) 是该步进度 f 处的 P。
   颜色与字体来自页面的 CSS（--paper --ink --soft --accent --night、--font-key、--font-text），
   所以书要在自己的 <style> 里改它们，而不是改这里。

   供检查使用：scrollyP() 是当前滚动位置的 P，scrollyRender(P) 绘制一个 P，scrollyStats() 返回渲染时间，
   scrollySteps() 返回步骤的 key；<html data-p> 保存最后绘制的 P。没有 data-key 的步骤、重复使用的 key、
   at() 访问不存在的 key、加载失败的图片，都会在控制台报错。 */
'use strict';

const cv = document.querySelector('.graphic canvas'), ctx = cv.getContext('2d'), GRAIN = document.querySelector('.graphic .grain');
const STEPS = [...document.querySelectorAll('.step')], STEP_AT = {};
STEPS.forEach((s, i) => {
  const k = s.dataset.key;
  if (!k) console.error(`scroll.js: step ${i + 1} (#${s.id || '?'}) has no data-key: at() cannot reach it`);
  else if (k in STEP_AT) console.error(`scroll.js: data-key="${k}" is on steps ${STEP_AT[k] + 1} and ${i + 1}: at('${k}') reaches the first`);
  else STEP_AT[k] = i;
});
const missingKeys = new Set();
function at(key, f = 0) {
  if (key in STEP_AT) return STEP_AT[key] + f;
  if (!missingKeys.has(key)) { missingKeys.add(key); console.error(`scroll.js: at('${key}'): no step has data-key="${key}" (keys: ${Object.keys(STEP_AT).join(', ')})`); }
  return NaN;
}
const reduced = matchMedia('(prefers-reduced-motion: reduce)');

/* ---------- 小工具数学 ---------- */
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const ease = t => t * t * (3 - 2 * t);
// a 之前为 0，b 之后为 1，中间缓动：页面上每次淡入淡出和移动都是这样算的
const ramp = (P, a, b) => ease(clamp((P - a) / (b - a)));
// 在 [a, b] 上升，在 [c, d] 下降
const win = (P, a, b, c, d) => ramp(P, a, b) * (1 - ramp(P, c, d));
const lerp = (a, b, t) => a + (b - a) * t;
const rng = seed => () => (seed = (seed * 16807) % 2147483647) / 2147483647;   // 每次滚动都得到同样的“随机”布局

/* ---------- 颜色与字体，取自页面的 CSS ---------- */
const C = {};
let KEYF = 'sans-serif', SERF = 'serif';
function readStyle() {
  const s = getComputedStyle(document.documentElement), v = n => s.getPropertyValue(n).trim();
  for (const n of ['paper', 'ink', 'soft', 'accent', 'night']) C[n] = v('--' + n) || { paper: '#f3ede0', ink: '#2b2520', soft: '#6a6258', accent: '#e5402f', night: '#04060a' }[n];
  KEYF = v('--font-key') || KEYF; SERF = v('--font-text') || SERF;
  HATCH = null;
}

/* ---------- 图片 ---------- */
// pictures(['a', 'b']) 把 img/a.webp、img/b.webp 载入 IMG；每张到达时 canvas 重绘。带点的名字按原样使用
// （img/map.png）。加载失败的图片会在控制台点名，并且什么也不画。
const IMG = {};
function pictures(names) {
  for (const n of names) {
    if (IMG[n]) continue;
    const im = new Image(), src = `img/${n.includes('.') ? n : n + '.webp'}`;
    im.onload = () => { drawn = null; schedule(); };
    im.onerror = () => console.error(`scroll.js: picture ${src} did not load`);
    im.src = src;
    IMG[n] = im;
  }
}
const ready = im => im && im.complete && im.naturalWidth;

/* ---------- canvas 与视图 ---------- */
let cw = 0, chh = 0, dpr = 1, U = 4;
// 一个 view 把世界坐标点 (x, y) 放到屏幕框中心，并把世界半径 r 放进框的短边
function view(box, x, y, r) {
  const s = Math.min(box.w, box.h) / (2 * r);
  return { s, x, y, box, sx: wx => box.x + box.w / 2 + (wx - x) * s, sy: wy => box.y + box.h / 2 + (wy - y) * s };
}
function toWorld(V) { ctx.setTransform(dpr * V.s, 0, 0, dpr * V.s, dpr * (V.box.x + V.box.w / 2 - V.x * V.s), dpr * (V.box.y + V.box.h / 2 - V.y * V.s)); }
function toScreen() { ctx.setTransform(dpr, 0, 0, dpr, 0, 0); }
// 按关键帧 [P, x, y, r] 运动的相机：关键帧之间缓动，r 按对数均匀变化，俯冲更平稳
function cam(keys, P) {
  if (P <= keys[0][0]) return keys[0].slice(1);
  for (let i = 1; i < keys.length; i++) {
    if (P <= keys[i][0]) {
      const a = keys[i - 1], b = keys[i], t = ease((P - a[0]) / (b[0] - a[0]));
      return [lerp(a[1], b[1], t), lerp(a[2], b[2], t), Math.exp(lerp(Math.log(a[3]), Math.log(b[3]), t))];
    }
  }
  return keys[keys.length - 1].slice(1);
}
const full = () => ({ x: 0, y: 0, w: cw, h: chh });

// 在任何缩放下都保持屏幕尺寸的网纹：一层强调色底加斜线，按设备像素绘制
let HATCH = null, hatchDpr = 0;
function hatch(V) {
  if (!HATCH || hatchDpr !== dpr) {
    const n = Math.round(7 * dpr), c = document.createElement('canvas'); c.width = c.height = n;
    const g = c.getContext('2d'); g.globalAlpha = .18; g.fillStyle = C.accent; g.fillRect(0, 0, n, n); g.globalAlpha = 1;
    g.strokeStyle = C.accent; g.lineWidth = n * .3;
    g.beginPath(); for (let k = -1; k <= 1; k++) { g.moveTo(k * n, n); g.lineTo(k * n + n, 0); } g.stroke();
    HATCH = ctx.createPattern(c, 'repeat'); hatchDpr = dpr;
  }
  HATCH.setTransform(new DOMMatrix().scale(1 / (dpr * V.s)));
  return HATCH;
}

/* ---------- 来自 geo.py 的地图 ---------- */
// geo.py 的 img/geo-lite.js（Natural Earth，经纬度环按 1/100 度增量编码）每个国家一个 Path2D，世界坐标以度为单位：
// x = 经度，y = -纬度（北朝上），供 view()、cam() 与 toWorld() 使用。lod 0 是 110m 世界（远景），
// lod 1 是 50m（近景）。这是等距圆柱投影：画世界或一个大洲没问题；赤道以外很近的视图会显得横向偏宽，
// 在那里把 x 乘以中心纬度的 cos(lat)（geoPaths(L, cos(lat0))）。
function geoPaths(L, kx = 1) {
  const out = {};
  for (const [iso, rings] of Object.entries(L)) {
    const p = new Path2D();
    for (const r of rings) {
      let x = 0, y = 0;
      for (let i = 0; i < r.length; i += 2) { x += r[i]; y += r[i + 1]; i ? p.lineTo(x / 100 * kx, -y / 100) : p.moveTo(x / 100 * kx, -y / 100); }
      p.closePath();
    }
    out[iso] = p;
  }
  return out;
}

/* ---------- 绘制辅助函数（屏幕 px） ---------- */
const fs = n => n * U;   // 页面单位下的字号：约为画面短边的 1/100，并限制在上下限内
// 标签的阅读方向与引擎的舞台文字一致：首字母为阿拉伯或希伯来字母时右起；在右起页面（<html dir="rtl">）上，
// 若以拉丁词开头但阿拉伯语词至少一样多（'Newton قال ذلك'，而不是 'The word is كتاب.'）也右起。数字不决定方向。
// align 仍表示标签的停靠位置（左、中、右）；以 U+200F 开头的标签右起，以 U+200E 开头的左起，无论内容是什么。
// 阿拉伯字母连写且没有斜体：不加字距，也不倾斜。
const RTL_LETTER = /(?=\p{L})[\p{Script=Arabic}\p{Script=Hebrew}\p{Script=Syriac}\p{Script=Thaana}\p{Script=Nko}]/u;
const isRTL = str => {
  const s = String(str ?? ''), c = s.match(/\p{L}/u);
  if (s[0] === '\u200F' || s[0] === '\u200E') return s[0] === '\u200F';
  if (!c) return false;
  if (RTL_LETTER.test(c[0])) return true;
  if (document.documentElement.dir !== 'rtl') return false;
  const words = s.split(/\s+/).filter(w => /\p{L}/u.test(w)), rtl = words.filter(w => RTL_LETTER.test(w)).length;
  return rtl > 0 && 2 * rtl >= words.length;
};
const PLACE = { start: 'left', end: 'right' };
function text(str, x, y, { size = 4, font = KEYF, weight = 500, fill = C.ink, align = 'left', base = 'alphabetic', a = 1, italic = false, spacing = 0 } = {}) {
  if (a <= 0) return;
  const rtl = isRTL(str), dir0 = ctx.direction;
  ctx.globalAlpha = a; ctx.fillStyle = fill; ctx.textAlign = PLACE[align] || align; ctx.textBaseline = base;
  ctx.direction = rtl ? 'rtl' : 'ltr';
  ctx.font = `${italic && !rtl ? 'italic ' : ''}${weight} ${fs(size)}px ${font}`;
  if ('letterSpacing' in ctx) ctx.letterSpacing = spacing && !rtl ? `${spacing * fs(size)}px` : '0px';
  ctx.fillText(str, x, y);
  ctx.globalAlpha = 1; ctx.direction = dir0;   // a story's own fillText after a label draws as it did before it
}
// 纸片上的标签，保持留在 canvas 内：靠近边缘的标签会往里滑，而不是丢掉文字
function chip(str, x, y, { size = 3.6, fill = C.ink, bg = C.paper, align = 'left', a = 1, font = KEYF, weight = 500 } = {}) {
  if (a <= 0) return;
  const spacing = isRTL(str) ? 0 : .06;
  ctx.font = `${weight} ${fs(size)}px ${font}`;
  if ('letterSpacing' in ctx) ctx.letterSpacing = `${spacing * fs(size)}px`;
  const w = ctx.measureText(str).width, pad = fs(size) * .45, h = fs(size) * 1.5;
  const x0 = clamp(align === 'center' ? x - w / 2 - pad : align === 'right' ? x - w - 2 * pad : x, 4, Math.max(4, cw - w - 2 * pad - 4));
  ctx.globalAlpha = a * .94; ctx.fillStyle = bg; ctx.fillRect(x0, y - h / 2, w + 2 * pad, h);
  text(str, x0 + pad, y, { size, fill, base: 'middle', a, font, weight, spacing });
}
function dot(x, y, r, fill, a = 1) { if (a <= 0) return; ctx.globalAlpha = a; ctx.fillStyle = fill; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill(); ctx.globalAlpha = 1; }
function ring(x, y, r, stroke, w, a = 1) { if (a <= 0) return; ctx.globalAlpha = a; ctx.strokeStyle = stroke; ctx.lineWidth = w; ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.stroke(); ctx.globalAlpha = 1; }
function veil(fill, a) { if (a <= 0) return; toScreen(); ctx.globalAlpha = a; ctx.fillStyle = fill; ctx.fillRect(0, 0, cw, chh); ctx.globalAlpha = 1; }
// 穿过世界坐标点 [[x, y], …] 的路径（一条船线、一条战线）：R.at(u) 是沿长度比例 u 处的点，
// R.stroke(V, u0, u1, colour, width, a, dash) 在视图 V 中画出 u0 到 u1 的一段，所以随读者滚动而增长的线
// 写成 R.stroke(V, 0, ramp(P, a, b), …)。做法来自 Apollo 13 的滚动页（它 story.js 的 pointAt）
function polyline(pts) {
  if (!Array.isArray(pts) || pts.length < 2) { console.error(`scroll.js: polyline() needs two points or more, not ${JSON.stringify(pts)?.slice(0, 60)}`); pts = [[0, 0], [0, 0]]; }
  const cum = [0];
  for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  const L = cum[cum.length - 1] || 1;
  const at = u => { const d = clamp(u) * L; let i = 1; while (i < cum.length - 1 && cum[i] < d) i++;
    const t = (d - cum[i - 1]) / (cum[i] - cum[i - 1] || 1); return [lerp(pts[i - 1][0], pts[i][0], t), lerp(pts[i - 1][1], pts[i][1], t)]; };
  const stroke = (V, u0, u1, colour, width, a = 1, dash) => {
    if (a <= 0 || u1 <= u0) return;
    ctx.beginPath(); let [x, y] = at(u0); ctx.moveTo(V.sx(x), V.sy(y));
    for (let i = 0; i < pts.length; i++) { const u = cum[i] / L; if (u > u0 && u < u1) ctx.lineTo(V.sx(pts[i][0]), V.sy(pts[i][1])); }
    [x, y] = at(u1); ctx.lineTo(V.sx(x), V.sy(y));
    ctx.globalAlpha = a; ctx.strokeStyle = colour; ctx.lineWidth = width; ctx.setLineDash(dash || []); ctx.lineCap = 'round'; ctx.stroke();
    ctx.setLineDash([]); ctx.globalAlpha = 1;
  };
  return { at, stroke, length: L };
}
// 铺满一个框的图片（focus fx、fy：要使终留在视野里的图片点）
function cover(im, box, a = 1, fx = .5, fy = .5, scale = 1) {
  if (!ready(im) || a <= 0) return;
  const k = Math.max(box.w / im.naturalWidth, box.h / im.naturalHeight) * scale, w = im.naturalWidth * k, h = im.naturalHeight * k;
  ctx.globalAlpha = a; ctx.drawImage(im, box.x + (box.w - w) * fx, box.y + (box.h - h) * fy, w, h); ctx.globalAlpha = 1;
}
// 纸感场景：canvas 上的暗角是一层 CSS（.grain），由合成器混合，而不是 canvas 每帧重画一次全屏正片叠底。
// 它的不透明度取本帧屏幕上最强的纸感场景
let grainA = 0;
function paperTop(a) { grainA = Math.max(grainA, a); }

/* ---------- 一帧 ---------- */
let draw = null;
function render(P) {
  // 铺满每个设备像素的底色（cw x chh 可能落在像素中间，边缘只盖一半就会残留上一帧）
  ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.globalAlpha = 1;
  ctx.fillStyle = C.night; ctx.fillRect(0, 0, cv.width, cv.height);
  grainA = 0;
  toScreen();
  draw(P);
  if (GRAIN) GRAIN.style.opacity = grainA.toFixed(3);
}

/* ---------- 从滚动位置得到 P ---------- */
let tops = [], trig = 0, drawn = null, queued = false;
const bar = document.querySelector('.progress i');
function layout() {
  const r = cv.getBoundingClientRect();
  cw = r.width; chh = r.height;
  dpr = Math.min(window.devicePixelRatio || 1, 3);
  cv.width = Math.round(cw * dpr); cv.height = Math.round(chh * dpr);
  U = clamp(Math.min(cw, chh) / 100, 3.4, 7);
  trig = innerHeight * parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--trig'));
  tops = STEPS.map(s => s.getBoundingClientRect().top + scrollY);
  tops.push(tops[tops.length - 1] + STEPS[STEPS.length - 1].offsetHeight);
  drawn = null;
}
// 只从 scrollY 得到 P：顶部越过触发线的那个步骤，以及朝下一步走了多远
function progress() {
  const y = scrollY + trig;
  let k = -1;
  for (let i = 0; i < STEPS.length; i++) if (tops[i] <= y) k = i;
  if (k < 0) return 0;
  const f = clamp((y - tops[k]) / (tops[k + 1] - tops[k]));
  return reduced.matches ? k + 1 : k + f;   // 减少动态效果：每一步直接显示完成后的画面
}
function frame() {
  queued = false;
  const P = progress(), key = P.toFixed(4) + '|' + cw + 'x' + chh;
  if (key === drawn) return;
  const t0 = performance.now();
  render(P);
  drawn = key;
  FT.push(performance.now() - t0);
  if (FT.length > 600) FT.shift();
  if (bar) bar.style.transform = `scaleX(${P / STEPS.length})`;
  document.documentElement.dataset.p = P.toFixed(4);
}
function schedule() { if (draw && !queued) { queued = true; requestAnimationFrame(frame); } }
const FT = [];   // 渲染时间，毫秒
window.scrollyStats = () => { const s = [...FT].sort((a, b) => a - b); return { n: s.length, median: s[s.length >> 1], p95: s[Math.floor(s.length * .95)], max: s[s.length - 1] }; };
window.scrollyP = () => progress();
window.scrollyRender = P => { render(P); drawn = null; };
window.scrollySteps = () => STEPS.map(s => s.dataset.key);

// 页面脚本只交接一次绘制函数；此后页面开始绘制。
function scrollStory(f) {
  if (draw) return console.error('scroll.js: scrollStory() was called twice: the second drawing is ignored');
  draw = f;
  readStyle(); layout(); schedule();
}
addEventListener('scroll', schedule, { passive: true });
addEventListener('resize', () => { layout(); schedule(); });
reduced.addEventListener('change', () => { drawn = null; schedule(); });
new ResizeObserver(() => { layout(); schedule(); }).observe(document.body);
document.fonts.ready.then(() => { layout(); drawn = null; schedule(); });
addEventListener('load', () => { if (!draw) console.error('scroll.js: the page never called scrollStory(draw): nothing is drawn'); });
readStyle(); layout();
