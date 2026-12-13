"""Build the shareable Word report from report/STRATEGY_REPORT.md (python-docx, project venv).

Usage:  .venv/bin/python src/build_report_docx.py [report/STRATEGY_REPORT.md] [report/Strand_MonthEndFix_Report.docx]

Markdown subset understood:
  ::kicker TEXT / # Title / ::subtitle TEXT / ::meta Key | Value   -> title block
  ::summary ... ::end                                              -> shaded summary box
  ::note TEXT                                                      -> small grey note
  ::pagebreak                                                      -> page break
  ## Heading                                                       -> numbered section heading
  Table N. caption   (line right before a pipe table)              -> table caption
  ![Figure N. caption](file.png)                                   -> figure with caption
  - bullet / 1. numbered / **bold** / *italic* / `code`
"""
import copy
import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

NAVY = RGBColor(0x1F, 0x3A, 0x5F)
GREY = RGBColor(0x59, 0x5F, 0x69)
BODY = RGBColor(0x1A, 0x1A, 0x1A)
NAVY_HEX, BAND_HEX, BOX_HEX, RULE_HEX = "1F3A5F", "F2F5F9", "EEF3F8", "C5CEDA"
FONT = "Calibri"
BODY_PT, TABLE_PT, SMALL_PT = 10.5, 9, 8.5
CONTENT_CM = 21.0 - 2 * 2.0  # A4 width minus margins

INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)")


# ---------------------------------------------------------------- low-level helpers
# OOXML requires child elements in a fixed order; Word may refuse a file that breaks it.
ORDER = {
    "pPr": "pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr suppressLineNumbers pBdr shd tabs "
           "suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE autoSpaceDN bidi "
           "adjustRightInd snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap jc textDirection "
           "textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange",
    "rPr": "rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof snapToGrid "
           "vanish webHidden color spacing w kern position sz szCs highlight u effect bdr shd fitText vertAlign rtl cs "
           "em lang eastAsianLayout specVanish oMath",
    "tblPr": "tblStyle tblpPr tblOverlap bidiVisual tblStyleRowBandSize tblStyleColBandSize tblW jc tblCellSpacing "
             "tblInd tblBorders shd tblLayout tblCellMar tblLook tblCaption tblDescription tblPrChange",
    "tcPr": "cnfStyle tcW gridSpan hMerge vMerge tcBorders shd noWrap tcMar textDirection tcFitText vAlign hideMark",
    "trPr": "cnfStyle divId gridBefore gridAfter wBefore wAfter cantSplit trHeight tblHeader tblCellSpacing jc hidden",
}


def put(parent, el):
    """Insert el into parent at its schema position, replacing an existing element of the same tag."""
    seq = ORDER[parent.tag.split("}")[1]].split()
    name = el.tag.split("}")[1]
    old = parent.find(el.tag)
    if old is not None:
        parent.remove(old)
    later = {qn("w:" + t) for t in seq[seq.index(name) + 1:]}
    for i, child in enumerate(parent):
        if child.tag in later:
            parent.insert(i, el)
            return el
    parent.append(el)
    return el


def set_cell_fill(cell, hex_fill):
    tcpr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), hex_fill)
    put(tcpr, shd)


def set_cell_margins(cell, top=50, bottom=50, left=90, right=90):
    tcpr = cell._tc.get_or_add_tcPr()
    mar = OxmlElement("w:tcMar")
    for k, v in (("top", top), ("start", left), ("bottom", bottom), ("end", right)):  # schema order
        el = OxmlElement(f"w:{k}"); el.set(qn("w:w"), str(v)); el.set(qn("w:type"), "dxa"); mar.append(el)
    put(tcpr, mar)


def set_table_borders(table, inside_h=RULE_HEX, outer=NAVY_HEX, vertical=False, box=False):
    tblpr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    spec = {
        "top": (outer, 8), "left": (outer if box else None, 4),  # schema order: top, left, bottom, right
        "bottom": (outer, 8), "right": (outer if box else None, 4),
        "insideH": (inside_h, 4), "insideV": (RULE_HEX if vertical else None, 4),
    }
    for edge, (color, sz) in spec.items():
        el = OxmlElement(f"w:{edge}")
        if color:
            el.set(qn("w:val"), "single"); el.set(qn("w:sz"), str(sz)); el.set(qn("w:color"), color)
        else:
            el.set(qn("w:val"), "nil")
        borders.append(el)
    put(tblpr, borders)


def set_col_widths(table, widths_cm):
    table.autofit = False
    tblpr = table._tbl.tblPr
    layout = OxmlElement("w:tblLayout"); layout.set(qn("w:type"), "fixed"); put(tblpr, layout)
    tblw = tblpr.find(qn("w:tblW"))
    if tblw is None:
        tblw = put(tblpr, OxmlElement("w:tblW"))
    tblw.set(qn("w:w"), str(int(sum(widths_cm) * 567))); tblw.set(qn("w:type"), "dxa")
    grid = table._tbl.tblGrid
    for gc, w in zip(grid.findall(qn("w:gridCol")), widths_cm):
        gc.set(qn("w:w"), str(int(w * 567)))
    for row in table.rows:
        for cell, w in zip(row.cells, widths_cm):
            cell.width = Cm(w)


def row_no_split(row, header=False):
    trpr = row._tr.get_or_add_trPr()
    put(trpr, OxmlElement("w:cantSplit"))
    if header:
        put(trpr, OxmlElement("w:tblHeader"))


def mark_size(par, size):
    """Size of the paragraph mark, so empty table cells are not taller than filled ones."""
    ppr = par._p.get_or_add_pPr()
    rpr = OxmlElement("w:rPr"); sz = OxmlElement("w:sz"); sz.set(qn("w:val"), str(int(size * 2)))
    rpr.append(sz); put(ppr, rpr)


def para_border(par, edge="bottom", color=NAVY_HEX, size=6, space=2):
    ppr = par._p.get_or_add_pPr()
    pbdr = OxmlElement("w:pBdr")
    el = OxmlElement(f"w:{edge}")
    el.set(qn("w:val"), "single"); el.set(qn("w:sz"), str(size)); el.set(qn("w:space"), str(space)); el.set(qn("w:color"), color)
    pbdr.append(el); put(ppr, pbdr)


def add_field(par, instr, size=SMALL_PT, color=GREY):
    for kind, text in (("begin", None), (None, instr), ("separate", None), ("text", "1"), ("end", None)):
        run = par.add_run()
        run.font.size = Pt(size); run.font.color.rgb = color
        if kind in ("begin", "separate", "end"):
            fc = OxmlElement("w:fldChar"); fc.set(qn("w:fldCharType"), kind); run._r.append(fc)
        elif kind == "text":
            run.text = text
        else:
            it = OxmlElement("w:instrText"); it.set(qn("xml:space"), "preserve"); it.text = f" {text} "; run._r.append(it)


def add_runs(par, text, size=None, color=None, bold=None, italic=None):
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**"):
            r = par.add_run(part[2:-2]); r.bold = True
        elif part.startswith("`"):
            r = par.add_run(part[1:-1]); r.font.name = "Consolas"
            r.font.size = Pt((size or BODY_PT) - 1)
        elif part.startswith("*"):
            r = par.add_run(part[1:-1]); r.italic = True
        else:
            r = par.add_run(part)
        if size and not part.startswith("`"):
            r.font.size = Pt(size)
        if color is not None:
            r.font.color.rgb = color
        if bold is not None and not part.startswith("**"):
            r.bold = bold
        if italic is not None:
            r.italic = italic
    return par


def spacing(par, before=0, after=4, line=None, keep_next=False):
    pf = par.paragraph_format
    pf.space_before = Pt(before); pf.space_after = Pt(after)
    if line:
        pf.line_spacing = line
    if keep_next:
        pf.keep_with_next = True
    return par


# ---------------------------------------------------------------- numbering restart
class Numbering:
    """Gives every numbered list its own counter so lists restart at 1."""

    def __init__(self, doc):
        self.doc = doc
        self.numbering = doc.part.numbering_part.numbering_definitions._numbering
        style = doc.styles["List Number"]
        self.base_num_id = int(style.element.pPr.numPr.numId.val)
        num = self.numbering.num_having_numId(self.base_num_id)
        self.abstract_id = int(num.abstractNumId.val)

    def new_list(self):
        abstracts = self.numbering.findall(qn("w:abstractNum"))
        base = next(a for a in abstracts if int(a.get(qn("w:abstractNumId"))) == self.abstract_id)
        clone = copy.deepcopy(base)
        new_abs_id = max(int(a.get(qn("w:abstractNumId"))) for a in abstracts) + 1
        clone.set(qn("w:abstractNumId"), str(new_abs_id))
        nsid = clone.find(qn("w:nsid"))
        if nsid is not None:
            nsid.set(qn("w:val"), f"{0x5A3C0000 + new_abs_id:08X}")
        abstracts[-1].addnext(clone)
        num = self.numbering.add_num(new_abs_id)
        override = num.add_lvlOverride(ilvl=0)
        override.add_startOverride(1)
        return int(num.numId)

    @staticmethod
    def apply(par, num_id):
        ppr = par._p.get_or_add_pPr()
        numpr = ppr.get_or_add_numPr()
        numpr.get_or_add_ilvl().val = 0
        numpr.get_or_add_numId().val = num_id


# ---------------------------------------------------------------- document setup
def setup(doc):
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.0)
    sec.top_margin, sec.bottom_margin = Cm(1.9), Cm(1.8)
    sec.header_distance = sec.footer_distance = Cm(0.9)
    sec.different_first_page_header_footer = True

    normal = doc.styles["Normal"]
    normal.font.name = FONT; normal.font.size = Pt(BODY_PT); normal.font.color.rgb = BODY
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.08

    h1 = doc.styles["Heading 1"]
    h1.font.name = FONT; h1.font.size = Pt(13.5); h1.font.bold = True; h1.font.color.rgb = NAVY
    rfonts = h1.element.rPr.rFonts
    for att in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if rfonts.get(qn(att)) is not None:
            del rfonts.attrib[qn(att)]
    rfonts.set(qn("w:ascii"), FONT); rfonts.set(qn("w:hAnsi"), FONT)
    h1.paragraph_format.space_before = Pt(14); h1.paragraph_format.space_after = Pt(5)
    h1.paragraph_format.keep_with_next = True

    for name in ("List Bullet", "List Number"):
        st = doc.styles[name]
        st.font.name = FONT; st.font.size = Pt(BODY_PT)
        st.paragraph_format.space_after = Pt(3)

    # running header (pages 2+) and footers
    hdr = sec.header.paragraphs[0]
    hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    add_runs(hdr, "Strand Global Macro  ·  Month-End London Fix USD Reversal", size=SMALL_PT, color=GREY)
    para_border(hdr, "bottom", RULE_HEX, 4, 4)
    for footer in (sec.footer, sec.first_page_footer):
        f = footer.paragraphs[0]
        f.paragraph_format.tab_stops.add_tab_stop(Cm(CONTENT_CM), WD_TAB_ALIGNMENT.RIGHT)
        add_runs(f, "Confidential  ·  Internal research, not investment advice", size=SMALL_PT, color=GREY)
        r = f.add_run("\tPage "); r.font.size = Pt(SMALL_PT); r.font.color.rgb = GREY
        add_field(f, "PAGE")
        r = f.add_run(" of "); r.font.size = Pt(SMALL_PT); r.font.color.rgb = GREY
        add_field(f, "NUMPAGES")

    zoom = doc.settings.element.find(qn("w:zoom"))  # python-docx template omits the required percent
    if zoom is not None and zoom.get(qn("w:percent")) is None:
        zoom.set(qn("w:percent"), "100")

    cp = doc.core_properties
    cp.title = "Month-End London Fix USD Reversal"
    cp.subject = "Strategy research report"
    cp.author = "Strand Global Macro Quant Research"
    cp.keywords = "FX, WM/R fix, month-end, systematic strategy"


# ---------------------------------------------------------------- block renderers
def title_block(doc, kicker, title, subtitle, meta):
    if kicker:
        p = spacing(doc.add_paragraph(), 0, 2)
        r = p.add_run(kicker); r.bold = True; r.font.size = Pt(9); r.font.color.rgb = NAVY
        rpr = r._r.get_or_add_rPr(); sp = OxmlElement("w:spacing"); sp.set(qn("w:val"), "30"); put(rpr, sp)
    p = spacing(doc.add_paragraph(), 0, 2)
    r = p.add_run(title); r.bold = True; r.font.size = Pt(24); r.font.color.rgb = NAVY
    p = spacing(doc.add_paragraph(), 0, 8)
    add_runs(p, subtitle, size=12, color=GREY)
    t = doc.add_table(rows=len(meta), cols=2)
    set_table_borders(t, inside_h=None, outer=RULE_HEX)
    set_col_widths(t, [3.4, CONTENT_CM - 3.4])
    for i, (k, v) in enumerate(meta):
        for j, txt in enumerate((k, v)):
            c = t.cell(i, j); set_cell_margins(c, 25, 25, 60, 60)
            par = c.paragraphs[0]; spacing(par, 0, 0)
            add_runs(par, txt, size=9, color=NAVY if j == 0 else BODY, bold=(j == 0) or None)
    spacing(doc.add_paragraph(), 0, 4)


def summary_box(doc, lines, numbering):
    t = doc.add_table(rows=1, cols=1)
    set_table_borders(t, inside_h=None, outer=NAVY_HEX, box=False)
    set_col_widths(t, [CONTENT_CM])
    cell = t.cell(0, 0); set_cell_fill(cell, BOX_HEX); set_cell_margins(cell, 110, 110, 160, 160)
    first = cell.paragraphs[0]
    r = first.add_run("SUMMARY"); r.bold = True; r.font.size = Pt(9); r.font.color.rgb = NAVY
    spacing(first, 0, 4)
    for para in lines:
        p = cell.add_paragraph(); spacing(p, 0, 5)
        add_runs(p, para)
    spacing(doc.add_paragraph(), 0, 2)


def is_numeric(txt):
    t = re.sub(r"\*\*", "", txt).strip()
    return bool(t) and bool(re.fullmatch(r"[-+−>< ]*[\d.,]+%?( / [-\d.,]+%?)?( bp)?", t))


def table_widths(cells, ncol):
    lens = [0] * ncol
    for r in cells:
        for j in range(ncol):
            s = re.sub(r"[*`]", "", r[j] if j < len(r) else "")
            lens[j] = max(lens[j], min(len(s), 70))
    weights = [max(l, 7) for l in lens]
    if ncol == 2:
        weights = [max(weights[0], 14), max(weights[1], 40)]
    total = sum(weights)
    return [CONTENT_CM * w / total for w in weights]


def add_table(doc, rows, caption=None):
    rows = [r for r in rows if not re.fullmatch(r"\|?\s*:?-{2,}.*", r.strip())]
    cells = [[c.strip().replace("\x00", "|") for c in r.replace("\\|", "\x00").strip().strip("|").split("|")] for r in rows]
    ncol = max(len(r) for r in cells)
    if caption:
        cp = spacing(doc.add_paragraph(), 6, 3, keep_next=True)
        m = re.match(r"(Table \d+\.)\s*(.*)", caption)
        r = cp.add_run(m.group(1) + " "); r.bold = True; r.font.size = Pt(9); r.font.color.rgb = NAVY
        add_runs(cp, m.group(2), size=9, color=GREY)
    t = doc.add_table(rows=len(cells), cols=ncol)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(t)
    set_col_widths(t, table_widths(cells, ncol))
    numeric_col = [all(is_numeric(r[j]) or not r[j].strip() for r in cells[1:] if j < len(r)) and j > 0 for j in range(ncol)]
    for i, r in enumerate(cells):
        row_no_split(t.rows[i], header=(i == 0))
        is_total = i > 0 and all((not c.strip()) or c.strip().startswith("**") for c in r[: ncol])
        for j in range(ncol):
            c = t.cell(i, j); set_cell_margins(c)
            p = c.paragraphs[0]; spacing(p, 0, 0, line=1.0)
            txt = r[j] if j < len(r) else ""
            mark_size(p, TABLE_PT)
            if i == 0:
                set_cell_fill(c, NAVY_HEX)
                add_runs(p, txt, size=TABLE_PT, color=RGBColor(0xFF, 0xFF, 0xFF), bold=True)
            else:
                if i % 2 == 0:
                    set_cell_fill(c, BAND_HEX)
                add_runs(p, txt, size=TABLE_PT)
                if j == 0 and ncol == 2:
                    for run in p.runs:
                        run.bold = True; run.font.color.rgb = NAVY
                if is_total:
                    for run in p.runs:
                        run.bold = True
            if numeric_col[j]:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            if i < len(cells) - 1:
                p.paragraph_format.keep_with_next = True
    spacing(doc.add_paragraph(), 0, 2).paragraph_format.line_spacing = 0.8


def add_figure(doc, img, caption, width_cm=14.0):
    p = spacing(doc.add_paragraph(), 6, 0, keep_next=True)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(img), width=Cm(width_cm))
    cp = spacing(doc.add_paragraph(), 2, 8)
    cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    m = re.match(r"(Figure \d+\.)\s*(.*)", caption)
    r = cp.add_run(m.group(1) + " "); r.bold = True; r.font.size = Pt(SMALL_PT + 0.5); r.font.color.rgb = NAVY
    add_runs(cp, m.group(2), size=SMALL_PT + 0.5, color=GREY)


# ---------------------------------------------------------------- driver
def build(md_path: Path, out: Path):
    doc = Document()
    setup(doc)
    numbering = Numbering(doc)
    lines = md_path.read_text().splitlines()

    kicker = title = subtitle = ""
    meta = []
    i = 0
    while i < len(lines) and (lines[i].startswith("::kicker") or lines[i].startswith("# ")
                              or lines[i].startswith("::subtitle") or lines[i].startswith("::meta") or not lines[i].strip()):
        ln = lines[i]
        if ln.startswith("::kicker"):
            kicker = ln[8:].strip()
        elif ln.startswith("# "):
            title = ln[2:].strip()
        elif ln.startswith("::subtitle"):
            subtitle = ln[10:].strip()
        elif ln.startswith("::meta"):
            k, v = ln[6:].split("|", 1); meta.append((k.strip(), v.strip()))
        i += 1
    title_block(doc, kicker, title, subtitle, meta)

    current_num = None
    pending_caption = None
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("::summary"):
            block, para = [], []
            i += 1
            while not lines[i].startswith("::end"):
                if lines[i].strip():
                    para.append(lines[i].strip())
                elif para:
                    block.append(" ".join(para)); para = []
                i += 1
            if para:
                block.append(" ".join(para))
            summary_box(doc, block, numbering)
        elif ln.startswith("::note"):
            p = spacing(doc.add_paragraph(), 0, 6)
            add_runs(p, ln[6:].strip(), size=SMALL_PT, color=GREY, italic=True)
        elif ln.startswith("::pagebreak"):
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        elif re.match(r"Table \d+\.", ln):
            pending_caption = ln.strip()
        elif ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i]); i += 1
            add_table(doc, rows, pending_caption); pending_caption = None
            continue
        elif (m := re.match(r"!\[(.*?)\]\((.*?)\)", ln.strip())):
            add_figure(doc, (md_path.parent / m.group(2)).resolve(), m.group(1))
        elif ln.startswith("## "):
            h = doc.add_heading(ln[3:].strip(), level=1)
            para_border(h, "bottom", RULE_HEX, 4, 3)
            current_num = None
        elif re.match(r"\s*[-*] ", ln):
            p = doc.add_paragraph(style="List Bullet"); add_runs(p, re.sub(r"^\s*[-*] ", "", ln))
            current_num = None
        elif re.match(r"\s*\d+\. ", ln):
            if current_num is None:
                current_num = numbering.new_list()
            p = doc.add_paragraph(style="List Number"); Numbering.apply(p, current_num)
            add_runs(p, re.sub(r"^\s*\d+\. ", "", ln))
        elif ln.strip():
            para = [ln.strip()]
            while i + 1 < len(lines) and lines[i + 1].strip() and not re.match(r"(#|\||::|\s*[-*] |\s*\d+\. |!\[|Table \d+\.)", lines[i + 1]):
                i += 1; para.append(lines[i].strip())
            text = " ".join(para)
            p = doc.add_paragraph()
            # a paragraph that is only a bold label introduces what follows: keep them together
            if re.fullmatch(r"\*\*[^*]+\*\*", text):
                spacing(p, 6, 3, keep_next=True)
            add_runs(p, text)
            current_num = None
        i += 1

    doc.save(out)
    print("wrote", out)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "report/STRATEGY_REPORT.md"
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else root / "report/Strand_MonthEndFix_Report.docx"
    build(src, dst)
