# 引擎（lib/engine.js、lib/engine.css）

章节页加载引擎和它的 `audio/<lang>/timings.js`，定义 `CHAPTER`（不是 `en` 时要写 `language`：它决定音频目录）、绘图助手、`BEATS` 与题目，然后调 `boot()`。引擎提供舞台、绘图、时序、题型、导读与播放器；这份参考与代码签名不一致时，**以代码为准**。界面文字（按钮、帮助、封面、结束卡）跟着 `<html lang>`：英文、俄文、中文、日文、阿拉伯文都在引擎的 `TRANSLATIONS` 里；再加一种语言要在它和 `contents.js` 里各补一块。右起语言会把页面翻成右起，而舞台、播放器条与数学保持原序：见 [core/rtl.md](rtl.md)。

每本书在 `lib/` 里存一份共享引擎的副本（`engine.*`、`math.js`、`volume.*`、`contents.*`、`units.*`），所以它单独也能跑；副本不手改。引擎是上游仓库（或它的分支）的 `engine/` 目录，不属于本 skill：但**本 skill 已经把默认引擎内置在 `SKILL/engine/`**，`python3 SKILL/scripts/engine.py site` 会优先从那里同步进每本书；不在时才退回 `engine.py` 里 `DEFAULT` 指向的 release（`--check` 列出不一致的副本，`--from DIR|OWNER/REPO@REF` 指定别的来源；`engine.py --help`）。这份参考描述的就是那个默认 release：先确认这本书的副本已同步，再依赖下面任何一条；引擎的 bug 要在来源处修好再同步。书自己的设置写在 `lib/book.css`，由 `engine.css` import，永不被覆盖：数字与公式用 `--math-font`，封面另用进度键时写 `--progress-key`。

课文片的数学（`lib/math.js`、`M()` 里的数学部件、LaTeX）见 [lessons/maths.md](../lessons/maths.md)；题型与它们的 API（`quiz()`、卡片、判分）见 [lessons/questions.md](../lessons/questions.md)。片子里"读者动手"的段落用自己的 `ask`（[documentary.md](../films/documentary.md)）；绘本片的听音找物停点用 `findWords(things, asks, done)`（[listen-and-find.md](../picture-books/listen-and-find.md)）。

## 目录

- 舞台与状态：舞台、元素状态、调色板与板面颜色
- 绘图
- 时序：幕、标记、定格、长度
- 世界时钟与相机
- 性能（Firefox）
- 播放器：按键、全屏、带题目的片子、声音、字幕、进度
- 坑

## 舞台与状态

- 舞台是 SVG，`viewBox 0 0 1600 900`；动的东西都在 `#scene` 里。HTML 卡片放在 `#ui`，同一套坐标。`SW` 与 `SH` 是舞台尺寸（CSS 的 `--sw`、`--sh`），`<html data-stage="portrait">` 把竖屏短视频换成 900 × 1600（见 [shorts.md](../films/shorts.md)）。
- 每个会动的元素都带一个状态对象，由 `render()` 写进 DOM：`x y`（平移）、`s`（缩放）、`r`（旋转，角度）、`o`（不透明度）、`d`（描边画出比例 0–1）、`a_<属性>`（数值属性，如 `'a_stroke-width'`）、`c_<属性>`（十六进制颜色）。要做补间就必须先给它起始值；没有起始值的 `a_`/`c_` 键从元素当前属性出发。`o` 不会从 `opacity` 属性读：第一次 `put` 或补间会用 `o`（不写就是 1）盖掉它，所以透明度要写成 `o`（`path(p, d, attrs, { o: .7 })`、`put(e, { o: 0 })`）。补间里出现别的键（`opacity`、`fill`）不起作用，两种情况页面各报一次名。
- 缩放与旋转绕元素自己的原点：围绕 (0,0) 画，用 `x/y` 摆放。
- `S` 存跨幕共享的对象（`S.panel`、`S.line` …）。`reset()` 会清空它，所以后面的幕要用的东西必须放在 `S` 上。
- 调色板 `COL`：`chalk dim faint task good bad board`，另外六个色相是课文片赋予含义的（见 [lessons/maths.md](../lessons/maths.md)）。字体：`UI`（正文）、`MATH`（数字与公式：默认衬线，除非书的 `--math-font` 另有指定）。
- **板面颜色**。板面与墨色是 `engine.css` 顶部那套（`--page --board --panel --edge --chalk --dim --faint --task --quiz --good --bad`，彩色按钮上的文字用 `--on-fill`，舞台四周暗角用 `--vignette`，其余深浅色用 `--rule --track --track-ask --bar-edge --hover --veil`）。书在 `lib/book.css` 的普通 `:root` 下重定义它们（那里有注释版示例，含深浅色）；舞台、卡片、播放器条与 `COL.chalk … COL.board` 都跟着走：`COL` 把它们读回 `#rrggbb`，缺哪项就保留深板面的默认值。新色板要在"有题卡 + 开着字幕"的画面上检查（`?beat=N&t=S`），不要只看图。`site/physics-notebook/` 就是这样做出来的浅底书（`lib/book.css`、`lib/notebook.js`）。

## 绘图

| 函数 | 用途 |
| --- | --- |
| `G(parent, {x,y,s,r,o})` | 分组 |
| `mk(tag, attrs, parent)` | 任取原生 SVG 元素（`'rect'`、`'circle'`、`'image'`、`'foreignObject'` …）带属性；在被 `put` 或补间给状态之前它不带状态 |
| `put(e, {x,y,s,r,o,…})` | 立即设定元素状态，不做补间（用来摆放围绕自身原点画的件） |
| `path(parent, d, attrs, {d:0})` | 路径；`{d: 0}` 表示可以随后用 `draw()` 画出来。`attrs` 里的 `transform` 会一直保持，直到状态挪动该元素（`x y s r`），此后 transform 归状态所有：又摆又动的形状要放进一个 `G()` |
| `T(parent, str, {x,y,size,fill,font,weight,anchor,o})` | 文字 |
| `panel(t0)` | 淡掉当前场景组并起一个新的；画面会变的幕，开头就调它 |
| `header(p, str, t0, x, y)` | 画面上方一小行暗色标题（横屏默认在 1000, 170） |

## 时序

```js
['idea', '短标题', (m, D) => {
  const p = panel(0);
  draw(path(p, 'M100 600H1500', { stroke: COL.chalk, 'stroke-width': 3 }, { d: 0 }), .2, .8);
  show(T(p, '一个标签', { x: 800, y: 560, o: 0 }), m('label', .3));   // [[label]] 那个词开始后的 .3 秒
}, { ask: done => quiz(BAND, [/* 题目 */], done) }],                 // 可选：一道题的幕
```

- `BEATS` 就是这些数组的列表，`[id, title, run, extra]`；`boot()` 把每条变成 `{ id, title, run, ...extra }`（页面也可以直接写对象，或像各套件那样自己 `.map`），所以 `boot()` 之后要按 `BEATS[i].id` 读一幕。
- `m('名字', offset)` 是 `[[名字]]` 之后那个词的开始时间（在该幕的时钟上）；`D` 是旁白在该时钟上结束的位置：这一幕的 `pre` 加上 clip 长度。两者都已经把 lead-in 算进去了，所以 `pre + D` 已经超过结尾（写在 `PRE8 + D - .45` 的黑场落到了幕结束之后，永远看不到）。跟说话绑定的动作一律用标记定时；场景入场与转场可以用固定偏移。
- 补间：`tw(e, to, t0, dur, ease)`；自定义运动（弧线、计数器、实时重绘）用 `prog(q => …, t0, dur, ease)`；`show(e, t0, dur, ease)`、`hide`、`draw`（参数相同）、`pop`、`pulse`、`stream`。缓动：`io`、`out`、`back`、`lin`、`soft`。每一个都必须给起始 `t0`（`show(e)` 这样没有起点）：这里或 `fx`、`fxp`、`clockRun`、`camera`、`cam.to` 里，起始或时长不是秒数时页面会报错并点名那次调用与那一幕；一幕的结尾算不出数字也一样报错。同一个键可以有两个补间重叠：后一个在它自己的 `t0` 接管前一个当时的位置，所以播放、拖动、`?beat=N&t=S` 画出的是同一帧。
- 一幕在旁白和最后一个补间之后结束，并把那张画面定格 `HOLD`（0.6 秒；`<html data-hold="0.3">` 给这页设别的值）再起下一幕；带 tail 的 `clockRun` 与相机会跑到这个结尾但不决定它，所以想定格更久就用普通 run、`prog(() => {}, 0, D + 1)` 或 `minDur`。有 `ask` 的幕等 `done()`：`ask` 就是任何 `done => …` 且会调一次 `done()` 的东西，常见的是 `quiz()`，或片子自己监听舞台的处理器（见 [documentary.md](../films/documentary.md)）。来自同一幕上一次开始的 `done()` 不再算数；更晚才动作的处理器可以比较 `P.gen`，每一幕每次开始都会变。
- **幕会因为一个词都不说而变长**：任何结束得比 `D` 晚的补间（推到 `D + .6` 的推进、助手里的 `clockRun(f, 30)`）都会按差值拉长这一幕。URL 里加 `?lengths` 会把每一幕的人声（`pre` + clip）、屏幕上实际长度、以及超出"人声 + `HOLD`"的时间打到控制台；改完就读一遍，长度一变就要重剪音乐。不知道 `D` 的助手用 `clockRun(f, 0, { tail: true })` 跑到幕尾，它永远不会拉长这一幕。
- **开场 lead-in**：调了 `panel()` 但 0.8 秒内没有揭开任何东西的幕，它的开场补间会被改成从 0.4 秒起，这样旁白不会压在空板上；`P.lead`、`?lengths` 和一条 `console.info` 会说明何时发生。除课文片之外的每个套件都关掉它（某幕写 `lead: false`，整章写 `CHAPTER.lead = false`）；课文片里它怎么用见 [lessons/authoring.md](../lessons/authoring.md)。
- 第四槽还可以有：
  - **`pre`**（`{ pre: 1.2 }`）：画面先跑那么多秒，旁白才开始。绘本片每一场都用它。`m()` 与 `D` 都把它算进去；从 `join.py --words` 或某个 clip 自己的时间读数拿到的值是 clip 时钟上的，需要再加 `pre`。
  - **`minDur`**（`{ minDur: 9.4 }`）：整幕（含定格）最少这么久，口径就是 `?lengths` 报的那个数；成对镜像的两幕取较长的那个。
  - **`dur`**（`{ dur: 2 }`）：没有旁白、没有 clip、也没有 `TIMINGS` 条目的一幕（引擎会加 `{ dur, marks: {}, cues: [], silent: true }`）；画面按墙钟跑 `dur` 秒再定格。有 `TIMINGS` 条目的幕会忽略它；两者都没有的幕在 `boot()` 时就报错并点名。
  - **`hold`** 与 **`video`**：只有 `export.py` 读（见 [core/publish.md](publish.md)）。
- **片子的结尾**：最后一幕不要求动手的章节，在那一幕结束即算看完：标记完成，并配合 `CHAPTER.next` 提供下一章（Enter）。
- **拖动即重放**：跳到第 N 幕会重建场景并瞬间跑完之前的幕，所以 `run` 必须是确定性的：围绕时间线创建对象与排补间，输入来自章节数据和被重放的 `S` 状态。交互在 `ask` 里创建；答案效果用 `fx`/`fxp`。
- `BEATS` 字面量里用到的常量在定义时求值，所以要定义在 `BEATS` 之前。只在 `ask` 闭包里用的数据可以放在后面。

## 世界时钟与相机

连续运动（车辆、轨道、滚动、场景平移）与运镜都用它。一切都是幕时间的纯函数，所以暂停、拖动、`?beat=N&t=S` 显示同一帧。位置写成 `t` 的函数（`x = x0 + v * t`），并且让物体和相机共用这些函数；不要逐帧累加状态。

- `clockRun(f, D)` 在幕的每一帧调 `f(t)`，`t` 是从幕起点的秒数（0..D）；`D` 之后的定格显示 `f(D)`。`clockRun(f, D, { tail: true })` 会在整个定格里继续调到幕尾（`P.end`：旁白与最后一个非 tail 补间中较晚者，再加 `HOLD`），而它自己的 `D` 不拉长这一幕：动作绝不能冻住的地方用它（片子，下一场会切进来），并让 `f` 在超过 `D` 之后仍然摆得合理。`f(t, end)` 还能拿到那个 end，于是一段运动可以正好落在它上面（甩镜甩进下一场）；有音乐时，它就是这一幕真正离开的位置，最多早 `HOLD`。带 tail 的 `clockRun` 的幕里，相机同样跑到 `P.end`，也会穿过片子里"等读者"的那段（`P.idleAt`，`export.py` 会把这段等待画出来）；没有 tail 时，相机的 `D` 就是它的长度，也不拉长这一幕。
- `const cam = camera(parent, D, { x, y, z, r, box, bg })` 在世界分组上开一个视角。在 `cam.world` 里用世界坐标画。视角 `{x, y}` 是画面中心对应的世界点，`z` 是缩放（屏幕 px / 世界 px），`r` 是翻滚角；默认值（整舞台、`(800, 450)`、`z` 为 1）让舞台坐标照常可用。给了 `box: [x, y, w, h]` 就在带边框、被裁剪的方框里画，背景色为 `bg`（分屏、画中画），默认缩放把 1600 × 900 的世界塞进这个框。`cam.el` 是相机的分组（淡入淡出、pop、隐藏都由你；它围绕框中心缩放）。
- 运动（在幕时钟上）：`cam.to({x, y, z, r}, t0, dur = 1, ease = soft)` 只混合你给出的那几个键，从相机在 `t0` 的当前位置出发；`cam.cut(view, t0)` 是硬切；`cam.shake(amp, t0, dur, hz = 7)` 是轻微、可复现的抖动（进出各 0.3 秒淡）。任何键都可以是 `t` 的函数：跟拍（`cam.to({ x: t => carX(t) }, 2, 1.5)` 用 1.5 秒锁住；`r: t => spin(t)` 跟着旋转物滚）。缩放按对数均匀变化，并在起止允许时固定住一个世界点。`soft`（余弦进out）适合运镜；任何缓动都能用。
- 视差：`cam.layer(k, wrap)` 在世界里返回一个以相机平移量 `k` 倍运动的分组（`k` < 1 更远，> 1 更近；缩放与翻滚不按层单独放大）。给了 `wrap = W` 时其内容每 `W` 世界 px 重复一次：画一个周期加上最宽的那个视角，重复的细节要放在能整除 `W` 的周期上，循环运动的被摄物体位移要按 `W` 的整数倍，这样接缝看不见。
- `cam.at(t)` 返回 `t` 时的视角；`cam.screen(wx, wy, t)` 返回世界点的屏幕位置（不含抖动）。`cam.track(label, wx, wy, t)` 让画在相机之外的文字标签跟着一个点走、留在画面（或框）内，并在该点离开时淡出；入场淡入要经过一个外层分组。画在世界里的标签与标记点会随缩放变大变小：必须读得清的文字、必须保持大小的点，就按上面的方式放到屏幕空间（点用 `cam.screen`），或者给世界里的文字按这一镜的缩放定字号。
- 分屏或画中画：两个带框的相机，各自用同一个函数建世界、用同一组时钟函数驱动。镜头之间交叉淡入：把前一个相机的 `el` 淡出、后一个淡入。

## 性能（Firefox）

Firefox 在主线程重绘 SVG，是这些页面最常见的浏览器里最慢的；无头 Chromium 会把绘制成本藏起来。帧时要在 Playwright 的 Firefox 和 Chromium 上都量，重点量幕与幕的接缝和运镜过程中（见 [core/review.md](review.md)）。

- 绝不要把 SVG 滤镜放在会动的内容后面（舞台颗粒特意用静态 CSS 纹理）。能用方框或图片解决时，不要对会动或会缩放的分组用 clip-path。
- 大图形在大缩放或大翻滚下很贵：一个填充 `<circle>` 放大 6 倍并旋转，在 Firefox 里约 200 毫秒一帧；同一张图换成一个 `<image>` 约 3 毫秒。大而复杂的东西（行星、地图）优先用一张图；元素宁少不多（每种颜色一条路径，或一张图）。
- 逐帧的属性和文字只在变化时写（`render()` 已经会跳过没变的 transform 与 opacity；绘本片的 `tf()` 与 `vis()` 同理）：Firefox 对任何属性写入都重绘，哪怕值一样。
- 一个被旋转或斜切的分组里塞着大图，只要里面任何一点变化，整组会被重画（带活脸的斜格漫画跑到 116–222 毫秒一帧）：把旋转只留在图片上，活动部分放在不旋转的分组里盖在上面；或者把格子正着烘焙，只旋转一张静图。
- 幕开头换掉的 panel 会在淡出后离开页面，拖动时立刻离开；幕中途换掉的会被设成 `display: none`。被移除的节点测量结果为零（`getBBox`、`getComputedTextLength` 给 0，`getSubStringLength` 抛错），它的 id 也不再被解析（`url(#…)`、`<use href>`）：后面还要量、还要引用的东西不要放在 panel 里。
- `foreignObject` 里的 `<canvas>`：Gecko 在任何父级分组缩放或移动它时都会重新栅格化：用 `t` 通过它自己的视角重画；或者让它静止，移动盖在它上面的东西（地图：见 [films.md](../films/films.md)）。
- 两个全屏相机交叉淡入会产生一帧很长的耗时：只让进来的那个淡入盖住出去的，然后把旧的隐藏。繁忙场景之后的题卡入场可能顿一下；用 `perf.py` 量。

## 播放器

各档用的是同一个播放器，读者靠这些按键和舞台下方那条控制条驱动它：

| 按键 | 作用 |
|---|---|
| 空格 | 播放/暂停；章节结束后重播 |
| ← / → | 上一幕 / 下一幕（题目中用 Shift+← / →） |
| Home | 重新开始 |
| C | 字幕开关；题目的旁白也上字幕，放在题带上方或角落卡旁边 |
| < / > | 速度 0.75–1.5×，会记住（音量也会记住，除非静音） |
| F | 全屏 |
| ? | 帮助：只有带题目的章节才列出题目按键 |
| Enter, R | 结束之后（结束卡，或片子的最后一帧）：Enter 打开 `CHAPTER.next`（没有就重播），R 重播 |
| N, Shift+N | URL 带 `?review` 时：N 暂停并为此刻记一条笔记，Shift+N 复制本章的笔记（见 [core/review.md](review.md)） |

- **全屏**：舞台铺满屏幕，控制条浮在底部，只在指针移动、停在其上、按键或暂停时可见（触屏则始终在舞台下方）。浏览器能锁定方向时（Android 可以，iOS 不行）会把屏幕转到舞台的方向；手机横握时，开始章节就以那个方向进全屏。
- **控制条**。点击某一步的区段（条的整个高度都算）跳到这一幕的对应位置（`seekInto(i, frac)`）；`seek(i, play)` 重建并跳过去，`start(i, play)` 从当前画面起这一幕。播放时预加载下一幕的 clip。
- **iOS**。旁白、`findWords` 的台词与提示音，都通过媒体元素播放，并且由读者的第一次触摸、点击或按键以静音方式触发——iOS 上（每个浏览器都是）元素只有在某次于触摸里播放过，之后才能在触摸之外播放；同一次触摸把它们接进 Web Audio（`SND.vout` 是旁白的增益，音效与音乐走 `SND.out`），所以课文片里音量滑块也管得住它们。章节自己用 `new Audio()` 在更晚的时候（某一幕里或定时器里）播的东西，在 iOS 上没声音、也不受滑块控制：要用 `sfx()` 或 `music()`，或者放进读者的点击里。
- **时钟**。有音频在播时，幕时钟跟着 `audio.currentTime`。页面被切到后台时由定时器接管，所以章节一幕一幕继续走。
- **`?beat=N&t=S`** 打开一张定格画面用于检查，不带字幕（N 会限制在本章的步数内）；停在题目步时，只有按下空格开始练习后答案框才拿焦点。
- **带题目的片子**。有题目幕的章节会被当课文片：封面提供"开始学习"，`sfx()` 与 `music()` 静音。写 `CHAPTER.film = true` 就让章节即使有幕要求动手也仍是片子（读者开枪的纪录片、听音找物停点）：封面给"播放"与片长，音效与音乐照常播；题目幕等待期间，连续运动（`clockRun(f, D, { tail: true })`、绘本片的 `stopClock`）按 `P.t + P.idle`（等待的秒数，暂停时冻结）继续跑，所以孩子找东西时纸偶还在呼吸眨眼；点它的步进条和其他幕一样 seek 进去。它的帮助仍会列出题目按键，除非写 `CHAPTER.questionKeys = false`。
- **声音**。`sfx()` 与 `music()` 以及压/抬底音的设置见 [films/effects-and-music.md](../films/effects-and-music.md)。`export.py` 读同一份 `SFX`、`BGM` 与设置，按同样规则混音。`SFX` 只在某一幕已被构建后才列出该幕的音效，所以需要全部条目的脚本要先把每一幕都打开一遍（`export.py` 与 `music.py mix` 就是这么做的）。
- **字幕**。长行如何切成短块见 [core/sound.md](sound.md)。`ENGINE.captionCues(id)` 返回这一幕按页面显示方式的字幕，每条是 clip 时钟上的 `[t, 行, end?, forced?]`：`export.py` 就是用它写 `.srt`，任何读字幕的工具或套件也该用它（`TIMINGS[id].cues` 存的是整句）。给大读者看的书可以在 `lib/book.css` 里设 `:root { --caption-chars: 60; }`（默认 42；不是数字的值会在控制台点名）。要移动字幕，在那里写一条比引擎 `.caption` 更具体的规则：`:root .caption { bottom: 300px; }` 两种舞台都生效，竖屏单独用 `:root[data-stage="portrait"] .caption`。
- **浏览器**。引擎在当前的 Chrome、Edge、Firefox、Safari 上运行，也支持 iPhone 与 iPad 的 iOS 15.4 起（2022 年 3 月；用到 `Object.hasOwn`、`Array.at`）。它不用正则的后视断言（`(?<=…)`、`(?<!…)`）——16.4 之前的 Safari 解析不了：带一个的脚本会整段停住、书页空白，所以章节和套件里也不要写。

进度存在 `animebook:progress:<书路径>` 下，这是封面与绘本片系列页读的键；在 `lib/book.css` 里用 `--progress-key` 可以换另一个，换之后封面必须去读它。放在不同目录下的书各有各的存档。JSON 格式坏了、`null` 或不是对象，都按空进度重新开始；只有正整数章节号的数组才算完成度。

每个章节页的 head 里都要保留 `<link rel="expect" href="#bar" blocking="render">`；没有它，Chromium 可能在播放器存在之前就绘制，从而取消从目录页过来的页面切换。

## 坑

- `st(e)` 是元素的实时状态，不是拷贝：助手如果 `const s = st(e)`，然后把元素 `put()` 到舞台外、再补间回 `s.x`，补间的目标其实是挪过之后的位置。先把数字抄下来（`const { x, y } = st(e)`）。
- 只在某个键变化时才重绘的 `prog` 或 `clockRun`（12fps 的帧号、步进索引），必须用该键自己的值来画（`f / FPS`），而不是刚好跨过它的那个精确 `t`：播放、拖动、`?beat=N&t=S` 会在不同的 `t` 上到达同一个键。
- **全局名**。引擎把内部状态与助手关在自己的闭包里：章节可以用任何别的名字（`clock`、`fit`、`frame`、`last`、`ui`、`segs` …），但从外面替换引擎函数（`window.start = …`）已经够不到引擎，要盯 `P`。它放进全局作用域的名字就是 API：`TRANSLATIONS PORTRAIT SW SH LANGUAGE translate DECIMAL_SIGN isShortcut NS UI BOOK bookSetting COL MATH NAME BAND RIGHT TOPR SCREEN SORT_SCREEN $m mk st put render G path T isRTL rtlText ltrMaths cite ctx2d textW F R E TX $tex texGraphic texPart OV M chip tokens layRow collapse mathEl io out back lin tw prog show hide draw pop pulse stream mix evalTo soft clockRun camera scene S AXIS X Y0 num reset tick dot arrow panel retire header fx fxp finishFx pulseFx shakeFx floatText TF $ kbd sources uiW SCORE h rich card mascotEl quiz qlayer keyAct choice mcq tap tapEls findWords FIND findMouth findSaw grid rat gcd lowest blanks SND P HOLD clearCards seek seekInto start setSpeed setPlaying setCaptions hideCover restart boot ENGINE seeking captions finishCard BOOK_PROGRESS_KEY progress`，加上 window 上的 `sfx music SFX SFX_BED BGM MathJax`，以及引擎从 window 读取的设置项（`MUSIC_OFF MUSIC_UP_IN_PRE MUSIC_UP MUSIC_LEVELS`：要写成 `window.MUSIC_UP = …`，因为同名的 `const` 会把它们挡在引擎之外）。章节再声明一次这些名字会报错停下；会撞名的章节助手要加前缀（math.js 加的是自己的名字，见 [lessons/maths.md](../lessons/maths.md)）。`lint.py` 会列出所有冲突，`const a = 1, b = 2` 这种声明里的每个名都算。`finishCard` 与 `progress` 保持可赋值，因为 `scorm-bridge.js` 要包一层。
- 拖拽：先重新挂载（append）元素，再 `setPointerCapture`；移动节点会让 capture 失效。
- **隐藏分组**。SVG 的 `visibility` 会继承但不强制：子元素写了 `visibility="visible"` 就会穿透被隐藏的父级。要恢复子元素请写 `'inherit'`（引擎自己的揭开和 paper.js 的 `vis()` 就是这样），或者用 `display: none` 隐藏，它会带走整棵子树。
