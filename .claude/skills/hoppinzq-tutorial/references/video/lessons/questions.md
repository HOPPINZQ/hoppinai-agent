# 题目

优先选让学生直接作用于画面的题型（点那个点、那个格、那一步），而不是选文字。

| 类型 | 用来 |
| --- | --- |
| `choice` | 从几个选项里选一个答案，每个错误选项都有自己的解释（来自已审题库时：`mcq`，[courses.md](courses.md)） |
| `blanks` | 在算式里键入数字；接受分数与带分数；`test` 判整行（答案顺序不限） |
| `grid` | 若干条目，逐个分类（是/否、属于哪一类、真/假） |
| `tap` / `tapEls` / `pickEls` | 点数轴上的一个点 / 算式里的一个 token / 任何画出来的对象 |
| `pickPoint` | 在坐标平面上选一个格点（math.js） |
| `sorter` | 把条目拖进区域（数集图；math.js） |

内容需要时欢迎新题型；每一种都要能用键盘玩。

## 写法

- Ids：小测用 `c-…`，练习用 `p-…`；计分卡把它们加起来。
- 题干、反馈、`grid` 的文字行与 `choice` 的选项都是 HTML 卡片里的富文本：字符串按原样显示（`<` 是字符，绝不是标记，所以 `3 < 5` 是安全的），数学放进 `$m(...)`（[maths.md](maths.md)），更复杂的东西（一张表）用 `h()` 做成元素，作为一个 part 传进去。
- 反馈：答对 → `why`（以及通过 `fx`/`onRight` 播放的动画）；答错 → 针对那个错误的提示；答错一次之后，显示 Show answer。
- 判分含义：相等的值就算对（6/8 = 3/4），除非要求最简形式；集合与配对顺序不限；分母不能为零；绝不要凭有限位数字判断一个数是否无理。
- 内置的数值解析器比较安全整数分子与分母的精确整数乘积；答案超出这个范围时，用学科专用的输入与判分器，而不是让四舍五入后的值混过去。
- 围绕题卡来安排题目幕，让被问到的画面保持可见（在 `BAND` 卡上方那 60% 的顶部区域，或在 `{x, y, w, cls: 'side'}` 卡旁边）；练习用 `SCREEN`。
- `BAND` 一行放一个输入，提示一两行。引擎会把过高的 band 卡抬高，让它底边留在舞台上，于是长内容会盖住上面的画面而不是掉出去：一行放两个输入时，提示列缩到约 170 px，一条答错提示就把卡推到舞台半腰。再多的内容就分到更宽侧卡里的几行 `blanks`。抬高会晚一帧落下，所以卡打开两帧之后再量它。
- **随机抽的题**（每次试都是新价格，所以练习可以重做）在页面加载时抽一次，放在 `BEATS` 之外，每一幕都读这一组：一幕的 `run` 在每次 seek 时都会重放，所以把抽取写在里面会改掉读者答案底下的数字。讲解幕用固定的例题，不用抽出来的那一组。舍入会改变答案时，在题干里说明舍入（"round the discount to the nearest cent, half a cent up, then subtract" 与把售价舍入可能差一分），反问题（从售价求原价）要用取整后的值来构造，答案才精确。要真的有多样性：第一版每个价格来自四个值，只做出约 130 道不同的题，读者一重试就看见重复；后来这一章的测试要求 1000 个种子里出现 200 多道不同的题（它找到约 4 800 道）。每次加载都重新抽，所以两次 `shot.py` 跑出来的题目幕数字不同（它没有种子）；章节自己的 Playwright 测试在 init script 里固定 `Math.random`。
- 输入答案的单位：单位写成框后面的词（`{ box: '60' }, ' kilograms'`），免得被当成数学变量。

## API

```js
quiz(position, [{ id: 'c-mean', prompt: ['Find the mean of ', $m('7, 3, 9'), '.'], build: blanks([...]) }, …], done, 'Quick check')
```

- 位置：`BAND`（底部 band，y 686–886，变高时会抬起：见上文「写法」）、`TOPR`（右上，高 ≤ 470）、`RIGHT`、`SCREEN`（全屏练习；标签用书的语言给这一组命名，例如 `'Chapter practice · set 1 of 2'`，一次 quiz 有几道题时引擎会补上 "· question k of n"）、`SORT_SCREEN`，或任何 `{x, y, w, cls: 'side'}`。
- `choice(options, right, why, wrongWhys[], onRight?)` —— 数字键。
- `mcq(id, onRight?)` ——（课程选项，[courses.md](courses.md)）从这一章的题库里取一整条 quiz 条目（`{id, prompt, build: choice(...)}`）：`quiz(TOPR, [mcq('c-attrib'), mcq('c-cause')], done)`。需要在 `engine.js` 之后加载 `items.js`（由 `scripts/items.py` 构建）；未知 id 会抛错。
- `blanks(rows)` —— 行 `{parts: [..., {box: '21'}, ...], why, hint?, fx?, test?}`；接受 −5、3/4、2 1/4、0.75 作为精确值，也接受带货币符号（$60、5 €）以及用任意空格分组的千位（1 250，[authoring.md](authoring.md) 就这样写数），或者在用句点作小数点的语言里用逗号分组（1,250）；`{box, lowest: true}` 要求最简形式；`test(values)` 判整行（例如两个因数顺序不限）。`hint` 是这一行任何错值共用的提示；不同的错误需要各自的回答时，把这一步拆成几行，或把它做成带 `wrongWhys` 的 `choice`。Tab 在框之间移动，Enter 检验，Esc 离开一个框。
- `grid(rows, cols, {multi, text})` —— 行 `{parts, ans: [keys], why, fx?}`，列 `[[key, label, colour?, hotkey?]]`。`multi` 默认为 true：一行可以取几列；每行只有一个答案时（每个条目一个类别）给 `{ multi: false }`。不加 `text: true` 时，一行的 parts 按数学排版；加上之后是富文本（数学用 `$m`）。↑/↓ 换行。
- `tap(values, right, why, v => wrongWhy, onRight?)` 点数轴上的点；`tapEls(row, idx, right, …)` 点一个 `tokens` 行的 token；`pickEls([{el, box: [x,y,w,h], label}], right, …)` 点任何画出来的对象；`pickPoint(P, [x,y], why, (x,y) => wrongWhy, onRight?, test?)` 点格点（方向键 + Enter 或点击）；`sorter(items, trayXY)` 拖进数集图（键 1–6）。`pickPoint` 与 `sorter` 在 math.js 里。
- 答题动画按自己的时钟走：`fx`、`fxp`、`pulseFx`、`shakeFx`、`floatText`、`qlayer()`（随题目一起清掉的层）。离开这一幕时它们自动收尾；提前继续一个题目幕时，引擎会先把这一幕未完成的补间跑完，所以不要指望半截的淡出。
- 一种新题型：`build(body, api)` 返回 `{ reveal, check?, lock?, key?(e), hint? }`，并调用 `api.grade(ok, message, {right, total})`。`key` 处理它的快捷键（用掉时返回 true）；`hint` 把按键列在题干下面。每个动作都要有键；帮助浮层（`?`）列出全局按键。
- 分数：`SCORE[id]` 在重访与跳步之间保留第一次作答；重开这一章会清掉它。多行题每行计一分。答对的重试只改反馈，不改首次作答的分数。