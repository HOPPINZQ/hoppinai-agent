# s07: Skill Loading — 用到时再加载, 别全塞 prompt 里

[s06: Subagent](../s06_subagent/) → `s07` → [s08: Context Compact](../s08_context_compact/) → … → s17

> *"Load skills when needed"* —— 目录常驻，全文按需。
>
> **Harness 层**：知识注入 —— 让模型先知道有哪些技能，需要时再按名字取全文。

---

## 问题

假设你的项目有一套 React 组件规范、一份 SQL 风格指南和一份 API 设计文档。你希望智能体开发时遵守它们，最直接的做法是把全文全部塞进系统提示词：

```java
String system = basePrompt
        + Files.readString(Path.of("docs/react-style.md"))
        + Files.readString(Path.of("docs/sql-style.md"))
        + Files.readString(Path.of("docs/api-design.md"));
```

这样模型确实"读过"所有规范，但代价是：

- **每一轮都重复付费**。三份文档被固定在 system prompt 里，当前任务只改 React 组件时，SQL 和 API 两份文档照样随每次请求发送，白白占掉输入 token 和上下文窗口；
- **技能越攒越多，成本线性上涨**。10 个领域各写 2000 token 的说明书，全量注入就是 2 万 token 常驻，其中 9 份与当前任务无关；
- **启动时并不知道要用哪份**。用户下一句是写前端还是改部署，只有对话开始才知道；预先塞满等于花钱买一份"可能用不上"的保险。

本章要回答：**怎么让智能体知道有哪些知识可学，又只为真正用到的那份知识付费？**

---

## 解决方案

![](images/skill-overview.svg)

启动时，`SkillLoader` 扫描仓库根的 `skills/*/SKILL.md`，只抽出 frontmatter 里的 `name` 和 `description`，把这份目录拼进系统提示词。模型判断需要完整说明时，调用 `read_skill(name)`；完整 `SKILL.md` 作为 `tool_result` 追加到消息列表。

| 内容 | 进入模型的位置 | 何时加入 |
|------|----------------|----------|
| 技能名称 + 一句话描述（目录） | system prompt | 启动时，每轮常驻 |
| 完整 `SKILL.md` 全文 | `tool_result` | 调用 `read_skill` 时，按需进入 |

---

## 工作原理

每个技能就是一个子目录里的一份 `SKILL.md`，开头是 YAML frontmatter（名称 + 描述），后面是写给模型看的自然语言操作指南：

```text
skills/
  agent-builder/SKILL.md
  code-review/SKILL.md
  mcp-builder/SKILL.md
  pdf/SKILL.md
```

### 1. 启动时扫描：把说明书读成内存注册表

`SkillLoader.scan()` 遍历 `skills/` 下的每个子目录，读入 `SKILL.md`、解析 frontmatter，存进一张 `name -> (description, content)` 的内存表。全文启动时就读进内存，`read_skill` 因此永远不做磁盘 IO：

```java
for (Path manifest : manifests) {
    // 真实路径必须在 skills/ 之内，防止软链接把任意文件伪装成技能。
    if (!manifest.toRealPath().startsWith(root)) continue;
    String content = Files.readString(manifest, StandardCharsets.UTF_8);
    Frontmatter fm = parseFrontmatter(content);
    String name = fm.name().isBlank()
            ? manifest.getParent().getFileName().toString()
            : fm.name();
    String description = fm.description().isBlank()
            ? firstBodyLine(fm.body())
            : fm.description();
    description = description.replaceAll("\\s+", " ").trim();
    skills.put(name, new Skill(name, description, content));
}
```

frontmatter 的解析没有引入 YAML 库——只需要 `name` / `description` 两个键，`parseFrontmatter` 几十行就够，额外支持了描述写成 `|` 或 `>` 多行块标量的情况（比如 `agent-builder`），再把所有空白压成一个空格，保证目录每条只占一行。

### 2. 第一层：系统提示词里只放目录

`catalog()` 把注册表压成一份极简清单：

```java
String catalog() {
    if (skills.isEmpty()) return "（未找到技能）";
    return skills.values().stream()
            .map(s -> "- " + s.name() + ": " + s.description())
            .collect(Collectors.joining("\n"));
}
```

它被拼进 `buildSystemPrompt(skills)`，同时写明使用策略：

```java
return """
        ...
        可用技能（这里只是目录：名称 + 一句话描述）：
        %s

        处理不熟悉的主题、需要遵循特定规范或标准流程时，先用 read_skill 工具按名称读取该技能的完整说明书，
        读懂之后再动手。不要凭印象猜测规范。
        ...
        """.formatted(..., skills.catalog());
```

实际发给模型的目录长这样：

```text
- agent-builder: Design and build AI agents for any domain. ...
- code-review: Perform thorough code reviews with security, performance, ...
- mcp-builder: Build MCP (Model Context Protocol) servers that give Claude ...
- pdf: Process PDF files - extract text, create PDFs, merge documents. ...
```

每个技能约 100 token，4 个技能几百 token，而且是**静态的**——启动后每一轮一字不变。

### 3. 第二层：`read_skill` 按需取全文

工具池在 s01 的 `bash` 之外只加了一个 `read_skill`：

```java
{"read_skill", "按名称读取某个技能的完整说明书（SKILL.md 全文）。当任务涉及特定领域规范、流程或最佳实践时调用；可用技能见系统提示中的技能目录。",
 """
 {"type":"object","properties":{"name":{"type":"string","description":"技能名称，例如 code-review、pdf"}},"required":["name"]}
 """},
```

执行时只做一次内存表查询，`name` 绝不当作文件路径用；拼错名字不抛异常，而是返回可用清单让模型下一轮自己纠正：

```java
String load(String name) {
    Skill skill = skills.get(name);
    if (skill != null) return skill.content();
    String available = skills.isEmpty() ? "无" : String.join(", ", skills.keySet());
    return "错误：未知技能 '" + name + "'。可用技能：" + available;
}
```

主循环只在分派处多了一个分支，循环本身毫无变化：

```java
if ("read_skill".equals(c.name)) {
    // 第二层：模型点名要的书，全文从内存表里取出，作为 tool_result 回灌。
    String name = c.input.path("name").asText("");
    System.out.println("[read_skill] " + name);
    output = skills.load(name);
    ...
} else {
    String command = c.input.path("command").asText("");
    output = runBash(command);
}
results.add(Block.toolResult(c.id, output)); // 全文进消息列表，system prompt 原封不动
```

模型的下一轮就"读过这本书"了，而系统提示词一个字都没变。

---

## 关键设计

**① 两层为什么比全量注入省 token。** 把账本摆在一起看：

| | 全部塞进 system prompt | 两层注入（本章） |
|---|---|---|
| 启动时常驻成本 | 约 20000 token（10 份全文） | 约 1000 token（10 条目录） |
| 与当前任务无关的开销 | 每轮都在付 | 几乎为零 |
| 加载新知识后 | system prompt 变样，提示词缓存全部失效 | 只多一条消息，缓存照旧 |
| 新增一份技能 | 常驻成本再涨一截 | 目录涨约 100 token，仅此而已 |

第一条尤其关键：**全文只进消息列表，永远不进系统提示词**。系统提示词跨轮不变，服务商可以缓存它；每加载一个技能就改一次 system prompt，等于把缓存全部作废。工具结果是消息列表的动态部分，无论塞多少，都不碰那块"可缓存的不动产"。

代价也要说清：消息列表中段的注意力优先级略低于 system prompt。本章明确接受这个交换——对"照说明书做事"这类任务，这点损失远小于缓存失效与上下文膨胀的代价。

**② 技能 = 策划知识的载体，是数据而不是代码。** 工具是"能做什么"（能力），技能是"怎么做才对"（知识）。加载一个技能不增加任何可执行功能，只改变模型接下来怎么用已有工具。因此给智能体加知识不需要改任何 Java 代码：在 `skills/` 下建一个目录，放一份 `SKILL.md`，写上名称和一句话描述，正文用自然语言写步骤与注意事项，重启即生效。知识更新从"工程行为"降级成"编辑行为"。

**③ 失败也是导航。** `read_skill` 查不到技能时不抛异常，而是返回"未知技能 + 可用技能列表"——把错误信息设计成模型下一轮的提示，而不是中断对话。

**④ 与既有能力的拼装。** 本章没有重写循环，s01 的 `Cfg / Block / Msg / Llm / agentLoop` 原样内联；只新增一个工具、一个加载器、一段系统提示片段。读透 s01，这一章的增量一目了然。

---

## 试一下

在仓库根目录运行（`skills/` 就在仓库根）：

```sh
# 首次：准备依赖与配置
mvn -q dependency:copy-dependencies -DoutputDirectory=lib
cp .env.example .env        # 填入 API_KEY（默认走 DeepSeek，环境变量 DEEPSEEK_API_KEY 亦可）

bin/run.sh s07_skill_loading
```

启动后先看控制台打印的技能目录。再试试这些提示词：

1. `仓库里有哪些技能？用 pdf 技能的描述回答我能做什么`
2. `先读 code-review 技能的说明，再按里面的检查清单审查 README.md`
3. `我想做一个 MCP 服务器，先加载相关技能`
4. `加载 no-such-skill 技能看看`（观察未知技能时返回的可用技能清单）

注意观察：模型只调用 `read_skill` 时，控制台打印「已加载技能 xxx 全文（N 字符）」；随后回答里的步骤确实来自 `SKILL.md` 正文，而系统提示词始终只有那几行目录。

---

## 下一步

技能按需加载解决了"知识放哪里"，但消息列表里**已经进去的东西只会越攒越多**——文件全文、命令输出、技能说明书都会留在 `messages[]` 里，直到撑满上下文窗口。

[s08: Context Compact](../s08_context_compact/) —— 三层压缩：把较早的对话压短、把大的工具结果裁掉，为后续调用腾出上下文空间。