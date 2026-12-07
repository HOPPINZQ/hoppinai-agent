// hoppinzq-video 黏土套件，页面侧：claykit.py 在 Blender 里渲染出的图片。在 engine.js 与清单
// （../img/clay/clay.js，window.CLAY）之后加载。底板（plate，不含运动部件的布景）与 sprite（一个运动部件连同
// 它的影子，放在透明底片上）都用 clImg；条带（strip：一个车轮或球在 N 个角度下，或行走者的 N 个姿势，横向并排）
// 用 clStrip。页面在 beat 时钟上移动它们。正交投影保持尺寸；请让 sprite 的灯光、景深与承接影子的地面
// 沿它的路径都合适（references/core/clay.md）。标签仍然以 SVG 叠在它们之上。
'use strict';
const CL = window.CLAY, CLI = CL.img;
const clSrc = name => `${CL.base || '../img/clay/'}${name}.webp`;   // 清单说明它在哪里（claykit.py 写出 CLAY.base）
const clOf = name => CLI[name] || (() => { throw new Error(`clay.js: no picture '${name}' in the manifest (render it with the scene's --only ${name})`); })();
const clLoaded = new Map();
function clayReady(names = Object.keys(CLI)) {
  return Promise.all(names.map(name => {
    clOf(name);
    if (!clLoaded.has(name)) {
      const im = new Image(); im.src = clSrc(name);
      clLoaded.set(name, im.decode().catch(() => { throw new Error(`clay.js: ${clSrc(name)} did not load or decode; render it again or check the manifest folder`); }));
    }
    return clLoaded.get(name);
  }));
}

// 图片解码完成后启动页面。在此之前点击与按键都在 window 处被截住（链接仍可打开）：加载期间按下的开始
// 会被 boot 的 seek(0) 撤销，留下封面消失、课程暂停的状态。
function clayBoot(names) {
  const hold = e => e.stopImmediatePropagation(), types = ['click', 'keydown'];
  for (const t of types) addEventListener(t, hold, true);
  return Promise.resolve(names).then(clayReady).finally(() => { for (const t of types) removeEventListener(t, hold, true); }).then(boot);   // a failed decode frees the keys (help still opens) but never boots
}

// 一块底板（放在它的页面位置），或按锚点放置的 sprite（车辆：车道中线在其中心下方；人物：脚）。
function clImg(p, name, o = {}) {
  const m = clOf(name), g = G(p, o);
  mk('image', { href: clSrc(name), x: m.x, y: m.y, width: m.w, height: m.h }, g);
  return g;
}
// 一条条带：在窗口中显示 n 帧里的第 k 帧（车轮与球靠显示下一个角度来转动）。
function clStrip(p, name, o = {}) {
  const m = clOf(name), g = G(p, o);
  const v = mk('svg', { x: m.x, y: m.y, width: m.w, height: m.h, viewBox: `0 0 ${m.w} ${m.h}` }, g);
  mk('image', { href: clSrc(name), width: m.w * m.n, height: m.h }, v);
  g._k = 0; g._n = m.n; g._r = m.r;
  g._frame = k => { k = ((k % m.n) + m.n) % m.n; if (k !== g._k) v.setAttribute('viewBox', `${(g._k = k) * m.w} 0 ${m.w} ${m.h}`); };
  return g;
}
// 滚动半径为 r 的东西向右滚过 `dist` px 后应取的帧：n 个角度中最接近的那个。
// 行走者：clStrip 的帧取 round(dist / step * n)，step 是它在清单里的 stride_length（clayprops.py）。
const clTurn = (s, dist, r = s._r, lead = 0) => s._frame(Math.round(dist / r / (2 * Math.PI) * s._n) + lead);
// 能承载文字的道具（clayprops.board：黑板、钉住的卡片），按它的脚放在 (x, y)。返回它的 group，以及它板面的
// 页面矩形，供文字排版。
function clBoard(p, name, x, y, o = {}) {
  const g = clImg(p, name, { x, y, ...o }), [x0, y0, x1, y1] = clOf(name).panel;
  return { g, x0: x + x0, y0: y + y0, x1: x + x1, y1: y + y1, cx: x + (x0 + x1) / 2, cy: y + (y0 + y1) / 2 };
}
