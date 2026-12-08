/* 地图是什么，以及它依次经过哪些 state。示例：1859-1861 年的意大利，按今天的省份绘制
   （Natural Earth，公有领域，由 topo.py 生成），所以这里的每条旧边界都是最接近的现代边界。请整体替换。

   ATLAS：地图文件与显示方式（每个键都可以省略）：
     topo       TopoJSON 文件（topo.py 生成）                              默认 'data/map.topo.json'
     areas      state 用来分组的对象                                      默认 'areas'
     regions    事件 glow 点亮的对象，regionKey 是它的名字键               默认 'regions'、'name'
     lambert    [lat1, lat2, lat0, lon0]，文件未写投影时使用（topo.py 会写）
     rotate     [宽屏上的角度, 竖屏手机上的角度]，顺时针                   默认 [0, 0]
     frame      全图视图要容纳的 [lon, lat] 点                            默认 PLACES 里的每个地点
     rough, coastCell   相机移动时绘制的粗略形状，用文件单位（默认约 1 km、2 km 小岛、50 km 网格）
   STATES，按顺序：每一项说明每个区域（d：它在文件里的属性，这里是 name、region、adm0_a3）如何分组。
   group(d) 返回 { key, name, color?, kind? }；key 相同的区域合成一个形状，内部不画线。不写 color 时，
   页面会从该 state 的调色板中选一个与邻组不同的颜色。其他键：label（年份下方）、note（再下面一行小字）、
   palette（PALETTES 里的名字）、provinceLines（连大区线也画）、lines（0 到 1：全图视图下边界显示的强度；
   默认只有不超过 120 个 group 的 state 才显示）。事件用 { state: id } 把地图切到一个 state（lib/events.js）。 */
'use strict';
const ATLAS = { frame: [[6.6, 45.0], [13.8, 46.6], [18.5, 40.1], [15.6, 37.9], [12.4, 37.8], [8.2, 39.0], [7.3, 43.8]] };

// 未指定颜色的 group 所用的颜色：第一个调色板是默认值
const PALETTES = {
  states: ['#d3a88f', '#a2b7b2', '#cdc597', '#b9aabb', '#a9bb98', '#97aac0', '#d8b682', '#cba0a0'],
};
// 若一个 group 的所有区域共享同一个 `kind`（由 group 返回），就用这里的颜色
const KIND_COLOR = { abroad: '#d9d2c1' };

const IT = d => d.adm0_a3 === 'ITA' || d.adm0_a3 === 'SMR' || d.adm0_a3 === 'VAT';
const ROMAGNA = ['Bologna', 'Ferrara', 'Ravenna', 'Forlì-Cesena', 'Rimini'];
const SARDINIA = { key: 'sardinia', name: '撒丁王国', color: '#c98d6d' };
const AUSTRIA = { key: 'austria', name: '奥地利帝国', color: '#a9b4bd' };
const FRANCE = { key: 'FRA', name: '法国', kind: 'abroad' };
// 1859 年春的意大利，按大区
function before(d) {
  if (d.adm0_a3 === 'SMR') return { key: 'SMR', name: '圣马力诺', color: '#e4d6a8' };
  if (d.adm0_a3 === 'AUT') return AUSTRIA;
  if (['Savoie', 'Haute-Savoie', 'Alpes-Maritimes'].includes(d.name)) return SARDINIA;   // 萨伏依与尼斯，1860 年之前属撒丁
  if (!IT(d)) return d.adm0_a3 === 'FRA' ? FRANCE : { key: d.adm0_a3, name: d.adm0_a3 === 'CHE' ? '瑞士' : d.adm0_a3, kind: 'abroad' };
  if (['Piemonte', "Valle d'Aosta", 'Liguria', 'Sardegna'].includes(d.region)) return SARDINIA;
  if (['Lombardia', 'Veneto', 'Friuli-Venezia Giulia', 'Trentino-Alto Adige'].includes(d.region)) return AUSTRIA;
  if (d.region === 'Toscana') return { key: 'tuscany', name: '托斯卡纳大公国' };
  if (d.region === 'Emilia-Romagna') return ROMAGNA.includes(d.name) ? { key: 'papal', name: '教皇国' } : { key: 'duchies', name: '帕尔马与摩德纳' };
  if (['Lazio', 'Umbria', 'Marche'].includes(d.region) || d.adm0_a3 === 'VAT') return { key: 'papal', name: '教皇国' };
  return { key: 'sicilies', name: '两西西里王国' };
}
const into = (to, test) => d => (test(d) ? to : before(d));

const STATES = [
  { id: 'italy-1859', label: '1859 年春的意大利', note: '旧边界沿今天的省份绘制。', group: before },
  { id: 'villafranca', label: '1859 年 7 月，维拉弗兰卡之后', note: '伦巴第归撒丁，曼托瓦仍属奥地利。',
    group: into(SARDINIA, d => d.region === 'Lombardia' && d.name !== 'Mantova') },
  { id: 'annexations', label: '1860 年 3 月：中部投票加入', note: '尼斯与萨伏依归法国。',
    group: d => (['Savoie', 'Haute-Savoie', 'Alpes-Maritimes'].includes(d.name) ? FRANCE
      : (d.region === 'Lombardia' && d.name !== 'Mantova') || d.region === 'Toscana' || d.region === 'Emilia-Romagna' ? SARDINIA : before(d)) },
  { id: 'south', label: '1860 年 11 月：南方与马尔凯', note: '罗马与威尼斯仍在王国之外。',
    group: d => (['Savoie', 'Haute-Savoie', 'Alpes-Maritimes'].includes(d.name) ? FRANCE
      : IT(d) && d.adm0_a3 !== 'SMR' && d.adm0_a3 !== 'VAT' && d.region !== 'Lazio' && !['Lombardia', 'Veneto', 'Friuli-Venezia Giulia', 'Trentino-Alto Adige'].includes(d.region)
        || (d.region === 'Lombardia' && d.name !== 'Mantova') ? SARDINIA : before(d)) },
];
// 1861 年 3 月 17 日：同一片土地，如今是意大利王国
STATES.push({ ...STATES[3], id: 'italy-1861', label: '意大利王国，1861 年 3 月', note: '罗马与威尼斯仍在王国之外。',
  group: d => { const g = STATES[3].group(d); return g === SARDINIA ? { ...SARDINIA, key: 'italy', name: '意大利王国' } : g; } });
