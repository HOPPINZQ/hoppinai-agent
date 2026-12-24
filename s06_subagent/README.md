# s06: Subagent — 给子任务一份全新的消息列表

[s05](../s05_todo_write/) → `s06` → [s07](../s07_skill_loading/)

> Subagent 从全新的 `messages[]` 开始。最终文本返回父循环，中间对话不会进入父上下文。
>
> **Harness 层**：上下文隔离 —— 子任务有子任务的专注，主线有主线的清净。

---

## 问题

Agent 在修一个 bug。为了追踪调用链，它读取了许多文件；每次工具调用和结果都会留在父循环的 `messages[]` 中。调用链已经弄清以后，多数中间细节不再需要，却仍然占用上下文。

几个具体的痛点随之而来：

- **调研成本高得离谱**。"这个项目用的什么测试框架？"模型可能要翻五六个文件才能回答，而主对话真正需要的只是一个词。
- **杂音淹没主线**。主线做到一半，中途穿插的调研、试错、验证留下的内容全堆在同一份历史里，模型往后每一步都要在噪音里分辨什么还重要。
- **交叉污染**。两件事混在一个上下文里处理时，前一件事的细节会不自觉渗进后一件事的判断。

上下文窗口是有限的：花在无关细节上的每一分空间，都是从正事手里抢来的。

---

## 解决方案

![Subagent Overview](images/subagent-overview.svg)

调用 `task` 时，会同步运行一个使用全新 `messages[]` 的嵌套 Agent Loop。循环结束后，它的最终文本会成为父对话中的一条工具结果。

这里隔离的是消息，不是进程或文件系统。父 Agent 与子 Agent 共享当前工作目录，写文件和命令仍会影响同一个工作区。子 Agent 只能使用 `bash` 和 `read_file`，没有 `task`——它不能再委派，递归从工具面上被禁止。

| 决策 | 选择 | 原因 |
|------|------|------|
| 对话 | 全新的 `messages[]` | 不把父对话复制给子 Agent |
| 执行 | 同一进程和当前工作目录 | 两个循环都能看到文件系统修改 |
| 返回值 | 只返回最终文本 | 子 Agent 的工具调用和结果不进入父消息列表 |
| 委派深度 | `SUB_TOOLS` 中没有 `task` | 本章只允许一层委派 |
| 模型接入 | 共享同一份 `Cfg` | 父子用同一个 provider / model，避免配置分叉 |

---

## 工作原理

`s06_subagent.java` 与 s01 一样自包含：`Cfg`、`Block/Msg`、`Llm` 双协议客户端原样内联，只叠加本章的 `task` 机制。

**第 1 步：两张工具池。** 子代理的池子就是父代理的基础工具，刻意不含 `task`：

```java
/** 子代理工具池：只有基础工具，刻意不含 task——不能再委派，递归从工具面上被禁止。 */
private static final String[][] SUB_TOOLS = { BASH_SPEC, READ_FILE_SPEC };

/** 父代理工具池：基础工具 + task 入口。 */
private static final String[][] PARENT_TOOLS = { BASH_SPEC, READ_FILE_SPEC, TASK_SPEC };
```

`task` 的参数只有一项：给子代理的任务描述。因为子代理看不到父对话，prompt 必须自足——目标、范围、交付物都要写清。

```java
private static final String[] TASK_SPEC = {
    "task", "派一个拥有全新上下文的子代理去完成一段独立任务，只返回它的最终文本结论。"
            + "子代理看不到当前对话，prompt 必须写清目标、范围和交付物。",
    """
    {"type":"object","properties":{"prompt":{"type":"string","description":"给子代理的自足任务描述"}},"required":["prompt"]}
    """};
```

**第 2 步：runSubagent 新建空消息列表，跑嵌套循环。** 关键在方法开头：`messages` 是新建的空列表，只放一条任务描述，父历史一个字都不复制。

```java
static String runSubagent(Llm subLlm, String prompt) {
    System.out.println("[sub] 子代理启动（全新 messages，看不到父上下文）");
    List<Msg> messages = new ArrayList<>();
    messages.add(Msg.userText(prompt));    // 全新列表：子代理世界的全部输入

    for (int turn = 1; turn <= SUB_MAX_TURNS; turn++) {
        JsonNode resp = subLlm.chat(messages);
        List<Block> blocks = subLlm.parseAssistant(resp);
        messages.add(Msg.assistant(blocks));

        List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
        if (calls.isEmpty()) {
            // 自然停止：这段文本就是交还给父代理的唯一产物
            String finalText = blocks.stream()
                    .filter(b -> "text".equals(b.type))
                    .map(b -> b.text)
                    .collect(Collectors.joining("\n"));
            System.out.println("[sub] 子代理完成（最终文本 " + finalText.length() + " 字符）");
            return finalText.isBlank() ? "(子代理没有给出总结)" : finalText;
        }

        List<Block> results = new ArrayList<>();
        for (Block c : calls) {
            String output = dispatchTool(subLlm, subLlm, c, "[sub] ");
            results.add(Block.toolResult(c.id, output));
        }
        messages.add(Msg.userBlocks(results)); // 子循环自己消化中间结果，父代理看不见
    }
    return "子代理在 " + SUB_MAX_TURNS + " 轮内没有给出最终答案，任务已停止。";
}
```

`SUB_MAX_TURNS = 30` 是硬闸：子任务不能在子循环里无限打转烧 token。子代理每调一次工具，输出都以 `[sub]` 前缀缩进打印，和父代理的输出一眼可分。

**第 3 步：工具池即权限。** 父、子循环走同一个分发表，区别只在传进来的 `Llm` 是谁。不在当前 `toolSpecs` 里的工具一律拒绝，模型幻觉也越不过去：

```java
private static boolean hasTool(Llm llm, String name) {
    for (String[] t : llm.toolSpecs) {
        if (t[0].equals(name)) return true;
    }
    return false;
}

private static String dispatchTool(Llm llm, Llm subLlm, Block c, String prefix) {
    if (!hasTool(llm, c.name)) {
        return "错误：工具 '" + c.name + "' 不在当前上下文的工具池里";
    }
    return switch (c.name) {
        case "bash" -> { /* runBash ... */ }
        case "read_file" -> { /* runRead ... */ }
        case "task" -> runSubagent(subLlm, c.input.path("prompt").asText(""));
        default -> "错误：未知工具 " + c.name;
    };
}
```

**第 4 步：父循环照常把 task 结果当普通工具结果收下。**

```java
List<Block> results = new ArrayList<>();
for (Block c : calls) {
    String output = dispatchTool(llm, subLlm, c, "");
    results.add(Block.toolResult(c.id, output)); // task 只回一条最终文本
}
messages.add(Msg.userBlocks(results)); // 真实结果喂回去，循环继续
```

**第 5 步：父子共用同一套模型接入。** `main` 里创建两个 `Llm` 实例，但都基于同一份 `Cfg`，只换 system 提示词和工具池：

```java
Cfg cfg = Cfg.load();
Llm parentLlm = new Llm(cfg, buildSystemPrompt(), PARENT_TOOLS);
Llm subLlm = new Llm(cfg, buildSubSystemPrompt(), SUB_TOOLS);
```

子代理有几轮折腾，在父上下文里就只占一条 `tool_result` 的位置；父代理上百条消息的历史，子代理一个字都看不到。两个"看不到"合在一起，就是上下文隔离。

---

## 关键设计

**为什么只回一条 `tool_result`？** 子代理几十轮的 `tool_use` 和 `tool_result` 全部留在它自己的局部 `messages` 里，方法返回时随变量一起被丢弃。父代理只要结论，不要过程：返回完整历史会让父上下文膨胀，隔离形同虚设。反方向的纪律由 system 提示词约定：子代理只回简洁结论，不复述中间过程。代价是任务描述必须自足——委派质量的上限被机制钉在了 prompt 的质量上。

**为什么子代理工具池更小？** 父代理有 `bash` / `read_file` / `task`，子代理只有前两个。最关键的缺席是 `task`：不给入口，就从工具面上根除了"子代理再派子代理"的无限递归，而不是在执行时层层拦截。沙箱之外，工具更少也让子代理更专注——它不必在导航、计划工具之间分心，只用手头两件工具把一件具体的事做完。注意子代理的 `bash` 与父代理共享当前工作目录：隔离的是**上下文**，不是文件系统，副作用两边都看得见。

**与 s08 上下文压缩互为补充。** 治理上下文膨胀有两条路线：s08 的自动压缩是对**已有历史**做手术，事后瘦身；本章的委派是从一开始就不让脏活进主历史，事前隔离。调研、试错这类"过程很长、结论很短"的任务派出去，主线保持干净；已经把大量细节写进主历史再压缩，则交给 s08。一攻一守，配合使用。

**模型接入不分叉。** 早期实现里子代理可能自己另建一套模型配置，配置漂移时父子行为不一致，排查起来要命。本章父子共享同一份 `Cfg` 与同一个 `Llm` 类，仅 system 与工具池不同。

---

## 试一下

> **安全提示**：`bash` 工具会执行模型生成的 shell 命令，建议在临时目录里跑。

```sh
bin/run.sh s06_subagent      # Windows 用 Git Bash
```

试试这些提示词：

1. `派一个子代理去数 README.md 有多少行，主代理只汇报结果`
2. `委派一个子任务：读取当前目录下所有 .md 文件，概括每篇讲什么，父对话只收结论`
3. `用 task 让子代理找出本项目使用的构建工具，然后父代理自己确认它的结论`

观察重点：是否出现 `[sub] 子代理启动` / `[sub] 子代理完成`？子代理的工具调用是否都以 `[sub]` 前缀缩进输出？父代理是否只接收到 `task` 返回的那一段最终文本，而看不到子代理读过哪些文件？

---

## 下一步

Agent 现在能拆任务了。但每个任务需要的知识不一样：改前端组件需要知道 React 规范，写 SQL 需要知道表结构。这些知识全塞进 system prompt，上下文直接爆了。

[s07: Skill Loading](../s07_skill_loading/) —— 技能按需注入，不在 system prompt 里堆文档。用到的时候才加载，和读文件一样自然。