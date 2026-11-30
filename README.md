# HoppinZQ Agent
使用[![zread](https://img.shields.io/badge/Ask_Zread-_.svg?style=flat&color=00b0aa&labelColor=000000&logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB3aWR0aD0iMTYiIGhlaWdodD0iMTYiIHZpZXdCb3g9IjAgMCAxNiAxNiIgZmlsbD0ibm9uZSIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIj4KPHBhdGggZD0iTTQuOTYxNTYgMS42MDAxSDIuMjQxNTZDMS44ODgxIDEuNjAwMSAxLjYwMTU2IDEuODg2NjQgMS42MDE1NiAyLjI0MDFWNC45NjAxQzEuNjAxNTYgNS4zMTM1NiAxLjg4ODEgNS42MDAxIDIuMjQxNTYgNS42MDAxSDQuOTYxNTZDNS4zMTUwMiA1LjYwMDEgNS42MDE1NiA1LjMxMzU2IDUuNjAxNTYgNC45NjAxVjIuMjQwMUM1LjYwMTU2IDEuODg2NjQgNS4zMTUwMiAxLjYwMDEgNC45NjE1NiAxLjYwMDFaIiBmaWxsPSIjZmZmIi8%2BCjxwYXRoIGQ9Ik00Ljk2MTU2IDEwLjM5OTlIMi4yNDE1NkMxLjg4ODEgMTAuMzk5OSAxLjYwMTU2IDEwLjY4NjQgMS42MDE1NiAxMS4wMzk5VjEzLjc1OTlDMS42MDE1NiAxNC4xMTM0IDEuODg4MSAxNC4zOTk5IDIuMjQxNTYgMTQuMzk5OUg0Ljk2MTU2QzUuMzE1MDIgMTQuMzk5OSA1LjYwMTU2IDE0LjExMzQgNS42MDE1NiAxMy43NTk5VjExLjAzOTlDNS42MDE1NiAxMC42ODY0IDUuMzE1MDIgMTAuMzk5OSA0Ljk2MTU2IDEwLjM5OTlaIiBmaWxsPSIjZmZmIi8%2BCjxwYXRoIGQ9Ik0xMy43NTg0IDEuNjAwMUgxMS4wMzg0QzEwLjY4NSAxLjYwMDEgMTAuMzk4NCAxLjg4NjY0IDEwLjM5ODQgMi4yNDAxVjQuOTYwMUMxMC4zOTg0IDUuMzEzNTYgMTAuNjg1IDUuNjAwMSAxMS4wMzg0IDUuNjAwMUgxMy43NTg0QzE0LjExMTkgNS42MDAxIDE0LjM5ODQgNS4zMTM1NiAxNC4zOTg0IDQuOTYwMVYyLjI0MDFDMTQuMzk4NCAxLjg4NjY0IDE0LjExMTkgMS42MDAxIDEzLjc1ODQgMS42MDAxWiIgZmlsbD0iI2ZmZiIvPgo8cGF0aCBkPSJNNCAxMkwxMiA0TDQgMTJaIiBmaWxsPSIjZmZmIi8%2BCjxwYXRoIGQ9Ik00IDEyTDEyIDQiIHN0cm9rZT0iI2ZmZiIgc3Ryb2tlLXdpZHRoPSIxLjUiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIvPgo8L3N2Zz4K&logoColor=ffffff)](https://zread.ai/HOPPINZQ/hoppinai-agent)
帮你了解项目  

【 [英文文档](README_EN.md) 】 - 【 [中文文档](README.md) 】

![Java](https://img.shields.io/badge/Java-JDK17+-blue?style=flat&logo=openjdk&logoColor=white)
![OpenAI](https://img.shields.io/badge/LLM-Claude-orange?style=flat&logo=Claude&logoColor=white)
> 从零开始，一步步构建一个功能完整的 AI Agent 框架

[演示网站点我](https://hoppinzq.com/agent/index.html)

## 项目简介

HoppinZQ Agent 是一个基于 Anthropic Claude API 构建的 AI Agent 演进式教学项目。项目通过 11 个递进式模块，从最简单的 Bash 执行器逐步演进到具备任务管理、上下文压缩、MCP 协议集成、ReAct 推理模式以及 Web 服务能力的完整 Agent 系统。

每个模块都是独立可运行的 Maven 子项目，继承自统一的父 POM，共享核心依赖。模块间通过功能递增的方式展示 Agent 架构的演进路径。

> 项目是完全参考开源项目 [learn-claude-code](https://github.com/shareAI-lab/learn-claude-code)。不过这个项目是基于Python，本项目：
> - 基于Java
> - 提供了Anthropic API的兼容
> - 额外添加了两个工具——list_file和search_content（基于ripgrep）
> - 重写了子智能体SubAgent、后台任务、Skills的逻辑
> - 添加MCP和ReAct的支持
> - 还开发一个web端的demo

## 📚 写在前面

你需要知道Anthropic风格的API调用👉 [访问在线文档](https://s.apifox.cn/apidoc/docs-site/3406967/doc-3090880)

没错，应用大模型的本质就是接口调用。不会？使用官方提供的anthropic JavaSDK。

### 为什么选择Claude风格的API？

- Claude的API风格跟OpenAI非常像，Claude系大模型同时支持FunctionCall和ToolCall
- 目前编程领域排名第一的大模型是 Claude 系列的大模型

### 关于国内替代方案

不过Claude禁止国内使用了，我们有替代的国产大模型：智谱GLM-5.0
- 其代码能力已对齐Claude系列大模型
- 智谱API提供了Anthropic API的兼容
- Deepseek也已支持Anthropic API的兼容

### 立即体验

![快来试试吧](img/BigmodelPoster.png)

> [🚀 速来拼好模，新用户免费2000万Tokens额度](https://www.bigmodel.cn/claude-code?ic=75JGQG0W9G)

## 开始吧
### 核心特性

- **递进式架构**：从单一工具调用到多工具协同，逐步引入新能力
- **统一基类**：`ZQAgent` 提供标准化的 Agent 循环（用户输入 → LLM 推理 → 工具调用 → 结果返回 → 循环）
- **工具系统**：灵活的 `ToolDefinition` + Schema 定义，支持动态工具注册
- **上下文管理**：三层压缩策略（微压缩、自动压缩、手动压缩）
- **技能系统**：两层注入的 Skill 技能加载机制
- **任务管理**：基于 DAG 的任务图，支持依赖解析
- **后台执行**：守护线程后台任务 + 通知队列注入
- **MCP 协议**：支持 STDIO / SSE / Streamable HTTP 三种传输方式
- **ReAct 模式**：Thought → Action → Observation 推理循环
- **Web 服务**：Spring Boot 集成，会话管理 + REST API

## 模块总览

25 个教学模块各自独立可运行；后续模块大体包含前面模块的能力并新增一项核心功能。
06-compact 是内核权威源（冻结内核 + 能力包两层架构，见 `docs/capability-rollout-guide.md`）。

| 模块目录 | 编号 | 核心能力 | 入口类 | 设计文档 |
|----------|------|----------|--------|----------|
| `hoppinzq-module-agent-01-baseloop` | s01 | 最小 Agent 循环 + Bash 执行器 | `Agent01` | [docs](docs/modules/agent-01-baseloop.md) |
| `hoppinzq-module-agent-02-tooluse` | s02 | 文件读写/编辑 + ripgrep 内容搜索 | `Agent02` | [docs](docs/modules/agent-02-tooluse.md) |
| `hoppinzq-module-agent-03-todo` | s03 | Todo 待办管理 | `Agent03` | [docs](docs/modules/agent-03-todo.md) |
| `hoppinzq-module-agent-04-subagent` | s04 | SubAgent 子代理委派 | `Agent04` | [docs](docs/modules/agent-04-subagent.md) |
| `hoppinzq-module-agent-05-skill` | s05 | 两层注入的技能系统 | `Agent05` | [docs](docs/modules/agent-05-skill.md) |
| `hoppinzq-module-agent-06-compact` | s06 | 三层上下文压缩（内核权威源） | `Agent06` | [docs](docs/modules/agent-06-compact.md) |
| `hoppinzq-module-agent-07-task` | s07 | DAG 任务图 | `Agent07` | [docs](docs/modules/agent-07-task.md) |
| `hoppinzq-module-agent-08-background` | s08 | 后台任务 + 通知注入 | `Agent08` | [docs](docs/modules/agent-08-background.md) |
| `hoppinzq-module-agent-09-permission` | s09 | 工具权限拦截 | `AgentPermission` | [docs](docs/modules/agent-09-permission.md) |
| `hoppinzq-module-agent-10-hooks` | s10 | 生命周期钩子 | `AgentHooks` | [docs](docs/modules/agent-10-hooks.md) |
| `hoppinzq-module-agent-11-memory` | s11 | 持久记忆 | `AgentMemory` | [docs](docs/modules/agent-11-memory.md) |
| `hoppinzq-module-agent-12-errorrecovery` | s12 | 错误恢复 | `AgentErrorRecovery` | [docs](docs/modules/agent-12-errorrecovery.md) |
| `hoppinzq-module-agent-13-mcp` | s13 | MCP 协议（STDIO/SSE/Streamable HTTP） | `Agent13` | [docs](docs/modules/agent-13-mcp.md) |
| `hoppinzq-module-agent-14-react` | s14 | ReAct 推理循环 | `Agent14` | [docs](docs/modules/agent-14-react.md) |
| `hoppinzq-module-agent-15-sysprompt` | s15 | 系统提示词工程 | `AgentSysPrompt` | [docs](docs/modules/agent-15-sysprompt.md) |
| `hoppinzq-module-agent-16-cron` | s16 | 定时任务 | `AgentCron` | [docs](docs/modules/agent-16-cron.md) |
| `hoppinzq-module-agent-17-teams` | s17 | 智能体团队 | `AgentTeams` | [docs](docs/modules/agent-17-teams.md) |
| `hoppinzq-module-agent-18-protocols` | s18 | 团队协作协议 | `AgentProtocols` | [docs](docs/modules/agent-18-protocols.md) |
| `hoppinzq-module-agent-19-autonomous` | s19 | 自主运行 | `AgentAutonomous` | [docs](docs/modules/agent-19-autonomous.md) |
| `hoppinzq-module-agent-20-worktree` | s20 | 工作区隔离（Git worktree） | `AgentWorktree` | [docs](docs/modules/agent-20-worktree.md) |
| `hoppinzq-module-agent-21-comprehensive` | s21 | 综合集成（全能力单体） | `AgentComprehensive` | [docs](docs/modules/agent-21-comprehensive.md) |
| `hoppinzq-module-agent-22-multimodal` | s22 | 多模态 | `Agent22` | [docs](docs/modules/agent-22-multimodal.md) |
| `hoppinzq-module-agent-23-sandbox` | s23 | 沙箱 | `Agent23` | [docs](docs/modules/agent-23-sandbox.md) |
| `hoppinzq-module-agent-24-harness` | s24 | 执行骨架（Harness） | `AgentHarness` | [docs](docs/modules/agent-24-harness.md) |
| `hoppinzq-module-agent-25-goaloop` | s25 | 目标循环（Goal Loop，独立 judge 门控） | `Agent25` | [docs](docs/modules/agent-25-goaloop.md) |
| `hoppinzq-module-agent-web` | web | Spring Boot + SSE Web 服务 | `WebZQAgent` | [README](hoppinzq-module-agent-web/README.md) |
| `hoppinzq-module-agent-cli` | cli | 终端可视化 Agent | `AgentCLI` | [README](hoppinzq-module-agent-cli/README.md) |

## 系统架构

```
┌─────────────────────────────────────────────────────────┐
│                     HoppinZQ Agent                      │
├─────────────────────────────────────────────────────────┤
│                                                          │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐              │
│  │ agent-01 │  │ agent-02 │  │ agent-03 │   核心演进    │
│  │  ~06     │→ │  ~06     │→ │  ~08     │   主线       │
│  │ Bash基础 │  │ 文件操作  │  │ 全功能   │              │
│  └──────────┘  └──────────┘  └──────────┘              │
│                                    │                     │
│                    ┌───────────────┼───────────────┐     │
│                    ▼               ▼               ▼     │
│              ┌──────────┐  ┌──────────┐  ┌──────────┐   │
│              │  s13     │  │  s14     │  │  web     │   │
│              │ MCP协议  │  │ ReAct    │  │ Web服务  │   │
│              │ STDIO    │  │ 推理模式  │  │ Spring   │   │
│              │ SSE      │  │          │  │ MyBatis  │   │
│              │ HTTP     │  │          │  │ REST API │   │
│              └──────────┘  └──────────┘  └──────────┘   │
│                                                          │
├─────────────────────────────────────────────────────────┤
│                    共享基础设施                           │
│  ┌─────────────┐ ┌──────────────┐ ┌────────────────┐   │
│  │  ZQAgent    │ │ ToolSystem   │ │ ContextManager │   │
│  │  Agent循环  │ │ 工具定义执行  │ │ 上下文压缩     │   │
│  └─────────────┘ └──────────────┘ └────────────────┘   │
│  ┌─────────────┐ ┌──────────────┐ ┌────────────────┐   │
│  │ SkillLoader │ │ TaskManager  │ │ BackgroundMgr  │   │
│  │ 技能加载    │ │ 任务DAG      │ │ 后台任务       │   │
│  └─────────────┘ └──────────────┘ └────────────────┘   │
├─────────────────────────────────────────────────────────┤
│                    技术栈                                │
│  Java 17 │ Anthropic SDK 2.17 │ Jackson │ OkHttp │ SLF4J│
│  (Web)   │ Spring Boot 3.4 │ MyBatis-Plus │ MySQL     │
└─────────────────────────────────────────────────────────┘
```

## 快速开始

### 环境要求

- **JDK**: 17+
- **Maven**: 3.8+
- **AIConstants**: 设置常量 
     ```text
    //anthropic 地址 或者代理地址 必填
    public static final String BASE_URL = "https://api.deepseek.com/anthropic";
    //API KEY 必填
    public static final String API_KEY = "sk-xxxxxxxxx";
    //模型名称 必填
    public static final String MODEL = "deepseek-v4-flash";
    ```

### 编译

```bash
# 编译全部模块
mvn clean compile

# 编译单个模块
mvn clean compile -pl hoppinzq-module-agent-01
```

### 运行
 
```bash
# 运行指定模块（以 agent-01 为例）
mvn exec:java -pl hoppinzq-module-agent-01 -Dexec.mainClass="com.hoppinzq.agent.Agent01"

# 运行 Web 模块
mvn spring-boot:run -pl hoppinzq-module-agent-web
```

### API Key 配置

所有模块通过 `AIConstants.java` 配置 API Key：

```text
// anthropic 地址 或者代理地址 必填
public static final String BASE_URL = "https://api.deepseek.com/anthropic";
// API KEY 必填
public static final String API_KEY = "sk-xxxxxxxxx";
// 模型名称 必填
public static final String MODEL = "deepseek-v4-flash";
```

## 项目结构

```
hoppinzq-agent/
├── pom.xml                              # 父 POM（统一依赖管理）
├── bin/                                 # 门禁脚本（kernel/capability 同步、裸 ESC 检查）+ ripgrep
├── docs/                                # 设计文档（docs/modules/ 下每个模块一篇）
├── hoppinzq-module-agent-01-baseloop/   # s01 - Bash 执行器
│   ├── src/main/java/.../agent/
│   │   ├── Agent01.java                 # 入口
│   │   ├── base/ZQAgent.java            # Agent 基类
│   │   ├── tool/Tools.java              # 工具定义
│   │   └── constant/AIConstants.java    # 常量配置
│   └── ...
├── hoppinzq-module-agent-02-tooluse/    # s02 - 文件操作
│   └── ...（新增 EditFile, ReadFile, WriteFile, ContentSearch）
├── hoppinzq-module-agent-03-todo/       # s03 - Todo 管理
│   └── ...（新增 TodoManager, TodoInput, TodoItem）
├── hoppinzq-module-agent-04-subagent/   # s04 - SubAgent
│   └── ...（新增 SubAgent, SubAgentInput）
├── hoppinzq-module-agent-05-skill/      # s05 - Skill 技能系统
│   └── ...（新增 SkillLoader, LoadSkillInput）
├── hoppinzq-module-agent-06-compact/    # s06 - 上下文压缩（内核权威源）
│   └── ...（新增 CompactCapability；client/session/base 为冻结内核）
├── hoppinzq-module-agent-07-task/       # s07 - 任务管理 DAG
│   └── ...（新增 TaskManager, TaskCreateInput 等）
├── hoppinzq-module-agent-08-background/ # s08 - 后台任务
│   └── ...（新增 BackgroundManager, BackgroundRunInput 等）
├── hoppinzq-module-agent-09-permission/ # s09 - 权限拦截
├── hoppinzq-module-agent-10-hooks/      # s10 - 生命周期钩子
├── hoppinzq-module-agent-11-memory/     # s11 - 持久记忆
├── hoppinzq-module-agent-12-errorrecovery/ # s12 - 错误恢复
├── hoppinzq-module-agent-13-mcp/        # s13 - MCP 协议
│   └── ...（新增 MCPAgent, McpLoader, McpSetting）
├── hoppinzq-module-agent-14-react/      # s14 - ReAct 推理
│   └── ...（新增 ReActInput）
├── hoppinzq-module-agent-15-sysprompt/  # s15 - 系统提示词工程
├── hoppinzq-module-agent-16-cron/       # s16 - 定时任务
├── hoppinzq-module-agent-17-teams/      # s17 - 智能体团队
├── hoppinzq-module-agent-18-protocols/  # s18 - 团队协作协议
├── hoppinzq-module-agent-19-autonomous/ # s19 - 自主运行
├── hoppinzq-module-agent-20-worktree/   # s20 - 工作区隔离
├── hoppinzq-module-agent-21-comprehensive/ # s21 - 综合集成（全能力单体）
├── hoppinzq-module-agent-22-multimodal/ # s22 - 多模态
├── hoppinzq-module-agent-23-sandbox/    # s23 - 沙箱
├── hoppinzq-module-agent-24-harness/    # s24 - 执行骨架（Harness）
├── hoppinzq-module-agent-25-goaloop/    # s25 - 目标循环
├── hoppinzq-module-agent-cli/           # CLI 可视化 Agent（web 内核去 Spring）
├── hoppinzq-module-agent-openclaw/      # web 风格变体
├── hoppinzq-module-agent-demo/          # 实验性 demo
└── hoppinzq-module-agent-web/           # Web 服务集成
    └── ...（新增 WebZQAgent, Controller, Service, Mapper, Entity）
```

## 技术栈

| 类别 | 技术 | 版本 |
|------|------|------|
| 语言 | Java | 17 |
| AI SDK | Anthropic Java（anthropic-java） | 2.30.0 |
| AI SDK | OpenAI Java（openai-java） | 4.69.2 |
| MCP SDK | io.modelcontextprotocol:mcp | 0.12.1 |
| 序列化 | Jackson | 2.15.2 |
| HTTP | OkHttp | 4.12.0 |
| token 计数 | jtokkit | 1.1.0 |
| 日志 | SLF4J | 2.0.17 |
| 代码简化 | Lombok | 1.18.30 |
| 测试 | JUnit 5 | 5.10.2 |
| Web 框架 | Spring Boot | 3.4.0 |
| ORM | MyBatis-Plus | 3.5.5 |
| 数据库 | MySQL | 8.0.33 |

## 模块演进路线

### 主线（s01 → s08）

每个后续模块继承前一个模块的全部能力，并新增一项核心功能：

```
s01  Bash 执行器
 └── s02  + 文件读写、编辑、搜索（5 个新工具）
      └── s03  + Todo 待办列表（TodoManager + 1 个新工具）
           └── s04  + SubAgent 子 Agent 上下文隔离（1 个新工具）
                └── s05  + Skill 技能两层注入（SkillLoader + 1 个新工具）
                     └── s06  + 三层上下文压缩（ContextCompactor + 1 个新工具）
                          └── s07  + DAG 任务管理（TaskManager + 4 个新工具）
                               └── s08  + 后台任务 + 通知注入（BackgroundManager + 2 个新工具）
```

### 分支（s13、s14、web）

- **s13 (MCP)**：独立分支，基于 s02 的工具集，引入 MCP 协议实现外部工具动态发现与调用
- **s14 (ReAct)**：独立分支，基于 s02 的工具集，实现 Thought → Action → Observation 推理模式
- **web**：集大成模块，基于 s08 全部能力 + s14 ReAct + Spring Boot Web 服务 + MyBatis-Plus 持久化

### 进阶（s09 → s25）

在 s08 全能力基座上按教学主题逐层加深：工程化（s09 权限 / s10 钩子 / s11 记忆 / s12 错误恢复）、
协议与推理（s13 MCP / s14 ReAct / s15 系统提示词）、多智能体与运行形态（s16 定时 / s17 团队 /
s18 协作协议 / s19 自主运行 / s20 工作区隔离）、产品化收束（s21 综合集成 / s22 多模态 / s23 沙箱 /
s24 Harness / s25 目标循环）。各模块详见上表设计文档。

## 设计理念

### Agent 核心循环

所有模块共享同一核心循环模式：

```
用户输入 → 构建 System Prompt（含工具描述）→ LLM 推理
    ↓
LLM 返回文本 → 输出给用户
LLM 返回工具调用 → 执行工具 → 结果追加到上下文 → 再次调用 LLM（循环）
    ↓
达到最大轮次 或 用户终止 → 结束
```

### 两层技能注入

- **第一层（系统提示词）**：仅注入技能名称，约 100 tokens/技能，让 LLM 知道有哪些技能可用
- **第二层（工具结果）**：当 LLM 调用 `load_skill` 工具时，返回完整技能内容，约 2000 tokens/技能

### 三层上下文压缩

- **微压缩**：每次工具调用后自动移除中间过程细节
- **自动压缩**：上下文接近窗口限制时自动触发摘要压缩
- **手动压缩**：LLM 主动调用 `compact` 工具手动触发压缩

### DAG 任务管理

```
  parse ──→ transform ──→ test
               │
               ▼
              emit ──────→ validate
```

任务节点支持依赖关系（blockedBy / blocks），状态流转：`pending → in_progress → completed`

## 许可证

[MIT License](LICENSE)

## 作者

[hoppinzq](https://github.com/hoppinzq)
