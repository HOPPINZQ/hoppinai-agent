# papermorph/ — Agent 演示片

用 Papermorph 做的模块演示片。01 与 02 各占自己的目录，互不覆盖。

## Agent 01：一个工具，一个循环（约 3 分钟）

- 成片页面：`site/agent-01-baseloop/`（`index.html` 封面 → `ch01/`）
- 分镜与事实核对：`books/agent-01-baseloop/storyboard.md`
- 风格锚点：`books/agent-01-baseloop/style.json`
- 旁白：`content/agent-01-baseloop/ch01/narration.zh.json`（Edge 云希）
- 真实运行记录：`tools/agent-01-baseloop/run-module.log`（2026-12-06 实际运行 Agent01）
- 导出：`export/ch01.mp4` 与 `export/ch01.srt`

## Agent 02：六件工具，一个循环（约 4 分钟）

- 成片页面：`site/agent-02-tooluse/`（`index.html` 封面 → `ch01/`）
- 分镜与事实核对：`books/agent-02-tooluse/storyboard.md`
- 风格锚点：`books/agent-02-tooluse/style.json`（沿用 01 的纸面技术笔记）
- 旁白：`content/agent-02-tooluse/ch01/narration.zh.json`（Edge 云希）
- 会话记录：`tools/agent-02-tooluse/session-dump.txt`（2026-12-07 的 Agent02 会话；glob ×1、content_search ×3，含一次相对路径报错后的自纠；原始 `.sessions/*.json` 在模块目录，已被 gitignore）
- 配音与 timings：`tools/agent-02-tooluse/make_tts.py`（用 `edge-tts` 直接出 MP3 并写 `timings.js`，本机没有 ffmpeg 时也能跑）

## Agent 03：先列步骤，再动手（约 3 分钟）

- 成片页面：`site/agent-03-todo/`（`index.html` 封面 → `ch01/`）
- 分镜与事实核对：`books/agent-03-todo/storyboard.md`
- 风格锚点：`books/agent-03-todo/style.json`（沿用 01/02 的纸面技术笔记）
- 旁白：`content/agent-03-todo/ch01/narration.zh.json`（Edge 云希）
- 会话记录：`tools/agent-03-todo/session-133115.txt`（2026-07-02 的 Agent03 会话；5 项清单 5 次更新，31 个测试先 1 败后全绿；13 次调用、16 次工具、22,044 tokens）
- 配音与 timings：`tools/agent-03-todo/make_tts.py`

## Agent 04：把草稿纸留给孩子（约 3 分钟）

- 成片页面：`site/agent-04-subagent/`（`index.html` 封面 → `ch01/`）
- 分镜与事实核对：`books/agent-04-subagent/storyboard.md`
- 风格锚点：`books/agent-04-subagent/style.json`
- 旁白：`content/agent-04-subagent/ch01/narration.zh.json`（Edge 云希）
- 会话记录：`tools/agent-04-subagent/session-160031.txt`（2026-07-02 的 Agent04 会话；1 次 sub_agent 写出 43,683 字节 HTML；子 22,683 tokens；父 13 次调用、78,080 tokens）
- 配音与 timings：`tools/agent-04-subagent/make_tts.py`

## Agent 05：先给目录，再给正文（约 3 分钟）

- 成片页面：`site/agent-05-skill/`（`index.html` 封面 → `ch01/`）
- 分镜与事实核对：`books/agent-05-skill/storyboard.md`
- 风格锚点：`books/agent-05-skill/style.json`
- 旁白：`content/agent-05-skill/ch01/narration.zh.json`（Edge 云希）
- 会话记录：`tools/agent-05-skill/session-173943.txt`（2026-07-02 的 Agent05 会话；load_skill(code-review)，两份报告 7,937 / 9,009 字节；12 次调用、69,071 tokens）
- 配音与 timings：`tools/agent-05-skill/make_tts.py`

## Agent 06：把长对话折起来（约 2 分 25 秒）

- 成片页面：`site/agent-06-compact/`；分镜：`books/agent-06-compact/storyboard.md`；旁白：`content/agent-06-compact/`
- 真实会话：`tools/agent-06-compact/session-142931.txt`（2026-07-03；82 条消息、40 次调用、258,732 tokens；中途手动 compact 后继续）
- 配音与 timings：`tools/agent-06-compact/make_tts.py`

## Agent 07：把任务画成一张图（约 2 分 15 秒）

- 成片页面：`site/agent-07-task/`；分镜：`books/agent-07-task/storyboard.md`；旁白：`content/agent-07-task/`
- 第三幕是 README 里的任务图示例（Parse → Transform/Emit → Test），不是真实会话
- 配音与 timings：`tools/agent-07-task/make_tts.py`

## Agent 08：让时间在后台走（约 2 分 05 秒）

- 成片页面：`site/agent-08-background/`；分镜：`books/agent-08-background/storyboard.md`；旁白：`content/agent-08-background/`
- 现有两个 08 会话都只用了 bash，没有触发 `background_run`；第三幕明确标注为例流程
- 配音与 timings：`tools/agent-08-background/make_tts.py`

## Agent 11：让下一次会话记得你（约 2 分 15 秒）

- 成片页面：`site/agent-11-memory/`；分镜：`books/agent-11-memory/storyboard.md`；旁白：`content/agent-11-memory/`
- 模块没有留下会话；第三幕是「偏好 vim / 不要 emoji」的两段示例会话
- 配音与 timings：`tools/agent-11-memory/make_tts.py`

## Agent 13：工具不止在本地（约 2 分 20 秒）

- 成片页面：`site/agent-13-mcp/`；分镜：`books/agent-13-mcp/storyboard.md`；旁白：`content/agent-13-mcp/`
- 真实会话：`tools/agent-13-mcp/session-223845.txt`（2026-07-07；MCP 游戏服务器，21 次调用、13,434 tokens，含超时后续跑）
- 配音与 timings：`tools/agent-13-mcp/make_tts.py`

## Agent 14：先想，再做（约 2 分 10 秒）

- 成片页面：`site/agent-14-react/`；分镜：`books/agent-14-react/storyboard.md`；旁白：`content/agent-14-react/`
- 现有 14 会话没有触发工具调用；第三幕是「看看当前目录」的示例 ReAct 回合
- 配音与 timings：`tools/agent-14-react/make_tts.py`

## 本地预览

```sh
python "../.claude/skills/papermorph/scripts/serve.py" 8799 site
# http://127.0.0.1:8799/agent-01-baseloop/
# http://127.0.0.1:8799/agent-02-tooluse/
# http://127.0.0.1:8799/agent-03-todo/
# http://127.0.0.1:8799/agent-04-subagent/
# http://127.0.0.1:8799/agent-05-skill/
# http://127.0.0.1:8799/agent-06-compact/
# http://127.0.0.1:8799/agent-07-task/
# http://127.0.0.1:8799/agent-08-background/
# http://127.0.0.1:8799/agent-11-memory/
# http://127.0.0.1:8799/agent-13-mcp/
# http://127.0.0.1:8799/agent-14-react/
```

## 重新生成 02 的旁白

```sh
uv run --no-project --with edge-tts python tools/agent-02-tooluse/make_tts.py \
  content/agent-02-tooluse/ch01/narration.zh.json site/agent-02-tooluse/ch01/audio/zh
```

## 检查与截图

需要 Playwright（包，不需要浏览器二进制；用本机 Edge 即可）：

```sh
CHROME="C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" \
uv run --no-project --with playwright python "../.claude/skills/papermorph/scripts/check.py" \
  ch01 --url http://127.0.0.1:8799/agent-02-tooluse/ --browsers chromium

CHROME="C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" \
uv run --no-project --with playwright --with pillow python "../.claude/skills/papermorph/scripts/shot.py" \
  ch01 --out books/agent-02-tooluse/review/ch01 --moments mid --url http://127.0.0.1:8799/agent-02-tooluse/
```

## 导出 MP4（待装 ffmpeg）

Papermorph 的 `export.py`、`level.py`、`tts.py` 需要 ffmpeg / ffprobe。本机暂未安装，所以 02 目前只交付可播放的网页成片。
需要 MP4 时，装一个 ffmpeg（例如 `winget install --id Gyan.FFmpeg -e`）后运行：

```sh
CHROME="C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" \
uv run --no-project --with playwright python "../.claude/skills/papermorph/scripts/export.py" \
  ch01 --url http://127.0.0.1:8799/agent-02-tooluse/ --out export --captions
```
