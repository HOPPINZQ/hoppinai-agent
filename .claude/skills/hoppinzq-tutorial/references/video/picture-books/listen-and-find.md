# 听音找物：绘本片里的找东西游戏

片子里的一处停点：角色一次要一样东西（"Can you find the bird? Touch it!"），孩子点中它，它就跳一下，用大字显示 **bird** 并念出来。《The Little Horse Crosses the River》停两次（河边、磨坊），《Little Red Riding Hood》停一次（草地上，狼走之后）。它是给谁看的，见 [stories.md](stories.md)。每个停点都是片中的一次暂停，所以每集一两个，放在故事歇口气的地方，绝不放在一个笑话的节奏里。

**词。** 要问的三四样东西，加上孩子在那张图里能看到的其他每一样东西也列出来，因为孩子会点吸引眼睛的东西：一共六到八个具体名词，是孩子大概半懂的东西（tree、flower、basket、bird、butterfly、sun）。每一样都该是一个完整的东西，画得和其他东西清楚分开，这样孩子找得到，词也明明白白属于它；小到找不到的部位（外套的扣子）或一个概念（*quiet*）都没有可指的东西。词就是整堂课：不翻译，除问句之外不加句子。这一幕的旁白是一句旁白者口吻的话，告诉孩子要做什么（"Help her look! Listen, and touch what she asks for."）；然后角色开口。

**这一幕。** 它是一个 `ask` 幕，ask 是 `findWords(things, asks, done)`，所以这一章是一部带问题的片子：`CHAPTER` 里的 `film: true` 保留它的音乐和音效，`questionKeys: false` 把课文片的题目键挡在帮助之外（[core/engine.md](../core/engine.md)）；套件的 `chapter.html` 两者都有。场景每次构建画面时填入这些 things；`g` 是孩子点的东西：一个人偶的 `g`、一个 `prop()`，或者，对于画进烘烤布景里的东西，盖在它上面的透明形状（一个矩形，或沿不规则轮廓描出的路径，比如一条弯弯曲曲的小路或一个池塘）。asks 是有顺序的，找到最后一个会引出下一场（小马最后一个问的是牛，下一场以 "There's Uncle Ox!" 开场）：

```js
let MEADOW = [];   // the things, filled by scene4w
function scene4w(p, D) {
  const cam = paperCam(p, 'meadow');
  const tree = mk('rect', { x: 90, y: 120, width: 260, height: 560, fill: 'transparent' }, cam.stage);   // painted into the set
  const basket = prop(cam.stage, BASKET), red = kidPuppet(cam.stage, { coat: '#c94a3c' });
  MEADOW = [{ g: basket, word: 'basket', side: 'right' }, { g: tree, word: 'tree' }, { g: red.g, word: 'Red Riding Hood', clip: 'q-me', talk: true }];
  stopClock(D, (q, f) => {
    cam.apply(q, f);
    tf(basket, 'translate(640 700)');
    // in the game (q > D) she says the lines findWords gives her, and blinks only between them
    red.pose({ x: 900, y: 800, mouth: q > D ? findMouth() : 'X', shut: !FIND.saying && q % 4 > 3.85 }, f);
  });
}
// in BEATS:
const FIND_MEADOW = [{ word: 'tree', clip: 'q-tree' }, { word: 'basket', clip: 'q-basket' }];
['scene4w', 'In the meadow', (m, D) => scene4w(panel(0), D), { lead: false, pre: PRE4W, ask: done => findWords(MEADOW, FIND_MEADOW, done), video: false }],
```

旁白结束后，角色要第一样东西。每样东西都回应点击，命中框至少 120 px 见方（孩子在手机上的手指；更小的框会压在大框上面），并且每一帧跟着它的东西走，所以目标可以是一个走动的人偶或一只飞的鸟。点错的东西会跳一下，显示它的词并念出自己的名字，然后那个短问句再问一遍（"Where's the bird?"）；任何东西都不会被说成错。每次点错帮助更多：第二次时被问的东西会抖，从第三次起纸星星绕着它转；点空白会留下一圈涟漪，两次这样的点击算一次点错。点在问的东西框内任何地方都算找到，即使上面压着更小的东西。5 秒没有点击它会抖，如果 20 秒还没人找到，角色说 "Look! There it is!" 并算作找到，所以从不点击的孩子也不会卡住。找到的东西会跳一下、显示它的词、念出来并响一声；最后一个之后是夸奖，片子自己继续。新的点击会打断正在说的话，所以台词不会堆起来。Tab 或 ← → 用键盘到达这些东西，Enter 或 Space 点击；否则 Enter 跳过这个停点。当词会盖住孩子该看的东西时，给这样东西一个方向：`{ g: basket, word: 'basket', side: 'right' }`（或 `'left'`、`'above'`、`'below'`）。自带早期阅读字体的书在 `lib/book.css` 里设 `--word-font`。

**角色演它。** 页面等待时，场景的 `stopClock` 跑过这一幕的结尾（q > D），所以把每个人摆成 `q` 的函数，让它在那里继续活着：一次呼吸、每隔几秒眨眼、一只鸟沿树枝啄食。角色说话时，`FIND.saying` 指名 clip，`findMouth()` 给出这一帧的嘴；问的时候把眼睛转向孩子，等待时转向 `FIND.target`（被问的东西），之后一小段时间转向 `findSaw()`（刚找到的东西）。场景可以通过观察 `FIND.found` 对找到的东西做更多事：Red 的花飞进她的花束，草地里的任何一朵花都算作那朵花，因为场景把孩子点中的那一朵包进它交给 `findWords` 的同一个 `g`（`little-red-riding-hood/ch01/scene4w.js`）。跳和抖是 CSS 的 `translate` 属性，它会加到场景每一帧设置的 transform 上；场景通过父元素移动的东西可以复制它（`getComputedStyle(g).translate`，就像小马 `scene8.js` 里磨坊的轮子那样）。

**clips** 是普通旁白条目，和其他内容一起配音（`tts.py` 或 `eleven.py`），每条单独播放、不列进 `join.py` 的清单；用其他 clip 一起跑 `level.py`。东西的名字用旁白者口吻：`"w-bird": "bird"` 生成 `audio/<lang>/w-bird.mp3`（一样东西的 clip 是 `'w-' + 它的词`，小写，空格变连字符；`clip:` 可另指一条）。角色口吻：每个问句（问句的 `clip:`，"Can you find the bird? Touch it!"）、它的短问句重问（`r-bird`，"Where's the bird?"；`again:` 另指一条）、夸奖（`q-done`，"You found them all!"）、放弃的台词（`q-there`，"Look! There it is!"），以及角色被点击时自己的回答（`q-me`，"That's me!"，配 `talk: true`，所以嘴会动）。`findWords(things, asks, done, { end, there })` 可以另指夸奖和放弃的 clip（小马的河边停点以 `q-uncle` 结尾）。开着字幕时角色的台词按它们的时序上字幕，所以它们的条目和每个 clip 一样需要 cues。提示音是 `audio/sfx/chime.mp3`（`sfx.py chime`）。

**视频。** `export.py` 不会点击，游戏也不好看：把停点的幕设成 `video: false`，或用 `video: S` 保留它的引入台词并在那里剪断，视频就直接进下一场（[core/publish.md](../core/publish.md)）。

**像孩子那样检查它。** `?beat=N` 打开这一幕；播放它的旁白并等：旁白结束前什么都点不了。然后在浏览器里用鼠标和键盘玩游戏：点错的东西、空白、对的东西；错三次看看帮助怎么长起来；等一次放弃。每个词是否在它的东西旁边而不是压在它上面，每条 clip 是否出声，角色的嘴是否随台词动、眼睛是否看向该看的地方，夸奖之后片子是否继续？在一句台词中间跳出去再跳回来：不该留下框、词或字幕。`lint.py` 会点名缺失的 clip，页面会在控制台警告没有词的东西、不在舞台上或不在画面里的元素、加载不了的 clip 和它不认识的方向，`check.py` 会列出这些。
