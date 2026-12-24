# s01: Agent Loop — 一个循环 + Bash 就够了

`s01` → [s02](../s02_tool_use/) → s03 → … → [s17](../s17_goal_loop/)

> *"One loop & Bash is all you need"* —— 一个工具 + 一个循环 = 一个智能体。
>
> **Harness 层**：循环 —— 模型与真实世界的第一道连接。

---

## 问题

你把"帮我看看目录里有什么文件，然后跑一下 XXX"丢给大模型。它能输出一条命令，但输完就停了：它不会自己去跑，也看不到跑完的结果。

你只能手动执行，把输出粘回去，它再给下一条——每个来回你都在人肉扮演"中间层"。把这个中间层自动化，就是本章要做的事。

## 解决方案

![Agent Loop](images/agent-loop.svg)

一个 `while (true)`：模型调用工具就继续，不调用就停。

| 信号 | 含义 | 循环动作 |
|------|------|---------|
| 回复里有 `tool_use` | 模型要求执行命令 | 执行 → 结果喂回 → 继续 |
| 回复里没有 `tool_use` | 模型认为可以收尾了 | 退出本轮循环 |

## 工作原理

`s01_agent_loop.java` 全文不到 400 行，按五段读。

**第 1 步：一切从消息列表开始。** 用户输入成为第一条 `Msg`：

```java
List<Msg> history = new ArrayList<>();
history.add(Msg.userText(query));
```

**第 2 步：把消息和工具定义一起发给模型。** 本章的 `Llm` 类不用任何 SDK，用 JDK
自带 `HttpClient` 直接构造 JSON——这正是"应用大模型 = 一次 HTTP 调用"这件事的最好教材：

```java
JsonNode resp = llm.chat(messages);   // POST /chat/completions 或 /v1/messages
```

**第 3 步：追加模型回复，看它有没有调工具。** 没有 → 结束：

```java
List<Block> blocks = llm.parseAssistant(resp);
messages.add(Msg.assistant(blocks));
List<Block> calls = blocks.stream()
        .filter(b -> "tool_use".equals(b.type)).toList();
if (calls.isEmpty()) return;
```

**第 4 步：执行工具，收集结果。**

```java
List<Block> results = new ArrayList<>();
for (Block c : calls) {
    String output = runBash(c.input.path("command").asText(""));
    results.add(Block.toolResult(c.id, output));
}
```

**第 5 步：结果作为新消息追加，回到第 2 步。**

```java
messages.add(Msg.userBlocks(results));
```

组装起来就是 [agentLoop](s01_agent_loop.java) 里那个二十行的 while ——
最小可运行的 agent harness 内核。模型负责决策（要不要调、调什么），
harness 负责执行（跑命令、把真实结果递回去）。后面 16 章都在这个循环外围加机制，
**循环本身从 s01 到 s17 几乎不变**。

## 本章的两个 Java 特色设计

**① 双协议一套消息模型。** Anthropic 与 OpenAI 兼容端点的报文形状不同：前者工具调用是
assistant 消息里的 `tool_use` 内容块、结果是一条 user 消息里的 `tool_result` 块；后者的
调用是顶层 `tool_calls` 数组、每个结果是一条独立的 `role:"tool"` 消息。本章用与协议无关的
`Block/Msg` 内存模型，只在序列化时才分叉：

```java
if (anthropic) for (Msg m : messages) appendAnthropic(msgs, m);
else           for (Msg m : messages) appendOpenai(msgs, m);
```

之后每一章都沿用这套模型——读透它，整个课程就都读透了。

**② 为什么章与章之间刻意重复。** 每章一个自包含文件：不 import 任何共享包，`Cfg/Llm/REPL`
逐章内联。你打开任何一个文件都能从头读到尾、单独运行。这是 learn-claude-code 的教学模型——
**重复是代价最小的一种清晰**。

## 试一下

> **安全提示**：代码会执行模型生成的 shell 命令。建议在临时目录里跑。s03 会加权限控制。

```sh
# 首次：准备依赖与配置
mvn -q dependency:copy-dependencies -DoutputDirectory=lib
cp .env.example .env        # 填入 API_KEY（默认走 DeepSeek，环境变量 DEEPSEEK_API_KEY 亦可）

bin/run.sh s01_agent_loop   # Windows 用 Git Bash
```

试试这些提示词：

1. `创建一个 hello.py 打印 "Hello, World!"，运行它，再把输出贴给我`
2. `查看当前目录有哪些文件，统计 .java 文件的数量`
3. `打开百度首页并搜索 hoppinzq`（Windows）

注意观察：模型每次只走一步——看到上一步的真实输出后才会决定下一步。这个"看到→再决定"
的节奏，就是循环制造出来的智能。

## 下一步

[s02: Tool Use](../s02_tool_use/) —— 一个工具是特例，一万个工具也不该改循环：
加一个工具，只是往分发表里加一个 handler。
