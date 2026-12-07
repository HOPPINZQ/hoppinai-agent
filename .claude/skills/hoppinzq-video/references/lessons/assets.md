# 素材：共享组件与章节所需

一本书的画面由它的内容和使用者选定的外观决定，不是一套默认的东西。两个层级让这件事保持一致，又不至于每本书都长一个样。

## 书一级：元素库

共享组件以及各自怎么做，在开工前那轮对话里谈定（[intake.md](intake.md)）。每一个一次做进 `site/<book>/lib/<name>.js`（在 `engine.js` 之后加载），围绕自己的原点绘制，用 `put` 放置，带一套简短的 API（`f.set(x, y, len, angle, label)`、`actor.stride('walk', dist)`、`actor.hand()`），并列在 `style.json` 的 `components` 下：名字、文件、一行说明它做什么。改一个共享元素会一次提升所有章节，所以改完之后，比一比已验收章节改动前后的帧。只在某一章用的画法留在这一章里，直到第二章需要它。

## 章节一级：做分镜时发现的缺口

排一章的过程会暴露元素库缺什么：一个新道具、一个地点、一张真实照片或地图。代码能画的就在章节里画；画不了的加进 `books/<book>/images/image-requests.md`（是什么、出现在哪里、尺寸与视角、风格、需要什么许可），交给使用者或一轮素材搜集。任何反复出现的都搬进元素库。

## 机制，不论什么风格

- 进来的文件放到 `books/<book>/images/inbox/`，连同 `SOURCES.md`（来源 URL、作者、许可）。优先公有领域或 CC0/CC-BY；需要署名的地方要记下来。
- `books/<book>/images/` 里有一个处理脚本，把它们变成 `site/<book>/img/`（裁切、改色、缩放、压缩），这样每个产物都能重建；`SKILL/scripts/sprites.py` 有常见步骤：整数最近邻缩放、颜色映射、从文字行生成像素画，以及按 JSON 布局把帧拼成一张图。发布图片的署名写进 `site/<book>/img/CREDITS.md`。
- 精灵图动画：把一个角色的帧放进一张图，通过改嵌套 `<svg>` 的 viewBox 来换帧；每一帧改一次 `<image href>` 可能触发重新取图。像素画按整数倍绘制，带 `style="image-rendering: pixelated"`，文件预先按最近邻放大，这样在样式被忽略的地方也保持清晰。
- 一个大的精细物体（一颗行星、一张地图）用一张图比用许多形状更省（[engine.md](../core/engine.md)）。

来自图像模型的图片（书谈定了预算时）走 `paint.py` 与 `painted.py`（[painting.md](../picture-books/painting.md)）。