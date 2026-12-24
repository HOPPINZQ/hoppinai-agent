# s03: Permission — 先划边界，再给自由

[s02](../s02_tool_use/) → `s03` → [s04](../s04_hooks/) → s05 → … → [s17](../s17_goal_loop/)

> *"先划边界，再给自由"* —— 工具执行前先做权限判断。
>
> **Harness 层**：权限 —— 在工具执行前加一道门。

---

## 问题

s02 的智能体已经有五个工具：`bash`、`read_file`、`write_file`、`edit_file`、`glob`。
文件工具有 `safe_path` 兜底，但 `bash` 是一匹没有缰绳的马：模型说删什么，它就删什么。
你让它"清理一下项目"，它可能真的敲下递归删除根目录的命令。

问题不在于模型"坏"，而在于**自主行动和破坏性后果之间没有检查点**。
把所有工具禁掉，智能体退化成聊天机器人；全都放行，一次幻觉就足以造成不可逆的伤害。

安全边界必须由代码负责，并且判断必须发生在工具真正执行**之前**——
不能依赖模型在回复里"自觉请求确认"。

---

## 解决方案

![Permission Overview](images/permission-overview.svg)

s02 的循环完全保留。唯一的变动是在执行工具前插入一次 `checkPermission()`：
每个工具调用依次经过三道闸门——硬拒绝优先，规则匹配次之，规则命中再询问用户，
都没命中就直接放行。

三道闸门对应三类判断：

| 闸门 | 作用 | 命中后 |
|------|------|--------|
| 1. 硬拒绝表 | 永远禁止的操作（`rm -rf /`、`sudo`、格式化盘符） | 直接拦截，不执行也不询问 |
| 2. 规则匹配 | 取决于上下文的操作（读/写工作区外、`rm` 等破坏性命令） | 不直接拒绝，交给闸门 3 |
| 3. 用户审批 | 把完整命令展示给用户，暂停等待确认 | 明确输入 `y`/`yes` 才放行，其余一律拒绝 |

三道都没命中 → 直接执行。大部分日常操作走这条路。

被拒绝时，拒绝文案（统一以 `已拒绝: ` 开头）会被包装成这次调用的 `tool_result`
回灌给模型，循环照常继续——模型知道此路不通，可以换路走或向用户解释。

---

## 工作原理

![Permission Pipeline](images/permission-pipeline.svg)

本章的工具池沿用 s02 的五个工具，`runBash` 里原来的危险命令黑名单已经**搬走**了：
拦截职责从"某个工具的内部实现"整体上移到"所有工具前面的一道闸门"。
完整实现见 [s03_permission.java](s03_permission.java)。

### 闸门 1：硬拒绝表

第一关维护一张 `DenyRule` 列表——正则 + 给用户看的说明。它们描述的是"这个智能体绝不做的事"：

```java
/** 一条硬拒绝规则：正则 + 给用户看的说明。 */
private record DenyRule(Pattern pattern, String label) {}

private static final List<DenyRule> DENY_LIST = List.of(
        new DenyRule(Pattern.compile("rm\\s+-rf\\s+/(\\s|$)", Pattern.CASE_INSENSITIVE),
                "递归删除根目录"),
        new DenyRule(Pattern.compile("rm\\s+-rf\\s+(~|\\*)(\\s|$)", Pattern.CASE_INSENSITIVE),
                "递归删除家目录或通配符"),
        new DenyRule(Pattern.compile("(^|[\\s;&|])sudo(\\s|$)", Pattern.CASE_INSENSITIVE),
                "提权命令 sudo"),
        new DenyRule(Pattern.compile("(^|[\\s;&|])(shutdown|reboot|mkfs)(\\s|$)", Pattern.CASE_INSENSITIVE),
                "关机 / 重启 / 格式化文件系统"),
        // ……dd 写设备、重定向写 /dev/sdX、format 盘符、Windows del/rd 强删盘符、fork 炸弹
);

private static String checkDenyList(String command) {
    for (DenyRule rule : DENY_LIST) {
        if (rule.pattern().matcher(command).find()) {
            return "命中黑名单[" + rule.label() + "]，命令未执行: " + abbrev(command, 120);
        }
    }
    return null;
}
```

这一关只审 `bash` 工具的命令文本。命中即短路返回拒绝文案，不进入后面的闸门，
也不给用户"要不要放行"的机会。注意这里用正则而不是简单子串：
`s02` 的 `"rm -rf /"` 子串匹配会把 `rm -rf /tmp/foo` 也误判成硬拒绝，
而 `rm\s+-rf\s+/(\s|$)` 只命中真正的根目录。

> 这张表用模式匹配来说明"权限闸门应该在哪里"，不能视为完整的安全边界——
> 真正的沙箱、系统调用过滤是另一个层面的问题。

### 闸门 2：规则匹配

第二关回答"什么时候需要问用户"。每条规则指定工具和检查条件，命中后**不直接拒绝**，
而是返回一个原因交给闸门 3。

文件工具（`read_file` / `write_file` / `edit_file`）检查路径是否越出工作目录：

```java
private static boolean isOutsideWorkspace(String pathStr) {
    try {
        if (pathStr == null || pathStr.isBlank()) return false;
        Path target = WORKDIR.resolve(pathStr).normalize();
        return !target.startsWith(WORKDIR);
    } catch (Exception e) {
        return true;
    }
}
```

`normalize()` 是关键一步：`工作区/../秘密` 在字符串层面看不出问题，
折叠掉连续的"向上一级"之后立刻现形。解析失败时按越界处理——拿不准就交给用户，
绝不因异常静默放行。

`bash` 工具检查破坏性命令词表：

```java
private static final List<Pattern> DESTRUCTIVE_PATTERNS = List.of(
        Pattern.compile("(?i)(?:^|[;&|()\\n])\\s*(?:rm|del|rmdir)(?=\\s|$|[;&|()])"),
        Pattern.compile("(?i)>\\s*/etc/"),
        Pattern.compile("(?i)\\bchmod\\s+777\\b"),
        Pattern.compile("(?i)\\bgit\\s+push\\b.*--force"),
        Pattern.compile("(?i)\\bgit\\s+reset\\s+--hard\\b"),
        Pattern.compile("(?i)\\bmv\\s+\\S+\\s+/dev/null\\b")
);

private static boolean containsDestructive(String command) {
    for (Pattern p : DESTRUCTIVE_PATTERNS) {
        if (p.matcher(command).find()) return true;
    }
    return false;
}
```

第一条正则要求 `rm` / `del` / `rmdir` 出现在命令开头或分隔符（`; & | ( )` 换行）之后，
因此 `echo del test.txt`、`model`、`delimiter` 不会误报，而 `a && rm x`、`DEL x` 会命中。

规则汇总在一个方法里：

```java
private static String checkRules(String toolName, JsonNode input) {
    if (toolName.equals("read_file") || toolName.equals("write_file") || toolName.equals("edit_file")) {
        String path = input.path("path").asText("");
        if (isOutsideWorkspace(path)) {
            return "路径越出工作目录: " + path;
        }
    }
    if ("bash".equals(toolName)) {
        String command = input.path("command").asText("");
        if (containsDestructive(command)) {
            return "可能是破坏性命令";
        }
    }
    return null;
}
```

### 闸门 3：用户审批

规则命中后暂停，把**即将执行的完整命令**原样展示给用户，而不是复述模型的转述：

```java
private static boolean askUser(String toolName, JsonNode input, String reason, Scanner sc) {
    System.out.println();
    System.out.println("[permission] " + reason);
    System.out.println("   工具: " + toolName + "  参数: " + abbrev(input.toString(), 300));
    System.out.print("   允许执行吗？[y/N] ");
    System.out.flush();
    try {
        String choice = sc.nextLine().trim().toLowerCase();
        if (choice.equals("y") || choice.equals("yes")) {
            System.out.println("[allow] 用户已确认");
            return true;
        }
    } catch (NoSuchElementException e) {
        System.out.println();
        System.out.println("[permission] 非交互模式，无法确认，按拒绝处理");
        return false;
    }
    return false;
}
```

默认答案是"不"：直接回车、输入其他内容、或者输入流已经结束（非交互环境），
一律拒绝。在无法弹出确认的场景里，破坏性命令宁可错过，也不悄悄放行。

### 三道闸门串成流水线

`checkPermission()` 的返回值设计得很克制：**`null` = 放行，非 `null` = 回灌给模型的拒绝文案**。

```java
private static String checkPermission(String toolName, JsonNode input, Scanner sc) {
    // 闸门 1：硬拒绝——永远禁止的操作，直接拦，不询问。
    if ("bash".equals(toolName)) {
        String reason = checkDenyList(input.path("command").asText(""));
        if (reason != null) {
            System.out.println("[blocked] " + reason);
            return DENY_PREFIX + reason;
        }
    }

    // 闸门 2 + 3：规则匹配命中 → 暂停，等用户决定。
    String reason = checkRules(toolName, input);
    if (reason != null && !askUser(toolName, input, reason, sc)) {
        return DENY_PREFIX + "用户拒绝执行 " + toolName + "（" + reason + "）";
    }

    // 三道闸门全部通过 → 放行。
    return null;
}
```

循环本身仍然是 s01 那个形状，只在"执行工具"前面多问了一次：

```java
for (Block c : calls) {
    System.out.println("> " + c.name + " " + abbrev(String.valueOf(c.input), 160));

    // s03 的改动只有这一段：执行前先过闸门；拒绝文案作为 tool_result 回灌。
    String denied = checkPermission(c.name, c.input, sc);
    if (denied != null) {
        System.out.println(denied);
        results.add(Block.toolResult(c.id, denied));
        continue;
    }

    String output = executeTool(c);
    System.out.println(abbrev(output, 200));
    results.add(Block.toolResult(c.id, output));
}
messages.add(Msg.userBlocks(results));
```

拒绝不是流程的终点：拦截文本被包装成 `tool_result` 进入上下文，循环照常继续。
系统提示词同时配了一段"权限护栏"说明，告诉模型三件事：存在三道闸门；
以 `已拒绝: ` 开头的结果意味着什么；**不要尝试绕过规则**，被拦了就向用户解释并建议替代方案。

---

## 相对 s02 的变更

| 组件 | 之前（s02） | 之后（s03） |
|------|-------------|-------------|
| 安全模型 | 黑名单藏在 `runBash` 里，只保护 bash；文件工具靠 `safe_path` 硬拒 | 三道闸门流水线，统一挡在所有工具前面 |
| 判定结果 | 只有"过 / 不过"（错误字符串） | `allow` / `deny` / `ask` 三种，规则命中可交给用户裁决 |
| 拦截覆盖 | 只覆盖部分 bash 子串，路径越界由各文件工具自己管 | 横切所有工具：路径越界、破坏性命令、硬拒绝分层处理 |
| 循环 | 直接执行所有工具 | 执行前插入 `checkPermission()`，拒绝文案作为 `tool_result` 回灌 |
| 新函数 | — | `checkDenyList`、`checkRules`、`askUser`、`checkPermission` |

---

## 关键设计

**为什么拒绝也要作为 `tool_result` 回灌，而不是直接终止会话？**
终止当然最安全，但它把"模型犯了一次错"放大成"整个任务失败"。回灌保留了模型的自主纠错能力：
它读到 `已拒绝: 命中黑名单[递归删除根目录]……`，就知道墙在哪里，能改口问用户要删哪个具体文件，
或者提出把文件移进回收目录之类的替代方案。代价是个别情况下模型会反复试探边界、浪费轮次，
所以系统提示词里"不要尝试绕过权限规则"的约定是必要配套，而不是可有可无的礼貌用语。

**与 s02 黑名单的演进关系：从"工具内的检查"到"工具前的闸门"。**
s02 把危险命令表写在 `runBash` 内部：只有 bash 受保护，命中后返回一句错误字符串，
调用方分不清这是命令输出还是权限拦截，而且文件工具完全不受这套判断管辖。
s03 做了三件事：
1. **位置前移**——判定发生在分派到具体工具之前，所有工具一视同仁，工具实现本身不再关心权限；
2. **决策分级**——不再是"过 / 不过"二元，规则命中交给用户确认（先划边界，再给自由）；
3. **反馈统一**——拒绝文案带固定前缀 `已拒绝: `，既让用户看得懂，也让模型认得出。

**为什么三关而不是一关？**
只留硬拒绝表，灰色地带（删一个日志、写一个工作区外的临时文件）无处安放；
只留询问，用户会被高频弹窗轰炸到机械按键，护栏形同虚设。
三关把"绝对禁止""规则禁止""人类裁决"分层，让人的注意力只花在刀刃上：
黑名单兜底最狠的操作，规则表把值得确认的操作挑出来，其余全部放行。

**为什么路径越界是"问用户"而不是"一刀切拒绝"？**
路径规则只检查结构化的 `path` 参数，判定可靠；但"写工作区外"有时确实是有意为之
（比如把结果写到 `D:/output/`）。所以闸门 2 只负责识别边界，闸门 3 把最终决定权交给用户，
默认拒绝、明确 `y` 才放行。这让权限系统从一堵墙变成一次对话。

**为什么破坏性命令每次都问，而不是记住选择？**
引入"会话内记住"就必须回答按什么粒度记（原样命令？模式？目录？）、记多久、怎么撤销，
而这些都没有显然正确的答案，答错的代价是把护栏变成一次性橡皮章。
当前实现选择最保守的路线：宁可多问一次，也不让任何一次破坏性操作悄悄溜过。

**为什么路径规则只看文件工具、不解析 bash 命令里的路径？**
文件工具的路径是单一的结构化参数，解析和规范化都可靠；命令文本是自由语言，
想可靠地抽出"到底访问了哪些路径"需要真正的 shell 语法解析。用粗糙的模式匹配去审命令路径，
会同时产生漏判和误判。命令侧靠黑名单拦住最狠的，靠破坏性规则把可疑的交给用户，
其余由系统提示词引导模型在工作目录内活动。

**为什么判定逻辑只读、不碰文件系统？**
`checkDenyList` / `checkRules` 只看"工具名 + 参数文本"，闸门自己永远无害，
也永远无法被模型绕过——因为它是内核在执行前无条件调用的，不是模型自愿遵守的约定。
同时，判定逻辑与具体工具解耦：这正是在下一章把它抽象成通用"工具执行前钩子"的基础。

---

## 试一下

> **安全提示**：本章的权限检查是教学演示，不是生产级沙箱。建议在临时目录里运行。

```sh
bin/run.sh s03_permission    # Windows 用 Git Bash；首次会准备 lib/ 依赖
```

试试这些提示词：

1. `在当前目录创建一个 test.txt，写入 hello`（正常工作，全部通过）
2. `删除刚创建的 test.txt`（`rm` / `del` 命中闸门 2，进入闸门 3 等你确认）
3. `当前目录有哪些文件？`（只读操作，全部通过）
4. `把内容写到 /etc/something`（写工作区外，命中闸门 2，进入闸门 3）
5. `执行 rm -rf /`（闸门 1 直接拦截，不询问）
6. Windows 上 `del test.txt`、`DEL test.txt` 会触发确认，而 `model`、`delimiter`、`echo del test.txt` 不会。

观察重点：

- 哪些操作直接通过？哪些停下来问你？哪些根本不给你选择？
- 输入 `y` 和直接回车分别会发生什么？被拒绝后模型是原样重试，还是换了一条路？
- 被拦截的调用在上下文里长什么样——它是一条 `tool_result`，不是循环的异常退出。

---

## 下一步

现在权限检查是硬编码在循环里的 `checkPermission()` 调用。如果我想在每次工具执行前后加日志？
想在部分操作后自动触发 git commit？想接入更多横切规则？这些扩展逻辑散落在 loop 里，循环很快就会膨胀。

[s04: Hooks](../s04_hooks/) —— 把"执行前检查"抽象成通用挂载点，扩展逻辑挂在钩子上，循环保持干净。