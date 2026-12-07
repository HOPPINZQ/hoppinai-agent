# 课文片：从教材 PDF 到动画章节

每一章都是一支短短的动画课文：画面承担解释，旁白把解释说出来，小测与练习就在画面里完成。各档的参考书列在 [SKILL.md](../../SKILL.md)。一本新书从[开工前那轮对话](intake.md)开始。

## 目录

- 项目结构
- 流程
- 章节循环
- 团队

## 项目结构

一本课文书在 SKILL.md 的结构上多出这些：

```
books/<book>/
  book.pdf, sections.json      source and page map (private)
  pages/chNN/text.md, *.png    extracted reference material (private)
  style.json                  the agreed style every chapter anchors to
  chapters.md                 chapter map and status
  chapters/chNN.md            storyboard, errata, feedback
  images/                     inbox, SOURCES.md, image-requests.md, processing scripts
  review/chNN/                storyboard sheets, strips, check output
site/<book>/
  index.html, unit-art.js      cover + contents, unit sketches (cover.md)
  lib/engine.*, math.js, volume.*, contents.*, units.*   the engine, copied in by engine.py
  lib/book.css                 this book's engine settings and style overrides
  lib/*.js, img/               the book's element library and images (assets.md)
  chNN/index.html, audio/<lang>/   a lesson, its beat MP3s + timings.js
```

## 流程

1. **开工前那轮对话**（[intake.md](intake.md)）：和使用者一起找到 PDF，把它切开，说清这是本什么书，谈定先试做的一章与一个档位，建好书目录，按该档需要的方式定下外观，谈定模型并写 `style.json`（[core/style.md](../core/style.md)）。
   - 切分：`uv run --with pymupdf SKILL/scripts/outline.py books/<book>/book.pdf`；在章一级用 `--level N -o books/<book>/sections.json`。指向相邻书签之外的一章书签，会被移到放着它标题的那一页，或被丢掉，并给一条警告：去看看那些章的页面。没有可用的章书签时，先查看 `split_pages.py … --pages 1-12 --out books/<book>/pages`，按它的内容写页映射（schema：`outline.py --help`）。用 `split_pages.py … --sections books/<book>/sections.json --out books/<book>/pages --text-only` 抽出章节文字。
   - 给使用者看任何画面前，先用 `new_book.py lesson <book>`（[core/publish.md](../core/publish.md)）建好书目录；把谈定的共享组件一次做进书的元素库（[assets.md](assets.md)），并列进 `style.json`。
2. **样片。** 用章节循环做出选定的那一章，交给使用者判断。把他们的反馈并进 `style.json`，并在 `approved` 下登记这一章。
3. **其余章节与收尾**，当使用者想要整本书时：写 `chapters.md`，一章接一章地做（见下面「团队」），补完封面文字、目录与单元小图（[cover.md](cover.md)）。交付静态书目录、它的本地预览 URL，以及任何未解决的问题。

课程用书还可能要有已核验的引文链接、经过审阅的题库或 SCORM 包；只在书确实需要时才提供（[courses.md](courses.md)）。

## 章节循环

1. **阅读**这一章的 `pages/chNN/text.md`；当图示或缺失的文字需要看页面图时，用 `split_pages.py … --only chNN` 渲染页面。挑出要讲的想法、例子与小节。
2. **幕与旁白**：在 `chapters/chNN.md` 里列出各幕，写明每一幕说什么、哪个词触发哪个动作（[authoring.md](authoring.md)）。写 `content/<book>/chNN/narration.<lang>.json`，用 `tts.py` 配音（[core/sound.md](../core/sound.md)）。
3. **分镜，先排版**：每一幕排一到三个关键时刻，先不做动作，按真实尺寸放进真实页面，并拍成一张总览图（[scenes.md](scenes.md)、[diagrams.md](diagrams.md)）。这一章在元素库之外需要的东西，要么画出来，要么加进图片需求（[assets.md](assets.md)）。
4. **动作**：加上动作、镜头与题目（[questions.md](questions.md)）；API 与重放的不变量在 [core/engine.md](../core/engine.md)，数学与 LaTeX 在 [maths.md](maths.md)。
5. **交付检查**：对照分镜看一遍（[core/review.md](../core/review.md)），跑课文片检查（[checks.md](checks.md)），改错、复查、交付；报告未解决的问题。
6. **登记**：把这一章加进目录（`index.html` 里 `Contents.book` 的 `units`，[cover.md](cover.md)），设置上一章的 `CHAPTER.next`，更新 `chapters.md` 与 `chapters/chNN.md`。把新谈定的共享决定与反复出现的元素提升进 `style.json` 与元素库。用子代理时，这一步由协调者负责。

## 团队

大致的分工形状与协调者的职责在 [core/team.md](../core/team.md)；课文片按章节循环的步骤分工，章节一章接一章地做。

在样片阶段（[core/team.md](../core/team.md)），画面工在分镜图做好时就停下，把它作为回复交回；协调者拿给使用者看，再带着使用者的改动继续同一个工做动作。

1. **提取——小模型。** 从 `pages/chNN/text.md` 和它需要的页面图出发，按上一章的形状把源材料写进 `chapters/chNN.md`：按书的顺序列出要讲的概念以及书把它们讲得多难、词汇、每张图的目的（它显示什么、它的标签与箭头）、每道章末题考什么、有多难，以及源材料里可能有问题的地方（标出来，不下结论）。记录书教了什么，不是它的措辞：课文写自己的解释与例子，题目幕出自己的题，需要计算时答案用代码算出来——这样屏幕上不会重复书里的内容。`text.md` 里几乎空白的一页（一个标题加一个数字）通常是张没有文字层的图：把它渲染出来。
2. **旁白——中模型。** 从 chNN.md、[authoring.md](authoring.md)、`style.json` 与上一章已验收的章节（它的幕表与旁白就是范例）出发：裁定每个标出的问题（`## Errata`），按书的节奏选定要讲什么（并说明舍弃了什么），写幕表（画面显示什么、做什么，每个 `[[mark]]` 触发什么动作，视线往哪里去，需要哪些新视觉元素）、全部题目与旁白文件，然后跑 `tts.py`，确认每个标记都在 timings.js 里。计划要具体到换一个模型也能照着做。
3. **画面——强模型。** 从计划、`style.json`、上一章已验收的页面与元素库出发：先排分镜，再做动作、镜头与题目，把新的共享元素放进元素库，对最忙的几幕快速自看一遍并跑 lint。计划是计划，不是笼子。分镜与动作留在同一步做，否则下一个工得把整页重读一遍。分镜图回来时自己看一眼；在那里就能看见的问题，现在点出来最便宜。
4. **检查——小模型，只汇报**，与第 5 步并行：lint、`check.py`、`check_blank.py`、`overlap.py`、`still.py`、Firefox 里的 `perf.py`，以及一个从上一章改编来的 e2e 测试（第一章从 `assets/templates/e2e.py` 来，[checks.md](checks.md)），在 Chromium 与 Firefox 里跑。它报告问题并带上幕与时间，只改自己的测试。
5. **审片——中模型**，与第 4 步并行：对照分镜与已验收的章节把每一幕看完（[core/review.md](../core/review.md)）。小的局部问题它自己改，较大的问题列出来，带上幕、时间与建议改法。它的回复开头先列它看过的幕；若有漏掉的，把它发回去看完（继续一个工比新起一个便宜）。
6. **返工——强模型，只处理真正的问题**，即第 4、5 步留下的：给它一份只列出这些问题的简报，用 strips、`still.py`、lint 与两个浏览器里的 e2e 复查。
7. **登记——小模型。** 给它确切的改动：目录条目、上一章的 `CHAPTER.next`、封面上的章节数、`chapters.md` 与 chNN.md 里的状态行。然后跑 lint 与 e2e。