#!/usr/bin/env python3
"""Render report/report-draft.md to a course-style DOCX.

The layout follows 参考报告格式.docx: A4, 2.54 cm top/bottom, 3.175 cm
left/right, header with name/ID/topic, 10.5 pt body, 14 pt section headings,
9 pt captions and tables.
"""

from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "templates" / "参考报告格式.docx"
if not TEMPLATE.exists():
    TEMPLATE = ROOT / "参考报告格式.docx"
MD = ROOT / "report/report-draft.md"
OUT = ROOT / "report/report.docx"
BODY_FONT = "宋体"
HEAD_FONT = "黑体"
LATIN = "Times New Roman"


def set_run_font(run, size: float, bold: bool = False, east_asia: str = BODY_FONT):
    run.font.name = LATIN
    run.font.size = Pt(size)
    run.bold = bold
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), east_asia)
    rfonts.set(qn("w:ascii"), LATIN)
    rfonts.set(qn("w:hAnsi"), LATIN)
    for tag in ("w:autoSpaceDE", "w:autoSpaceDN"):
        old = rpr.find(qn(tag))
        if old is not None:
            rpr.remove(old)
        el = OxmlElement(tag)
        el.set(qn("w:val"), "0")
        rpr.append(el)


def fmt_para(p, first_indent=True, before=0, after=7.8, align=WD_ALIGN_PARAGRAPH.JUSTIFY):
    pf = p.paragraph_format
    pf.first_line_indent = Pt(21) if first_indent else None
    pf.left_indent = None
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
    p.alignment = align
    p.paragraph_format.widow_control = True


def add_text(p, text: str, size: float = 10.5, bold: bool = False, citations: bool = True):
    """Add inline Markdown (bold/code/links) to a paragraph."""
    # split on bold, inline code, links
    token = re.compile(r"(\*\*.+?\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\)|\[\d+\]|\*[^*]+\*)")
    pos = 0
    for m in token.finditer(text):
        if m.start() > pos:
            r = p.add_run(text[pos : m.start()])
            set_run_font(r, size, bold)
        s = m.group(0)
        if s.startswith("**"):
            r = p.add_run(s[2:-2])
            set_run_font(r, size, True)
        elif s.startswith("`"):
            r = p.add_run(s[1:-1])
            set_run_font(r, size, bold)
        elif s.startswith("[") and s.endswith("]") and s[1:-1].isdigit():
            r = p.add_run(s)
            set_run_font(r, size, bold)
            r.font.superscript = citations
        elif s.startswith("*"):
            r = p.add_run(s[1:-1])
            set_run_font(r, size, bold)
            r.italic = True
        else:
            label = s[1 : s.index("]")]
            r = p.add_run(label)
            set_run_font(r, size, bold)
        pos = m.end()
    if pos < len(text):
        r = p.add_run(text[pos:])
        set_run_font(r, size, bold)


def add_reference(doc, text: str):
    p = doc.add_paragraph()
    fmt_para(p, first_indent=False, before=0, after=3, align=WD_ALIGN_PARAGRAPH.LEFT)
    p.paragraph_format.left_indent = Pt(21)
    p.paragraph_format.first_line_indent = Pt(-21)
    add_text(p, text, 9, citations=False)
    return p


def add_body(doc, text: str):
    p = doc.add_paragraph()
    fmt_para(p)
    p.paragraph_format.keep_together = True
    add_text(p, text)
    return p


def add_heading(doc, text: str, level: int):
    p = doc.add_paragraph()
    if level == 1:
        fmt_para(p, first_indent=False, before=12, after=6, align=WD_ALIGN_PARAGRAPH.LEFT)
        add_text(p, text, 14, True)
        for r in p.runs:
            set_run_font(r, 14, True, HEAD_FONT)
        p.paragraph_format.keep_with_next = True
    elif level == 2:
        fmt_para(p, first_indent=False, before=8, after=4, align=WD_ALIGN_PARAGRAPH.LEFT)
        add_text(p, text, 11, True)
        for r in p.runs:
            set_run_font(r, 11, True, HEAD_FONT)
        p.paragraph_format.keep_with_next = True
    else:
        fmt_para(p, first_indent=False, before=6, after=3, align=WD_ALIGN_PARAGRAPH.LEFT)
        add_text(p, text, 10.5, True)
        for r in p.runs:
            set_run_font(r, 10.5, True, HEAD_FONT)
        p.paragraph_format.keep_with_next = True


def add_caption(doc, text: str):
    p = doc.add_paragraph()
    fmt_para(p, first_indent=False, before=3, after=3, align=WD_ALIGN_PARAGRAPH.CENTER)
    add_text(p, text, 9)
    p.paragraph_format.keep_with_next = True


def add_bullet(doc, text: str, numbered: bool = False):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.left_indent = Pt(0)
    pf.first_line_indent = Pt(21)
    pf.space_before = Pt(0)
    pf.space_after = Pt(3)
    pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    add_text(p, text)


def add_code(doc, lines: list[str]):
    p = doc.add_paragraph()
    fmt_para(p, first_indent=False, before=3, after=6, align=WD_ALIGN_PARAGRAPH.LEFT)
    p.paragraph_format.left_indent = Pt(8)
    p.paragraph_format.keep_together = True
    for i, line in enumerate(lines):
        r = p.add_run(line)
        set_run_font(r, 8.5, False)
        r.font.name = "Consolas"
        r._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), BODY_FONT)
        if i < len(lines) - 1:
            r.add_break()
    # light gray background
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), "F2F2F2")
    pPr.append(shd)


def add_image(doc, path: Path, caption: str):
    p = doc.add_paragraph()
    fmt_para(p, first_indent=False, before=6, after=3, align=WD_ALIGN_PARAGRAPH.CENTER)
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.keep_together = True
    run = p.add_run()
    with Image.open(path) as im:
        w, h = im.size
    max_w = Cm(14.5)
    # height limit to keep figure on page
    max_h = Cm(16.5)
    width = max_w
    if width * h / w > max_h:
        width = max_h * w / h
    run.add_picture(str(path), width=width)
    add_caption(doc, caption)


def set_cell_shading(cell, fill: str):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tcPr.append(shd)


def add_table(doc, rows: list[list[str]], caption: str | None):
    if caption:
        add_caption(doc, caption)
    ncols = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=ncols)
    table.style = "Normal Table"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True

    # Formal three-line table: top/bottom rules, header rule, no vertical lines.
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "bottom"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "8")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "000000")
        borders.append(el)
    for edge in ("left", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        borders.append(el)
    tblPr.append(borders)

    for i, row in enumerate(rows):
        for j in range(ncols):
            cell = table.cell(i, j)
            text = row[j] if j < len(row) else ""
            cell.text = ""
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
            add_text(p, text, 9, i == 0)
            for r in p.runs:
                set_run_font(r, 9, i == 0)
            if i == 0:
                tcPr = cell._tc.get_or_add_tcPr()
                tcBorders = OxmlElement("w:tcBorders")
                bottom = OxmlElement("w:bottom")
                bottom.set(qn("w:val"), "single")
                bottom.set(qn("w:sz"), "6")
                bottom.set(qn("w:space"), "0")
                bottom.set(qn("w:color"), "000000")
                tcBorders.append(bottom)
                tcPr.append(tcBorders)
    # prevent row splitting and keep the table on one page where possible
    for ridx, row in enumerate(table.rows):
        trPr = row._tr.get_or_add_trPr()
        cant = OxmlElement("w:cantSplit")
        trPr.append(cant)
        if ridx < len(table.rows) - 1:
            for cell in row.cells:
                for p in cell.paragraphs:
                    p.paragraph_format.keep_with_next = True
    return table


def parse_inline_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    rows = []
    i = start
    while i < len(lines) and lines[i].strip().startswith("|"):
        line = lines[i].strip()
        if re.match(r"^\|[\s:\-|]+\|$", line):
            i += 1
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        rows.append(cells)
        i += 1
    return rows, i


def update_footer(doc):
    footer = doc.sections[0].footer
    for child in list(footer._element):
        footer._element.remove(child)
    p = footer.add_paragraph()
    p.style = doc.styles["Footer"]
    footer_style = doc.styles["Footer"]
    footer_style.font.name = LATIN
    footer_style.font.size = Pt(9)
    footer_style._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), LATIN)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    r1 = p.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    r1._r.append(fld_begin)
    r2 = p.add_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    r2._r.append(instr)
    r3 = p.add_run()
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    r3._r.append(fld_sep)
    r4 = p.add_run("1")
    set_run_font(r4, 9, False)
    r5 = p.add_run()
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r5._r.append(fld_end)


def clear_body(doc):
    body = doc.element.body
    for child in list(body):
        if child.tag == qn("w:sectPr"):
            continue
        body.remove(child)


def disable_autospace(p):
    ppr = p._p.get_or_add_pPr()
    for tag in ("w:autoSpaceDE", "w:autoSpaceDN"):
        old = ppr.find(qn(tag))
        if old is not None:
            ppr.remove(old)
        el = OxmlElement(tag)
        el.set(qn("w:val"), "0")
        ppr.append(el)

def update_header(doc):
    header = doc.sections[0].header
    p = header.paragraphs[0]
    p.clear()
    p.paragraph_format.tab_stops.clear_all()
    p.paragraph_format.tab_stops.add_tab_stop(Cm(6.2))
    p.paragraph_format.tab_stops.add_tab_stop(Cm(11.0))
    for text in ["姓名：葛逸涛", "\t", "学号：51290713114", "\t", "题目：Pretix​性能优化"]:
        r = p.add_run(text)
        set_run_font(r, 8.5, False)
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    disable_autospace(p)


def main() -> int:
    text = MD.read_text(encoding="utf-8")
    lines = text.splitlines()

    doc = Document(TEMPLATE)
    normal_style = doc.styles["Normal"]
    normal_ppr = normal_style._element.get_or_add_pPr()
    for tag in ("w:autoSpaceDE", "w:autoSpaceDN"):
        old = normal_ppr.find(qn(tag))
        if old is not None:
            normal_ppr.remove(old)
        el = OxmlElement(tag)
        el.set(qn("w:val"), "0")
        normal_ppr.append(el)

    clear_body(doc)
    update_header(doc)
    update_footer(doc)

    # title + subtitle
    p = doc.add_paragraph()
    fmt_para(p, first_indent=False, before=0, after=6, align=WD_ALIGN_PARAGRAPH.CENTER)
    disable_autospace(p)
    add_text(p, "Pretix​热门开票场景的性能优化", 20, True)
    for r in p.runs:
        set_run_font(r, 20, True, HEAD_FONT)

    p = doc.add_paragraph()
    fmt_para(p, first_indent=False, before=0, after=12, align=WD_ALIGN_PARAGRAPH.CENTER)
    disable_autospace(p)
    add_text(p, "——从配额锁到​CPU​上限", 12, False)
    for r in p.runs:
        set_run_font(r, 12, False, HEAD_FONT)

    p = doc.add_paragraph()
    fmt_para(p, first_indent=False, before=0, after=2, align=WD_ALIGN_PARAGRAPH.CENTER)
    add_text(p, "葛逸涛  51290713114", 10.5)
    p = doc.add_paragraph()
    fmt_para(p, first_indent=False, before=0, after=12, align=WD_ALIGN_PARAGRAPH.CENTER)
    add_text(p, "系统优化 · 2026 秋", 10.5)

    i = 0
    pending_caption: str | None = None
    skip_subtitle = True
    in_references = False
    list_no = 0

    while i < len(lines):
        line = lines[i]
        s = line.strip().lstrip("\ufeff")

        if not s:
            list_no = 0
            i += 1
            continue
        if s.startswith("> "):
            i += 1
            continue
        if s.startswith("<div") and "page-break" in s:
            doc.add_page_break()
            i += 1
            continue
        if s in {"---", "***"}:
            i += 1
            continue
        if s.startswith("```"):
            i += 1
            code = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            add_code(doc, code)
            continue

        if s.startswith("# "):
            # title already added
            i += 1
            continue
        if s.startswith("## "):
            h = s[3:].strip()
            if h.startswith("一次从配额锁") and skip_subtitle:
                skip_subtitle = False
                i += 1
                continue
            if h == "参考文献":
                in_references = True
            else:
                in_references = False
            add_heading(doc, h, 1)
            i += 1
            continue
        if s.startswith("### "):
            add_heading(doc, s[4:].strip(), 2)
            i += 1
            continue
        if s.startswith("#### "):
            add_heading(doc, s[5:].strip(), 3)
            i += 1
            continue

        if s.startswith("|"):
            rows, i = parse_inline_table(lines, i)
            add_table(doc, rows, pending_caption)
            pending_caption = None
            continue

        if s.startswith("![") and "](" in s:
            m = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", s)
            if m:
                caption, rel = m.group(1), m.group(2)
                add_image(doc, MD.parent / rel, caption)
            i += 1
            continue

        if re.match(r"^表\s*\d+\s+", s):
            pending_caption = s
            i += 1
            continue

        if in_references:
            add_reference(doc, s)
            i += 1
            continue

        if re.match(r"^\d+\.\s+", s):
            list_no += 1
            item = re.sub(r"^\d+\.\s+", "", s)
            add_bullet(doc, f"（{list_no}）{item}")
            i += 1
            continue
        if s.startswith("- "):
            list_no += 1
            add_bullet(doc, f"（{list_no}）{s[2:]}")
            i += 1
            continue

        # ordinary paragraph (join consecutive non-empty lines)
        para_lines = [s]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if not nxt or nxt.startswith(("#", "|", "```", "![", "<div", "> ")) or nxt in {"---", "***"}:
                break
            if re.match(r"^\d+\.\s+", nxt) or nxt.startswith("- "):
                break
            para_lines.append(nxt)
            i += 1
        add_body(doc, " ".join(para_lines))

    cp = doc.core_properties
    cp.author = "葛逸涛"
    cp.last_modified_by = "葛逸涛"
    cp.title = "Pretix​热门开票场景的性能优化"
    cp.subject = "系统优化课程项目报告"
    cp.comments = ""
    cp.category = "课程项目报告"
    cp.created = datetime(2026, 12, 7, 10, 0, 0)
    cp.modified = datetime(2026, 12, 7, 10, 0, 0)

    doc.save(OUT)
    print(OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())










