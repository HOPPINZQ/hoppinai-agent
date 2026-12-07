/* story.js：示例的画面，为故事的每一段提供一个场景函数，全部只用 P 绘制。
   换成书自己的版本：保留末尾的 scrollStory(P => …)，并让每个场景都用 at('key', f) 窗口来绘制，
   这样往回滚动会倒放故事，在任何滚动位置刷新也显示同一帧。 */
'use strict';
const SEA = '#bfcac6', LAND = '#ece3cd', LIT = '#e3d3b0', LINE = '#9a8a70';

// Natural Earth 的国家（img/geo-lite.js，由 geo.py 生成），每个一个 Path2D，再合成一条路径
const WORLD = geoPaths(GEO_LITE.lod[0]), ALL = new Path2D();
Object.values(WORLD).forEach(p => ALL.addPath(p));
// Natural Earth 中 pop_max 达一千万及以上的 populated places：名字、国家、经度、纬度、人口
const CITIES = [['Tokyo', 'JPN', 139.75, 35.69, 35676000], ['New York', 'USA', -73.98, 40.75, 19040000], ['Mexico City', 'MEX', -99.13, 19.44, 19028000],
  ['Mumbai', 'IND', 72.86, 19.02, 18978000], ['São Paulo', 'BRA', -46.63, -23.56, 18845000], ['Delhi', 'IND', 77.23, 28.67, 15926000],
  ['Shanghai', 'CHN', 121.43, 31.22, 14987000], ['Kolkata', 'IND', 88.32, 22.5, 14787000], ['Dhaka', 'BGD', 90.41, 23.73, 12797394],
  ['Buenos Aires', 'ARG', -58.4, -34.6, 12795000], ['Los Angeles', 'USA', -118.18, 33.99, 12500000], ['Karachi', 'PAK', 66.99, 24.87, 12130000],
  ['Cairo', 'EGY', 31.25, 30.05, 11893000], ['Rio de Janeiro', 'BRA', -43.23, -22.92, 11748000], ['Osaka', 'JPN', 135.46, 34.75, 11294000],
  ['Beijing', 'CHN', 116.39, 39.93, 11106000], ['Manila', 'PHL', 120.98, 14.61, 11100000], ['Moscow', 'RUS', 37.61, 55.75, 10452000],
  ['Istanbul', 'TUR', 29.01, 41.11, 10061000]];
const ASIA = new Set(['JPN', 'IND', 'CHN', 'BGD', 'PAK', 'PHL']), LEFT = new Set(['Osaka', 'Kolkata']);   // 标签放在圆点左侧，避开邻座的标签
const fmtM = n => (n / 1e4).toFixed(0) + ' 万';

// 把宽 w、高 h 度的范围放进 canvas 所需的半径（度），无论画布什么形状：手机的竖长画面
// 与桌面的宽画面会框住同样的国家
const fit = (w, h) => Math.max(w / 2 * Math.min(cw, chh) / cw, h / 2 * Math.min(cw, chh) / chh);
// 相机：先看整个世界，然后在那一步播放时俯冲到亚洲，并保持到结束
const CAM = () => [[at('world', 0), 12, -12, fit(360, 150)], [at('asia', .05), 12, -12, fit(360, 150)], [at('asia', .55), 104, -24, fit(92, 52)]];

function sceneMap(P) {
  const a = ramp(P, at('world', 0), at('world', .25)), [x, y, r] = cam(CAM(), P), V = view(full(), x, y, r), px = 1 / V.s;
  if (a <= 0) return V;
  ctx.globalAlpha = a; ctx.fillStyle = SEA; ctx.fillRect(0, 0, cw, chh);
  toWorld(V);
  ctx.fillStyle = LAND; ctx.fill(ALL);
  const lit = a * ramp(P, at('asia', .3), at('asia', .5));   // 名单里的亚洲国家，在相机抵达时亮起
  if (lit > 0) { ctx.globalAlpha = lit; ctx.fillStyle = LIT; for (const iso of ASIA) if (WORLD[iso]) ctx.fill(WORLD[iso]); }
  ctx.globalAlpha = a; ctx.strokeStyle = LINE; ctx.lineWidth = .9 * px; ctx.stroke(ALL);
  ctx.globalAlpha = 1; toScreen();
  paperTop(a);
  chip('NATURAL EARTH · 177 个国家', fs(3), fs(4.5), { size: 3.2, fill: C.paper, bg: C.ink, a: a * (1 - ramp(P, at('cities', 0), at('cities', .1))) });
  return V;
}

// 十九座城市，从大到小，每座一个圆、面积代表人口；俯冲时亚洲以外的城市变暗
function sceneCities(P, V) {
  const a = 1 - ramp(P, at('rank', .05), at('rank', .25));
  if (a <= 0) return;
  const k = Math.min(cw, chh) / 100, dim = ramp(P, at('asia', .2), at('asia', .45));
  let shown = 0;
  CITIES.forEach(([name, iso, lon, lat, pop], i) => {
    const o = ramp(P, at('cities', .1 + i * .035), at('cities', .14 + i * .035));
    if (o <= 0) return;
    shown++;
    const asia = ASIA.has(iso), r = k * 1.1 * Math.sqrt(pop / 1e7), oa = a * o * (asia ? 1 : 1 - .75 * dim);
    dot(V.sx(lon), V.sy(-lat), r, C.accent, oa * .55); ring(V.sx(lon), V.sy(-lat), r, C.accent, 1.5, oa);
  });
  chip(`${shown} 座人口达千万以上`, cw - fs(3), fs(4.5), { size: 3.2, align: 'right', a: a * ramp(P, at('cities', .05), at('cities', .12)) * (1 - dim) });
  // 俯冲时，亚洲的十座城市被标注出来并计数
  const la = a * ramp(P, at('asia', .5), at('asia', .65));
  if (la > 0) {
    for (const [name, iso, lon, lat] of CITIES) {
      if (ASIA.has(iso)) text(name.toUpperCase(), V.sx(lon) + (LEFT.has(name) ? -fs(2) : fs(2)), V.sy(-lat) + fs(1), { size: 2.6, spacing: .08, align: LEFT.has(name) ? 'right' : 'left', a: la });
    }
    chip('19 座中有 10 座在亚洲', cw - fs(3), fs(4.5), { size: 3.2, align: 'right', fill: C.paper, bg: C.ink, a: la });
  }
}

// 最大的十座做成条形，压在变暗的地图上：东京几乎是第二名的两倍
function sceneRank(P) {
  const a = ramp(P, at('rank', .05), at('rank', .25));
  if (a <= 0) return;
  veil(C.night, .88 * a);
  const top = CITIES.slice(0, 10), x0 = Math.min(cw * .34, fs(30)), w = cw - x0 - fs(20), y0 = chh * .16, h = (chh * .8 - y0) / top.length;
  top.forEach(([name, , , , pop], i) => {
    const g = ramp(P, at('rank', .2 + i * .03), at('rank', .4 + i * .03)), y = y0 + i * h;
    text(name, x0 - fs(1.5), y + h * .62, { size: 2.8, font: SERF, weight: 400, fill: C.paper, align: 'right', a });
    ctx.globalAlpha = a; ctx.fillStyle = i ? C.paper : C.accent; ctx.fillRect(x0, y + h * .2, w * pop / top[0][4] * g, h * .6); ctx.globalAlpha = 1;
  });
  text(fmtM(top[0][4]).toUpperCase(), x0 + w + fs(1), y0 + h * .62, { size: 2.8, fill: C.accent, a: a * ramp(P, at('rank', .4), at('rank', .5)) });
  text('整个城市群的人口', x0, chh * .1, { size: 2.8, spacing: .08, fill: C.paper, a });
}

scrollStory(P => {
  const V = sceneMap(P);
  sceneCities(P, V);
  sceneRank(P);
});
