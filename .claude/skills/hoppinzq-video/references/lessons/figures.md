# 读者能动手的图

有些课文讲的是两样东西如何相互依存：一个方程的数字与它的直线、一个矩阵与它对平面做的事、三个方程的系数与它们所在平面的交点。看着它被讲清楚只是一半；另一半是读者抓住一边，看另一边跟着变。读者能动手的图，是一张画后面只有一个状态，用几种互相联动的形式展示；旁白解释时由幕来推动它，题目或试玩场把它交出来时由读者亲手推动。

《线性代数》（*Linear Algebra*，改编自 MIT OCW 18.06，共 40 章）是参考：[这本书](https://papermorph.diamonddoge.org/linear-algebra/)在大多数章节里都用它们，它的库随书一起提供，所以下面点名的每个文件都能在 `https://papermorph.diamonddoge.org/linear-algebra/lib/<file>` 读到，每一章在 `…/linear-algebra/chNN/`。这些是那本书的组件，不是一套通用套件：新书要为自己的学科写自己的组件（放在它的 `lib/` 里，如 [assets.md](assets.md) 所述），形状如下。

## 什么时候需要它

- 这个想法是一种关系，改变一边去看另一边，正是学会它的方式：拖动一个右端项，它的直线就滑动，交点沿另一条直线滑（《线性代数》ch02）。单个事实，或只需要看一看的图，用普通的幕就够了。
- 题目的答案就是图的一个状态："让两条线交于 (2, −1)，只改右端项。" 判分时检验状态，因此到达那里的每种方式都接受，拖动与键入数字一样。
- 读者会回来用它：章节末尾一个不计分的试玩场幕，让他们试章节里演示过的东西。

等第二章需要它时再做，不要提前：《线性代数》的 `linsys.js`（2 × 2 方程组）、`grid2.js`（一个移动平面的 2 × 2 矩阵）、`vecs.js`（向量与它们的组合）与 `space3.js`（3D 空间与 3 × 3 方程组，先在一个无声页面 `sandbox3/` 上试做）——每一个都从一章长出来，然后服务了很多章。

## 它的形状

一个状态对象，几幅由它画出来的图。在 `linsys.js` 里（它的文件头注释），状态是六个数，`v = { a00, a01, a10, a11, b0, b1 }`；方程、矩阵形式与平面都由同一个 `draw()` 从它画出来，所以永远不会互相矛盾。每一次变化，不论来自幕、读者的拖动还是键入，都经过同一个函数（`edit`，以 `set` 发布），它改 `v` 并重画。每个这样的组件都返回同样几个方法，书里的题目与试玩场对任何一个都能用：

| 方法 | 做什么 | 在 `linsys.js` 里 |
|---|---|---|
| `v` | 状态 | 在 `linsys()` 返回的对象里 |
| `to(values, at, dur, ease)` | 在幕时钟上推动状态（一个 `prog` 补间，[core/engine.md](../core/engine.md)） | `to(next, at, …)` |
| `set(values)` | 立刻改变它：读者的动作、显示答案、一道题的开始 | `set: edit` |
| `live(on, { only })` | 把它交给读者，或收回；`only` 指定读者可以改哪些数 | `live(on, { only })` |
| `onChange(f)` | 每次变化后调用 f（别处的读数、一条轨迹） | 在 `set` 之后 |

这本书的 `play.js` 在文件头注释里说明了这一点：试玩场对任何有 `.live(on)`、`.v` 与 `.set(values)` 的组件都能用。

## 一幕之内

一幕在它的 `run` 里建立这幅图，在 `S` 里留一个句柄给它的 `ask`，并对着旁白标记推动它。《线性代数》ch02 里 `ch02/index.html` 的 `slide` 幕在旁白说到时推动一个右端项，并给交点留下一条虚线轨迹：

```js
const sys = S.sys = twoLines(p, [[2, -1], [-1, 2]], [0, 3], { t0: m('sys') - .3 });   // the chapter's wrapper of linsys()
sys.focus(1, m('b1'));                                                               // the second row forward, the first dimmed
const t1 = sys.to({ b1: 6 }, m('b1') + .3, 2.2, io, { trail: true });               // b1 from 3 to 6 on the mark 'b1'
```

这一幕播放时，这幅图就是旁白的画面：图上没有任何东西响应指针，所以误点一下也改不了旁白正在描述的东西。

## 一道题之内

下一幕 `q3` 建立同一幅图，并在它的 `ask` 里交出去。`lsTask`（`linsys.js`）把图变成一个给 `quiz` 用的题型（[questions.md](questions.md)：新题型的 `build(body, api)`）：它调用 `sys.live(true, { only })`，并返回 `check`（检验状态，`api.grade`）、`reveal`（把答案设上去）、`lock`（`sys.live(false)`，题目答完或显示答案后引擎会调用它）与 `hint`（按键，列在题干下面）：

```js
['q3', 'Your turn', () => {
  const p = panel(0);
  S.sys = twoLines(p, [[2, -1], [-1, 2]], [0, 3], { readout: false });
}, { ask: done => quiz(CARD, [{
  id: 'c-meet', prompt: ['Make the lines meet at ', $m('(2, −1)'), '. Change only the right sides: drag them sideways, or drag a line.'],
  build: lsTask(S.sys, (v, s) => near(s, 2, -1), 'Right: …', 'Put x = 2 and y = −1 into each left side: …',
    () => S.sys.set({ b0: 5, b1: -4 }), { only: ['b0', 'b1'], trail: true }),
}], done) }],
```

`only` 很要紧：一道关于右端项的题，如果让读者可以随意转动直线，就会接受一个什么也没教会的答案。卡片放在图旁边（`CARD`，`cls: 'side'`），绝不压在上面。试玩场（`play.js` 的 `playAsk`）则把一切都交出来，带一支可以在板上画的笔、*Reset numbers*（回到幕建立时的状态）与 *Continue*；它不判分。

## 必须复位的状态

引擎会重放：一次 seek 或后退一步会从 `run` 重建这一幕，并把更早的幕瞬间跑完（[core/engine.md](../core/engine.md)）。一幅图要在这之下始终正确，需要：

- **它在 `run` 里由固定值建立。** 读者的改动活在 `run` 造出的组件里，下一次开始这一幕会用同样的值造一个新的，所以退回到一道题时会重新开始。绝不要把读者的改动写进 `run` 读取的任何东西（用来建图的 `S` 值、全局变量）。
- **幕只用 `to()` 推动它**，那是幕时钟上的补间：播放、seek 与 `?beat=N&t=S` 给出同一帧。靠自己的计时器或 `requestAnimationFrame` 循环做动画的图，在 seek 之后会显示不同的东西。
- **读者自己的视角与幕的视角分开。** `space3.js` 允许读者在题目激活或课文暂停时转动 3D 视图（标题为 `the camera` 的那一节）；这个转动是它自己的偏移，幕的相机从不碰它，播放继续时它会缓回零，所以旁白说"沿 x 看"时，看到的仍是沿 x。
- **只在 `ask` 里交出去**，并由 `lock` 收回，所以重放的幕绝不会一开始就是可动的。稍后才动作的处理器（计时器、动画结束）会比较 `P.gen`——每次开始一幕都会改它——像 `play.js` 那样（搜 `P.gen !== gen`）。

## 手、手指与按键

- **每个动作都有键**（[questions.md](questions.md)）。在 `linsys.js` 里数字只在可动时（`live`）拿到 `tabindex`；↑/↓ 改焦点所在的那个数字，Enter 检验，它的 `keydown` 处理器会拦下事件，所以播放器的 ←/→ 不会离开这一幕。在 `space3.js` 里视图本身可聚焦（`orbit` 的 `tabindex`），方向键转动它。`hint` 把按键列在题干下面。
- **手机上的拖动不能滚动页面。** 给读者能拖的东西设 `touch-action: none`，而且只在它可动时设：`vecs.js` 对它的数字这样做了（注释是 "a finger scrubs the number instead of scrolling the page"），对它的箭头尖端也这样做了。用指针事件加 `setPointerCapture`，像 `linsys.js` 那样（它的 `pointerdown` 监听），这样手指离开命中框后还能继续拖。
- **命中框比看到的东西大**：数字周围一个透明矩形，一个 10 单位旋钮下面垫一个 24 单位的圆（`linsys.js` 里的 `r: 24`）。手机上 1600 宽的舞台按四分之一或更小的尺寸绘制，所以要在那里量一下一个框有多少 CSS 像素（引擎会把手机上的课文转成横跨舞台的全屏；目标是 40 CSS px）。
- **拖动不是点击。** 舞台把点击当作播放或暂停；一次转动了视图的拖动会吞掉它的点击（`space3.js` 里 `orbit` 的 `click` 监听），否则暂停的课文会在读者手下继续走。
- **别让拖动选中文字**（`linsys.js` 里在图的容器上设 `userSelect: 'none'`）。

## 测试它

课文的 e2e 测试（[checks.md](checks.md)，来自 `assets/templates/e2e.py`）已经检验每一幕 seek 后与播放到的是同一帧，这覆盖了 `to()`。读者能动手的图还要在 Chromium 与 Firefox 里加上：

- **判分器**：一个从页面里设状态的答题步骤（`S.sys.set({ b0: 5, b1: -4 })`），检验它判对；再一个步骤设一个错误状态，期望得到针对那个错误的提示。
- **手，按读者的方式驱动**：用鼠标把一条线拖过某个点（`page.mouse.down`、分步 `move`、`up`），舞台上的点用舞台的 `getScreenCTM()` 转成屏幕像素；聚焦一个数字并连按 ↑，直到它读到目标值；然后检验。《线性代数》的测试对第 2、3 章和 3D 都这样做（拖动与方向键两种方式转动视图，沿法线拖动一个平面）。
- **锁**：`only` 之外的数字忽略按键与拖动；离开题目再回来，从幕的状态开始；显示答案之后，什么都不动。
- **手机**：Playwright 的鼠标即使对触摸页面也发送鼠标事件，所以它无法证明手指拖动会滚动页面。在页面里检查可动的东西有 `touch-action: none`（`getComputedStyle(el).touchAction`），锁住的东西没有，并在章节发布前用真手机试拖一次。

也要看：推动它的那一幕的一条 strip（`strip.py`），以及几张读者能到达的怪状态下的截图（直线平行、点跑到网格外），看标签是否相撞、读数是否说了假话。