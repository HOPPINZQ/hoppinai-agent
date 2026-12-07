# 出处与许可（先读这个）

`hoppinzq-video` 是 **Papermorph** 的重命名分支（2026-12-07 从 `~/.claude/skills/papermorph` 复制而来）。

## 来自上游

- 上游仓库：https://github.com/DozenTwelve/Papermorph ；在线样片：https://papermorph.diamonddoge.org/
- 引擎：`engine-v2.16`，已整份内置在本目录 `engine/`（离线可用）。各本书仍在 `site/<书>/lib/` 里各存一份完整副本，由 `scripts/engine.py` 同步。
- 本 skill 的内容（文档、脚本、模板、套件）原样来自上游，改动见下。
- **许可文本**：复制过来的目录里没有 LICENSE 文件。对外发布或分发之前，需要先到上游仓库确认它的许可并补一份 `LICENSE`；在此之前按"仓库内部教学使用"处理。

## 第三方组件（各自保留自己的许可，不随本 fork 改变）

| 组件 | 位置 | 许可 |
|---|---|---|
| Oswald、EB Garamond 字体 | `assets/templates/*/lib/fonts/`、各书 `lib/fonts/` | SIL Open Font License 1.1（同目录有 OFL 文本） |
| MathJax | `engine/vendor/mathjax/` | 随包 `LICENSE`，由 `engine.py --latex` 复制进书 |
| Natural Earth 地图数据 | 运行时下载到 `~/.cache/hoppinzq-video/ne/` | 公有领域 |
| Wikimedia Commons 图片与录音 | 每本书自己的 `books/<书>/…/SOURCES.tsv`、`FREESOUND-CREDITS.md` | 逐条登记（公版 / CC0 / CC BY） |
| Freesound 音效 | 每本书工程内 `public/audio/sfx/`（如用 video-shotcraft 那条线） | 逐条登记，CC BY 要署名 |

## 本 fork 做的改动

1. **改名与品牌**：`papermorph` → `hoppinzq-video`；`SKILL.md` 的名称与描述改成中文并按本仓库用法写（最常见的用途是给 hoppinzq-agent 的 01–25 号教学模块做中文演示片）。
2. **引擎内置**：`engine/` 随 skill 发行，`scripts/engine.py` 的 `source()` 优先用它，因此不再需要访问 github.com。缓存目录改成 `~/.cache/hoppinzq-video/`（旧的 `~/.cache/papermorph/` 仍可被 `--from` 指到）。
3. **汉化**：`SKILL.md`、`references/core/{style,publish,sound,engine}.md` 已全篇中文；其余文件按 `汉化清单.md` 继续。链接里的英文锚点已统一去掉（标题译成中文后必然失效）。
4. **本地化运行环境**：文档写入 Windows / Git Bash 的实际做法——PyPI 用清华镜像、Playwright 缺浏览器时用 `CHROME` 指向本机 Edge、PATH 上的精简 ffmpeg 缺 `f32le`/`alimiter`/`afade`/`ebur128` 时如何取完整版。
5. **存储键更名**（会让旧数据从头开始，不影响文件）：`engine.js` 的审片笔记键 `papermorph:review:` → `hoppinzq-video:review:`；`volume.js` 的音量记忆键同理；`scorm.py` 的包 id 前缀改为 `hoppinzq-video.`；`geo.py`/`topo.py` 的地图缓存目录改为 `~/.cache/hoppinzq-video/ne`。
6. **向后兼容保留**：`paint_openai.py` 先读 `~/.config/hoppinzq-video/.env`，仍回退 `~/.config/papermorph/.env`；黏土模板的脚本查找路径同时保留两个 skill 目录；上游 release 资产名 `papermorph-{ref}.tar.gz` 与 `DEFAULT = 'DozenTwelve/Papermorph@engine-v2.16'` 属于下载协议的一部分，**不改**。

## 术语对照（本仓库口径）

beat=幕 · style.json=风格锚点 · director round=导演审片轮 · contact sheet=镜头总览图 · still=静帧 · strip=动作条 · kit=套件 · intake=开工前那轮对话 · authoritative source=权威源（与 CLAUDE.md 一致）· capability=能力包 · hook=钩子

本文档汉化由本 fork 分批进行。
