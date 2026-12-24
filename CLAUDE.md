# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A progressive Java tutorial that builds an AI Agent harness from a bare tool loop (s01) to a product-grade integrated harness (s17), organized chapter-for-chapter like [learn-claude-code](https://github.com/shareAI-lab/learn-claude-code) (Python). The repo was deliberately simplified from an older 25-Maven-module + kernel-sync design to this flat 17-chapter layout: **each chapter is one self-contained .java file** — chapters repeat the client/loop code on purpose, because "repetition is the cheapest kind of clarity" for teaching.

Dual-protocol by design: every chapter's inlined `Llm` class speaks both the Anthropic wire format (`/v1/messages`) and the OpenAI-compatible one (`/chat/completions`), using only JDK `java.net.http.HttpClient` + Jackson — no SDKs, so the raw API call stays visible teaching material. Default endpoint is DeepSeek (which offers both compatibility modes).

## Commands

```bash
# One-time: fetch dependency jars into lib/ (gitignored)
mvn -q dependency:copy-dependencies -DoutputDirectory=lib

# Run a chapter (JDK 11+ single-file source mode; equivalent to `python sNN/code.py`)
bin/run.sh s01_agent_loop            # Windows: run from Git Bash

# Compile gate for the WHOLE course — MUST pass after touching any chapter file
mvn -q compile                       # zero ERROR

# Compile a single chapter only (use this while other chapters are being edited)
javac -d out_tmp -cp "lib/*" s08_context_compact/s08_context_compact.java && rm -rf out_tmp
```

Configuration comes from environment variables or a root `.env` (see `.env.example`): `PROVIDER` (openai default / anthropic), `BASE_URL`, `API_KEY` (falls back to `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` / `ANTHROPIC_API_KEY`), `MODEL`.

## Chapter structure (the whole repo)

`s01_agent_loop` … `s17_goal_loop`, plus root `README.md`, `.env.example`, `bin/run.sh`, `bin/ripgrep/` (bundled rg used by the search_content tool), `skills/` (read by s07), `web/` (separate Next.js teaching site, its own CLAUDE.md), `docs/modules/` (legacy pre-restructure docs; being folded into chapter READMEs).

Each chapter folder is exactly:

```
sNN_topic/
├── sNN_topic.java   # public class sNN_topic — EVERYTHING nested static inside
├── README.md        # Chinese chapter article
└── images/*.svg     # diagrams referenced by README.md
```

Chapter lineup: s01 loop → s02 tool dispatch → s03 permission → s04 hooks → s05 todo → s06 subagent → s07 skill loading → s08 context compact → s09 memory → s10 task system → s11 background tasks → s12 cron scheduler → s13 agent teams (incl. protocols/autonomous/worktree) → s14 MCP → s15 integrated harness → s16 workflow runtime → s17 goal loop.

## Hard conventions

- **Self-contained**: a chapter file must not import anything except `java.*` and `com.fasterxml.jackson.*`; never reference another chapter or a shared package. The inline `Cfg/Block/Msg/Llm/REPL` skeleton from `s01_agent_loop.java` is the canonical template — copy it forward and extend.
- **Default package, class name = folder name** (`public class s08_context_compact`). All helper types are nested `static` classes inside it. The root pom compiles exactly `s??_*/s??_*.java`.
- **No ANSI escapes**: never write `\u001b`-style escape sequences in Java sources — the Write/Edit tools decode `\uXXXX` into real control characters and corrupt the file. Terminal output uses plain-text prefixes (`[tool]`, `[sub]`). Chinese comments/Javadoc are fine.
- Javadoc/comments in Chinese, explaining *why*, matching the s01/s02 style. No new dependencies without discussion (root pom: Java 17 release, jackson-databind only).
- `bin/run.sh` relies on `lib/`; regenerate lib if `pom.xml` deps change.
- On Windows (this dev machine), use Git Bash syntax for shell commands.

## Verification workflow for chapter work

1. `javac -d out_tmp -cp "lib/*" sNN_x/sNN_x.java` → zero errors (mandatory), remove out_tmp.
2. Smoke-run the chapter REPL against the real API (piped one-liner) when `DEEPSEEK_API_KEY` is available.
3. Chapter README code snippets must match the actual .java (readers cross-check).
4. `mvn -q compile` before finishing, to confirm the whole course still builds.
