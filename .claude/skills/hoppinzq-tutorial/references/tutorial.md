# 融合流程：书卷 × 片子

这份文档讲**两边怎么接上**，不复述各自的细节：书卷写法见 [content-guide.md](content-guide.md) 与 [schema.md](schema.md)，片子做法见 [video/films/documentary.md](video/films/documentary.md) 等。上游各档在这里是 pristine 副本，权威仍是 `../hoppinzq-read` 与 `../hoppinzq-video`（见 `../NOTICE.md`）。

## 目录

- 两条流水线各自交付什么
- 合并点：plan 阶段的对齐表
- 事实一致性怎么保证
- embed：镜像搬运与桥注入
- 桥协议与退化路径
- manifest 状态机
- 常见误判

## 两条流水线各自交付什么

**书卷（read 侧）**：`app/src/data/imported-books/<id>.book.json` 一个文件。结构是 `chapters[] → articles[] → sections[] → blocks[]`，block 有 8 种（第 8 种是本 skill 加的 `film_embed`）。闸门是 `validate_book.py --repo <目标仓库>`：结构、文风、**代码逐字比对与行号范围**都要过。书不是网页，网页是 app 渲染出来的。

**片子（video 侧）**：`site/<片>/` 一份静态站（系列页 + 每章一页 + 音频 + lib）。一章 = 一支片子 = 一个 `chNN/`。闸门是 `lint.py`（全局名、语法、幕、标记、音频）与 `check.py`（两个浏览器真跑：页面错误、缺文件、逐幕时长、切边文字、调色板对比度），审片轮看 `strip.py` 总览图与 `shot.py` 静帧。

两条线各自的中间产物都要留在交付目录里（`books/` 分镜与风格锚点、`content/` 旁白、`tools/` 真实运行日志），因为**它们是可复现的证据**，不是垃圾。

## 合并点：plan 阶段的页面清单与对齐表

`tutorial.py plan`（或手写）先按 [granularity.md](granularity.md) 产出 `books/<书>/plan.md` 页面清单：
逐页 `pageType`、标题、targetFiles、8–14 节要点、图/表/代码/来源数量；再产出一张
**页、幕、源码**对齐表：

| 章 | 文章 | 片子幕 id | 讲的什么 | 证据（文件:行 / 日志行） |
|---|---|---|---|---|
| page: chunking-embedding | 循环只有一个 | `loop` | while 里那四步 | `Agent01.java:88–104`；`tools/…/run-module.log:12` |
| page: chunking-embedding | 工具的注册表 | `tools` | 六个 `tools.add` | 同上 `:22–33` |

这张表是后面所有核对的依据：写旁白时只能引用表里的文件与数字；`film_embed.beats[].id` 必须能在表里找到对应幕；
书卷每节的 `sources[]` 行号也必须落在这张表的证据里（`validate_book.py --repo` 会核对路径与行号存在性）。

**为什么必须先有表**：两边分开做时，最常见的失败不是动画不好看，而是**书说 A、片子说 B**——同一个函数一边写 `run_tool_loop` 一边念「工具循环」，或者片子引用了一行已被删掉的代码。

## 事实一致性怎么保证

`both` 模式按三层来，各层能抓的错不同：

1. **锚点表**（`tutorial.py anchors` 从书卷 JSON 抽）：`relatedFiles[].path`、`section.sources[].path/startLine/endLine`、`code_walkthrough.filePath/startLine`、`call_flow.steps[].functionName`、正文里的数字字面量。旁白与分镜只能引用这张表里的名字与数字。
2. **静态核对**（`check --facts`）：`narration` 与 `storyboard` 里出现的文件路径必须在目标仓库真实存在；出现的数字必须在锚点表或源文件里能找到。对不上的列成清单交人判断。
3. **语义核对**（导演审片轮）：机械检查抓得住名字与数字漂移，**抓不住释义错误**。旁白说「超时就杀进程」而代码是「超时后返回错误字符串」，只有读代码的人能发现。所以审片轮要在片子上，也要在书卷上各走一遍。

诚实的边界：这三层是**防漂移**，不是防错。别把它当成"事实已验证"的凭据写进交付说明。

## embed：镜像搬运与桥注入

`public/films/` 是 `site/` 的**镜像**，路径一个不改。算法：

1. 整份搬书目录（**含系列页 `index.html`**：引擎 boot 把「主页」按钮指到 `../#chNN`，不搬就是 404）。
2. 闭包扫描每个 HTML 的相对引用；凡逃逸到书外的（`../../lib/…`、`../../audio/bgm/…`）从 site 根按同一相对位拷进 `public/films/`；被引用的 CSS 再递归扫 `url()` 带上字体。
   **两个静态扫描看不见、但必须抓到的动态引用**（实测漏一个就每幕报 404）：`engine.js` 用 `new URL('volume.js', document.currentScript.src)` 运行时加载 `lib/volume.js`（HTML 属性与 CSS 里都搜不到）；章内**内联脚本**里的 `music('../../audio/bgm/part1.mp3', …)` 字面量（agent-01 的共享 BGM 就是这么来的，agent-02 的 BGM 在章内本地所以不需要）。02 号片子实测闭包 = 17 个逃逸引用（`lib/` 7 个文件 + 10 个 woff2）。
   另外 `SND.len` 在普通 boot 后**只填第 0 幕**（boot 只跑一幕），所以精确逐幕时长必须开 `?lengths` 才取得到；正常路径用 `pre + TIMINGS.dur + HOLD` 估算并在桥的 ready 消息里带 `durationsExact:false`——别把估算值当权威秒数写进交付说明（实测 `run` 真实 25.50s 而配音只有 22.14s，补间会拉长幕）。
3. 只搬点名那本书需要的东西（`agent-02` 的 BGM 在章内本地，就不需要 `site/audio/`）；`lib/` 与 `bgm/` 是共享位，多本书只存一份。
4. 共享位撞车（同名不同字节）→ **停手报错**，提示 `--isolate` 走「把这书的 `../../lib/` 改写成 `../lib/` 并把 lib 拷进书内」。这是唯一允许改写路径的逃生门，正常路径永不触发。
5. 注入桥：章 HTML 的 `lib/engine.js` tag 之后插 `<script src="../../embed-bridge.js"></script>`。幂等，已存在就跳过。
6. 先写 `<slug>.tmp/` 再换入（Windows 目录 rename 覆盖会失败：旧的先挪 `.old`）；逐文件 sha256 相同就跳过 → 可重入。
7. 自动生成分幕清单：解析 `audio/<lang>/timings.js` 与章 HTML 的 `BEATS`。**不能用裸 `\['id','title'` 正则**——幕函数体内有同形数组（`TOOLS`、`defects`）会误报；锚定模板形态 `['id', '标题', (m, D) =>`，第四槽取 `pre`/`minDur`。静态零命中或与 `TIMINGS` 不等 → 用浏览器读 `?lengths` 与 `BEATS` 取权威值；两路都失败 → `beats: []` + WARN，片子照嵌（chips 禁用）。
   清单里的 `beats[].at` 是**幕内秒**（引擎 `P.t`，含该幕的 `pre`），embed 取 `pre` 作为 `at`（旁白开始点），与桥的 `seek(beat, t)` 口径一致；不要写成累计片长。

镜像换来了零重写错误，代价是**单本书不再自包含**：摘一支片子发给别人必须让搬运器打闭包，删 `public/films/lib/` 会让所有书一起坏。

## 桥协议与退化路径

引擎是经典 script，API 以顶层 `const` 别名摊平：注入的经典脚本按名字可读可调，但**不在 `window` 上**——所以父页面直接够不着，桥必须注入 iframe 内部。

- host → film：`{source:'tutorial-host', cmd:'seek'|'play'|'pause', beat?:id|序号, t?:幕内秒}`
- film → host：`{source:'tutorial-film', evt:'ready', beats, durations}` / `{evt:'state', i, id, t, end, playing, started, done, afail, ctx}`

要用的引擎符号：`seek(i, play)`、`hideCover()`、`setPlaying(v)`、`evalTo(t)`、状态对象 `P`、`SND.len[]` 与 `SND.ctx`，以及**可重赋值的 `progress`**（boot 会调它一次 → 包装它 = 拿到"已就绪"信号）。

声音：`soundUnlock` 以 capture 挂在 window 上且**不检查 `isTrusted`** → 桥派发一个合成 `click` 就能建图并 `resume()`；封面与舞台的监听是元素级冒泡，target 为 document 的合成事件不会触发它们，因此没有副作用。被浏览器策略拒绝时引擎自己降级（画面照走、`P.afail=true`、用户真点后自动接回），所以**最坏情况是"没声音但能看"，不是空白**。

同源是自动播放的前提：`public/films/` 与父页同源，用户点父页的播放按钮即算顶层交互。跨源托管就必须在 iframe 内真点一次。

桥缺失/被 CSP 拦时退回 `?beat=N&t=S`：直达该幕的**暂停定格帧**，播放要点 iframe 内封面。校验器对"没有桥 tag"只报 WARN，因为退化路径始终是可用的。

## manifest 状态机

`tutorial.json` 的 `films[].status` 只能单向推进：

```
planned → scripted → voiced → animated → linted → checked → embedded
```

每一步只写自己的目录、只改自己的状态字段；失败保留现场，重跑从记录的步续。`exportMp4` 是 intake 问出来的，`tutorial.py export` **只认 manifest**：false 就拒绝执行（"当时选了不导出，要改就改 manifest"），避免默认导出把 10 MB 级文件悄悄塞进仓库。

## 常见误判

- **「03 号模块没做过片子」是错的**：`papermorph/site/` 里已有 01–08、11、13、14 共 12 支。要验证「从零到全」，用没片子的模块（09-permission、10-hooks、12-errorrecovery、15-sysprompt）。
- **想给代码批注加"点击跳片"按钮**：那要 fork `CodeWalkthrough.tsx`，改动面失控。v1 的跳幕由 `FilmEmbed` 自己的 chips 承担，`filmCue` 深链留作 v2。
- **想"顺手修一下" `papermorph/site/lib` 的引擎键**：它是上游旧版（`papermorph:review:`），与 skill 引擎差 1 行。按字节原样搬、drift 记进 manifest，悄悄替换会让已验收的片子变成未验收。
- **把 MP4 当页面主形态**：MP4 字幕烧进画面、关不掉，且没有幕级交互。它属于下载/视频平台，页面里嵌的是网页版。
- **用 file:// 打开交付目录测音频**：不行，必须 HTTP（`npm run dev` 或 `serve.py`）。
