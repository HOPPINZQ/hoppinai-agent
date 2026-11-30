# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A progressive tutorial project (递进式教学) that builds a full AI Agent framework in Java, from a bare tool loop (module 01) to a product-grade harness (module 24/25). Inspired by [learn-claude-code](https://github.com/shareAI-lab/learn-claude-code) (Python); this version is Java, dual-protocol (OpenAI + Anthropic compatible), and adds MCP/ReAct support.

## Commands

```bash
# Compile everything / one module (module dir names are the -pl targets)
mvn clean compile
mvn clean compile -pl hoppinzq-module-agent-06-compact

# Run a teaching module (entry classes are Agent01..Agent25)
mvn exec:java -pl hoppinzq-module-agent-06-compact -Dexec.mainClass="com.hoppinzq.agent.Agent06"

# Web module (Spring Boot, port 8099)
mvn spring-boot:run -pl hoppinzq-module-agent-web

# CLI visual agent (run from inside hoppinzq-module-agent-cli/)
mvn compile && mvn exec:java -Dexec.mainClass="com.hoppinzq.agent.AgentCLI"

# Tests (JUnit 5; every module 01-25 has a KernelSmokeTest driving the real tool loop via FakeLlmProvider)
mvn test -pl hoppinzq-module-agent-06-compact
mvn test -pl hoppinzq-module-agent-25-goaloop -Dtest=ClassName#method

# Sync/quality gates — MUST pass after touching kernel files, capability packages, or printing code
bash bin/check-kernel-sync.sh        # kernel files byte-identical; also runs the two gates below
bash bin/check-capability-sync.sh    # shared capability packages byte-identical (todo←03 / subagent←04 / skill←05 / task←07)
bash bin/check-raw-esc.sh            # no raw ESC (0x1B) bytes in any .java source
```

LLM credentials live in each module's `constant/AIConstants.java`: `PROVIDER` (`openai` default / `anthropic`), base URLs, `MODEL`, and `API_KEY` (newer modules read env `DEEPSEEK_API_KEY`). Any Anthropic-compatible or OpenAI-compatible endpoint works (DeepSeek, GLM, proxies).

## Architecture

### Two-layer design: frozen kernel + capability packages

The repo solved its own duplication problem (25 copies of the agent loop) with a **kernel/authority-source (权威源) scheme**, documented in `docs/capability-rollout-guide.md`:

- **`hoppinzq-module-agent-06-compact` is the authoritative kernel source.** These files must be *byte-identical* across every teaching module: `client/` (LlmProvider, OpenAI/AnthropicProvider, LlmMessage/Request/Response), `session/` (SessionManager, SessionBlock, MessageConverter...), `capability/Capability.java` + `AgentHook.java` + `AgentCommand.java`, `base/ZQAgent.java`, `command/AgentCommandHandler.java`. `bin/check-kernel-sync.sh` verifies this.
- **Everything module-specific lives in `capability/<feature>/`** — a `FeatureCapability implements Capability` entry class plus a self-holding `FeatureConfig` (replaces feature constants in AIConstants). The entry class `AgentNN.java` is pure assembly (`agent.capability(feature)` + `promptFragments()`).
- **Hook contract** (`AgentHook`): `beforeLlmCall` (return new list = replace context), `afterLlmResponse`, `beforeToolCall` (non-null return = intercept, text becomes the tool result), `afterToolCall`. Feature behavior that used to be entry-class overrides or static callback hooks now mounts here.
- **Dependency rule**: the kernel (`client/session/base/command`) must never import any `capability.*` package. Only the reverse is allowed (ZQAgent imports the three contract interfaces). Check with `grep -rn "capability\." <module>/src/main/java/com/hoppinzq/agent/{client,session,base,command}`.

The core loop never changes across modules: user input → build prompt → LLM call → execute tool calls → append results → repeat, until no tool calls remain.

### Module map

Modules 01–25 are each standalone runnable lessons; later ones largely *contain* earlier features. Highlights:

- 01 baseloop → 02 tooluse (file tools + ripgrep search) → 03 todo → 04 subagent → 05 skill (two-layer skill injection) → 06 compact (3-layer context compaction, kernel authority) → 07 task (DAG) → 08 background (daemon threads + notification injection)
- 09 permission → 10 hooks → 11 memory → 12 errorrecovery → 13 mcp (STDIO/SSE/Streamable HTTP) → 14 react → 15 sysprompt → 16 cron → 17 teams → 18 protocols → 19 autonomous → 20 worktree
- 21 comprehensive / 24 harness are full-accumulation modules (29 tools, all subsystems on one loop); 25 goalloop adds an independent tool-less "judge" that gates the loop's exit condition
- `hoppinzq-module-agent-web`: Spring Boot 3.4 + MyBatis-Plus/MySQL + SSE. Its `WebZQAgent` is deliberately **independent** of ZQAgent (legacy fork — do not "fix" casually). Also integrates a Buff (buff.163.com) trading-data layer.
- `hoppinzq-module-agent-cli`: web's agent core stripped of Spring, ANSI box-drawing terminal rendering.
- `hoppinzq-module-agent-openclaw`: web-style variant (Spring Boot + 网易云 IM 自动回复). Its kernel files (`client/`, `session/`, `base/ZQAgent`, capability contracts) are byte-identical copies of 06-compact; `WebZQAgent extends ZQAgent` adds multi-session context, SSE streaming, and a ReAct text-protocol loop (`REACT_ENABLE=true`). Tool managers inject via `Tools.setManagers` (21-style), not static entry-class fields.

Per-module design docs are in `docs/modules/agent-NN-*.md`; `super_agent.md` is the Super-agent architecture essay (Router/Worker dual-layer, event-driven) that informs later modules. `web/` (Next.js static teaching site) and `hoppinzq-ui/` (unrelated Vite dashboard) are separate apps — `web/` has its own CLAUDE.md. `bin/ripgrep` is the bundled ripgrep used by the content-search tool.

### Strong conventions (from docs/capability-rollout-guide.md)

- Kernel edits must be made in 06-compact first, then propagated byte-identically; `mvn -q compile -pl <module>` with zero ERROR is the completion gate for any module.
- `AIConstants.MODULE_NAME` must equal the module directory name; kernel constants (e.g. `THINK_ENABLED`, `THINK_BUDGET_TOKENS`) get appended there, feature constants belong in the capability's `FeatureConfig`.
- Javadoc/comments are in Chinese and explain *why*, matching module 06's style.
- No new dependencies without discussion (parent pom: Java 17, anthropic-java 2.30.0, openai-java 4.69.2, MCP SDK 0.12.1, jtokkit, jackson, okhttp, lombok, slf4j).
- **ANSI escape trap**: Java sources store color codes as literal text `\u001b` (backslash-u-0-0-1-b), never a raw ESC byte. The Write/Edit tools decode `\uXXXX` into a real ESC control character, corrupting the source — write such files via a python script instead, or avoid adding colored output.
- On Windows (this dev machine), use Git Bash syntax for shell commands.
