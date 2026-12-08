# 书的目录、预览与导出

交付物是静态的：HTML、JS、CSS、MP3，没有构建步骤、没有后端、没有数据库、没有账号；阅读进度存在浏览器里（`localStorage`）。能跑的东西在 `site/<书>/`；源材料与制作记录都留在它外面。

## 开一本书的目录

每个新 slug 只做一次，站在放着 `site/`、`books/`、`content/`、`tools/` 的那一层执行：

```sh
python3 SKILL/scripts/new_book.py lesson|picture|documentary|shorts <书> [--chapter N] [--lang xx] [--maps] [--painted] [--clay]
```

`--clay` 给这四种档都加上可选的 Blender 场景与页面加载器；该档的页面骨架不变（见 [clay.md](../core/clay.md)）。

`new_book.py` 会先把引擎跑进 `site/<书>/lib/`（`engine.py` 默认用 skill 内置的 `engine/`，离线可用），再拷该档套件与模板（章节页、封面或系列页、示例旁白；绘本片还有纸质套件与 `sets.js`；片子用 `film.js` 或 `shorts.js`；带 `--maps` 时加地图套件；带 `--painted` 时加 `painted.json`）、拷该档的 `style.json` 模板到 `books/<书>/`，建好工作目录，并打印接下来的命令。slug 只能是小写字母、数字、连字符（它同时决定目录名和访问路径）；出现别的字符就停下并建议一个改法。已经存在的 `books/`、`content/` 文件（比如谈风格时先写好的旁白、已经谈完的 `style.json`）会保留，并在输出里点名。`site/<书>/` 已存在时拒绝执行；已有书要开下一章，是复制上一章目录再改 `CHAPTER`（`number`、`title`，并把上一章的 `next` 指过来）和自己的旁白文件到 `content/<书>/chNN/`。`--chapter N` 让新书从第 N 章开始（暂时没有 `next`）。各档文件会说下一步做什么。

同一份来源做几种形态时（*阿波罗 13 号* 做成纪录片、三条短视频、滚动页、可探索页），研究材料只用一个目录 `books/<来源>/`（放来源、事实、图片），每种形态自己的说明与 `style.json` 放进它子目录（如 `books/apollo-13/scroll/style.json`）；`new_book.py` 把 `style.json` 放在 `books/<书>/`，需要就手动挪过去。每种形态先读其它形态的 `style.json`，已经定下的不再问。

## 每本书都要守的

- 用谈定的主语言：旁白源文件是 `narration.<lang>.json`，章节页加载 `audio/<lang>/timings.js`，`CHAPTER.language` 要一致（默认 `en`；它决定取哪个音频目录）。`index.html` 与每个章节页的 `<html lang>` 也设成同一语言：播放器与目录页的界面文字跟着它（见 [engine.md](../core/engine.md)；阿拉伯语等右起书见 [rtl.md](../core/rtl.md)）。`new_book.py --lang` 会把语言写进它拷出的页面（阿拉伯语、希伯来语、波斯语、乌尔都语还带 `dir="rtl"`），并把该语言的一个 Edge 音色（在脚本的 `VOICES` 表里）写进旁白文件和新的 `style.json`；表里没有的语言和绘本片的角色表会保留套件自带的英文音色，脚本会逐个点名要重配。`voice` 与 `rate` 从 `style.json` 取；模板里看得见的文字（标题、导语、提示语）在样片之前就要译成主语言。**本仓库默认中文**：`--lang zh` 给出的正是 `zh-CN-YunxiNeural`（云希）。
- 一章的分钟数要出现在章节标题屏（`CHAPTER.minutes`）、目录卡片和系列页卡片上，三处同一个数字：`timings.js` 里各幕 `dur` 之和，加上每道练习题约 15 秒（`quiz()` 的每个条目），四舍五入到整分钟，最小 1 分钟。没有脚本会替你算（309 秒配音 + 10 个条目 = 7.7，写 8）。
- 每本书都有自己的引擎副本，靠 `engine.py` 保持同步（见 [engine.md](../core/engine.md)）。引擎和目录页的阅读进度键取自 URL 里的书目录名（见 [engine.md](../core/engine.md) 的播放器一节），所以搬书会重置读者的进度，除非在 `lib/book.css` 里设 `--progress-key`。
- 章节要能回到自己书的目录；书直接从 `/<书>/` 打开，不需要上一层的总目录页。除最后一章外每章都要设 `CHAPTER.next` 指向下一章。

## 本地预览与交付

播放音频必须走 HTTP：

```sh
python3 SKILL/scripts/serve.py 8765 site   # no-store，浏览器缓存不会盖住改动
```

打开 `http://localhost:8765/<书>/`。确认目录页能进章节、章节能回到目录、片中的参考链接能打开对应作品。交付 `site/<书>/`，附上预览命令与入口 URL、可看的章节数、还没解决的问题；源 PDF、抽出的页面图和旁白草稿不算交付物。把书放到书架上、以及部署上线，是另外两件事。

**本仓库（Windows）注意端口**：8765 常被别的服务占着，而且 Windows 允许两个进程同时 listen 同一端口，请求可能落到别人的站点上（表现为一路 404）。用 `netstat -ano | grep ":8765"` 看归属，不是自己的就换端口（例如 `serve.py 8799 site`），不要杀别人的进程。

## 多语言

旁白与画面文字先把一种语言做完。第二语言等书验收之后再谈：幕和题目的 id 不许变，加 `narration.<lang>.json` 和该语言的音频，并先和使用单位谈好"章节中途切换语言"该怎么表现，再动手。

## 导出视频

```sh
uv run --with playwright --with numpy SKILL/scripts/export.py chNN --url http://localhost:8799/<书>/ --out OUT
```

它把各幕渲染成 `OUT/chNN.mp4`（1080p，竖屏是 1080×1920，30fps）外加可一起上传的 `OUT/chNN.srt`（首字母是阿拉伯语或希伯来语的行前面加 U+200F，这样顺序才显示对）。画面靠拨时序取得、声音按页面自己的规则混，所以视频和网页一致；细节见 `export.py --help`（自带播放器的页面、非常规尺寸、来源标签）。

- 课文片的练习幕会被跳过，视频以一张 4 秒卡片收尾指向可交互的课文；`--link <章节 URL>` 会把课文地址写到这张卡上。绘本片与片子在自己的最后一场收尾（不要带 `--link`：那会多出一张标题链接卡）。带 `CHAPTER.film` 的片子里"要读者动手"的幕会保留：它按幕的 `hold` 秒数停住那张画面（第四槽写 `hold: 1.5`，默认 1.5；引擎忽略它），然后像读者已经操作过那样播下一幕。
- 每一幕第四槽里的 **`video`**：`video: false` 跳过这一幕；`video: S` 在幕内第 S 秒收尾，声音与字幕同时截断，不等待。只在网页上成立的游戏段落就这样出去（[listen-and-find.md](../picture-books/listen-and-find.md)；*小马过河* 只保留听音找物停点的第一句，写 `video: PRE8 + 3.6`）。运行会点名被跳过的幕，并对没有 `video` 标记的 `findWords` 停点发出警告。
- **响度。** 混音按 `--lufs` 做整体响度（默认 −16，视频网站与手机不会再往上推；YouTube 会把高于 −14 的上传放得更响），真峰值不超 −1.5 dBTP；运行会打印混出来的和 MP4 里的实测值（*小马过河* 第一场：混音 −19.9 LUFS，MP4 −16.1 LUFS / −1.7 dBTP）。`--lufs off` 保留页面自己的混音，只在会削波时才压低。`--jobs` 之外还需要完整版 ffmpeg（见下）。
- `--captions` 把页面自己的字幕直接画进帧里，就像开了字幕的读者看到的那样，不用 ffmpeg 的字幕滤镜（Homebrew 的 ffmpeg 9 既没有 `subtitles` 也没有 `drawtext`）。`--stems` 还会按页面播放的方式写出 `OUT/chNN.voice.wav`、`.effects.wav`、`.music.wav`（在做响度之前）：用来量某条底音相对某句台词（[effects-and-music.md](../films/effects-and-music.md) 有数值），或交给剪辑的人。
- `--to BEAT` 在那一幕之后停，方便先看开头；`--height 720 --fps 10` 出一份快速检查用的片子。跑失败时已有的 `chNN.mp4` 不会被覆盖。
- 帧由 `--jobs` 个浏览器同时取（默认 CPU 线程数的一半，最多 8），编码优先用能用的硬件 H.264，否则 libx264。82 秒竖屏短片在 20 线程 + NVIDIA 的机器上 45 秒，单浏览器 3 分钟。超过 `--timeout` 秒（默认 120）迈不过一幕就停下并点名是哪一幕哪一帧；机器忙时给它更长的超时或减少 `--jobs`。
- 视频文件很大（1080p 一集几十 MB，超过 Cloudflare Pages 这类静态托管的单文件上限）：上传到视频平台，不要塞进 `site/`。

**本仓库（Windows）实测**：PATH 上那个 ffmpeg（Remotion 带的精简构建）没有 `f32le` 输出格式，`export.py` 会在读第一条音频时报 `Requested output format 'f32le' is not known` 直接退出。解决办法是准备完整版 ffmpeg（离线也能拿到）：

```sh
UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple uv run --with imageio-ffmpeg python \
  -c "import imageio_ffmpeg, shutil; shutil.copyfile(imageio_ffmpeg.get_ffmpeg_exe(), 'tools/ffmpeg/ffmpeg.exe')"
PATH="/d/<仓库>/papermorph/tools/ffmpeg:$PATH" \
UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
CHROME="C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe" \
uv run --with playwright --with numpy python SKILL/scripts/export.py ch01 --url http://localhost:8799/<书>/ --out export --captions
```

`level.py`（`alimiter`）、`music.py cut`（`afade`）与 `music.py gaps/mix`（`ebur128`）同样需要完整版；给它们加同一个 PATH 前缀即可。宿主没装 Playwright 的 Chromium 时，`CHROME` 指到本机 Edge/Chrome 也能跑（`check.py` 的 Firefox 那一路需要 `uv run --with playwright playwright install firefox`，否则只跑 Chromium 一路并报缺 Firefox）。
