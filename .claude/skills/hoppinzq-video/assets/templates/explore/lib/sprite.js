/* 行走的人物怎么画。页面只通过 figureSprite(id) 请求它：返回以 120 x 260 为基准的 SVG 标记，
   脚在 (60, feet)，面朝右（页面会镜像它来向左走），以及它的宽和高。
   示例画的是人物颜色的一张剪纸；书可以换成自己的画，或手绘抠图：
   `<image href="img/figures/${id}.webp" x=... y=... width=... height=...>`（The Map Redrawn 就是这么做的）。 */
'use strict';
window.figureSprite = id => {
  const c = PEOPLE[id].color, ink = '#2a2520', skin = '#e9c9a8';
  const markup = `<g stroke="${ink}" stroke-width="3" stroke-linejoin="round">
    <path d="M48,180 L44,248 L58,248 L60,196 L62,248 L76,248 L72,180Z" fill="${ink}"/>
    <path d="M38,92 Q60,80 82,92 L90,188 Q60,198 30,188Z" fill="${c}"/>
    <path d="M38,98 L24,160 L34,163 L46,120Z M82,98 L96,160 L86,163 L74,120Z" fill="${c}"/>
    <circle cx="60" cy="64" r="20" fill="${skin}"/>
    <path d="M36,50 L84,50 L76,44 L72,24 L48,24 L44,44Z" fill="${ink}"/>
  </g>`;
  return { markup, feet: 252, width: 76, height: 230 };
};
