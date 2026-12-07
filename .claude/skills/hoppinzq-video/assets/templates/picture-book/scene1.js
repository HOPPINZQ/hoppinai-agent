/* scene1.js — 影片的一个场景 = 一拍：一套布景、三个纸偶、一条拼接配音、一个音效，以及"听一听、找一找"
   要问的东西。复制成 scene2.js……并在 chapter.html 里列出。场景是时间的纯函数：stopClock 每 12 fps 一帧用 q
   （这一拍的时钟）调用一次绘制，所以暂停、拖动进度和 ?beat=N&t=S 显示的都是观众会看到的同一帧。
   用 cam.cut(view, t0) 切换镜头，用 cam.to(view, t0, dur) 移动镜头；给说话者的特写是切镜，不是推近。
   先构建场景的图片（在 stopClock 之外），再为每一帧摆好每个纸偶。 */
'use strict';
const PRE1 = 1.0;   // 第一个词之前留给画面的秒数（这一拍的 `pre`）
let THINGS1 = [];   // 这张画面里可以点的东西，每次构建场景时填入；这一拍的 findWords 会读它

function scene1(p, D, m) {
  const cam = paperCam(p, 'room');                       // 用 img/sets/sets.js 里的布景 'room'；纸偶放进 cam.stage
  cam.cut({ x: 800, y: 450, z: 1 }, 0).to({ x: 860, y: 470, z: 1.12 }, 1, 9);   // 缓慢推近
  const kid = kidPuppet(cam.stage, { coat: '#c94a3c', stripe: '#c94a3c' });
  const dad = kidPuppet(cam.stage, { coat: '#3e7fc4', stripe: '#f4f1ea' });
  const cat = catPuppet(cam.stage);                      // 四足骨架（cast.js 第 3 节）
  // 场景之后的"听一听、找一找"（chapter.html 的 FIND1）：小孩可能点的每样东西都会说出名字
  // （audio/en/w-<word>.mp3），所以背景里的人物也要列上，不只是被问到的那些。
  THINGS1 = [{ g: cat.g, word: 'cat' }, { g: dad.g, word: 'dad' }, { g: kid.g, word: 'kid' }];
  sfx('scene1', 0, 'room', .4, { loop: true });          // 铺底：室内环境声反复铺到场景结束，
                                                         // 也贯穿找一找的等待（films/effects-and-music.md）
  sfx('scene1', .3, 'knock');                            // audio/sfx/knock.mp3（SKILL/scripts/sfx.py）
  const enter = clipAt('scene1', PRE1, 's02');           // 小孩第一句台词开始的时间
  // 台词里的词：m('line.mark') 是该行 [[mark]] 在拍时钟上的时间（pre 与该行在拼接片段里的位置都已算入：
  // 再给它加 clipAt 会让动作晚一个该行的起点）
  const come = m('s02b.open');                           // 爸爸在"进来"处招手让小孩进来
  // 小孩从左边迈步进来，脚有落点（spStep，cast.js）：整步（每步 2/3 秒）在台词前刚好结束于 x 580；
  // x 由步幅总距离推出，所以脚不会打滑
  const STEP = 2 / 3, steps = Math.max(0, Math.floor((enter - .2) / STEP)), far = spStep(steps * STEP).d;
  // 猫走在小孩前面，停在他脚边：route 给出 x 和让爪子落地的距离 d
  const CAT = [[0, -160], [Math.max(1, enter - .4), 330]];

  stopClock(D, (q, f) => {
    cam.apply(q, f);
    const w = spStep(Math.min(Math.floor(q * 6) / 6, steps * STEP));   // 像其他东西一样按两帧一拍
    kid.pose({ x: 580 - .95 * (far - w.d), y: 800, s: .95, look: .6, mouth: lips(q, 'scene1', PRE1, 's02', 's03'),
               legL: w.legL, legR: w.legR, bob: w.drop, shut: blinking(q, [2.4, 6.1]) }, f);
    const r = route(q, CAT, 1.3);
    cat.pose({ x: r.x, y: 800, s: 1.3, d: r.d, stand: r.stand, tail: 10 * Math.sin(q * 2), look: q > enter ? 1 : 0,
               shut: blinking(q, [3.0, 7.2]) }, f);
    dad.pose({ x: 1250, y: 800, s: 1, look: -.6, mouth: lips(q, 'scene1', PRE1, 's02b'), brow: q > enter ? -.3 : 0,
               armL: tween(q, come, .4, 0, 70) - tween(q, come + 1.2, .5, 0, 70),
               shut: blinking(q, [3.3]) }, f);
  });
}
