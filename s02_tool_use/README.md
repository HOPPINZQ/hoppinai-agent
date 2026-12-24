# s02: Tool Use — 加一个工具, 只加一个 handler

[s01](../s01_agent_loop/) → `s02` → [s03](../s03_permission/) → s04 → … → [s17](../s17_goal_loop/)

> *"加一个工具, 只加一个 handler"* —— 循环不用动, 新工具注册进 dispatch map 就行。
>
> **Harness 层**：工具分发 —— 扩展模型能触达的边界。

---

## 问题

s01 的 Agent 只有一个 bash 工具。读文件要 `cat`，写文件要 `echo "..." > file.py`，改文件要 `sed`。

模型想的是"读这个文件"，却要拼出 `cat path/to/file`。多了一层翻译，浪费 token，还容易拼错：
文件内容里一旦出现引号或美元符号，拼出来的命令轻则写错内容，重则执行了意料之外的语句。

- **引号与转义地狱**：多行文本、嵌套引号、特殊字符，是模型用命令行读写文件时犯错最多的地方。
- **读取不可控**：输出多长、从哪开始、有没有截断全看命令怎么写，模型常读到一半就自以为看全了。
- **精确修改做不到**：靠命令行做文本替换，遇到特殊字符就崩，改错了还没有明确提示。
- **安全面失控**：每条命令都是不受约束的外壳调用，路径能指到机器任何角落。
- **找代码靠运气**：在陌生项目里定位一个符号，只能一条条猜路径去列目录，既慢又费上下文。

这些操作 bash 都能做——所以解决方案不是给 bash 打补丁，而是把高频操作从外壳里请出来，
做成参数结构清晰的专用工具，再加一张按名字查表的分发表。

## 解决方案

![Tool Dispatch](images/tool-dispatch.svg)

s01 的循环完全保留（LLM 调用、`tool_use` block 判断、消息追加）。唯一的变动在工具执行那 1 行：
硬编码的 `runBash()` 替换为 `TOOL_HANDLERS.get(c.name).apply(c.input)` 查表分发。

本章把工具从 1 个扩到 6 个：

| 工具 | 解决的问题 |
|------|-----------|
| `bash` | 跑程序、装依赖、查进程——一切非文件 IO 的系统操作 |
| `read_file` | 带着明确语义读文件，不再拼 `cat`；可选 `limit` 只读前 N 行 |
| `write_file` | 整体写入或覆盖文件，自动补建父目录 |
| `edit_file` | 精确替换文件中的一段文本，且要求旧文本唯一匹配 |
| `list_files` | 按通配模式列出文件与目录，可选递归 |
| `search_content` | 用正则在全项目范围定位代码行（ripgrep，找不到时降级 grep/findstr） |

给 Agent 加一个工具只需要做两件事：

1. **定义工具**：在 `TOOL_SPECS` 数组里加一条描述（名字、说明、JSON schema）
2. **注册处理函数**：在 `TOOL_HANDLERS` 映射里加一行 `工具名 -> 方法引用`

## 工作原理

`s02_tool_use.java` 的 `Cfg / Block / Msg / Llm` 原样内联自 s01。按五段读。

**第 1 步：一份工具定义，两种协议共用。** 每个工具是 `{name, description, inputSchema}` 三元组，
`Llm.chat()` 在发请求时才把它翻译成 Anthropic 的 `input_schema` 或 OpenAI 的 `function.parameters`：

```java
private static final String[][] TOOL_SPECS = {
    // ... bash 与 s01 相同
    {"read_file", "读取文本文件内容，返回原始文本。路径相对工作目录；可选 limit 只读前 N 行。",
     """
     {"type":"object","properties":{"path":{"type":"string","description":"文件路径，相对工作目录"},"limit":{"type":"integer","description":"最多读取的行数，省略则读全文"}},"required":["path"]}
     """},
    // write_file / edit_file / list_files 同形
    {"search_content", "用正则表达式搜索代码内容，返回 路径:行号:内容 的匹配行。优先用 ripgrep。",
     """
     {"type":"object","properties":{"pattern":{"type":"string","description":"正则表达式"},"path":{"type":"string","description":"搜索目录或文件，默认当前工作目录"},"file_type":{"type":"string","description":"按文件类型过滤，如 java、py、js（ripgrep --type）"},"case_sensitive":{"type":"boolean","description":"是否区分大小写，默认 false"}},"required":["pattern"]}
     """},
};
```

**第 2 步：分发表把"名字"变成"函数"。** 六个处理器签名统一为 `JsonNode -> String`，
所以一张 `Map` 就能装下全部工具：

```java
private static final Map<String, Function<JsonNode, String>> TOOL_HANDLERS = Map.of(
        "bash", s02_tool_use::runBash,
        "read_file", s02_tool_use::runReadFile,
        "write_file", s02_tool_use::runWriteFile,
        "edit_file", s02_tool_use::runEditFile,
        "list_files", s02_tool_use::runListFiles,
        "search_content", s02_tool_use::runSearchContent
);
```

**第 3 步：循环一行没改，只把执行那一行换成查表。** 其余部分——LLM 调用、
`tool_use` 判断、`tool_result` 回灌——与 s01 完全一致：

```java
List<Block> results = new ArrayList<>();
for (Block c : calls) {
    // 按模型返回的原始顺序逐个执行（模型可能一次要调多个工具）。
    System.out.println("[tool] " + c.name + " " + abbrev(c.input == null ? "{}" : c.input.toString(), 160));
    // s01 这里是硬编码 runBash(...)；s02 只改成按名字查表分发。
    Function<JsonNode, String> handler = TOOL_HANDLERS.get(c.name);
    String output;
    if (handler == null) {
        output = "错误：未知工具 " + c.name;
    } else {
        try {
            output = handler.apply(c.input);
        } catch (Exception e) {
            // 兜底：任何未捕获异常也必须变成可读文本回灌，绝不能让循环崩掉。
            output = error(e);
        }
    }
    System.out.println(abbrev(output, 200));
    results.add(Block.toolResult(c.id, output));
}
messages.add(Msg.userBlocks(results)); // 真实结果喂回去，循环继续
```

**第 4 步：文件工具过同一道路径沙箱。** `read_file / write_file / edit_file / list_files / search_content`
都先调用 `safePath`：相对路径以工作目录为基准，归一化后必须仍落在工作目录内，越界直接拒绝：

```java
private static Path safePath(String raw) {
    if (raw == null || raw.isBlank()) {
        throw new IllegalArgumentException("路径不能为空");
    }
    Path input = Path.of(raw);
    Path resolved = (input.isAbsolute() ? input : WORKDIR.resolve(input)).normalize();
    if (!resolved.startsWith(WORKDIR)) {
        throw new IllegalArgumentException("路径必须在工作目录内: " + raw);
    }
    return resolved;
}
```

**第 5 步：结果回灌，进入下一轮。** 工具输出统一是字符串——包括失败。
`edit_file` 在 `old_text` 找不到或出现多次时返回一句话，模型读到后就会带上更长的上下文重试；
`read_file` 对超长内容截断，`search_content` 最多回 50 行，都是为了防止一次输出撑爆上下文。

## 关键设计

**① 为什么 handler 统一返回字符串？** 模型能读的只有文本。工具结果不管成功失败，
都必须变成一段模型能理解、能据此调整下一步的文字；把失败写成"old_text 出现多次，请提供更长、
更独特的上下文片段"，比抛异常或写日志有用得多。统一的 `JsonNode -> String` 签名还让所有工具
能塞进同一张 `Map<String, Function<JsonNode, String>>`。

**② 为什么 dispatch map 是"加文件不改循环"的关键？** 循环只认"名字 → 函数"这一件事，
它不知道也不关心 `read_file` 和 `search_content` 的实现差别。增删工具 = 改 `TOOL_SPECS`
（告诉模型有什么）+ 改 `TOOL_HANDLERS`（告诉循环怎么调），循环体、停止判断、结果回灌一个字都不用动。
s03 的权限检查、s04 的 hooks、后面的技能与子智能体，全都挂在这个结构上继续长。

**③ 为什么 `edit_file` 宁可拒绝也不猜？** 它要求 `old_text` 恰好出现一次才替换：
0 次说明模型看错了文件，多次说明片段不够独特。两条路都直接返回错误，让歧义暴露在执行前，
而不是替模型赌一个"可能改错地方"的结果。`write_file` 则返回"已写入 N 字节到 path"的确认，
让模型不必再读一遍文件来验证，省掉一整轮往返。

**④ 本项目特色：`list_files` + `search_content` 两件搜索武器。** 参考工程只加了 glob，
这里补上全文搜索，让模型在陌生代码库里真正能"自己找资料"：

- `list_files` 支持 `*` / `?` 文件名通配和 `recursive` 递归，结果统一为相对路径、
  正斜杠分隔、排序输出，目录带 `/` 后缀；递归时跳过 `.git / target / node_modules` 等目录，最多 200 项。
- `search_content` 优先使用仓库自带的 `bin/ripgrep/rg-15.2.0-*` 跨平台二进制（也认环境变量
  `RG_PATH`）；找不到时在 Unix 降级到 `grep -rn -E`，在 Windows 降级到 `findstr /s /n /r`。
  降级引擎的正则语法和 `--type` 支持弱一些，但保证工具在任何机器上都能用：
  输出格式尽量保持 `路径:行号:内容`，模型不必感知引擎差异。子进程带 30 秒看门狗防挂死，
  最多返回 50 行匹配。

**⑤ 工具描述本身是提示工程的一部分。** 六个工具的描述里埋着行为引导："路径相对工作目录"、
"old_text 必须恰好出现一次"、"优先用 ripgrep"——模型选不选、怎么用某个工具，很大程度由这几句话决定。

**相对 s01 的变更**

| 组件 | 之前 (s01) | 之后 (s02) |
|------|-----------|-----------|
| 工具数量 | 1（bash） | 6（+ read / write / edit / list_files / search_content） |
| 工具执行 | 硬编码 `runBash(...)` | `TOOL_HANDLERS` 查表分发 |
| 文件路径 | 无限制 | `safePath` 校验（仅文件工具；bash 仍不受限） |
| 搜索 | 靠 bash 拼 `grep` | ripgrep 优先，grep/findstr 降级 |
| 循环 | `while (true)` + `tool_use` 判断 | 与 s01 完全一致 |

## 试一下

> **安全提示**：bash 工具仍会执行模型生成的 shell 命令（文件工具的路径限制不约束 bash）。
> 建议在临时目录或仓库副本里跑，完整的权限控制留到 s03。

```sh
# 在仓库根目录执行（Windows 用 Git Bash）
bin/run.sh s02_tool_use
```

试试这些提示词：

1. `读取 s01_agent_loop/s01_agent_loop.java 的前 20 行并总结它分几段`
2. `在当前目录创建 hello.txt 写入"你好，智能体"，再读出来验证`
3. `用 search_content 找一下 TOOL_SPECS 在哪些 .java 文件里出现`

观察重点：模型什么时候用专用文件工具、什么时候用 bash？它是否一次返回多个 tool_use，
并按原始顺序逐个执行？遇到 `edit_file` 返回"old_text 出现多次"时，它会不会补上更长的上下文重试？

## 下一步

[s03: Permission](../s03_permission/) —— 现在工具池有 6 件，但文件工具只做了路径沙箱，
bash 依然能跑 `rm -rf /`。s03 在工具执行之前加一道门：这个操作安全吗？需要用户批准吗？