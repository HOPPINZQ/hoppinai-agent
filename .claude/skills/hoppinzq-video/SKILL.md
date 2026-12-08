---
name: hoppinzq-video
description: 用 hoppinzq-video 做「会动的、有旁白的、可交互的静态网页片子」。四类成品：从教材 PDF 做课文动画（Lessons）；从故事、笑话、童话做纸偶动画绘本片（Picture books）；从一本书、一个观点或一段历史做旁白纪录片（Documentary）与竖屏短视频（Shorts，三分钟内讲清一件事）；以及两条不跑引擎的页面——滚动叙事（画面随滚动变化）和可探索的历史地图（逐年播放，读者点人物与地名）。用于选题规划、分镜、动画、练习题、旁白、封面等场景，触发语如"做下一章""把这个故事做成绘本""给这个模块做支演示片""做条竖屏短片""这个动画不对，改它""做一张 1920 年代的欧洲交互地图"。交付的是可以直接打开的静态文件；书架设计、上架、部署是另外的活。本仓库最常见的用法：给 hoppinzq-agent 的 01–25 号教学模块做中文演示片。
---

# hoppinzq-video

一套引擎出三档片子，另有两类页面跑在引擎之外：

- **课文片（Lessons）**：来自教材 PDF。每章是一小段讲课文的动画，画面自己把道理讲出来，旁白说一遍，随堂检测与练习就发生在画面里。
- **绘本片（Picture books）**：来自故事、笑话、童话。纸偶在布景前演的短片，可以全用代码画，也可以交给图像模型画，带配音、音效、音乐。
- **纪录片与短视频（Films）**：来自一本书、一个观点或使用者本人的论证。纪录片是旁白 + 公版图片 + 文字 + 地图，画面跟着声音走；短视频是竖屏 900×1600，三分钟内讲清一件事。
- **滚动叙事与可探索页面**：把片子的素材改成读者自己控速度的页面——滚动时画面随之变化；或在地图上逐年播放历史，人物与地点可点。每一类只有一个页面、一个自己的播放器：没有幕（beat），没有 `chNN/`。

三档片子共用一张 SVG 舞台（横屏 1600×900，竖屏 900×1600）加一个播放器；**幕（beat）**把一段配音与一串有时序的动作绑在一起。好片子的四条标准：**活**（东西会动、有重量、有节奏）、**稳**（每一刻都能读成一张完整的画，文字贴着它说的东西）、**真**（动作、标签、数字在任何一刻都对得上）、**顺**（不卡，Firefox 也一样）。

画面该长什么样，取决于这本书和使用者，所以动手前先谈一轮，谈完落进 `books/<书>/style.json`：使用者的原话、选定的外观、配音、每一步用哪个模型，之后是已验收的各章。每一章都照着它做；具体每幕怎么排版、怎么编排动作，由你对照它和已验收的章节自己判断。使用者的要求优先于默认值。讲解、例题、插图一律重做（不要抄原书位图）；源 PDF、页面图、抽出的正文都不许进交付目录，也不许进版本控制（`.gitignore`：`*.pdf`、`books/*/pages/`）。skill 做出来的章节只是初剪：先过审片轮，再给使用者看，才谈得上发布。

## 先选档

先读该档的第一篇，再按当前步骤需要读别的。下面每个文件都从这里链过去，不用靠文件互相找。

| 使用者带来什么 | 档位 | 先读 | 后面按步骤读 |
|---|---|---|---|
| 教材 PDF（课程教材也算） | 课文片 | [lessons.md](references/lessons/lessons.md) | [intake.md](references/lessons/intake.md) · [authoring.md](references/lessons/authoring.md) · [diagrams.md](references/lessons/diagrams.md)（1 档）· [scenes.md](references/lessons/scenes.md)（2 档）· [assets.md](references/lessons/assets.md) · [maths.md](references/lessons/maths.md)（math.js、公式部件、LaTeX）· [questions.md](references/lessons/questions.md) · [figures.md](references/lessons/figures.md)（读者能动的图形）· [checks.md](references/lessons/checks.md) · [cover.md](references/lessons/cover.md) · [courses.md](references/lessons/courses.md)（引注、题库、SCORM：只在书本身需要时才用） |
| 故事、笑话、童话，或绘本 PDF（要用书里原有扫描图：见 [stories.md](references/picture-books/stories.md)） | 绘本片 | [stories.md](references/picture-books/stories.md) | [puppets.md](references/picture-books/puppets.md) · [effects-and-music.md](references/films/effects-and-music.md) · [painting.md](references/picture-books/painting.md)（手绘风）· [listen-and-find.md](references/picture-books/listen-and-find.md)（低龄听音找物小游戏） |
| 一本书、一个观点、一段历史，要做成旁白片 | 纪录片 | [films.md](references/films/films.md) | [documentary.md](references/films/documentary.md) · [effects-and-music.md](references/films/effects-and-music.md) |
| 竖屏、三分钟内讲一件事，投放到手机信息流（视频号、抖音、B 站竖屏、YouTube Shorts），或把长片改剪 | 短视频 | [films.md](references/films/films.md) | [shorts.md](references/films/shorts.md) · [effects-and-music.md](references/films/effects-and-music.md) |
| 片子的素材，或一个mostly靠地图和数字的说法，改成读者自己滚、画面随滚动变化的页面 | 滚动叙事页 | [films.md](references/films/films.md) | [scroll.md](references/films/scroll.md) |
| 一段要在地图上逐年探索的历史：边界会变、人会走（单页、自带播放器、不用引擎）；或沿一条路线、一个钟面、一张图解来展开的主题，全部重画 | 可探索页面 | [explore.md](references/explore/explore.md) | |

各档共用 core：

| 文件 | 内容 |
|---|---|
| [core/style.md](references/core/style.md) | 怎么向使用者提问、模型这一步怎么选、付费步骤（密钥、单价、台账、余额）、`style.json` |
| [core/publish.md](references/core/publish.md) | `new_book.py`、语言、片长分钟数、预览与交付、导出 MP4 |
| [core/sound.md](references/core/sound.md) | 旁白文件、配音、响度、字幕 |
| [core/review.md](references/core/review.md) | 怎么看自己的片子动起来、抽帧、流畅度、导演审片轮 |
| [core/team.md](references/core/team.md) | 用子代理做章节、协调者、并行工 |
| [core/engine.md](references/core/engine.md) | 播放器与绘图 API、时序、相机、性能、坑 |
| [core/rtl.md](references/core/rtl.md) | 只在右起书（阿拉伯语、希伯来语、波斯语、乌尔都语）时读：页面方向、混排行、行内公式 |
| [core/clay.md](references/core/clay.md) | 可选的 Blender 黏土画面，各档都能用：底板、精灵、条带、共享道具、渲染与检查 |

先按该档的 intake 谈，直到 `books/<书>/style.json` 里有使用者的答复：`new_book.py` 会在谈的过程中途把模板拷进去，所以如果文件里的 `words` 还是"使用者的原话……"占位，说明这一轮没谈完。已经给过的答复和已经验收的章节要复用，别重问。

## 参考片

参考片是标尺：要达到的水平，不是照抄的格式。每一部都是上游仓库（https://github.com/DozenTwelve/Papermorph）里的 `site/<slug>/` 目录，线上在 `https://papermorph.diamonddoge.org/<slug>/`；有 checkout 就读本地，没有就从上面两个地址取其中一个。各档文件会点出为某一步该打开书里的哪个文件。

| 档 | 片子（slug） |
|---|---|
| 课文片 | 1 档：*Elementary Algebra*（`elementary-algebra`）、*Math Notebook*（`math-notebook`）；2 档：*Science*（`science`）；读者能动手的图形：*Linear Algebra*（`linear-algebra`）；浅底深墨的黑板：`physics-notebook`；Blender 黏土：*Physics*（`physics-clay/ch09`，含共享黏土套件） |
| 绘本片 | *小马过河*（`little-horse`）与 *小红帽*（`little-red-riding-hood`）：全部代码画，角色由 ElevenLabs 配音，含一个听音找物停点，最新也最标准；*笑话集*（`joke-collection`）：手绘布景 + 代码纸偶 + 分集；*Millions of Cats*（`millions-of-cats`，Wanda Gág，1928）：把扫描原书自己的图抬成布景与纸偶（未上架） |
| 纪录片 | *疯癫与文明*（`madness`，按福柯，十分钟）、*瘟疫*（`pandemic`）、*射象*（`shooting-an-elephant`，读者要动手的那一支） |
| 短视频 | *疯癫与文明* 短视频（`madness-shorts`；第 1 集《船》是完整示例）、*瘟疫* 短视频（`pandemic-shorts`） |
| 滚动叙事页 | *瘟疫* 滚动页（`pandemic-scroll`，由纪录片改剪） |
| 可探索页面 | *魔术师年代*（`time-of-the-magicians`，1919–1929 的欧洲，没用探索套件手画）、*重绘的地图*（`meiji`，1868–1878 的日本，探索套件的出处） |
| 同一份来源，四种形态 | *阿波罗 13 号*：一篇维基条目对照 NASA 记录核实后，做成纪录片（`apollo-13`）、三条短视频（`apollo-13-shorts`）、滚动页（`apollo-13-scroll`）、可探索页（`apollo-13-explore`） |

*Tulip Mania*（`tulip-mania`）是只用这套文件、不靠任何额外帮助做出来的测试片；各文件里点到的坑都来自它。

## 工程目录

```
books/<书>/                  私有：源材料、style.json、分镜、美术、review/（各档文件列自己的清单）
content/<书>/chNN/           narration.<lang>.json 与配音缓存
tools/<书>/                  测试、音频脚本、证据
site/<书>/                   静态成品（只有这个交付）
  index.html                 封面与目录，或系列片首页
  lib/                       引擎（由 engine.py 同步）、lib/book.css（这本书的设置）、该档套件、这本书自己的零件
  img/                       这本书的图
  chNN/index.html, audio/<lang>/   一章或一集，它的各幕 MP3 与 timings.js（纪录片与绘本片还有 audio/sfx/、audio/bgm/）
```

滚动页和可探索页没有 `chNN/`：`site/<书>/index.html` 就是那页，带自己的 `lib/` 与媒体（见 [scroll.md](references/films/scroll.md)、[explore.md](references/explore/explore.md)）。

`SKILL` 指本 skill 的绝对目录；`<书>` 是 slug，`<lang>` 是主语言代码。`new_book.py` 开任何一档的书（见 [core/publish.md](references/core/publish.md)）。

需要：`uv`、`ffmpeg`/`ffprobe`、Edge TTS 的联网（或本地 Kokoro）。引擎已内置在 `SKILL/engine/`，离线可用，只有明确要换引擎时 `engine.py` 才去 github；付费步骤才需要 OpenRouter 密钥（`paint.py`、`eleven.py`、`video.py`；`paint_openai.py` 用 OpenAI 密钥）；Playwright 浏览器（`uv run --with playwright playwright install chromium firefox`；跑不起来就把 `CHROME` 指到本机已装的 Chrome / Chromium / Brave / Edge）。预览：`python3 SKILL/scripts/serve.py 8765 site`（禁缓存）。

**本仓库（Windows）实测要留意的两件事**：

1. 本机 PATH 上的 ffmpeg 是精简构建（Remotion 带的那个），没有 `f32le`/`alimiter`/`afade`/`ebur128`，`export.py`、`level.py`、`music.py` 会报 `Requested output format 'f32le' is not known`。用完整版：把 `PATH="/d/<仓库>/papermorph/tools/ffmpeg:$PATH"` 放到命令前面（`UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple uv run --with imageio-ffmpeg …` 可以离线装到那）。
2. 网络走国内镜像快：环境变量 `UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple`；Playwright 缺 Firefox 时 `uv run --with playwright playwright install firefox`，或直接用 `CHROME` 指向 Edge（`C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe`）。

可选的黏土外观：Blender（在 Apple M1 Metal 上用 5.3.0 测过），它的 Python 提供 `bpy`、`mathutils`、`bmesh` 和 NumPy；渲染命令与设备检查见 [core/clay.md](references/core/clay.md)。

## 脚本

都在 `SKILL/scripts/`；每个脚本要用它 docstring 首行写明的 `uv run --with …` 来跑，才能看 `--help`（没有依赖包时连 `--help` 都会在 import 处停住）。

| 用途 | 脚本 |
|---|---|
| 每本书都用 | `new_book.py` 开书目录 · `serve.py` 无缓存预览 · `engine.py` 把引擎同步进各书 · `tts.py` 配音与逐词时间（`--lexicon` 给全局发音表，多音字与标识符见 [core/sound.md](references/core/sound.md) 的「多音字与标识符怎么念」） · `eleven.py` 用 ElevenLabs 做同样的事（付费） · `level.py` 统一响度 · `lint.py` 静态检查 · `check.py` 在 Chromium 与 Firefox 里查页面报错、控制台警告、各幕时长 · `shot.py` 按幕截图 · `strip.py` 分镜总览图与动作条 · `still.py` 找出画面不动的段落 · `playlog.py` 把声音、字幕对到画面上 · `perf.py` Firefox 帧时 · `export.py` 导出 MP4 与 `.srt` · `sfx.py` 合成音效 |
| 可选黏土外观（各档） | `claykit.py` Blender 几何、材质、正交渲染、WebP 打包与清单 · `clayprops.py` 共享的人物、车、树、地面、桌子与板子（两者都由 Blender 场景 import） · `check_clay.py` 图片解码、尺寸、条带帧、确定性运动 |
| 课文片 | `outline.py` 与 `split_pages.py` 页码地图与章节正文 · `check_blank.py` 空开场 · `overlap.py` 箭头压字 · `sprites.py` 图像处理步骤 · `refs.py` 核对过的引注 · `items.py` 题库 · `scorm.py` LMS 包 |
| 绘本片 | `mouths.py` 口型 · `join.py` 一场一条 clip · `bake_sets.py` 布景分层 · `bake_puppets.py` 纸偶位图 · `paint.py` / `paint_openai.py` 图像模型出图 · `painted.py` 把图放进书里 · `lift.py` 从扫描原书自己的图里抠出人物、布景、字 · `cutout.py` 图像模型的图铺在键色上再抠成纸偶部件与道具 |
| 可探索页面 | `topo.py` 从 Natural Earth 出地图的 TopoJSON · `explore.py` 检查、截图、Firefox 计时与旁白文件（手画的页面只跑不需要套件的那几项） |
| 纪录片 / 短视频 | `commons.py` 找公版图片与录音、记许可，并据日志生成致谢清单 · `prep.py` 照片版 / 线稿版 / 满幅版处理 · `trace.py` 会自己画自己的线稿 · `video.py` 用静帧生成一段动片 · `frames.py` 把动片按统一处理切成帧 · `geo.py` 从 Natural Earth 出地图套件的数据 · `music.py` 把一首曲子剪到片长、垫在旁白间隙、逐句对音量 · `safe.py` 竖屏安全区外的字 |

`silence.py`、`ledger.py`（唯一的成本台账：日期、章节、文件、模型、做了什么、花费）、`browsers.py` 是被别的脚本 import 的助手。

## 上下文

- 跟使用者谈的部分留在主对话里：intake，以及样片每一张图、每一个选择。能用子代理时，章节就组队做，每一步用使用者选定的模型，主对话当样片的协调者（能做到什么程度见 [core/team.md](references/core/team.md)）；没有子代理就在当前 agent 里按同样的步骤走，状态落文件。
- 需要时直接查引擎 API 和单个函数的实现；套件文件是拿来 copy 的，不要整篇读进来当说明书。
