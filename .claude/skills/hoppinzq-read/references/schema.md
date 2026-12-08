# ProjectBook Schema v1.0.0 字段参考

> 权威定义以 SylvaRead 仓库 `src/types/bookSchema.ts` 为准；本文补充每个字段**渲染到哪个界面位置、
> 触发什么交互行为**。写 JSON 时对着本文填，不要凭印象。
> **文字怎么写**（口吻、句式、信息密度）不在本文，见 [content-guide.md](content-guide.md)——
> 校验器会按其中的规则 ID 做文风硬闸，下文只标注与字段相关的规则。

## 目录

- [ProjectBook 根对象](#projectbook-根对象)
- [BookChapterGroup / BookSubGroup / BookArticle](#章节与文章)
- [ArticleSection 与 7 种 ArticleBlock](#正文-section-与-block)
- [FileTreeNode](#filetreenode-文件树)
- [GlossaryEntry / entryGuide](#术语表与启动指引)
- [渲染行为陷阱清单](#渲染行为陷阱清单)

---

## ProjectBook 根对象

| 字段 | 类型 | 渲染位置 / 行为 |
|---|---|---|
| `schemaVersion` | string | 固定 `"1.0.0"` |
| `id` | string | 书卷唯一键。同名 id 导入会**覆盖**旧书卷（自动装载目录里同名文件也是） |
| `slug` | string | 备用标识，kebab-case |
| `title` | string | 书页 H1 区域、导入成功提示 |
| `subtitle` | string | 题注 |
| `repoName` | string | 左上角「项目切换器」下拉、检索弹窗占位符、文件树页标题 |
| `languageStack` | string[] | 侧栏底部技术栈行只显示**前 3 项**，把最重要的排前面 |
| `license` | string | 元信息 |
| `updatedAt` | string `YYYY-MM-DD` | 侧栏书签页顶部"上次更新" |
| `summary` | string | 全书导读（Skill 规范页导出可见） |
| `quickMetrics.filesAnalyzed` | number | 侧栏底部"N 个文件"、文件树页头部 |
| `quickMetrics.coreModules` | number | 侧栏底部"N 个模块" |
| `quickMetrics.readingTimeMinutes` | number | 侧栏底部"约 N 分钟"——应≈全部文章 readingMinutes 之和 |
| `quickMetrics.entryPoints` | string[] | 真实主入口文件路径 |
| `chapters` | BookChapterGroup[] | 左侧书签三级目录（非空！App 首屏取 `chapters[0]` 定位默认文章） |
| `fileTree` | FileTreeNode[] | 「文件树图谱」页（必须是数组，导入校验的硬性字段） |
| `glossary` | GlossaryEntry[] | 「术语与启动」页词条列表 |
| `entryGuide` | object | 「术语与启动」页前置依赖 + 启动步骤（命令可一键复制） |

## 章节与文章

### BookChapterGroup（一级书签分组）

```jsonc
{ "id": "ch-quickstart", "title": "快速开始", "description": "先跑通本地实例，再按三层拓扑找入口", "order": 1,
  "articles": [ /* 直属文章 */ ], "subGroups": [ /* 可选折叠组 */ ] }
```

- `id` 全局唯一；`order` 数字（当前 UI 按数组顺序显示，保持与 order 一致）。
- `articles` **字段必须存在且为数组**（可以为 `[]`，此时文章全部放进 `subGroups[].articles`——
  App 运行时校验允许这种「只靠 subGroups 承载文章」的章节，但两者全空会加载失败）。
- `description` 当前主要作为写作意图备忘（未来可能展示）。

### BookSubGroup（二级折叠组）

```jsonc
{ "id": "sg-runtime", "title": "核心请求运行时", "defaultOpen": true, "articles": [ ... ] }
```

- `defaultOpen` 缺省视为 true；侧栏过滤搜索时子组强制展开。
- 子组内文章的 `chapterTitle` 仍填**一级大类**标题。

### BookArticle（书页主体）

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` / `slug` | ✅ | 全局唯一；prev/next/target/linked 都引用它 |
| `chapterTitle` | ✅ | 书页头部绿色小字；必须等于所属一级 chapter 的 `title` |
| `title` | ✅ | 书页衬线 H1 + 侧栏书签项文字 |
| `subtitle` | 可选 | H1 下副标题。**纯文本**，不渲染 markdown |
| `readingMinutes` | ✅ | 头部元信息"N 分钟" |
| `viewsLabel` | ✅ | 头部"N 次研读"类文案（自由文本） |
| `scopeLabel` | ✅ | 头部"适用: …"（自由文本） |
| `updatedAt` | ✅ | `YYYY-MM-DD` |
| `hasBotanicalBanner` | 可选 | true 时页眉叠加植物冠盖插画横幅；每章门面文章建议 true |
| `leadSummary` | ✅ | 页首导读段。**纯文本渲染**——出现 `**`/`` ` `` 会原样显示（`plaintext_markdown` ERROR）；15–90 字、一句钩子，禁「本节将/在…之前」式开场（`lead_opening`、`lead_length`） |
| `sections` | ✅ | 非空数组，见下 |
| `relatedFiles` | ✅ | `{path, role}[]`，可为 `[]` 但**不能缺字段**（App 直接 `.length`）。path 真实存在，点击跳文件树定位 |
| `prevArticleId` / `nextArticleId` | 可选 | 页脚"上一节/下一节"翻页卡片；必须指向存在的文章 id |

## 正文 Section 与 Block

### ArticleSection

```jsonc
{ "id": "sec-arch", "title": "系统全景架构", "level": 2, "blocks": [ ... ] }
```

- `id` **全局唯一**（成为 DOM 元素 id，右侧"本文目录"与 scrollspy 靠 `getElementById` 定位，
  重复 id 会导致锚点跳到错误位置）。
- `level`: 2 → H2 带叶形图标 + 下边框；3 → H3 且目录缩进。只能是 2 或 3。

### Block 类型 1：`prose`

```jsonc
{ "type": "prose", "paragraphs": ["段落一，支持 **加粗** 与 `行内代码`", "段落二"] }
```

- 每段渲染为独立 `<p>`（15.5px / 1.82 行高，适合 2–5 句的论证段）。每段至少一个可验证锚点
  （行内代码/文件名/符号/数字），否则 `prose_anchor` WARN、书级 `anchor_ratio` ERROR。
- 行内标记**只认** `**bold**` 和 `` `code` ``。列表语法（`- `、`1. `）、标题（`#`）、链接
  `[x](y)` 都不渲染，会原样显示（`prose_md_unsupported` ERROR）——要列表效果就拆成多个段落或改用
  callout/table。加粗只给术语/数字（`bold_sentence`、`bold_density` WARN）。

### Block 类型 2：`callout`

```jsonc
{ "type": "callout", "variant": "insight", "title": "设计洞察", "body": "支持 **加粗** 与 `代码` 的说明文字" }
```

- `variant` ∈ `"insight" | "warning" | "architecture"`（当前渲染同款米色框，语义留着做写作分类，
  未来接入配色区分；不要自创其他值）。
- 适合"一句话点破设计权衡/坑"，正文别超过 3 句（`callout_long`）。
- **title 写成结论**（「租户上下文必须最先进线程」），写成「注意」「代码走读捷径」这类栏目名会被
  `callout_label` ERROR 拦；title 是纯文本，不要放 `**`。

### Block 类型 3：`architecture_diagram`

```jsonc
{ "type": "architecture_diagram", "id": "arch-main", "title": "…", "subtitle": "…", "caption": "图 1.1 — …",
  "layers": [ { "id": "l1", "label": "接入层", "role": "路由与鉴权",
      "nodes": [ { "id": "n-gateway", "title": "Spring Cloud Gateway", "subtitle": "GlobalFilter 链",
          "techTag": "hoppin-gateway", "icon": "gateway",
          "filePath": "hoppin-gateway/src/.../AuthFilter.java",
          "responsibility": "…节点解析区正文…", "keySymbols": ["AuthFilter"],
          "targetArticleId": "auth-chain", "offset": { "x": 0, "y": 0 } } ] } ],
  "connections": [ { "from": "n-gateway", "to": "n-server", "label": "REST", "style": "solid" } ] }
```

- `id` 作为 React key，多图并存时保持唯一。
- **布局即数据**：每层 nodes 渲染为网格行（大屏 3 列），`label` 前自动编号 `01./02.`；
  每层 2–3 个节点最稳，≥4 个开始挤；`offset` 是像素位移（translate3d），仅在需要微调连线时使用，
  通常省略或 `{x:0,y:0}`。3–5 层为宜。
- `node.icon` 枚举 → 图标映射：client=显示器 / gateway=分支 / auth=盾 / server=服务器 / queue=工作流 /
  lock=锁 / database=数据库 / cache=层叠 / ai=CPU / module=硬盘（未知值回退硬盘，不要用）。
- 点击节点 → 底部「节点解析」区显示 `responsibility` + `keySymbols`（· 分隔）；
  有 `filePath` 出现「定位源码」按钮（跳文件树并选中该文件，**文件必须存在于 fileTree** 才定位得到）；
  有 `targetArticleId` 出现「精读章节」按钮。
- `connections.from/to` 引用**本图**节点 id，写错连线直接消失；`style`: `solid`=同步调用（实线）、
  `dashed`=异步/旁路（虚线）。`label` 只有选中相关节点时才显示，建议 ≤10 个字符。

### Block 类型 4：`code_walkthrough`（最容易出错，逐条核对）

```jsonc
{ "type": "code_walkthrough", "title": "Token 过滤器逐行批注", "filePath": "…/TokenAuthFilter.java",
  "language": "java", "startLine": 42, "summary": "一句话设计意图（渲染在代码框顶栏）",
  "code": "public void doFilterInternal(...) {\n  ……12–40 行逐字源码……",
  "annotations": [ { "id": "ann-1", "marker": "①", "lineStart": 45, "lineEnd": 47,
      "symbolName": "obtainAuthorization", "title": "双渠道提取 Token",
      "explanation": "为什么这样设计（右侧批注卡正文）" } ] }
```

- **行号坐标系**：渲染器显示的行号 = `startLine + 片段内第几行`。所以 `startLine` 必须是代码片段
  第一行在**真实源文件**中的行号（1-based）；`annotations.lineStart/lineEnd` 是**同一坐标系的绝对行号**，
  范围约束：`startLine ≤ lineStart ≤ lineEnd ≤ startLine + code.split('\n').length - 1`。
- `code` 必须从源文件**逐字复制**（含缩进），不要加省略号伪装、不要自行格式化——校验器用 `--repo`
  会拿它和源文件比对。省略中间部分就拆成两个 walkthrough。末尾**不要带换行**：片段行数按
  `split('\n')` 计算，尾随 `\n` 会让行数多数 1 行，越界批注得以漏网、渲染端还会多出一个空行号。
- 建议片段 12–40 行；每片段 2–5 条批注，`marker` 按序用 ①②③④⑤；批注 `id` 片段内唯一。
- `language` 只作为标签文字显示（无语法高亮），填 java/typescript/python/go 等。
- `summary` 写"这段代码解决什么/防什么"；留「代码设计意图概述」这类占位符会被 `placeholder_text` ERROR 拦。
- 批注 `explanation` 是纯文本——**不要写 `**加粗**` 或反引号**（`plaintext_markdown` ERROR）；
  内容回答"为什么/在防什么/改了会怎样"，不复述代码（见 content-guide §2-11）。

### Block 类型 5：`call_flow`

```jsonc
{ "type": "call_flow", "title": "分页查询请求生命周期", "trigger": "用户在管理台点击分页查询",
  "steps": [ { "stepNumber": 1, "title": "注入租户上下文", "filePath": "…/TenantContextWebFilter.java",
      "functionName": "doFilterInternal", "inputSummary": "Header tenant-id=1",
      "outputSummary": "ThreadLocal tenantId=1L", "description": "步骤说明（纯文本）" } ] }
```

- 步进器 UI：顶部"第 N 步"按钮 + 步骤轨道；`stepNumber` 从 1 连续递增（渲染为 `0N`）。
- 每步的 `filePath` 点击跳文件树；`inputSummary/outputSummary` 写**状态快照**（值形态：
  `Header tenant-id=1` / `ThreadLocal 已写入`）——写"请求""处理后的请求"或两步相同会被
  `flow_io_generic` ERROR 拦，全部纯文本字段。
- 选一条读者最想跟的主链路（HTTP 请求 / CLI 命令 / 事件消费），别把次要分支也做成 flow。

### Block 类型 6：`comparison_table`

```jsonc
{ "type": "comparison_table", "title": "分布式锁方案对比", "headers": ["方案", "一致性", "适用场景"],
  "rows": [ ["Redisson", "Redlock 近似", "高并发短临界区"], ["SELECT FOR UPDATE", "强", "低频管理操作"] ] }
```

- 每行长度必须等于 `headers` 长度；第一列自动加粗。**单元格纯文本**，不要 markdown 标记。
- 3–6 列、2–7 行为宜，窄页容器横向可滚但体验一般。

### Block 类型 7：`file_responsibility_list`

```jsonc
{ "type": "file_responsibility_list", "title": "本章涉及的骨架文件",
  "items": [ { "path": "src/graph/GraphBuilder.ts", "symbol": "rankHubFiles",
      "role": "依赖图与评分核心", "keyDetail": "BFS 可达性 + 出入度加权的具体细节说明" } ] }
```

- `path` 渲染为绿色等宽可点击（跳文件树），必须真实；`symbol` 蓝色等宽；`role` 右侧短标签；
  `keyDetail` 纯文本段落。

## FileTreeNode 文件树

```jsonc
{ "id": "dir-src", "name": "src", "path": "src", "kind": "directory",
  "children": [ { "id": "f-main", "name": "main.ts", "path": "src/main.ts", "kind": "file",
      "role": "应用主入口", "language": "typescript", "linesOfCode": 48,
      "exportedSymbols": ["bootstrap"], "dependencies": ["router", "pinia"],
      "summary": "设计说明（纯文本）", "snippet": "const app = createApp(App)",
      "linkedArticleId": "overview" } ] }
```

- 渲染：左侧递归树（根层目录初始展开）→ 右侧检视面板显示 path/language/linesOfCode、
  `role`（核心职责定位）、`summary`（设计说明）、`exportedSymbols`（蓝标签）、`dependencies`（/ 分隔）、
  `snippet`（代码预览框）、`linkedArticleId`（"阅读关联章节"按钮）。
- `name` 是显示名（文件取 basename）；`path` 是仓库相对路径，与其他块的 `filePath` 同坐标系——
  「定位源码」按钮通过 path 全等匹配选中树节点，**路径写法必须完全一致**。
- 空 children 的 directory 会渲染成不可展开的死节点，别生成。
- `linkedArticleId` 必须指向存在的文章。

## 术语表与启动指引

```jsonc
"glossary": [ { "term": "TenantLine", "category": "数据安全", "definition": "SQL AST 级租户隔离拦截器……",
                "sourceFile": "hoppin-framework/src/.../TenantLineInnerInterceptor.java" } ]
"entryGuide": { "prerequisites": ["JDK 17+", "Maven 3.9+"],
  "setupSteps": [ { "title": "启动后端", "command": "mvn -pl hoppin-server spring-boot:run", "note": "默认 48080 端口" } ] }
```

- `term` 衬线大字、`category` 灰色小标签、`definition` 正文、`sourceFile` 点击跳文件树（真实路径）。
- `setupSteps.command` 进入"复制命令"按钮，写**可直接执行**的真实命令（从 README/脚本里核实）。
- 术语 8–20 条：优先收项目自造的"黑话"（领域模型名、内部框架约定），不要收业界通识。

## 渲染行为陷阱清单

| 陷阱 | 后果 |
|---|---|
| `relatedFiles` 字段缺失 | App 直接读 `.length` → **运行时崩溃白屏** |
| section `id` 跨文章重复 | scrollspy/锚点跳到别的文章的位置 |
| 在 leadSummary/表格单元格/explanation/title 等纯文本字段写 `**` 或反引号 | 页面上原样显示星号；校验器按 `plaintext_markdown` ERROR 拦截 |
| 批注行号用了片段内相对行号（如 1,2,3） | 高亮匹配不到任何行，批注卡显示 L1-L3 但代码区无反应 |
| `code` 与源文件不一致（改了缩进/加了注释） | 行号全部错位；`--repo` 校验直接报错 |
| connections 写错节点 id | 连线静默消失，图看起来"断了" |
| node `filePath` 指向 fileTree 里没有的文件 | 「定位源码」跳过去落在第一个文件上 |
| chapters 第一组没有任何文章 | 首屏默认文章落空（回退到全书第一篇，导航状态错乱） |
| id 与其他书卷重复 | 自动装载时同名 id 的书卷互相覆盖 |
