#!/usr/bin/env python
# -*- coding: utf-8 -*-
r"""
spec_audit.py —— 专利说明书/权利要求书 标号规则与形式一致性审计（机械可判部分）

针对四类高频形式错误：
  R1 三区段标号规则  权利要求＝名称（1）带括号；说明书＝名称1 不带括号；发明内容/优点＝纯名词不带数字
  R2 附图标记一致性  名称+号码 与「图中，1、xx，2、yy……」清单逐项对撞，报同号异名/同名异号
  R3 遗漏与残留     清单里有而正文未用、正文用了而清单没有、形近错字（的的/在在/U形U型/第二支架）
  R4 名词统一       按标准名词表全文扫描异称，同一构件全文只准一种叫法
  R5 权项形式       权利要求总数≤10、编号连续、所引权项存在且为在前项

用法：
  python spec_audit.py <文件.docx|md> [--json] [--quiet] [--terms <对照表.json>]

  区段自动识别：靠小标题「技术领域/背景技术/实用新型内容|发明内容/附图说明/具体实施方式/权利要求」定位；
  识别不到时可用 --claims "1. " --embodiment "实施例" 手工指定分段特征。

名词对照表 JSON：
  {"canonical_terms": ["标准名词1"], "aliases": {"异称": "标准名词"}}
  查找顺序：--terms 指定文件 > docx 同目录「名词对照表.json」> 脚本同目录 terms.json

退出码：0 = 无硬错误；1 = 有硬错误（同号异名、标号规则违规、名词不统一等）
"""
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CN_NUM = "一二三四五六七八九十"

# ---------------- 读文本 + 切区段 ----------------

HEAD_TECH = re.compile(r"^技术领域$")
HEAD_BG = re.compile(r"^背景技术$")
HEAD_SUM = re.compile(r"^(实用新型内容|发明内容)$")
HEAD_FIG = re.compile(r"^附图说明$")
HEAD_EMB = re.compile(r"^具体实施方式$")
HEAD_CLAIM = re.compile(r"^权利要求书$")


def load_paras(path):
    if path.lower().endswith(".docx"):
        from docx import Document
        d = Document(path)
        paras = [p.text for p in d.paragraphs]
        meta = {
            "inline_shapes": len(d.inline_shapes),
            "sections": len(d.sections),
        }
        return paras, meta
    with open(path, encoding="utf-8", errors="ignore") as f:
        return [ln.rstrip("\n") for ln in f], {}


def split_sections(paras):
    """按小标题把段落切成 {区段名: [(idx, text)]}。返回 dict 与标题索引。"""
    heads = {}
    for i, t in enumerate(paras):
        s = t.strip()
        for name, rx in (("技术领域", HEAD_TECH), ("背景技术", HEAD_BG), ("发明内容", HEAD_SUM),
                         ("附图说明", HEAD_FIG), ("具体实施方式", HEAD_EMB), ("权利要求书", HEAD_CLAIM)):
            if rx.match(s) and name not in heads:
                heads[name] = i
    order = sorted(heads.items(), key=lambda kv: kv[1])
    secs = {}
    for k, (name, start) in enumerate(order):
        end = order[k + 1][1] if k + 1 < len(order) else len(paras)
        secs[name] = [(i, paras[i]) for i in range(start + 1, end)]
    # 标题之前的段落视为权利要求（很多稿子把权利要求放在最前，无「权利要求书」标题）
    if "权利要求书" not in secs:
        first = order[0][1] if order else len(paras)
        secs["权利要求书"] = [(i, paras[i]) for i in range(0, first)]
    return secs, heads


# ---------------- 附图标记清单 ----------------

def parse_mark_list(text):
    """解析「图中，1、双锥罐，2、中空夹层，……2601、一级限流孔。」→ {名称: 号码}"""
    body = re.split(r"图中[，,]", text, maxsplit=1)
    if len(body) < 2:
        return {}
    body = body[1]
    items = {}
    for seg in re.split(r"[，,]", body):
        seg = seg.strip().rstrip("。.；;")
        m = re.match(r"^(\d+)\s*、\s*(\S.*)$", seg)
        if m:
            items[m.group(2).strip()] = m.group(1)
    return items


# ---------------- 检查项 ----------------

# 「图1」「实施例1」「权利要求1」「（1）」以及带单位的数值都不是部件标号
UNIT_CHARS = set("度℃％%分秒时天年月日个次转倍兆帕帕米克吨升毫厘微纳摄约至~～")
SKIP_PREFIX = ("图", "例", "第", "权利要求", "权利要求书")


def is_component_numeral(text, m):
    """判断这次号码命中是不是真正的附图标记，而不是图号/权项号/工艺数值。"""
    st, en = m.start(), m.end()
    num = m.group(0)
    prev = text[:st].rstrip()
    nxt = text[en:en + 1]
    # 行首编号「1. 」「2、」
    if re.match(r"^\s*$", prev):
        return False
    if prev.endswith((".", "、", "．")) and re.match(r"^\s*$", prev[:-1]):
        return False
    # 括号序号「（1）」
    if prev.endswith(("（", "(")):
        head = prev[:-1].rstrip()
        if head == "" or head.endswith(("图", "例", "权利要求")):
            return False
        # 「名称（1）」才可能是标号
        return bool(re.search(r"[\u4e00-\u9fa5]{2}$", head)) and nxt not in UNIT_CHARS
    # 图号 / 实施例号 / 权项号
    if any(prev.endswith(p) for p in SKIP_PREFIX):
        return False
    # 带单位的数值：40℃、45摄氏度、15分钟
    if nxt and nxt in UNIT_CHARS:
        return False
    # 号码前必须有 2 个以上汉字才算「名称+号码」
    return bool(re.search(r"[\u4e00-\u9fa5]{2}$", prev))


def check_mark_consistency(items, scope):
    """R2：名称+号码 与清单对撞"""
    errs = []
    if not items:
        return [("SKIP", "未找到附图标记清单（「图中，1、…」段），跳过 R2")]
    # (1) 名称后紧跟的号码必须与清单一致
    for name, num in sorted(items.items(), key=lambda kv: -len(kv[0])):
        pat = re.escape(name) + r"[（(]?(\d{2,4})[)）]?"
        for idx, text in scope:
            for m in re.finditer(pat, text):
                got = m.group(1)
                if got != num:
                    errs.append(("E", f"同号异名 R2: 第{idx}段「{name}」应为 {num}，实为 {got}"))
    # (2) 反查：号码前的名称必须在清单里
    names_by_num = {}
    for n, num in items.items():
        names_by_num.setdefault(num, []).append(n)
    for idx, text in scope:
        if re.match(r"^图中[，,]", text.strip()):
            continue
        for num, names in names_by_num.items():
            for m in re.finditer(r"(?<![\d.])" + num + r"(?![\d])", text):
                if not is_component_numeral(text, m):
                    continue
                st = m.start()
                probe = text[:st].rstrip()
                if probe.endswith(("（", "(")):
                    probe = probe[:-1].rstrip()
                if any(probe.endswith(n) for n in names):
                    continue
                ctx = text[max(0, st - 12):st + len(num) + 4].strip()
                errs.append(("E", f"孤立号码 R2: 第{idx}段 号码 {num} 前未构成合法名称（…{ctx}…）"))
    # 清单里有、正文未用
    used = set()
    for _, text in scope:
        for n, num in items.items():
            if re.search(re.escape(n) + r"[（(]?" + num + r"(?![\d])", text) or \
               re.search(r"(?<![\d.])" + num + r"(?![\d])", text):
                used.add(num)
    for n, num in items.items():
        if num not in used:
            errs.append(("W", f"未引用 R2: 清单中 {num}、{n} 未在正文出现"))
    return errs


def check_claim_marks(claim_scope):
    """R1-a：权利要求里的部件必须写成 名称（号码）"""
    errs = []
    for idx, text in claim_scope:
        # 找到「名称＋裸数字」而非「名称（数字）」的情况
        for m in re.finditer(r"([\u4e00-\u9fa5]{2,10})(\d{2,4})(?![\d）)])", text):
            name, num = m.group(1), m.group(2)
            if name[-2:] in ("本实", "权利") or name.endswith(("例", "图")):
                continue
            ctx = text[max(0, m.start() - 10):m.end() + 6]
            errs.append(("E", f"标号规则 R1: 权利要求第{idx}段「{name}{num}」应为「{name}（{num}）」（…{ctx}…）"))
    return errs


def check_embodiment_marks(emb_scope):
    """R1-b：实施例不得出现 名称（号码） 的括号形式（「（1）（2）」序号与「图1」不算）"""
    errs = []
    for idx, text in emb_scope:
        for m in re.finditer(r"([\u4e00-\u9fa5]{2,10})\s*[（(](\d{1,4})[)）]", text):
            name, num = m.group(1), m.group(2)
            # 「实施例1」「图1」「（1）序号」这类不算
            if name.endswith(("图", "例", "第")):
                continue
            if name in ("序号",):
                continue
            errs.append(("E", f"标号规则 R1: 实施例第{idx}段「{name}（{num}）」应去掉括号，"
                              f"写作「{name}{num}」"))
    return errs


def check_summary_no_number(sum_scope):
    """R1-c：发明内容/有益效果不得带数字标号（「（1）」序号除外）"""
    errs = []
    for idx, text in sum_scope:
        t = re.sub(r"^[（(]\d+[)）]", "", text.strip())
        for m in re.finditer(r"([\u4e00-\u9fa5]{2,10})(\d{1,4})", t):
            name, num = m.group(1), m.group(2)
            if name.endswith(("图", "例", "第")):
                continue
            errs.append(("E", f"标号规则 R1: 发明内容/优点第{idx}段出现标号「{name}{num}」"))
    return errs


TYPO_PAIRS = [
    ("的的", "的的（叠字）"),
    ("在在", "在在（叠字）"),
    ("U形", "U形/应为 U型"),
    ("第二支架", "第二支架（与右机架同号异名）"),
    ("第一机架", "第一机架（应为左机架）"),
    ("第二机架", "第二机架（应为右机架）"),
    ("所属权利要求", "所属权利要求（应为「如权利要求」）"),
]


def check_typos(scope):
    errs = []
    for idx, text in scope:
        for bad, note in TYPO_PAIRS:
            if bad in text:
                errs.append(("E", f"形近/异名 R3: 第{idx}段命中「{bad}」——{note}"))
    return errs


def load_terms(path, explicit=None):
    """加载名词对照表。--terms > docx 同目录名词对照表.json > 脚本目录 terms.json。"""
    candidates = []
    if explicit:
        candidates.append(explicit)
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(path)), "名词对照表.json"))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "terms.json"))
    for p in candidates:
        if not p or not os.path.isfile(p):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            print(f"[警告] 名词对照表 {p} 读取失败：{e}", file=sys.stderr)
            continue
        return data, p
    return {}, None


def check_terms(scope, terms, terms_path):
    """R4：名词统一——全文只准一种叫法。
    terms['aliases'] = {'异称': '标准名'}：命中异称即报 E。
    terms['canonical_terms'] = ['标准名']：概略扫描字首相同、长度相近的可疑变体，报 W 人工确认。
    """
    errs = []
    if not terms:
        return errs
    aliases = terms.get("aliases") or {}
    canonicals = terms.get("canonical_terms") or []

    for idx, text in scope:
        for bad, good in sorted(aliases.items(), key=lambda kv: -len(kv[0])):
            pat = re.escape(bad) + r"(?![\u4e00-\u9fa5])"
            for m in re.finditer(pat, text):
                ctx = text[max(0, m.start() - 12):m.end() + 12]
                errs.append(("E", f"名词统一 R4: 第{idx}段「{bad}」应写「{good}」（…{ctx}…）"))

    # 概略待核：同一段里出现「标准名词去掉末尾 1-2 字」的短称，常常是漏写前缀（如「靶板」缺「标定」）
    for idx, text in scope:
        for c in canonicals:
            if len(c) < 3 or c not in text:
                continue
            for cut in (2, 1):
                short = c[:-cut]
                if len(short) < 2:
                    continue
                # 短称独立出现（前后不是汉字，且不是标准词本身的一部分）
                if re.search(r"(?<![\u4e00-\u9fa5])" + re.escape(short) + r"(?![\u4e00-\u9fa5])", text):
                    errs.append(("W", f"名词待核 R4: 第{idx}段出现「{short}」，标准全称为「{c}」，"
                                      f"若指同一构件应补全全称"))
                    break
    return errs


def check_absolute(scope):
    """绝对化效果词（说明书禁用「最佳/唯一/完美」）"""
    words = ["最佳", "唯一", "完美", "最优", "绝对", "百分之百", "零误差"]
    errs = []
    for idx, text in scope:
        for w in words:
            if w in text:
                errs.append(("W", f"绝对化 R3: 第{idx}段出现「{w}」"))
    return errs


def check_abstract(paras, heads):
    """摘要 ≤300 字，且技术问题须与发明内容一致"""
    errs = []
    first = heads.get("权利要求书", len(paras))
    cand = [t for i, t in enumerate(paras[:first]) if t.strip().startswith("本实用新型提供")]
    if not cand:
        errs.append(("SKIP", "未找到摘要段（以「本实用新型提供」开头），跳过摘要字数检查"))
        return errs
    n = len(cand[0])
    errs.append(("I", f"摘要字数：{n}" + ("（超 300 字上限！）" if n > 300 else "（合规）")))
    if n > 300:
        errs.append(("E", f"摘要超长：{n} 字，上限 300"))
    return errs


def check_quote(paras):
    """中文引号必须全角"""
    errs = []
    for i, t in enumerate(paras):
        if '"' in t:
            errs.append(("E", f"引号 R3: 第{i}段出现 ASCII 直引号，须改全角“”"))
    return errs


def check_claims(claim_scope, marks=None):
    """R5：供交付前形式自检，不代替必要技术特征与保护范围的实质审阅。"""
    errs = []
    items = []
    for idx, text in claim_scope:
        m = re.match(r"^\s*(\d+)[.．]\s*(\S.*)$", text.strip())
        if m:
            items.append((int(m.group(1)), idx, m.group(2)))
        elif items and text.strip() and not items[-1][2].rstrip().endswith("。"):
            n, start, prev = items[-1]
            items[-1] = (n, start, prev + text.strip())
    if not items:
        return [("W", "权项形式 R5: 未识别到「1. …」形式的编号权利要求，项数与引用未自动核对")]
    nums = [num for num, _, _ in items]
    if nums != list(range(1, len(nums) + 1)):
        errs.append(("E", f"权项形式 R5: 权利要求编号应为1…{len(nums)}连续且不重复，实为{nums}"))
    if len(nums) > 10:
        errs.append(("E", f"权项形式 R5: 权利要求共{len(nums)}项，超过10项上限；合并同一改进链或删去非必要从权后重查"))
    else:
        errs.append(("I", f"权项形式 R5: 权利要求共{len(nums)}项（≤10）"))
    multi, available, first = set(), {}, {}
    for num, idx, text in items:
        refs = set()
        m = re.match(r"(?:如|根据|依照|按照)?权利要求([^。；：，]{0,100}?)(?:所述|的|，|：|$)", text)
        if m:
            expr = m.group(1)
            refs = {int(x) for x in re.findall(r"[0-9]+", expr)}
            for lo, hi in re.findall(r"([0-9]+)\s*(?:至|到|[-—～~])\s*([0-9]+)", expr):
                if int(lo) >= int(hi):
                    errs.append(("E", f"权项形式 R6: 权利要求{num}引用范围倒置或重复"))
                refs.update(range(int(lo), min(int(hi),len(items)+1)))
            if not refs:
                errs.append(("E", f"权项形式 R5: 权利要求{num}引用表述无项号"))
            for ref in sorted(refs):
                if ref <= 0 or ref >= num:
                    errs.append(("E", f"权项形式 R5: 权利要求{num}引用权利要求{ref}，所引项不存在或不是在前项"))
                elif ref not in nums:
                    errs.append(("E", f"权项形式 R5: 权利要求{num}引用的权利要求{ref}不存在"))
            if len(refs)>1:
                if refs & multi:
                    errs.append(("E", f"权项形式 R6: 多项从属权利要求{num}引用多项从属权利要求{sorted(refs & multi)}"))
                if not re.search(r"任[意何]?一|或|择一",expr):
                    errs.append(("W", f"权项形式 R6: 权利要求{num}请核对是否择一引用"))
                multi.add(num)
        elif "权利要求" in text[:45]:
            errs.append(("W", f"权项形式 R6: 权利要求{num}引用格式需人工解析"))
        # 只有所有可选路径都提供的标号，才能直接继承。
        seen = set.intersection(*(available.get(r,set()) for r in refs)) if refs else set()
        for mark in re.finditer(r"[（(]([0-9]+)[）)]", text):
            key = mark.group(1)
            if key in seen:
                continue
            prefix = text[:mark.start()]
            names = [name for name, val in (marks or {}).items() if str(val)==key]
            definite = (any(prefix.endswith(det+name) for name in names for det in ("所述","上述","该"))
                        if names else re.search(r"(?:所述|上述|该)(?![^，；。]*设有)[\u4e00-\u9fff]{1,14}$",prefix))
            if definite:
                errs.append(("W",f"引用基础 R6: 权利要求{num}首次指代标号{key}，请核查本项前文及每条祖先路径是否已有该对象"))
            if key in first:
                errs.append(("W",f"部件身份 R6: 权利要求{first[key]}和{num}分别引入标号{key}，请按安装位置和配合对象核实是否需分名分号"))
            first.setdefault(key,num)
            seen.add(key)
        available[num] = seen
    return errs


# ---------------- 主流程 ----------------

def run(path, as_json=False, quiet=False):
    paras, meta = load_paras(path)
    secs, heads = split_sections(paras)
    claim_scope = secs.get("权利要求书", [])
    emb_scope = secs.get("具体实施方式", [])
    sum_scope = secs.get("发明内容", [])
    all_scope = list(enumerate(paras))

    mark_text = None
    for _, t in secs.get("附图说明", []):
        if re.match(r"^图中[，,]", t.strip()):
            mark_text = t
            break
    items = parse_mark_list(mark_text) if mark_text else {}

    results = []
    results += check_mark_consistency(items, all_scope)
    results += check_claim_marks(claim_scope)
    results += check_embodiment_marks(emb_scope)
    results += check_summary_no_number(sum_scope)
    results += check_typos(all_scope)
    terms, terms_path = load_terms(path, explicit=EXPLICIT_TERMS)
    if terms_path:
        results += check_terms(all_scope, terms, terms_path)
    else:
        results += [("SKIP", "未找到名词对照表（terms.json / 名词对照表.json），跳过 R4 名词统一检查")]
    results += check_absolute(all_scope)
    results += check_abstract(paras, heads)
    results += check_quote(paras)
    results += check_claims(claim_scope, items)

    errs = [r for r in results if r[0] == "E"]
    warns = [r for r in results if r[0] == "W"]

    if as_json:
        print(json.dumps({
            "file": path,
            "meta": meta,
            "sections": {k: len(v) for k, v in secs.items()},
            "mark_items": len(items),
            "errors": [m for _, m in errs],
            "warnings": [m for _, m in warns],
            "info": [m for k, m in results if k in ("I", "SKIP")],
        }, ensure_ascii=False, indent=2))
    else:
        print(f"文件：{path}")
        if meta:
            print(f"  内嵌图 {meta.get('inline_shapes')} 张，分节 {meta.get('sections')} 个")
        print(f"  区段：{ {k: len(v) for k, v in secs.items()} }")
        print(f"  附图标记清单：{len(items)} 条")
        print(f"  名词对照表：{terms_path or '未找到'}")
        print("-" * 60)
        for k, m in results:
            tag = {"E": "错误", "W": "待核", "I": "信息", "SKIP": "跳过"}[k]
            if quiet and k in ("I", "SKIP"):
                continue
            print(f"[{tag}] {m}")
        print("-" * 60)
        print(f"错误 {len(errs)} 项，待核 {len(warns)} 项")

    return 1 if errs else 0


EXPLICIT_TERMS = None


def main(argv):
    global EXPLICIT_TERMS
    if len(argv) < 2:
        print(__doc__)
        return 2
    path = argv[1]
    if "--terms" in argv:
        i = argv.index("--terms")
        if i + 1 >= len(argv):
            print("--terms 后需跟对照表 JSON 路径")
            return 2
        EXPLICIT_TERMS = os.path.abspath(argv[i + 1])
        if not os.path.isfile(EXPLICIT_TERMS):
            print(f"名词对照表不存在：{EXPLICIT_TERMS}")
            return 2
    return run(path, as_json="--json" in argv, quiet="--quiet" in argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
