# hoppinzq-read 阅读器（技能内置前端快照）

hoppinzq-read 前端工程的最小快照，随 hoppinzq-read 技能分发：在没有克隆 SylvaRead 仓库的环境里，
也能开箱获得一个书卷渲染器。书卷内容全部来自 `src/data/imported-books/*.json`。

## 运行

```bash
npm install
npm start       # 一键启动：缺 dist 先构建，再服务 http://127.0.0.1:8765 并自动打开浏览器
```

参数：`npm start -- --port 9000` 换端口（被占自动顺延）；`--no-open` 不开浏览器；
`--build` 强制重建。日常热更新开发仍用 `npm run dev`（http://localhost:3000）。

## 放书卷

把生成的 `<id>.book.json` 丢进 `src/data/imported-books/`，刷新页面即出现在左上角项目切换器。
装载失败（运行时校验不通过）时浏览器 Console 会有 `[hoppinzq-read] imported-books entry skipped` 警告。

## 与主仓库快照的关系

- 渲染器源码由技能目录 `scripts/sync_app_snapshot.py` 从 SylvaRead 主仓库同步而来。
- `src/data/booksRegistry.ts` 与 `src/data/imported-books/` 是快照独有（无内置演示书卷，
  仅一个出厂 welcome 书卷），同步脚本不会覆盖它们。
