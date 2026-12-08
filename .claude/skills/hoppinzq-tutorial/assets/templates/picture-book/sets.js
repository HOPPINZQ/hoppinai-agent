// 纸质布景，画一次并烘焙成位图：uv run --with playwright --with pillow python SKILL/scripts/bake_sets.py
//   books/<book>/art/sets.js site/<book>
// 纸张滤镜太重，不能每帧都跑在大图层上。每个布景是一个函数，返回从后到前的图层列表：
// {name, k, box: [x, y, w, h]（世界像素）, scale, svg, soft?}。
//   k      视差：1 随纸偶所在平面移动，小于 1 更远（镜头横移时滑得少些）。
//   scale  每世界像素对应的位图像素（1600 x 900 的画框用 1.2 就够；特写占满的图层要调大）。
//   soft   为 false 时跳过模糊的 -soft 副本（用于小的前景纸片）；近景浅景深时镜头会换用该副本。
//   stage  为 true：纸偶站在该图层前方（paperCam 默认的 `after`）。
// 没有 stage 标记时，纸偶站在第一个 k = 1 的图层（下面的 'floor'）上、并位于它前方；它之后的图层会遮住纸偶
// （桌子）。纸偶若应该更靠前，就给另一个图层加标记，例如站在一棵树前，而树又在河岸前，水和近岸仍盖在纸偶上。
// 给图层比 1600 x 900 画框更大的范围（这里是 -100 … 1700），横移或晃动时就不会看到它的边缘。
// 这些草图本身就是一种成品外观（免费），也是图像模型重绘时的构图参考：
// 烘焙一张，把图片作为参考交给 paint.py，再用 painted.py 把结果放进来。
const DEFS = `<defs>
  <filter id="paper" x="-15%" y="-15%" width="130%" height="135%" color-interpolation-filters="sRGB">
    <feTurbulence type="fractalNoise" baseFrequency="0.035" numOctaves="2" seed="3" result="warp"/>
    <feDisplacementMap in="SourceGraphic" in2="warp" scale="3.5" xChannelSelector="R" yChannelSelector="G" result="cut"/>
    <feTurbulence type="fractalNoise" baseFrequency="0.75" numOctaves="3" seed="7" result="fib"/>
    <feColorMatrix in="fib" type="matrix" values="0 0 0 0 .25  0 0 0 0 .17  0 0 0 0 .08  .5 0 0 0 -.14" result="tint"/>
    <feComposite in="tint" in2="cut" operator="in" result="grain"/>
    <feMerge result="tex"><feMergeNode in="cut"/><feMergeNode in="grain"/></feMerge>
    <feDropShadow in="tex" dx="2.5" dy="3.5" stdDeviation="2.2" flood-color="#2a1608" flood-opacity=".38"/>
  </filter>
  <filter id="paperBig" x="-5%" y="-10%" width="110%" height="125%" color-interpolation-filters="sRGB">
    <feTurbulence type="fractalNoise" baseFrequency="0.02" numOctaves="2" seed="5" result="warp"/>
    <feDisplacementMap in="SourceGraphic" in2="warp" scale="5" xChannelSelector="R" yChannelSelector="G" result="cut"/>
    <feTurbulence type="fractalNoise" baseFrequency="0.7" numOctaves="3" seed="11" result="fib"/>
    <feColorMatrix in="fib" type="matrix" values="0 0 0 0 .25  0 0 0 0 .17  0 0 0 0 .08  .5 0 0 0 -.15" result="tint"/>
    <feComposite in="tint" in2="cut" operator="in" result="grain"/>
    <feMerge result="tex"><feMergeNode in="cut"/><feMergeNode in="grain"/></feMerge>
    <feDropShadow in="tex" dx="4" dy="6" stdDeviation="5" flood-color="#2a1608" flood-opacity=".32"/>
  </filter>
</defs>`;
// 把形状包进纸张滤镜：纸片用 'paper'，大块平面用 'paperBig'。
const P = (body, f = 'paper') => `<g filter="url(#${f})">${body}</g>`;
const win = (x, y, w, h, glass = '#9cc6de', frame = '#f4f1ea') => `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${glass}"/><path d="M${x},${y} h${w} v${h} h${-w} Z M${x + w / 2},${y} v${h}" fill="none" stroke="${frame}" stroke-width="6"/>`;

// 一个房间：带窗户和一幅画的后墙、地板，以及纸偶前方的一张桌子。
function room() {
  const wall = P(`<rect x="-100" y="-60" width="1800" height="800" fill="#f3ecd9"/>`, 'paperBig')
    + P(`${win(1100, 140, 260, 300)}<path d="M1090,130 h280 v320 h-280 Z" fill="none" stroke="#c9bfa6" stroke-width="10"/>`)
    + P(`<rect x="300" y="170" width="260" height="170" fill="#7ec0e0"/><path d="M300,340 l70,-90 l60,60 l50,-70 l80,100 Z" fill="#6f9a6a"/><circle cx="480" cy="230" r="22" fill="#ffe08a"/>`);
  const floor = P(`<rect x="-100" y="700" width="1800" height="320" fill="#c69a64"/>${Array.from({ length: 8 }, (_, i) => `<path d="M-100,${730 + i * 36} h1800" stroke="#b78a55" stroke-width="3"/>`).join('')}`, 'paperBig');
  const table = P(`<rect x="1040" y="660" width="440" height="30" rx="6" fill="#8a5a36"/><rect x="1070" y="690" width="24" height="170" fill="#8a5a36"/><rect x="1430" y="690" width="24" height="170" fill="#8a5a36"/>
      <circle cx="1420" cy="636" r="26" fill="#e9dcc4"/><rect x="1400" y="610" width="40" height="8" fill="#c8322f"/>`);
  return [
    { name: 'wall', k: .85, box: [-100, -60, 1800, 800], scale: 1.2, svg: wall },
    { name: 'floor', k: 1, box: [-100, 690, 1800, 330], scale: 1.2, svg: floor },
    { name: 'table', k: 1, box: [1000, 590, 520, 290], scale: 1.5, soft: false, svg: table },
  ];
}

const SETS = { room };
if (typeof window !== 'undefined') window.SETS = SETS, window.SET_DEFS = DEFS;
