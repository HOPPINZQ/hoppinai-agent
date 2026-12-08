# 封面、目录与单元小图

教材的 `index.html` 就是它的封面与目录；绘本片或片子用的是系列页。

## 封面与目录（`index.html`）

一页：不带 hash 或 `#book` 时显示封面，`#references` 显示参考列表，`#contents` 或 `#chNN` 显示目录；课文的 home 按钮回到 `#chNN`，卡片通过 view transition 长成课文的画框。保持封面 → 目录 → 章节的导航，以及从目录回到封面都能用。

- 编辑标题、眉题、导语、封面上淡淡的粉笔短语（书里的几个公式或几行字）以及 `<title>`。
- 页面的脚本调用 `Contents.book({ start, units, hues })`（引擎的 `lib/contents.js`；共享样式在 `lib/contents.css`）：
  - `units`：`[unit title, [[chapter title, minutes], …]]`；章节从 `start` 起按顺序编号（`{ unit: 1, chapter: 1 }`；范围从中间开始的书，比如从单元 3、第 9 章开始，保留原来的编号）。
  - 一章的课文做好时就把它加进来，并设置上一章的 `CHAPTER.next = '../chNN/'`。
  - 单元可选的第三项 `{ unit, chapter, sample: true }` 会重新编号并把它标为样章，不计入章节数。
  - 要显示与文件夹不同的编号时，给 `start` 加 `label`（`{ unit: 1, chapter: 9, label: 1 }` 把 ch09 显示为 1），并在每一课里设置相同的 `CHAPTER.label`，标题屏与完成卡会显示它。
  - 一章自己的第三项 `{ chapter }` 只改它卡片上的编号；`{ href, chapter }` 把一张卡链到另一本书的章节，不计入这本书的章节数与进度（放在单元的条目上就对整个单元生效）。
  - 留在同一本书里的特殊版本（*Elementary Mathematics* 的 `special-ch22/`，重做的第 22 章）在播放器眼里仍是这本书的一章：它把章号记在书的进度键下，于是封面的 "last read" 指向一个没有卡片的章节，Continue 按钮也消失了。给它页面在 `<head>` 的 `<style>` 里一个自己的键，`:root { --progress-key: "animebook:progress:<book>/special-ch22" }`，把它的卡片链接写成 `{ href: 'special-ch22/', chapter: 22 }`，放在一个标了 `{ sample: true }` 的独立单元里（那本书的目录就是这样做的），并让 `CHAPTER.next` 与上一章的 `next` 保持原样：它是一条支路，不是下一章。
- `hues`：每个单元一种颜色，循环使用。
- 引用他人作品的书会得到一个 `#references` 视图（[courses.md](courses.md)）。
- 封面上的无限符号向导与题目卡旁边的向导随引擎而来（`engine.js` 的 `mascotEl`，封面上的在 `contents.js`），所以书里的副本每次同步都会被替换。自定义向导要在引擎本身加一个钩子，先与使用者谈定，并在引擎源上做。
- 有自己外观的书，在随后的 `<style>` 里覆盖 `lib/contents.css` 的 token（`--board`、`--chalk`、`--top-bg`、……），像模板的注释所示，而不是把样式表拷进页面。浅色外观要把那段注释里的每个 token 都设上，并替换黑板暗角（`body::before`）；只改板面与墨色，章节卡仍会是深底深字。

## 单元小图（`unit-art.js`）

给每个单元一张小图，用单元颜色画它自己的几个想法，带一个轻缓的、与主题相关的循环，用谈定的素材做法。手机上左边三分之一留白给标题；做好目录后，在 1440 px 与 390 px 各看一次。类名与循环示例在 `unit-art.js` 里；共享的页头样式、离屏暂停与 reduced motion 在引擎的 `lib/units.css` 与 `lib/units.js`（`Units.header`、`Units.watch`）。