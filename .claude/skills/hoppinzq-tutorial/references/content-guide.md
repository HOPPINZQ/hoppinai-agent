# 书卷写作指南 — 像资深工程师写技术博客

书卷的价值不在"介绍这个项目有什么"，而在回答三个问题：**它为什么长这样？关键代码在防什么坑？
我接手后改哪里、怎么改？** 本指南是文风的唯一权威标准：§2 列出 11 类 AI 味的真实反例与改写，
§6 的自检清单与 `validate_book.py` 的文风硬闸规则 ID 一一对应——**每条都能被机器检查或人工判断**，
交付前 ERROR 必须清零。

## 生成粒度总则（zread 档，强制）

本书卷按 [granularity.md](granularity.md) 的 zread 基准生成，不是「几篇概览」：

- **页面**：大型仓库目标 20–24 页，至少 12 页；至少 3 个一级章节、2 个 subGroups；必须覆盖
  `overview` / `quick-start` / `pipeline` / `architecture` / `database` / `decisions` 与 ≥6 篇 `domain`。
- **每页**：8–14 个 H2（可带 4–12 个 H3）；正文 deep dive ≥3,500 字、其他 ≥2,000 字；全书 ≥60,000 字。
- **每页的硬货**：≥2 张图（architecture_diagram/call_flow）、≥2 张表且表行 ≥20、deep dive ≥2 段
  code_walkthrough、≥2 个 callout、≥8 段 prose 段落；每节末尾必须有 `sources`（真实文件 + 行号区间）。
- **每页的证据**：≥8 条 sources（overview/quick-start 等 ≥6 条），全书 ≥80 条；所有数字、常量、
  阈值必须能追到来源行或 tools 运行日志。
- **页面清单先行**：先写 `books/<书>/plan.md`，逐页定 `pageType` / 标题 / targetFiles / 节清单 /
  图 / 表 / 代码 / 来源，再动笔；缺页 = 不合格。

机器闸：`validate_book.py --granularity zread`（默认）。文风（怎么写）与粒度（写多细、覆盖多全）
是两组独立规则，二者都要 0 ERROR。

## 〇、动笔前先回答三个问题

1. 这个项目最聪明的三处设计是什么？（写进 insight callout 与批注）
2. 动哪个文件会炸？（写进 warning callout）
3. 读者接手后第一个 PR 改哪里？（写进开发指南章节）

4. 这一页是 zread 页面清单里的哪一页（`pageType`、标题、targetFiles、行号区间）？它的 8–14 节分别讲什么？
   末节指向的「下一站」是哪一页？

答不出就去读代码（并按 `granularity.md` 先写 `books/<书>/plan.md`），不要先动笔。

**两阶段纪律**：先写写作计划（SKILL.md 阶段 3.5）——每篇一句话论题 + 2–6 个 `targetFiles` +
必备清单落在哪节；再逐篇 Read 全部 targetFiles 后开写。写不出一句话论题的篇目，合并或删。
计划的用途是把"内容少"在源头暴露：素材不够是选题问题，不是靠形容词能补的。

## 一、目标口吻与人称

- **对读者称「你」**：操作、提醒、判断都直接对"你"说——"你在 `pom.xml` 里加一行依赖"。
- **叙述实现用无主语句**："网关把 `TokenAuthenticationFilter` 钉在 `-100`"，不是"网关把…放在了那里，
  让我们看看为什么"。不用「我们」「大家」（`person_plural`）。
- **「我」一篇最多出现一次**，且只用于给出明确的取舍建议（"如果是我来加新表，会先…"）。
- **不评价项目**：强大、优雅、先进、领先、完善、极致都是评价不是信息；用可验证事实代替——
  "支持 3 种协议""省掉 2 次拷贝""冷启动 1.4s"。
- **不写元叙述**："本节将带你…""在深入 X 之前""通过本文你将掌握…"全部禁止（`lead_opening`、
  `summary_marketing`）。第一段直接进入代码现场、数字或后果。
- **不写"首先/其次/最后"作文骨架**：用依赖顺序和因果关系组织段落——A 必须在 B 前面，
  因为 B 读 A 写入的属性。
- 一段 2–5 句、一个论点；短句优先；先结论后证据。

## 二、11 类 AI 味反模式（真实摘录 → 改写）

以下 ❌ 全部摘自存量书卷，✅ 是同一内容的合格写法。括号内是对应的校验规则 ID。

### 1. 模板化开场 + 第二人称推销（`lead_opening`、`cliche_hard`）

- ❌「本项目是基于模块化分层理念构建的现代化全栈快速开发平台。**本节将带你**快速建立全局心智模型…」
- ❌「**在深入源码细节之前**，先让本地工程…**本节整理了**…」
- ✅「SylvaRead 的界面代码里没有一个标题写着某本书的名字。当前读哪一本只由 `activeBookId`
  一个字符串决定，其余全部从 JSON 现取。」

### 2. 空洞拔高与不可验证断言（`cliche_hard`、`cliche_soft`）

- ❌「…按需注册，**保证启动可控**。」「业务逻辑**零侵入**。」「链式调用保持查询逻辑**紧凑清晰**。」
- ✅「Starter 只在依赖存在时才装配，所以缺 `redis` 依赖应用仍能启动；代价是 `RedisTemplate`
  的 bean 不在容器里，排查时容易误判成配置没生效。」
- 判断标准：这句话**敢不敢写出后果和代价**？不敢，就是拔高。

### 3. 修辞设问 + 悬念揭晓（`cliche_hard`）

- ❌「为什么工具能准确挑出最核心的 5 个文件？**秘密就在** GraphBuilder 的入度加权…」
- ✅「先把入口文件可达的文件标出来，再按被 import 次数排序，前 5 个进详解队列；
  这一步不读文件内容，只读 import 边。」

### 4. 冒号 + 名词排比报菜名（`parallelism_abstract`）

- ❌「系统拆解 Maven 组织、请求路由鉴权链路、Redis Stream 异步事件总线及分布式锁实现细节。」
- ✅「先看 `GatewayFilter` 的 -100 顺序，再看 `TenantLineInnerInterceptor` 怎么改写 SQL；
  消息总线和分布式锁不在主链路里，留到附录。」
- 枚举真实存在的对象（文件、步骤、字段）不算报菜名；堆"组织/链路/细节/能力/体系"类抽象后缀才算。

### 5. "看似…实际上…"反差壳（`cliche_soft`）

- ❌「**看似**只有数行的启动类，**实际上**自动装配了所有子模块。」
- ✅「启动类只有 6 行，真正决定装配顺序的是 `AutoConfiguration.imports` 里的 7 个类名。」

### 6. 绝对化承诺（`cliche_hard`）

- ❌「**只需要**遵循基类模板**即可自动继承**分页、逻辑删除、字段审计…」
- ✅「新表继承 `BaseDO` 后，分页与审计字段由 MyBatis-Plus 拦截器补齐；表里已有同名列时
  拦截器会覆盖你的值——这是唯一要手写 SQL 的地方。」

### 7. 装饰性比喻

- ❌「"聚合启动外壳 + Starter + 业务模块"的**三明治分层**」（下文真机制是单向依赖，比喻纯属包装）
- ✅「`server` 只依赖 `framework`，`framework` 只依赖 `common`，反向 import 编译期就报错。」
- 比喻只在不替换就讲不清时用，且必须能对应到真实结构；对应不上就删。

### 8. callout 标题写成栏目名（`callout_label`）

- ❌「注意」「提示」「阅读提示：…」「代码走读捷径」
- ✅「租户上下文必须最先进线程」「先改 startLine，再改批注行号——反过来做高亮会整体错位」

### 9. 立论句整段加粗（`bold_sentence`、`bold_density`）

- ❌ 技术栈、口号整段 `**加粗**`，一段 3 处以上星号。
- ✅ 只给关键术语或魔法数字加粗：`**-100**`、`**3047**`；句子本身不加粗。

### 10. 口头禅与黑话（`cliche_soft`）

- ❌ 心智模型、彻底掌握、真正的"X"、精准定位、稳健运行、优雅地、无缝、综上所述、
  值得注意的是、众所周知、赋能、从 0 到 1、一站式。
- ✅ 换成具体判断：「建立心智模型」→「先看哪 3 个文件、按什么顺序读」；
  「彻底掌握」→「改这 4 处就能跑通」。
- 注意：「真正跑起来」「优雅退出」这类正常技术表达不拦，只拦造势组合。

### 11. 翻译式复述流水账（`translation_chain`）

- ❌「先读取配置、再解析参数、然后调用服务」（读者肉眼也看得到代码在做这些）
- ✅「请求先过 `zod` 校验，非法字段直接 400；通过后在同一事务里读版本号、比对、写回——
  两步之间没有 async 边界，失败整体回滚。」
- 批注三母题：**为什么这么写**（设计权衡）、**在防什么**（边界与事故）、**改了会怎样**（隐含契约）。
  每个 walkthrough 至少一条落在"为什么"上。

## 三、正向母题：把"空话"换成"工程判断"

每篇文章至少命中下面 3 种（`tradeoff_missing`、`anchor_ratio` 会统计）：

1. **讲代价**：「`eager: true` 让 JSON 构建期打包成静态模块，代价是书卷全部进 bundle，
   体积随书卷数量线性增长。」
2. **讲否决方案**：「线性测量比维护 IntersectionObserver 与清除时机更简单。」
3. **讲失败场景**：「如果这里 throw，任何一个手滑的书卷都会让首屏白屏。」
4. **给可验证数字**：端口 3047、超时 12s、权重 0.35——数字只能来自源码字面值或你亲手跑的输出。
5. **给边界**：「SSE/EventSource 不支持自定义头，这是唯一的例外通道，别在新代码里模仿。」
6. **给归属**：点名具体文件、函数、常量，读者能直接跳转验证。
7. **给因果**：「租户解析依赖它写入的 `WebExchange` 属性，所以任何过滤器不能排在它前面。」

## 四、七种 block 的具体写法

### prose

- 每节至少 2 段（只有一句话的"节"并入相邻节）；每段 2–5 句、一个论点。
- 每段 ≥1 个可验证锚点（行内代码、文件名、符号、数字）（`prose_anchor`）。
- 只渲染 `**加粗**` 与 `` `行内代码` ``；列表/标题/链接语法会原样显示（`prose_md_unsupported`）。
- 加粗只给术语/数字，一段 ≤2 处（`bold_sentence`、`bold_density`）。
- 纯文本字段（leadSummary、表格单元格、批注 explanation、call_flow description 等）
  写了 `**` 或反引号会原样显示星号（`plaintext_markdown`）——校验器按 ERROR 拦。
- 模板占位符「引导摘要段落...」「步骤说明...」必须整句替换（`placeholder_text`）。

### leadSummary（书页首段导读）

- 15–90 字符、一句钩子：具体场景、反直觉事实或直接结论（`lead_length`）。
- 禁止「本项目是…」「本节将…」「在…之前」「理解任何…最快」「你将看到」（`lead_opening`）。

### callout

- `insight`：容易错过但聪明的设计（一个魔法数字、一次防御性拷贝）。
- `warning`：修改陷阱——"动这里要同步动 X"、"看起来冗余其实不然"。
- `architecture`：补充解读图，防止读者只看框不看箭头方向。
- 标题写结论（`callout_label`）；正文 ≤3 句（`callout_long`）。

### code_walkthrough

- `summary` 写"这段代码解决什么/防什么"，一句话设计意图，不写「代码设计意图概述」（`placeholder_text`）。
- 批注 `explanation` 回答 §2-11 三母题之一，不复述代码行为。
- 行号坐标系、逐字复制等硬规则见 `schema.md`。

### call_flow

- 每步 `inputSummary/outputSummary` 是**状态快照**（`flow_io_generic`、`flow_io_short`）：
  - ❌ input: "请求" / output: "处理后的请求"
  - ✅ input: `Header tenant-id=1, Authorization: Bearer xxx` /
    output: `ThreadLocal<Long> 已写入, SecurityContext 含 LoginUser`
- `description` 讲这一步存在的理由，尤其跨进程/跨线程/入队出队的接缝——新手最容易跟丢。

### comparison_table / file_responsibility_list / architecture_diagram

- 单元格与 `keyDetail`、节点 `responsibility` 都是纯文本（`plaintext_markdown`）。
- 表格列写真实维度，不做"方案/优点/缺点"模板。
- 节点 responsibility 写"它在链路里决定什么"，caption 写"哪条请求穿过哪三层"。
- 一节的全部文字若既无符号也无数字，读者等于在读散文（`section_anchor`）。
- 粒度要求：每页 `comparison_table` ≥2 张、表行合计 ≥20；deep dive 每页
  `architecture_diagram` + `call_flow` ≥2 张；表要装字段契约、不变量、参数表、错误码、基准数字，
  不要用表复述 prose。

### sources（ArticleSection 级字段，不是 block）

每节末尾写 `sources`：

```jsonc
"sources": [
  { "path": "crates/utopia-ingest/src/chunker.rs", "startLine": 38, "endLine": 45, "note": "300 token 预算与实测注释" },
  { "path": "docs/decisions/0039-a-chunk-is-what-extraction-sees.md", "startLine": 1, "endLine": 60 }
]
```

- 每节至少 1 条；只含 `film_embed` 的短片节可省。deep dive 每页 ≥8 条、全书 ≥80 条。
- `path` 必须真实存在；`startLine ≥ 1`、`endLine ≥ startLine`、`endLine ≤ 文件总行数`（`--repo` 核验）。
- `note` 是纯文本，不写 markdown；写清"这段行号支撑了本节哪一句结论"。
- 引用源码片段所在节时，必须引用 `code_walkthrough.filePath` 与对应行区间；引用数字/阈值时，
  必须引用定义它的文件与行号，或 `tools/<书>/` 下的运行日志。
- 写法参考 zread 的 `Sources: [file](file#L38-L45)`：一节 1–4 条，宁准勿多。

## 四·五、每篇文章的必备内容清单（zread 粒度：9 项，覆盖 ≥7 项才算合格）

内容量由真实素材决定，不靠凑字。每篇动笔前对照一次，写完再对照一次：

1. **问题背景**：这段代码为什么存在、不写它会怎样。
2. **核心数据结构/契约**：关键类型、字段、状态机或接口约定，写真实名称。
3. **主流程**：`call_flow` 或架构图走一遍端到端链路。
4. **关键代码**：至少 1 个 `code_walkthrough`（核心机制篇 2–3 个），逐字片段 + 动机批注。
5. **边界与失败模式**：什么输入/状态会出错，至少一条 `warning` callout 或批注。
6. **扩展点**：读者要加功能/改行为，动哪个文件、改哪个函数、会牵动什么。
7. **验证方式**：怎么确认改对了（命令、测试、日志、页面现象）。
8. **图表证据**：至少 1 张机制图（调用链用 `call_flow`，分层拓扑用 `architecture_diagram`）、
   2 张以上对比/契约表（字段、不变量、参数、权限、基准），表行合计 ≥20 行。
9. **来源引用**：每节末尾 `sources[]` 指向真实文件 + 行号区间；本篇 ≥8 条（概览/快速开始 ≥6 条），
   代码走读所在节必须引用对应文件与行号。

合上一页，读者能不能说出"这段代码在防什么坑、我要改哪里"？说不出就是没写透——
回去补 targetFiles 的阅读和素材，而不是加一句总结。页面是深挖页时，读者还应能顺着
`Sources` 在五分钟内逐条核对文中的数字与结论。

## 五、页面编排模板（zread 页面类型）

先按 `granularity.md` §三 产出页面清单（`books/<书>/plan.md`），每页声明 `pageType` 与 `difficulty`。
默认章节骨架：

- **快速开始**（Get Started）：`overview` · `quick-start` · `pipeline`
- **深入解析**（Deep Dive，按 subGroups 分组）：
  - 知识模型（本体词表 / 双时态账本 / 实体消解）
  - 摄取与抽取（连接器 / 切块嵌入 / 开放抽取与对齐）
  - 推理与治理（公理规则 / 治理队列 / 冲突解决）
  - 检索与交互（混合检索与 RAG / 对话循环与工具 / MCP）
  - 平台专题（时间模型 / 审计台账 / 查询与 SQL / 架构 / 数据库 / ADR）
- **项目动态**（Buzz，可选）：最近更新 / Issue 与反馈 / 贡献者
- **参考与决策**（按需）：配置、CLI、错误码、ADR 汇编

每页结构模板（详见 `granularity.md` §五）：

- `overview`：能力表 → 架构图 → 端到端管线 → 数据库概览 → Web/入口 → 设计哲学 → 目录职责 → 部署 → 下一站
- `quick-start`：前置条件矩阵 → 启动架构图 → 路径 A/B/C → 配置表 → 首次运行流程 → 生产清单 → CLI → 排障表 → 下一站
- `pipeline`：端到端图 → 逐阶段（每阶段：机制 + 不变量表 + 丢弃/失败模式 + code_walkthrough）→ 配置表 → 下一站
- `architecture` / `database`：拓扑/ER 图 → 逐个模块/表/迁移的职责表与代码走读 → 不变量/约束 → 下一站
- `domain`：开篇结论 → 机制图 → 契约表 → 2–4 个机制节（代码/图/表）→ 失败模式 → 参数与基准 → 取舍 → ADR 线索 → 下一站
- `reference` / `decisions`：清单表 → 字段/参数详解 → 示例 → 交叉引用 → 下一站

每页最低配额（节数 / 图 / 表行 / 代码 / 来源）由 `granularity.md` §三 表格规定，机器闸校验。

## 六、交付前自检清单（与校验器规则 ID 一一对应）

机器拦截项（ERROR，`validate_book.py` 文风闸直接阻断）：

- [ ] 没有模板开场/空洞拔高/设问悬念/绝对化承诺 — `cliche_hard`
- [ ] leadSummary 不以「本节将/在…之前/理解任何…最快/本项目是」开头 — `lead_opening`
- [ ] 全书 summary 不是「本卷面向…掌握…」导语 — `summary_marketing`
- [ ] 纯文本字段（title/subtitle/表格/explanation/IO/术语表等）没有 `**` 和反引号 — `plaintext_markdown`
- [ ] prose/callout 正文没有列表/标题/链接语法 — `prose_md_unsupported`
- [ ] 没有「引导摘要段落...」「步骤说明...」等占位符残留 — `placeholder_text`
- [ ] callout 标题没有「注意/提示/捷径/小结」栏目名 — `callout_label`
- [ ] call_flow 每步 input/output 是状态快照，且互不相同 — `flow_io_generic`
- [ ] 长段落多数有锚点 — `anchor_ratio`（书级）
- [ ] 多数文章出现取舍/代价/失败场景 — `tradeoff_ratio`（书级）

生成粒度闸（`granularity_*`，ERROR，`validate_book.py --granularity zread` 默认启用）：

- [ ] 页面数 ≥12、章节 ≥3、subGroups ≥2；必备 `pageType` 齐全 + `domain` ≥6
- [ ] 每页节数 / H2 数达 pageType 下限（deep dive ≥10 节、H2 ≥6）
- [ ] 每页正文字数达下限（deep dive ≥3,500），全书 ≥60,000 字
- [ ] 每页内容单元、prose 段落 ≥8、callout ≥2
- [ ] 每页图（architecture_diagram + call_flow）达下限（deep dive ≥2）
- [ ] 每页表 ≥2 张且表行 ≥20；全书表行 ≥200
- [ ] 每页 code_walkthrough 达下限（deep dive ≥2）；全书 ≥20
- [ ] 每节 `sources` 非空（纯 film 节除外）；每页来源达下限；全书 ≥80；所有 path/行号真实合法
- [ ] 每篇 relatedFiles ≥4；prev/next 链完整；末节给出「下一站」或收束

人工判断项（WARN，逐条过目）：

- [ ] 软性口头禅已清理（心智模型/看似…/只需要…即可/综上所述/无缝） — `cliche_soft`
- [ ] 叙述没有「我们/大家」 — `person_plural`
- [ ] 抽象名词排比已改写为具体对象 — `parallelism_abstract`
- [ ] 加粗只落在术语/数字上 — `bold_sentence`、`bold_density`
- [ ] 没有「做A、再B、然后C」流水账 — `translation_chain`
- [ ] 每个 ≥35 字的段落至少一个锚点 — `prose_anchor`
- [ ] 每节文字绑定至少一个文件/符号/数字 — `section_anchor`
- [ ] 每篇至少一处代价/否决/失败场景 — `tradeoff_missing`
- [ ] 每篇至少一个数字或行号 — `numeric_missing`
- [ ] leadSummary 长度 15–90 字 — `lead_length`
- [ ] callout 正文 ≤3 句 — `callout_long`
- [ ] 输入输出含具体信号（数字/符号/值形态） — `flow_io_short`

人工兜底（机器测不了）：

- [ ] 必备清单：深入解析与开发指南篇覆盖 ≥5 项、≥1 个 code_walkthrough；快速开始篇不贴源码；每节 prose ≥2 段。
- [ ] 换名测试：把项目名换成别家仓库，这段还成立吗？成立就是废话。
- [ ] 删段测试：删的是套话与重复，不是内容——本节服务不了必备清单任何一项、也没有取舍/失败信息，才删。
- [ ] 读者测试：刚接手的人读完，知道改哪里、怎么改、改错会怎样吗？

## 七、数字与事实的纪律

- `linesOfCode`、`filesAnalyzed`、`readingMinutes` 用真实统计（wc -l / rg --files），不要凑整编数。
- 版本号、端口号、超时值、魔法系数写源码里的字面值——这些细节正是"真的读过代码"的信号。
- 数字只有两个来源：源文件里的字面量，或你亲手跑过的命令输出。不用"约""若干""大量"糊过去；
  不确定就回去读代码。
- 宁缺毋滥：一篇有 2 个高质量 walkthrough 的文章，胜过 6 个泛泛而谈的。
- **行号引用只有两个来源**：动手 `nl -ba` / `sed -n` 读到的真实行号，或 `wc -l` 得到的文件总行数。
  写 `sources` 前核对一次；`--repo` 会检查文件存在与 `endLine ≤ 总行数`，但不会替你判断
  这段行号是否真的支撑了那句话——语义核对仍然靠你读代码。
- **每页「下一站」写因果**：不是「接下来看 X」，而是「读完本页的 HNSW 维度分片，下一页 X 解释
  检索结果如何进入对话循环」。
