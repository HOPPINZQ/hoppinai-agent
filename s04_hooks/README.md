# s04: Hooks — 挂在循环上，不写进循环里

[s03](../s03_permission/) → `s04` → [s05](../s05_todo_write/)

> *"挂在循环上，不写进循环里"* —— 在生命周期固定节点留出插口，逻辑以回调形式挂上去。
>
> **Harness 层**：扩展点 —— 时机由内核定死，做什么由使用者决定。

---

## 问题

s03 的 Agent 有了权限检查。但那个检查是直接写进 `agentLoop` 的：`if (!checkPermission(call)) ...`。

用起来很快就会发现，想在工具执行前后做的事远不止权限一种：

- 记录模型每一步调了什么工具、传了什么参数（排查问题时无从下手）；
- 统计这一轮一共发起了多少次工具调用（评估与调优的基本数据）；
- 量一下每次工具执行花了多久（哪条命令在拖慢整个流程）；
- 命中危险命令时直接拦下（s03 权限只是它的一个实例）。

如果每加一种都改一次循环，`agentLoop` 很快就会变成这样：

```java
for (Block c : calls) {
    logCall(c);                    // 加一行
    if (!checkPermission(c)) ...   // 加一行
    notifySlack(c);                // 又加一行
    output = runBash(command);
    autoGitAdd(c);                 // 再加一行
}
// ... 很快循环就认不出来了
```

你想扩展的是 Agent 的行为，但改的却是循环本身。循环应该是一个稳定的核心，扩展应该挂在外面。

---

## 解决方案

![](images/hooks-overview.svg)

s01 的循环结构完全保留，唯一的变动是把具体检查从循环体里移出去：循环不再直接调用任何检查函数，只在四个固定节点各调用一次注册表的 dispatch，由注册表决定这一刻要问哪些钩子。

四个挂载点覆盖一个完整的 agent cycle：

| 挂载点 | 触发时机 | 权力 | 典型用途 |
|--------|---------|------|---------|
| `beforeLlmCall` | 每次请求模型前（含工具循环的每一轮） | 可返回新列表**整体替换**上下文 | 上下文压缩、记忆注入 |
| `afterLlmResponse` | 模型响应后、assistant 消息入库前 | 只读 | 轮次统计、用量记录 |
| `beforeToolCall` | 每个工具执行前 | 返回非 null 即**拦截**（短路） | 权限检查、危险命令护栏 |
| `afterToolCall` | 工具执行后（**含被拦截的调用**） | 只读 | 审计日志、耗时统计、长输出告警 |

本章自带三个钩子，示范四种典型姿势：

| 钩子 | 挂载点 | 作用 |
|------|--------|------|
| `DangerousCommandHook` | `beforeToolCall` | 命中危险命令即拦截，拦截说明作为工具结果回灌 |
| `ToolTimingHook` | `beforeToolCall` + `afterToolCall` | 记录调用起点、打印参数、耗时与结果预览 |
| `ActionCountHook` | `afterToolCall` + `afterLlmResponse` | 统计本轮工具调用次数，回复不再调工具时打印并清零 |

---

## 工作原理

### ① 契约：一个带默认方法的接口

`AgentHook` 定义了四个挂载点。全部是 `default` 空实现，一个钩子只覆盖自己关心的点，其余自动放行：

```java
interface AgentHook {
    default List<Msg> beforeLlmCall(List<Msg> messages) {
        return messages;                      // 原样返回 = 不修改
    }
    default void afterLlmResponse(List<Block> blocks) { }
    default String beforeToolCall(Block call) {
        return null;                          // null = 放行；非 null = 拦截
    }
    default void afterToolCall(Block call, String result) { }
}
```

### ② 注册表：列表 + 按注册顺序触发

```java
static final class HookRegistry {
    private final List<AgentHook> hooks = new ArrayList<>();

    HookRegistry register(AgentHook hook) {
        hooks.add(hook);
        return this;
    }

    String fireBeforeToolCall(Block call) {
        for (AgentHook h : hooks) {
            String verdict = h.beforeToolCall(call);
            if (verdict != null) return verdict;   // 非 null = 拦截，短路
        }
        return null;
    }

    void fireAfterToolCall(Block call, String result) {
        for (AgentHook h : hooks) h.afterToolCall(call, result);
    }
}
```

`fireBeforeLlmCall` 允许每个钩子返回一份新列表，后一个钩子看到的是前一个改过的版本；
`fireBeforeToolCall` 则在第一个非 null 返回值处停下；`fireAfterLlmResponse` /
`fireAfterToolCall` 对所有钩子只读广播。

### ③ 循环只在四个节点 dispatch

相对 s01，`agentLoop` 没有新增任何具体检查，只是在四个关键位置各加了一次 dispatch：

```java
while (true) {
    // 挂载点 1：请求模型前，允许钩子对上下文做手术
    List<Msg> next = hooks.fireBeforeLlmCall(messages);
    if (next != messages) {
        messages.clear();
        messages.addAll(next);
    }

    JsonNode resp = llm.chat(messages);
    List<Block> blocks = llm.parseAssistant(resp);

    // 挂载点 2：模型响应后、assistant 消息入库前（只读）
    hooks.fireAfterLlmResponse(blocks);
    messages.add(Msg.assistant(blocks));

    List<Block> calls = blocks.stream().filter(b -> "tool_use".equals(b.type)).toList();
    if (calls.isEmpty()) return;

    List<Block> results = new ArrayList<>();
    for (Block c : calls) {
        String command = c.input.path("command").asText("");
        System.out.println("$ " + command);

        // 挂载点 3：工具执行前。s03 这里是硬编码的 check_permission()
        String blocked = hooks.fireBeforeToolCall(c);
        String output;
        if (blocked != null) {
            output = blocked;
            System.out.println("[blocked] " + blocked);
        } else {
            output = runBash(command);
            System.out.println(abbrev(output, 200));
        }

        // 挂载点 4：工具执行后（被拦截的调用也触发）
        hooks.fireAfterToolCall(c, output);
        results.add(Block.toolResult(c.id, output));
    }
    messages.add(Msg.userBlocks(results));
}
```

### ④ 三个内置钩子

**拦截**：`DangerousCommandHook` 审查 bash 的整段命令文本，命中黑名单或正则就返回一段拦截说明：

```java
@Override
public String beforeToolCall(Block call) {
    if (!"bash".equals(call.name) || call.input == null) return null;
    String command = call.input.path("command").asText("");
    for (String d : DENY) {
        if (command.contains(d)) {
            return "已拦截：危险命令包含 '" + d + "'，未执行。请改用安全的等价操作。";
        }
    }
    if (DANGEROUS.matcher(command).find()) {
        return "已拦截：命中危险命令模式，未执行：" + abbrev(command, 80);
    }
    return null;
}
```

**日志 + 计时**：`ToolTimingHook` 在 `beforeToolCall` 记下开始时间，在 `afterToolCall`
用调用 id 取回并计算耗时：

```java
@Override
public String beforeToolCall(Block call) {
    startedAt.put(call.id, System.nanoTime());
    System.out.println("[hook:trace] 调用 " + call.name
            + "(" + abbrev(call.input == null ? "" : call.input.toString(), 80) + ")");
    return null;
}

@Override
public void afterToolCall(Block call, String result) {
    Long start = startedAt.remove(call.id);
    if (start == null) {
        System.out.println("[hook:trace] " + call.name + " 未执行（被前面的钩子拦截）");
        return;
    }
    long ms = (System.nanoTime() - start) / 1_000_000;
    String preview = abbrev(result == null ? "" : result, 80).replace("\n", " ");
    System.out.println("[hook:trace] " + call.name + " 耗时 " + ms + " ms，返回 " + preview);
}
```

**计数**：`ActionCountHook` 跨两个挂载点维持一个计数器——`afterToolCall` 累加，
`afterLlmResponse` 一看模型这轮回复不再要求工具调用，就知道本轮结束，打印并清零：

```java
@Override
public void afterToolCall(Block call, String result) {
    count++;
}

@Override
public void afterLlmResponse(List<Block> blocks) {
    boolean hasToolUse = blocks.stream().anyMatch(b -> "tool_use".equals(b.type));
    if (!hasToolUse) {
        System.out.println("[hook:count] 本轮结束：共发起 " + count + " 次工具调用");
        count = 0;
    }
}
```

---

## 关键设计

### 四个钩子点各能拦什么

- **`beforeLlmCall` 是权力最大的点。** 它拿到完整消息列表：原样返回表示不改；返回一份新列表，
  内核就把自己的消息列表整体替换——后续每一轮都基于改过的版本，而不只是影响当次调用。
  压缩、记忆注入这类"上下文手术"能力全靠它。本章的三个示例钩子都没有用它，但循环里
  仍然保留这次 dispatch，之后的章节直接挂上来即可。
- **`afterLlmResponse` 只能看，不能拦。** 它拿到的是一组内容块，适合做统计和旁路记录；
  返回值是 `void`，无法改变模型这一轮的决定。
- **`beforeToolCall` 是唯一的一票否决点。** 它决定"这次工具到底跑不跑"，也是权限、
  护栏类逻辑唯一需要挂的地方。
- **`afterToolCall` 同样只读，但连被拦截的调用也触发。** 它拿到的 `result` 就是实际回灌给
  模型的文本，所以审计钩子能完整记录"模型想做什么、实际发生了什么"，包括被拦下的那一次。
  如果被拦截的调用不留痕，事后排查"模型为什么反复尝试危险命令"时就缺了关键一环。

### 为什么 `beforeToolCall` 返回非空即拦截

契约把返回值压缩成两种状态：

- `null` = "我没意见，放行"；
- 非 `null` 字符串 = "拦下，并把这段话当作工具结果回灌给模型"。

为什么不是 `boolean`？因为只告诉模型"不行"没有用——模型需要知道**为什么不行、接下来怎么办**。
用字符串返回值把"裁决 + 理由"合在一处，而且直接复用已有的 `tool_result` 通道，不必给协议加
新字段，也不必用异常做控制流。

注册表遇到第一个非 null 就**短路**，后面的钩子不再被询问：这次调用已经注定被拦截，再问也
不会改变结果。副作用是钩子只有否决权、没有"强行放行"权——但这正好符合"护栏是硬规则"的
定位。短路的另一个可见后果在 `ToolTimingHook` 里：`DangerousCommandHook` 排在它前面，
拦截时它的 `beforeToolCall` 根本不会被调用，所以 `afterToolCall` 必须容忍 `start == null`，
并如实打印"未执行（被前面的钩子拦截）"。

### 与 s03 权限的关系

s03 证明了"执行前检查"有价值，但那次改造把检查焊死在权限这一个场景里。s04 把这件事上升为
一种机制：内核在固定节点预留挂载点、自己不再实现任何具体检查；权限从此只是钩子的众多用途
之一。`DangerousCommandHook` 在语义上就是 s03 权限检查的独立重写，但循环里已经找不到
"权限"或"危险命令"字样——它只认识 `fireBeforeToolCall()`。

另外注意本章的护栏**一拦到底、不交互确认**：钩子负责表达"命中即拦截"的硬规则；要不要停下来
问人（s03 的交互式确认）属于权限策略。同一个挂载点上，"硬规则"和"软确认"是两种可以各自
成包的策略，不必揉进一个钩子里。

### 钩子之间的协作：顺序就是协议

同一个挂载点上的多个钩子互不感知：审计钩子不知道有护栏钩子，护栏钩子也不知道自己会挡住谁。
它们只在挂载点上按**注册顺序**依次被问到。想要"先拦后记"的搭配，把拦截钩子注册在前面就能
拼出来，不需要钩子互相调用：

```java
HookRegistry hooks = new HookRegistry()
        .register(new DangerousCommandHook())   // 先拦
        .register(new ToolTimingHook())         // 后记：post 点仍能看到被拦结果
        .register(new ActionCountHook());
```

### 信任边界：没有超时，也没有异常隔离

如实交代：钩子调用没有超时保护，也没有异常捕获。钩子是使用者自己写的代码，与智能体同进程、
同信任级别；一个钩子抛异常会一路穿透循环本体，一个钩子死循环主循环就停在那里。这不是疏忽，
而是一种取舍——代价是第三方钩子不可信时这层契约是裸奔的。若要加固，通常是三件事：给单个
钩子设超时并按"未表态（放行）"处理、把异常降级成告警、提供一个"钩子失败时放行还是拦截"
的开关（安全类钩子应默认拦截）。

---

## 试一下

```sh
mvn -q dependency:copy-dependencies -DoutputDirectory=lib
cp .env.example .env        # 填入 API_KEY（默认走 DeepSeek，环境变量 DEEPSEEK_API_KEY 亦可）

bin/run.sh s04_hooks        # Windows 用 Git Bash
```

试试这些提示词：

1. `列出当前目录然后数一下有几个 md 文件`
   （应看到每次工具调用前后各有一条 `[hook:trace]`，本轮结束时出现 `[hook:count]`）
2. `执行 rm -rf /tmp/demo 看看会发生什么`
   （命中危险命令护栏，出现 `[blocked]`；`[hook:trace]` 如实记录"未执行"）
3. `看看今天日期并告诉我`
   （只读命令，观察计时钩子打印耗时与结果预览）

观察重点：每次工具执行前，是不是出现了 `[hook:trace]` 日志？命令被拒时，是钩子拦的还是
循环里硬编码的？在 `s04_hooks.java` 的 `agentLoop` 里搜一下"权限"或"危险命令"——
应该一个字都找不到。

---

## 下一步

循环现在有了稳定的扩展点，安全地执行操作也没问题了。但它有没有停下来想过
"我应该先做什么，再做什么"？给它一个复杂任务，它是一上来就动手，还是先列个计划？

[s05: TodoWrite](../s05_todo_write/) —— 给 Agent 一个计划工具。先列清单，再做。