#!/usr/bin/env python3
"""把一个章的 mcq-item-writer 题库变成章页面加载的 items.js。

    python SKILL/scripts/items.py books/<book>/items/chNN.items.json site/<book>/chNN/items.js

题库是该章选择题的唯一来源：用 mcq-item-writer skill 写并 lint，然后构建。页面在 engine.js 之后加载
items.js，并用 mcq('ID') 提问（references/lessons/questions.md）。先 lint；本脚本只拒绝引擎显示不了的东西：

  - 多选条目、数据表格与媒体（把数据画进图里，再就它提问）；
  - 没有恰好一个正确选项的条目。

有序选择题会变成普通单选题（引擎没有部分得分）。选项保留作者给定的顺序，因为引擎不洗牌，
所以请在题库里把正确项的位置摊开。引擎会在反馈前加 "Correct." / "Not quite."，所以反馈开头的判定会被去掉。
尚未 approved 的条目会作为警告列出。
"""
import argparse
import json
import re
import sys
from pathlib import Path

VERDICT = re.compile(r"^\s*(correct|incorrect|not quite|not correct|right|wrong|yes|no)\s*[.!:,—–-]\s*", re.I)


def feedback(text):
    return VERDICT.sub("", text.strip(), count=1)


def convert(item, problems):
    iid = item.get("id", "?")
    fmt = item.get("format", "one-best-answer")
    stem = item.get("stem") or {}
    if fmt == "multiple-response":
        problems.append(f"{iid}：多选条目无法用 choice() 显示；请改写成 one-best-answer")
    if stem.get("data_table"):
        problems.append(f"{iid}：卡片上不显示数据表格；把数据画进图里，再就它提问")
    if item.get("media"):
        problems.append(f"{iid}：卡片上不显示媒体；图就是该条目的插图")
    opts = item.get("options") or []
    keys = [i for i, o in enumerate(opts) if o.get("correct")]
    if len(keys) != 1:
        problems.append(f"{iid}：有 {len(keys)} 个正确选项；choice() 需要恰好一个")
        return None
    right = keys[0]
    prompt = " ".join(t.strip() for t in (stem.get("scenario"), stem.get("lead_in")) if t and t.strip())
    return {
        "prompt": prompt,
        "opts": [[o["text"].strip()] for o in opts],
        "right": right,
        "why": feedback(opts[right].get("feedback", "")),
        "no": [None if i == right else feedback(o.get("feedback", "")) for i, o in enumerate(opts)],
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("bank", type=Path, help="books/<book>/items/chNN.items.json")
    ap.add_argument("out", type=Path, help="site/<book>/chNN/items.js")
    a = ap.parse_args(argv)
    try:
        bank = json.loads(a.bank.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        sys.exit(f"items.py：读不了 {a.bank}：{e}")
    items = [it for it in bank.get("items", []) if it.get("status") != "retired"]
    problems, out = [], {}
    for it in items:
        if it.get("id") in out:
            problems.append(f"{it['id']}：id 重复")
        q = convert(it, problems)
        if q:
            out[it["id"]] = q
    if problems:
        sys.exit("items.py：未构建\n  " + "\n  ".join(problems))
    body = json.dumps(out, ensure_ascii=False, indent=1).replace("</", "<\\/")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    try:
        src = a.bank.resolve().relative_to(Path.cwd()).as_posix()
    except ValueError:
        src = a.bank.name
    a.out.write_text(f"// 由 scripts/items.py 从 {src} 构建；请改题库，不要改这个文件。\n"
                     f"window.ITEMS = Object.assign(window.ITEMS || {{}}, {body});\n", encoding="utf-8", newline="\n")
    ordered = [it["id"] for it in items if it.get("format") == "ordered-mc"]
    drafts = [it["id"] for it in items if it.get("status") != "approved"]
    print(f"{a.out}：{len(out)} 个条目")
    if ordered:
        print(f"  注意：有序选择题只按对/错计分：{', '.join(ordered)}")
    if drafts:
        print(f"  警告：尚未 approved：{', '.join(drafts)}")


if __name__ == "__main__":
    main()