---
name: hoppinzq-tutorial
description: >
  把一个代码仓库同时做成「可交互的精读书卷」与「有旁白的演示片」，并把片子嵌进书卷：读者在书页里读到某段代码，
  同页就能播放讲解这一幕的动画（可跳幕、可静音、可离线）。三种模式可选：只生成教程（ProjectBook 书卷 + hoppinzq-read
  阅读器）、只生成视频（每章一支有旁白的交互片子）、两者都生成并强制交叉核对事实（旁白必须来自已验收的书卷内容）。
  融合 hoppinzq-read（拆解引擎与书卷 Schema）与 hoppinzq-video（分镜、配音、动画引擎、审片闸门），自包含、无外部服务。
  当用户提到：做一份源码教程带视频、给模块出教程和演示片、把代码库做成可读可看的课程、书卷嵌片子、
  hoppinzq-tutorial、教程+视频、源码讲解带动画——或要求「读起来 + 看起来」一起交付时使用。本仓库最常见的用法：
  给 hoppinzq-agent 的 01–25 号教学模块做「中文精读书卷 + 每章一支中文演示片」。
---

# hoppinzq-tutorial

一本书卷 + 一组片子，同一个交付目录。读者点开页面先读，读到关键处就地看动画；不需要在两个网站之间跳。

## 这个 skill 是什么、不是什么

- **是**：`hoppinzq-read` 与 `hoppinzq-video` 的**合并副本**（自包含）。两边的脚本、引擎、模板、参考文档都在这里，命令照原样能用。上游仍是权威源，改动由 `scripts/sync_upstream.py` 管（见 `NOTICE.md`）。
- **是**：把两者粘起来的那一层——`film_embed` 正文块、搬运器、postMessage 桥、编排器 `tutorial.py`、`tutorial.json` manifest。
- **不是**：新的动画引擎、新的渲染框架。画面能力不够就回上游改，别在这里造第二套。
- **不做**：部署、上架、账号、CDN。交付的是一个能直接 `npm run dev` / `npm run build` 的静态目录。

## 三条流水线与模式

开工前**必须**用一轮提问定这三件事（不要替用户假设）：

| 问题 | 选项 | 写进 manifest |
|---|---|---|
| 这次要什么？ | `book` 只书卷 / `film` 只片子 / `both` 两者 | `mode` |
| 顺手导出 MP4+SRT 吗？（上传视频平台用，**不进页面**） | 要 / 不要 | `films[].exportMp4` |
| 每章一支片子，还是只给整本一支总片？ | 每章（默认） / 总片一支 | `films[]` 条数 |

`both` 的硬顺序：**书卷先写完并 0 ERROR，才准给片子配音**。理由很简单——旁白必须来自已经站得住的内容；先配音再改书，声音就白做一次。

三条流水线的细节与合并点见 [references/tutorial.md](references/tutorial.md)。

## 一页流程

```
1  选目标仓库 → 读它（规模、入口、能不能真跑测试） → 定模式/MP4/语言/音色
2  tutorial.py new <书> --repo <路径> --mode <模式>      # 建工作目录：app 快照 + site/ + books/ + content/ + tools/
3  plan：一份合并写作计划（每章 sections 要点 ↔ 该章幕表 ↔ 源码文件/行号）
4  书卷：按 hoppinzq-read 的五阶段写 <id>.book.json → validate_book.py --repo <目标仓库> → 0 ERROR
5  片子：按 references/video 的纪录片档做每章一支 → lint.py / check.py / 审片轮 → 通过
6  tutorial.py embed：片子镜像进 app/public/films/ + 注桥 + 自动生成分幕清单 + 更新 manifest
7  往书卷对应章插入 film_embed block → 再跑 validate_book.py --public-root（这次会查片子资源闭包）
8  tutorial.py build → npm run build → 浏览器实测（画面、声音、跳幕、控制台 0 错误）
9  交付：一个目录，含书卷 JSON、public/films/（提交进 git）、以及可选 export/ 的 MP4
```

## 关键约定

- **交付目录**：`<书>-tutorial/`，里面 `app/` 是阅读器（含 `public/films/`），`site/ books/ content/ tools/` 是片子的制作源。`public/films/` 入库，`node_modules/ dist/ export/ tools/ffmpeg/` 不入库。
- **片子是镜像搬运，不改写路径**：`public/films/` 保持 `site/` 的相对结构原样（共享 lib 布局与每书 lib 布局都兼容）。为什么不归一化：`music()` 的字面量、CSS 的 `url()`、引擎运行时拼的音频路径三类暗礁一次绕开，零重写=零重写错误。代价：一本书不是自包含单元，摘单片外发要靠搬运器打闭包。
- **`film_embed` 的 `src` 不带前导斜杠**：`films/<slug>/ch01/index.html`，渲染时按 app 根解析（写死 `/films/…` 在子路径托管下会 404）。
- **幕 id 是身份，不是序号**；`beats[].at` 是**幕内秒**（引擎 `P.t` 坐标，含 `pre`），不是全片绝对秒。重配旁白会让绝对秒全漂，id 不会。
- **深链靠注入的桥，不改 vendored 引擎**：桥脚本注入在搬运后的副本页里（一行 script tag），引擎本体一个字节不动。桥不可用时退化成 `?beat=N&t=S` 的暂停定格帧——多一次点击，但链路不断。
- **能真跑就跑**：测试/CLI 的输出留进 `tools/<书>/`，画面里的数字要能追到它。书卷的 `relatedFiles` 路径、片子里出现的文件名与数字，都必须是锚点表里真有的东西。

## 闸门（`both` 模式必须全绿）

```bash
python scripts/sync_upstream.py --check          # pristine 副本与上游逐字节一致
python scripts/style_selftest.py                 # 文风规则与 content-guide 同步、金标准书 0/0
python scripts/film_selftest.py                  # film_embed 校验分支的正反例
python scripts/validate_book.py app/src/data/imported-books/<id>.book.json \
    --repo <目标仓库> --public-root app/public    # 结构 + 文风 + 片子资源闭包
python scripts/lint.py app/public/films/<书>      # 片子侧：全局名、语法、幕、标记、音频
python scripts/tutorial.py check <书> --browser   # 浏览器实测：404、页面错误、桥握手、声音真解锁
python scripts/tutorial.py build <书>             # npm run build + dist/films 齐全
```

「有声音」必须被机器验一次：桥回的状态里 `afail===false` 且 `AudioContext.state==='running'`。人耳在自动化里不可靠，静默的片子比粗糙的片子更糟。

## Windows 事实（本机已踩）

- 控制台是 GBK：中文提示会显示成乱码，但**文件本身是 UTF-8**。验证看退出码与文件内容，别信终端回显；需要读输出时加 `PYTHONIOENCODING=utf-8`。
- 系统默认 `python` 是 3.14 预发版且 numpy 坏：纯标准库脚本直接 `python`；带 numpy/PIL/playwright 的走 `uv run --python 3.11 --with …`，并设 `UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple`。
- `PATH` 上的 ffmpeg（`~/bin/ffmpeg.exe`，n7.1）是精简版（缺 `alimiter`/`afade`/`ebur128`）：需要完整滤镜时前缀全量版目录（**Git Bash 必须是 `/c/…` 形式**，Windows 风格 `C:\` 前缀会被静默忽略）：
  `/c/Users/Administrator/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-9.1-full_build/bin:$PATH`——该 bin 里 `ffmpeg.exe`/`ffprobe.exe`/`ffplay.exe` 齐全（`level.py` 的 `alimiter`、`music.py` 的 `afade`/`ebur128` 都能用）。
- 浏览器：`CHROME="C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"`。
- 端口：8765 在 Windows 上常被双监听占着 → 手动 `serve.py` 用 8799；`tutorial.py check/export` 已改为绑定系统分配的空闲端口（`start_server(..., 0)`），不会和残留的 8799 服务双监听打架；app dev 3000、preview 4173。
- **装 app 依赖必须 `npm install --legacy-peer-deps`**：上游 read 快照的 `package.json` 写 `esbuild ^0.25.0`，而解析到的 `vite@8.4.2` 要 peer `^0.27 || ^0.28`，裸装直接 ERESOLVE。`tutorial.py` 已带这个 flag；这是上游依赖表的既有问题，不在这里 fork `package.json`（要修就回 `hoppinzq-read` 修）。
- **无桥片子不能当坏片处理**：外发或历史片子可能没注入桥。渲染器对「iframe 装好了但 12 秒收不到 ready」走 `degraded`（画面可看、chips 禁用、提示在画面内点播放），只有从未 load 或 `onError` 才进 `error`。本 skill 新 embed 的片子会自动注桥。

## 目录

```
SKILL.md  NOTICE.md
references/  tutorial.md（融合流程）  schema.md（含第 8 种块 film_embed）  content-guide.md  example-book.json  video/（上游全档）
scripts/     tutorial.py（编排）  sync_upstream.py  validate_book.py（fork）  film_selftest.py  style_selftest.py  + 上游 48 个
assets/      sylvaread-app/（阅读器，含 fork 的 bookSchema/ArticleRenderer 与新 FilmEmbed）
             embed-bridge.js  film_e2e.py  workdir.gitignore  templates/  scorm/
engine/      上游片子引擎（离线内置）
vendor/      UPSTREAM.json（权威源与哈希）  base/（fork 底本，供三方合并）
```
