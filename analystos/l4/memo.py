"""Render a verified deck spec as a Word memorandum (Slice 123; house style, Slice 157).

The same verified content the deck draws, laid out the way legal, research, audit, HR,
insurance and financial-crime work is read: who it is for and why, the answer, the
reasoning with numbered exhibits, what the answer rests on, and where every figure comes
from. The memo trusts nothing in the spec it can derive: ``deck.checked_role`` re-verifies
the content and binds it to the accepted engagement before anything is drawn. Every number
is a figure's value printed by ``deck.format_value`` followed by its reference, except the
issue date, the client's own answers in the title block, and exhibit and page numbers.
"""

import io
import re

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

from analystos.l4 import deck, house
from analystos.packs import work as work_products

_TAG_RE = re.compile(r"\[(F[1-9][0-9]{0,2})\]")
INK = RGBColor.from_string(house.INK)
MUTED = RGBColor.from_string(house.MUTED)
ACCENT = RGBColor.from_string(house.ACCENT)
VERDICT = house.VERDICT
BASIS = house.BASIS
TEXT_W = 6.5  # inches between the margins
BODY = 10.5
EFFECT_TEXT = deck.EFFECT_TEXT  # one wording in memo, deck and workbook


# --- text ---------------------------------------------------------------------------

def _run(paragraph, text, size=None, bold=None, italic=None, color=None):
    run = paragraph.add_run(text)
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if italic is not None:
        run.font.italic = italic
    if color is not None:
        run.font.color.rgb = color
    return run


def _rich(paragraph, text, figures, size=None, bold=None, italic=None, color=None):
    """Write ``text`` with each [F#] tag printed as its verified value and a raised reference."""
    pos = 0
    for m in _TAG_RE.finditer(text or ""):
        if m.start() > pos:
            _run(paragraph, text[pos:m.start()], size, bold, italic, color)
        # The space before the reference cannot break, so a value and its source stay together.
        _run(paragraph, deck.format_value(figures[m.group(1)], figures), size, bold, italic, color)
        ref = _run(paragraph, f"\u00a0{m.group(1)}", size, False, False, MUTED)
        ref.font.superscript = True
        pos = m.end()
    if pos < len(text or ""):
        _run(paragraph, text[pos:], size, bold, italic, color)
    return paragraph


def _plain(text, figures):
    """``text`` with tags as "value (F#)", for alternative text and the sources table."""
    return _TAG_RE.sub(lambda m: f"{deck.format_value(figures[m.group(1)], figures)} ({m.group(1)})", text or "")


def source_text(fig, figures):
    if fig["basis"] == "client":
        return f"Client's words: “{fig['quote']}”"
    if fig["basis"] == "computed":
        return f"Calculated: {deck.formula(fig['operation'], fig['inputs'])}"
    return f"Assumption: {_plain(fig['rationale'], figures)}"


# --- document furniture ----------------------------------------------------------------

def _font(style, name, size, color=None, bold=None):
    style.font.name = name
    style.font.size = Pt(size)
    r_pr = style.element.get_or_add_rPr()
    fonts = r_pr.find(qn("w:rFonts"))
    for key in list(fonts.attrib):  # a theme font would win over the named one
        if key.endswith("Theme"):
            del fonts.attrib[key]
    for key in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(key), name)
    if color is not None:
        style.font.color.rgb = color
    if bold is not None:
        style.font.bold = bold
        style.font.italic = False


def _number_headings(doc):
    """Real Word outline numbering on Heading 1 and 2, so sections renumber when edited and
    the numbers never sit in the text."""
    numbering = doc.part.numbering_part.element
    abstract = parse_xml(
        f'<w:abstractNum {nsdecls("w")} w:abstractNumId="900"><w:multiLevelType w:val="multilevel"/>'
        '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:pStyle w:val="Heading1"/>'
        '<w:lvlText w:val="%1."/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="432" w:hanging="432"/></w:pPr></w:lvl>'
        '<w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:pStyle w:val="Heading2"/>'
        '<w:lvlText w:val="%1.%2"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="432" w:hanging="432"/></w:pPr></w:lvl>'
        "</w:abstractNum>")
    first_num = numbering.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(abstract)  # the schema wants every abstractNum before the first num
    else:
        numbering.append(abstract)
    numbering.append(parse_xml(f'<w:num {nsdecls("w")} w:numId="900"><w:abstractNumId w:val="900"/></w:num>'))
    for level, name in enumerate(("Heading 1", "Heading 2")):
        p_pr = doc.styles[name].element.get_or_add_pPr()
        p_pr._insert_numPr(parse_xml(f'<w:numPr {nsdecls("w")}><w:ilvl w:val="{level}"/><w:numId w:val="900"/></w:numPr>'))


def _styles(doc):
    normal = doc.styles["Normal"]
    _font(normal, house.SANS, BODY, INK)
    normal.paragraph_format.space_after = Pt(7)
    normal.paragraph_format.line_spacing = 1.15
    for name, size, before, after in (("Title", 21, 0, 10), ("Heading 1", 14.5, 20, 6), ("Heading 2", 11.5, 13, 4)):
        style = doc.styles[name]
        _font(style, house.SERIF, size, INK if name == "Title" else ACCENT, True)
        style.paragraph_format.space_before, style.paragraph_format.space_after = Pt(before), Pt(after)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.line_spacing = 1.1
    borders = doc.styles["Title"].element.get_or_add_pPr().find(qn("w:pBdr"))
    if borders is not None:
        borders.getparent().remove(borders)
    bullet = doc.styles["List Bullet"]
    bullet.paragraph_format.space_after = Pt(4)
    caption = doc.styles["Caption"]
    _font(caption, house.SANS, 9.5, INK, True)
    caption.paragraph_format.space_before, caption.paragraph_format.space_after = Pt(10), Pt(3)
    caption.paragraph_format.keep_with_next = True
    _number_headings(doc)


def _field(paragraph, code, shown, size=8, color=MUTED, bold=False):
    """A Word field with its current value stored, so a reader that never updates fields
    (a previewer, a parser) still shows something true."""
    for kind, text in (("begin", None), (None, code), ("separate", None), ("shown", shown), ("end", None)):
        run = _run(paragraph, text if kind == "shown" else "", size, bold, False, color)
        if kind in ("begin", "separate", "end"):
            node = OxmlElement("w:fldChar")
            node.set(qn("w:fldCharType"), kind)
            run._r.append(node)
        elif kind is None:
            node = OxmlElement("w:instrText")
            node.set(qn("xml:space"), "preserve")
            node.text = f" {code} "
            run._r.append(node)


def _rule(paragraph, side="bottom", color=house.RULE, size=6, space=4):
    p_pr = paragraph._p.get_or_add_pPr()
    p_pr.insert_element_before(
        parse_xml(f'<w:pBdr {nsdecls("w")}><w:{side} w:val="single" w:sz="{size}" w:space="{space}" w:color="{color}"/></w:pBdr>'),
        "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:spacing", "w:ind", "w:jc", "w:rPr")


def _header_footer(doc, role, engagement):
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.left_margin = section.right_margin = Inches(1)
    section.top_margin, section.bottom_margin = Inches(1), Inches(0.9)
    section.header_distance = section.footer_distance = Inches(0.45)
    head = section.header.paragraphs[0]
    foot = section.footer.paragraphs[0]
    for p in (head, foot):
        p.paragraph_format.tab_stops.clear_all()
        p.paragraph_format.tab_stops.add_tab_stop(Inches(TEXT_W), WD_TAB_ALIGNMENT.RIGHT)
        p.paragraph_format.space_after = Pt(0)
    _run(head, "AnalystOS", 8, True, False, ACCENT)
    _run(head, f"\t{role['title']}", 8, False, False, MUTED)
    _rule(head)
    _run(foot, f"{house.long_date(engagement['created'])}  |  Engagement {engagement['id']}\tPage ", 8, False, False, MUTED)
    _field(foot, "PAGE", "1")
    _run(foot, " of ", 8, False, False, MUTED)
    _field(foot, "NUMPAGES", "1")
    _rule(foot, "top")


# --- tables ----------------------------------------------------------------------------

def _shade(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def _frame_table(table, widths, inside=True):
    """Fixed column widths, horizontal rules only, and comfortable cell margins."""
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    width = tbl_pr.find(qn("w:tblW"))
    width.set(qn("w:type"), "dxa")
    width.set(qn("w:w"), str(int(TEXT_W * 1440)))
    inner = f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{house.RULE}"/>' if inside else ""
    tbl_pr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}><w:top w:val="single" w:sz="8" w:space="0" w:color="{house.ACCENT}"/>'
        f'<w:bottom w:val="single" w:sz="8" w:space="0" w:color="{house.ACCENT}"/>{inner}</w:tblBorders>'))
    layout = tbl_pr.find(qn("w:tblLayout"))
    if layout is not None:  # the schema wants tblBorders before tblLayout
        tbl_pr.remove(layout)
        tbl_pr.append(layout)
    tbl_pr.append(parse_xml(
        f'<w:tblCellMar {nsdecls("w")}><w:top w:w="50" w:type="dxa"/><w:left w:w="80" w:type="dxa"/>'
        '<w:bottom w:w="50" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar>'))
    look = tbl_pr.find(qn("w:tblLook"))
    if look is not None:
        tbl_pr.remove(look)
        tbl_pr.append(look)
    scale = TEXT_W / sum(widths)
    for column, width in zip(table.columns, widths):
        column.width = Inches(width * scale)
    for row in table.rows:
        for cell, width in zip(row.cells, widths):
            cell.width = Inches(width * scale)
        tr_pr = row._tr.get_or_add_trPr()
        tr_pr.append(OxmlElement("w:cantSplit"))


def _table(doc, header, rows, figures, widths, size=9, right=(), strong=None, plain=False):
    """``strong`` is the row to emphasise; ``right`` the numeric columns; ``plain`` writes
    cells as they are (no figure tags to print)."""
    table = doc.add_table(rows=1 + len(rows), cols=len(header))
    for r, values in enumerate([header] + rows):
        for c, value in enumerate(values):
            cell = table.cell(r, c)
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.08
            if c in right:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            if r == 0:
                _run(p, value, size, True, False, ACCENT)
                p.paragraph_format.keep_with_next = True
                _shade(cell, house.ACCENT_SOFT)
            else:
                bold = True if strong == r - 1 else None
                _run(p, value, size, bold) if plain else _rich(p, value, figures, size, bold)
    _frame_table(table, widths)
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    _gap(doc)
    return table


def _gap(doc, points=6):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = Pt(points)
    return p


def _title_block(doc, role, engagement):
    rows = house.context_lines(engagement)
    rows.insert(1, ("Prepared by", f"AnalystOS, {role['title']}"))
    rows.insert(2, ("Date", house.long_date(engagement["created"])))
    line = house.boundary_line(role)
    if line:
        rows.append(("Status", line))
    table = doc.add_table(rows=len(rows), cols=2)
    for r, (label, text) in enumerate(rows):
        for cell, value, color, bold in ((table.cell(r, 0), label, MUTED, True), (table.cell(r, 1), text, INK, None)):
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.08
            _run(p, value, 9.5, bold, None, color)
    _frame_table(table, (1.2, 5.3), inside=False)
    _gap(doc)


def _headline_figures(doc, content, figures):
    """The answer's own figures, large: the numbers a reader will repeat."""
    ids = list(dict.fromkeys(m.group(1) for m in _TAG_RE.finditer(content["answer"])))[:4]
    if len(ids) < 2:
        return
    table = doc.add_table(rows=1, cols=len(ids))
    for cell, fid in zip(table.rows[0].cells, ids):
        fig = figures[fid]
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(1)
        _run(p, deck.standing_value(fig, figures), 17 if len(ids) < 4 else 15, True, False, ACCENT)
        p = cell.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.05
        _run(p, fig["label"], 8.5)
        ref = _run(p, f"\u00a0{fid}", 8.5, False, False, MUTED)
        ref.font.superscript = True
        note = house.assumption_note(fig, figures)
        if note:
            _run(p, f" ({note})", 8.5, None, True, MUTED)
    _frame_table(table, [1] * len(ids))
    _gap(doc)


# --- sections --------------------------------------------------------------------------

def _label(doc, text, after=2):
    p = doc.add_paragraph()
    p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(6), Pt(after)
    p.paragraph_format.keep_with_next = True
    _run(p, text, BODY, True, False, ACCENT)
    return p


def _bullet(doc, text, figures):
    return _rich(doc.add_paragraph(style="List Bullet"), text, figures)


def _exhibit(doc, number, chart, figures):
    """The branch's chart as a numbered exhibit with a source line and alternative text."""
    charted = [figures[fid] for fid in chart["figure_ids"]]
    caption = doc.add_paragraph(style="Caption")
    _run(caption, "Exhibit ")
    _field(caption, "SEQ Exhibit \\* ARABIC", str(number), 9.5, INK, True)
    _run(caption, ". ")
    _rich(caption, chart["title"], figures)
    assumed = [house.rests_on_assumption(f, figures) for f in charted]
    if not all(house.can_draw(label) for label in chart["labels"]):
        # A label in a script the bundled face lacks: Word has fonts for it, a picture would show boxes.
        _table(doc, ["Item", "Value"], [[label, f"[{f['id']}]"] for label, f in zip(chart["labels"], charted)], figures, (4.0, 2.5))
        note = doc.add_paragraph()
        _run(note, "Source: figures " + ", ".join(f["id"] for f in charted) + ", listed in the appendix.", 8, None, None, MUTED)
        return
    png, height = house.bar_chart_png(chart["labels"], [f["value"] for f in charted],
                                      [deck.standing_value(f, figures) for f in charted], assumed, TEXT_W)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = True
    picture = p.add_run().add_picture(io.BytesIO(png), width=Inches(TEXT_W), height=Inches(height))
    values = "; ".join(f"{label}: {deck.standing_value(f, figures)} ({f['id']})" for label, f in zip(chart["labels"], charted))
    picture._inline.docPr.set("descr", f"Bar chart. {_plain(chart['title'], figures)} {values}.")
    picture._inline.docPr.set("title", "Exhibit")
    note = doc.add_paragraph()
    _run(note, "Source: figures " + ", ".join(f["id"] for f in charted) + ", listed in the appendix."
         + (" Lighter bars are, or depend on, an assumption." if any(assumed) else ""), 8, None, None, MUTED)


def _finding(doc, branch, figures, exhibit):
    heading = doc.add_heading(level=2)
    _rich(heading, branch["finding"], figures)
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    _run(p, branch["branch"], 9.5, None, True, MUTED)
    for point in branch.get("points", []):
        _bullet(doc, point, figures)
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(6)
    _run(p, "Implication. ", None, True, None, ACCENT)
    _rich(p, branch["so_what"], figures)
    if isinstance(branch.get("chart"), dict):
        _exhibit(doc, exhibit, branch["chart"], figures)
        exhibit += 1
    if branch.get("hypotheses"):
        _table(doc, ["Hypothesis considered", "Assessment"],
               [[h["text"], VERDICT[h["verdict"]]] for h in branch["hypotheses"]], figures, (5.2, 1.3))
    return exhibit


def _work(doc, item, figures):
    """One role-written work product (Slice 126), every number printed from its figure."""
    kind = item["kind"]
    _run(doc.add_heading(level=2), work_products.title_of(item))
    if kind == "draft":
        p = doc.add_paragraph()
        _run(p, f"For: {item['for']}", 9.5, None, True, MUTED)
        for text in item["body"]:
            p = _rich(doc.add_paragraph(), text, figures)
            p.paragraph_format.left_indent = Inches(0.3)
            p.paragraph_format.right_indent = Inches(0.3)
    elif kind == "register":
        _table(doc, ["Item", "Rating", "Owner", "Status", "Action"],
               [[r["item"], r["rating"].title(), r["owner"], r["status"].title(), r["action"]] for r in item["rows"]],
               figures, (2.2, 0.7, 1.15, 0.85, 2.0), 8.5)
    elif kind == "case_file":
        for heading, key in (("Facts", "facts"), ("Evidence", "evidence"), ("Open questions", "open_questions")):
            if item.get(key):
                _label(doc, heading)
                for line in item[key]:
                    _bullet(doc, line, figures)
        p = doc.add_paragraph()
        _run(p, "For decision by a qualified person: ", None, True, None, ACCENT)
        _rich(p, item["for_decision"], figures)
    elif kind == "reconciliation":
        rows = [[item["side_a"]["label"], f"[{item['side_a']['figure_id']}]", "side A"]]
        rows += [[line["label"], f"[{line['figure_id']}]", EFFECT_TEXT[line["effect"]]] for line in item.get("items", [])]
        rows.append([item["side_b"]["label"], f"[{item['side_b']['figure_id']}]", "side B"])
        _table(doc, ["Line", "Amount", "Effect"], rows, figures, (3.4, 1.3, 1.8), right=(1,))
        p = doc.add_paragraph()
        _run(p, "The sides agree once every item is applied; code checked this on the verified figures.", 9, None, True, MUTED)
        if item.get("entries"):
            _label(doc, "Proposed entries, for approval")
            _table(doc, ["Debit", "Credit", "Amount", "Memo"],
                   [[e["debit"], e["credit"], f"[{e['figure_id']}]", e["memo"]] for e in item["entries"]],
                   figures, (1.5, 1.5, 1.1, 2.4), right=(2,))
    elif kind == "plan":
        _table(doc, ["When", "Task", "Owner", "Done when"],
               [[st["when"], st["task"], st["owner"], st["done_when"]] for st in item["steps"]],
               figures, (0.9, 2.5, 1.2, 1.9))
    elif kind == "code":
        p = doc.add_paragraph()
        _run(p, work_products.LANGUAGE_NAMES[item["language"]] + " \u00b7 ", 9.5, True, None, MUTED)
        _rich(p, item["purpose"], figures, 9.5, color=MUTED)
        p = doc.add_paragraph()
        _run(p, "Draft: not run or reviewed. Numbers inside the code are not figures.", 9, None, True, MUTED)
        run = doc.add_paragraph().add_run(item["code"])
        run.font.name = "Courier New"
        run.font.size = Pt(8.5)


def _assumptions_and_limits(doc, content, figures):
    """What the answer rests on that nobody has shown to be true: every assumption figure and
    every hypothesis the client's information could not settle."""
    assumptions = [f for f in content["figures"] if f["basis"] == "assumption"]
    dependent = [f for f in content["figures"] if house.assumption_note(f, figures) == "depends on an assumption"]
    untested = [h["text"] for b in content["issue_tree"] for h in b.get("hypotheses", []) if h["verdict"] == "untested"]
    _run(doc.add_heading(level=1), "Assumptions and limits")
    doc.add_paragraph("This memorandum relies on the information the client gave for this engagement. "
                      "That information was not independently audited.")
    if assumptions:
        _label(doc, "Assumptions used", 4)
        _table(doc, ["Assumption", "Value", "Why it was used"],
               [[f["label"], f"[{f['id']}]", f["rationale"]] for f in assumptions], figures, (2.2, 1.0, 3.3), right=(1,))
    if dependent:
        p = doc.add_paragraph()
        _run(p, "These figures are calculated from an assumption and move with it: ")
        _rich(p, "; ".join(f"{f['label']}, [{f['id']}]" for f in dependent) + ".", figures)
    if untested:
        _label(doc, "Not settled by the information provided")
        for text in untested:
            _bullet(doc, text, figures)
    if not assumptions and not untested:
        doc.add_paragraph("No assumed figure was used, and no hypothesis was left untested.")


def render_memo(spec, engagement, catalog=None):
    """Word (.docx) bytes for a deck spec, or ValueError. See the module docstring."""
    role = deck.checked_role(spec, engagement, catalog)
    content = spec["content"]
    figures = {f["id"]: f for f in content["figures"]}
    try:
        doc = Document()
        _styles(doc)
        _header_footer(doc, role, engagement)

        kicker = doc.add_paragraph()
        kicker.paragraph_format.space_after = Pt(4)
        _run(kicker, "MEMORANDUM", 9, True, False, MUTED)
        _run(doc.add_paragraph(style="Title"), content["key_question"])
        _title_block(doc, role, engagement)

        def section(text):
            _run(doc.add_heading(level=1), text)

        section("Executive summary")
        _rich(doc.add_paragraph(), content["answer"], figures, 11.5, True)
        for bullet in content["exec_summary"]:
            _bullet(doc, bullet, figures)
        _headline_figures(doc, content, figures)

        section("Background")
        _rich(doc.add_paragraph(), content["situation"], figures)
        _rich(doc.add_paragraph(), content["complication"], figures)

        section("Findings")
        exhibit = 1
        for branch in content["issue_tree"]:
            exhibit = _finding(doc, branch, figures, exhibit)

        rec = content["recommendation"]
        section("Options and recommendation")
        chosen = next((i for i, o in enumerate(content["options"]) if deck.same_option(o["name"], rec["option"])), None)
        _table(doc, ["Option", "What it means", "Effort"],
               [[o["name"] + (" (recommended)" if i == chosen else ""), o["description"], o["effort"].title()]
                for i, o in enumerate(content["options"])], figures, (1.8, 3.9, 0.8), strong=chosen)
        p = doc.add_paragraph()
        _run(p, "Recommendation: " + rec["option"] + ". ", None, True, None, ACCENT)
        _rich(p, rec["rationale"], figures)

        if content.get("work"):
            section("Work product")
            for item in content["work"]:
                _work(doc, item, figures)

        section("Implementation")
        _table(doc, ["When", "Action"], [[step["horizon"] if i == 0 else "", action]
                                         for step in content["roadmap"] for i, action in enumerate(step["actions"])],
               figures, (1.2, 5.3))
        _label(doc, "How progress will be measured", 4)
        _table(doc, ["Measure", "Target"], [[k["name"], k["target"]] for k in content["kpis"]], figures, (2.8, 3.7))
        section("Risks")
        _table(doc, ["Risk", "Mitigation"], [[r["risk"], r["mitigation"]] for r in content["risks"]], figures, (3.1, 3.4))

        _assumptions_and_limits(doc, content, figures)

        section("Appendix: source of every figure")
        doc.add_paragraph("Each number in this memorandum carries a reference to a row below: the client's own words, "
                          "a stated calculation, or a labelled assumption.")
        _table(doc, ["Ref", "Figure", "Value", "Basis", "Where it comes from"],
               [[f["id"], f["label"], deck.value_cell(f, figures), BASIS[f["basis"]], source_text(f, figures)]
                for f in content["figures"]], figures, (0.45, 1.8, 1.05, 0.85, 2.35), 8, right=(2,), plain=True)
        foot = doc.add_paragraph()
        _run(foot, f"Engagement {spec['engagement_id']} · spec sha256 {deck.spec_digest(spec)}", 7, None, None, MUTED)

        props = doc.core_properties
        props.title = content["key_question"][:250]
        props.author = "AnalystOS"
        props.last_modified_by = "AnalystOS"
        props.subject = role["title"]
        props.comments = ""  # the library template's own comment
        props.keywords = f"{deck.SPEC_FORMAT}; engagement {spec['engagement_id']}; spec sha256 {deck.spec_digest(spec)}"
        buffer = io.BytesIO()
        doc.save(buffer)
        return buffer.getvalue()
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001 - a drawing failure is reported, never raised raw
        raise ValueError(f"could not write the memo: {type(exc).__name__}") from exc
