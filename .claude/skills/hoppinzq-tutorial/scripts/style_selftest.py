#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""style_selftest.py — 文风硬闸的自测（纯标准库，与 validate_book.py 同目录）。

三段证明：
1. BAD：真实存量书卷（hoppinBook.ts / agentRuntimeBook.ts）中摘出的 AI 味句子，
   逐条断言被对应规则命中——证明闸对存量风格有效。
2. GOOD：金标准（example-book.json 全文 0 style ERROR/WARN）与好段落 0 硬错——证明不误伤。
3. 文档一致性：STYLE_RULES 每个规则 ID 必须出现在 references/content-guide.md 中——
   加规则忘改文档时本测试失败。

退出码: 0 = 全部通过；1 = 有失败项。
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import validate_book as vb  # noqa: E402


def fresh_validator():
    return vb.Validator(repo_root=None)


def hits_for(kind, text):
    """把一段文字按指定字段类别过一遍单字段检查，返回命中的规则 ID 集合。"""
    v = fresh_validator()
    vb._scan_text(v, "selftest", text, kind, {"prose_total": 0, "prose_missing": 0,
                                              "tradeoff": False, "numeric": False})
    rules = set()
    for line in v.style_errors + v.style_warnings:
        rid = line.split("[style:")[1].split("]")[0]
        rules.add(rid)
    return rules, v


# ---------------------------------------------------------------- BAD 样本
# (说明, kind, 文本, 期望命中的规则 ID 列表) —— 反例逐字摘自仓库内置书卷
BAD = [
    ("模板开场+心智模型（hoppinBook 概述 lead）", "lead",
     "本项目是基于模块化分层理念构建的现代化全栈快速开发平台。本节将带你快速建立全局心智模型："
     "它解决什么工程问题、前后端与中间件如何协作、以及本地 Maven 模块是如何解耦并组装启动的。",
     ["lead_opening", "cliche_hard", "cliche_soft"]),
    ("在深入…之前 式开场（hoppinBook 启动章 lead）", "lead",
     "在深入源码细节之前，先让本地工程在开发环境中稳健跑起来。本节整理了最小依赖启动步骤、"
     "常见端口映射以及前端代理配置的关键源码位置。",
     ["lead_opening", "cliche_hard"]),
    ("理解任何大型项目的最快方式（hoppinBook 链路 lead）", "lead",
     "理解任何大型项目的最快方式，就是追踪一条 HTTP 请求从浏览器发出到落库返回的完整调用链。"
     "本节将精确串联认证过滤器、租户上下文、权限切面与全局响应包装器。",
     ["lead_opening", "cliche_hard"]),
    ("设问+秘密就在（agentRuntime lead）", "lead",
     "面对上千个文件时，为什么工具能准确挑出最核心的 5 个文件优先讲解？秘密就在 GraphBuilder "
     "的入度加权与入口可达性分析。",
     ["lead_opening", "cliche_hard"]),
    ("紧凑清晰 空洞评价（hoppinBook walkthrough summary）", "pure",
     "注意 `eqIfPresent` 与 `betweenIfPresent` 的链式调用如何保持查询逻辑紧凑清晰。",
     ["cliche_hard", "plaintext_markdown"]),
    ("保证启动可控（hoppinBook 批注尾巴）", "pure",
     "显式只扫描 server 与 module 包；而 hoppin-framework 内的组件不靠包扫描，"
     "而是遵循 Spring Boot 3 按需注册，保证启动可控。",
     ["cliche_hard"]),
    ("零侵入（hoppinBook prose）", "prose",
     "业务侧通过接口注入拿到能力，业务逻辑零侵入。",
     ["cliche_hard"]),
    ("看似…实际上 反差壳（hoppinBook walkthrough summary）", "prose",
     "看似只有数行的启动类，实际上通过包扫描规则与自动装配清单装配了所有子模块。",
     ["cliche_soft"]),
    ("只需要…自动继承 绝对化（hoppinBook lead）", "lead",
     "当你需要新增一张多租户业务表或一条异步消息消费链路时，只需要遵循底座约定好的基类模板"
     "即可自动继承分页、逻辑删除、字段审计与消息重试能力。",
     ["cliche_hard", "cliche_soft"]),
    ("三明治分层+快速定位任何（hoppinBook lead）", "lead",
     "先理解仓库为何采用聚合启动外壳、Starter 基础设施、领域业务模块的三明治分层，"
     "这能帮你快速定位任何类应该去哪一层寻找。",
     ["cliche_hard"]),
    ("从0到1彻底掌握+报菜名（hoppinBook 根 summary）", "meta",
     "面向希望彻底掌握本地全栈工程的开发者，系统拆解模块化 Maven 组织、请求路由鉴权链路、"
     "Redis Stream 异步事件总线及 Redisson 分布式锁实现细节。",
     ["cliche_hard", "parallelism_abstract"]),
    ("引号造势 真正的X（agentRuntime prose）", "prose",
     "图分析器计算入度与出度，自动识别出真正的“系统核心枢纽文件”。",
     ["cliche_soft"]),
    ("立论句整段加粗（hoppinBook 开篇）", "prose",
     "在代码组织上，它**摒弃了传统单体项目中业务与基础设施紧耦合的做法，实现了底座与业务模块的彻底分离**。",
     ["bold_sentence"]),
    ("栏目名 callout 标题", "ctitle", "代码走读捷径", ["callout_label"]),
    ("空话 input", "flow_io", "请求", ["flow_io_generic"]),
    ("空话 output", "flow_io", "处理后的请求", ["flow_io_generic"]),
    ("占位符残留 4 连", "pure", "引导摘要段落...", ["placeholder_text"]),
    ("纯文本字段混反引号", "lead", "网关把 `TokenAuthenticationFilter` 钉在最前", ["plaintext_markdown"]),
    ("整段空话无锚点", "prose",
     "整个模块的设计哲学非常清晰直观，每个部分都各司其职、互相配合，共同支撑起系统稳定流畅的运行。",
     ["prose_anchor"]),
]

# 根 summary 的「本卷面向…」单独断言（规则挂在 style_scan_book 上，不在 _scan_text）
SUMMARY_MARKETING_SAMPLE = ("本卷面向希望从 0 到 1 彻底掌握本地全栈工程的开发者，"
                            "系统拆解鉴权链路与事件总线。")

# ---------------------------------------------------------------- GOOD 样本
# 正例逐字摘自 sylvaread-renderer.book.json / agentRuntimeBook.ts 的高质量批注
GOOD = [
    ("失败场景+反向后果", "pure",
     "单个 JSON 校验失败只打一条 warn 并跳过，项目切换器照常启动；如果这里 throw，"
     "任何一个手滑的书卷都会让首屏白屏。"),
    ("明写代价", "pure",
     "eager: true 让每个 JSON 在构建期就被打包成静态模块，避免首屏再发一轮网络请求；"
     "代价是书卷全部进入 bundle，体积随书卷数量线性增长。"),
    ("否决方案对比+数字", "prose",
     "每个弹层只保留 2–4 个观测点，线性测量比维护 observer 与清除时机更简单；"
     "代价是每次滚动都触发一次 layout 读取，但页面长度有限。"),
    ("具体系数（prose 可用行内代码）", "prose",
     "像 `formatDate` 这类只有被引用、没有下游依赖的叶子节点虽然入度很高，但并非架构核心，"
     "因此乘以 0.35 降权。"),
    ("可证伪断言", "prose",
     "把 JSON 换成另一本书，UI 不需要改一行代码：App.tsx 只认 ProjectBook 类型，"
     "所有文案、目录、图数据都来自 book 对象。"),
]

HARD_RULES = {"cliche_hard", "lead_opening", "summary_marketing", "plaintext_markdown",
              "prose_md_unsupported", "placeholder_text", "callout_label", "flow_io_generic"}


def check_bad():
    fails = 0
    for desc, kind, text, expected in BAD:
        rules, _ = hits_for(kind, text)
        missing = [r for r in expected if r not in rules]
        if missing:
            fails += 1
            print("✗ BAD 未命中 %s（期望 %s，实际 %s）" % (desc, missing, sorted(rules)))
        else:
            print("✓ BAD %s → %s" % (desc, "+".join(expected)))
    # 根 summary 导语
    if not vb.SUMMARY_MARKETING_RE.match(SUMMARY_MARKETING_SAMPLE):
        fails += 1
        print("✗ BAD summary_marketing 正则未命中根 summary 导语")
    else:
        print("✓ BAD summary_marketing 根 summary 导语")
    return fails


def check_good():
    fails = 0
    for desc, kind, text in GOOD:
        rules, _ = hits_for(kind, text)
        hard = rules & HARD_RULES
        if hard:
            fails += 1
            print("✗ GOOD 被误伤 %s → %s" % (desc, sorted(hard)))
        else:
            print("✓ GOOD %s（0 硬错）" % desc)
    return fails


def check_gold_books():
    """金标准整本：example-book 须 0 ERROR 0 WARN；renderer 书卷须 0 ERROR。"""
    fails = 0
    root = HERE
    for _ in range(4):  # scripts → hoppinzq-read → skills → .claude → SylvaRead 仓库根
        root = os.path.dirname(root)
    paths = {
        "example-book": os.path.join(HERE, "..", "references", "example-book.json"),
        "renderer": os.path.join(root, "src", "data", "imported-books", "sylvaread-renderer.book.json"),
    }
    for name, p in paths.items():
        try:
            with open(p, "r", encoding="utf-8") as f:
                book = json.load(f)
        except OSError:
            print("⚠ 跳过 %s（文件不存在: %s）" % (name, p))
            continue
        v = fresh_validator()
        vb.style_scan_book(v, book)
        if v.style_errors:
            fails += 1
            print("✗ 金标准 %s 有 %d 条 style ERROR：" % (name, len(v.style_errors)))
            for line in v.style_errors[:6]:
                print("    " + line)
        elif name == "example-book" and v.style_warnings:
            fails += 1
            print("✗ example-book 应为 0 WARN，实际 %d 条：" % len(v.style_warnings))
            for line in v.style_warnings:
                print("    " + line)
        else:
            print("✓ 金标准 %s（ERROR 0 · WARN %d）" % (name, len(v.style_warnings)))
    return fails


def check_doc_sync():
    guide = os.path.join(HERE, "..", "references", "content-guide.md")
    try:
        with open(guide, "r", encoding="utf-8") as f:
            doc = f.read()
    except OSError:
        print("✗ 找不到 content-guide.md: %s" % guide)
        return 1
    missing = [rid for rid in vb.STYLE_RULES if rid not in doc]
    if missing:
        print("✗ 以下 %d 个规则 ID 未出现在 content-guide.md：%s" % (len(missing), "、".join(missing)))
        return len(missing)
    print("✓ content-guide.md 覆盖全部 %d 个规则 ID" % len(vb.STYLE_RULES))
    # 粒度规则同步：references/granularity.md 必须覆盖 GRANULARITY_RULES 全部 ID
    gran = os.path.join(HERE, "..", "references", "granularity.md")
    try:
        with open(gran, "r", encoding="utf-8") as f:
            gdoc = f.read()
    except OSError:
        print("✗ 找不到 granularity.md: %s" % gran)
        return 1
    missing_g = [rid for rid in vb.GRANULARITY_RULES if rid not in gdoc]
    if missing_g:
        print("✗ 以下 %d 个粒度规则 ID 未出现在 granularity.md：%s" % (len(missing_g), "、".join(missing_g)))
        return len(missing_g)
    print("✓ granularity.md 覆盖全部 %d 个粒度规则 ID" % len(vb.GRANULARITY_RULES))
    return 0


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    total = 0
    print("—— BAD：AI 味反例必须被拦截 ——")
    total += check_bad()
    print("—— GOOD：高质量段落不得误伤 ——")
    total += check_good()
    print("—— 金标准整本回归 ——")
    total += check_gold_books()
    print("—— 文档一致性 ——")
    total += check_doc_sync()
    print("=" * 46)
    if total:
        print("✗ 自测失败 %d 项" % total)
        sys.exit(1)
    print("✓ 自测全部通过（BAD %d · GOOD %d · 规则 %d）" % (len(BAD) + 1, len(GOOD), len(vb.STYLE_RULES)))
    sys.exit(0)


if __name__ == "__main__":
    main()
