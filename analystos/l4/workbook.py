"""Render a verified deck spec as an Excel workbook (Slice 123; house style, Slice 157).

For finance, accounting and data work: the same verified content, laid out so a reader can
audit every number by clicking it, and change an input to see what moves.

- **Summary**: who it is for, the answer, the headline figures (linked to Inputs) and one
  line saying whether the live calculations still equal the issued ones.
- **Inputs**: every figure, one row each. A client figure's cell holds the client's value
  and its quote; an assumption holds its value and rationale; a calculated figure's cell is
  a live Excel formula over the cells of its inputs, written from the same operation the
  verifier recomputed, so Excel recalculates what the deck states.
- **Findings**, **Exhibits** (native charts over the Inputs cells), **Options**, **Plan**,
  **Measures**, **Risks**, then the role's own work products.
- **Checks**: every calculation, live, beside the value as issued.

Colour convention: blue is a typed input, black a calculation, green a link to another sheet.
Every formula cell also stores its value, so a previewer or Excel's Protected View, which do
not calculate, show the right number. ``deck.checked_role`` re-verifies the content and binds
it to the accepted engagement before anything is written.
"""

import io
import re
import zipfile
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.layout import Layout, ManualLayout
from openpyxl.chart.series import DataPoint
from openpyxl.chart.text import RichText
from openpyxl.drawing.line import LineProperties
from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties
from openpyxl.drawing.text import Font as DrawingFont
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from analystos.l4 import deck, house
from analystos.packs import work as work_products

_TAG_RE = re.compile(r"\[(F[1-9][0-9]{0,2})\]")
HEAD_FILL = PatternFill("solid", fgColor=house.ACCENT)
SOFT_FILL = PatternFill("solid", fgColor=house.ACCENT_SOFT)
ASSUMED_FILL = PatternFill("solid", fgColor=house.ASSUMPTION_FILL)
HEAD_FONT = Font(name=house.SANS, size=10, bold=True, color="FFFFFF")
TEXT_FONT = Font(name=house.SANS, size=10, color=house.INK)
BOLD_FONT = Font(name=house.SANS, size=10, bold=True, color=house.INK)
LABEL_FONT = Font(name=house.SANS, size=11, bold=True, color=house.ACCENT)
NOTE_FONT = Font(name=house.SANS, size=9, color=house.MUTED)
TITLE_FONT = Font(name=house.SERIF, size=16, bold=True, color=house.INK)
INPUT_FONT = Font(name=house.SANS, size=10, color=house.INPUT_BLUE)
CALC_FONT = Font(name=house.SANS, size=10, color="000000")
LINK_FONT = Font(name=house.SANS, size=10, color=house.LINK_GREEN)
HAIR = Border(bottom=Side(style="thin", color=house.RULE))
WRAP = Alignment(wrap_text=True, vertical="top")
RIGHT = Alignment(horizontal="right", vertical="top")
AFTER_NUMBER = Alignment(wrap_text=True, vertical="top", indent=1)  # keeps text clear of the number on its left
BASIS = house.BASIS
VALUE_COL = "C"
TOLERANCE = "0.000001"  # relative: floating-point noise passes, a changed input does not


def formula(operation, refs):
    """The Excel formula for a calculated figure over its input cells, mirroring the
    verifier's recomputation (``analyze._recompute`` and the consulting pack's two extra
    operations). ``refs`` are cell addresses in input order."""
    if operation == "sum":
        return f"=SUM({','.join(refs)})"
    if operation in ("difference", "remainder"):
        return "=" + refs[0] + "".join(f"-{r}" for r in refs[1:])
    if operation == "average":
        return f"=AVERAGE({','.join(refs)})"
    if operation == "ratio":
        return f"={refs[0]}/{refs[1]}"
    if operation == "growth_percent":
        return f"=({refs[1]}-{refs[0]})/{refs[0]}*100"
    if operation == "percent_of_total":
        return f"={refs[0]}/{refs[1]}*100"
    if operation == "product":
        return "=" + "*".join(refs)
    if operation == "percent_of":
        return f"={refs[0]}*{refs[1]}/100"
    raise ValueError(f"no formula for operation {operation!r}")


def _plain(text, figures):
    return _TAG_RE.sub(lambda m: f"{deck.format_value(figures[m.group(1)], figures)} ({m.group(1)})", text or "")


def _number_format(fig, figures=None):
    """The Excel format that shows ``fig`` with the decimals ``deck.format_value`` prints, so a
    cell and the sentence beside it never disagree. The cell keeps the full value."""
    shown = re.search(r"[0-9][0-9,]*(?:\.([0-9]+))?", deck.format_value(fig, figures))
    decimals = len(shown.group(1) or "") if shown else 0
    digits = "#,##0" + ("." + "0" * decimals if decimals else "")
    if fig["unit"] == "usd":
        return f'"$"{digits};-"$"{digits}'
    if fig["unit"] == "points" and not decimals:
        return f'[=1]{digits}" pt";[=-1]-{digits}" pt";{digits}" pts"'
    printed = deck.quoted_unit(fig, figures).replace('"', "")
    if printed:
        return f'{digits}" {printed}"'
    return digits + {"percent": '"%"', "points": '" pts"', "ratio": '"x"', "months": '" months"'}.get(fig["unit"], "")


def _only_our_formulas(wb, own):
    """Store every text cell as text (Slice 124 review): openpyxl turns any string that starts
    with "=" into a live formula, so model- or client-written text such as
    '=HYPERLINK("...")' would otherwise run in Excel. Only the calculation cells this module
    wrote (``own``) stay formulas."""
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if (ws.title, cell.coordinate) in own:
                    continue
                if isinstance(cell.value, str) and cell.data_type == "f":
                    cell.data_type = "s"


class _Book:
    """The workbook being written, with the value of every formula cell this module writes:
    ``live`` is both the list of cells allowed to be formulas and what each one shows."""

    def __init__(self, content):
        self.wb = Workbook()
        self.wb.remove(self.wb.active)
        self.content = content
        self.figures = {f["id"]: f for f in content["figures"]}
        self.row_of = {f["id"]: i for i, f in enumerate(content["figures"], start=2)}
        self.live = {}

    def plain(self, text):
        return _plain(text, self.figures)

    def formula(self, ws, coordinate, text, value, number_format=None, font=CALC_FONT):
        cell = ws[coordinate]
        cell.value = text
        cell.font = font
        cell.alignment = RIGHT
        if number_format:
            cell.number_format = number_format
        self.live[(ws.title, coordinate)] = value
        return cell

    def link(self, ws, coordinate, fid):
        """A cell that shows a figure by pointing at its Inputs cell."""
        fig = self.figures[fid]
        return self.formula(ws, coordinate, f"=Inputs!{VALUE_COL}{self.row_of[fid]}", fig["value"], _number_format(fig, self.figures), LINK_FONT)


def _header(ws, row, titles, right=()):
    for c, title in enumerate(titles, start=1):
        cell = ws.cell(row=row, column=c, value=title)
        cell.font, cell.fill = HEAD_FONT, HEAD_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="right" if c in right else "left",
                                   indent=1 if c - 1 in right and c not in right else 0)
    ws.row_dimensions[row].height = 20


def _widths(ws, widths):
    for i, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width


def _finish(ws, first_row=1, border_from=None):
    """Row heights that fit the wrapped text (not every viewer sizes rows itself), rules
    between data rows, and a style for every cell not already given one."""
    for row in ws.iter_rows(min_row=first_row):
        lines = 1.0
        for cell in row:
            if cell.value is None:
                continue
            if cell.font == Font() or cell.font.name != house.SANS and cell.font.name != house.SERIF and cell.font.name != "Courier New":
                cell.font = TEXT_FONT
            if cell.alignment.vertical is None:
                cell.alignment = WRAP
            if isinstance(cell.value, str) and not cell.value.startswith("=") and cell.alignment.wrap_text:
                size = cell.font.size or 10
                width_in = (ws.column_dimensions[get_column_letter(cell.column)].width or 8.43) * 7 / 96 - 0.08
                height = sum(house.text_height([part or " "], size, width_in, leading=1.0) for part in cell.value.split("\n"))
                lines = max(lines, height * 72 / 10 * 1.28)
        if ws.row_dimensions[row[0].row].height is None:
            ws.row_dimensions[row[0].row].height = max(15, round(lines * 10 + 5))
        if border_from is not None and row[0].row >= border_from:
            for cell in row:
                cell.border = HAIR


def _sheet(book, title, header, rows, widths):
    ws = book.wb.create_sheet(title)
    _header(ws, 1, header)
    for r, row in enumerate(rows, start=2):
        for c, value in enumerate(row, start=1):
            ws.cell(row=r, column=c, value=value)
    _widths(ws, widths)
    _finish(ws, 2, 2)
    ws.freeze_panes = "A2"
    return ws


def _summary(book, role, spec, engagement):
    ws = book.wb.create_sheet("Summary", 0)
    content, figures = book.content, book.figures
    _widths(ws, (20, 60, 18, 26))
    row = 1

    def line(text, font=TEXT_FONT, column=1, span=4, gap=0):
        nonlocal row
        row += gap
        cell = ws.cell(row=row, column=column, value=text)
        cell.font, cell.alignment = font, WRAP
        width = sum(ws.column_dimensions[get_column_letter(i)].width for i in range(column, column + span)) * 7 / 96 - 0.08
        if span > 1:
            ws.merge_cells(start_row=row, start_column=column, end_row=row, end_column=column + span - 1)
        height = house.text_height([text], font.size, width, leading=1.28) * 72 + 5
        ws.row_dimensions[row].height = max(ws.row_dimensions[row].height or 0, 15, round(height))
        row += 1

    line("AnalystOS · " + role["title"], NOTE_FONT)
    line(content["key_question"], TITLE_FONT)
    context = house.context_lines(engagement)
    context.insert(1, ("Prepared by", f"AnalystOS, {role['title']}"))
    context.insert(2, ("Date", house.long_date(engagement["created"])))
    if house.boundary_line(role):
        context.append(("Status", house.boundary_line(role)))
    row += 1
    for label, text in context:
        ws.cell(row=row, column=1, value=label).font = Font(name=house.SANS, size=10, bold=True, color=house.MUTED)
        ws.cell(row=row, column=1).alignment = WRAP
        line(text, TEXT_FONT, 2, 3)

    line("Executive summary", LABEL_FONT, gap=1)
    line(book.plain(content["answer"]), BOLD_FONT)
    for bullet in content["exec_summary"]:
        line("• " + book.plain(bullet))

    ids = list(dict.fromkeys(m.group(1) for text in [content["answer"], *content["exec_summary"]]
                             for m in _TAG_RE.finditer(text)))[:8]
    if ids:
        line("Headline figures", LABEL_FONT, gap=1)
        for c, title in enumerate(("Ref", "Figure", "Value", "Basis"), start=1):
            cell = ws.cell(row=row, column=c, value=title)
            cell.font, cell.fill = HEAD_FONT, HEAD_FILL
            cell.alignment = Alignment(horizontal="right" if c == 3 else "left", vertical="center", indent=1 if c == 4 else 0)
        row += 1
        for fid in ids:
            fig = figures[fid]
            note = house.assumption_note(fig, figures)
            basis = BASIS[fig["basis"]] + (f", {note}" if note.startswith("depends") else "")
            for c, value in ((1, fid), (2, fig["label"]), (4, basis)):
                cell = ws.cell(row=row, column=c, value=value)
                cell.font, cell.alignment, cell.border = TEXT_FONT, AFTER_NUMBER if c == 4 else WRAP, HAIR
            book.link(ws, f"C{row}", fid).border = HAIR
            tall = max(house.text_height([fig["label"]], 10, 60 * 7 / 96, leading=1.28),
                       house.text_height([basis], 10, 26 * 7 / 96 - 0.08, leading=1.28))
            ws.row_dimensions[row].height = max(16, round(tall * 72 + 5))
            row += 1

    line("Background", LABEL_FONT, gap=1)
    line(book.plain(content["situation"]))
    line(book.plain(content["complication"]))

    line("Integrity", LABEL_FONT, gap=1)
    last = len(content["figures"]) + 1
    agree = "Every figure equals the value as issued."
    book.formula(ws, f"A{row}", f'=IF(COUNTIF(Checks!F2:F{last},"Agrees")=ROWS(Checks!F2:F{last}),'
                                f'"{agree}","A figure has changed since issue: see the Checks sheet.")', agree, font=BOLD_FONT)
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=4)
    ws[f"A{row}"].alignment = WRAP
    row += 1
    line("This workbook relies on the information the client gave for this engagement. That information was not "
         "independently audited.")
    line("Colour convention", LABEL_FONT, gap=1)
    line("Blue: a typed input, from the client's own words or a labelled assumption (shaded).", INPUT_FONT)
    line("Black: a calculation, live over its inputs.", CALC_FONT)
    line("Green: a link to a cell on another sheet.", LINK_FONT)
    line(f"Engagement {spec['engagement_id']} · spec sha256 {deck.spec_digest(spec)}", Font(name=house.SANS, size=8, color=house.MUTED), gap=1)


def _inputs(book):
    ws = book.wb.create_sheet("Inputs")
    figures = book.figures
    _header(ws, 1, ["Ref", "Figure", "Value", "Shown as", "Basis", "Where it comes from"], right=(3, 4))
    for fig in book.content["figures"]:
        r = book.row_of[fig["id"]]
        if fig["basis"] == "computed":
            where = f"Calculated: {deck.formula(fig['operation'], fig['inputs'])}"
            if house.rests_on_assumption(fig, figures):
                where += " (depends on an assumption)"
        elif fig["basis"] == "client":
            where = f"Client's words: “{fig['quote']}”"
        else:
            where = f"Assumption: {_plain(fig['rationale'], figures)}"
        for c, value in enumerate([fig["id"], fig["label"], None, deck.standing_value(fig, book.figures), BASIS[fig["basis"]], where], start=1):
            if value is not None:
                ws.cell(row=r, column=c, value=value)
        ws.cell(row=r, column=4).alignment = RIGHT
        ws.cell(row=r, column=5).alignment = AFTER_NUMBER
        if fig["basis"] == "computed":
            book.formula(ws, f"C{r}", formula(fig["operation"], [f"{VALUE_COL}{book.row_of[x]}" for x in fig["inputs"]]),
                         fig["value"], _number_format(fig, book.figures))
        else:
            cell = ws.cell(row=r, column=3, value=fig["value"])
            cell.font, cell.alignment, cell.number_format = INPUT_FONT, RIGHT, _number_format(fig, book.figures)
            if fig["basis"] == "assumption":
                for c in range(1, 7):
                    ws.cell(row=r, column=c).fill = ASSUMED_FILL
    _widths(ws, (6, 44, 16, 16, 12, 66))
    _finish(ws, 2, 2)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{len(figures) + 1}"


def _exhibits(book):
    """Each branch's chart as a native Excel chart whose bars are links to the Inputs cells."""
    charts = [b["chart"] for b in book.content["issue_tree"] if isinstance(b.get("chart"), dict)]
    if not charts:
        return
    ws = book.wb.create_sheet("Exhibits")
    _widths(ws, (34, 16, 8, 3, 14, 14, 14, 14, 14))
    row = 1
    for chart in charts:
        ws.cell(row=row, column=1, value=book.plain(chart["title"])).font = LABEL_FONT
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=9)
        ws.cell(row=row, column=1).alignment = WRAP
        ws.row_dimensions[row].height = 32 if len(chart["title"]) > 90 else 18
        head = row + 1
        for c, title in enumerate(("Bar", "Value", "Ref"), start=1):
            cell = ws.cell(row=head, column=c, value=title)
            cell.font, cell.fill = HEAD_FONT, HEAD_FILL
            cell.alignment = Alignment(horizontal="right" if c == 2 else "left", indent=1 if c == 3 else 0)
        for i, (label, fid) in enumerate(zip(chart["labels"], chart["figure_ids"]), start=1):
            ws.cell(row=head + i, column=1, value=label).border = HAIR
            ws.cell(row=head + i, column=3, value=fid).border = HAIR
            book.link(ws, f"B{head + i}", fid).border = HAIR
            for c in (1, 3):
                ws.cell(row=head + i, column=c).font, ws.cell(row=head + i, column=c).alignment = TEXT_FONT, AFTER_NUMBER if c == 3 else WRAP
        last = head + len(chart["figure_ids"])
        if any(house.rests_on_assumption(book.figures[f], book.figures) for f in chart["figure_ids"]):
            note = ws.cell(row=last + 1, column=1, value="Lighter bars are, or depend on, an assumption.")
            note.font, note.alignment = NOTE_FONT, WRAP
            ws.row_dimensions[last + 1].height = 26
        bar = BarChart()
        bar.type, bar.style, bar.legend, bar.gapWidth = "bar", None, None, 60
        bar.roundedCorners = False
        bar.graphical_properties = GraphicalProperties(noFill=True, ln=LineProperties(noFill=True))
        bar.add_data(Reference(ws, min_col=2, min_row=head + 1, max_row=last), titles_from_data=False)
        bar.set_categories(Reference(ws, min_col=1, min_row=head + 1, max_row=last))
        series = bar.series[0]
        series.graphicalProperties = GraphicalProperties(solidFill=house.ACCENT)
        series.invertIfNegative = False
        for i, fid in enumerate(chart["figure_ids"]):
            if house.rests_on_assumption(book.figures[fid], book.figures):
                series.dPt.append(DataPoint(idx=i, invertIfNegative=False, spPr=GraphicalProperties(solidFill=house.ASSUMED)))
        series.dLbls = DataLabelList()
        series.dLbls.showVal = True
        for flag in ("showSerName", "showCatName", "showLegendKey", "showPercent"):
            setattr(series.dLbls, flag, False)
        # Labels sit past the end of a bar, so the bars stop short of the chart's edge.
        series.dLbls.dLblPos = "outEnd"
        bar.layout = Layout(manualLayout=ManualLayout(layoutTarget="inner", xMode="edge", yMode="edge", x=0.3, y=0.04, w=0.52, h=0.92))
        series.dLbls.txPr = bar.x_axis.txPr = RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=CharacterProperties(
            sz=900, latin=DrawingFont(typeface=house.SANS), solidFill=house.INK)), endParaRPr=CharacterProperties())])
        bar.x_axis.scaling.orientation = "maxMin"  # first row at the top
        bar.x_axis.delete, bar.y_axis.delete = False, True
        bar.x_axis.tickLblPos = "low"
        bar.y_axis.majorGridlines = None
        if all(book.figures[f]["value"] >= 0 for f in chart["figure_ids"]):
            bar.y_axis.scaling.min = 0
        bar.width, bar.height = 15.5, max(4.5, 1.1 * len(chart["figure_ids"]) + 2)
        ws.add_chart(bar, f"E{head}")
        row = head + max(len(chart["figure_ids"]) + 3, int(bar.height / 0.5) + 2)


def _checks(book):
    """Every figure, live, against the value this workbook was issued with: a changed input
    shows here even when no calculation uses it, because the sentences still quote it."""
    ws = book.wb.create_sheet("Checks")
    _header(ws, 1, ["Ref", "Figure", "Live value", "As issued", "Difference", "Result"], right=(3, 4, 5))
    for r, fig in enumerate(book.content["figures"], start=2):
        ws.cell(row=r, column=1, value=fig["id"])
        ws.cell(row=r, column=2, value=fig["label"])
        book.link(ws, f"C{r}", fig["id"])
        issued = ws.cell(row=r, column=4, value=fig["value"])
        issued.font, issued.alignment, issued.number_format = INPUT_FONT, RIGHT, _number_format(fig, book.figures)
        book.formula(ws, f"E{r}", f"=C{r}-D{r}", 0, _number_format(fig, book.figures))
        book.formula(ws, f"F{r}", f'=IF(ABS(E{r})<={TOLERANCE}*MAX(1,ABS(D{r})),"Agrees","Changed")', "Agrees")
        ws[f"F{r}"].alignment = AFTER_NUMBER
    _widths(ws, (6, 52, 18, 18, 16, 14))
    _finish(ws, 2, 2)
    ws.freeze_panes = "A2"


EFFECT_SIGN = {"add_to_a": ("a", 1), "subtract_from_a": ("a", -1), "add_to_b": ("b", 1), "subtract_from_b": ("b", -1)}
TITLES = {"draft": "Draft", "register": "Register", "case_file": "Case file", "reconciliation": "Reconciliation",
          "plan": "Plan", "code": "Code"}


def _work_sheet(book, n, item):
    """One sheet per role-written work product (Slice 126). A reconciliation's amounts and
    adjusted balances are live formulas over the Inputs cells, so Excel shows they agree."""
    kind, figures, plain = item["kind"], book.figures, book.plain
    ws = book.wb.create_sheet(f"{TITLES[kind]} {n}"[:31])
    widths = {"register": (46, 10, 26, 14, 50), "reconciliation": (44, 18, 22, 60), "plan": (16, 50, 26, 50)}.get(kind, (110,))
    _widths(ws, widths)
    title = ws.cell(row=1, column=1, value=work_products.title_of(item))
    title.font = Font(name=house.SERIF, size=13, bold=True, color=house.INK)
    if len(widths) > 1:
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(widths))
    title.alignment = WRAP
    ws.row_dimensions[1].height = 36 if len(work_products.title_of(item)) > 80 else 22

    def put(values, font=None):
        row = ws.max_row + 1
        for c, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=c, value=value)
            if font:
                cell.font = font
        return row

    if kind == "draft":
        put(["For: " + item["for"]], NOTE_FONT)
        for text in item["body"]:
            put([plain(text)])
    elif kind == "register":
        _header(ws, 2, ["Item", "Rating", "Owner", "Status", "Action"])
        for r in item["rows"]:
            put([plain(r["item"]), r["rating"].title(), r["owner"], r["status"].title(), plain(r["action"])])
    elif kind == "case_file":
        for heading, key in (("Facts", "facts"), ("Evidence", "evidence"), ("Open questions", "open_questions")):
            if item.get(key):
                put([heading], LABEL_FONT)
                for line in item[key]:
                    put(["\u2022 " + plain(line)])
        put(["For decision by a qualified person: " + plain(item["for_decision"])], BOLD_FONT)
    elif kind == "reconciliation":
        _header(ws, 2, ["Line", "Amount", "Effect"], right=(2,))
        start = 3
        lines = [(item["side_a"]["label"], item["side_a"]["figure_id"], "side A")]
        lines += [(l["label"], l["figure_id"], l["effect"]) for l in item.get("items", [])]
        lines.append((item["side_b"]["label"], item["side_b"]["figure_id"], "side B"))
        for label, fid, effect in lines:
            row = put([label, None, deck.EFFECT_TEXT.get(effect, effect)])
            book.link(ws, f"B{row}", fid)
            ws.cell(row=row, column=3).alignment = AFTER_NUMBER
        total = {"a": figures[lines[0][1]]["value"], "b": figures[lines[-1][1]]["value"]}
        parts = {"a": [f"B{start}"], "b": [f"B{start + len(lines) - 1}"]}
        for i, (_, fid, effect) in enumerate(lines[1:-1], start=1):
            side, sign = EFFECT_SIGN[effect]
            parts[side].append(("+" if sign > 0 else "-") + f"B{start + i}")
            total[side] += sign * figures[fid]["value"]
        money = _number_format(figures[lines[0][1]], book.figures)
        for label, text, value, note in (("Side A adjusted", "=" + "".join(parts["a"]), total["a"], "live formula"),
                                         ("Side B adjusted", "=" + "".join(parts["b"]), total["b"], "live formula"),
                                         ("Difference", None, total["a"] - total["b"], "zero when reconciled")):
            row = put([label, None, note], BOLD_FONT)
            book.formula(ws, f"B{row}", text or f"=ROUND(B{row - 2}-B{row - 1},2)", value if text else round(value, 2), money, BOLD_FONT)
            ws.cell(row=row, column=3).alignment = AFTER_NUMBER
            for c in range(1, 4):
                ws.cell(row=row, column=c).fill = SOFT_FILL
        if item.get("entries"):
            put([" "])
            put(["Proposed entries, for approval"], LABEL_FONT)
            _header(ws, ws.max_row + 1, ["Debit", "Credit", "Amount", "Memo"], right=(3,))
            for e in item["entries"]:
                row = put([e["debit"], e["credit"], None, plain(e["memo"])])
                book.link(ws, f"C{row}", e["figure_id"])
                ws.cell(row=row, column=4).alignment = AFTER_NUMBER
    elif kind == "plan":
        _header(ws, 2, ["When", "Task", "Owner", "Done when"])
        for st in item["steps"]:
            put([st["when"], plain(st["task"]), st["owner"], plain(st["done_when"])])
    elif kind == "code":
        put([work_products.LANGUAGE_NAMES[item["language"]] + " \u00b7 " + plain(item["purpose"])], NOTE_FONT)
        put(["Draft: not run or reviewed. Numbers inside the code are not figures."], NOTE_FONT)
        for line in item["code"].splitlines():
            put([line], Font(name="Courier New", size=10, color=house.INK))
    _finish(ws, 2, 3 if kind in ("register", "plan") else None)


def _print_setup(wb, role, engagement):
    """Every sheet prints on whole pages, headed, dated and numbered."""
    def safe(text):  # "&" starts a code in an Excel header
        return text.replace("&", "&&")
    for ws in wb.worksheets:
        ws.sheet_view.showGridLines = False
        ws.sheet_view.zoomScale = 100
        ws.page_setup.orientation = "portrait" if ws.title == "Summary" else "landscape"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_margins.left = ws.page_margins.right = 0.6
        ws.page_margins.top = ws.page_margins.bottom = 0.75
        if ws.freeze_panes == "A2":
            ws.print_title_rows = "1:1"
        ws.oddHeader.left.text = "AnalystOS"
        ws.oddHeader.right.text = safe(role["title"])
        ws.oddFooter.left.text = house.long_date(engagement["created"])
        ws.oddFooter.center.text = "&A"
        ws.oddFooter.right.text = "Page &P of &N"
        for part in (ws.oddHeader.left, ws.oddHeader.right, ws.oddFooter.left, ws.oddFooter.center, ws.oddFooter.right):
            part.size, part.font = 8, f"{house.SANS},Regular"


_CELL_RE = re.compile(r'<c r="([A-Z]+[0-9]+)"([^>]*)><f>(.*?)</f><v\s*/?>(?:</v>)?</c>', re.DOTALL)


def _store_values(data, titles, live):
    """``data`` with each formula cell's value stored beside its formula. openpyxl writes
    formulas with an empty value, which a viewer that does not calculate shows as blank.
    Raises if any formula is left without one: a half-filled file is worse than none."""
    out, stored = io.BytesIO(), set()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            blob = source.read(info.filename)
            m = re.fullmatch(r"xl/worksheets/sheet([0-9]+)\.xml", info.filename)
            if m:
                title = titles[int(m.group(1)) - 1]

                def fill(cell):
                    key = (title, cell.group(1))
                    value = live[key]
                    stored.add(key)
                    attrs = re.sub(r'\s+t="[^"]*"', "", cell.group(2))
                    if isinstance(value, str):
                        return f'<c r="{cell.group(1)}"{attrs} t="str"><f>{cell.group(3)}</f><v>{escape(value)}</v></c>'
                    return f'<c r="{cell.group(1)}"{attrs}><f>{cell.group(3)}</f><v>{float(value)!r}</v></c>'
                blob = _CELL_RE.sub(fill, blob.decode("utf-8")).encode("utf-8")
            target.writestr(info, blob)
    if stored != set(live):
        raise ValueError("a formula cell has no stored value")
    return out.getvalue()


def render_workbook(spec, engagement, catalog=None):
    """Excel (.xlsx) bytes for a deck spec, or ValueError. See the module docstring."""
    role = deck.checked_role(spec, engagement, catalog)
    content = spec["content"]
    try:
        book = _Book(content)
        _inputs(book)
        _summary(book, role, spec, engagement)

        findings = []
        for branch in content["issue_tree"]:
            hyps = "\n".join(f"{house.VERDICT[h['verdict']]}: {book.plain(h['text'])}" for h in branch.get("hypotheses", []))
            findings.append([branch["branch"], book.plain(branch["finding"]),
                             "\n".join("• " + book.plain(p) for p in branch.get("points", [])),
                             hyps, book.plain(branch["so_what"])])
        _sheet(book, "Findings", ["Question", "Finding", "Evidence", "Hypotheses considered", "Implication"], findings, (22, 36, 48, 40, 38))
        _exhibits(book)
        rec = content["recommendation"]
        options = _sheet(book, "Options", ["Option", "What it means", "Effort", "Recommendation"],
                         [[o["name"], book.plain(o["description"]), o["effort"].title(),
                           "Recommended. " + book.plain(rec["rationale"]) if deck.same_option(o["name"], rec["option"]) else ""]
                          for o in content["options"]], (30, 58, 10, 60))
        for r, o in enumerate(content["options"], start=2):
            if deck.same_option(o["name"], rec["option"]):
                for c in range(1, 5):
                    options.cell(row=r, column=c).fill = SOFT_FILL
                options.cell(row=r, column=1).font = BOLD_FONT
        _sheet(book, "Plan", ["When", "Action"],
               [[step["horizon"], book.plain(a)] for step in content["roadmap"] for a in step["actions"]], (18, 100))
        _sheet(book, "Measures", ["Measure", "Target"], [[k["name"], book.plain(k["target"])] for k in content["kpis"]], (48, 70))
        _sheet(book, "Risks", ["Risk", "Mitigation"],
               [[book.plain(r["risk"]), book.plain(r["mitigation"])] for r in content["risks"]], (58, 60))
        for n, item in enumerate(content.get("work") or [], start=1):
            _work_sheet(book, n, item)
        _checks(book)
        _only_our_formulas(book.wb, book.live)
        _print_setup(book.wb, role, engagement)
        book.wb.active = 0
        for ws in book.wb.worksheets:
            ws.sheet_view.tabSelected = ws.title == "Summary"
        book.wb.calculation.fullCalcOnLoad = True

        props = book.wb.properties
        props.title = content["key_question"][:250]
        props.creator = "AnalystOS"
        props.lastModifiedBy = "AnalystOS"
        props.subject = role["title"]
        props.keywords = f"{deck.SPEC_FORMAT}; engagement {spec['engagement_id']}; spec sha256 {deck.spec_digest(spec)}"
        buffer = io.BytesIO()
        book.wb.save(buffer)
        return _store_values(buffer.getvalue(), book.wb.sheetnames, book.live)
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001 - a drawing failure is reported, never raised raw
        raise ValueError(f"could not write the workbook: {type(exc).__name__}") from exc
