# 舞台上的数学：math.js、数学部件与 LaTeX

引擎的绘图 API 在 [core/engine.md](../core/engine.md)；这个文件讲只有课文片用到的那部分：数学排版、`lib/math.js` 里的主题助手，以及通过 MathJax 用的 LaTeX。

## 目录

- 加载 math.js
- 有含义的颜色
- 数学部件
- 主题助手
- LaTeX
- 陷阱

## 加载 math.js

数学助手（数轴、块、分数行、平面、概率物件、数集图、`pickPoint`、`sorter`）在 `lib/math.js` 里。用到其中一个的章节，要在 `engine.js` 之后紧接着加载 `<script src="../lib/math.js"></script>`（它在加载时读取引擎的全局量，所以绝不能放在它之前，也绝不能加 `async`）。用了其中一个却没加载的章节，`lint.py` 会点名。用合适的助手；其余的在这一章里画，好几章都要用的搬进书的元素库（`lib/<name>.js`，[assets.md](assets.md)），而不是搬进引擎副本。

## 有含义的颜色

除了板面颜色，`COL` 还有六个色相，名为 `nat whole int rat irr real`，得名于第一本代数书给数集上的颜色。在 `style.json` 的 `look.meaning` 里给它们这本书自己的含义，并在章节里给它们起名（`const FORCE = COL.int`），这样同一种颜色在整本书里表示同一件事（[authoring.md](authoring.md)）。色相留在 JS 里：浅色书在它自己的 `lib/<look>.js` 里挑更深的颜色（`Object.assign(COL, { … })`），紧接 `engine.js` 之后、`math.js` 之前加载；`math.js` 加载时会把色相复制过去（[core/engine.md](../core/engine.md) 里有板面颜色）。

## 数学部件

| 函数 | 用途 |
| --- | --- |
| `M(parent, parts, {x,y,size,fill,anchor,o,s})` | 基线在 y 的数学排版；parts 是字符串、`F(n,d)` 分数、`R(x, i)` 根式（x 可以是 `F(...)`，i 是根指数）、`E(exp)` 指数、`TX(tex)` LaTeX（见下面「LaTeX」）；返回一个带 `_w`（宽度）的组。字体是 `MATH`（衬线，除非书里 `lib/book.css` 的 `--math-font` 另有指定） |
| `mathW(parts, size)` | 不画出来、只量数学的宽度（math.js） |
| `frac(p, top, bot, x, y, t0, opts)` | 上下都是数学部件的竖式分数（math.js） |
| `chip(parent, parts, color, {x,y,size})` | 以 (x,y) 为中心的胶囊形 token |
| `tokens(parent, items, {x,y,size,anchor})` | 一排可分别移动的数学 token（items：字符串、部件或 `{t, fill}`）；返回带 `.w .y .size` 的数组，每个 token 带 `_px`（中心） |
| `collapse(row, i, j, parts, t0)` | 把第 i..j 个 token 框住，缩成一个结果，合拢空隙；返回新的一排 |
| `eqLine(p, L, R, y, t0, {xEq, sym, note})` | 一行按 `=`（或 `<` 等）对齐的推导，可带注解（math.js） |
| `mathEl(parts, size)`、`rich([...])`、`$m(...parts)`、`$tex(tex)` | HTML 里的行内数学（卡片、题干） |
| `h(tag, cls, kids)` | 给卡片（表格、列表）用的 HTML 元素：kids 是字符串、节点或 `rich(...)`；原样放进题干或消息里 |
| `texPart(el, name)` | `el` 里 TeX 公式的 `\class{name}{…}` 部件，用来对 `c_color` 与 `o` 做 `tw`/`fx` |

## 主题助手

在 `math.js` 里：数轴（`numberLine`、`move`、`landDot`、`brace`，基于引擎的 `X(v)`、`Y0`、`tick`、`dot`、`AXIS`）、正负块（`tile`、`tiles`、`cancelPairs`）、代数块（`atile`、`tileRow`、`cancel`、`popIn`，尺寸在 `TS` 里）、分数行（`fracRow`、`reduce`）、会跳的小数点（`pointRow`）、天平（`balance`）、不等式图像（`ray`、`segment`）、坐标平面（`plane`：`PX/PY`、`dot`、`walk`、`line`、`arrow`、`stair`、`region`、`half`、`fn` 表示 y = f(x)；设 `P.layer = panel(0)`，让标记随幕一起清掉）、带刻度的坐标轴（`axes`）、点图（`dataLine`）、概率物件（`die`、`coin`、`spinner`、`outline`）、面积格（`areaGrid` 带 `.cell`、`.ring`；`arc`）、矩形（`rect`、`bracketH`）、竖直刻度（`vAxis`、`thermometer`）、数集图（`RINGS`、`buildVenn`、`regionAt`）。第一次用某个函数前，先读 math.js 里的实现。加载 math.js 的章节不能再声明它的名字（`rect`、`popIn`、`eqLine`、`slot`）：给章节自己的助手加前缀（[core/engine.md](../core/engine.md)）。

## LaTeX

公式需要超出 `M()` 部件的书（下标、求和、矩阵、重音符号）用引擎内置的 MathJax。把它连同许可一起加进书的 `lib/`：

```sh
python3 SKILL/scripts/engine.py site/<book> --latex   # lib/mathjax.js; later syncs keep it in step
```

并在每一章加载 `<script src="../lib/mathjax.js"></script>`，紧接 `engine.js` 之后（章节加载了 `math.js` 时，放在它之后）。

- `TX('\\frac{a}{b}')` 是一个像 `F()` 一样的部件：在 `M`、`tokens`、`chip`、`eqLine`（也可作 `sym`）、`mathEl`、`blanks` 与 `grid` 里都能用；`$tex(tex)` 把一条放进 HTML 文本。1 em 就是 `size`；基线在 `y`。
- 公式按文本样式排版，像 `$…$`；大的求和与分数要写 `\displaystyle`。词放进 `\text{…}`，用书的数学字体。
- 用 `\class{name}{…}` 标出一个部件并对它做补间：`tw(texPart(e, 'name'), { c_color: COL.nat }, m('name'))`，或者 `show`/`hide` 它。部件只能改颜色与不透明度；要移动项，把每一项做成 `tokens()` 里的一个 token。
- TeX 错误或未知宏会让页面停住，消息里带着那条公式。所有 MathJax 扩展都已包含；可选用一个时打开 `\require{physics}`，不需要联网。

## 陷阱

- `M()` 会把 1–2 个小写字母的连续串（变量）和连续大写串排成斜体，但常见的英语短词保持正体（by、my、an、if、in、is、of、or、……；首字母大写时：By、If、In、……）。数学里要写 `b​y`、`m​y`、`a​n`、`B​y` 才能保持斜体。`M()` 里的单位也会变斜体：把它们作为词写进 `T()` 文本（"meters"）。永远不要把一句英语放进 `M()`。
- 在 JS 字符串里，每个 TeX 反斜杠都要写两遍（`'\\frac{a}{b}'`），或者用 `` String.raw`\frac{a}{b}` ``：`'\text'` 是一个制表符后面跟着 "ext"。
- 一条公式要么整个用 TeX 写，连 `eqLine` 的符号也一样（`sym: TX('\\le')`）：TeX 字形比 `M()` 的文本更小更细。