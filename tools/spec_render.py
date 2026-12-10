#!/usr/bin/env python
# -*- coding: utf-8 -*-
r"""
spec_render.py —— 用本机 WPS 渲染 docx 并做交付前复核

做三件事：
  1. 调 KWPS COM 打开并 Save，再导出 PDF（这一步同时验证文档在 WPS 里能正常打开，不会弹修复框）；
  2. 用 pymupdf 逐页检查有无乱码方框（U+FFFD / □）与页数；
  3. 打印每页首行，便于核对分节与页码域（说明书摘要/摘要附图/权利要求书/说明书/说明书附图）。

用法：
  python spec_render.py <文件.docx> [-o 预览.pdf] [--keep]

  --keep  保留 PDF（默认渲染完即删，只在复核需要时保留）

依赖：Windows + 本机已装 WPS（ProgID: KWPS.Application）、pymupdf。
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
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                       capture_output=True, text=True)
    if "RENDER_OK" not in (r.stdout or ""):
        print("WPS 渲染失败：")
        print((r.stdout or "") + (r.stderr or ""))
        return False
    return True


def check_pdf(pdf, quiet=False):
    try:
        import pymupdf
    except ImportError:
        print("（未安装 pymupdf，跳过 PDF 内容复核）")
        return 0
    doc = pymupdf.open(pdf)
    bad = []
    for i, page in enumerate(doc):
        t = page.get_text()
        if "\ufffd" in t or "\u25a1" in t:
            bad.append(i + 1)
    print(f"页数：{len(doc)}")
    if bad:
        print(f"乱码/方框所在页：{bad}")
    else:
        print("乱码检查：通过（无 U+FFFD / □）")
    if not quiet:
        for i, page in enumerate(doc):
            head = page.get_text().strip().splitlines()
            first = " / ".join(head[:2]) if head else ""
            print(f"  p{i+1}: {first[:60]}")
    return len(bad)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    src = os.path.abspath(argv[1])
    out = None
    if "-o" in argv:
        out = os.path.abspath(argv[argv.index("-o") + 1])
    keep = "--keep" in argv
    pdf = out or os.path.splitext(src)[0] + ".check.pdf"

    if not render(src, pdf):
        return 1
    nbad = check_pdf(pdf, quiet="--quiet" in argv)
    if not keep and out is None:
        try:
            os.remove(pdf)
        except OSError:
            pass
    return 1 if nbad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
