#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_book.py — SylvaRead ProjectBook JSON 交付前校验器（纯标准库）。

结构 + 文风双闸：
1. 结构校验：id 唯一性与交叉引用、block 完整性、批注行号、代码片段真实性（--repo）。
2. 文风硬闸（不依赖 --repo）：拦截「本节将带你…」「零侵入」「秘密就在…」等模板腔，
   纯文本字段误用 markdown、占位符残留、空洞 call_flow IO；并按锚点/取舍覆盖率反向
   检查信息密度（anchor_ratio / tradeoff_ratio），防止「躲过黑名单写成空话」。
   规则 ID 见 STYLE_RULES，与 references/content-guide.md 自检清单一一对应。

用法:
    python validate_book.py <book.json> [--repo <目标仓库根目录>]
                            [--ignore-style <规则ID[,规则ID…]>]
                            [--style-report-only] [--list-style-rules]

退出码: 0 = 无 ERROR（可能有 WARN）；1 = 存在 ERROR，禁止入库；2 = 参数错误。
"""

import argparse
import json
import os
import re
import sys

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ICONS = {"client", "gateway", "server", "queue", "database", "cache", "lock", "auth", "module", "ai"}
VARIANTS = {"insight", "warning", "architecture"}
STYLES = {"solid", "dashed"}
BLOCK_TYPES = {
    "prose", "callout", "architecture_diagram", "code_walkthrough",
    "call_flow", "comparison_table", "file_responsibility_list",
}
# 加粗/行内代码标记（只允许出现在 prose.paragraphs 与 callout.body）
MD_MARK_RE = re.compile(r"\*\*[^*]+\*\*|`[^`]+`")
# 不会被渲染器处理的 markdown（列表/标题/链接）——prose 里也不支持
UNSUPPORTED_MD_RE = re.compile(r"(?m)^\s*(?:[-*]\s|\d+\.\s+|#)|\[[^\]]+\]\([^)]+\)")

# ==================== 文风硬闸（style gate） ====================
# 规则 ID 与 references/content-guide.md 的「自检清单」一一对应；--list-style-rules 可查全表。
# ERROR = 阻断交付（exit 1）；WARN = 逐条过目。--ignore-style 可把误报规则临时降级为 WARN。
STYLE_RULES = {
    "cliche_hard":          ("ERROR", "高置信度 AI 套话：模板开场/空洞拔高/设问悬念/绝对化承诺"),
    "lead_opening":         ("ERROR", "leadSummary 用「本项目是/本节将/在深入…之前」式元叙述开头"),
    "summary_marketing":    ("ERROR", "全书 summary 写成「本卷面向…掌握…」式导语"),
    "plaintext_markdown":   ("ERROR", "纯文本字段混入 **加粗** 或 `行内代码`，页面会原样显示星号"),
    "prose_md_unsupported": ("ERROR", "prose/callout 正文写了列表/标题/链接语法，渲染器不支持"),
    "placeholder_text":     ("ERROR", "模板占位符残留（「步骤说明...」「核心模块职责解析」等）"),
    "callout_label":        ("ERROR", "callout 标题写成栏目名（注意/提示/小结…），应写成结论"),
    "flow_io_generic":      ("ERROR", "call_flow 步骤 input/output 是空话或没有状态变化"),
    "anchor_ratio":         ("ERROR", "书级：多数长段落没有任何可验证锚点（文件/符号/数字）"),
    "tradeoff_ratio":       ("ERROR", "书级：多数文章通篇没有代价/取舍/失败场景"),
    "cliche_soft":          ("WARN", "软性口头禅与宣传词（心智模型/看似…实际上/综上所述…）"),
    "person_plural":        ("WARN", "叙述出现「我们/大家」，博客口吻建议用「你」或无主语句"),
    "parallelism_abstract": ("WARN", "冒号/顿号引导的抽象名词排比（报菜名）"),
    "bold_sentence":        ("WARN", "整句加粗：强调落在立论上而不是术语/数字上"),
    "bold_density":         ("WARN", "单段加粗过多，星号淹没重点"),
    "translation_chain":    ("WARN", "「做A、再B、然后C」流水账式复述"),
    "prose_anchor":         ("WARN", "该段没有任何锚点（行内代码/数字/文件名/符号名）"),
    "section_anchor":       ("WARN", "该节全部文字没有锚点，建议绑定具体文件/符号/数字"),
    "tradeoff_missing":     ("WARN", "这篇文章没有一处代价/取舍/失败场景表述"),
    "numeric_missing":      ("WARN", "这篇文章没有行号/数字字面量"),
    "lead_length":          ("WARN", "leadSummary 过短或过长（建议 15–90 字符）"),
    "callout_long":         ("WARN", "callout 正文超过 4 句/200 字"),
    "flow_io_short":        ("WARN", "input/output 太短或没有状态信号，写值形态"),
}

INLINE_CODE_RE = re.compile(r"`[^`]+`")
BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")


def strip_inline_code(text):
    """先剔除行内代码，再做加粗/排比等匹配——`**示例**` 里的星号是代码不是强调。"""
    return INLINE_CODE_RE.sub(" ", text)


# —— 高置信度套话（style:cliche_hard）。注意误报红线：「真正跑起来」「优雅退出」合法，
#    只拦「真正的“X」引号造势与「优雅地」副词；「机制/架构/体系」等正常技术词不入表。——
CLICHE_HARD = [
    (re.compile(r"本(?:节|文(?!件)|篇|卷|章|部分)(?:将|会|是|主要|旨在)?[^。，,；;]{0,6}?"
                r"(?:带你|展示|呈现|梳理|剖析|拆解|介绍|讲解|阐述|整理|汇总|串联)"),
     "模板化开场「本节将带你…」"),
    (re.compile(r"让我们"), "「让我们」推销腔"),
    (re.compile(r"(?:秘密|诀窍|答案)(?:就|正)?在"), "设问悬念壳「秘密就在…」"),
    (re.compile(r"零侵入"), "空洞拔高「零侵入」"),
    (re.compile(r"保证[^。；;]{0,8}可控"), "空洞承诺「保证…可控」"),
    (re.compile(r"三明治(?:式)?(?:的)?(?:分层|架构)"), "装饰性比喻「三明治分层」"),
    (re.compile(r"现代化[^。；;]{0,12}(?:全栈)?(?:快速)?开发平台"), "营销话术「现代化开发平台」"),
    (re.compile(r"彻底(?:掌握|吃透)"), "营销话术「彻底掌握」"),
    (re.compile(r"(?:快速|轻松|精准)定位(?:任何|任意|所有)"), "绝对化承诺「快速定位任何…」"),
    (re.compile(r"只需要[^。；;]{0,40}?自动(?:继承|完成|生效|注入|生成|接入)"), "绝对化承诺「只需要…自动…」"),
    (re.compile(r"扮演着[^。；;]{0,16}(?:重要|关键|核心|举足轻重)角色"), "空洞拔高「扮演着重要角色」"),
    (re.compile(r"(?:为|给)[^。；;]{0,14}保驾护航"), "空洞拔高「保驾护航」"),
    (re.compile(r"有力保障"), "空洞拔高「有力保障」"),
    (re.compile(r"紧凑清晰"), "空洞评价「紧凑清晰」"),
]

# —— 软性口头禅（style:cliche_soft，WARN 供人工判断）——
CLICHE_SOFT = [
    (re.compile(r"心智模型|认知模型"), "口头禅「心智模型」"),
    (re.compile(r"真正的[\"“「‘]"), "引号造势「真正的“X」"),
    (re.compile(r"看似[^。；;]{0,30}(?:实际上|其实)"), "反差壳「看似…实际上」"),
    (re.compile(r"既[^。；;]{0,30}又[^。；;]{0,30}"), "对仗「既…又…」"),
    (re.compile(r"只需要[^。；;]{0,30}(?:即可|就能)"), "「只需要…即可」"),
    (re.compile(r"精准(?:定位|命中|识别|串联|把握)"), "「精准X」"),
    (re.compile(r"稳健(?:运行|跑起来|落地|跑通)"), "「稳健…」"),
    (re.compile(r"优雅地"), "「优雅地」"),
    (re.compile(r"强大(?:的)?(?:功能|平台|能力|生态)|先进(?:的)?(?:架构|理念|技术)|领先(?:的)?(?:架构|方案|技术)"),
     "「强大/先进/领先」拔高"),
    (re.compile(r"完善(?:的)?(?:体系|方案|机制)|极致(?:的)?(?:体验|性能)"), "「完善体系/极致体验」"),
    (re.compile(r"无缝|开箱即用|丝滑"), "营销词「无缝/开箱即用」"),
    (re.compile(r"综上所述|总而言之|总的来说|值得注意的是|值得一提的是|需要注意的是|显而易见|不难(?:发现|看出)|众所周知"),
     "作文套话"),
    (re.compile(r"赋能|助力|降本增效|抓手|生态位"), "互联网黑话"),
    (re.compile(r"从\s*0\s*到\s*1|一站式"), "营销话术「从0到1/一站式」"),
]

# —— leadSummary 开场（style:lead_opening）——
LEAD_OPENING_ERR = [
    re.compile(r"^\s*本(?:项目|书|卷|文|篇|章)(?:是|采用|基于|旨在|面向)"),
    re.compile(r"^\s*在(?:深入|开始|进入|阅读|正式|动手)[^。；;]{0,12}(?:之前|以前)"),
    re.compile(r"^\s*(?:理解|读懂|掌握)[^。；;]{0,12}(?:任何|大型|一个)[^。；;]{0,12}(?:项目|系统|框架|代码库)[^。；;]{0,12}(?:最快|最好|最佳|最有效)"),
    re.compile(r"^\s*本(?:节|章|篇|部分)(?:将|会|主要|旨在)"),
]
LEAD_OPENING_WARN = [
    re.compile(r"^\s*当我们"),
    re.compile(r"^\s*你将(?:看到|发现|学会|了解|掌握|读到)"),
    re.compile(r"^[^。]{0,40}[？?]"),
    re.compile(r"^\s*(?:首先|其次|最后|第一)[，,]"),
]

SUMMARY_MARKETING_RE = re.compile(r"^\s*本(?:书|卷|项目|教程|篇)[^。；;]{0,24}(?:面向|旨在|致力于|希望)")

CALLOUT_LABEL_RE = re.compile(
    r"^(?:注意|提示|阅读提示|小贴士|代码走读捷径|捷径|小结|总结|说明|补充|延伸阅读|延伸|"
    r"最佳实践|核心要点|要点|架构说明|注意事项)[：:……\.。\s]*$")
CALLOUT_PREFIX_RE = re.compile(r"^(?:注意|提示|阅读提示|小贴士|补充|延伸|小结|总结)[：:]")

PLACEHOLDER_RE = re.compile(
    r"^(?:string|String|待补充|待填写|TODO|TBD|FIXME|N/A|\.+|…|"
    r"引导摘要段落\.*|步骤说明\.*|代码设计意图概述|核心模块职责解析|"
    r"详细解析该行代码为何如此设计|设计说明|分层拓扑说明|示例文本)$")

FLOW_GENERIC = {
    "请求", "响应", "数据", "结果", "返回值", "参数", "请求参数", "请求数据",
    "响应数据", "输入", "输出", "处理完成", "完成", "成功", "失败", "无", "空",
    "ok", "success", "null",
}
FLOW_GENERIC_RE = re.compile(r"^(?:处理(?:后|完)?的?)?(?:请求|响应|数据|结果|返回值|参数)$")
FLOW_SIGNAL_RE = re.compile(r"[0-9{}<>=/\\_.\-]|[A-Za-z][A-Za-z0-9]+")

# 可验证锚点：行内代码 / 数字 / 文件扩展名 / 驼峰符号 / 蛇形符号 / 注解 / 常量
ANCHOR_RE = re.compile(
    r"`[^`]+`"
    r"|\d"
    r"|\.(?:tsx?|jsx?|json|py|java|go|rs|vue|css|scss|md|ya?ml|toml|properties|xml|sql|sh)\b"
    r"|[A-Z][A-Za-z0-9]*[A-Z][A-Za-z0-9]*"
    r"|[a-z]+[A-Z][A-Za-z0-9]*"
    r"|[a-z][a-z0-9]*(?:_[a-z0-9]+)+"
    r"|@[A-Za-z_]\w*"
    r"|[A-Z][A-Z0-9_]{2,}")

# 取舍/代价/失败场景连接词（article 级统计用）
TRADEOFF_RE = re.compile(
    r"代价|否则|不然|如果不|如果[^。；;]{0,14}(?:就|会|则)|之所以|为了|不能|不要|"
    r"无需|不必|没必要|不需要|避免|防止|换来|牺牲|退回|回退|反而|会让|会导致|"
    r"白屏|错位|丢失|不匹配|失效|误判|风险|陷阱|踩坑|崩溃|"
    r"更简单|更麻烦|更靠得住|不划算|省一次|省掉|少一次|多一次|否决")

_PAR_ITEM = r"[^、，,。；;：:\n]{2,30}"
PAR_CONJ_RE = re.compile(r"(?:%s、){2,}%s(?:及|以及|与)%s" % (_PAR_ITEM, _PAR_ITEM, _PAR_ITEM))
PAR_COLON_RE = re.compile(r"[：:]\s*(?:%s、){2,}%s" % (_PAR_ITEM, _PAR_ITEM))
ABSTRACT_SUFFIX_RE = re.compile(
    r"(?:组织|链路|细节|能力|体系|机制|方案|架构|实现|逻辑|流程|模型|规范|策略|治理|"
    r"编排|闭环|保障|建设|管理|调度|控制|理念|思想|模式|边界)$")

_VERB = r"(?:执行|调用|读取|写入|解析|校验|计算|构建|生成|识别|更新|转换|过滤|合并|注入|查询|排序|导出)"
TRANSLATION_RE = re.compile(
    r"%s[^。；;]{0,14}[，、][^。；;]{0,14}%s[^。；;]{0,14}(?:再|然后|接着|随后)[^。；;]{0,14}%s"
    % (_VERB, _VERB, _VERB))

PERSON_RE = re.compile(r"我们|大家")


class Validator:
    def __init__(self, repo_root=None, ignore_style=None, style_report_only=False):
        self.errors = []
        self.warnings = []
        self.repo = os.path.abspath(repo_root) if repo_root else None
        self._file_cache = {}
        # 文风硬闸通道（独立计数，报告中单列一组）
        self.ignore_style = set(ignore_style or ())
        self.style_report_only = style_report_only
        self.style_errors = []
        self.style_warnings = []
        self.style_counts = {}
        self._style_articles = []  # 每篇文章的统计累加器

    def err(self, where, msg):
        self.errors.append("ERROR %s: %s" % (where, msg))

    def warn(self, where, msg):
        self.warnings.append("WARN  %s: %s" % (where, msg))

    def style(self, rule_id, where, msg):
        """文风硬闸上报。--ignore-style / --style-report-only 把 ERROR 降级为 WARN。"""
        level = STYLE_RULES[rule_id][0]
        if level == "ERROR" and (rule_id in self.ignore_style or self.style_report_only):
            level = "WARN"
        line = "%s [style:%s] %s: %s" % ("ERROR" if level == "ERROR" else "WARN ", rule_id, where, msg)
        if level == "ERROR":
            self.style_errors.append(line)
        else:
            self.style_warnings.append(line)
        self.style_counts[rule_id] = self.style_counts.get(rule_id, 0) + 1

    # ---------- helpers ----------
    def read_repo_file(self, rel):
        if self.repo is None:
            return None
        norm = rel.replace("\\", "/").lstrip("/")
        full = os.path.normpath(os.path.join(self.repo, norm))
        if not full.startswith(os.path.normpath(self.repo)):
            return None
        if full not in self._file_cache:
            try:
                with open(full, "r", encoding="utf-8") as f:
                    self._file_cache[full] = f.read()
            except (OSError, UnicodeDecodeError):
                self._file_cache[full] = None
        return self._file_cache[full]

    def path_exists(self, rel):
        if self.repo is None or not isinstance(rel, str) or not rel.strip():
            return True  # 无法核验时放行，由其他检查兜底
        norm = rel.replace("\\", "/").lstrip("/")
        return os.path.isfile(os.path.join(self.repo, norm))

    def check_str(self, obj, key, where, required=True, allow_empty=False):
        val = obj.get(key)
        if val is None:
            if required:
                self.err(where, "缺少必填字符串字段 \"%s\"" % key)
            return None
        if not isinstance(val, str):
            self.err(where, "字段 \"%s\" 必须是字符串" % key)
            return None
        if not allow_empty and not val.strip():
            self.err(where, "字段 \"%s\" 不能为空" % key)
        return val

    def check_str_list(self, obj, key, where, required=True, nonempty=True):
        val = obj.get(key)
        if val is None:
            if required:
                self.err(where, "缺少数组字段 \"%s\"" % key)
            return []
        if not isinstance(val, list) or any(not isinstance(x, str) for x in val):
            self.err(where, "字段 \"%s\" 必须是字符串数组" % key)
            return []
        if nonempty and len(val) == 0:
            self.err(where, "字段 \"%s\" 不能是空数组" % key)
        return val

    # 纯文本字段的 markdown 误用与 prose 非法语法检查已并入文风硬闸通道
    # （style:plaintext_markdown / style:prose_md_unsupported，ERROR 级，字段覆盖更全）。

    def path_in_repo_err(self, where, rel, label, tree_paths=None):
        if not isinstance(rel, str) or not rel.strip():
            return
        if self.repo and not self.path_exists(rel):
            self.err(where, "%s \"%s\" 在目标仓库中不存在" % (label, rel))
        if tree_paths is not None and rel not in tree_paths:
            self.warn(where, "%s \"%s\" 未收录进 fileTree，「定位源码」跳过去会落不回该文件" % (label, rel))


def collect_ids_and_articles(v, book):
    """第一遍：收集文章 id、fileTree 路径，校验分组结构。"""
    article_ids = set()
    article_where = {}
    section_ids = set()
    tree_ids = set()
    tree_paths = set()

    def take_article(art, where):
        if not isinstance(art, dict):
            v.err(where, "文章必须是对象")
            return
        aid = art.get("id")
        if not isinstance(aid, str) or not aid.strip():
            v.err(where, "文章缺少非空 \"id\"")
            return
        if aid in article_ids:
            v.err(where, "文章 id \"%s\" 重复（全局必须唯一）" % aid)
        article_ids.add(aid)
        article_where[aid] = where

    chapters = book.get("chapters")
    if not isinstance(chapters, list) or len(chapters) == 0:
        v.err("chapters", "必须是非空数组")
        chapters = []
    ch_ids = set()
    for ci, ch in enumerate(chapters):
        where = "chapters[%d]" % ci
        if not isinstance(ch, dict):
            v.err(where, "必须是对象")
            continue
        cid = ch.get("id")
        if not isinstance(cid, str) or not cid.strip():
            v.err(where, "缺少非空 id")
        elif cid in ch_ids:
            v.err(where, "chapter id \"%s\" 重复" % cid)
        else:
            ch_ids.add(cid)
        v.check_str(ch, "title", where)
        arts = ch.get("articles")
        if not isinstance(arts, list):
            v.err(where, "articles 必须是数组（可为空数组，但需配合 subGroups 有文章）")
            arts = []
        for ai, art in enumerate(arts):
            take_article(art, "%s.articles[%d]" % (where, ai))
        total = len(arts)
        sgs = ch.get("subGroups")
        if sgs is not None:
            if not isinstance(sgs, list):
                v.err(where, "subGroups 必须是数组")
            else:
                for si, sg in enumerate(sgs):
                    swhere = "%s.subGroups[%d]" % (where, si)
                    if not isinstance(sg, dict):
                        v.err(swhere, "必须是对象")
                        continue
                    v.check_str(sg, "id", swhere)
                    v.check_str(sg, "title", swhere)
                    sg_arts = sg.get("articles")
                    if not isinstance(sg_arts, list) or len(sg_arts) == 0:
                        v.err(swhere, "subGroups[].articles 必须是非空数组")
                        continue
                    for ai, art in enumerate(sg_arts):
                        take_article(art, "%s.articles[%d]" % (swhere, ai))
                        total += len(sg_arts) if ai == 0 else 0
                if total == 0:
                    v.err(where, "该章节没有任何文章（articles 与 subGroups 全空）")

    def walk_tree(nodes, where):
        if not isinstance(nodes, list):
            v.err(where, "必须是数组")
            return
        for ni, node in enumerate(nodes):
            nwhere = "%s[%d]" % (where, ni)
            if not isinstance(node, dict):
                v.err(nwhere, "必须是对象")
                continue
            nid = node.get("id")
            if not isinstance(nid, str) or not nid.strip():
                v.err(nwhere, "缺少非空 id")
            elif nid in tree_ids:
                v.err(nwhere, "fileTree 节点 id \"%s\" 重复" % nid)
            else:
                tree_ids.add(nid)
            v.check_str(node, "name", nwhere)
            path = v.check_str(node, "path", nwhere)
            if path:
                tree_paths.add(path)
            kind = node.get("kind")
            if kind not in ("directory", "file"):
                v.err(nwhere, "kind 必须是 \"directory\" 或 \"file\"")
                continue
            if kind == "directory":
                children = node.get("children")
                if not isinstance(children, list) or len(children) == 0:
                    v.warn(nwhere, "目录节点没有 children，会渲染成无法展开的死节点")
                else:
                    walk_tree(children, "%s.children" % nwhere)
            else:
                v.path_in_repo_err(nwhere, path, "文件路径")
                if node.get("role") is None:
                    v.warn(nwhere, "文件节点缺少 role（检视面板会空一栏）")
                snippet = node.get("snippet")
                if isinstance(snippet, str) and v.repo:
                    text = v.read_repo_file(path or "")
                    if text is not None and snippet not in text:
                        v.warn(nwhere, "snippet 与源文件内容不一致（应逐字复制）")
                link = node.get("linkedArticleId")
                if link is not None and link not in article_ids:
                    v.err(nwhere, "linkedArticleId \"%s\" 不是存在的文章" % link)

    ft = book.get("fileTree")
    if ft is None:
        v.err("fileTree", "缺少该字段（导入校验硬性要求数组）")
        ft = []
    walk_tree(ft, "fileTree")

    return article_ids, section_ids, tree_paths


def validate_article(v, art, where, article_ids, section_ids, tree_paths, chapter_title_map):
    v.check_str(art, "slug", where)
    v.check_str(art, "title", where)
    v.check_str(art, "viewsLabel", where)
    v.check_str(art, "scopeLabel", where)
    upd = v.check_str(art, "updatedAt", where)
    if upd and not DATE_RE.match(upd):
        v.err(where, "updatedAt 应为 YYYY-MM-DD")
    v.check_str(art, "subtitle", where, required=False)
    v.check_str(art, "leadSummary", where)
    chapter_title = art.get("chapterTitle")
    if not isinstance(chapter_title, str) or not chapter_title.strip():
        v.err(where, "缺少 chapterTitle")
    art_id = art.get("id")
    expected = chapter_title_map.get(art_id)
    if expected is not None and chapter_title != expected:
        v.err(where, "chapterTitle \"%s\" 与所属一级章节 title \"%s\" 不一致" % (chapter_title, expected))
    minutes = art.get("readingMinutes")
    if not isinstance(minutes, (int, float)) or isinstance(minutes, bool) or minutes <= 0:
        v.err(where, "readingMinutes 应为正数")

    for nav_key in ("prevArticleId", "nextArticleId"):
        ref = art.get(nav_key)
        if ref is not None and ref not in article_ids:
            v.err(where, "%s \"%s\" 不是存在的文章 id" % (nav_key, ref))

    rf = art.get("relatedFiles")
    if rf is None:
        v.err(where, "缺少 relatedFiles 字段（App 直接读取 .length，缺失会崩溃；可为空数组）")
        rf = []
    if not isinstance(rf, list):
        v.err(where, "relatedFiles 必须是数组")
    else:
        for ri, item in enumerate(rf):
            iwhere = "%s.relatedFiles[%d]" % (where, ri)
            if not isinstance(item, dict):
                v.err(iwhere, "必须是 {path, role} 对象")
                continue
            p = v.check_str(item, "path", iwhere)
            v.check_str(item, "role", iwhere)
            v.path_in_repo_err(iwhere, p, "关联文件", tree_paths)

    sections = art.get("sections")
    if not isinstance(sections, list) or len(sections) == 0:
        v.err(where, "sections 必须是非空数组")
        return
    for si, sec in enumerate(sections):
        swhere = "%s.sections[%d]" % (where, si)
        if not isinstance(sec, dict):
            v.err(swhere, "必须是对象")
            continue
        sid = sec.get("id")
        if not isinstance(sid, str) or not sid.strip():
            v.err(swhere, "section 缺少 id（会成为 DOM 锚点）")
        elif sid in section_ids:
            v.err(swhere, "section id \"%s\" 全局重复，锚点/scrollspy 会跳错位置" % sid)
        else:
            section_ids.add(sid)
        v.check_str(sec, "title", swhere)
        if sec.get("level") not in (2, 3):
            v.err(swhere, "level 只能是 2 或 3")
        blocks = sec.get("blocks")
        if not isinstance(blocks, list) or len(blocks) == 0:
            v.err(swhere, "blocks 必须是非空数组")
            continue
        for bi, blk in enumerate(blocks):
            validate_block(v, blk, "%s.blocks[%d]" % (swhere, bi), article_ids, tree_paths)


def validate_block(v, blk, where, article_ids, tree_paths):
    if not isinstance(blk, dict):
        v.err(where, "block 必须是对象")
        return
    btype = blk.get("type")
    if btype not in BLOCK_TYPES:
        v.err(where, "未知 block type \"%s\"（渲染器会静默丢弃）" % btype)
        return

    if btype == "prose":
        v.check_str_list(blk, "paragraphs", where)

    elif btype == "callout":
        if blk.get("variant") not in VARIANTS:
            v.err(where, "callout.variant 必须是 insight/warning/architecture")
        v.check_str(blk, "title", where)
        v.check_str(blk, "body", where)

    elif btype == "architecture_diagram":
        v.check_str(blk, "id", where)
        v.check_str(blk, "title", where)
        v.check_str(blk, "subtitle", where)
        v.check_str(blk, "caption", where)
        layers = blk.get("layers")
        if not isinstance(layers, list) or len(layers) == 0:
            v.err(where, "layers 必须是非空数组")
            return
        if len(layers) > 5:
            v.warn(where, "图层数 %d > 5，纵向会拉得很长" % len(layers))
        node_ids = set()
        for li, layer in enumerate(layers):
            lwhere = "%s.layers[%d]" % (where, li)
            if not isinstance(layer, dict):
                v.err(lwhere, "必须是对象")
                continue
            v.check_str(layer, "id", lwhere)
            v.check_str(layer, "label", lwhere)
            v.check_str(layer, "role", lwhere, required=False)
            nodes = layer.get("nodes")
            if not isinstance(nodes, list) or len(nodes) == 0:
                v.err(lwhere, "nodes 必须是非空数组")
                continue
            if len(nodes) > 3:
                v.warn(lwhere, "该层有 %d 个节点，网格布局超过 3 个开始拥挤" % len(nodes))
            for ni, node in enumerate(nodes):
                nwhere = "%s.nodes[%d]" % (lwhere, ni)
                if not isinstance(node, dict):
                    v.err(nwhere, "必须是对象")
                    continue
                nid = node.get("id")
                if not isinstance(nid, str) or not nid.strip():
                    v.err(nwhere, "节点缺少 id")
                    continue
                if nid in node_ids:
                    v.err(nwhere, "节点 id \"%s\" 在本图内重复" % nid)
                node_ids.add(nid)
                v.check_str(node, "title", nwhere)
                v.check_str(node, "subtitle", nwhere, required=False)
                v.check_str(node, "techTag", nwhere, required=False)
                if node.get("icon") not in ICONS:
                    v.err(nwhere, "icon \"%s\" 不在枚举内（会回退成硬盘图标）" % node.get("icon"))
                fp = node.get("filePath")
                if fp is None:
                    v.warn(nwhere, "节点没有 filePath，「定位源码」按钮不会出现")
                else:
                    v.path_in_repo_err(nwhere, fp, "filePath", tree_paths)
                tgt = node.get("targetArticleId")
                if tgt is not None and tgt not in article_ids:
                    v.err(nwhere, "targetArticleId \"%s\" 不是存在的文章" % tgt)
                off = node.get("offset")
                if off is not None and (not isinstance(off, dict) or not all(
                        isinstance(off.get(k), (int, float)) for k in ("x", "y"))):
                    v.err(nwhere, "offset 应为 {x, y} 数字")
        conns = blk.get("connections")
        if not isinstance(conns, list):
            v.err(where, "connections 必须是数组")
            return
        if len(conns) > 8:
            v.warn(where, "连线 %d 条 > 8，视觉会成蜘蛛网" % len(conns))
        for ki, conn in enumerate(conns):
            cwhere = "%s.connections[%d]" % (where, ki)
            if not isinstance(conn, dict):
                v.err(cwhere, "必须是对象")
                continue
            for side in ("from", "to"):
                ref = conn.get(side)
                if ref not in node_ids:
                    v.err(cwhere, "%s=\"%s\" 不是本图节点 id，该连线会被静默丢弃" % (side, ref))
            if conn.get("style") is not None and conn.get("style") not in STYLES:
                v.err(cwhere, "style 只能是 solid/dashed")
            label = conn.get("label")
            if isinstance(label, str) and len(label) > 10:
                v.warn(cwhere, "连线 label 超过 10 字符，96px 标签框可能截断")

    elif btype == "code_walkthrough":
        v.check_str(blk, "title", where)
        v.check_str(blk, "summary", where)
        lang = v.check_str(blk, "language", where, required=False)
        if lang is None:
            v.warn(where, "缺 language（头部标签会显示 undefined）")
        code = blk.get("code")
        if not isinstance(code, str) or not code.strip():
            v.err(where, "code 必须是非空字符串")
            return
        start_line = blk.get("startLine")
        if not isinstance(start_line, int) or isinstance(start_line, bool) or start_line < 1:
            v.err(where, "startLine 必须是 ≥1 的整数（片段首行在源文件中的真实行号）")
            start_line = None
        n_lines = len(code.split("\n"))
        if n_lines < 10:
            v.warn(where, "片段只有 %d 行（建议 12–40 行），批注价值有限" % n_lines)
        if n_lines > 40:
            v.warn(where, "片段 %d 行偏长（建议 12–40 行）" % n_lines)
        if code.endswith("\n"):
            v.warn(where, "code 末尾带换行：片段行数会多数 1 行，建议去掉")

        anns = blk.get("annotations")
        if not isinstance(anns, list) or len(anns) == 0:
            v.err(where, "annotations 必须是非空数组")
            anns = []
        ann_ids, markers = set(), set()
        for ai, ann in enumerate(anns):
            awhere = "%s.annotations[%d]" % (where, ai)
            if not isinstance(ann, dict):
                v.err(awhere, "必须是对象")
                continue
            aid = ann.get("id")
            if not isinstance(aid, str) or not aid.strip():
                v.err(awhere, "批注缺少 id")
            elif aid in ann_ids:
                v.err(awhere, "批注 id \"%s\" 在本片段内重复" % aid)
            else:
                ann_ids.add(aid)
            marker = ann.get("marker")
            if not isinstance(marker, str) or not marker:
                v.err(awhere, "缺 marker（建议 ①②③…）")
            elif marker in markers:
                v.warn(awhere, "marker \"%s\" 在本片段内重复" % marker)
            else:
                markers.add(marker)
            v.check_str(ann, "title", awhere)
            ls, le = ann.get("lineStart"), ann.get("lineEnd")
            ok = all(isinstance(x, int) and not isinstance(x, bool) for x in (ls, le))
            if not ok:
                v.err(awhere, "lineStart/lineEnd 必须是整数（源文件绝对行号坐标系）")
                continue
            if ls > le:
                v.err(awhere, "lineStart(%d) 不能大于 lineEnd(%d)" % (ls, le))
            if start_line is not None:
                lo, hi = start_line, start_line + n_lines - 1
                if ls < lo or le > hi:
                    v.err(awhere, "批注行号 L%d-%d 超出片段范围 L%d-%d（startLine=%d，片段 %d 行）"
                          % (ls, le, lo, hi, start_line, n_lines))

        fp = blk.get("filePath")
        if not isinstance(fp, str) or not fp.strip():
            v.err(where, "缺 filePath")
        else:
            v.path_in_repo_err(where, fp, "filePath", tree_paths)
            text = v.read_repo_file(fp)
            if text is not None:
                idx = text.find(code)
                if idx < 0:
                    v.err(where, "code 片段在源文件 \"%s\" 中逐字找不到——必须原样复制，不要改缩进/加省略号" % fp)
                else:
                    actual = text[:idx].count("\n") + 1
                    if start_line is not None and actual != start_line:
                        v.err(where, "startLine=%d 与片段真实起始行 L%d 不符，批注高亮会整体错位" % (start_line, actual))
                    elif start_line is None:
                        v.err(where, "片段实际起始行为 L%d" % actual)
            elif v.repo:
                v.err(where, "源文件 \"%s\" 无法读取" % fp)

    elif btype == "call_flow":
        v.check_str(blk, "title", where)
        v.check_str(blk, "trigger", where)
        steps = blk.get("steps")
        if not isinstance(steps, list) or len(steps) == 0:
            v.err(where, "steps 必须是非空数组")
            return
        nums = []
        for sti, st in enumerate(steps):
            stwhere = "%s.steps[%d]" % (where, sti)
            if not isinstance(st, dict):
                v.err(stwhere, "必须是对象")
                continue
            n = st.get("stepNumber")
            if not isinstance(n, int) or isinstance(n, bool):
                v.err(stwhere, "stepNumber 必须是整数")
            else:
                nums.append(n)
            v.check_str(st, "title", stwhere)
            v.check_str(st, "functionName", stwhere)
            v.check_str(st, "inputSummary", stwhere)
            v.check_str(st, "outputSummary", stwhere)
            fp = st.get("filePath")
            if not isinstance(fp, str) or not fp.strip():
                v.err(stwhere, "缺 filePath")
            else:
                v.path_in_repo_err(stwhere, fp, "filePath", tree_paths)
        if len(nums) != len(set(nums)):
            v.err(where, "stepNumber 有重复（步进按钮 key 冲突）")
        elif nums != list(range(1, len(nums) + 1)):
            v.err(where, "stepNumber 应从 1 连续递增，实际为 %s" % nums)

    elif btype == "comparison_table":
        v.check_str(blk, "title", where)
        headers = v.check_str_list(blk, "headers", where)
        rows = blk.get("rows")
        if not isinstance(rows, list) or len(rows) == 0:
            v.err(where, "rows 必须是非空数组")
            return
        for ri, row in enumerate(rows):
            rwhere = "%s.rows[%d]" % (where, ri)
            if not isinstance(row, list) or any(not isinstance(c, str) for c in row):
                v.err(rwhere, "每行必须是字符串数组")
                continue
            if headers and len(row) != len(headers):
                v.err(rwhere, "列数 %d 与 headers 长度 %d 不一致" % (len(row), len(headers)))

    elif btype == "file_responsibility_list":
        v.check_str(blk, "title", where)
        items = blk.get("items")
        if not isinstance(items, list) or len(items) == 0:
            v.err(where, "items 必须是非空数组")
            return
        for ii, item in enumerate(items):
            iwhere = "%s.items[%d]" % (where, ii)
            if not isinstance(item, dict):
                v.err(iwhere, "必须是对象")
                continue
            p = v.check_str(item, "path", iwhere)
            v.check_str(item, "symbol", iwhere)
            v.check_str(item, "role", iwhere)
            v.path_in_repo_err(iwhere, p, "path", tree_paths)


def validate_glossary_and_guide(v, book, tree_paths):
    gl = book.get("glossary")
    if gl is None:
        v.warn("glossary", "缺少术语表（「术语与启动」页会空）")
        gl = []
    if not isinstance(gl, list):
        v.err("glossary", "必须是数组")
    else:
        for gi, g in enumerate(gl):
            gwhere = "glossary[%d]" % gi
            if not isinstance(g, dict):
                v.err(gwhere, "必须是对象")
                continue
            v.check_str(g, "term", gwhere)
            v.check_str(g, "category", gwhere)
            sf = g.get("sourceFile")
            if sf is not None:
                v.path_in_repo_err(gwhere, sf, "sourceFile", tree_paths)

    eg = book.get("entryGuide")
    if not isinstance(eg, dict):
        v.err("entryGuide", "必须是对象 {prerequisites, setupSteps}")
        return
    v.check_str_list(eg, "prerequisites", "entryGuide", nonempty=False)
    steps = eg.get("setupSteps")
    if not isinstance(steps, list) or len(steps) == 0:
        v.err("entryGuide.setupSteps", "必须是非空数组")
        return
    for si, st in enumerate(steps):
        stwhere = "entryGuide.setupSteps[%d]" % si
        if not isinstance(st, dict):
            v.err(stwhere, "必须是对象")
            continue
        v.check_str(st, "title", stwhere)
        v.check_str(st, "command", stwhere)
        v.check_str(st, "note", stwhere, required=False)


# ==================== 文风硬闸扫描 ====================

def _norm(s):
    return re.sub(r"\s+", "", s or "").rstrip("。；;，,！!？?")


def _sent_count(s):
    return len(re.findall(r"[。！？!?]", s))


def _parallelism_hit(text):
    """冒号/顿号引导的排比，且 ≥2 项以抽象后缀结尾才命中——真实步骤枚举放行。"""
    src = strip_inline_code(text)
    m = PAR_CONJ_RE.search(src) or PAR_COLON_RE.search(src)
    if not m:
        return None
    items = [it.strip() for it in re.split(r"、|及|以及|与", m.group(0)) if it.strip()]
    abstract = [it for it in items if ABSTRACT_SUFFIX_RE.search(it) and not re.search(r"\d|[.\\]", it)]
    return m.group(0) if len(abstract) >= 2 else None


def _scan_text(v, where, text, kind, acc=None, sec_buf=None):
    """单字段文风检查。kind ∈ meta/pure/lead/ctitle/prose/body/flow_io。
    acc=文章统计累加器（None 表示书级字段）；sec_buf=本节文本收集列表。"""
    if not isinstance(text, str) or not text.strip():
        return
    t = text.strip()
    if sec_buf is not None and kind not in ("meta", "lead"):
        sec_buf.append(t)

    # 占位符残留（任何渲染字段）
    if PLACEHOLDER_RE.match(t):
        v.style("placeholder_text", where, "占位符残留「%s」——换成有信息量的真实示例" % t[:30])

    # markdown 误用：纯文本字段原样显示星号；prose/callout 只认加粗与行内代码
    if kind in ("meta", "pure", "lead", "ctitle", "flow_io"):
        if MD_MARK_RE.search(text):
            v.style("plaintext_markdown", where, "纯文本字段出现 **/` 标记，页面会原样显示星号")
    else:
        if UNSUPPORTED_MD_RE.search(text):
            v.style("prose_md_unsupported", where, "正文写了列表/标题/链接语法，渲染器按纯文本原样显示")

    # 套话与口吻（全部渲染文本）
    for rx, why in CLICHE_HARD:
        m = rx.search(text)
        if m:
            v.style("cliche_hard", where, "%s：「%s」" % (why, m.group(0)[:30]))
    for rx, why in CLICHE_SOFT:
        m = rx.search(text)
        if m:
            v.style("cliche_soft", where, "%s：「%s」" % (why, m.group(0)[:30]))
    if kind in ("prose", "body", "lead"):
        m = PERSON_RE.search(text)
        if m:
            v.style("person_plural", where, "「%s」——对读者称「你」，叙述改用无主语句" % m.group(0))

    # 抽象排比（报菜名）
    if kind in ("prose", "body", "lead", "meta"):
        hit = _parallelism_hit(text)
        if hit:
            v.style("parallelism_abstract", where,
                    "抽象名词排比「%s…」——报菜名，改写成带取舍的具体句" % hit[:24])

    # callout 标题写法
    if kind == "ctitle":
        if CALLOUT_LABEL_RE.match(t):
            v.style("callout_label", where, "callout 标题「%s」是栏目名——写成结论" % t[:24])
        elif CALLOUT_PREFIX_RE.match(t):
            v.style("cliche_soft", where, "callout 标题以栏目名开头「%s…」——直接给结论" % t[:24])

    # leadSummary 开场与长度
    if kind == "lead":
        for rx in LEAD_OPENING_ERR:
            if rx.match(t):
                v.style("lead_opening", where, "元叙述开场「%s…」——直接进入内容或场景" % t[:24])
                break
        else:
            for rx in LEAD_OPENING_WARN:
                if rx.match(t):
                    v.style("lead_opening", where, "开场偏套路「%s…」" % t[:24])
                    break
        if len(t) < 15:
            v.style("lead_length", where, "导读只有 %d 字，一句钩子应给出悬念或结论" % len(t))
        elif len(t) > 90:
            v.style("lead_length", where, "导读 %d 字偏长，压到一句钩子" % len(t))

    if kind in ("prose", "body"):
        # 加粗：只给术语/数字用
        no_code = strip_inline_code(text)
        bolds = BOLD_RE.findall(no_code)
        plain_len = max(1, len(re.sub(r"[*`\s]", "", no_code)))
        bold_len = sum(len(b) for b in bolds)
        for b in bolds:
            if re.search(r"[。！？；;]", b) or len(b) >= 28:
                v.style("bold_sentence", where, "整句加粗「%s…」——只给关键术语或数字加粗" % b[:16])
        if bold_len * 2 > plain_len:
            v.style("bold_density", where, "加粗占正文一半以上，星号会淹没重点")
        elif len(bolds) >= 3:
            v.style("bold_density", where, "本段 %d 处加粗，只留最关键的 1–2 处" % len(bolds))
        # 流水账复述
        m = TRANSLATION_RE.search(no_code)
        if m:
            v.style("translation_chain", where,
                    "流水账「%s…」——讲动机与后果，别按调用顺序复述" % m.group(0)[:26])
        # 锚点统计（≥35 字的段落）
        if acc is not None and len(re.sub(r"\s", "", t)) >= 35:
            acc["prose_total"] += 1
            if not ANCHOR_RE.search(text):
                acc["prose_missing"] += 1
                v.style("prose_anchor", where, "本段没有任何锚点（行内代码/数字/文件名/符号名）——补一个或删段")

    # call_flow IO 空洞
    if kind == "flow_io":
        n = _norm(t)
        if n in FLOW_GENERIC or FLOW_GENERIC_RE.match(n):
            v.style("flow_io_generic", where, "「%s」是空话——写状态形态，如「Header tenant-id=1」" % t[:24])
        elif len(n) < 5:
            v.style("flow_io_short", where, "「%s」太短，写值形态" % t[:24])
        elif not FLOW_SIGNAL_RE.search(t):
            v.style("flow_io_short", where, "没有具体信号（数字/符号/值形态）——写状态快照")

    # callout 正文长度
    if kind == "body" and (_sent_count(t) > 4 or len(t) > 200):
        v.style("callout_long", where, "callout 正文 %d 字/%d 句——压到 3 句以内" % (len(t), _sent_count(t)))

    # 文章级积累
    if acc is not None:
        if re.search(r"\d", text):
            acc["numeric"] = True
        if TRADEOFF_RE.search(text):
            acc["tradeoff"] = True


def _scan_block(v, blk, where, acc, sec_buf):
    if not isinstance(blk, dict):
        return
    btype = blk.get("type")
    if btype == "prose":
        for pi, p in enumerate(blk.get("paragraphs") or []):
            _scan_text(v, "%s.paragraphs[%d]" % (where, pi), p, "prose", acc, sec_buf)
    elif btype == "callout":
        _scan_text(v, where + ".title", blk.get("title"), "ctitle", acc, sec_buf)
        _scan_text(v, where + ".body", blk.get("body"), "body", acc, sec_buf)
    elif btype == "architecture_diagram":
        for key in ("title", "subtitle", "caption"):
            _scan_text(v, "%s.%s" % (where, key), blk.get(key), "pure", acc, sec_buf)
        for li, layer in enumerate(blk.get("layers") or []):
            if not isinstance(layer, dict):
                continue
            lwhere = "%s.layers[%d]" % (where, li)
            for key in ("label", "role"):
                _scan_text(v, "%s.%s" % (lwhere, key), layer.get(key), "pure", acc, sec_buf)
            for ni, node in enumerate(layer.get("nodes") or []):
                if not isinstance(node, dict):
                    continue
                nwhere = "%s.nodes[%d]" % (lwhere, ni)
                for key in ("title", "subtitle", "techTag", "responsibility"):
                    _scan_text(v, "%s.%s" % (nwhere, key), node.get(key), "pure", acc, sec_buf)
        for ki, conn in enumerate(blk.get("connections") or []):
            if isinstance(conn, dict):
                _scan_text(v, "%s.connections[%d].label" % (where, ki), conn.get("label"), "pure", acc, sec_buf)
    elif btype == "code_walkthrough":
        _scan_text(v, where + ".title", blk.get("title"), "pure", acc, sec_buf)
        _scan_text(v, where + ".summary", blk.get("summary"), "pure", acc, sec_buf)
        for ai, ann in enumerate(blk.get("annotations") or []):
            if isinstance(ann, dict):
                awhere = "%s.annotations[%d]" % (where, ai)
                _scan_text(v, awhere + ".title", ann.get("title"), "pure", acc, sec_buf)
                _scan_text(v, awhere + ".explanation", ann.get("explanation"), "pure", acc, sec_buf)
    elif btype == "call_flow":
        for key in ("title", "trigger"):
            _scan_text(v, "%s.%s" % (where, key), blk.get(key), "pure", acc, sec_buf)
        for sti, st in enumerate(blk.get("steps") or []):
            if not isinstance(st, dict):
                continue
            stwhere = "%s.steps[%d]" % (where, sti)
            _scan_text(v, stwhere + ".title", st.get("title"), "pure", acc, sec_buf)
            _scan_text(v, stwhere + ".functionName", st.get("functionName"), "pure", acc, sec_buf)
            _scan_text(v, stwhere + ".description", st.get("description"), "pure", acc, sec_buf)
            for io in ("inputSummary", "outputSummary"):
                _scan_text(v, "%s.%s" % (stwhere, io), st.get(io), "flow_io", acc, sec_buf)
            if _norm(st.get("inputSummary")) and _norm(st.get("inputSummary")) == _norm(st.get("outputSummary")):
                v.style("flow_io_generic", stwhere, "input 与 output 相同——这一步没有状态变化")
    elif btype == "comparison_table":
        _scan_text(v, where + ".title", blk.get("title"), "pure", acc, sec_buf)
        for hi, h in enumerate(blk.get("headers") or []):
            _scan_text(v, "%s.headers[%d]" % (where, hi), h, "pure", acc, sec_buf)
        for ri, row in enumerate(blk.get("rows") or []):
            if isinstance(row, list):
                for ci, cell in enumerate(row):
                    _scan_text(v, "%s.rows[%d][%d]" % (where, ri, ci), cell, "pure", acc, sec_buf)
    elif btype == "file_responsibility_list":
        _scan_text(v, where + ".title", blk.get("title"), "pure", acc, sec_buf)
        for ii, item in enumerate(blk.get("items") or []):
            if isinstance(item, dict):
                iwhere = "%s.items[%d]" % (where, ii)
                for key in ("symbol", "role", "keyDetail"):
                    _scan_text(v, "%s.%s" % (iwhere, key), item.get(key), "pure", acc, sec_buf)


def _scan_article(v, art):
    aid = art.get("id") or "?"
    where = "article[%s]" % aid
    acc = {"prose_total": 0, "prose_missing": 0, "tradeoff": False, "numeric": False}
    v._style_articles.append(acc)
    for key in ("title", "subtitle", "viewsLabel", "scopeLabel", "chapterTitle"):
        _scan_text(v, "%s.%s" % (where, key), art.get(key), "pure", acc)
    _scan_text(v, where + ".leadSummary", art.get("leadSummary"), "lead", acc)
    for ri, rf in enumerate(art.get("relatedFiles") or []):
        if isinstance(rf, dict):
            _scan_text(v, "%s.relatedFiles[%d].role" % (where, ri), rf.get("role"), "pure", acc)
    for si, sec in enumerate(art.get("sections") or []):
        if not isinstance(sec, dict):
            continue
        swhere = "%s.sections[%d]" % (where, si)
        sec_buf = []
        _scan_text(v, swhere + ".title", sec.get("title"), "pure", acc, sec_buf)
        for bi, blk in enumerate(sec.get("blocks") or []):
            _scan_block(v, blk, "%s.blocks[%d]" % (swhere, bi), acc, sec_buf)
        joined = " ".join(sec_buf)
        has_walkthrough = any(isinstance(b, dict) and b.get("type") == "code_walkthrough"
                              for b in sec.get("blocks") or [])
        if not has_walkthrough and len(re.sub(r"\s", "", joined)) >= 20 and not ANCHOR_RE.search(joined):
            v.style("section_anchor", swhere, "本节全部文字没有锚点（文件/符号/数字）")
    if not acc["tradeoff"]:
        v.style("tradeoff_missing", where, "通篇没有代价/取舍/失败场景的表述")
    if not acc["numeric"] and '"startLine"' not in json.dumps(art, ensure_ascii=False):
        v.style("numeric_missing", where, "全文没有数字字面量，也没有 code_walkthrough 行号")


def style_scan_book(v, book):
    summary = book.get("summary")
    if isinstance(summary, str):
        if SUMMARY_MARKETING_RE.match(summary.strip()):
            v.style("summary_marketing", "root.summary",
                    "全书导读写成「面向…掌握…」导语——直接说这本书拆开哪几条主路径")
        _scan_text(v, "root.summary", summary, "meta")
    for key in ("title", "subtitle"):
        _scan_text(v, "root." + key, book.get(key), "pure")

    for ch in book.get("chapters") or []:
        if not isinstance(ch, dict):
            continue
        _scan_text(v, "chapter[%s].title" % ch.get("id"), ch.get("title"), "pure")
        arts = list(ch.get("articles") or [])
        for sg in ch.get("subGroups") or []:
            if isinstance(sg, dict):
                _scan_text(v, "subGroup[%s].title" % sg.get("id"), sg.get("title"), "pure")
                arts += list(sg.get("articles") or [])
        for art in arts:
            if isinstance(art, dict):
                _scan_article(v, art)

    def walk_tree(nodes, where):
        for ni, node in enumerate(nodes or []):
            if not isinstance(node, dict):
                continue
            nwhere = "%s[%d]" % (where, ni)
            for key in ("name", "role", "summary"):
                _scan_text(v, "%s.%s" % (nwhere, key), node.get(key), "pure")
            walk_tree(node.get("children"), "%s.children" % nwhere)

    walk_tree(book.get("fileTree"), "fileTree")

    for gi, g in enumerate(book.get("glossary") or []):
        if isinstance(g, dict):
            for key in ("term", "category", "definition"):
                _scan_text(v, "glossary[%d].%s" % (gi, key), g.get(key), "pure")

    eg = book.get("entryGuide")
    if isinstance(eg, dict):
        for si, st in enumerate(eg.get("setupSteps") or []):
            if isinstance(st, dict):
                _scan_text(v, "entryGuide.setupSteps[%d].title" % si, st.get("title"), "pure")
                _scan_text(v, "entryGuide.setupSteps[%d].note" % si, st.get("note"), "pure")

    # —— 书级反向指标：防止「躲过黑名单写成空话」 ——
    total = sum(a["prose_total"] for a in v._style_articles)
    missing = sum(a["prose_missing"] for a in v._style_articles)
    if total >= 6 and missing * 2 > total:
        v.style("anchor_ratio", "book",
                "长段落 %d 个里 %d 个没有锚点（>50%%）——先补具体对象，再谈风格" % (total, missing))
    n = len(v._style_articles)
    with_tradeoff = sum(1 for a in v._style_articles if a["tradeoff"])
    if n >= 3 and with_tradeoff * 2 < n:
        v.style("tradeoff_ratio", "book",
                "%d 篇文章只有 %d 篇出现取舍/代价/失败场景——整本在报菜名" % (n, with_tradeoff))


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="ProjectBook JSON 校验器（结构 + 文风双闸）")
    ap.add_argument("json_path", nargs="?", help="待校验的 ProjectBook JSON")
    ap.add_argument("--repo", help="目标仓库根目录（启用路径与行号真实性校验）")
    ap.add_argument("--ignore-style", default="", metavar="规则ID[,规则ID…]",
                    help="把指定文风规则的 ERROR 降级为 WARN（仅限确属误报，本次运行有效）")
    ap.add_argument("--style-report-only", action="store_true",
                    help="所有文风 ERROR 降级为 WARN——仅用于对既有书卷做基线标定，非常规交付方式")
    ap.add_argument("--list-style-rules", action="store_true", help="列出文风硬闸规则表")
    args = ap.parse_args()

    if args.list_style_rules:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
        for rid, (lv, desc) in sorted(STYLE_RULES.items(), key=lambda kv: (kv[1][0], kv[0])):
            print("%-22s %-5s %s" % (rid, lv, desc))
        sys.exit(0)

    if not args.json_path:
        ap.error("缺少 json_path（--list-style-rules 除外）")

    ignore_style = {x.strip() for x in args.ignore_style.split(",") if x.strip()}
    unknown = ignore_style - set(STYLE_RULES)
    if unknown:
        print("ERROR --ignore-style 含未知规则 ID：%s（--list-style-rules 查看合法 ID）"
              % "、".join(sorted(unknown)))
        sys.exit(2)

    try:
        with open(args.json_path, "r", encoding="utf-8") as f:
            raw = f.read()
    except OSError as e:
        print("ERROR 无法读取文件: %s" % e)
        sys.exit(1)
    try:
        book = json.loads(raw)
    except json.JSONDecodeError as e:
        print("ERROR JSON 语法错误: %s（必须无注释、无尾逗号的严格 JSON，// 与 /* */ 注释都不允许）" % e)
        sys.exit(1)
    if not isinstance(book, dict):
        print("ERROR 根节点必须是对象")
        sys.exit(1)

    v = Validator(args.repo, ignore_style=ignore_style, style_report_only=args.style_report_only)

    # 根字段
    for key in ("id", "title", "repoName", "summary"):
        v.check_str(book, key, "root")
    for key in ("slug", "subtitle", "license"):
        v.check_str(book, key, "root", required=False)
        if book.get(key) is None:
            v.warn("root", "建议补充 \"%s\"" % key)
    if book.get("schemaVersion") != "1.0.0":
        v.warn("root", "schemaVersion 应为 \"1.0.0\"")
    upd = book.get("updatedAt")
    if not (isinstance(upd, str) and DATE_RE.match(upd)):
        v.err("root", "updatedAt 应为 YYYY-MM-DD")
    v.check_str_list(book, "languageStack", "root")
    qm = book.get("quickMetrics")
    if not isinstance(qm, dict):
        v.err("quickMetrics", "必须是对象")
    else:
        for key in ("filesAnalyzed", "coreModules", "readingTimeMinutes"):
            val = qm.get(key)
            if not isinstance(val, (int, float)) or isinstance(val, bool) or val <= 0:
                v.err("quickMetrics.%s" % key, "应为正数")
        v.check_str_list(qm, "entryPoints", "quickMetrics", nonempty=False)
        eps = qm.get("entryPoints") or []
        if v.repo:
            for ep in eps:
                if not v.path_exists(ep):
                    v.err("quickMetrics.entryPoints", "\"%s\" 在目标仓库中不存在" % ep)

    # 两遍校验：先收 id/路径，再查交叉引用
    article_ids, section_ids, tree_paths = collect_ids_and_articles(v, book)

    chapter_title_map = {}
    ordered = []
    for ch in book.get("chapters") or []:
        if not isinstance(ch, dict):
            continue
        for art in ch.get("articles") or []:
            if isinstance(art, dict) and art.get("id"):
                chapter_title_map[art["id"]] = ch.get("title")
                ordered.append((art, "chapters[\"%s\"].articles" % ch.get("id")))
        for sg in ch.get("subGroups") or []:
            if isinstance(sg, dict):
                for art in sg.get("articles") or []:
                    if isinstance(art, dict) and art.get("id"):
                        chapter_title_map[art["id"]] = ch.get("title")
                        ordered.append((art, "subGroup[\"%s\"].articles" % sg.get("id")))

    for art, loc in ordered:
        validate_article(v, art, "%s[\"%s\"]" % (loc, art.get("id")),
                         article_ids, section_ids, tree_paths, chapter_title_map)

    validate_glossary_and_guide(v, book, tree_paths)

    # 文风硬闸（独立通道，不依赖 --repo）
    style_scan_book(v, book)

    # 阅读时长一致性
    if isinstance(qm, dict):
        total = sum(a.get("readingMinutes", 0) for a, _ in ordered
                    if isinstance(a.get("readingMinutes"), (int, float)))
        claimed = qm.get("readingTimeMinutes")
        if isinstance(claimed, (int, float)) and total and abs(claimed - total) > 2:
            v.warn("quickMetrics.readingTimeMinutes",
                   "声明 %s 分钟，但各文章之和为 %d 分钟（侧栏两个数字会打架）" % (claimed, total))

    # 统计摘要
    n_blocks = {}
    for art, _ in ordered:
        for sec in art.get("sections") or []:
            for blk in sec.get("blocks") or []:
                t = blk.get("type", "?") if isinstance(blk, dict) else "?"
                n_blocks[t] = n_blocks.get(t, 0) + 1
    print("—— 校验摘要 ——")
    print("章节 %d · 文章 %d · 正文块 %s · fileTree 文件若干 · 交叉引用 %d 篇文章"
          % (len(book.get("chapters") or []), len(ordered),
             ", ".join("%s×%d" % kv for kv in sorted(n_blocks.items())) or "无",
             len(article_ids)))
    print("—— 结构问题 ——")
    if not v.errors and not v.warnings:
        print("无")
    for w in v.warnings:
        print(w)
    for e in v.errors:
        print(e)
    print("—— 文风闸 ——")
    if v.style_report_only:
        print("（--style-report-only：本次全部文风 ERROR 已降级为 WARN，不阻断）")
    if ignore_style:
        for rid in sorted(ignore_style):
            if v.style_counts.get(rid):
                print("（%s 已被 --ignore-style 降级为 WARN，本次 %d 条）" % (rid, v.style_counts[rid]))
    if not v.style_errors and not v.style_warnings:
        print("无")
    for line in v.style_errors:
        print(line)
    for line in v.style_warnings:
        print(line)
    print("=" * 46)
    n_se, n_sw = len(v.style_errors), len(v.style_warnings)
    counts_str = ", ".join("%s×%d" % kv for kv in sorted(v.style_counts.items())) or "无"
    print("结构: ERROR %d · WARN %d　｜　文风: ERROR %d · WARN %d（%s）"
          % (len(v.errors), len(v.warnings), n_se, n_sw, counts_str))
    if v.errors or v.style_errors:
        print("✗ 未通过：%d 个 ERROR（结构 %d / 文风 %d），%d 个 WARN。"
              % (len(v.errors) + n_se, len(v.errors), n_se, len(v.warnings) + n_sw))
        if n_se:
            print("  文风 ERROR 请改写原句，不要靠删小节绕过——校验器还按 anchor_ratio/tradeoff_ratio 反查信息密度。")
        print("  逐条修复后重新运行（--list-style-rules 查规则，--ignore-style 仅用于确属误报）。")
        sys.exit(1)
    print("✓ 校验通过（结构 WARN %d + 文风 WARN %d，建议逐条过目）" % (len(v.warnings), n_sw))
    sys.exit(0)


if __name__ == "__main__":
    main()
