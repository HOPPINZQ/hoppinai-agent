# 出处与许可（NOTICE）

本 skill（`hoppinzq-tutorial`）把两个上游 skill 合到一起：做「可交互的精读书卷」的
`hoppinzq-read`，与做「有旁白的演示片」的 `hoppinzq-video`。合并采用**扁平布局**——
上游文件直接放在本 skill 根目录下（`engine/`、`scripts/`、`assets/`、`references/`），
不建 `vendor/` 子树，好让上游文档里的 `SKILL/scripts/xxx.py`、`engine.py` 找
`../engine` 这类路径原样可跑。

哪些文件跟上游逐字节一致、哪些由本 skill 自己拥有，记在
`vendor/UPSTREAM.json`（由 `scripts/sync_upstream.py` 生成，勿手改）。治理规则：

- **pristine**（189 个）：上游副本，`--apply` 直接覆盖。
- **forked**（4 个）：本 skill 拥有，同步时只报上游漂移，**绝不覆盖**；底本在
  `vendor/base/<相对路径>`。
- 其余是本 skill 新增、没有上游的文件，不在账本里。

```
python scripts/sync_upstream.py --check    # 逐字节比对 pristine；报告 forked 上游是否变过
python scripts/sync_upstream.py --apply    # 只覆盖 pristine，刷新账本
python scripts/sync_upstream.py --rebase   # 登记/更新 forked 底本（不执行合并）
python scripts/sync_upstream.py --selftest # 内置自测
```

---

## 权威链

### 视频 / 引擎内容

```
DozenTwelve/Papermorph@engine-v2.16
  → .claude/skills/hoppinzq-video（中文 fork；见其 NOTICE.md 与 汉化清单.md）
  → 本 skill 的 pristine 副本
```

- 上游仓库：<https://github.com/DozenTwelve/Papermorph> ；在线样片：
  <https://papermorph.diamonddoge.org/> 。
- 引擎 `engine-v2.16` 已整份内置在本 skill 的 `engine/`（含 `vendor/mathjax`），离线可用；
  `scripts/engine.py` 优先用它，不在时才回退 `DEFAULT` 指向的上游 release。
- 本 skill 的 `references/video/` = `hoppinzq-video/references/` 整棵树（只换了目录层级，
  避免与 read 侧的 `references/*.md` 同层撞名）。
- 其余 video pristine：`scripts/*.py`（48 个，不含 read 的
  `style_selftest.py` / `validate_book.py`）、`assets/templates/`、`assets/scorm/`。

### 书卷 / 阅读器内容

```
SylvaRead 主仓库
  → .claude/skills/hoppinzq-read/assets/sylvaread-app（快照）
  → 本 skill（除下面 4 个 forked 文件）
```

- `assets/sylvaread-app/` 是 SylvaRead 渲染器的免安装快照，由 `hoppinzq-read` 的
  `scripts/sync_app_snapshot.py` 维护；本 skill 只把它当上游，不反向回写。
- 其余 read pristine：`references/content-guide.md`、`references/example-book.json`、
  `scripts/style_selftest.py`，以及快照里除 4 个 forked 文件外的全部文件。

### 四个 forked 文件（本 skill 拥有）

| 文件 | 本 skill 的用途 |
|---|---|
| `assets/sylvaread-app/src/components/ArticleRenderer.tsx` | 渲染 `film_embed` block（交给 `FilmEmbed`） |
| `assets/sylvaread-app/src/types/bookSchema.ts` | Schema 增加 `film_embed` 类型 |
| `scripts/validate_book.py` | 校验分支接受并检查 `film_embed` |
| `references/schema.md` | 文档补充 Block 类型 8：`film_embed` 及其陷阱清单 |

这四个文件目前可能与上游一致，也可能已有本地改动；无论哪种，同步都**不比对内容、
不覆盖**。`--check` 只用 `vendor/UPSTREAM.json` 里的 `baseSha256` 判断「上游自 fork
以来是否变过」；变了会打印 `git merge-file <current> <base> <upstream>` 的命令，由人
工三方合并后再用 `--rebase --force` 接受新底本。

---

## 遗留副本：非权威，不参与同步

`.claude/skills/papermorph` 与 `papermorph/site/lib` 是更早的上游副本 / 工作副本，
**不是本 skill 的权威源**，`sync_upstream.py` 既不读也不写它们：

- 本 skill 只从 `hoppinzq-video` 与 `hoppinzq-read` 同步。
- `papermorph/site/lib/engine.js` 的引擎仍是旧键 `papermorph:review:`，与
  `hoppinzq-video/engine/engine.js` 相差 **1 行（`REVIEW_KEY`）+ 行尾差异（CRLF）**。
- 将来若要把这些遗留文件搬进来，必须**按字节原样带**、把差异记进 manifest（记为
  drift），不要顺手「修」它——它们属于历史产物，不是当前权威。

---

## 第三方组件（各自保留自己的许可，不随本 fork 改变）

| 组件 | 位置 | 许可 |
|---|---|---|
| Papermorph 引擎 | `engine/`（`engine.css/js`、`math.js`、`volume.*`、`contents.*`、`units.*`） | 上游仓库未随包提供 LICENSE（见下方警示） |
| MathJax | `engine/vendor/mathjax/`（同目录 `LICENSE`） | Apache License 2.0 |
| Oswald、EB Garamond 字体 | `assets/templates/*/lib/fonts/`（同目录 `OFL-*.txt`） | SIL Open Font License 1.1 |
| Natural Earth 地图数据 | 运行时下载到 `~/.cache/hoppinzq-video/ne/` | 公有领域（Public Domain） |
| Phosphor Icons | `assets/templates/shorts/lib/icons.js`、`icons-LICENSE.txt` | MIT |
| Wikimedia Commons 图片与录音 | 每本书自己的 `books/<书>/…/SOURCES.tsv`、`FREESOUND-CREDITS.md` | 逐条登记（公版 / CC0 / CC BY） |
| Freesound 音效 | 每本书工程内 `public/audio/sfx/` | 逐条登记，CC BY 需署名 |

### 关键警示（照抄上游 `hoppinzq-video/NOTICE.md`）

> **许可文本**：复制过来的目录里没有 LICENSE 文件。对外发布或分发之前，需要先到上游
> 仓库确认它的许可并补一份 `LICENSE`；在此之前按「仓库内部教学使用」处理。

本 skill 同样没有为继承来的目录单独附 LICENSE；上表列出的第三方文件各自带许可文本
的，以它们自己的文本为准。

---

## 本 skill 新增 / 改动了什么（不是上游）

1. **Skill 入口与教程流程**：`SKILL.md`、`references/tutorial*.md`、
   `scripts/tutorial.py`、`scripts/film_selftest.py`。定义「只做书卷 / 只做视频 /
   两者并做并交叉核对事实」三种模式。
2. **书卷里播片**：在 `bookSchema.ts` / `ArticleRenderer.tsx` 中加入 `film_embed`
   block，新增 `assets/sylvaread-app/src/components/FilmEmbed.tsx`（播放器 + 跳幕
   chips）与 `assets/embed-bridge.js`（章 HTML 的 postMessage 桥）。
3. **端到端与校验**：新增 `assets/film_e2e.py`；`scripts/validate_book.py` 与
   `references/schema.md` 增加 `film_embed` 的字段校验、引用核对与陷阱清单。
4. **工作目录模板**：`assets/workdir.gitignore` —— `tutorial.py new` 建工作目录时拷入，
   明确 `public/films/` 是交付物必须跟踪，`export/`、`tools/ffmpeg/`、`node_modules/`、
   `dist/` 不入库。
5. **Vendoring 治理**：`scripts/sync_upstream.py`、`vendor/UPSTREAM.json`、
   `vendor/base/`（4 个 forked 文件的上游底本）。

除以上文件外，其余内容按 `vendor/UPSTREAM.json` 的 kind 跟随上游；forked 文件的本地
改动请通过 `--check` 看上游是否漂移，再用 `git merge-file` 手工合并。