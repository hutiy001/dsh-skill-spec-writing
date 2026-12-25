#!/usr/bin/env python
# -*- coding: utf-8 -*-
r"""
spec_formula.py —— 把公式与符号重排成 WPS「插入→公式」可编辑的原生 OMML 对象

核心原则：
  - 公式落盘为 word/document.xml 里的 m:oMath，不是 Unicode 上下标文本、不是图片、不是 LaTeX 源码。
  - 公式重排不改公式含义、变量定义、运算关系或权利要求保护范围；原文有歧义先标记待确认。
  - 只重建指定正文段落：保留该段 pPr，保留 DOCX 其他全部包部件，不重建整份文档。

用法：
  1) 只读检查（同时看 XML 和本机 WPS 真实打开后的 OMaths / Fields / InlineShapes / 页数）：
       python spec_formula.py inspect <文件.docx> [--no-wps]
  2) 导出可直接确认的正文段落：
       python spec_formula.py dump <文件.docx> -o paras.json
  3) 写标注 JSON 后原位重建（不覆盖源文件）：
       python spec_formula.py build <源.docx> <标注.json> -o <目标.docx> [--strict] [--audit-json audit.json]

标注 JSON（键是从 1 开始的正文 w:p 序号）：
  {
    "paragraphs": {
      "47": "根据公式«B_{\\mathrm{cal}}(s)=...»，估值为«B_{\\text{估}}»，……"
    }
  }
  标记 «…» 内是受支持的 LaTeX 子集，生成原生 OMML；标记外必须是原段可直接保留的普通正文，
  且标记外正文按原顺序是原文的子序列（防误删）。工具不改写、不补写技术内容。
  公式字号沿用该段正文主 run 的字号（w:sz，半磅）并写进每个公式 run，避免 WPS 回退到样式默认字号。

支持子集：常用希腊字母与运算符、上下标、分式 \frac、根号 \sqrt、\left…\right 定界符、
求和/求积/积分 \sum \prod \int，以及 \mathrm / \operatorname / \text 的直立体。
复杂矩阵、多行对齐、重音、样式字体等未覆盖语法会明确报错；扩展 Parser，或在 WPS 公式编辑器里人工处理，
不得静默降级为普通文字或图片。

安全边界：
  - 仅处理正文直接子级的 w:p；不碰表格、文本框等内部段落。
  - 待重建段的直接子节点只允许 w:pPr 与 w:r；w:r 内只允许 w:rPr、w:t、w:lastRenderedPageBreak。
    含图片、域、超链接、书签、已有 m:oMath 等对象的段落明确拒绝，避免清掉图形或公式。
  - 标记外正文必须是原文字符子序列；发现裸露 LaTeX、下标/上标、公式运算符会告警，--strict 将其作为失败。
  - Python 依赖：lxml。WPS 读数另需 Windows + 本机已装 WPS（COM ProgID: KWPS.Application）。
"""
import argparse
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

try:
    from lxml import etree
except ImportError:
    sys.exit("缺少 lxml：请用 DSH 自带 Python 运行，或安装 lxml。")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
XML = "http://www.w3.org/XML/1998/namespace"
W_TAG = "{%s}" % W
M_TAG = "{%s}" % M
MARKER = re.compile(r"«([^«»]*)»")
WPS_TIMEOUT_SEC = 120


def w(tag):
    return W_TAG + tag


def m(tag):
    return M_TAG + tag


# ---------------------------------------------------------------------------
# LaTeX 子集 → OMML
# ---------------------------------------------------------------------------
GREEK_ITALIC = set("αβγδεζηθικλμνξοπρστυφχψωϵϑϖϱςϕ")
UPRIGHT_GREEK = set("ΔΣΠΓΘΛΦΨΩΥ")
CMD_MAP = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
    "varepsilon": "ε", "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ",
    "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ",
    "omicron": "ο", "pi": "π", "varpi": "ϖ", "rho": "ρ", "varrho": "ϱ",
    "sigma": "σ", "varsigma": "ς", "tau": "τ", "upsilon": "υ", "phi": "φ",
    "varphi": "ϕ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Delta": "Δ", "Sigma": "Σ", "Pi": "Π", "Gamma": "Γ", "Theta": "Θ",
    "Lambda": "Λ", "Phi": "Φ", "Xi": "Ξ", "Psi": "Ψ", "Omega": "Ω",
    "Upsilon": "Υ",
}
OP_MAP = {
    "cdot": "·", "times": "×", "div": "÷", "pm": "±", "mp": "∓",
    "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠",
    "approx": "≈", "equiv": "≡", "propto": "∝", "in": "∈", "notin": "∉",
    "mid": "|", "to": "→", "rightarrow": "→", "leftarrow": "←",
    "Rightarrow": "⇒", "partial": "∂", "nabla": "∇", "infty": "∞",
    "circ": "∘", "ast": "∗", "ldots": "…", "cdots": "⋯", "dots": "…",
    "prime": "′", "top": "T", "bot": "⊥", "angle": "∠", "perp": "⊥",
    "parallel": "∥", "sim": "∼", "simeq": "≃", "cong": "≅",
}
UPRIGHT_FUNCS = {
    "tan", "det", "ln", "min", "max", "clip", "exp", "log", "cos", "sin",
    "cot", "sec", "csc", "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh",
    "arg", "deg", "dim", "gcd", "hom", "inf", "sup", "ker", "lg", "lim",
    "Pr", "mod", "bmod",
}
NARY_MAP = {"sum": ("∑", "undOvr"), "prod": ("∏", "undOvr"), "int": ("∫", "subSup")}


class LatexSubsetError(ValueError):
    pass


class Parser:
    def __init__(self, source):
        self.s = source
        self.i = 0

    def error(self, msg):
        raise LatexSubsetError("%s at %d in %r" % (msg, self.i, self.s))

    def skip_ws(self):
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def raw_braced(self):
        self.skip_ws()
        if self.i >= len(self.s) or self.s[self.i] != "{":
            self.error("expected {")
        depth = 0
        start = self.i + 1
        while self.i < len(self.s):
            c = self.s[self.i]
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    text = self.s[start:self.i]
                    self.i += 1
                    return text
            self.i += 1
        self.error("unterminated text group")

    def parse_group(self, closing=None):
        nodes = []
        while True:
            self.skip_ws()
            if self.i >= len(self.s):
                if closing:
                    self.error("missing " + closing)
                break
            c = self.s[self.i]
            if closing and c == closing:
                self.i += 1
                break
            if c in "_^":
                self.i += 1
                arg = self.parse_arg()
                if not nodes:
                    self.error("script without base")
                base = nodes.pop()
                if c == "_":
                    if base[0] == "sup":
                        base = ("subsup", base[1], arg, base[2])
                    elif base[0] == "sub":
                        self.error("double subscript")
                    else:
                        base = ("sub", self.as_group(base), arg)
                else:
                    if base[0] == "sub":
                        base = ("subsup", base[1], base[2], arg)
                    elif base[0] == "sup":
                        self.error("double superscript")
                    else:
                        base = ("sup", self.as_group(base), arg)
                nodes.append(base)
                continue
            if c == "}":
                self.error("unexpected }")
            atom = self.parse_atom()
            if isinstance(atom, list):
                nodes.extend(atom)
            else:
                nodes.append(atom)
        return nodes

    def as_group(self, node):
        return node[1] if node[0] == "group" else [node]

    def parse_arg(self):
        self.skip_ws()
        if self.i >= len(self.s):
            self.error("missing argument")
        if self.s[self.i] == "{":
            self.i += 1
            return self.parse_group("}")
        atom = self.parse_atom()
        if isinstance(atom, list):
            return atom
        if atom is None:
            self.error("missing argument")
        return [atom]

    def parse_atom(self):
        self.skip_ws()
        if self.i >= len(self.s):
            return None
        c = self.s[self.i]
        if c == "{":
            self.i += 1
            return ("group", self.parse_group("}"))
        if c == "\\":
            return self.parse_command()
        self.i += 1
        if c == "~":
            return ("sym", "\u00a0", False)
        if c.isdigit() or c in ".%":
            return ("sym", c, False)
        if c.isascii() and c.isalpha():
            return ("sym", c, True)
        if c in GREEK_ITALIC:
            return ("sym", c, True)
        if c in UPRIGHT_GREEK:
            return ("sym", c, False)
        if c in "+-=<>()[]|,;/!:′\u3000":
            return ("sym", c, False)
        if c in "·×÷±∓≤≥≠≈≡∝∈∉→←⇒∂∇∞∘∗…⋯⊥∥∼≃≅":
            return ("sym", c, False)
        return ("sym", c, False)

    def parse_command(self):
        self.i += 1
        if self.i >= len(self.s):
            self.error("dangling backslash")
        start = self.i
        if self.s[self.i].isalpha():
            while self.i < len(self.s) and self.s[self.i].isalpha():
                self.i += 1
            cmd = self.s[start:self.i]
        else:
            cmd = self.s[self.i]
            self.i += 1
        if cmd in CMD_MAP:
            g = CMD_MAP[cmd]
            return ("sym", g, g in GREEK_ITALIC)
        if cmd in OP_MAP:
            return ("sym", OP_MAP[cmd], False)
        if cmd in (",", ";", ":", "!", " "):
            return ("space", " ")
        if cmd in ("quad", "qquad"):
            return ("space", "\u2003" if cmd == "quad" else "\u2003\u2003")
        if cmd in ("{", "}", "_", "^", "%", "#", "&", "$"):
            return ("sym", cmd, False)
        if cmd == "frac":
            return ("frac", self.parse_arg(), self.parse_arg())
        if cmd == "sqrt":
            self.skip_ws()
            if self.i < len(self.s) and self.s[self.i] == "[":
                self.error("only square root is supported; \\sqrt[n] is not in this subset")
            return ("sqrt", self.parse_arg())
        if cmd in UPRIGHT_FUNCS:
            return ("sym", cmd, False)
        if cmd in ("mathrm", "operatorname", "text", "textrm"):
            return ("sym", self.raw_braced(), False)
        if cmd in NARY_MAP:
            sub, sup = [], []
            while True:
                self.skip_ws()
                if self.i < len(self.s) and self.s[self.i] in "_^":
                    kind = self.s[self.i]
                    self.i += 1
                    arg = self.parse_arg()
                    if kind == "_":
                        sub = arg
                    else:
                        sup = arg
                else:
                    break
            return ("nary", NARY_MAP[cmd][0], NARY_MAP[cmd][1], sub, sup, self.parse_arg())
        if cmd == "left":
            self.skip_ws()
            if self.i >= len(self.s):
                self.error("missing left delimiter")
            beg = self.s[self.i]
            self.i += 1
            nodes, end = self.parse_until_right()
            return ("delim", beg, end, nodes)
        if cmd == "right":
            self.error("unmatched right")
        self.error("unsupported command \\" + cmd)

    def parse_until_right(self):
        nodes = []
        while True:
            self.skip_ws()
            if self.i >= len(self.s):
                self.error("missing \\right")
            if self.s.startswith("\\right", self.i):
                self.i += len("\\right")
                self.skip_ws()
                if self.i >= len(self.s):
                    self.error("missing right delimiter")
                end = self.s[self.i]
                self.i += 1
                return nodes, end
            c = self.s[self.i]
            if c in "_^":
                self.i += 1
                arg = self.parse_arg()
                if not nodes:
                    self.error("script without base")
                base = nodes.pop()
                if c == "_":
                    base = ("subsup", base[1], base[2], arg) if base[0] == "sup" else ("sub", self.as_group(base), arg)
                else:
                    base = ("subsup", base[1], base[2], arg) if base[0] == "sub" else ("sup", self.as_group(base), arg)
                nodes.append(base)
                continue
            atom = self.parse_atom()
            if isinstance(atom, list):
                nodes.extend(atom)
            elif atom is not None:
                nodes.append(atom)


def parse_latex(source):
    if not isinstance(source, str) or not source.strip():
        raise LatexSubsetError("empty formula")
    return Parser(source).parse_group()


def _sub(parent, tag, val=None, ns=M):
    el = etree.SubElement(parent, "{%s}%s" % (ns, tag))
    if val is not None:
        el.set("{%s}val" % ns, str(val))
    return el


def make_math_run(text, italic):
    r = etree.Element(m("r"))
    if not italic:
        rpr = etree.SubElement(r, m("rPr"))
        _sub(rpr, "sty", "p")
    wrpr = etree.SubElement(r, w("rPr"))
    rf = etree.SubElement(wrpr, w("rFonts"))
    rf.set(w("ascii"), "Cambria Math")
    rf.set(w("hAnsi"), "Cambria Math")
    rf.set(w("eastAsia"), "宋体")
    t = etree.SubElement(r, m("t"))
    t.text = text
    if text != text.strip() or "\u3000" in text or "\u2003" in text:
        t.set("{%s}space" % XML, "preserve")
    return r


def render_nodes(nodes, parent):
    for node in nodes:
        render_node(node, parent)


def render_node(node, parent):
    typ = node[0]
    if typ == "sym":
        parent.append(make_math_run(node[1], node[2]))
    elif typ == "space":
        parent.append(make_math_run(node[1], False))
    elif typ == "group":
        render_nodes(node[1], parent)
    elif typ == "frac":
        f = etree.SubElement(parent, m("f"))
        fpr = etree.SubElement(f, m("fPr"))
        _sub(fpr, "type", "bar")
        render_nodes(node[1], etree.SubElement(f, m("num")))
        render_nodes(node[2], etree.SubElement(f, m("den")))
    elif typ == "sqrt":
        rad = etree.SubElement(parent, m("rad"))
        rpr = etree.SubElement(rad, m("radPr"))
        _sub(rpr, "degHide", "1")
        etree.SubElement(rad, m("deg"))
        render_nodes(node[1], etree.SubElement(rad, m("e")))
    elif typ in ("sub", "sup", "subsup"):
        tag = {"sub": "sSub", "sup": "sSup", "subsup": "sSubSup"}[typ]
        s = etree.SubElement(parent, m(tag))
        render_nodes(node[1], etree.SubElement(s, m("e")))
        if typ in ("sub", "subsup"):
            render_nodes(node[2], etree.SubElement(s, m("sub")))
        if typ == "sup":
            render_nodes(node[2], etree.SubElement(s, m("sup")))
        if typ == "subsup":
            render_nodes(node[3], etree.SubElement(s, m("sup")))
    elif typ == "delim":
        d = etree.SubElement(parent, m("d"))
        dpr = etree.SubElement(d, m("dPr"))
        _sub(dpr, "begChr", node[1])
        _sub(dpr, "endChr", node[2])
        render_nodes(node[3], etree.SubElement(d, m("e")))
    elif typ == "nary":
        _, char, lim, sub, sup, body = node
        nary = etree.SubElement(parent, m("nary"))
        npr = etree.SubElement(nary, m("naryPr"))
        _sub(npr, "chr", char)
        _sub(npr, "limLoc", lim)
        if not sup:
            _sub(npr, "supHide", "1")
        if not sub:
            _sub(npr, "subHide", "1")
        render_nodes(sub, etree.SubElement(nary, m("sub")))
        render_nodes(sup, etree.SubElement(nary, m("sup")))
        render_nodes(body, etree.SubElement(nary, m("e")))
    else:
        raise LatexSubsetError("unknown OMML node " + repr(node))


def omml_element(latex):
    om = etree.Element(m("oMath"))
    render_nodes(parse_latex(latex), om)
    return om


# ---------------------------------------------------------------------------
# 只读检查 / dump
# ---------------------------------------------------------------------------
def read_xml_stats(path):
    with zipfile.ZipFile(path) as z:
        bad = z.testzip()
        if bad is not None:
            raise ValueError("损坏的 ZIP 成员：" + bad)
        choices = [n for n in z.namelist() if n == "word/document.xml"]
        if not choices:
            raise ValueError("不是含 word/document.xml 的 DOCX")
        root = etree.fromstring(z.read("word/document.xml"))
        body = root.find(w("body"))
        if body is None:
            raise ValueError("word/document.xml 缺少 w:body")
        paras = [c for c in body if c.tag == w("p")]
        return {
            "path": str(Path(path).resolve()),
            "bytes": Path(path).stat().st_size,
            "package_parts": len(z.infolist()),
            "direct_body_paragraphs": len(paras),
            "omath_count": len(root.findall(".//" + m("oMath"))),
            "omathpara_count": len(root.findall(".//" + m("oMathPara"))),
            "drawing_count": len(root.findall(".//" + w("drawing"))),
            "pict_count": len(root.findall(".//" + w("pict"))),
            "field_char_count": len(root.findall(".//" + w("fldChar"))),
            "bookmark_count": len(root.findall(".//" + w("bookmarkStart"))),
        }


PS_INSPECT = r"""
$ErrorActionPreference = "Stop"
$src = $env:SPEC_FORMULA_SRC
$wps = New-Object -ComObject KWPS.Application
$doc = $null
try {
    $wps.Visible = $false
    $wps.DisplayAlerts = 0
    $doc = $wps.Documents.Open($src, $false, $true)
    $stats = [ordered]@{
        application_version = [string]$wps.Version
        omaths = [int]$doc.OMaths.Count
        fields = [int]$doc.Fields.Count
        inline_shapes = [int]$doc.InlineShapes.Count
        pages = [int]$doc.ComputeStatistics(2)
    }
    Write-Output ("SPEC_FORMULA_WPS=" + ($stats | ConvertTo-Json -Compress -Depth 4))
} finally {
    if ($null -ne $doc) {
        try { $doc.Close(0) } catch {}
        [System.Runtime.InteropServices.Marshal]::ReleaseComObject($doc) | Out-Null
    }
    try { $wps.Quit() } catch {}
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($wps) | Out-Null
}
"""


def inspect_wps(path):
    env = os.environ.copy()
    env["SPEC_FORMULA_SRC"] = str(Path(path).resolve())
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", PS_INSPECT],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=WPS_TIMEOUT_SEC,
        )
    except subprocess.TimeoutExpired:
        return {"error": "WPS 只读检查超时（%d 秒）" % WPS_TIMEOUT_SEC}
    marker = "SPEC_FORMULA_WPS="
    for line in reversed((result.stdout or "").splitlines()):
        if line.startswith(marker):
            try:
                return json.loads(line[len(marker):])
            except json.JSONDecodeError as exc:
                return {"error": "WPS 返回 JSON 无法解析：" + str(exc)}
    detail = ((result.stderr or "") + "\n" + (result.stdout or "")).strip()
    return {"error": "WPS 只读检查失败：" + detail[-1200:]}


def inspect_document(path, with_wps=True):
    result = {"xml": read_xml_stats(path)}
    if with_wps:
        result["wps"] = inspect_wps(path)
    return result


def plain_text(p):
    return "".join(t.text or "" for t in p.findall(".//" + w("t")))


def support_issues(p):
    reasons = []
    children = list(p)
    ppr_seen = False
    for i, child in enumerate(children):
        if child.tag == w("pPr"):
            if ppr_seen or i != 0:
                reasons.append("w:pPr 不在段首或重复")
            ppr_seen = True
        elif child.tag == w("r"):
            for rc in child:
                if rc.tag not in (w("rPr"), w("t"), w("lastRenderedPageBreak")):
                    reasons.append("w:r 内含不支持节点：" + str(rc.tag).split("}")[-1])
        elif child.tag == m("oMath"):
            reasons.append("段落已有 m:oMath（请保留或用 WPS 公式编辑器修改）")
        else:
            reasons.append("段落含非 run 节点：" + str(child.tag).split("}")[-1])
    return sorted(set(reasons))


def dump_document(path):
    with zipfile.ZipFile(path) as z:
        root = etree.fromstring(z.read("word/document.xml"))
    body = root.find(w("body"))
    paras = [c for c in body if c.tag == w("p")]
    rows = []
    for idx, p in enumerate(paras, 1):
        issues = support_issues(p)
        rows.append({
            "index": idx,
            "text": plain_text(p),
            "has_omath": p.find(m("oMath")) is not None,
            "formula_rebuildable": not issues,
            "issues": issues,
        })
    return {"path": str(Path(path).resolve()), "paragraph_count": len(rows), "paragraphs": rows}


# ---------------------------------------------------------------------------
# 原位重建
# ---------------------------------------------------------------------------
RAW_MATH_PATTERNS = [
    ("latex-command", re.compile(r"\\[A-Za-z]+")),
    ("tex-braces-or-dollar", re.compile(r"\{[^{}\r\n]+\}|\$[^$\r\n]+\$")),
    ("sub-or-superscript", re.compile(r"[A-Za-z0-9Α-ω]_[{A-Za-z0-9Α-ω]|[A-Za-z0-9Α-ω]\^[{A-Za-z0-9Α-ω]")),
    ("unicode-script-glyph", re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎]")),
    ("math-operator", re.compile(r"[=＝≈≤≥≠±∑∏∫√∂∇]")),
]


def unique_object(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("JSON 有重复键：" + k)
        out[k] = v
    return out


def load_annotations(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique_object)
    if not isinstance(raw, dict) or not isinstance(raw.get("paragraphs"), dict):
        raise ValueError('标注 JSON 必须形如 {"paragraphs":{"47":"正文«公式»正文"}}')
    annot = {}
    for key, value in raw["paragraphs"].items():
        if not isinstance(key, str) or not re.fullmatch(r"[1-9][0-9]*", key):
            raise ValueError("段落键必须是十进制正整数：" + repr(key))
        if not isinstance(value, str):
            raise ValueError("P%s 标注必须是字符串" % key)
        n = int(key)
        if n in annot:
            raise ValueError("重复段落序号 P%d" % n)
        annot[n] = value
    if not annot:
        raise ValueError("标注 JSON 没有 paragraphs 条目")
    return annot


def is_subsequence(needle, haystack):
    cursor = 0
    for ch in needle:
        cursor = haystack.find(ch, cursor)
        if cursor < 0:
            return False
        cursor += 1
    return True


def dominant_prose_rpr(p):
    """取原始正文主字体；忽略上下标等数学 run，避免把 prose 一并变成斜体/上标。"""
    candidates = []
    for r in p.findall(w("r")):
        rpr = r.find(w("rPr"))
        if rpr is None:
            text = "".join(t.text or "" for t in r.findall(w("t")))
            if text:
                candidates.append((len(text), -len(candidates), None))
            continue
        if rpr.find(w("vertAlign")) is not None or rpr.find(w("position")) is not None:
            continue
        if rpr.find(w("rFonts")) is None and rpr.find(w("sz")) is None and rpr.find(w("b")) is None and rpr.find(w("i")) is None:
            continue
        text = "".join(t.text or "" for t in r.findall(w("t")))
        if text:
            candidates.append((len(text), -len(candidates), rpr))
    if not candidates:
        return None
    candidates.sort(key=lambda x: (x[0], x[1]), reverse=True)
    chosen = candidates[0][2]
    return copy.deepcopy(chosen) if chosen is not None else None


def add_text_run(p, text, base_rpr):
    if not text:
        return
    r = etree.SubElement(p, w("r"))
    if base_rpr is not None:
        r.append(copy.deepcopy(base_rpr))
    t = etree.SubElement(r, w("t"))
    t.text = text
    t.set("{%s}space" % XML, "preserve")


def math_size_from_rpr(rpr):
    """取正文主字体的字号（半磅）；没有显式字号时返回 None，由段落样式决定。"""
    if rpr is None:
        return None
    for tag in ("sz", "szCs"):
        el = rpr.find(w(tag))
        if el is not None:
            val = el.get(w("val"))
            if val and val.isdigit() and int(val) > 0:
                return val
    return None


def math_size_for_paragraph(p, base_rpr):
    """正文主字号：先看主正文 run 的 rPr，其次看段落标记 pPr/rPr 的字号，都没有则随样式。"""
    size = math_size_from_rpr(base_rpr)
    if size is not None:
        return size
    ppr = p.find(w("pPr"))
    if ppr is not None:
        return math_size_from_rpr(ppr.find(w("rPr")))
    return None


def apply_math_size(math_el, size_val):
    """把正文主字号写进公式内每个 m:r 的 w:rPr，避免 WPS 退回样式默认字号。"""
    if size_val is None:
        return
    for mr in math_el.iter(m("r")):
        wrpr = mr.find(w("rPr"))
        if wrpr is None:
            wrpr = etree.SubElement(mr, w("rPr"))
        for tag in ("sz", "szCs"):
            for old in wrpr.findall(w(tag)):
                wrpr.remove(old)
        for tag in ("sz", "szCs"):
            el = etree.SubElement(wrpr, w(tag))
            el.set(w("val"), size_val)


def parse_annotation(n, original, annotated):
    if "\r" in annotated or "\n" in annotated or "\t" in annotated:
        raise ValueError("P%d 标注含换行或制表符；每个条目只写一个整段" % n)
    if not annotated.strip():
        raise ValueError("P%d 标注为空" % n)
    if not original.strip():
        raise ValueError("P%d 原段落为空，不能借公式重排新增内容" % n)
    plain_wo_markers = MARKER.sub("", annotated)
    if "«" in plain_wo_markers or "»" in plain_wo_markers:
        raise ValueError("P%d 有未配对的 « 或 »" % n)
    if not is_subsequence(plain_wo_markers, original):
        first_diff = 0
        while first_diff < len(plain_wo_markers) and original.find(plain_wo_markers[first_diff:first_diff + 1]) >= 0:
            first_diff += 1
        raise ValueError(
            "P%d 标记外的正文不是原文子序列（首次可疑字符 %r）；公式必须完整放入 «…»，正文不得改写或删字"
            % (n, plain_wo_markers[first_diff:first_diff + 1])
        )
    tokens = []
    pos = 0
    inserted = 0
    for found in MARKER.finditer(annotated):
        before = annotated[pos:found.start()]
        if before:
            tokens.append(("text", before))
        latex = found.group(1)
        if not latex.strip():
            raise ValueError("P%d 有空的 «» 公式标记" % n)
        try:
            math_el = omml_element(latex)
        except (LatexSubsetError, ValueError) as exc:
            raise ValueError("P%d 公式 «%s» 不在当前 LaTeX 子集内：%s" % (n, latex, exc))
        tokens.append(("math", math_el, latex))
        inserted += 1
        pos = found.end()
    tail = annotated[pos:]
    if tail:
        tokens.append(("text", tail))
    if inserted == 0:
        raise ValueError("P%d 没有任何 «…» 公式；只改文字请用 spec_insert.py" % n)
    if not any(kind == "math" for kind, *_ in tokens):
        raise ValueError("P%d 没有公式对象" % n)
    warnings = []
    for kind, *payload in tokens:
        if kind != "text":
            continue
        for label, rx in RAW_MATH_PATTERNS:
            hits = [hit.group(0) for hit in rx.finditer(payload[0])]
            if hits:
                warnings.append({"paragraph": n, "kind": label, "samples": hits[:8]})
    return tokens, inserted, warnings


def build(source, annotations, dest):
    source = Path(source).resolve()
    dest = Path(dest).resolve()
    if not source.is_file():
        raise FileNotFoundError("源文件不存在：" + str(source))
    if source == dest:
        raise ValueError("拒绝覆盖源文件；请用 -o 指向新的目标 DOCX")
    annot = load_annotations(annotations)

    with zipfile.ZipFile(source) as zin:
        bad = zin.testzip()
        if bad is not None:
            raise ValueError("源 DOCX 的 ZIP 成员损坏：" + bad)
        infos = zin.infolist()
        blobs = {info.filename: zin.read(info.filename) for info in infos}
        archive_comment = zin.comment
    if "word/document.xml" not in blobs:
        raise ValueError("源文件缺少 word/document.xml")
    xml = blobs["word/document.xml"]
    root = etree.fromstring(xml)
    body = root.find(w("body"))
    if body is None:
        raise ValueError("word/document.xml 缺少 w:body")
    paras = [c for c in body if c.tag == w("p")]
    if not paras:
        raise ValueError("正文没有直接子级 w:p，本工具不处理表格/文本框内公式")

    total_before = len(root.findall(".//" + m("oMath")))
    planned = []
    all_warnings = []
    inserted_total = 0
    math_sizes = {}
    for n in sorted(annot):
        if n > len(paras):
            raise ValueError("标注 P%d 超出正文直接段落数 %d" % (n, len(paras)))
        p = paras[n - 1]
        issues = support_issues(p)
        if issues:
            raise ValueError("P%d 不满足原位重建安全边界：%s" % (n, "；".join(issues)))
        original = plain_text(p)
        tokens, inserted, warnings = parse_annotation(n, original, annot[n])
        base_rpr = dominant_prose_rpr(p)
        math_size = math_size_for_paragraph(p, base_rpr)
        math_sizes[str(n)] = math_size
        planned.append((n, p, tokens, base_rpr, math_size))
        inserted_total += inserted
        all_warnings.extend(warnings)

    for n, p, tokens, base_rpr, math_size in planned:
        ppr_kept = False
        for child in list(p):
            if child.tag == w("pPr") and not ppr_kept:
                ppr_kept = True
            else:
                p.remove(child)
        for token in tokens:
            if token[0] == "text":
                add_text_run(p, token[1], base_rpr)
            else:
                apply_math_size(token[1], math_size)
                p.append(token[1])
        has_math = any(c.tag == m("oMath") for c in p)
        has_text = any((t.text or "").strip() for t in p.findall(".//" + w("t")))
        if not has_math or not (has_text or p.find(m("oMath")) is not None):
            raise ValueError("P%d 重建后为空或没有公式对象" % n)

    new_xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    etree.fromstring(new_xml)
    blobs["word/document.xml"] = new_xml
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=dest.stem + ".", suffix=".building", dir=str(dest.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp, "w") as zout:
            zout.comment = archive_comment
            for info in infos:
                zout.writestr(info, blobs[info.filename])
        with zipfile.ZipFile(tmp) as zout:
            bad = zout.testzip()
            if bad is not None:
                raise ValueError("输出 DOCX 的 ZIP 成员损坏：" + bad)
            out_root = etree.fromstring(zout.read("word/document.xml"))
            total_after = len(out_root.findall(".//" + m("oMath")))
            if total_after != total_before + inserted_total:
                raise ValueError("输出 OMML 计数不符：%d != %d + %d" % (total_after, total_before, inserted_total))
            if [i.filename for i in zout.infolist()] != [i.filename for i in infos]:
                raise ValueError("输出包成员列表或顺序改变")
            changed = [i.filename for i in infos if i.filename != "word/document.xml" and zout.read(i.filename) != blobs[i.filename]]
            if changed:
                raise ValueError("意外改动了其他包部件：" + repr(changed))
        os.replace(str(tmp), str(dest))
    finally:
        if tmp.exists():
            tmp.unlink()

    return {
        "source": str(source),
        "output": str(dest),
        "source_bytes": source.stat().st_size,
        "output_bytes": dest.stat().st_size,
        "package_parts": len(infos),
        "document_xml_bytes_before": len(xml),
        "document_xml_bytes_after": len(new_xml),
        "targeted_paragraphs": len(planned),
        "inserted_formulas": inserted_total,
        "omath_total_before": total_before,
        "omath_total_after": total_after,
        "math_size_half_points": math_sizes,
        "all_other_parts_byte_identical": True,
        "warnings": all_warnings,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="WPS 插入→公式可编辑对象（原生 OMML）工具：检查、导出与安全重建。")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("inspect", help="只读检查 XML 与 WPS COM 对象计数")
    pi.add_argument("docx")
    pi.add_argument("--no-wps", action="store_true", help="只查 XML，不启动 WPS COM")
    pd = sub.add_parser("dump", help="导出正文直接段落及可重建性")
    pd.add_argument("docx")
    pd.add_argument("-o", "--output", help="写入 JSON；省略则打印 P序号<TAB>原文")
    pb = sub.add_parser("build", help="按标注把公式重建为原生 OMML，保存新 DOCX")
    pb.add_argument("docx")
    pb.add_argument("annotations")
    pb.add_argument("-o", "--output", required=True)
    pb.add_argument("--strict", action="store_true", help="标记外仍有裸露公式/符号时以非零码结束")
    pb.add_argument("--audit-json", help="另存机器可读重建审计")
    args = ap.parse_args(argv)

    try:
        if args.cmd == "inspect":
            result = inspect_document(args.docx, with_wps=not args.no_wps)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if "error" in result.get("wps", {}):
                return 1
            return 0
        if args.cmd == "dump":
            result = dump_document(args.docx)
            if args.output:
                Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
                print("已导出 %d 个正文段落：%s" % (result["paragraph_count"], Path(args.output).resolve()))
            else:
                for row in result["paragraphs"]:
                    print("P%03d\t%s" % (row["index"], row["text"]))
            return 0
        if args.cmd == "build":
            result = build(args.docx, args.annotations, args.output)
            if args.audit_json:
                audit = Path(args.audit_json)
                audit.parent.mkdir(parents=True, exist_ok=True)
                audit.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(result, ensure_ascii=False, indent=2))
            if args.strict and result["warnings"]:
                print("严格模式失败：标记外仍有疑似普通文本公式/符号，请放进 «…» 后重跑。", file=sys.stderr)
                return 1
            return 0
    except (OSError, ValueError, KeyError, etree.XMLSyntaxError, zipfile.BadZipFile) as exc:
        print("错误：" + str(exc), file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
