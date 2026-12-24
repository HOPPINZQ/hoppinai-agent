# s05: TodoWrite — 没有计划的 agent 走哪算哪

[s04](../s04_hooks/) → `s05` → [s06](../s06_subagent/)

> *"没有计划的 agent 走哪算哪"* —— 先列步骤再动手，长任务更不容易漏项。
>
> **Harness 层**：规划 —— 让 Agent 在动手之前先想清楚。

---

## 问题

给 Agent 一个复杂任务："分三步：列出 md 文件数量、列出 java 文件数量、把两个结果写入 counts.txt。"

Agent 开始干活，先跑了第一条命令，又顺手多查了两个目录，发现有个文件格式不对，开始修。修着修着，它忘了最初是"三步任务"，也忘了第一步到底做没做。

对话越长越严重：工具结果不断填满上下文，系统提示的影响力被稀释。一个 10 步任务，做完 1-3 步就开始即兴发挥，因为 4-10 步已经被挤出注意力了。

模型当然也会"计划"——在思维链里默默排步骤。但内部规划有两个致命属性：**不可见**（用户和开发者都看不到它打算干什么）和**短暂**（一旦那些思考滚出上下文窗口，计划就永久丢失，模型只剩眼前这步）。

| | 模型内部规划（s01 的做法） | 外化清单（本章的做法） |
|---|---|---|
| 用户能否看到 | 不能，只能看到行动结果 | 能，第一步就是那张表 |
| 开发者能否调试 | 不能，无从检查 | 能，终端随时可见 |
| 早期步骤滚出上下文后 | 计划随之丢失 | 清单仍在历史里，可随时翻回 |
| 会不会被遗忘 | 经常会 | 忘了会被催 |

## 解决方案

![](images/todo-overview.svg)

S05 保留 s01 的循环、双协议客户端和 `bash` 工具，只新增两样东西：

1. **`todo_write` 工具**：模型把拆好的步骤连同状态（`pending` / `in_progress` / `completed`）提交给 `TodoManager`，管理器校验、整表替换、渲染成文本，作为 tool_result 回到模型眼前。真正的活仍然由 `bash` 干。
2. **催办（reminder）**：连续 3 个工具轮次没有使用 `todo_write`，harness 就把当前清单状态作为提醒附在这一轮的 tool_result 之后，把走神的模型拉回计划轨道。

外化并没有取代内部规划，而是给它加了一层"可持久、可检查的外壳"：模型依然自己决定怎么拆任务、先做哪一步，机制只负责让这些决定留下来、被看见、被追踪。

## 工作原理

### 1. TodoManager：整表替换 + 硬约束

清单不是随便写的。`TodoManager.update` 接收一次完整提交，逐项校验，任何一条不过就整体拒绝；通过后整表生效并立刻 `render()` 回显：

```java
synchronized String update(JsonNode todos) {
    if (todos == null || !todos.isArray()) {
        throw new IllegalArgumentException("todos 必须是数组");
    }
    if (todos.size() > 20) {
        throw new IllegalArgumentException("最多允许 20 个待办事项");
    }
    List<Todo> validated = new ArrayList<>();
    int inProgressCount = 0;
    for (int i = 0; i < todos.size(); i++) {
        JsonNode item = todos.get(i);
        if (!item.isObject()) {
            throw new IllegalArgumentException("todos[" + i + "] 必须是对象");
        }
        String content = item.path("content").asText("").trim();
        String status = item.path("status").asText("pending").trim().toLowerCase();
        if (content.isEmpty()) {
            throw new IllegalArgumentException("todos[" + i + "] 缺少 content");
        }
        if (!List.of("pending", "in_progress", "completed").contains(status)) {
            throw new IllegalArgumentException("todos[" + i + "] 状态无效: " + status);
        }
        if ("in_progress".equals(status)) inProgressCount++;
        validated.add(new Todo(content, status));
    }
    if (inProgressCount > 1) {
        throw new IllegalArgumentException("同一时间只能有一个 in_progress");
    }
    items.clear();
    items.addAll(validated);
    return render();
}
```

渲染成一张模型和人一眼都能看懂的表：

```java
synchronized String render() {
    if (items.isEmpty()) {
        return "暂无待办事项。";
    }
    StringBuilder sb = new StringBuilder();
    for (Todo t : items) {
        String mark = switch (t.status) {
            case "completed" -> "[x]";
            case "in_progress" -> "[>]";
            default -> "[ ]";
        };
        sb.append(mark).append(' ').append(t.content).append('\n');
    }
    long done = items.stream().filter(t -> "completed".equals(t.status)).count();
    sb.append("\n(").append(done).append('/').append(items.size()).append(" 已完成)");
    return sb.toString();
}
```

工具执行体把错误变成普通的 tool_result 返回给模型，而不是让整个循环崩掉——模型看到"最多允许 20 个待办事项"后会自己改小清单重试：

```java
private static String runTodoWrite(JsonNode input) {
    try {
        String output = TODO.update(input.path("todos"));
        System.out.println("\n## 当前任务清单\n" + output + "\n");
        return output;
    } catch (IllegalArgumentException e) {
        return "错误：" + e.getMessage();
    }
}
```

### 2. todo_write 的工具定义

工具池只在 `TOOL_SPECS` 里加一行。`todos` 是带嵌套结构的数组参数，每次传的是完整清单，不是增量操作：

```java
private static final String[][] TOOL_SPECS = {
    {"bash", "执行一条 Shell 命令并返回输出。工作目录为当前目录。",
     """
     {"type":"object","properties":{"command":{"type":"string","description":"要执行的命令"}},"required":["command"]}
     """},
    // s05 新增：todo_write。todos 每次提交的是"完整清单"（整表替换），不是增量修改。
    {"todo_write", "创建并管理当前会话的任务清单。开始多步任务前先用它列出计划步骤，执行过程中用完整清单更新每项状态。",
     """
     {"type":"object","properties":{"todos":{"type":"array","maxItems":20,"items":{"type":"object","properties":{"content":{"type":"string","minLength":1},"status":{"type":"string","enum":["pending","in_progress","completed"]}},"required":["content","status"]}}},"required":["todos"]}
     """},
};
```

`s01` 的 `Llm.chat` 会把这份 schema 自动导出成 Anthropic 的 `input_schema` 或 OpenAI 的 `function.parameters`，两种协议一行都不用改。

### 3. 状态回注：每轮回显 + 三回合催办

模型每次调用 `todo_write`，渲染文本就是该次调用的 tool_result，立刻回到上下文里。除此之外，`agentLoop` 里有一个计数器：哪一轮用了 `todo_write` 就清零，连续 3 个工具轮次没用，就把**当前清单状态**装进 `<reminder>` 附在本轮的 tool_result 之后：

```java
roundsSinceTodo = usedTodo ? 0 : roundsSinceTodo + 1;
if (roundsSinceTodo >= 3) {
    String reminder = "<reminder>已经连续 " + roundsSinceTodo
            + " 个回合没有更新待办清单了。当前清单：\n" + TODO.render()
            + "\n请检查任务状态、更新已完成项，然后继续。</reminder>";
    System.out.println("[reminder] " + abbrev(reminder, 200));
    results.add(Block.text(reminder));
    roundsSinceTodo = 0;
}
messages.add(Msg.userBlocks(results));
```

`results` 里前面是各次工具调用的 `tool_result` 块，`Block.text` 追加在最后。在我们的双协议模型里，这一条内部消息会按各自格式展开：Anthropic 是一条 user 消息里排在 tool_result 之后的 text 块；OpenAI 是在所有 `role:"tool"` 消息之后补一条 `role:"user"` 消息。

`TodoManager` 的唯一实例 `TODO` 跨轮保留，同一会话里清单一直在；催办周期清零后，下次再连续 3 轮不动才会再催一次，避免每轮刷屏。

### 4. 系统提示：事前讲规矩

催办是"事后拉回来"，提示词是"事前讲规矩"。本章的系统提示加了规划引导：

```java
开始任何多步任务前，先用 todo_write 列出你的计划步骤，再动手执行；
执行过程中随进度用 todo_write 更新每项状态（pending / in_progress / completed），
同一时间只保持一个 in_progress，全部完成后再收尾。
```

规则讲在前面，催办就只是兜底。

一次多步任务的典型流转：先调 `todo_write` 列出全部步骤（全 `pending`）→ 把第一步标成 `in_progress` → 用 `bash` 执行并检查结果 → 把已完成项标成 `completed`、下一步标成 `in_progress` → 继续，直到全部完成收尾。

## 关键设计

**为什么清单能让完成率翻倍？因为它在上下文里赖着不走。** 内部规划只在模型"想到"的那一瞬存在；清单则变成了消息历史里的工具调用和 tool_result，每一轮模型都能看到它，提交一次就被回显一次，连续三轮不看还会被 harness 把当前清单重新贴回眼前。注意力被反复拉回同一张表，漏项和跑偏自然减少。

**todo 不替你执行。** `todo_write` 不给 Agent 增加任何执行能力，它增加的是规划能力——是给模型看的一面镜子。真正改文件、跑命令的仍然是 `bash`；写清单不会让任何事真的发生。

**整表替换，而不是增量修改。** "加一条 / 改第几条"省一点传输，却要求模型精确维护一份"服务器上当前清单"的心智副本——这正是它最不擅长的事。整表替换把状态机复杂度收进 `TodoManager`，模型只负责对着当前事实重新声明一遍；写错了重新提交一张正确的表就行。

**硬约束逼模型好好维护。** 内容不能为空（空任务只占上下文）、状态只能三选一（拼错的状态会破坏渲染与统计）、最多 20 项（防止在有限上下文里催生执行不完的庞大路线图）、同时只能一个 `in_progress`（语言模型本质是串行的，多个"进行中"只会让它反复横跳、上下文碎片化）。不合规直接拒绝并说明原因。

**同一时间只允许一个 `in_progress`。** 备选方案是允许多个并行任务，看似更快，实际是逼模型在每一步都做出明确的优先级决策：现在到底做哪一件。

## 试一下

> **安全提示**：代码会执行模型生成的 shell 命令。建议在临时目录里跑。

```sh
# 首次：准备依赖与配置
mvn -q dependency:copy-dependencies -DoutputDirectory=lib
cp .env.example .env        # 填入 API_KEY（默认走 DeepSeek，环境变量 DEEPSEEK_API_KEY 亦可）

bin/run.sh s05_todo_write   # Windows 用 Git Bash
```

试试这些提示词：

1. `分三步：列出 md 文件数量、列出 java 文件数量、把两个结果写入 counts.txt。先列计划再执行`
2. `把当前目录下所有 .md 文件重命名成小写，然后统计每个文件的行数`
3. `给当前目录写一个 3 个文件的 Java 小工具包，写完编译并运行一遍`

观察重点：

- 第一次工具调用是不是 `todo_write`？它列了几步？
- 执行过程中，清单会不会先打印在终端（`## 当前任务清单`），状态有没有从 `[ ]` 变成 `[>]` 再变成 `[x]`？
- 如果模型连续干活忘了更新，终端里会不会出现 `[reminder]`，模型随后有没有把清单补上？
- 模型提交不合规清单（比如同时两个 `in_progress`）时，错误是怎么作为 tool_result 返回、模型又是怎么自我修正的？

## 下一步

[s06: Subagent](../s06_subagent/) —— Agent 能计划了，但如果一个任务太大（比如"重构整个认证模块"），光靠一张 TODO 列表不够。把大任务拆成子任务，每个子任务派一个独立的 Agent，它们有自己的干净上下文，不会互相污染。