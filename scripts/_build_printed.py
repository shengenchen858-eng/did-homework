# -*- coding: utf-8 -*-
"""Build DOCX and PDF (via ctexart+xelatex) from the filled printed-material Markdown."""
from __future__ import annotations
import re
import subprocess
from pathlib import Path
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

SUB = Path(__file__).resolve().parents[1] / "submission"
MD = SUB / "2026暑期课程期末作业纸质提交材料-陈圣恩.md"
DOCX = SUB / "2026暑期课程期末作业纸质提交材料-陈圣恩.docx"
TEX = SUB / "printed_material.tex"

raw = MD.read_text(encoding="utf-8").splitlines()

# ---------- parse markdown into blocks ----------
blocks: list[tuple] = []
i = 0
while i < len(raw):
    line = raw[i]
    if line.strip() == "":
        i += 1
        continue
    if line.startswith("```"):
        buf = []
        i += 1
        while i < len(raw) and not raw[i].startswith("```"):
            buf.append(raw[i])
            i += 1
        i += 1
        blocks.append(("code", buf))
        continue
    if line.strip() == "---":
        blocks.append(("hr", None))
        i += 1
        continue
    m = re.match(r"(#{1,4})\s+(.*)", line)
    if m:
        blocks.append(("h" + str(len(m.group(1))), m.group(2).strip()))
        i += 1
        continue
    if line.startswith(">"):
        blocks.append(("quote", line.lstrip("> ").rstrip()))
        i += 1
        continue
    if line.lstrip().startswith("|"):
        rows = []
        while i < len(raw) and raw[i].lstrip().startswith("|"):
            cells = [c.strip() for c in raw[i].strip().strip("|").split("|")]
            rows.append(cells)
            i += 1
        # rows[1] is the alignment separator
        header, body = rows[0], rows[2:]
        blocks.append(("table", (header, body)))
        continue
    blocks.append(("p", line.strip()))
    i += 1

INLINE_RE = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")

def inline_tokens(text: str):
    out = []
    for part in INLINE_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            out.append(("b", part[2:-2]))
        elif part.startswith("`") and part.endswith("`"):
            out.append(("c", part[1:-1]))
        else:
            out.append(("t", part))
    return out

# ================= DOCX =================
doc = Document()
for section in doc.sections:
    section.page_width, section.page_height = Cm(21.0), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(2.2)
    section.left_margin = section.right_margin = Cm(2.3)

normal = doc.styles["Normal"]
normal.font.name = "Times New Roman"
normal.font.size = Pt(10.5)
normal.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

def set_run_font(run, east="宋体", west="Times New Roman", size=10.5, bold=False, color=None, mono=False):
    run.font.size = Pt(size)
    run.bold = bold
    run.font.name = "Consolas" if mono else west
    run._element.rPr.rFonts.set(qn("w:eastAsia"), east)
    if color:
        run.font.color.rgb = RGBColor(*color)

def shade(paragraph, fill="F2F2F2"):
    pPr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"); shd.set(qn("w:fill"), fill)
    pPr.append(shd)

def add_inline(paragraph, text, size=10.5, base_bold=False):
    for kind, val in inline_tokens(text):
        r = paragraph.add_run(val)
        if kind == "c":
            set_run_font(r, size=size - 1, mono=True, color=(0x8B, 0x1A, 0x1A))
        elif kind == "b":
            set_run_font(r, east="黑体", size=size, bold=True)
        else:
            set_run_font(r, size=size, bold=base_bold)

for kind, payload in blocks:
    if kind == "h1":
        p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(payload); set_run_font(r, east="黑体", size=16, bold=True)
    elif kind == "h2":
        p = doc.add_paragraph(); r = p.add_run(payload); set_run_font(r, east="黑体", size=14, bold=True)
    elif kind == "h3":
        p = doc.add_paragraph(); r = p.add_run(payload); set_run_font(r, east="黑体", size=12, bold=True)
    elif kind == "h4":
        p = doc.add_paragraph(); r = p.add_run(payload); set_run_font(r, east="黑体", size=11, bold=True)
    elif kind == "p":
        p = doc.add_paragraph(); add_inline(p, payload)
    elif kind == "quote":
        p = doc.add_paragraph(); p.paragraph_format.left_indent = Cm(0.6)
        add_inline(p, payload, size=10); shade(p)
    elif kind == "hr":
        p = doc.add_paragraph(); pPr = p._p.get_or_add_pPr()
        pbdr = OxmlElement("w:pBdr"); bottom = OxmlElement("w:bottom")
        bottom.set(qn("w:val"), "single"); bottom.set(qn("w:sz"), "6")
        bottom.set(qn("w:space"), "1"); bottom.set(qn("w:color"), "999999")
        pbdr.append(bottom); pPr.append(pbdr)
    elif kind == "code":
        for code_line in payload:
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.3); p.paragraph_format.space_after = Pt(0)
            r = p.add_run(code_line if code_line else " ")
            set_run_font(r, size=9, mono=True); shade(p, "F5F5F5")
    elif kind == "table":
        header, body = payload
        t = doc.add_table(rows=1 + len(body), cols=len(header))
        t.style = "Table Grid"
        for j, cell_text in enumerate(header):
            cell = t.rows[0].cells[j]; cell.paragraphs[0].text = ""
            add_inline(cell.paragraphs[0], cell_text, size=9, base_bold=True)
        for ri, row in enumerate(body, start=1):
            for j in range(len(header)):
                txt = row[j] if j < len(row) else ""
                cell = t.rows[ri].cells[j]; cell.paragraphs[0].text = ""
                add_inline(cell.paragraphs[0], txt, size=9)
        doc.add_paragraph()

doc.save(DOCX)
print("DOCX written:", DOCX)

# ================= LaTeX (ctexart) =================
_ESC = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$",
        "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
        "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}

def tex_escape(s: str) -> str:
    return "".join(_ESC.get(ch, ch) for ch in s)

_GREEK = {"β": r"$\beta$", "α": r"$\alpha$", "γ": r"$\gamma$",
          "ε": r"$\varepsilon$", "λ": r"$\lambda$", "σ": r"$\sigma$",
          "χ": r"$\chi$", "Δ": r"$\Delta$", "≥": r"$\geq$", "≤": r"$\leq$",
          "×": r"$\times$", "≈": r"$\approx$", "≠": r"$\neq$"}

def tex_symbols(s: str) -> str:
    for k, v in _GREEK.items():
        s = s.replace(k, v)
    return s

def tex_inline(s: str) -> str:
    out = []
    for kind, val in inline_tokens(s):
        v = tex_escape(val)
        if kind == "b":
            out.append(r"\textbf{" + v + "}")
        elif kind == "c":
            out.append(r"\texttt{" + v + "}")
        else:
            out.append(v)
    return tex_symbols("".join(out))

def disp_width(s: str) -> int:
    return sum(2 if ord(c) > 0x2E7F else 1 for c in s)

def wrap_cjk(s: str, width: int = 76):
    if disp_width(s) <= width:
        return [s]
    out, cur, w = [], "", 0
    for ch in s:
        cw = 2 if ord(ch) > 0x2E7F else 1
        if w + cw > width:
            out.append(cur); cur, w = ch, cw
        else:
            cur += ch; w += cw
    if cur:
        out.append(cur)
    return out

tex: list[str] = []
tex.append(r"""\documentclass[11pt]{ctexart}
\usepackage[a4paper,margin=2.2cm]{geometry}
\usepackage{longtable,array}
\usepackage{xcolor}
\setCJKmainfont{SimSun}
\setCJKsansfont{SimHei}
\renewcommand{\familydefault}{\rmdefault}
\setlength{\parindent}{0pt}
\setlength{\parskip}{4pt}
\definecolor{codebg}{gray}{0.96}
\newcommand{\codecell}{\ttfamily\small}
\begin{document}
""")

for kind, payload in blocks:
    if kind == "h1":
        tex.append(r"\begin{center}{\CJKfamily{zhhei}\Large\bfseries " + tex_inline(payload) + r"}\end{center}")
    elif kind == "h2":
        tex.append(r"\vspace{4pt}{\CJKfamily{zhhei}\large\bfseries " + tex_inline(payload) + r"}\par")
    elif kind == "h3":
        tex.append(r"{\CJKfamily{zhhei}\normalsize\bfseries " + tex_inline(payload) + r"}\par")
    elif kind == "h4":
        tex.append(r"{\CJKfamily{zhhei}\small\bfseries " + tex_inline(payload) + r"}\par")
    elif kind == "p":
        tex.append(tex_inline(payload) + r"\par")
    elif kind == "quote":
        tex.append(r"\setlength{\leftskip}{12pt}\fcolorbox{gray}{gray!8}{%" + "\n"
                   r"\parbox{\dimexpr\linewidth-2\fboxsep-2\fboxrule\relax}{\small "
                   + tex_inline(payload) + r"}}\setlength{\leftskip}{0pt}\par")
    elif kind == "hr":
        tex.append(r"\vspace{2pt}{\color{gray}\hrulefill}\vspace{2pt}")
    elif kind == "code":
        tex.append(r"\begingroup\setlength{\parskip}{0pt}\codecell\fboxsep=4pt"
                   r"\colorbox{codebg}{\begin{minipage}{\dimexpr\linewidth-2\fboxsep\relax}")
        for cl in payload:
            for wl in (wrap_cjk(cl) or [""]):
                esc = tex_symbols(tex_escape(wl)).replace(" ", r"~")
                tex.append(esc + r"\newline")
        tex.append(r"\end{minipage}}\endgroup")
    elif kind == "table":
        header, body = payload
        ncol = len(header)
        spec = "".join([r">{\raggedright\arraybackslash}p{" +
                        ("0.22" if j == 0 else "0.74" if ncol == 2 else "")
                        + r"\linewidth}" for j in range(ncol)])
        # simpler: fixed fractions
        if ncol == 2:
            spec = r">{\raggedright\arraybackslash}p{0.26\linewidth}>{\raggedright\arraybackslash}p{0.70\linewidth}"
        elif ncol == 4:
            spec = r">{\raggedright\arraybackslash}p{0.06\linewidth}>{\raggedright\arraybackslash}p{0.40\linewidth}>{\raggedright\arraybackslash}p{0.30\linewidth}>{\raggedright\arraybackslash}p{0.10\linewidth}"
        tex.append(r"\begin{longtable}{" + spec + r"}\hline")
        tex.append(" & ".join(r"\bfseries " + tex_inline(c) for c in header) + r"\tabularnewline\hline")
        for row in body:
            cells = [tex_inline(row[j]) if j < len(row) else "" for j in range(ncol)]
            tex.append(" & ".join(cells) + r"\tabularnewline\hline")
        tex.append(r"\end{longtable}")

tex.append(r"\end{document}")
TEX.write_text("\n".join(tex), encoding="utf-8")
print("TEX written:", TEX)

xelatex = r"C:\Users\CSE\texlive\2026\bin\windows\xelatex.exe"
for pass_no in range(2):
    r = subprocess.run([xelatex, "-interaction=nonstopmode", "-halt-on-error", TEX.name],
                       cwd=SUB, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(f"xelatex pass {pass_no+1} returncode:", r.returncode)
    if r.returncode != 0:
        print(r.stdout[-2000:]); break
pdf = SUB / "printed_material.pdf"
print("PDF exists:", pdf.exists(), pdf.stat().st_size if pdf.exists() else 0)
