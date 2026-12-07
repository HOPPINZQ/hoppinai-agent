/* 地图讲述的故事：谁在走、有哪些地点，以及每年每个人物的一张卡片。示例：加里波第与加富尔，
   1859-1861，用我们自己的话写成。请整体替换；保留这些结构。
   PLACES[key]: [标签, 经度, 纬度, 标签所在侧（r、l、t、b）, 是否在图外？]：图外的地点（true）是保持在
   画框内的标记，用于流亡在外的人。YEARS：每年一项，年份连续，每个人物一张卡片：
   route，离开上一年所在之处后这一年走过的地方（最后一个就是他们站立的位置 `at`）；
   place，卡片标题；text，卡片正文（以及它的片段：'<year>-<person>'）；gone: true，从这一年起不在图上。
   PLACE_CARDS[key]：可点击的地点：{ text, title?, from?, to?（显示的年份区间）, pic? }；它的片段是
   'place-<key>'。RENAMED: { key: [year, other key] }：同一地点从某年起改用新名字。WORDS：页面自己的
   文字，用书的语言（explore.js 列出了这些键）。 */
'use strict';
const INTRO = {
  title: '意大利的诞生', sub: '意大利 1859–1861',
  text: '1859 年，意大利分成七个邦国。地图逐年播放发生的事；随后加里波第与加富尔走到那一年把他们带到的地方。点击其中一人，听他那一年的事；点击带环的城市，听它的故事。',
};

const PEOPLE = {
  garibaldi: { name: '朱塞佩·加里波第', short: '加里波第', color: '#b2352a' },
  cavour: { name: '卡米洛·本索，加富尔伯爵', short: '加富尔', color: '#2f5878' },
};

const PLACES = {
  turin: ['都灵', 7.69, 45.07, 'l'], leri: ['莱里', 8.30, 45.25, 'b'], varese: ['瓦雷泽', 8.83, 45.82, 't'], como: ['科莫', 9.08, 45.81, 'r'],
  genoa: ['热那亚', 8.93, 44.41, 'b'], caprera: ['卡普雷拉', 9.47, 41.21, 'r'], marsala: ['马尔萨拉', 12.44, 37.80, 'l'],
  palermo: ['巴勒莫', 13.36, 38.12, 't'], naples: ['那不勒斯', 14.27, 40.85, 'r'], teano: ['泰阿诺', 14.07, 41.25, 't'], rome: ['罗马', 12.50, 41.90, 'l'],
};

const START = { garibaldi: 'caprera', cavour: 'turin' };

const YEARS = {
  1859: {
    garibaldi: { route: ['varese', 'como'], at: 'como', place: '瓦雷泽与科莫', text: '五月，他率阿尔卑斯猎人越过提契诺河，在瓦雷泽与圣费尔莫击败奥地利人。这一年在科莫附近结束。' },
    cavour: { route: ['leri'], at: 'leri', place: '莱里', text: '这场战争由他促成，法国与他并肩作战。当和约把威尼斯留给奥地利，他愤而辞职，回到莱里的农场。' },
  },
  1860: {
    garibaldi: { route: ['genoa', 'marsala', 'palermo', 'naples', 'teano', 'caprera'], at: 'caprera', place: '从热那亚到泰阿诺', text: '一千名志愿军从热那亚出海。西西里陷落，接着是那不勒斯。在泰阿诺，他把南方交给国王，然后带着一袋种子回到卡普雷拉。' },
    cavour: { route: ['turin'], at: 'turin', place: '都灵', text: '一月重返内阁。他拿加里波第的出生地尼斯换取法国的支持，并在加里波第抵达罗马之前把军队派往南方。' },
  },
  1861: {
    garibaldi: { route: ['turin', 'caprera'], at: 'caprera', place: '都灵，然后卡普雷拉', text: '四月，他穿着红衫来到议会，指责加富尔卖掉了他的城市。然后他回到自己的小岛。' },
    cavour: { route: [], at: 'turin', gone: true, place: '都灵', text: '意大利有了议会和国王。6 月 6 日，他在都灵去世，享年五十岁。罗马还不是意大利的。' },
  },
};

const PLACE_CARDS = {
  turin: { text: '撒丁王国的首都，1861 年起也是意大利的首都，直到 1865 年政府迁往佛罗伦萨。' },
  naples: { text: '意大利最大的城市，两西西里王国的首都，直到 1860 年 9 月它的国王出走加埃塔。' },
  rome: { title: '罗马', text: '教皇的城市，由法国军队守卫。1870 年它加入意大利，1871 年成为首都。' },
};