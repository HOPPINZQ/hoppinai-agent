# s10: Task System — 大目标拆成小任务, 排好序, 持久化

[s09: Memory](../s09_memory/) → `s10` → [s11: Background Tasks](../s11_background_tasks/)

> *"大目标拆成小任务, 排好序, 持久化"* —— 文件持久化的任务图，多 agent 协作的基础。
>
> **Harness 层**：目标持久化 —— 计划离开对话，落成磁盘上可恢复的进度。

---

## 问题

s05 的 `todo_write` 让 Agent 记录当前任务的执行步骤。清单里的每一项只有内容和状态，用来提醒 Agent 接下来还要做什么。

当目标被拆成"建数据库表 → 写接口 → 加测试"这样的子任务时，光有一张平面清单就不够了：Harness 还需要知道它们之间的**先后关系**（表建好才能写接口，接口定下来才能写测试），每个任务由**谁负责**，以及"现在到底能开始哪一个"。

`todo_write` 没有记录依赖和分工。它可以显示"写接口"仍未完成，却回答不了"它是不是被卡住了、被谁卡住了、什么时候能解锁"。而且它只活在当前会话的内存里：上下文一压缩、进程一重启，计划就没了。

本章加入 Task System。每个任务有独立的 ID 和一个落盘 JSON 文件，`blockedBy` 记录前置任务，`owner` 记录负责的执行者，状态在 `pending → in_progress → completed` 之间流转。

---

## 解决方案

![Task System Overview](images/task-system-overview.svg)

在 s01 的循环和 bash 工具之上，本章加入 6 个任务工具，并把任务持久化到工作目录的 `.tasks/` 目录：

- `task_create` / `task_update`：两阶段建图——先创建全部节点拿到运行时 ID，再用这些 ID 声明依赖边；写入时拒绝自依赖、缺失依赖和环。
- `task_list` / `task_get`：查看整块任务板和单条任务的完整 JSON。
- `task_claim` / `task_complete`：认领就绪任务、完成并报告刚被解锁的下游。

TodoWrite 与 Task System 的区别：

| | TodoWrite (s05) | Task System (s10) |
|---|---|---|
| 定位 | 当前任务的执行清单 | 可恢复、可调度的任务系统 |
| 存储 | 进程内内存 | `.tasks/{id}.json` |
| 依赖 | 无 | `blockedBy` 依赖图 |
| 生命周期 | 当前会话 | 跨会话 / 跨进程 |
| 分工 | 不负责认领 | `owner` / `claim` |
| 状态 | pending / in_progress / completed | pending / in_progress / completed |
| 更新契约 | 整表替换 | 对单条记录做创建、读取、更新、列举 |

---

## 工作原理

![Task DAG](images/task-dag.svg)

### Task：一个任务就是一个 JSON 文件

任务的数据结构直接对应磁盘上的 JSON：

```java
static final class Task {
    final String id;
    final String subject;
    final String description;
    String status;
    String owner;                       // null 表示无人认领
    final List<String> blockedBy;       // 前置任务 ID 列表
```

ID 形如 `task_` 加 8 位随机十六进制，由 `SecureRandom` 生成。文件落在工作目录的 `.tasks/{id}.json`：

```json
{
  "id" : "task_e5f6a7b8",
  "subject" : "写接口",
  "description" : "实现 /users 的增删查改",
  "status" : "pending",
  "owner" : null,
  "blockedBy" : [ "task_a1b2c3d4" ]
}
```

`TaskStore` 负责 ID 格式校验、工作目录边界检查和 JSON 读写；ID 必须通过 `^task_[0-9a-f]{8}$` 校验，拼出的路径也必须落在 `.tasks/` 里，防止路径穿越。创建时用 `StandardOpenOption.CREATE_NEW` 排他写入，撞号就换一个 ID 重试。

### 两阶段建图：先建节点，再连边

模型可能在一轮回复里同时发出多个 `task_create`。这些同级调用在任何一个工具结果产生前就已经确定，所以某个 `task_create` 拿不到另一个调用刚生成的 ID。工作法因此分成两阶段：先创建全部任务，再用返回的 ID 调用 `task_update` 补依赖。

`updateDependencies` 先校验整次修改、再统一保存——目标必须仍是 `pending` 且无人认领，依赖必须存在，并且不能形成自依赖或环：

```java
Task updateDependencies(String taskId, List<String> addBlockedBy) {
    if (addBlockedBy == null) {
        throw new IllegalArgumentException("addBlockedBy 必须是任务 ID 数组");
    }
    Task task = load(taskId);
    if (!"pending".equals(task.status) || task.owner != null) {
        throw new IllegalArgumentException("任务 " + taskId + " 只能在 pending 且未认领时修改依赖");
    }
    List<String> dependencies = new ArrayList<>(new LinkedHashSet<>(addBlockedBy));
    for (String dep : dependencies) {
        if (dep.equals(taskId)) {
            throw new IllegalArgumentException("任务不能依赖自己");
        }
        if (!exists(dep)) {
            throw new IllegalArgumentException("依赖任务不存在: " + dep);
        }
        if (!task.blockedBy.contains(dep) && dependsOn(dep, taskId)) {
            throw new IllegalArgumentException("检测到依赖环: " + taskId + " -> " + dep);
        }
    }
    for (String dep : dependencies) {
        if (!task.blockedBy.contains(dep)) task.blockedBy.add(dep);
    }
    save(task);
    return task;
}
```

环检测 `dependsOn(taskId, targetId)` 沿 `blockedBy` 做一次深度遍历：如果"我想依赖的那个任务"已经（传递地）依赖我，再加这条边就会成环。重复添加已有依赖是安全的，不会产生重复边。

### 就绪计算：待处理 + 前置全部完成

一个任务能不能开始，只看 `blockedBy` 里的每一项是不是 `completed`。文件丢失或损坏的依赖一律视作未完成：

```java
List<String> incompleteDependencies(Task task) {
    List<String> incomplete = new ArrayList<>();
    for (String dep : task.blockedBy) {
        try {
            if (!"completed".equals(load(dep).status)) incomplete.add(dep);
        } catch (IllegalArgumentException e) {
            incomplete.add(dep);   // 文件不存在或损坏 → 视作未完成
        }
    }
    return incomplete;
}

/** 就绪判定只回答一个问题：前置任务是否全部 completed。 */
boolean canStart(String taskId) {
    return incompleteDependencies(load(taskId)).isEmpty();
}
```

### 认领：把"能开工"从自觉变成检查

Agent 开始做一个任务时调用 `task_claim`：先确认状态是 `pending`，再确认没有未完成的前置，然后登记 `owner`、把状态改成 `in_progress`：

```java
String claim(String taskId, String owner) {
    Task task = load(taskId);
    if (!"pending".equals(task.status)) {
        return "任务 " + taskId + " 当前是 " + task.status + "，无法认领";
    }
    List<String> incomplete = incompleteDependencies(task);
    if (!incomplete.isEmpty()) {
        return "被以下未完成任务阻塞: " + String.join(", ", incomplete);
    }
    task.owner = owner;
    task.status = "in_progress";
    save(task);
    System.out.println("  [claim] " + task.subject + " -> in_progress (owner: " + owner + ")");
    return "已认领 " + task.id + "（" + task.subject + "）";
}
```

被阻塞时，错误文本会直接列出卡住它的任务 ID，模型不用再查一遍就能知道该先做谁。

### 完成：标记完成并计算"刚刚解锁"的下游

任务做完后调用 `task_complete`，只有处于 `in_progress` 且 `owner` 匹配的任务才能完成。完成前先记住当前已经就绪的任务集合，完成后重新扫描全表取差集——差集里那些"从被阻塞变成就绪"的任务，就是这一步刚刚解锁的：

```java
String complete(String taskId, String owner) {
    Task task = load(taskId);
    if (!"in_progress".equals(task.status)) {
        return "任务 " + taskId + " 当前是 " + task.status + "，只有 in_progress 任务才能完成";
    }
    if (!owner.equals(task.owner)) {
        return "任务 " + taskId + " 属于 " + task.owner + "，不是 " + owner;
    }
    // 完成前先记住哪些任务已经是就绪态，完成后再扫一遍取差集 = 刚刚被解锁的任务。
    Set<String> readyBefore = new HashSet<>();
    for (Task t : list()) {
        if ("pending".equals(t.status) && !t.blockedBy.isEmpty() && canStart(t.id)) {
            readyBefore.add(t.id);
        }
    }
    task.status = "completed";
    save(task);
    List<String> unblocked = new ArrayList<>();
    for (Task t : list()) {
        if ("pending".equals(t.status) && !t.blockedBy.isEmpty()
                && !readyBefore.contains(t.id) && canStart(t.id)) {
            unblocked.add(t.subject);
        }
    }
    System.out.println("  [complete] " + task.subject);
    String message = "已完成 " + task.id + "（" + task.subject + "）";
    if (!unblocked.isEmpty()) {
        message += "\n解锁: " + String.join(", ", unblocked);
        System.out.println("  [unblocked] " + String.join(", ", unblocked));
    }
    return message;
}
```

### 状态机：两个动作，三个状态

```
pending ──task_claim──→ in_progress ──task_complete──→ completed
```

`task_list` 把整块任务板渲染成一行统计头、若干状态行和末尾的就绪名单：

```
总计: 4 | 待处理: 2 | 进行中: 1 | 已完成: 1
[x] task_a1b2c3d4: 建数据库表 [completed] [agent]
[>] task_e5f6a7b8: 写接口 [in_progress] [agent] (blockedBy: task_a1b2c3d4)
[ ] task_11223344: 加测试 [pending] (blockedBy: task_e5f6a7b8)
[ ] task_55667788: 写文档 [pending] (blockedBy: task_a1b2c3d4) (就绪)
可立即执行: task_55667788
```

### 合起来跑

用户说"写一个带认证的接口服务"：

1. 模型用 `task_create` 建四个任务：建表、写接口、加测试、写文档，拿到四个运行时 ID。
2. 用 `task_update` 连边：写接口等建表，加测试等写接口，写文档等建表。
3. `task_list` 看到只有"建表"就绪；`task_claim` 认领它，用 bash 干活，`task_complete` 完成——返回结果里立刻提示解锁了"写接口"和"写文档"。
4. 模型继续认领下一个就绪任务，循环到全部完成。

每个步骤都直接读写 `.tasks/` 下的文件。哪怕中途触发上下文压缩、哪怕进程重启，下一次 `task_list` 读到的仍是同一块任务板。

---

## 关键设计

**为什么落盘，而不是内存列表？** 三个问题同一个答案：

- **压缩删不掉**：任务板不在对话上下文里，上下文压缩只重写消息，动不了磁盘文件。摘要里只需一句"任务板在 `.tasks/`，可随时 `task_list`"。
- **重启丢不了**：新进程启动时 `TaskStore` 直接扫描目录，上次会话的进度原样回来；`task_get` 能读回完整的 `description` 和依赖细节。
- **多方可共享**：文件系统是零依赖的共享介质。另一个智能体（甚至人）读同一个目录就能看到同一块板、认领不同任务。s13 的团队协作正是建立在这张共享任务图上：多个执行者各自 `task_claim` 就绪节点，用 `owner` 区分谁在做什么；而之后 s11 的后台执行，则让同一批就绪任务真正并行跑起来。

**为什么"就绪"由依赖拓扑算出，而不是让模型自己判断？** "能不能开始"是一条可以机械验证的事实：只依赖 `blockedBy` 里每个任务的落盘状态。由拓扑算出来，意味着任何执行者在任何时刻读同一批文件都会得到同一个就绪集合，不会出现"模型觉得可以开工、其实前置没做完"的误判。认领时再校验一次，把这条约束从模型自觉变成系统的硬检查；写入时做环检测，则保证这张图始终是有向无环图（DAG），就绪集合永远不会变成空集死锁。

**为什么只存单向的 `blockedBy`，不存双向边？** 只存"我在等谁"时，数据只有一处事实来源，不会出现两边簿记不一致；"谁在等我"（下游、解锁名单）在任务数量很小的时候全表扫一遍就能精确算出。新增边时校验整次修改再保存，失败不会留下半张脏图。

**持久化不等于并发安全。** 文件能落地，却防不了两个进程同时写同一个任务文件互相覆盖。本章的认领/完成顺序读盘、校验状态再写回，能挡住大部分误操作，但真正的原子抢占与锁要留到多智能体章节再展开。

---

## 试一下

```sh
# 首次：准备依赖与配置
mvn -q dependency:copy-dependencies -DoutputDirectory=lib
cp .env.example .env        # 填入 API_KEY（默认走 DeepSeek，环境变量 DEEPSEEK_API_KEY 亦可）

bin/run.sh s10_task_system   # Windows 用 Git Bash
```

试试这些提示词：

1. `把"写一个数字猜谜游戏"拆成 3 个有依赖关系的任务并依次完成`
2. `创建 4 个任务：建数据库表、写接口（依赖建表）、加测试（依赖写接口）、写文档（依赖建表），然后列出任务板`
3. `认领并完成当前就绪的任务，列出因此被解锁的下游任务`
4. `退出后重新启动，列出任务板看看进度还在不在`

观察重点：`.tasks/` 目录下是否生成了 `task_xxxxxxxx.json` 文件；完成任务后，被阻塞的任务是否解锁；重启进程后任务板是否原样恢复。

---

## 下一步

任务图有了，但全量测试、安装依赖和部署等命令可能要跑很久。同步执行时 Agent Loop 只能停在当前工具调用上，做不了别的。

[s11: Background Tasks](../s11_background_tasks/) —— 把慢操作放到后台执行，Agent 可以继续处理其他就绪任务，后台完成后再收到通知。