# papermorph/ — Agent 01 演示片

`hoppinzq-module-agent-01-baseloop` 的 2 分 41 秒演示片，用 Papermorph 制作。

- 成片页面：`site/agent-01-baseloop/`（`index.html` 封面 → `ch01/`）
- 分镜与事实核对：`books/agent-01-baseloop/storyboard.md`
- 风格锚点：`books/agent-01-baseloop/style.json`
- 旁白：`content/agent-01-baseloop/ch01/narration.zh.json`（Edge 云希）
- 真实运行记录：`tools/agent-01-baseloop/run-module.log`（2026-12-06 实际运行 Agent01）
- 导出：`export/ch01.mp4` 与 `export/ch01.srt`

## 本地预览

```sh
python "C:/Users/Administrator/.claude/skills/papermorph/scripts/serve.py" 8799 site
# http://localhost:8799/agent-01-baseloop/
```

## 重新导出

需要完整 ffmpeg（本目录 `tools/ffmpeg/ffmpeg.exe`，来自 imageio-ffmpeg 的 gyan.dev essentials 构建）与 Playwright：

```sh
PATH="$(cygpath -u "$PWD")/tools/ffmpeg:$PATH" \
UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
CHROME="C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe" \
uv run --with playwright --with numpy python \
  "C:/Users/Administrator/.claude/skills/papermorph/scripts/export.py" \
  ch01 --url http://localhost:8799/agent-01-baseloop/ --out export --captions
```