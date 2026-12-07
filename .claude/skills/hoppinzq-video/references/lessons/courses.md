# 课程选项

课程用书通常是在大学里的，有三种选项：已核验的引文链接、经过审阅的选择题题库，以及给 LMS 的 SCORM 包。默认一个都不开；只在书确实需要时（它引用了别人的作品、题目必须在发布前送审、或要放进 LMS）在开工前那轮对话里提出，并把选择记进 `style.json`。

## 引文

画面上点名的每一部作品（一个作者–年份、一项被引用的研究、一个书名）都能链到它，链接来自一份已核验的清单，绝不凭记忆。

1. **列清单。** 把每部被引用的作品加进 `books/<book>/refs.json`，作者、年份与完整书名取自源书自己的参考书目（`pages/*/text.md`）。键是 `surname-surname-year`（`scheper-hughes-lock-1987`）；`cite` 是屏幕上的标签（`python3 SKILL/scripts/refs.py --help` 会列出条目字段；像 World Health Organization 这样的团体作者写成 `{"org": "World Health Organization"}`）。
2. **查找。** `python3 SKILL/scripts/refs.py lookup books/<book>/refs.json --write`。只有当年份、第一作者与书名全都相符时，它才接受 Crossref DOI。对于没有 DOI 的书，它取引用年份那一版的 ISBN（Open Library），后者链到它的 WorldCat 记录。每一条 `NO CONFIDENT MATCH` 都要人工裁定：选对的那个候选，或一个可信的学术页面（`url`，例如 PubMed、JSTOR、ERIC、大学机构库）；两者都不成，就把引文保留为纯文本，并在章节文件里记下。
3. **核验。** `python3 SKILL/scripts/refs.py verify books/<book>/refs.json --write` 会解析每个 DOI 或 ISBN，对照条目检查，补全缺失的元数据并盖上 `verified`。修掉每一个 `FAIL`。
4. **构建。** `python3 SKILL/scripts/refs.py build books/<book>/refs.json site/<book>/refs.js`，并取消 `index.html` 与每一章里 `refs.js` 那一行的注释：目录末尾会多出一个链接，通往单独的 References 视图，列出每一部作品；每一章的结束卡会列出该章引用的来源。
5. **绘制。** `cite(p, key, { x, y, size, fill, anchor, weight, o: 0 })` 把标签画成带下划线的链接并返回它，可以像 `T` 一样接 `show()`/`tw()`；`str` 覆盖标签（例如单独画了姓名之后接 `'(1987)'`）。用 `T` 画出的文字、或卡片里与某部作品 `cite` 标签（或它的某个 `match` 字符串）相符的文字，会自动变成链接。点击引文会在新标签页打开来源并暂停课文；淡出的链接不接受点击或 Tab 焦点。讨论到但没画出来的作品放进 `CHAPTER.refs`，结束卡仍会列出它。

把引文画在它所支持的文字旁边，不要塞进长句里，这样链接是一个单独的、至少 24 px 高的目标。

## 来自题库的选择题

一章的选择题可以放在题库 `books/<book>/items/chNN.items.json` 里，而不是直接写在页面里，这样它们可以被 lint、由人在一张表里审阅，并在发布前批准。题库遵循 [mcq-item-writer](https://github.com/titulartarantula/mcq-item-writer) skill 的 JSON schema；那个 skill 按有证据依据的命题规则来写并 lint 题目（题干含问题、只有一个最佳答案、干扰项可信、每个选项都有反馈）。临时写的小测，直接在页面里写 `choice` 仍然可以。

给页面用的题库：

- **Ids** 沿用书的词缀：`c-…` 用于小测，`p-…` 用于练习（结束卡按前缀把它们加起来）。
- **卡片就是屏幕。** 把情境与引导语放进 `stem`；不要数据表或媒体（数据在幕里画出来，再问它）。选项要短到在卡片上一行放得下；三个选项放得进侧卡或 band 卡，四个只能在 `SCREEN` 上。
- **每个选项都有反馈**，两三句。引擎会加上 "Correct." / "Not quite."，所以不要以判断开头；如果写了，`items.py` 会去掉。
- **顺序。** 选项按写作顺序显示（不打乱）：把正确答案的位置分散到整章。

每次改题库后重建页面用的副本，不要手改 `items.js`：

```sh
python3 SKILL/scripts/items.py books/<book>/items/chNN.items.json site/<book>/chNN/items.js
```

章节在 `engine.js` 之后紧接着加载 `<script src="items.js"></script>`，并用 `quiz(TOPR, [mcq('c-attrib')], done)` 提问（[questions.md](questions.md)）。`items.py` 会拒绝卡片无法呈现的东西（多选题目、表格、媒体、没有唯一答案），并对尚未标为 `approved` 的题目给出警告。

## SCORM 包

给 LMS（Canvas、Moodle、Brightspace、Blackboard）里的课程，把做好的书打成一个 SCORM zip：

```sh
python3 SKILL/scripts/scorm.py site/<book>                    # SCORM 2004 4th edition, completion only -> dist/<book>-scorm2004.zip
python3 SKILL/scripts/scorm.py site/<book> --version 1.2      # older LMSs
python3 SKILL/scripts/scorm.py site/<book> --mastery 80       # also passed/failed at 80 %, once the whole book is finished
```

`site/<book>/` 保持不动；改书之后要重新打包。LMS 会启动 `launch.html`，它打开一个 SCORM 会话并在一个 frame 里跑这本书，所以章节之间切换会保持会话。构建会把 `scorm-bridge.js` 加到目录页，并在每一章的 `engine.js` 之后加载；它包装引擎的 `progress()` 与 `finishCard()`，每次启动时从 LMS 播种书的进度（LMS 是权威源），并把文件夹链接（`ch02/`）指向 `index.html`——许多 LMS 文件服务器需要这样。

| | SCORM 1.2 | SCORM 2004 |
|---|---|---|
| 完成：每一章的结束卡都到达 | `cmi.core.lesson_status`（带 `--mastery` 时为 `passed`/`failed`） | `cmi.completion_status`、`cmi.success_status`（带 `--mastery`） |
| 进度：完成的章数 ÷ 章数 | — | `cmi.progress_measure` |
| 分数：所有小测与练习的首次作答，每章取最好一次 | `cmi.core.score.raw` | `cmi.score.raw`、`cmi.score.scaled` |
| 每章一个目标（`ch01`、……），带状态与分数 | `cmi.objectives.n.*` | `cmi.objectives.n.*` |
| 续读（勾选、Continue） | `cmi.suspend_data`、`lesson_location` | `cmi.suspend_data`、`cmi.location` |

一章的结束卡出现时就算完成，和书里一样；学习者可以在步进条上直接跳过去，所以成绩应当取决于答案时要用 `--mastery`。链到别的书的文件夹的卡片（`units` 里的 `href`）会离开这个包，在 LMS 里不能用。

交付之前先检查包：`uv run --with playwright SKILL/assets/scorm/test/check_scorm.py dist/<book>-scorm2004.zip` 会在 `assets/scorm/test/mock-lms.html`（一个替身 LMS，显示每个 CMI 值）里打开它，通过文件夹链接打开一章，走到它的结束卡并检查续读。要手工点一遍，把包解压成 `pkg/`，放在 `mock-lms.html` 副本旁边，运行 `python3 SKILL/assets/scorm/test/serve.py <folder> 8781`（没有文件夹 URL，像 LMS 一样），打开 `http://localhost:8781/mock-lms.html?pkg=pkg&v=2004&reset`；不带 `&reset` 重新加载即可测试续读。在学习者使用之前，先在 SCORM Cloud（免费账号）上试一次，那是真实 LMS 的常用替身。音频占一个包的大部分：检查 LMS 的上传上限。Canvas 只给总结果打分；它不显示每章的目标。

## 检查它们

用 item writer 对一章的题库跑 lint（`python3 MCQ/scripts/lint_items.py books/<book>/items/chNN.items.json`，其中 `MCQ` 是 mcq-item-writer skill 的目录），修掉每一个错误；任何改动之后重建 `items.js`，然后每个卡片位置各答一道题库题，先错后对，看答完的卡片放得下且 Continue 可见。

对引用作品的一章，跑 `python3 SKILL/scripts/refs.py verify books/<book>/refs.json`，并在 `refs.json` 有任何改动后重建 `refs.js`。屏幕上每个作者–年份或作品名都应该是链接，且其键已核验；找缺失的、看不清的、或与其他目标重叠的链接，每章打开一个，确认它落到那部作品上。