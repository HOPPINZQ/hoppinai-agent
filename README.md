# HoppinZQ Agent —— Java 版 AI Agent Harness 工程课

![Java](https://img.shields.io/badge/Java-JDK17+-blue?style=flat&logo=openjdk&logoColor=white)
![协议](https://img.shields.io/badge/Wire-Anthropic_%2B_OpenAI-orange?style=flat)

> 从零开始，17 章，一步步把一个裸工具循环搭成产品级 Agent harness。
> **循环属于 Agent，机制属于 Harness。**

本项目是 [learn-claude-code](https://github.com/shareAI-lab/learn-claude-code)（Python，shareAI-lab）的 **Java 同构实现**：目录结构、章节顺序、教学脉络与它一致，在此之上——

- 全部代码用 **Java 17** 重写，**不用任何 SDK**：JDK `HttpClient` + Jackson 直接构造报文，"调用大模型 = 一次普通 HTTP JSON 请求"这件事对读者完全可见
- **双协议**：每章内联的 `Llm` 同时会说 Anthropic（`/v1/messages`）与 OpenAI 兼容（`/chat/completions`）两种线格式，DeepSeek / GLM / 任意兼容端点开箱即用
- 保留本项目特色工具：`list_files`、`search_content`（仓库自带 ripgrep，见 `bin/ripgrep/`）

## 这门课教什么

Claude Code 这类编程智能体的能力，大部分不来自模型本身，而来自模型外面那一圈**宿主工程（harness）**：

- **给模型工具**。命令行、读写文件、搜索——有了这些，模型才触碰得到真实世界（s01、s02）。
- **给行动划边界**。先判断能不能做、要不要问用户，再谈自由（s03、s04）。
- **给任务搭脚手架**。计划（s05）、分解（s06）、领域专长按需加载（s07）。
- **管理上下文**。压缩（s08）、记忆（s09）、任务持久化（s10）、后台与定时（s11、s12）。
- **组织多智能体**。队友协作（s13）、外部能力（s14）、集成一个循环（s15）、编排成脚本（s16）、由目标收口（s17）。

每章一个**自包含**的 `.java` 文件：打开即可从头读到尾，单独即可运行。章与章之间刻意重复骨架代码——对教学来说，重复是代价最小的一种清晰。

## 课程目录

| 章节 | 一句话 |
|------|--------|
| [s01: Agent Loop](s01_agent_loop/) | *One loop & Bash is all you need* —— 一个工具 + 一个循环 = 一个 Agent |
| [s02: Tool Use](s02_tool_use/) | 加一个工具，只是往分发表里加一个 handler，循环不动 |
| [s03: Permission](s03_permission/) | 先划边界，再给自由：能不问就不问，该拦就拦 |
| [s04: Hooks](s04_hooks/) | 挂在循环上，不写进循环里：留出插口而不是改本体 |
| [s05: TodoWrite](s05_todo_write/) | 没有计划的 agent 走哪算哪：先列步骤再动手 |
| [s06: Subagent](s06_subagent/) | 给子任务一份全新的 `messages[]`，只把最终结论带回父对话 |
| [s07: Skill Loading](s07_skill_loading/) | 用到时再加载：技能先给目录，展开靠调用 |
| [s08: Context Compact](s08_context_compact/) | 上下文总会满：先整理工具结果，再摘要历史 |
| [s09: Memory](s09_memory/) | 记住该记的，忘掉该忘的：筛选 / 提取 / 整理 |
| [s10: Task System](s10_task_system/) | 大目标拆成小任务，排好序，写进文件持久化 |
| [s11: Background Tasks](s11_background_tasks/) | 慢操作丢后台，agent 继续思考，完成后注入通知 |
| [s12: Cron Scheduler](s12_cron_scheduler/) | 定时触发，不需要人推 |
| [s13: Agent Teams](s13_agent_teams/) | 一个 agent 顾不过来：队友分工、协议、自主认领、worktree 隔离 |
| [s14: MCP Plugin](s14_mcp_plugin/) | 能力不够？把外部工具接进同一个工具池 |
| [s15: Integrated Harness](s15_integrated_harness/) | 多种机制，一个循环：把 s01–s14 组装成完整宿主 |
| [s16: Workflow Runtime](s16_workflow_runtime/) | 编排形状固定时就写进代码：journal 续跑的多 agent 脚本 |
| [s17: Goal Loop](s17_goal_loop/) | 目标决定循环什么时候真正结束：独立判断器审查每一次"我做完了" |

新读者从 `s01_agent_loop/` 顺序读到 `s17_goal_loop/`。

## 快速开始

```sh
# 1. 准备依赖 jar（只需一次；JDK 17+，Maven 仅用来拉依赖）
mvn -q dependency:copy-dependencies -DoutputDirectory=lib

# 2. 配置（环境变量或 .env，见 .env.example）
cp .env.example .env          # 填入 API_KEY；默认 DeepSeek 双端点
export DEEPSEEK_API_KEY=sk-…  # 或者直接给环境变量

# 3. 跑某一章
bin/run.sh s01_agent_loop
bin/run.sh s08_context_compact
```

全课程编译回归：`mvn -q compile`（根 pom 只编译 `s??_*/s??_*.java`）。

> **安全提示**：这些代码会执行模型生成的 shell 命令。建议在临时目录中运行，
> 或先读 s03 的权限机制再放心使用。

## 仓库结构

```
hoppinzq-agent/
├── s01_agent_loop/ … s17_goal_loop/   # 17 章：每章 = sNN_x.java + README.md + images/
├── skills/                            # s07 读取的技能目录（agent-builder / code-review / mcp-builder / pdf）
├── bin/run.sh                         # 单章启动脚本
├── bin/ripgrep/                       # search_content 工具自带的 rg
├── web/                               # 配套的 Next.js 教学站点（独立应用）
├── docs/modules/                      # 重构前的旧模块设计稿（存档，逐步并入各章 README）
├── pom.xml                            # 单模块：jackson-databind + 全章编译门
└── .env.example
```

## 与上游的关系

机制叙述、章节编排、图示思路来自 learn-claude-code；代码为 Java 从零重写，且每章都是
双协议。上游的更新若想移植，以各章 README 的"关键设计"为对照点。

## License

见 LICENSE。
