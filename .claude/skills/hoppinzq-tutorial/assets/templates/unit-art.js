// 目录页各单元标题上的粉笔素描，每个单元一幅，用该单元的颜色画。
// 每一项是 viewBox 0 0 600 180 的 SVG 内部；左边约 200 px 留浅（窄屏时单元标题放在那里）。
// 类名在 lib/units.css 里定义：
//   d  单元滚入视野时自己画出来的笔画（--k 决定笔画的顺序）
//   t  淡入的文字或实心形状
//   a  比单元颜色更淡的粉笔白；faint 更淡
// 一幅素描画完可以加一个循环动作：给元素加上 lib/units.css 会动起来的类（swap-a、
// hop、orbit、ride、spin、tilt、breathe，……），或在 index.html 的 <style> 里加自己的
// .seen .unit-art .NAME 规则与关键帧。
'use strict';
(() => {
  let k = 0;
  const P = (d, cls = '', extra = '') => `<path class="d ${cls}" pathLength="1" style="--k:${k++}" d="${d}" ${extra}/>`;
  const Tx = (x, y, s, size = 24, cls = '', anchor = 'start') => `<text class="t ${cls}" style="--k:${k++}" x="${x}" y="${y}" font-size="${size}" text-anchor="${anchor}">${s}</text>`;
  const C = (cx, cy, r, cls = '') => `<circle class="d ${cls}" pathLength="1" style="--k:${k++}" cx="${cx}" cy="${cy}" r="${r}"/>`;
  const reset = s => { k = 0; return s; };

  window.UNIT_ART = [
    // 1 示例：一条数轴，一个点沿着它跳。
    reset(P('M228 130H572') + Array.from({ length: 7 }, (_, i) => P(`M${250 + i * 50} 122v16`, 'a')).join('') +
      `<circle class="t hop" r="8" fill="currentColor" stroke="none" style="--k:${k++};offset-path:path('M250 116Q275 84 300 116Q325 84 350 116Q375 84 400 116')"/>` +
      Tx(250, 60, '本单元的素描', 26) + C(530, 70, 24, 'a')),
  ];
})();