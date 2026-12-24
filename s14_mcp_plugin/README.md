# s14: MCP Plugin — 能力不够? 插上 MCP

[s13](../s13_agent_teams/) → `s14` → [s15](../s15_integrated_harness/)

> *"能力不够? 插上 MCP"* —— 外部 server 提供工具清单与调用入口，Harness 负责发现、改名、合池与转发。
>
> **Harness 层**：外部能力 —— 用一套开放协议，把别人的工具接进同一个工具池。

---

## 问题

前面章节的工具都写在代码里：`bash`、`read_file`、`write_file`、`edit_file`、`list_files`。
想让智能体查文档、查数据库、调部署平台，就得每接一个系统都重写一遍工具定义、
参数 schema 和调用代码，然后重新编译。能力边界在发布那一刻就锁死了。

`s07` 的技能（Skill）扩展的是**知识**——一段说明文字，不是可执行的能力。
真正缺的是一个标准：让任何人在任何机器上用任何语言写一个"能力供应方"，
智能体不改一行代码就能把它挂上去。

MCP（Model Context Protocol）就是这套标准。它对 harness 只约定了三件事：

1. **握手**：互相报协议版本与能力（`initialize` → `notifications/initialized`）。
2. **发现**：客户端问"你有哪些工具"（`tools/list`）。
3. **调用**：客户端说"执行某个工具，参数是这些"（`tools/call`）。

剩下的问题交给 harness：怎么连、怎么给工具改名、怎么合并进同一个工具池、怎么转发结果。

---

## 解决方案

![](images/mcp-architecture.svg)

本章在 s01 的循环、s02 的工具分发表之上加了三个部分，全部内联在
[s14_mcp_plugin.java](s14_mcp_plugin.java) 里：

- **`McpStdioClient`**：最小 MCP 客户端。按配置拉起 server 子进程，用 JSON-RPC 2.0
  在 stdin/stdout 上完成握手、`tools/list`、`tools/call`。
- **`assembleToolPool`**：把 5 个内置工具和已连接 server 的工具组装成统一的
  `ToolPool`——一份发给模型的 `List<ToolDef>`，一张本地按名字查表的 handler map。
- **内置 demo server**：同一个文件的 `--demo-server` 模式就是一个几十行的真 MCP server，
  暴露 `get_time` 与 `echo` 两个工具。默认运行自动拉起它，开箱即可自连自测。

工具池组装前后：

| 来源 | 模型看到的工具名 | 执行时发生什么 |
|------|----------------|---------------|
| 内置 | `bash` / `read_file` / `write_file` / `edit_file` / `list_files` | 直接调本地 handler |
| MCP server `demo` | `mcp__demo__get_time` / `mcp__demo__echo` | 转发成 `tools/call`，经子进程 stdin 送入 |

模型只看到一张 7 个工具的表，不知道也不关心哪两个来自另一个进程。

**依赖只有 Jackson + JDK**：本章刻意不引 MCP SDK。MCP 的 stdio 传输本质是
"子进程管道 + 按行分隔的 JSON-RPC 2.0"，用 JDK 的 `ProcessBuilder` / `BufferedReader`
手写一遍，协议反而看得最清楚。

配置发现沿用主流桌面 AI 助手的 `.mcp.json` 格式（简化版）：仓库根有 `.mcp.json`
就按它挂载（只支持 `command`/`args`/`env` 的 stdio 条目，`url` 远程条目会被跳过并提示）；
没有就退回内置 demo server。

---

## 工作原理

`s14_mcp_plugin.java` 的 `Cfg / Block / Msg / Llm` 原样内联自 s01，内置工具与
s02 同形。按五段读。

### 1. 握手：三条线讲完 MCP 生命周期

`McpStdioClient.connect()` 拉起子进程后，先发 `initialize` 协商版本与能力，
再发一条不需要回复的 `notifications/initialized`：

```java
        /** 第 1 步：initialize 协商协议版本与能力；随后发一条 initialized 通知（不等回复）。 */
        private void handshake() throws IOException {
            ObjectNode params = OM.createObjectNode();
            params.put("protocolVersion", "2024-11-05");
            params.set("capabilities", OM.createObjectNode());
            ObjectNode clientInfo = params.putObject("clientInfo");
            clientInfo.put("name", "hoppinzq-agent-s14").put("version", "1.0");
            JsonNode result = request("initialize", params);
            this.protocolVersion = result.path("protocolVersion").asText("2024-11-05");
            JsonNode info = result.path("serverInfo");
            this.serverInfo = info.path("name").asText(name) + " " + info.path("version").asText("");
            notify("notifications/initialized");
        }
```

两条约定撑起整个 stdio 传输：**每条消息是一行 UTF-8 JSON**（JSON-RPC 2.0，以换行分隔），
**stdout 被协议独占**（server 的日志只能写 stderr）。`request()` 发完请求就按 `id` 配对回复，
没有 `id` 的通知直接跳过：

```java
            ObjectNode req = OM.createObjectNode();
            req.put("jsonrpc", "2.0").put("id", id).put("method", method);
            if (params != null) req.set("params", params);
            send(req);
```

```java
        private void send(JsonNode msg) throws IOException {
            stdin.write(msg.toString());
            stdin.write('\n');
            stdin.flush();
        }
```

### 2. `tools/list` 发现，再合进同一个工具池

握手后立即问一次"你有哪些工具"：

```java
        /** 第 2 步：tools/list 拿回工具定义数组（name / description / inputSchema）。 */
        private List<JsonNode> listTools() throws IOException {
            JsonNode result = request("tools/list", OM.createObjectNode());
            List<JsonNode> out = new ArrayList<>();
            for (JsonNode t : result.path("tools")) out.add(t);
            return out;
        }
```

`assembleToolPool()` 把每个外部工具"翻译"成和内置工具一样的 `ToolDef`：
名字加上 `mcp__{server}__{tool}` 前缀，清洗非法字符，检查 64 字符上限与重名；
schema 整体保留，只补 `type` / `properties` 兜底。handler 是一个闭包，
把当前 client 和 server 原始工具名封在里面——模型侧用清洗后的名字分发，
执行时用原名回查 server，不需要维护改名对照表：

```java
                String rawName = def.path("name").asText("");
                String prefixed = "mcp__" + safeServer + "__" + normalizeToolName(rawName);
                String origin = "MCP 工具 " + serverName + "/" + rawName;
                if (rawName.isBlank()) {
                    System.out.println("[mcp] 跳过无名字的工具（来自 " + serverName + "）");
                    continue;
                }
                if (prefixed.length() > 64) {
                    System.out.println("[mcp] 跳过过长的工具名（超过 64 字符）: " + prefixed);
                    continue;
                }
                if (origins.containsKey(prefixed)) {
                    System.out.println("[mcp] 跳过名称冲突的工具: " + prefixed
                            + " 同时来自 " + origins.get(prefixed) + " 与 " + origin);
                    continue;
                }
```

```java
                String description = def.path("description").asText(rawName);
                specs.add(new ToolDef(prefixed, description, schema));
                // 闭包绑定当前 client 与原始工具名，循环变量变化不会串台
                final McpStdioClient boundClient = client;
                final String boundRawName = rawName;
                handlers.put(prefixed, args -> boundClient.callTool(boundRawName, args));
                origins.put(prefixed, origin);
```

### 3. `tools/call` 转发：结果与错误都回到同一条路

模型点名调用 `mcp__demo__get_time` 时，循环在 `pool.handlers` 里查到的只是一个普通
`Function<JsonNode, String>`。它把参数原样塞进 `tools/call` 的 `params.arguments` 发给 server，
再把返回的 `content` 数组拼成文本；server 出错或管道断了，也变成一句可读文本，
作为 `tool_result` 回灌给模型——模型可以改参数重试，而不是整个回合崩掉：

```java
        String callTool(String rawToolName, JsonNode arguments) {
            try {
                ObjectNode params = OM.createObjectNode();
                params.put("name", rawToolName);
                params.set("arguments", arguments != null && arguments.isObject()
                        ? arguments : OM.createObjectNode());
                JsonNode result = request("tools/call", params);
                // 结果可能是多个 content 块：全部保留、用换行拼接（只取最后一块会静默丢数据）。
                StringBuilder sb = new StringBuilder();
                for (JsonNode c : result.path("content")) {
                    if (sb.length() > 0) sb.append('\n');
                    if ("text".equals(c.path("type").asText())) {
                        sb.append(c.path("text").asText(""));
                    } else {
                        sb.append(c.toString());
                    }
                }
                String text = sb.length() > 0 ? sb.toString() : result.toString();
                if (result.path("isError").asBoolean(false)) return "MCP 错误：" + text;
                return abbrev(text, MAX_RESULT_CHARS);
            } catch (Exception e) {
                return "MCP 调用失败: " + e.getMessage();
            }
        }
```

### 4. 内置 demo server：同一个文件的 `--demo-server` 模式

`main` 一进来先看命令行参数：带 `--demo-server` 就不加载 `.env`、不打印任何 stdout 横幅，
直接进 JSON-RPC 循环。它读一行、分发、回一行，就是一个真正的 stdio MCP server：

```java
            ObjectNode resp = om.createObjectNode();
            resp.put("jsonrpc", "2.0");
            resp.set("id", req.get("id"));
            try {
                resp.set("result", demoDispatch(om, req.path("method").asText(""), req.path("params")));
            } catch (RpcError e) {
                resp.putObject("error").put("code", e.code).put("message", e.getMessage());
            } catch (Exception e) {
                resp.putObject("error").put("code", -32603).put("message", "Internal error: " + e.getMessage());
            }
            out.println(resp);
```

三个标准方法由 `demoDispatch` 分发；`tools/call` 里只有两个静态工具：

```java
            case "tools/call": {
                String tool = params.path("name").asText("");
                JsonNode args = params.path("arguments");
                switch (tool) {
                    case "get_time": {
                        String now = LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss"));
                        return demoTextResult(om, now, false);
                    }
                    case "echo": {
                        if (!args.has("text")) throw new RpcError(-32602, "echo 缺少必填参数 text");
                        return demoTextResult(om, args.path("text").asText(""), false);
                    }
                    default:
                        throw new RpcError(-32602, "未知工具: " + tool);
                }
            }
```

### 5. 循环本体一行没改

`agentLoop` 与 s01/s02 同构，区别只在工具表和分发表都来自组装好的 `ToolPool`：

```java
    static void agentLoop(Llm llm, List<Msg> messages, ToolPool pool) {
        while (true) {
            JsonNode resp = llm.chat(messages, pool.specs);
```

```java
                // 内置工具和 MCP 工具在这里完全同构：按名字查同一张分发表。
                Function<JsonNode, String> handler = pool.handlers.get(c.name);
```

`s14` REPL 还留了一个 `/mcp` 诊断命令：打印每个 server 的 `serverInfo`、协议版本、
发现到的原始工具名和实际挂载进工具池的名字。

---

## 关键设计

**为什么用 stdio 讲协议本质。** MCP 把"消息语义"和"传输方式"解耦：同一套 JSON-RPC
消息，既能走本地子进程管道（stdio），也能走 SSE（下行长连接 + 上行 POST）或
Streamable HTTP（单端点 + 会话标识）。三种传输只差"消息怎么送"，握手、发现、调用一字不差。
stdio 把两条管道直接摊在眼前——拉起进程、写一行 JSON、读一行 JSON——没有任何网络层遮蔽，
所以它最适合当教材。代价是纪律严格：stdout 只能走协议，server 往 stdout 打一行日志
都会污染消息流（本章 demo server 的横幅刻意写 `System.err`）；进程退出前也必须显式关闭
stdin / 销毁子进程，否则会留下孤儿进程。

**为什么不用 SDK。** SDK 把握手、重试、分页、三种传输都封装好了，用起来当然省事，
但读者看到的只剩 `client.listTools()`。本章的客户端只有百来行，把 `initialize`、
`notifications/initialized`、`tools/list`、`tools/call` 和按 `id` 配对全部摊开，
之后再换任何 SDK 或远程传输，都知道底下发生了什么。真实场景里还要处理分页
（`nextCursor`）、服务端主动通知（`notifications/tools/list_changed`）和重连，骨架不变。

**外部工具与内置工具进同一个 dispatch 的代价。**

- **命名冲突**：不同 server 都可能提供 `search` / `status`，工具名里还可能有 `.`、`/`、`:`
  这类字符，而 OpenAI 系端点的函数名只接受 `[a-zA-Z0-9_-]` 且不超 64 字符。
  解法是统一加前缀 `mcp__{server}__{tool}` 并清洗字符；规范化后仍冲突或超长的工具
  直接跳过并打印原因，绝不静默覆盖——静默映射比报错更危险。
- **权限与信任**：一旦进了同一张分发表，模型就能像调 `bash` 一样调外部工具。
  但外部工具的行为不受你控制：server 自己写的 `description`、`readOnlyHint`、
  `destructiveHint` 只是它的一面之词，不能当授权依据。授权策略必须由宿主侧决定：
  哪些工具自动放行、哪些要问用户、哪些直接拒绝——这正是
  [s03: Permission](../s03_permission/) 权限闸门要解决的问题；本章为了聚焦协议，
  没把权限层带进来，真实宿主应当把 s03 的闸门套在所有工具（含 `mcp__*`）之前。
- **Schema 保真**：server 返回的 `inputSchema` 整体保留（`$defs`、`additionalProperties`
  等字段都不丢），只补 `type` / `properties` 兜底。精简字段看起来干净，但严格的
  OpenAI 兼容端点会直接拒绝请求。
- **故障隔离**：单个 server 启动失败、握手超时或返回非 JSON，都只跳过它自己并打印原因，
  其余 server 和内置工具照常工作；调用期的错误则变成 `tool_result` 文本回灌模型。
  多段 `content` 全部拼接而非后段覆盖前段，避免静默丢数据。

---

## 试一下

在仓库根目录运行（需要 `lib/*` 下的 Jackson 三个 jar 与环境变量里的 API key）：

```sh
cd hoppinai-agent

# 一键冒烟：内置 demo server 自动挂载，模型应调用 mcp__demo__get_time / mcp__demo__echo
echo "现在几点了？请用 MCP 的 get_time 工具查时间，再用 echo 回显 hello。" \
  | java -Dfile.encoding=UTF-8 -cp "lib/*" s14_mcp_plugin/s14_mcp_plugin.java

# 交互式
java -Dfile.encoding=UTF-8 -cp "lib/*" s14_mcp_plugin/s14_mcp_plugin.java
```

一次典型输出：

```text
[mcp] 未找到 .mcp.json，使用内置 demo MCP server
[demo-mcp] stdio server 已就绪（工具：get_time、echo）
[mcp] 已连接 demo（demo-mcp 0.1.0，协议 2024-11-05），发现 2 个工具: [get_time, echo]
[mcp] 工具池就绪：内置 5 个 + MCP 2 个
...
s14 >> [tool] mcp__demo__get_time {}
2026-12-21 23:51:54
[tool] mcp__demo__echo {"text":"hello"}
hello
...
```

交互模式里可以试：

```text
现在几点了？把时间写进当前目录的 time.txt，再读出来确认。
```

这会先走外部工具 `mcp__demo__get_time`，再走内置 `write_file` / `read_file`——两类工具在
同一个回合里无缝衔接。输入 `/mcp` 可以查看当前连接状态与已挂载工具。

不想经过模型、直接看 demo server 的 JSON-RPC 报文：

```sh
printf '{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n' \
  | java -Dfile.encoding=UTF-8 -cp "lib/*" s14_mcp_plugin/s14_mcp_plugin.java --demo-server
```

想用 `.mcp.json` 挂自己的 stdio server，在仓库根建一个：

```json
{
  "mcpServers": {
    "my-demo": {
      "command": "java",
      "args": ["-Dfile.encoding=UTF-8", "-cp", "lib/*",
               "s14_mcp_plugin/s14_mcp_plugin.java", "--demo-server"]
    }
  }
}
```

存在 `.mcp.json` 且有可用 stdio 条目时，内置 demo server 就不再自动挂载；
带 `url` 的远程条目（SSE / Streamable HTTP）本章不支持，会被跳过并打印提示。

---

## 下一步

MCP 目前还只是挂在工具池上的一条独立分支。s15 Integrated Harness 会把基础工具、Hooks、
Skills、Context、Memory、Task、Background、Cron、Teams 和 MCP 放进同一个运行时——
外部工具与内置工具真正共享同一套权限、钩子与生命周期。继续读
[s15: Integrated Harness](../s15_integrated_harness/)。