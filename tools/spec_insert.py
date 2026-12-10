#!/usr/bin/env python
# -*- coding: utf-8 -*-
r"""
spec_insert.py —— 在既有专利说明书 docx 上「原位插入段落」，保持图片、分节、页眉与原有样式不变

为什么不能用 python-docx 重建文档：
  律师稿/初稿里通常含内嵌附图（word/media/*.jpeg）、5 个分节（摘要/摘要附图/权利要求书/说明书/说明书附图）、
  页眉与页码域。python-docx 从零新建会把图片、分节、页眉全部丢掉。本工具的做法是
  复制「样板段」的 <w:p> 元素（连同 pPr/rPr），清空其 run，再填入新文字，插到锚点段落之后。

用法：
  1) 先 dump 看结构：
       python spec_insert.py dump <源.docx>
  2) 写一个 JSON 指令文件，再按指令执行：
       python spec_insert.py run <源.docx> <指令.json> -o <目标.docx>

指令 JSON 格式（数组，按顺序执行）：
[
  {"op": "set_text",  "match": "^本实用新型提供了", "text": "新的摘要……"},
  {"op": "replace",   "match": "双锥罐（1）的的左侧", "old": "的的", "new": "的"},
  {"op": "delete_range", "from": "^实施例1：", "to": "^对于本领域技术人员而言"},
  {"op": "insert_after", "match": "^本实用新型的技术方案是：$",
     "donor": "^本实用新型的技术方案是：$", "paras": ["第一段", "第二段"]},
  {"op": "insert_title_after", "match": "^上述档位并非固定不变", "text": "有益效果",
     "donor": "^背景技术$", "paras": ["……"]}
]

要点：
  - match / from / to / donor 都是**对段落纯文本的正则**（re.search，只用第一处命中）。
  - insert_after 的 donor 是取格式的样板段；不给则用 match 命中的那段本身。
  - insert_title_after 额外插一个小标题段（15pt 加粗、无首行缩进），用于「有益效果」「变型与替代方案」这类分节。
  - 新段统一设为：宋体 eastAsia（rPr 必须带 w:eastAsia 才会生效）、小四 12pt、首行缩进 2 字符、1.5 倍行距
    （行距与缩进继承样板段，不另写）。
  - 脚本会自动关闭 docDefaults 的自动中西文间距（autoSpaceDE/DN=0），否则「双锥罐1」「2601」会被撑开成带空格。

安全：不改源文件，只写 -o 指定的目标文件。保存后请跑 spec_audit.py 与 WPS 渲染复核。
"""
import copy
import json
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    import docx
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
except ImportError:
    sys.exit("缺少 python-docx：请用 DSH 自带 python 运行，或 pip install python-docx")

BODY_SZ = "24"    # 小四
TITLE_SZ = "30"   # 15pt


def ptext(el):
    return "".join(n.text or "" for n in el.iter(qn("w:t")))


def iter_pars(body):
    for el in list(body):
        if el.tag == qn("w:p"):
            yield el


def find_par(body, pattern, label=""):
    rx = re.compile(pattern)
    for el in iter_pars(body):
        if rx.search(ptext(el)):
            return el
    raise SystemExit(f'找不到锚点段落：{label or pattern}')


def find_all(body, pattern):
    rx = re.compile(pattern)
    return [el for el in iter_pars(body) if rx.search(ptext(el))]


def clear_runs(p_el):
    for r in p_el.findall(qn("w:r")):
        p_el.remove(r)
    for tag in ("w:bookmarkStart", "w:bookmarkEnd", "w:hyperlink"):
        for e in p_el.findall(qn(tag)):
            p_el.remove(e)


def ensure_ppr(p_el):
    pPr = p_el.find(qn("w:pPr"))
    if pPr is None:
        pPr = OxmlElement("w:pPr")
        p_el.insert(0, pPr)
    return pPr


def make_run(text, title=False):
    r = OxmlElement("w:r")
    rPr = OxmlElement("w:rPr")
    rf = OxmlElement("w:rFonts")
    rf.set(qn("w:hint"), "eastAsia")
    rf.set(qn("w:eastAsia"), "宋体")
    rf.set(qn("w:ascii"), "Times New Roman")
    rf.set(qn("w:hAnsi"), "Times New Roman")
    rPr.append(rf)
    if title:
        rPr.append(OxmlElement("w:b"))
    for tag in ("w:sz", "w:szCs"):
        e = OxmlElement(tag)
        e.set(qn("w:val"), TITLE_SZ if title else BODY_SZ)
        rPr.append(e)
    lang = OxmlElement("w:lang")
    lang.set(qn("w:val"), "en-US")
    lang.set(qn("w:eastAsia"), "zh-CN")
    rPr.append(lang)
    r.append(rPr)
    t = OxmlElement("w:t")
    t.text = text
    t.set(qn("xml:space"), "preserve")
    r.append(t)
    return r


def make_par(donor_p, text, title=False):
    new = copy.deepcopy(donor_p)
    clear_runs(new)
    pPr = ensure_ppr(new)
    ind = pPr.find(qn("w:ind"))
    if title:
        if ind is not None:
            pPr.remove(ind)
        for tag in ("w:sz", "w:szCs"):
            e = pPr.find(qn(tag))
            if e is not None:
                pPr.remove(e)
    else:
        if ind is None:
            ind = OxmlElement("w:ind")
            pPr.append(ind)
        ind.set(qn("w:firstLine"), "480")
        ind.set(qn("w:firstLineChars"), "200")
    new.append(make_run(text, title))
    return new


def insert_after(anchor, elems):
    cur = anchor
    for e in elems:
        cur.addnext(e)
        cur = e
    return cur


def disable_autospace(d):
    dd = d.styles.element.find(qn("w:docDefaults"))
    if dd is None:
        return
    pprd = dd.find(qn("w:pPrDefault"))
    if pprd is None:
        pprd = OxmlElement("w:pPrDefault")
        dd.append(pprd)
    ppr = pprd.find(qn("w:pPr"))
    if ppr is None:
        ppr = OxmlElement("w:pPr")
        pprd.append(ppr)
    for tag in ("w:autoSpaceDE", "w:autoSpaceDN"):
        e = ppr.find(qn(tag))
        if e is None:
            e = OxmlElement(tag)
            ppr.append(e)
        e.set(qn("w:val"), "0")


def op_set_text(body, spec, d):
    el = find_par(body, spec["match"], spec.get("label"))
    for r in el.findall(qn("w:r")):
        el.remove(r)
    el.append(make_run(spec["text"]))
    return 1


def op_replace(body, spec, d):
    el = find_par(body, spec["match"], spec.get("label"))
    txt = ptext(el)
    if spec["old"] not in txt:
        print(f'  [跳过] 未找到待替换串：{spec["old"]}')
        return 0
    new_txt = txt.replace(spec["old"], spec["new"])
    for r in el.findall(qn("w:r")):
        el.remove(r)
    el.append(make_run(new_txt))
    return 1


def op_delete_range(body, spec, d):
    start = find_par(body, spec["from"], spec.get("label"))
    stop = find_par(body, spec["to"], spec.get("label"))
    n = 0
    cur = start
    while cur is not None and cur is not stop:
        nxt = cur.getnext()
        cur.getparent().remove(cur)
        n += 1
        cur = nxt
    return n


def op_insert_after(body, spec, d):
    anchor = find_par(body, spec["match"], spec.get("label"))
    donor = find_par(body, spec["donor"], "donor") if spec.get("donor") else anchor
    insert_after(anchor, [make_par(donor, t) for t in spec["paras"]])
    return len(spec["paras"])


def op_insert_title_after(body, spec, d):
    anchor = find_par(body, spec["match"], spec.get("label"))
    donor = find_par(body, spec["donor"], "donor") if spec.get("donor") else anchor
    seq = [make_par(donor, spec["text"], title=True)]
    seq += [make_par(donor, t) for t in spec.get("paras", [])]
    insert_after(anchor, seq)
    return len(seq)


OPS = {
    "set_text": op_set_text,
    "replace": op_replace,
    "delete_range": op_delete_range,
    "insert_after": op_insert_after,
    "insert_title_after": op_insert_title_after,
}


def cmd_dump(path):
    d = docx.Document(path)
    print(f"paras={len(d.paragraphs)} tables={len(d.tables)} "
          f"sections={len(d.sections)} inline_shapes={len(d.inline_shapes)}")
    for i, s in enumerate(d.sections):
        hdr = s.header.paragraphs[0].text if s.header.paragraphs else ""
        print(f"  section[{i}] header={hdr!r}")
    print("-" * 60)
    for i, p in enumerate(d.paragraphs):
        print(f"[{i}] {p.text}")


def cmd_run(src, spec_path, out):
    with open(spec_path, encoding="utf-8") as f:
        specs = json.load(f)
    d = docx.Document(src)
    body = d.element.body
    disable_autospace(d)
    for k, spec in enumerate(specs):
        op = spec["op"]
        if op not in OPS:
            raise SystemExit(f"未知指令 op={op}")
        n = OPS[op](body, spec, d)
        print(f"  [{k+1}] {op} -> {n} 段")
    d.save(out)
    print(f"已保存：{out}")


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    mode = argv[1]
    if mode == "dump":
        cmd_dump(argv[2])
        return 0
    if mode == "run":
        if len(argv) < 6 or argv[4] != "-o":
            print("用法：spec_insert.py run <源.docx> <指令.json> -o <目标.docx>")
            return 2
        cmd_run(argv[2], argv[3], argv[5])
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
