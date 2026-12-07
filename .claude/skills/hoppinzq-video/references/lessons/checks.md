# 课文片检查

共用的那一遍检查（lint、`check.py`、strips、`still.py`、`shot.py`、`perf.py`、审片轮）在 [core/review.md](../core/review.md)；课文片还要把题目卡看到底，并加上下面的检查。

## 画面与开场

```sh
uv run --with playwright SKILL/scripts/check_blank.py site/<book> chNN --url http://localhost:8765/<book>/
uv run --with playwright SKILL/scripts/overlap.py chNN --url http://localhost:8765/<book>/
```

`check_blank.py` 报告人声开始后空了一秒以上的开场。`overlap.py` 对每一幕采样，带时间列出箭头穿过文字或两段文字相撞的地方，好让你正好去看那些帧。两者都会跳过绘本片——它的布景始终都在，文字是字幕。

在 `shot.py` 的图上，课文片还会找与自己的数值相矛盾的几何、圆里的形状、越过轮廓的曲线。

## 交互测试

把 `assets/templates/e2e.py` 改编成 `tools/<book>/e2e_chNN.py`：它检查播放、每一幕 seek 后是否重放同一帧、题目卡在两种视口尺寸下是否保持可读并留在舞台上，并走一遍答案、练习与结束卡。`ANSWERS` 把每个题目幕映射成每道题一步：一个数字选一个选项，`=a,b` 填框，`#2;1+3` 答一个 grid（行用 `;` 分开，每行的列从 1 数起，`+` 表示多个，`#2;;1` 表示某行留空），`@2` 点舞台上第二个目标环（`tap`、`tapEls`、`pickEls`，按它们的 values、`idx` 或 items 的顺序数）。在 Chromium 与 `BROWSER=firefox` 下运行。改了书的引擎或元素库之后，重跑已验收章节的测试。

改过计分之后，检查一次错误的首次作答在重访后仍被记录、重开后会被清掉；改过进度之后，检查书与书之间的隔离，以及缺失或格式坏的存储数据。引擎的 bug 在引擎源上修，再用 `scripts/engine.py` 拷到书里；某本书特有的设置留在它自己的 `lib/book.css` 里。

测试细节：先测键盘（Enter 检验，Esc 离开一个框，按 S 之前先按 Esc，结束卡上 R 重播）；用 `?beat=` 打开的页面没有开始播放，所以按键之前先开始它；`seek(i, false)` 会停在旧 panel 淡出之前，所以要 seek 到正在播放的位置，或求值越过它；比较文字时用小写（CSS 会把 kicker 转成大写）；避免对随书增长的合计数做断言。