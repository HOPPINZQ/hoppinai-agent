# Claude Code 会话转录格式（解析器维护必读）

`scripts/rsi.py` 的 `parse_transcript()` 解析的是 Claude Code 自己落的会话转录。本文件记录实测到的格式与
解析器假设；如果 Claude Code 升级后解析不到记录，先对照这里，改 `parse_transcript()`，再补
`scripts/rsi_selftest.py` 的合成用例。

## 位置与目录名

- 根目录：`<home>/.claude/projects/`（可用环境变量 `RSI_CLAUDE_PROJECTS_DIR` 覆盖，自测即用此变量）。
- 项目目录名：项目绝对路径里**每个非字母数字字符替换成 `-`**。
  例：`D:\myProject\github\hoppinai-agent` → `D--myProject-github-hoppinai-agent`。
- 会话文件：`<sessionId>.jsonl`，一行一个 JSON 对象；正在进行的会话会持续追加。
- 兜底：若按编码规则找不到目录，`transcript_dir_for()` 会遍历 projects 下的目录，读转录里的 `cwd`
  字段与项目根比对。因此项目根应是 Claude Code 启动时的工作目录（本仓库根目录）。

## 行结构与关键字段

实测（Claude Code 2.1.x）主线条目示例字段：

```jsonc
// 用户条目（命令形态）
{"type":"user","timestamp":"2026-12-21T12:54:28.084Z","cwd":"D:\\...\\hoppinai-agent",
 "sessionId":"11ec...","isSidechain":false,
 "message":{"role":"user","content":"<command-message>hoppinzq-tutorial</command-message>\n<command-name>/hoppinzq-tutorial</command-name>\n<command-args>为 @... 生成教程</command-args>"}}

// 用户条目（skill 正文注入，非用户输入）
{"type":"user","message":{"role":"user","content":[{"type":"text","text":"Base directory for this skill: <path>\n\n# ..."}]}}

// assistant 条目（工具调用 + token 用量）
{"type":"assistant","timestamp":"...","isSidechain":false,
 "message":{"role":"assistant","model":"...","content":[{"type":"tool_use","id":"toolu_...","name":"Bash","input":{...}}],
            "usage":{"input_tokens":6,"cache_creation_input_tokens":11736,"cache_read_input_tokens":11919,"output_tokens":1567}}}

// 工具结果（user 条目的 content 列表）
{"type":"user","message":{"role":"user","content":[
   {"type":"tool_result","tool_use_id":"toolu_...","content":"...","is_error":true}]}}
```

其他条目（`attachment`、`system`、`last-prompt`、`tools-used`、`mode`、`file-history-*` 等）被解析器忽略。
带 `"isSidechain": true` 的子代理条目默认跳过。

## 两种 skill 调用形态（解析器都要认）

1. **斜杠命令**：用户字符串里 `<command-name>/<name></command-name>`，参数在
   `<command-args>...</command-args>`（可能跨行）。只有 `<name>` 是已知 skill（项目 `.claude/skills/<name>` 或
   用户 `~/.claude/skills/<name>`）才计为 skill 调用，`/model` 等内置命令不算。
2. **Skill 工具**：assistant `content` 中的
   `{"type":"tool_use","name":"Skill","input":{"skill":"<name>","args":"..."}}`（args 可选；插件 skill 名可能带
   `plugin/skill` 斜杠形式，原样记录）。

Skill 工具调用的 result 也是 `tool_result`，内容为 `Base directory for this skill: ...`；普通工具报错用
`is_error: true` 标识，解析器把它映射到 `tool_use_id` 对应的工具名并记录脱敏后的短片段与行号。

## 一次运行的窗口（run）

- 起点：上述调用条目（记录所在行号 `line`、`source`、`args`）。
- 窗口内累计：assistant 的 `tool_use` 次数（按工具名）、`tool_result` 里的 `is_error`、assistant 最后一段
  非空 `text`（`final_text`）、每次 assistant `message.usage`（累加 token 与 `llm_calls`）、时间戳跨度。
- 终点：下一条**真实用户输入**（非命令、非 skill 正文注入、非 tool_result；`[Request interrupted by user]`
  这类中断也算用户条目），它被记作 `follow_up.text` 并打标记：
  - `user_correction`：命中「不对/错了/有问题/重来/重新/不要/失败/报错/…/fix/wrong/redo/…」等启发式；
  - `user_interrupted`：命中 `Request interrupted by user`。
- 没有后续用户输入就到文件末尾：`status: "open"`、`end_reason: "eof"`、`flags` 含 `window_open`。
- 窗口边界是为了统计；它不改变事实，只给出一个可引用的范围。

## 已知坑与限制

- **行号会漂移**：上下文压缩时 Claude Code 可能重写整个 `.jsonl`，同一次调用的行号会变化（实测从 L19
  变成 L8）。run id 因此用开始时间戳而不是行号；`line` 只做最近一次扫描时的证据指针。
- **中断后继续**：`[Request interrupted by user]` 会闭合当前窗口；用户随后说「继续」不会自动并回同一 run，
  所以 `duration_s`/`tool_calls` 只覆盖中断前那段。报告里用 `flags` 识别。
- **子代理**：`isSidechain: true` 的条目里有自己的 Skill 调用，默认不计入主会话统计。
- **token 单位**：`input_tokens` 不含缓存；本 skill 报告里「输入约」按
  `input + cache_read + cache_creation` 汇总，并单列缓存读，不同模型计费口径请另算。
- **转录格式变化**：出现新字段不影响解析（解析器只取需要的键）；若 `<command-name>` 或 `tool_use` 结构改变，
  需要更新 `parse_transcript()` 与 `evals/evals.json` 对应的自测文本。

## 手工验证解析器

```bash
# 用真实转录跑一次，输出 JSON 摘要（不改仓库里的正式数据：用临时 --project-root + 已知 skill 目录）
python .claude/skills/hoppinzq-skills-rsi/scripts/rsi.py scan \
  --project-root . --transcript ~/.claude/projects/<encoded>/<session>.jsonl --json
```

正常项目里直接 `scan --session latest` 即可；记得先确认 `status` 里的 `transcripts_dir` 指向了正确的项目目录。