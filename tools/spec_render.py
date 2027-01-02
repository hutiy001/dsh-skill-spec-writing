#!/usr/bin/env python
# -*- coding: utf-8 -*-
r"""
spec_render.py —— 用本机 WPS 渲染 docx 并做交付前复核

做三件事：
  1. 调 KWPS COM 打开并 Save，再导出 PDF（这一步同时验证文档在 WPS 里能正常打开，不会弹修复框）；
  2. 用 pymupdf（不可用时回退 pypdf）逐页检查有无乱码方框（U+FFFD / □）与页数；
  3. 打印每页首行，便于核对分节与页码域（说明书摘要/摘要附图/权利要求书/说明书/说明书附图）。

用法：
  python spec_render.py <文件.docx> [-o 预览.pdf] [--keep]

  --keep  保留 PDF（默认渲染完即删，只在复核需要时保留）

依赖：Windows + 本机已装 WPS（ProgID: KWPS.Application），以及 pymupdf 或 pypdf
至少一个。两个 PDF 解析后端都没有时退出码为 2，不能把“跳过复核”当作通过。
"""
import os
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PS = r"""
$ErrorActionPreference = "Stop"
$src = "{src}"
$pdf = "{pdf}"
$wps = New-Object -ComObject KWPS.Application
try {{
    $wps.Visible = $false
    $wps.DisplayAlerts = 0
    $doc = $wps.Documents.Open($src)
    $doc.Save()
    $doc.ExportAsFixedFormat($pdf, 17)
    $doc.Close(0)
    Write-Output "RENDER_OK"
}} finally {{
    $wps.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($wps) | Out-Null
}}
"""


def render(src, pdf):
    script = PS.format(src=src.replace('"', '`"'), pdf=pdf.replace('"', '`"'))
    # 中文 Windows 上 text=True 默认按 GBK 解码 PowerShell 输出，遇 UTF-8 字节会
    # 在 reader 线程抛 UnicodeDecodeError 崩溃（DEF-007）；显式 utf-8 + replace。
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if "RENDER_OK" not in (r.stdout or ""):
        print("WPS 渲染失败：")
        print((r.stdout or "") + (r.stderr or ""))
        return False
    if not os.path.isfile(pdf) or os.path.getsize(pdf) == 0:
        print(f"WPS 报告导出成功，但未生成非空 PDF：{pdf}")
        return False
    return True


def check_pdf(pdf, quiet=False):
    """返回报告 dict；无可用解析后端返回 None。不要用成功退出码掩盖未复核。"""
    backend = ""
    math_glyphs = 0
    try:
        import pymupdf
        with pymupdf.open(pdf) as doc:
            pages = [page.get_text() for page in doc]
            # DEF-008: 原生 OMML 公式在 WPS 导出的 PDF 中由 CambriaMath 绘制，
            # pymupdf 文本抽取会把数学符号映射为 U+FFFD，这是已知误报而非真乱码。
            # 按 span 字体排除数学字体后再判乱码，正文乱码绝不豁免。
            bad = []
            for i, page in enumerate(doc):
                page_bad = False
                for block in page.get_text("dict").get("blocks", []):
                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            text = span.get("text", "")
                            hits = text.count("\ufffd") + text.count("\u25a1")
                            if not hits:
                                continue
                            if "math" in span.get("font", "").lower():
                                math_glyphs += hits
                            else:
                                page_bad = True
                if page_bad:
                    bad.append(i + 1)
        backend = "pymupdf"
    except ImportError:
        try:
            from pypdf import PdfReader
        except ImportError:
            print("PDF 内容复核未完成：pymupdf 与 pypdf 均不可用；这不代表文档通过。")
            return None
        pages = [page.extract_text() or "" for page in PdfReader(pdf).pages]
        backend = "pypdf"
        bad = [i + 1 for i, t in enumerate(pages)
               if "\ufffd" in t or "\u25a1" in t]
    if not pages:
        raise RuntimeError("PDF 没有可读页面，无法完成内容复核")
    print(f"PDF 文本复核后端：{backend}")
    print(f"页数：{len(pages)}")
    if math_glyphs:
        print(f"数学字体 OMML 符号误报已排除：{math_glyphs} 处（须目检公式渲染）")
    if bad:
        print(f"乱码/方框所在页：{bad}")
    else:
        print("乱码检查：通过（正文无 U+FFFD / □）")
    if not quiet:
        for i, text in enumerate(pages):
            head = text.strip().splitlines()
            first = " / ".join(head[:2]) if head else ""
            print(f"  p{i+1}: {first[:60]}")
    return {"backend": backend, "pages": len(pages), "bad_pages": bad}


def main(argv):
    # DEF-007：--help/无参/非 docx 一律在使用前拒绝，不许启动 WPS COM。
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 2
    src = os.path.abspath(argv[1])
    if not src.lower().endswith(".docx") or not os.path.isfile(src):
        print(f"ERROR: 参数须为存在的 .docx 文件，收到：{argv[1]}")
        return 2
    out = None
    if "-o" in argv:
        out = os.path.abspath(argv[argv.index("-o") + 1])
    keep = "--keep" in argv
    pdf = out or os.path.splitext(src)[0] + ".check.pdf"

    if not render(src, pdf):
        return 1
    try:
        report = check_pdf(pdf, quiet="--quiet" in argv)
    except Exception as exc:
        print(f"PDF 内容复核失败：{exc}")
        report = None
    if not keep and out is None:
        try:
            os.remove(pdf)
        except OSError:
            pass
    if report is None:
        return 2
    return 1 if report["bad_pages"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
