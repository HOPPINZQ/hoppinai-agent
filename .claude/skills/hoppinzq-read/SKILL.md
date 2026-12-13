---
name: hoppinzq-read
description: >
  把任意本地代码仓库精密拆解成 hoppinzq-read「知识书卷」（拆解引擎）：AI 真实通读项目源码，
  产出一份符合 ProjectBook Schema v1.0.0 的教程 JSON，被前端渲染成实体书籍风格的交互式源码精读教程
  （分层架构蓝图、代码逐行批注、调用链步进、文件树符号索引、术语词典）。当用户提到：hoppinzq-read、
  生成书卷、拆解项目、代码精读、源码教程、把某个仓库/项目做成可读的教程、知识书卷、ProjectBook、
  zread 风格文档、出一份源码导读——即使用户没有明说"书卷"，只要意图是"想把一个代码库变成人可读的教程"，
  也应使用本技能。
---

# hoppinzq-read — 本地项目 → hoppinzq-read 知识书卷 JSON

hoppinzq-read 是一个"实体书籍"风格的源码精读平台：界面上看不到任何内容写死在组件里，全部教程内容
来自一个符合 `ProjectBook` 类型的 JSON。你的工作就是充当**源码拆解引擎**——真实通读目标仓库的源码，
把它编译成这份 JSON。生成质量取决于你是否真的打开文件读了代码：凭空推测的架构、虚构的行号、
套话式讲解，用户翻开第一页就会失去信任。

## 产出物与入库路径

最终交付一个文件：`<book-id>.book.json`（UTF-8、无注释、无尾逗号），入库方式二选一：

1. **首选（自动装载）**：写入 SylvaRead 仓库的 `src/data/imported-books/` 目录。App 启动时
   会自动装载该目录下所有 `*.json` 并出现在左上角「项目切换器」中，用户刷新即读，零手工操作。
2. **独立部署（技能自带阅读器）**：环境中没有 SylvaRead 仓库时，把技能内前端快照
   `assets/sylvaread-app/` 整个复制到用户工作目录，`npm install && npm start` 一键启动
   （缺 dist 自动构建、起静态服务并打开浏览器；热更新用 `npm run dev`）即得到一个
   开箱阅读器（已含自动装载逻辑与出厂 welcome 书卷）；书卷 JSON 写入它的
   `src/data/imported-books/` 即可。该快照由 `scripts/sync_app_snapshot.py` 与主仓库保持同步。
3. **备选（异地交付）**：把 JSON 写到用户指定路径，告知其在 hoppinzq-read 页面打开
   「Skill 规范 → 导入与校验 JSON → 选择本地 JSON 文件」完成导入。

### 多教程并存与更新重发

- **多教程并存**：`imported-books/` 支持任意数量书卷 JSON，App 全部装载进项目切换器。
  一个仓库通常一本书；大仓库拆多卷（如 `<repo>-arch` 架构卷 + `<repo>-testing` 测试卷）也可以，
  只要 `id` 全局唯一。建议 `id` 与文件名都带目标仓库名（`<repo>.book.json`），避免不同教程互相撞 id。
- **更新已有教程** = 用相同 `id` **覆写同一个文件**。动笔前先 `ls src/data/imported-books/` 并读
  现有 JSON，沿用它的 `id`/`slug`/prev-next 阅读链；保存后 dev 服务器 HMR 即时生效，刷新即读新版本。
  不要留两个同 id 文件（加载顺序决定谁生效，另一本被静默跳过）。
- **目标仓库有新代码时的增量更新**：不必全书重写。先对现有 JSON 跑
  `validate_book.py --repo <仓库根>`——源码漂移会直接报 ERROR（`code` 片段逐字找不到、行号不符、
  路径消失），逐条回读源文件修复；新机制再补写 section 或整篇文章（记得接上 chapterTitle 与 prev/next）。

## 开工前先确认

1. **目标仓库路径**：用户没给就问，不要猜。确认路径存在且确实是代码项目。
2. **SylvaRead 根目录**：即包含本技能的项目根（`src/types/bookSchema.ts` 所在目录）。
   若在 SylvaRead 仓库内工作（本技能的项目级安装位置），当前工作目录就是；
   完全找不到该仓库时改用技能自带快照部署阅读器（见上文"独立部署"），不要因此放弃交付。
3. **规模判断**：统计目标仓库源码文件数与总行数，决定书卷体量（见下文"体量标尺"）。
4. **必读参考**：动笔写任何数据之前，完整阅读
   [references/schema.md](references/schema.md)（字段语义与渲染行为对照）与
   [references/content-guide.md](references/content-guide.md)（文风标准，阶段 4 动笔前还会强制再读一次）。
   样例 [references/example-book.json](references/example-book.json) 不只是骨架，**它是文字密度基准**：
   段落的具体程度、每段的信息密度、callout 标题的写法，照它写。

## 工作流：五个阶段

### 阶段 1 · 项目全貌与入口识别

读构建清单与说明文档，确定"这本书要讲什么"：

- 依次找 `package.json` / `pom.xml` / `build.gradle` / `go.mod` / `Cargo.toml` / `pyproject.toml`，
  以及 `README*`、`docs/`、`Makefile`、Docker/compose 文件。
- 填好书卷头部字段：`id`（kebab-case、全局唯一，重复会覆盖旧书卷）、`slug`、`title`、`subtitle`、
  `repoName`、`languageStack`（按真实占比取 3–5 项，带版本号更可信）、`license`、`summary`（全书导读）、
  `updatedAt`（当天日期）。
- `quickMetrics`：`filesAnalyzed`（目标仓库**全部源码文件**的估计数量，如 `rg --files | wc -l`，别虚报；
  它不等于 fileTree 收录数——后者只是精挑的骨干文件）、`coreModules`、
  `readingTimeMinutes`（≈ 全书各文章 readingMinutes 之和）、`entryPoints`（真实存在的主入口文件路径）。
- 在脑中建立主链路：一次典型请求/命令从哪进入、穿过哪些层、最后落到哪里。这本书就围绕它展开。

### 阶段 2 · 目录树与符号提取（fileTree）

不要复刻整个仓库目录，而是挑出**骨干枢纽文件**：

- 体量：小项目 8–15 个文件，中型 15–25 个，大型 monorepo 20–35 个。按"入口层 → 核心领域 →
  基础设施/存储"分层组织成 1–3 个顶层 `directory` 节点。
- 每个 file 节点必须读过头寸才有资格写入：`role`（一句话职责）、`language`、`linesOfCode`（真实行数）、
  `exportedSymbols`（真实导出的类/函数名）、`dependencies`（上下游模块名）、`summary`（设计说明，纯文本）、
  `linkedArticleId`（先占位，阶段 3 定下文章 id 后回填）。
- 挑 2–3 个最重要的文件附 `snippet`（核心入口片段，真实代码，5–12 行）。

### 阶段 3 · 三级目录编排（chapters → articles / subGroups）

参考 zread 的阅读路径组织书签导航（左侧目录就是这三级的投影）：

- **一级分组 `chapters`（3–4 个大类）**：推荐「快速开始」（概述/工程哲学/本地启动）、「深入解析」
  （核心机制逐篇）、「开发指南」（扩展点/测试/踩坑）。`id` 全局唯一、`order` 递增、`description` 一句话。
  「快速开始」的文章只交代框架与启动（架构图、概念段落、命令），**不贴源码**；逐行拆解从「深入解析」开始。
- **二级直属文章 `articles`**：如「概述」直接挂在大类标题下。
- **二级折叠组 `subGroups`**：同一机制的 2–4 篇文章归拢一组（如「核心请求运行时」下拆生命周期、
  并发控制），`defaultOpen` 控制初始展开。
- 每篇文章：`id`/`slug` 全局唯一；`chapterTitle` 必须等于所属**一级大类**的 `title`（不是 subGroup 的）；
  元数据 `readingMinutes`、`viewsLabel`（如 "1.2k 次研读"）、`scopeLabel`（如 "适用: 后端与架构师"）、
  `updatedAt` 全部真实合理；`leadSummary` 是书页首段导读，**纯文本**（不渲染 markdown）；
  `hasBotanicalBanner: true` 只给每章门面/概述类文章。
- **`prevArticleId` / `nextArticleId` 串成全书阅读链**：按建议阅读顺序跨越章节链接，首篇无 prev、末篇无 next。
- `relatedFiles` 必填（数组，可为 `[]`）：本页涉及的真实文件 + 一句话 role，读者点击可跳文件树。

### 阶段 3.5 · 写作计划（动笔前强制，先计划后写作）

不要边翻代码边写。把每篇文章的计划先落成清单（写在回复里或临时 markdown 文件均可），
没有计划的文章不许开写：

| 计划项 | 要求 |
|---|---|
| 论题 | 一句话：读完这篇读者能回答什么问题 / 会改哪里。写不出一句话，说明这篇该合并或删 |
| targetFiles | 2–6 个必读文件：这篇文章立论需要精读的源码（阶段 4 开写前逐篇 Read） |
| 必备清单覆盖 | 下面的 7 项必备内容各自落在哪一节；覆盖不到 5 项就换题或合篇，不要硬凑 |
| 块安排 | 哪节放 `code_walkthrough` / `call_flow` / `comparison_table` / `callout`，提前定好 |

计划的价值是把"内容少"在源头暴露：先确认每篇有足够的真实素材（文件、机制、坑、取舍），
再动笔；而不是写完两段发现没话可说。大仓库分篇时，**按机制拆篇、不按包拆**（跨包链路才是读者学不到的）。

### 阶段 4 · 正文 sections 与 block 写作

**动笔前必须先 Read [references/content-guide.md](references/content-guide.md)**——这是文风标准，
不是可选参考；下面的红线只是摘要，交付校验器会按该文档 §6 的规则 ID 逐条硬闸。

**每篇文章开写前，先 Read 阶段 3.5 计划里的全部 `targetFiles`**（相关函数/配置至少看头 60 行，
带足上下文再动笔）——这是内容变厚、变准的第一杠杆，禁止凭记忆写。

每篇文章 3–6 个 `sections`（`level: 2` 大节 / `3` 小节，`id` 全局唯一——右侧「本文目录」与 scrollspy
靠它定位），每个 section 1–4 个 blocks，每节 prose **至少 2 段**（只有一句话的"节"并入相邻节）。

**每篇文章的必备内容清单**（7 项，覆盖 ≥5 项才算合格；内容量由它决定，不靠凑字）：

1. **问题背景**：这段代码为什么存在、不写它会怎样。
2. **核心数据结构/契约**：关键类型、字段、状态机或接口约定，写真实名称。
3. **主流程**：`call_flow` 或架构图走一遍端到端链路。
4. **关键代码**：至少 1 个 `code_walkthrough`（核心机制篇 2–3 个），逐字片段 + 动机批注。
   例外：「快速开始」篇（概述与启动）不写这一项、不放源码，只交代框架、装配与启动命令。
5. **边界与失败模式**：什么输入/状态会出错，至少一条 `warning` callout 或批注。
6. **扩展点**：读者要加功能/改行为，动哪个文件、改哪个函数、会牵动什么。
7. **验证方式**：怎么确认改对了（命令、测试、日志、页面现象）。

块类型速查（详细字段见 references/schema.md）：

| type | 什么时候用 | 最需要注意 |
|---|---|---|
| `prose` | 观点与论证段落，每节 ≥1 | 全文**只有它和 callout** 渲染 `**加粗**` 与 `` `行内代码` `` |
| `callout` | 洞察/警告/架构说明框 | `variant` ∈ insight/warning/architecture；body 支持行内标记 |
| `architecture_diagram` | 全书至少 1–2 张，放概述/分层类文章 | 3–5 层 × 每层 2–3 节点；connections 的 from/to 必须是本图节点 id；节点 `filePath` 必须真实存在 |
| `code_walkthrough` | 核心机制文章的灵魂，每篇至少 1 个，核心机制篇 2–3 个 | 代码**逐字复制**自源文件（校验器会比对！）、不带末尾换行、12–40 行（校验器 <10 或 >40 会 warn）；`startLine` = 该片段在源文件中的真实起始行号；批注 `lineStart/lineEnd` 用**绝对行号**，落在片段范围内 |
| `call_flow` | 一条最有代表性的端到端请求/命令链 | 4–8 步，`stepNumber` 从 1 连续；每步 functionName/filePath 真实，input/output 写状态流转 |
| `comparison_table` | 设计取舍、新旧方案、技术选型对比 | 单元格是**纯文本**，写 `**` 会原样显示 |
| `file_responsibility_list` | 一章末尾的"模块文件职责清单" | path 必须真实（可点击定位）；keyDetail 纯文本 |

**写作红线**（完整标准与 11 类反例对照见 [references/content-guide.md](references/content-guide.md)）：

- 口吻 = 资深工程师手写技术博客：一段至少一个可验证锚点（真实文件名、函数/类名、数字、行号、
  代码里的常量）。指不出具体对象的句子，删掉或回去读代码。
- 讲取舍，不报菜名：为什么没用另一个方案、这条路径的代价、违背约定会出什么事故。
- 批注回答"**为什么这样写 / 在防什么 / 改了会怎样**"，不是"这行代码在做什么"。后者读者自己看得懂。
- 标题写成结论；callout 不写「注意」「阅读提示」「代码走读捷径」这类栏目名。
- 对读者称「你」。不写「本节将带你」「让我们一起」「综上所述」「零侵入」「彻底掌握」「心智模型」；
  校验器按黑名单以 ERROR 拦截。
- 覆盖优先、去水留干：删的是套话与重复，不是内容——每篇先把必备清单 7 项覆盖到位，再压缩表达。
  架构蓝图节点绑定真实文件（`filePath`、`targetArticleId` 必须真实存在）；代码片段不要改写/简化后
  再填行号——先 `Read` 源文件拿到 verbatim 片段与真实行号。

### 阶段 5 · 校验、修复、入库

写完 JSON 后**必须**运行校验器（纯标准库，python3）：

```bash
python <skill目录>/scripts/validate_book.py <产出.json> --repo <目标仓库根目录>
```

- 结构校验：id 唯一性与交叉引用、block 完整性、**批注行号是否落在片段内、代码片段与源文件是否逐字一致、
  所有文件路径是否真实存在**。
- **文风硬闸**（报告单列一组 `ERROR [style:规则ID] 字段路径: 说明`）：套话黑名单、模板开场、
  纯文本字段误用 markdown、占位符残留、空洞 call_flow IO、栏目名 callout 标题是 `ERROR`；
  抽象排比、加粗密度、流水账、缺锚点/缺取舍是 `WARN`。书级还有 `anchor_ratio`/`tradeoff_ratio`
  反查信息密度——**靠删小节躲黑名单会反向触发这两条**。
- `ERROR`（结构 + 文风）必须逐条修复后重跑，直到 exit 0 才允许入库；文风 ERROR 要**改写原句**，
  删掉空洞句就补上具体对象。`WARN` 逐条过目，有道理就顺手修。
- 确属误报才用 `--ignore-style <规则ID>` 豁免（仅本次运行，报告里会标注）；`--list-style-rules`
  查全表。不要习惯性豁免。
- 通过后写入 `<SylvaRead根>/src/data/imported-books/<book-id>.book.json`（目录不存在就创建）；
  同 `id` 文件已存在时属于**更新重发**，覆写前向用户确认。并告诉用户：`npm start` 一键启动后
  在左上角项目切换器选择《<title>》即可阅读；以后想更新，重新跑本技能覆写同一文件即可。
- **排障**：文件放了但切换器里不见 = App 的 `validateProjectBookJson` 运行时校验未通过，书卷被静默跳过——
  打开浏览器 Console 找 `[SylvaRead] imported-books entry skipped` 警告定位原因（通常是根字段或章节结构问题）。
- 顺手核对 `quickMetrics.readingTimeMinutes` 与各文章 readingMinutes 之和的一致性（渲染在侧栏底部，数字对不上很尴尬）。

## 体量标尺

| 目标仓库规模 | 文章数 | 架构图 | code_walkthrough | call_flow | glossary 词条 |
|---|---|---|---|---|---|
| 小（<40 文件 / <5k 行） | 3–6 | 1–2 | 3–6 | 0–1 | 6–12 |
| 中（40–300 文件） | 6–12 | 2 | 6–12 | 1–2 | 12–20 |
| 大（monorepo） | 12–20 | 2–4 | 12–20 | 2–3 | 20–30 |

**覆盖优先、去水留干**："宁少而精"针对的是套话，不是内容——zread 的密度来自每个核心模块
都有专节、都有代码、都有图，靠的是素材足而不是形容词多。每篇文章 8–20 分钟阅读量（3–6 个 sections），
核心机制篇可以更长；`readingMinutes` 按真实篇幅估，并与全书之和保持一致。
自检口径：合上一页，读者能不能说出"这段代码在防什么坑、我要改哪里"？说不出就是没写透，补素材。

## 十条硬规则（校验器全部强制，先背下来省一轮返工）

1. 所有 `id` 全局唯一：articles、sections、fileTree 节点；architecture_diagram 节点 id 图内唯一。
2. `article.relatedFiles` 是必填字段，没有就给 `[]`（App 直接取 `.length`，缺失会白屏）。
3. 每篇文章 `sections` 非空，每个 section `blocks` 非空，每个 chapter 至少有一篇文章。
4. `prevArticleId`、`nextArticleId`、`targetArticleId`、`linkedArticleId` 必须指向真实存在的文章 id。
5. `connections` 的 `from`/`to` 必须是同一张图内的节点 id，否则连线被静默丢弃。
6. `code_walkthrough`：`startLine ≤ lineStart ≤ lineEnd ≤ startLine + 片段行数 − 1`（绝对行号坐标系）。
7. 带 `--repo` 时，所有文件路径（relatedFiles、filePath、fileTree 的 file 节点、glossary.sourceFile）
   必须在目标仓库中真实存在，代码片段必须与源文件逐字一致。
8. 枚举不能自创：`icon` ∈ client/gateway/server/queue/database/cache/lock/auth/module/ai；
   `section.level` ∈ {2,3}；`callout.variant` ∈ {insight,warning,architecture}；`connection.style` ∈ {solid,dashed}。
9. 只有 `prose.paragraphs` 与 `callout.body` 渲染行内 markdown；leadSummary、表格单元格、批注 explanation、
   call_flow description、fileTree summary 等字段是纯文本渲染，出现 `**` 会原样显示。
10. JSON 严格合法：UTF-8、无注释、无尾逗号、无 `undefined`。

> 以上是十条结构性硬规则。文风另有硬闸（见阶段 5 与 references/content-guide.md），两者都 0 ERROR 才允许入库。

## 资源索引

- [references/schema.md](references/schema.md) — ProjectBook 逐字段参考 + 每个字段"渲染到哪里、什么行为"。**写数据前必读**。
- [references/content-guide.md](references/content-guide.md) — 文风标准：11 类 AI 味反例→正例对照、
  目标口吻、正向母题、自检清单（条目与校验器规则 ID 一一对应）。**阶段 4 动笔前必读**。
- [references/example-book.json](references/example-book.json) — 通过结构 + 文风双闸的样例书卷，
  **文字密度基准**：段落具体程度照它写。
- [scripts/validate_book.py](scripts/validate_book.py) — 交付前必跑的**结构 + 文风双闸**校验器（python3，纯标准库）。
- [scripts/style_selftest.py](scripts/style_selftest.py) — 文风闸的自测：AI 味反例必须被拦截、
  高质量段落不得误伤、规则 ID 与 content-guide 同步。改动校验器后跑一次。
- [assets/sylvaread-app/](assets/sylvaread-app/) — hoppinzq-read 前端工程快照：无仓库环境下
  `npm install && npm start` 一键起阅读器（自带 `scripts/serve.mjs`），书卷投放 `src/data/imported-books/`。
- [scripts/sync_app_snapshot.py](scripts/sync_app_snapshot.py) — 渲染器源码变更后，从主仓库
  重新同步上述快照（booksRegistry.ts 与 imported-books 为快照独有，不会被覆盖）。
