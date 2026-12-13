#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sync_app_snapshot.py — 将 SylvaRead 前端工程同步为技能内置快照。

把仓库根的渲染器源码（App/components/types/样式/配置/图片资产/skillSchemaSpec）
复制到 assets/sylvaread-app/，使 hoppinzq-read 在**没有 SylvaRead 仓库的环境**也能
交付一个开箱即用的阅读器（npm install && npm start 一键启动）。

快照中由本脚本维护、但独立定制的文件（不会从仓库直接覆盖）：
  - src/data/booksRegistry.ts     快照版：只装载 imported-books，无内置演示书卷
  - src/data/imported-books/      书卷投放区（含出厂 welcome 书卷）
  - scripts/serve.mjs             一键启动脚本（快照自带；不在 FILES，同步不碰）
被排除不复制的仓库文件：data/hoppinBook.ts、data/agentRuntimeBook.ts、
dist/、node_modules/、.claude/、.idea/、public/assets/aistudio（无引用）、
metadata.json、README.md（快照自带说明）。
package.json 会被仓库版覆盖，随后由本脚本重注入 "start" 入口（见下）。

用法:
    python sync_app_snapshot.py [--repo <SylvaRead仓库根>] [--dest <快照目录>]
"""

import argparse
import os
import shutil
import sys

FILES = [
    "index.html",
    "package.json",
    "tsconfig.json",
    "vite.config.ts",
    ".gitignore",
    "src/main.tsx",
    "src/App.tsx",
    "src/index.css",
    "src/types/bookSchema.ts",
    "src/data/skillSchemaSpec.ts",
]
GLOBS = [
    "src/components",   # 全部 .tsx
    "src/assets/images",  # 桌面插画（App 根相对路径引用，缺失会回退 SVG）
]
KEEP = {"src/data/booksRegistry.ts"}  # 快照独立维护，绝不覆盖


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    script_dir = os.path.dirname(os.path.abspath(__file__))
    # <repo>/.claude/skills/hoppinzq-read/scripts -> repo 根需要上跳 4 级
    default_repo = os.path.normpath(os.path.join(script_dir, *[".."] * 4))
    ap = argparse.ArgumentParser(description="同步前端工程到技能快照")
    ap.add_argument("--repo", default=default_repo, help="SylvaRead 仓库根（默认：技能所在仓库）")
    ap.add_argument("--dest", default=None, help="快照目录（默认：<skill>/assets/sylvaread-app）")
    args = ap.parse_args()

    repo = os.path.abspath(args.repo)
    dest = os.path.abspath(args.dest or os.path.join(script_dir, "..", "assets", "sylvaread-app"))
    if not os.path.isfile(os.path.join(repo, "src", "types", "bookSchema.ts")):
        print("ERROR: --repo 不像 SylvaRead 仓库（缺 src/types/bookSchema.ts）: %s" % repo)
        sys.exit(1)

    copied = []
    for rel in FILES:
        src = os.path.join(repo, rel.replace("/", os.sep))
        if not os.path.isfile(src):
            print("WARN  仓库缺文件，跳过: %s" % rel)
            continue
        dst = os.path.join(dest, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if rel in KEEP:
            if not os.path.exists(dst):
                shutil.copy2(src, dst)
                copied.append("%s (初始化)" % rel)
            else:
                print("KEEP  快照独立维护，不覆盖: %s" % rel)
            continue
        shutil.copy2(src, dst)
        if rel == "package.json":
            with open(dst, "r", encoding="utf-8") as f:
                content = f.read()
            content = content.replace('"name": "react-example"', '"name": "hoppinzq-read-app"')
            # 快照自带一键启动脚本 scripts/serve.mjs；主仓库没有 start 入口时重注入，
            # 否则同步一次 npm start 就静默失效。缩进对齐 scripts 段的 4 空格。
            if '"start":' not in content:
                content = content.replace(
                    '"dev": ', '"start": "node scripts/serve.mjs",\n    "dev": ', 1
                )
            with open(dst, "w", encoding="utf-8") as f:
                f.write(content)
        copied.append(rel)

    for rel_dir in GLOBS:
        src_dir = os.path.join(repo, rel_dir.replace("/", os.sep))
        if not os.path.isdir(src_dir):
            print("WARN  仓库缺目录，跳过: %s" % rel_dir)
            continue
        dst_dir = os.path.join(dest, rel_dir.replace("/", os.sep))
        os.makedirs(dst_dir, exist_ok=True)
        for name in sorted(os.listdir(src_dir)):
            src = os.path.join(src_dir, name)
            if not os.path.isfile(src):
                continue
            if not name.endswith((".tsx", ".ts", ".jpg", ".jpeg", ".png", ".webp", ".svg")):
                continue
            shutil.copy2(src, os.path.join(dst_dir, name))
            copied.append("%s/%s" % (rel_dir, name))

    books_dir = os.path.join(dest, "src", "data", "imported-books")
    os.makedirs(books_dir, exist_ok=True)

    print("—— 同步完成 ——")
    print("源仓库: %s" % repo)
    print("快照:   %s" % dest)
    print("复制 %d 个文件：" % len(copied))
    for c in copied:
        print("  + %s" % c)
    print("""
快照独立维护（不要从仓库覆盖）：
  - src/data/booksRegistry.ts（只装载 imported-books）
  - src/data/imported-books/welcome.book.json
渲染器（App/components/types/index.css）改动后请重跑本脚本保持快照一致。""")


if __name__ == "__main__":
    main()
