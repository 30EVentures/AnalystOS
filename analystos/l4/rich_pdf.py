"""L4 - a real, server-generated PDF for the rich (v4) report, matching
``analystos.l4.rich_export``'s own visual system (a KPI strip, charts,
boxed outlook/insight/disclosure-gap blocks) as faithfully as a print
medium allows - ``reportlab``, not "open the HTML and print" (the same
guarantee Slice 24 already gives the flat report's own PDF). See
specs/slice-48/spec.md.

Charts here are **not** the inline-SVG strings ``analystos.l4.charts``
builds - ``reportlab`` doesn't render SVG - but the exact same resolved
``(labels, values)`` and the exact same ``_detect_chart_type`` decision
``rich_export`` already makes, drawn with ``reportlab``'s own graphics
primitives instead. One shape decision, two renderers - the PDF is never
a second, independent guess at what kind of chart the data is.

Typography: the real IBM Plex Sans/Serif/Mono font files (SIL Open Font
License - redistributable), bundled under ``analystos/l4/fonts/``,
registered with ``reportlab`` at import time - not the built-in base
fonts, so the PDF's typography is the same family the HTML/browser-print
version already uses, not just a same-role stand-in.
"""

import io
import re
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, CondPageBreak, Frame, HRFlowable, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Paragraph, Spacer,
    Table, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String

from analystos.l4 import house
from analystos.l4.basis import UNCLEAR, basis_text
from analystos.l4.charts import columns, line_range, needs_rows
from analystos.l4.headings import GAPS_HEADING, OUTLOOK_HEADING, QUESTIONS_HEADING, WATCH_HEADING
from analystos.l4.report_data import all_figures, changes, cited_figures, figure_row, method, prepared, timeline
from analystos.l4.export import _BOLD_RE, display_value, format_shown, value_in
from analystos.l4.rich_export import (
    NOTE_RE,
    NOT_MEANINGFUL,
    plain,
    _FORWARD_HORIZONS,
    _PLACEHOLDER_RE,
    BASIS_NOTE,
    _as_text,
    _detect_chart_type,
    _resolve_chart,
    chart_format,
    chart_light,
    chart_note,
    delta_text,
    note_text,
)

_FONTS_DIR = Path(__file__).resolve().parent / "fonts"


def _register_fonts():
    families = {
        "IBMPlexSans": ("IBMPlexSans-Regular.ttf", "IBMPlexSans-SemiBold.ttf"),
        "IBMPlexSerif": ("IBMPlexSerif-Regular.ttf", "IBMPlexSerif-SemiBold.ttf"),
        "IBMPlexMono": ("IBMPlexMono-Regular.ttf", "IBMPlexMono-SemiBold.ttf"),
    }
    for family, (regular, bold) in families.items():
        pdfmetrics.registerFont(TTFont(family, str(_FONTS_DIR / regular)))
        pdfmetrics.registerFont(TTFont(f"{family}-Bold", str(_FONTS_DIR / bold)))
        registerFontFamily(
            family, normal=family, bold=f"{family}-Bold", italic=family, boldItalic=f"{family}-Bold",
        )


_register_fonts()

# One semantic color system, the same roles rich_export's own CSS custom
# properties already use - never a second, drifting palette.
_INK = colors.HexColor("#" + house.INK)
_INK_SOFT = colors.HexColor("#" + house.MUTED)
_VERIFIED = colors.HexColor("#" + house.ACCENT)
_POS = colors.HexColor("#1E6B45")
_INTERP = colors.HexColor("#7A5C1E")
_INTERP_BG = colors.HexColor("#F8F5EC")
_NEG = colors.HexColor("#9B2C2C")
_PANEL = colors.HexColor("#" + house.ACCENT_SOFT)
_RULE = colors.HexColor("#" + house.RULE)

_PAGE_SIZE = letter
_MARGIN = 0.9 * inch
_LEFT = _MARGIN + 6  # reportlab pads its frame by 6pt: everything lines up on the text, not the frame
_RIGHT = _PAGE_SIZE[0] - _LEFT
_COVER_LEFT = _MARGIN + 0.2 * inch
_WIDTH = _RIGHT - _LEFT

_STYLES = {
    "title": ParagraphStyle("title", fontName="IBMPlexSerif-Bold", fontSize=21, leading=26, textColor=_INK, spaceAfter=6),
    "sub": ParagraphStyle("sub", fontName="IBMPlexSans", fontSize=9.5, leading=13, textColor=_INK_SOFT),
    "h2": ParagraphStyle(
        "h2", fontName="IBMPlexSerif-Bold", fontSize=17, leading=22, textColor=_VERIFIED,
        spaceBefore=16, spaceAfter=6, keepWithNext=1,
    ),
    "outlook_h2": ParagraphStyle(
        "outlook_h2", fontName="IBMPlexSerif-Bold", fontSize=14, leading=18, textColor=_INTERP, spaceAfter=8,
    ),
    "body": ParagraphStyle("body", fontName="IBMPlexSans", fontSize=10, leading=15, textColor=_INK, spaceAfter=8),
    "interp_tag": ParagraphStyle(
        "interp_tag", fontName="IBMPlexSans-Bold", fontSize=7.5, leading=10, textColor=_INTERP, spaceAfter=4,
    ),
    "interp_body": ParagraphStyle(
        "interp_body", fontName="IBMPlexSans", fontSize=10, leading=15, textColor=_INK,
    ),
    "outlook_interp": ParagraphStyle(
        "outlook_interp", fontName="IBMPlexSans", fontSize=10, leading=15, textColor=_INK, spaceAfter=0,
    ),
    "bullet": ParagraphStyle("bullet", fontName="IBMPlexSans", fontSize=10, leading=15, textColor=_INK, spaceAfter=5,
                             leftIndent=14, bulletIndent=2),
    "caption": ParagraphStyle("caption", fontName="IBMPlexSans-Bold", fontSize=9.5, leading=13, textColor=_INK,
                              spaceBefore=6, spaceAfter=4, keepWithNext=1),
    "cell": ParagraphStyle("cell", fontName="IBMPlexSans", fontSize=9, leading=12.5, textColor=_INK),
    "cell_right": ParagraphStyle("cell_right", fontName="IBMPlexSans", fontSize=9, leading=12.5, textColor=_INK, alignment=TA_RIGHT),
    "cell_bold": ParagraphStyle("cell_bold", fontName="IBMPlexSans-Bold", fontSize=9, leading=12.5, textColor=_INK),
    "cell_bold_right": ParagraphStyle("cell_bold_right", fontName="IBMPlexSans-Bold", fontSize=9, leading=12.5, textColor=_INK, alignment=TA_RIGHT),
    "cell_head": ParagraphStyle("cell_head", fontName="IBMPlexSans-Bold", fontSize=8.5, leading=11, textColor=colors.white),
    "cell_head_right": ParagraphStyle("cell_head_right", fontName="IBMPlexSans-Bold", fontSize=8.5, leading=11, textColor=colors.white,
                                      alignment=TA_RIGHT),
    "body_tight": ParagraphStyle("body_tight", fontName="IBMPlexSans", fontSize=10.5, leading=15.5, textColor=_INK),
    "lead": ParagraphStyle("lead", fontName="IBMPlexSerif-Bold", fontSize=14, leading=21, textColor=_INK, spaceAfter=10),
    "cover_title": ParagraphStyle("cover_title", fontName="IBMPlexSerif-Bold", fontSize=30, leading=38, textColor=_INK),
    "cover_sub": ParagraphStyle("cover_sub", fontName="IBMPlexSans", fontSize=12, leading=18, textColor=_INK_SOFT),
    "cover_head": ParagraphStyle("cover_head", fontName="IBMPlexSans-Bold", fontSize=10, leading=14, textColor=_VERIFIED, spaceAfter=4),
    "contents": ParagraphStyle("contents", fontName="IBMPlexSans", fontSize=10, leading=12.5, textColor=_INK),
    "kpi_label": ParagraphStyle("kpi_label", fontName="IBMPlexSans", fontSize=8.5, leading=11, textColor=_INK_SOFT),
    "kpi_value": ParagraphStyle("kpi_value", fontName="IBMPlexSerif-Bold", fontSize=20, leading=26, textColor=_INK),
    "kpi_delta_pos": ParagraphStyle("kpi_delta_pos", fontName="IBMPlexSans", fontSize=8.5, textColor=_POS),
    "kpi_delta_neg": ParagraphStyle("kpi_delta_neg", fontName="IBMPlexSans", fontSize=8.5, textColor=_NEG),
    "kpi_basis": ParagraphStyle("kpi_basis", fontName="IBMPlexSans", fontSize=7, leading=9, textColor=_INTERP),
    "chart_basis": ParagraphStyle("chart_basis", fontName="IBMPlexSans", fontSize=8, leading=11, textColor=_INK_SOFT, spaceAfter=8),
    "kpi_delta_neutral": ParagraphStyle("kpi_delta_neutral", fontName="IBMPlexSans", fontSize=8.5, textColor=_INK_SOFT),
    "footnote": ParagraphStyle("footnote", fontName="IBMPlexSans", fontSize=8, leading=11, textColor=_INK),
    "footnote_heading": ParagraphStyle(
        "footnote_heading", fontName="IBMPlexSerif-Bold", fontSize=13.5, leading=18, textColor=_VERIFIED, spaceBefore=14,
        spaceAfter=6, keepWithNext=1,
    ),
    "hash": ParagraphStyle("hash", fontName="IBMPlexMono", fontSize=7, leading=10, textColor=_INK_SOFT, spaceAfter=8),
}

_TAG_RE = re.compile(r"\[(GUIDANCE|PROJECTED|NON-GAAP|FROM IMAGE|UNCLEAR WHICH)\]")
_TAG_COLOR = _INTERP.hexval()[2:]  # "#RRGGBB" -> "RRGGBB", reportlab's own hex form
_VERIFIED_HEX = _VERIFIED.hexval()[2:]


def _substitute_pdf(text, segments, source_hash, currency_unit, footnote_number, footnotes):
    """The PDF-markup counterpart to ``rich_export._substitute`` - same
    footnote-numbering and tag logic, a plain ``[n]``/``[TAG]`` marker
    left in the text exactly the way that function does, converted to
    real ``reportlab`` markup only by ``_para_pdf_markup`` below, after
    the surrounding text has been XML-escaped - so nothing inserted here
    is ever escaped a second time.
    """
    def _sub(match):
        index = int(match.group(1))
        segment = segments[index]
        if index not in footnote_number:
            footnote_number[index] = len(footnotes) + 1
            footnotes.append(note_text(segment, currency_unit))
        n = footnote_number[index]
        rendered = plain(segment["what"] if segment.get("type") == "event" else value_in(match.string[match.end():], segment, currency_unit))
        horizon = segment.get("horizon", "reported")
        h_tag = f" [{horizon.upper()}]" if horizon in _FORWARD_HORIZONS else ""
        g_tag = " [NON-GAAP]" if segment.get("gaap_status") == "non_gaap" else ""
        i_tag = " [FROM IMAGE]" if segment.get("source") == "image" else ""
        u_tag = f" [{UNCLEAR.upper()}]" if segment.get("attribution") == "unresolved" else ""
        return f"{rendered}{h_tag}{g_tag}{i_tag}{u_tag}\u00a0⟦#{n}⟧"

    return _PLACEHOLDER_RE.sub(_sub, plain(text))


def _para_pdf_markup(text):
    """Escape a paragraph, then turn ``**bold**``, a plain ``[n]``
    footnote marker, and a plain ``[TAG]`` marker into real ``reportlab``
    inline markup - in that order, so nothing inserted here is escaped a
    second time. Mirrors ``analystos.l4.export._para_pdf_markup``'s exact
    escape-then-convert order for the flat PDF path.
    """
    esc = xml_escape(text)
    esc = _BOLD_RE.sub(lambda m: f"<b>{m.group(1)}</b>", esc)
    esc = _TAG_RE.sub(lambda m: f'<font size="6.5" color="#{_TAG_COLOR}">{m.group(1)}</font>', esc)
    esc = NOTE_RE.sub(
        lambda m: f'<super><font size="6.5" color="#{_VERIFIED_HEX}">{m.group(1)}</font></super>', esc,
    )
    return esc


def _kpi_strip_table(kpis, segments, currency_unit):
    if not kpis:
        return None
    cells = []
    for k in kpis:
        vi = k.get("value_fact", -1)
        if not isinstance(vi, int) or not (0 <= vi < len(segments)):
            continue
        seg = segments[vi]
        if seg.get("value") is None:
            continue
        block = [
            Paragraph(xml_escape(k.get("label") or ""), _STYLES["kpi_label"]),
            Paragraph(xml_escape(display_value(seg, currency_unit)), _STYLES["kpi_value"]),
        ]
        di = k.get("delta_fact", -1)
        if isinstance(di, int) and 0 <= di < len(segments):
            dseg = segments[di]
            if dseg.get("operation") == "growth_percent" and delta_text(dseg, currency_unit) != NOT_MEANINGFUL:
                cls = "kpi_delta_pos" if (dseg.get("value") or 0) >= 0 else "kpi_delta_neg"
            else:
                cls = "kpi_delta_neutral"
            block.append(Paragraph(xml_escape(delta_text(dseg, currency_unit)), _STYLES[cls]))
        basis = basis_text(seg, segments[di]) if isinstance(di, int) and 0 <= di < len(segments) else basis_text(seg)
        if basis:
            block.append(Paragraph(xml_escape(basis.upper()), _STYLES["kpi_basis"]))
        cells.append(block)
    if not cells:
        return None
    per_row = 3 if len(cells) in (3, 5, 6) else min(len(cells), 4)
    rows = [cells[i:i + per_row] for i in range(0, len(cells), per_row)]
    rows[-1] += [""] * (per_row - len(rows[-1]))
    table = Table(rows, colWidths=[_WIDTH / per_row] * per_row)
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEABOVE", (0, 0), (-1, 0), 1.25, _VERIFIED),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, _RULE),
        ("LINEAFTER", (0, 0), (-2, -1), 0.5, _RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    return table


def _boxed_block(flowables, bg, border=None):
    """A single-cell Table with a background/border - the print
    equivalent of a CSS "boxed" panel (the insight/outlook/disclosure-gap
    treatment), and, wrapped in KeepTogether by every caller, never split
    across a page boundary."""
    t = Table([[flowables]], colWidths=[_WIDTH], splitInRow=1)  # a panel longer than a page continues on the next
    style = [
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
        ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    if border:
        style.append(("BOX", (0, 0), (-1, -1), 1, border))
    t.setStyle(TableStyle(style))
    return t


def _label(drawing, text, x, y, width, size=8):
    """A chart label under its bar or point, wrapped to at most three lines."""
    lines = house.clip_lines(house.wrap(str(text), house.font(100), width / size * 100), 3)
    for i, line in enumerate(lines):
        drawing.add(String(x, y - i * size * 1.2, line, fontName="IBMPlexSans", fontSize=size, fillColor=_INK_SOFT, textAnchor="middle"))


def _value(drawing, text, x, y):
    drawing.add(String(x, y, text, fontName="IBMPlexSans-Bold", fontSize=8.5, fillColor=_INK, textAnchor="middle"))


def _pdf_rows(labels, values, fmt, currency_unit, light):
    """The bar chart on its side, for labels too long to sit under a column (as the SVG does)."""
    bars, (low, high) = columns("bar", values, fmt, currency_unit, light)
    label_w, room, size = 170, 58, 8
    wrapped = [house.clip_lines(house.wrap(str(t), house.font(100), (label_w - 8) / size * 100), 3) for t in labels]
    rows = [max(20, size * 1.2 * len(lines) + 7) for lines in wrapped]
    height = sum(rows) + 6
    d = Drawing(_WIDTH, height)
    left = label_w + (room if low < 0 else 0)

    def x_of(value):
        return left + (value - low) / (high - low) * (_WIDTH - left - room)
    y = height - 2
    for (start, end, color, text), lines, row in zip(bars, wrapped, rows):
        middle = y - row / 2
        x0, x1 = x_of(min(start, end)), x_of(max(start, end))
        d.add(Rect(x0, middle - 6, max(x1 - x0, 0.75), 12, fillColor=colors.HexColor(color), strokeColor=None))
        d.add(String(x0 - 4 if end < 0 else x1 + 4, middle - 3, text, fontName="IBMPlexSans-Bold", fontSize=8.5, fillColor=_INK,
                     textAnchor="end" if end < 0 else "start"))
        for i, line in enumerate(lines):
            d.add(String(label_w - 6, middle - 3 - (i - (len(lines) - 1) / 2) * size * 1.2, line, fontName="IBMPlexSans",
                         fontSize=size, fillColor=_INK_SOFT, textAnchor="end"))
        y -= row
    d.add(Line(x_of(0), 2, x_of(0), height - 2, strokeColor=_INK_SOFT, strokeWidth=0.75))
    return d


def _pdf_columns(kind, labels, values, fmt, currency_unit, light):
    """Bars and bridges, from the same geometry the SVG draws (``charts.columns``)."""
    if needs_rows(kind, labels, _WIDTH, 8):
        return _pdf_rows(labels, values, fmt, currency_unit, light)
    bars, (low, high) = columns(kind, values, fmt, currency_unit, light)
    height, pad_t, pad_b = 175, 16, 46 if low < 0 else 36
    d = Drawing(_WIDTH, height)
    plot_h = height - pad_t - pad_b
    slot = _WIDTH / len(values)
    bar_w = min(slot * 0.55, 72)

    def y_of(value):
        return pad_b + (value - low) / (high - low) * plot_h
    for i, ((start, end, color, text), label) in enumerate(zip(bars, labels)):
        middle = (i + 0.5) * slot
        bottom, top = y_of(min(start, end)), y_of(max(start, end))
        d.add(Rect(middle - bar_w / 2, bottom, bar_w, max(top - bottom, 0.75), fillColor=colors.HexColor(color), strokeColor=None))
        _value(d, text, middle, bottom - 11 if kind == "bar" and end < 0 else top + 4)
        _label(d, label, middle, pad_b - (24 if low < 0 else 13), slot - 6)
        if kind == "waterfall" and i < len(bars) - 1:
            level = y_of(end)
            d.add(Line(middle + bar_w / 2, level, middle + slot - bar_w / 2, level, strokeColor=_INK_SOFT, strokeWidth=0.5, strokeDashArray=[2, 2]))
    d.add(Line(0, y_of(0), _WIDTH, y_of(0), strokeColor=_INK_SOFT, strokeWidth=0.75))
    return d


def _pdf_bar_chart(labels, values, fmt, currency_unit, light=()):
    return _pdf_columns("bar", labels, values, fmt, currency_unit, light)


def _pdf_waterfall_chart(labels, values, fmt, currency_unit, light=()):
    return _pdf_columns("waterfall", labels, values, fmt, currency_unit, light)


def _pdf_line_chart(labels, values, fmt, currency_unit, light=()):
    height, pad_x, pad_t, pad_b = 175, 34, 18, 34
    d = Drawing(_WIDTH, height)
    low, high, _ = line_range(values)
    plot_h = height - pad_t - pad_b
    step = (_WIDTH - 2 * pad_x) / max(len(values) - 1, 1)
    points = [(pad_x + i * step, pad_b + (v - low) / ((high - low) or 1) * plot_h) for i, v in enumerate(values)]
    d.add(Line(0, pad_b, _WIDTH, pad_b, strokeColor=_INK_SOFT, strokeWidth=0.75))
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        d.add(Line(x1, y1, x2, y2, strokeColor=_VERIFIED, strokeWidth=1.75))
    for i, ((x, y), value, label) in enumerate(zip(points, values, labels)):
        fill = colors.HexColor("#" + house.ASSUMED) if i < len(light) and light[i] else _VERIFIED
        d.add(Circle(x, y, 3, fillColor=fill, strokeColor=None))
        _value(d, format_shown(value, fmt, currency_unit), x, y + 7)
        _label(d, label, x, pad_b - 13, step - 6)
    return d


_PDF_CHART_RENDERERS = {"bar": _pdf_bar_chart, "line": _pdf_line_chart, "waterfall": _pdf_waterfall_chart}


def _chart_flowable(chart, segments, currency_unit):
    """The PDF counterpart to ``rich_export._chart_html`` - same
    resolution and the exact same ``_detect_chart_type`` decision (Slice
    47), so the PDF is never a second guess at chart type. The waterfall
    tie-out check is the same post-hoc safety layer, kept independent of
    the detector, exactly as the HTML renderer keeps it.
    """
    resolved = _resolve_chart(chart, segments)
    if resolved is None:
        return None
    labels, values = resolved
    chart_type = _detect_chart_type(labels, values)
    renderer = _PDF_CHART_RENDERERS.get(chart_type)
    if renderer is None:
        return None
    if chart_type == "waterfall":
        if len(values) < 3 or abs(values[0] + sum(values[1:-1]) - values[-1]) > 0.01 * max(abs(values[-1]), 1.0):
            return None
    drawing = renderer(labels, values, chart_format(chart, segments), currency_unit, chart_light(chart, segments))
    if drawing.height > 7 * inch:
        return None  # taller than a page once captioned: the section's table shows its figures instead
    return drawing, chart_note(chart, segments, chart_type, values)


class _Report(BaseDocTemplate):
    """Two passes: the first learns where each heading falls and how many pages there are, so
    the contents list and "Page 2 of 5" are right in the second."""

    def __init__(self, buffer, draw_page, draw_cover, **kwargs):
        super().__init__(buffer, **kwargs)
        body = Frame(_LEFT, 0.85 * inch, _WIDTH, _PAGE_SIZE[1] - 1.8 * inch, 0, 0, 0, 0, id="body")
        cover = Frame(_COVER_LEFT, 0.85 * inch, _RIGHT - _COVER_LEFT, _PAGE_SIZE[1] - 2.0 * inch, 0, 0, 0, 0, id="cover")
        self.addPageTemplates([PageTemplate("cover", [cover], onPage=draw_cover), PageTemplate("body", [body], onPage=draw_page)])
        self.total = self._pages = 0

    def beforeDocument(self):
        self.total = self._pages

    def afterPage(self):
        self._pages = self.page

    def afterFlowable(self, flowable):
        text = getattr(flowable, "contents_text", None)
        if text:
            key = f"h{self.seq.nextf('heading')}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(text, key, 0)
            self.notify("TOCEntry", (0, xml_escape(text), self.page, key))


def _furniture(title, issued):
    """The rule and lines every page carries; the first page's title stands in for its header."""
    shown = title
    while pdfmetrics.stringWidth(shown, "IBMPlexSans", 8) > _WIDTH - 1.2 * inch and len(shown) > 1:
        shown = shown[:-2].rstrip() + "…"

    def footer(canvas, doc, left):
        canvas.setStrokeColor(_RULE)
        canvas.setLineWidth(0.5)
        canvas.setFont("IBMPlexSans", 8)
        canvas.setFillColor(_INK_SOFT)
        canvas.line(left, 0.68 * inch, _RIGHT, 0.68 * inch)
        canvas.drawString(left, 0.5 * inch, "Prepared by AnalystOS" + (f"  |  {issued}" if issued else ""))
        canvas.drawRightString(_RIGHT, 0.5 * inch, f"Page {doc.page} of {doc.total or doc.page}")

    def draw(canvas, doc):
        canvas.saveState()
        footer(canvas, doc, _LEFT)
        top = _PAGE_SIZE[1] - 0.6 * inch
        canvas.line(_LEFT, top - 5, _RIGHT, top - 5)
        canvas.drawString(_LEFT, top, "AnalystOS")
        canvas.drawRightString(_RIGHT, top, shown)
        canvas.restoreState()

    def cover(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(_VERIFIED)
        canvas.rect(0, 0, 0.35 * inch, _PAGE_SIZE[1], stroke=0, fill=1)
        canvas.setFont("IBMPlexSans-Bold", 12)
        canvas.drawString(_COVER_LEFT, _PAGE_SIZE[1] - 0.95 * inch, "AnalystOS")
        footer(canvas, doc, _COVER_LEFT)
        canvas.restoreState()
    return draw, cover


def _table(rows, header, weights, right=(), bold=(0,)):
    """A ruled table in the deck's style: navy header, hairlines, a header on every page."""
    def cell(text, c, head=False):
        style = _STYLES["cell_head" if head else "cell_bold" if c in bold else "cell"]
        if c in right:
            style = _STYLES[style.name + "_right"]
        return Paragraph(text, style)
    total = sum(weights)
    table = Table([[cell(xml_escape(h), c, True) for c, h in enumerate(header)]] + [[cell(t, c) for c, t in enumerate(row)] for row in rows],
                  colWidths=[_WIDTH * w / total for w in weights], repeatRows=1, splitInRow=1, spaceBefore=4, spaceAfter=10)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), _VERIFIED), ("LINEBELOW", (0, 1), (-1, -1), 0.5, _RULE),
        ("VALIGN", (0, 0), (-1, 0), "MIDDLE"), ("VALIGN", (0, 1), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    return table


def _implication(markup):
    """The deck's "Implication" band."""
    band = Table([[Paragraph(f'<font name="IBMPlexSans-Bold" color="#{_VERIFIED_HEX}">Implication:</font> {markup}', _STYLES["body_tight"])]],
                 colWidths=[_WIDTH], splitInRow=1, spaceBefore=6, spaceAfter=10)
    band.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), _PANEL), ("LINEBEFORE", (0, 0), (0, -1), 3, _VERIFIED),
        ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 9)]))
    return band


def render_rich_pdf(report, segments, source_hash, currency_unit="actual", issued=None):
    """Render ``report`` as real PDF bytes - the same four verified
    inputs ``analystos.l4.rich_export.render_rich_report`` takes, so both
    renderers are driven from identical data, never a re-derivation from
    the HTML. See the module docstring and specs/slice-48/spec.md.
    """
    fn_num, footnotes = {}, []
    segments = prepared(segments)

    def markup(text):
        return _para_pdf_markup(_substitute_pdf(text, segments, source_hash, currency_unit, fn_num, footnotes))

    def paras(items, style=_STYLES["body"]):
        return [Paragraph(markup(p["text"]), style) for p in items]

    def note(index):
        """The number of a figure's note, written now if the text has not cited it yet."""
        if index not in fn_num:
            fn_num[index] = len(footnotes) + 1
            footnotes.append(note_text(segments[index], currency_unit))
        return str(fn_num[index])

    def heading(text):
        para = Paragraph(xml_escape(text), _STYLES["h2"])
        para.contents_text = text
        return para

    def opened(title, flowables):
        """A heading that never sits alone at the foot of a page."""
        return [CondPageBreak(1.6 * inch), KeepTogether([heading(title), *flowables[:1]]), *flowables[1:]]

    title = report.get("title", "")
    contents = TableOfContents()
    contents.levelStyles = [_STYLES["contents"]]
    contents.dotsMinLevel = 0
    size = next((z for z in (30, 26, 22, 18, 15) if len(title) * z < 2400), 13)
    story = [
        Spacer(1, 1.05 * inch),
        Paragraph(xml_escape(title), ParagraphStyle("cover", parent=_STYLES["cover_title"], fontSize=size, leading=size * 1.27)),
        Spacer(1, 16), HRFlowable(width=1.6 * inch, thickness=2.25, color=_VERIFIED, hAlign="LEFT", spaceAfter=14),
        Paragraph("Document analysis", _STYLES["cover_sub"]),
        *([Paragraph(xml_escape(issued), _STYLES["cover_sub"])] if issued else []),
        Spacer(1, 0.55 * inch), Paragraph("Contents", _STYLES["cover_head"]), contents,
        Spacer(1, 0.2 * inch), Paragraph(xml_escape(BASIS_NOTE), _STYLES["chart_basis"]),
        NextPageTemplate("body"), PageBreak(),
    ]

    # The answer first: one conclusion in display type, the figures, then the rest.
    summary = report.get("executive_summary", [])
    story.append(heading("Executive summary"))
    if summary:
        first = markup(summary[0]["text"])
        story.append(Paragraph(first, _STYLES["lead"] if len(summary[0]["text"]) <= 420 else _STYLES["body"]))
    kpi_table = _kpi_strip_table(report.get("kpis"), segments, currency_unit)
    if kpi_table is not None:
        story += [Spacer(1, 4), kpi_table, Spacer(1, 12)]
    story.extend(paras(summary[1:]))
    insight = _as_text(report.get("executive_insight"))
    if insight:
        story.append(_boxed_block([Paragraph("ANALYSIS", _STYLES["interp_tag"]), Paragraph(markup(insight), _STYLES["interp_body"])], _PANEL))
        story.append(Spacer(1, 10))

    moved = changes(segments, currency_unit)
    if moved:
        rows = [[xml_escape(label), xml_escape(start), xml_escape(end),
                 f'<font name="IBMPlexSans-Bold">{xml_escape(change)}</font>', note(i)]
                for i, label, start, end, change in moved]
        story += opened("What changed", [_table(rows, ["Measure", "From", "To", "Change", "Note"], (3.4, 1.2, 1.2, 1.1, 0.6), right=(1, 2, 3, 4))])

    exhibits = 0
    for section in report.get("sections", []):
        body = paras(section.get("paragraphs", []))
        story += opened(section["heading"], body or [Spacer(1, 1)])
        drawn = _chart_flowable(section["chart"], segments, currency_unit) if section.get("chart") else None
        cited = cited_figures(section, segments)
        if drawn is not None:
            exhibits += 1
            drawing, basis = drawn
            story.append(KeepTogether([
                Paragraph(f"Exhibit {exhibits}. {xml_escape(section['chart'].get('title') or section['heading'])}", _STYLES["caption"]), drawing,
                *([Paragraph(xml_escape(basis), _STYLES["chart_basis"])] if basis else [])]))
        elif len(cited) >= 2:
            exhibits += 1
            rows = [[*(xml_escape(t) for t in figure_row(segments[i], currency_unit)), note(i)] for i in cited]
            story.append(Paragraph(f"Exhibit {exhibits}. Figures behind this section", _STYLES["caption"]))
            story.append(_table(rows, ["Figure", "Value", "Basis", "Note"], (3.6, 1.3, 2.0, 0.6), right=(1, 3)))
        if section.get("takeaway"):
            story.append(_implication(markup(section["takeaway"])))

    dated = timeline(segments)
    if dated:
        story += opened("Timeline", [_table([[xml_escape(d), xml_escape(t)] for d, t in dated], ["Date", "Event, in the source's words"], (1.5, 5))])

    outlook_paragraphs = report.get("outlook")
    interp = _as_text(report.get("outlook_interpretation"))
    if outlook_paragraphs or interp:
        block = paras(outlook_paragraphs or [])
        if interp:
            block.append(Paragraph("<b>Interpretation.</b> " + markup(interp), _STYLES["outlook_interp"]))
        story += opened(OUTLOOK_HEADING, [_boxed_block(block, _INTERP_BG), Spacer(1, 10)])

    watch = report.get("what_to_watch") or []
    if watch:
        story += opened(WATCH_HEADING, [_table([[markup(w["item"]), markup(w["why"])] for w in watch], ["Sign", "What it would show"], (1, 1.3))])

    for title_, items in ((QUESTIONS_HEADING, report.get("questions") or []),
                          (GAPS_HEADING, report.get("disclosure_gaps") or [])):
        if items:
            story += opened(title_, [Paragraph(markup(q["text"]), _STYLES["bullet"], bulletText="•") for q in items] + [Spacer(1, 6)])

    story += opened("How this was prepared", [Paragraph(xml_escape(t), _STYLES["body"]) for t in method(segments)])

    figures = all_figures(segments)
    if figures:
        rows = [[*(xml_escape(t) for t in figure_row(segments[i], currency_unit)), note(i)] for i in figures]
        story += opened("Every verified figure", [_table(rows, ["Figure", "Value", "Basis", "Note"], (3.6, 1.3, 2.0, 0.6), right=(1, 3))])

    story.append(CondPageBreak(1.6 * inch))
    story.append(heading("Sources and calculations"))
    story.append(Paragraph(f"Source document SHA-256: {xml_escape(source_hash)}", _STYLES["hash"]))
    if footnotes:
        story.append(_table([[str(n), xml_escape(text)] for n, text in enumerate(footnotes, start=1)], ["Note", "Source"], (0.55, 6), bold=()))

    buf = io.BytesIO()
    draw_page, draw_cover = _furniture(title, issued)
    _Report(buf, draw_page, draw_cover, pagesize=_PAGE_SIZE, title=title, author="AnalystOS").multiBuild(story)
    return buf.getvalue()
