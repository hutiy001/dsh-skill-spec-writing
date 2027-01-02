# -*- coding: utf-8 -*-
"""docx_export.py -- 将撰写稿生成正式 DOCX 交付件（权利要求书/说明书/摘要）。

用法:
  python docx_export.py <case_dir> [--claims 02_work/claims-v1.md] [--spec 02_work/spec-v1.md]

输出: <case>/03_deliverables/ 下
  权利要求书.docx / 说明书.docx / 说明书摘要.docx
格式: 宋体小四(12pt)、1.5倍行距、段前段后 0、两端对齐；标题黑体。
规范说明: 本工具只做排版转换，不代表内容已通过审查；内容须先经 spec_audit 通过。
"""
import argparse
import json
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.shared import Pt


def _set_font(run, name="宋体", size=12, bold=False):
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    r = run._element.rPr
    if r is not None:
        rFonts = r.find(
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rFonts")
        if rFonts is None:
            from docx.oxml.ns import qn
            rFonts = r.makeelement(qn("w:rFonts"), {})
            r.append(rFonts)
        for attr in ("w:ascii", "w:hAnsi", "w:eastAsia"):
            rFonts.set(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}" +
                attr.split(":")[1], name)


def _para(doc, text, *, bold=False, font="宋体", size=12, align=None,
          indent_first=False, line_spacing=1.5):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    pf.line_spacing = line_spacing
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    if align == "center":
        pf.alignment = WD_ALIGN_PARAGRAPH.CENTER
    else:
        pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    if indent_first:
        pf.first_line_indent = Pt(size * 2)
    run = p.add_run(text)
    _set_font(run, name=font, size=size, bold=bold)
    return p


def _strip_heading(line):
    return re.sub(r"^#+\s*", "", line).strip()


def build_claims_doc(lines):
    doc = Document()
    _para(doc, "权利要求书", bold=True, font="黑体", size=16, align="center")
    for ln in lines[1:]:
        t = ln.strip()
        if not t:
            continue
        _para(doc, t, indent_first=False)
    return doc


def build_spec_doc(lines):
    doc = Document()
    # 第一个一级标题 = 说明书名称页标题
    body = [ln for ln in lines]
    started = False
    for ln in body:
        t = ln.rstrip()
        if not t.strip():
            continue
        if t.startswith("# ") and not started:
            _para(doc, _strip_heading(t), bold=True, font="黑体", size=16,
                  align="center")
            started = True
        elif t.startswith("### "):
            _para(doc, _strip_heading(t), bold=True, font="黑体", size=13)
        elif t.startswith("## "):
            _para(doc, _strip_heading(t), bold=True, font="黑体", size=14)
        elif t.startswith("# "):
            _para(doc, _strip_heading(t), bold=True, font="黑体", size=16,
                  align="center")
        else:
            _para(doc, t.strip(), indent_first=True)
    return doc


def build_abstract_doc(lines):
    doc = Document()
    _para(doc, "说明书摘要", bold=True, font="黑体", size=16, align="center")
    for ln in lines[1:]:
        t = ln.strip()
        if not t:
            continue
        _para(doc, t, indent_first=True)
    return doc


def split_sections(spec_text):
    """从 spec-v1.md 中切出说明书正文与摘要两部分。"""
    m = re.search(r"^# 说明书摘要\s*$", spec_text, re.M)
    if m:
        return spec_text[:m.start()].rstrip(), spec_text[m.end():].strip()
    return spec_text, ""


def main(argv=None):
    ap = argparse.ArgumentParser(prog="docx_export.py")
    ap.add_argument("case_dir")
    ap.add_argument("--claims", default="02_work/claims-v1.md")
    ap.add_argument("--spec", default="02_work/spec-v1.md")
    ap.add_argument("--stdout-json", action="store_true")
    ns = ap.parse_args(argv)
    case = Path(ns.case_dir)
    claims_path = case / ns.claims
    spec_path = case / ns.spec
    for p in (claims_path, spec_path):
        if not p.is_file():
            print(f"ERROR: 文件不存在: {p}")
            return 2
    claims_text = claims_path.read_text(encoding="utf-8")
    spec_text = spec_path.read_text(encoding="utf-8")
    spec_body, abstract_body = split_sections(spec_text)
    if not abstract_body:
        print("ERROR: 说明书文件中未找到 '# 说明书摘要' 分节")
        return 2
    out_dir = case / "03_deliverables"
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        "权利要求书.docx": build_claims_doc(claims_text.splitlines()),
        "说明书.docx": build_spec_doc(spec_body.splitlines()),
        "说明书摘要.docx": build_abstract_doc(abstract_body.splitlines()),
    }
    result = {}
    for name, doc in outputs.items():
        path = out_dir / name
        doc.save(str(path))
        result[name] = str(path)
    if ns.stdout_json:
        print(json.dumps({"outputs": result}, ensure_ascii=False))
    else:
        for name, path in result.items():
            print(f"PASS: 已生成 {path}")
    print("说明: 本工具仅做排版转换，不代表内容已通过审查")
    return 0


if __name__ == "__main__":
    sys.exit(main())
