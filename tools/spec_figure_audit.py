#!/usr/bin/env python
# -*- coding: utf-8 -*-
r"""
spec_figure_audit.py —— 专利 docx 的内嵌附图结构、图号与文字引用审计

检查的是可机械复核的部分，不替代看图：
  F1 图片引用链：w:drawing、a:blip 的关系 ID 是否存在、目标媒体是否存在、图片能否解码；
  F2 图纸顺序：附图区有图必有顺次图名「图N」，编号从 1 连续且与图片一一对应；
  F3 图文对应：附图说明的「图N为/是……」与实际图名一致；具体实施方式里的
     「如图N所示」不得引用不存在的图；
  F4 交付形态：内嵌图片是否纯黑白/灰度、是否可能失真、嵌入物理尺寸下的有效分辨率。
     这些是提示项；是否满足案件模板的线宽、视图方向、标号落点，仍须目检与几何核对。

用法：
  python spec_figure_audit.py <文件.docx> [--json] [--quiet]

退出码：0 = 无硬错误；1 = 有结构/图号错误；2 = 文件无法读取或参数错误。
注意：本工具只看 OOXML 与像素格式，不识别图中画的是什么，更不会自动判断标号指向对不对。
"""
import io
import json
import posixpath
import re
import sys
import zipfile
from collections import Counter
from xml.etree import ElementTree as ET

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except AttributeError:
    pass

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CAPTION = re.compile(r"^图\s*(\d+)\s*$")
DESCRIPTION = re.compile(r"图\s*(\d+)\s*(?:为|是)")
REFERENCE = re.compile(r"如图\s*(\d+)\s*所示")
EMU_PER_INCH = 914400.0


def paragraph_text(el):
    return "".join(n.text or "" for n in el.iter(W + "t")).strip()


def load_docx(path):
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        document = ET.fromstring(z.read("word/document.xml"))
        rels_xml = ET.fromstring(z.read("word/_rels/document.xml.rels"))
        media = {n: z.read(n) for n in names if n.startswith("word/media/")}
    rels, duplicate_ids = {}, []
    for rel in rels_xml:
        rid = rel.get("Id")
        if rid in rels:
            duplicate_ids.append(rid)
        target = rel.get("Target", "")
        if rel.get("TargetMode") == "External":
            continue
        part = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("word", target))
        rels[rid] = part
    return document, rels, duplicate_ids, media, names


def inspect_image(data, pil):
    """返回 (mode, size, warnings)；仅提示像素格式，不把未识图说成已审图。"""
    warnings = []
    if pil is None:
        return None, None, ["未安装 Pillow，跳过像素格式/分辨率检查（不代表通过）"]
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as img:
            mode, size = img.mode, img.size
            img.load()
            if mode == "1":
                pass
            elif mode == "L":
                lo, hi = img.getextrema()
                if lo >= 250:
                    warnings.append("图片近乎全白，待核是否空白图")
                elif lo > 0 or hi < 255:
                    warnings.append("灰度图未压到纯黑白，待核是否仅为抗锯齿")
            else:
                rgb = img.convert("RGB")
                colors = rgb.getcolors(maxcolors=16_000_000)
                if colors is None:
                    warnings.append("图片颜色/灰阶过多，疑似截图或照片，须核是否为黑白线条图")
                else:
                    bad = sum(n for n, (r, g, b) in colors if not (r == g == b and r in (0, 255)))
                    if bad:
                        warnings.append(f"含 {bad} 个非纯黑白像素，疑似截图、灰阶或彩色，须人工确认")
            return mode, size, warnings
    except Exception as exc:
        return None, None, [f"图片无法解码：{exc}"]


def audit(path):
    document, rels, dup_rels, media, names = load_docx(path)
    paras = list(document.iter(W + "p"))
    texts = [paragraph_text(p) for p in paras]
    errors, warnings, info = [], [], []
    if dup_rels:
        errors.append(f"关系文件中存在重复 Id：{sorted(set(dup_rels))}")

    drawings = []
    for pi, p in enumerate(paras):
        for drawing in p.findall(".//" + W + "drawing"):
            drawings.append((pi, drawing))
            nblip = len(drawing.findall(".//" + A + "blip"))
            if nblip != 1:
                errors.append(f"第 {pi + 1} 段的绘图对象含 {nblip} 个图片引用，应为 1 个；待核是否组合图或缺失图片")

    drawing_indices = {pi for pi, _ in drawings}
    # 专利模板的「说明书附图」通常是末节页眉文字，不在正文段落里。
    # 因而用最后一个分节符定位正式附图区：其后的图为正式附图，之前的图为前置图（通常为摘要附图）。
    section_breaks = []
    for i, paragraph in enumerate(paras):
        ppr = paragraph.find(W + "pPr")
        if ppr is not None and ppr.find(W + "sectPr") is not None:
            section_breaks.append(i)
    drawings_start = section_breaks[-1] if section_breaks else None
    if drawings_start is None:
        warnings.append("未识别到分节符，按有无独立图名区分正式附图与前置图")
    desc_head = next((i for i, t in enumerate(texts) if t == "附图说明"), None)
    emb_head = next((i for i, t in enumerate(texts) if t == "具体实施方式"), None)
    desc_scope = texts[desc_head + 1:emb_head if emb_head is not None else len(texts)] if desc_head is not None else []

    described = {}
    for t in desc_scope:
        for m in DESCRIPTION.finditer(t):
            num = int(m.group(1))
            if num in described:
                errors.append(f"附图说明重复描述图{num}")
            described[num] = t
    if not described:
        warnings.append("未在「附图说明」识别到『图N为/是……』，跳过图文描述数量对照")

    # 关联每个图片段落到其后、下一张图之前的顺次图名。
    used_caption_indices = set()
    figures = []
    pil = None
    try:
        import PIL  # noqa: F401
        pil = PIL
    except ImportError:
        warnings.append("未安装 Pillow，跳过全部图片像素检查")
    for pi, drawing in drawings:
        in_drawings_area = drawings_start is not None and pi > drawings_start
        cap_num, cap_idx = None, None
        m = CAPTION.match(texts[pi])
        if m:
            cap_num, cap_idx = int(m.group(1)), pi
        else:
            for j in range(pi + 1, len(paras)):
                if j in drawing_indices:
                    break
                m = CAPTION.match(texts[j])
                if m:
                    cap_num, cap_idx = int(m.group(1)), j
                    break
                if texts[j] and in_drawings_area and j > pi + 2:
                    break
        if cap_idx is not None:
            used_caption_indices.add(cap_idx)
        if in_drawings_area and cap_num is None:
            errors.append(f"第 {pi + 1} 段附图之后未找到独立图名『图N』")
        blips = drawing.findall(".//" + A + "blip")
        embed = blips[0].get(R + "embed") if blips else None
        target = rels.get(embed) if embed else None
        if embed and not target:
            errors.append(f"第 {pi + 1} 段图片关系 {embed} 无对应媒体目标")
        if target and target not in names:
            errors.append(f"第 {pi + 1} 段图片媒体不存在：{target}")
        fig = {"paragraph": pi + 1, "caption": cap_num, "relationship": embed, "media": target}
        if target in media:
            mode, size, iwarn = inspect_image(media[target], pil)
            ext = drawing.find(".//" + WP + "extent")
            fig.update({"mode": mode, "pixels": list(size) if size else None})
            for msg in iwarn:
                warnings.append(f"图{cap_num if cap_num else '（摘要/无图名）'}：{msg}")
            if size:
                fig["pixels_per_inch"] = []
                if ext is not None and ext.get("cx") and ext.get("cy"):
                    cx, cy = int(ext.get("cx")), int(ext.get("cy"))
                    dpi_x, dpi_y = size[0] * EMU_PER_INCH / cx, size[1] * EMU_PER_INCH / cy
                    fig["pixels_per_inch"] = [round(dpi_x, 1), round(dpi_y, 1)]
                    if min(dpi_x, dpi_y) < 150:
                        warnings.append(f"图{cap_num if cap_num else '（摘要/无图名）'}：有效分辨率约 {min(dpi_x, dpi_y):.0f} ppi，低于 150 ppi")
                    expected = size[0] / size[1]
                    actual = cx / cy
                    if abs(actual / expected - 1) > 0.02:
                        warnings.append(f"图{cap_num if cap_num else '（摘要/无图名）'}：嵌入宽高比与原图偏差 {abs(actual / expected - 1):.1%}，待核是否拉伸")
                else:
                    warnings.append(f"图{cap_num if cap_num else '（摘要/无图名）'}：未读到嵌入尺寸 extent")
        figures.append(fig)

    if drawings_start is not None:
        formal = [f for f in figures if f["paragraph"] - 1 > drawings_start]
    else:
        formal = [f for f in figures if f["caption"] is not None]
    caps = [f["caption"] for f in formal]
    if not figures:
        errors.append("文档未发现内嵌图片；专利文件若仅提交引用文件而未嵌入，不得误判为图文对应已过")
    dup_caps = [n for n, c in Counter(caps).items() if c > 1]
    if dup_caps:
        errors.append(f"正式附图区图名重复：{sorted(dup_caps)}")
    if formal and all(c is not None for c in caps):
        nums = [int(n) for n in caps]
        if nums != list(range(1, len(nums) + 1)):
            errors.append(f"正式附图应按图1…图N顺序排列，实际为：{nums}")
    actual_nums = set(c for c in caps if c is not None) | {int(c) for c in caps if isinstance(c, str) and c.isdigit()}
    if described:
        for n in sorted(set(described) - actual_nums):
            errors.append(f"附图说明列了图{n}，正式附图区却没有对应图名")
        for n in sorted(actual_nums - set(described)):
            errors.append(f"正式附图区有图{n}，附图说明未描述")

    emb_text = "\n".join(texts[emb_head + 1:]) if emb_head is not None else ""
    refs = {int(m.group(1)) for m in REFERENCE.finditer(emb_text)}
    for n in sorted(refs - set(described) - actual_nums):
        errors.append(f"具体实施方式引用『如图{n}所示』，但没有该图的描述或图名")
    for n in sorted(actual_nums - refs):
        warnings.append(f"图{n}未见『如图{n}所示』字面引用；如使用范围引用或仅作摘要附图，请人工确认")
    if not REFERENCE.search(emb_text):
        warnings.append("未在具体实施方式识别到『如图N所示』；引用格式可能不同（如范围引用），请人工确认")

    info.append(f"内嵌绘图对象 {len(drawings)} 个，其中末节正式附图区 {len(formal)} 幅；前置图 {len(drawings) - len(formal)} 幅")
    info.append(f"媒体部件 {len(media)} 个；附图说明 {len(described)} 条；具体实施方式字面引用编号 {sorted(refs)}")
    info.append("本工具只校结构、图号、引用链与像素格式；标号落点、隐藏线、剖面是否真实切开、线宽与版面均需看图/几何验证")
    return {"file": path, "figures": figures, "errors": errors, "warnings": warnings, "info": info}


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0 if len(argv) >= 2 else 2
    path = argv[1]
    try:
        result = audit(path)
    except Exception as exc:
        print(f"附图审计失败：{type(exc).__name__}: {exc}")
        return 2
    if "--json" in argv:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"文件：{path}")
        if "--quiet" not in argv:
            for line in result["info"]:
                print(f"[信息] {line}")
            for fig in result["figures"]:
                label = f"图{fig['caption']}" if fig["caption"] is not None else "摘要或前置图"
                extra = f" {fig['pixels'][0]}×{fig['pixels'][1]}px mode={fig['mode']}" if fig.get("pixels") else ""
                dpi = f" {min(fig['pixels_per_inch']):.0f}ppi" if fig.get("pixels_per_inch") else ""
                print(f"  {label}: 段{fig['paragraph']} {fig['relationship']} → {fig['media']}{extra}{dpi}")
        for msg in result["warnings"]:
            print(f"[待核] {msg}")
        for msg in result["errors"]:
            print(f"[错误] {msg}")
        print(f"错误 {len(result['errors'])} 项，待核 {len(result['warnings'])} 项")
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
