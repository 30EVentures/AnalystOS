"""L4 - render a verified deck spec as a PowerPoint file (Slice 113).

Input is an ``analystos-deck-spec/1`` from ``analystos.packs.consulting``, whose
content has already passed every check there. This module only lays it out:
16:9 slides, an action title on every slide, figure tags shown as small grey
references, a footer on every slide naming the figures it uses and flagging any
assumption, and a sources section listing every figure with its basis.

It adds no claims of its own, and it trusts nothing it is handed: ``render_deck``
re-verifies the spec against the client's text it carries (and refuses one
edited after verification) before drawing anything. The numbers it writes
itself are formatted figure values (tiles, charts, sources), slide numbers,
sources pagination ("(1 of 2)"), formula notation ("x 100") and the roadmap's
fixed column labels ("First 30 days", "Days 31-60", "Days 61-90").
The file carries a SHA-256 of the canonical deck spec in its properties - a
content digest so a reader can tie the file to the spec, not a signature.
"""

import contextvars
import math
import hashlib
import io
import json
import re

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import nsdecls, qn
from pptx.util import Emu, Inches, Pt

from analystos.catalog import load_catalog
from analystos.l3.engagement import validate_engagement
from analystos.l4 import house
from analystos.l4.export import printed_decimals, round_half_up
from analystos.l4.units import canonical, unit_in
from analystos.packs import work as work_products
from analystos.packs.consulting import check_deck_spec, client_text_of

# The figures of the deck being drawn, so every [F#] tag is printed from its verified value.
_FIGURES = contextvars.ContextVar("deck_figures", default={})

SPEC_FORMAT = "analystos-deck-spec/1"

INK = RGBColor.from_string(house.INK)
MUTED = RGBColor.from_string(house.MUTED)
FAINT = RGBColor.from_string(house.FAINT)
RULE = RGBColor.from_string(house.RULE)
ACCENT = RGBColor.from_string(house.ACCENT)
ACCENT_SOFT = RGBColor.from_string(house.ACCENT_SOFT)
ASSUMED = RGBColor.from_string(house.ASSUMED)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
VERDICT_COLORS = {"supported": RGBColor(0x1E, 0x6B, 0x45), "refuted": RGBColor(0x9B, 0x2C, 0x2C), "untested": MUTED}
FONT, TITLE_FONT = house.SANS, house.SERIF

SLIDE_W, SLIDE_H = Inches(13.333), Inches(7.5)
MARGIN = Inches(0.6)
CONTENT_W = SLIDE_W - 2 * MARGIN
BODY_TOP = Inches(1.6)
BODY_H = Inches(5.2)
FOOTER_TOP = Inches(6.98)
SOURCES_PER_SLIDE = 8
PAD = 0.05  # inches inside every text box

_TAG_RE = re.compile(r"\[(F[1-9][0-9]{0,2})\]")


def spec_digest(spec):
    canonical = json.dumps(spec, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


# Excel number formats per unit, so a chart's data labels read exactly like the deck's text.
NUMBER_FORMATS = {
    "percent": '0.#"%"', "points": '[=1]0" pt";0.#" pts"', "usd": '"$"#,##0', "count": "#,##0.#",
    "ratio": '0.00"x"', "months": '0.#" months"', "other": "#,##0.##",
}


def _trim(text):
    return text.rstrip("0").rstrip(".") if "." in text else text


def _nonzero(text, value):
    """A nonzero value is never written as zero: widen to its first two significant digits."""
    if value == 0 or any(ch in "123456789" for ch in text):
        return text
    places = min(12, max(2, 1 - math.floor(math.log10(abs(value)))))
    text = re.sub(r"[0-9][0-9,]*(?:\.[0-9]+)?", _trim(f"{abs(value):.{places}f}"), text, count=1)
    return text if value > 0 or text.startswith("-") else "-" + text


_QUOTED_UNIT_RE = re.compile(r"[\d.](?:\s?(?:thousand|million|billion|trillion|bn|mn|mm|[kKmMbB])\b)?\s?(bps?|basis points?|times)\b(?!\s+(?:a|per|each|every)\b)", re.IGNORECASE)


def quoted_unit(figure, figures=None):
    """The unit a client's own words print beside a plain figure ("25 bps", "180 g"), or "". A sum,
    difference or average of ``figures`` that all have one unit has it too."""
    if figures and figure.get("basis") == "computed" and figure.get("unit") in ("count", "other") \
            and figure.get("operation") in ("sum", "difference", "remainder", "average"):
        units = [quoted_unit(figures[i], figures) if i in figures else "" for i in figure.get("inputs") or []]
        if units and all(units) and len({canonical(u) for u in units}) == 1:
            return max(units, key=len)
    if figure.get("unit") not in ("count", "other") or figure.get("basis") != "client":
        return ""
    quote = str(figure.get("quote") or "")
    found = _QUOTED_UNIT_RE.search(quote)
    return found.group(1) if found else unit_in(quote, figure["value"])


def format_value(figure, figures=None):
    """The one way a figure's value is written anywhere in a deck: sentences, tiles,
    chart labels and the sources slides all use it."""
    unit = quoted_unit(figure, figures)
    # Basis points cannot be written after a tag, so the value carries them. Any other printed
    # unit is named by the sentence ("[F4] days") and added only where a figure stands alone.
    return _nonzero(_format_value(figure), figure["value"]) + (f" {unit}" if canonical(unit) == "basis-point" else "")


def standing_value(figure, figures=None):
    """``format_value`` for a figure with no sentence around it: a tile, a table cell, a chart label."""
    shown, unit = format_value(figure, figures), quoted_unit(figure, figures)
    return shown if not unit or shown.endswith(unit) else f"{shown} {unit}"


def exact_value(figure, figures=None):
    """The value as stored, to four decimal places, so a reader can redo every calculation
    on the sources slides by hand; written with the same unit marks as ``format_value``."""
    value, unit = figure["value"], figure["unit"]
    text = _trim(f"{abs(value):,.4f}")
    sign = "-" if value < 0 and text.strip("0.,") else ""
    if unit == "percent":
        return f"{sign}{text}%"
    if unit == "points":
        return f"{sign}{text} {'pt' if text == '1' else 'pts'}"
    if unit == "usd":
        return f"{sign}${text}"
    if unit == "ratio":
        return f"{sign}{text}x"
    printed = quoted_unit(figure, figures)
    return f"{sign}{text}" + (" months" if unit == "months" else f" {printed}" if printed else "")


def value_cell(figure, figures=None):
    """The sources-slide value: as shown in the deck, plus the exact value when they differ."""
    shown, exact = standing_value(figure, figures), exact_value(figure, figures)
    def number(text):
        return float(re.sub(r"[^0-9.]", "", text) or "nan")
    if number(exact) == number(shown):  # "$2.50" and "$2.5" are the same value
        return shown
    return f"{shown} (exact {exact})"


def _format_value(figure):
    value, unit = figure["value"], figure["unit"]
    small = abs(value) < 1 and value != 0
    if figure.get("basis") == "client" and not float(value).is_integer() and unit != "ratio":
        # The client's own figure keeps the decimals they gave: 5.125% is not "5.1%", nor 12.5 "13".
        places = printed_decimals(value)
        text = round_half_up(abs(value), max(2, places) if unit == "usd" else places)
        sign = "-" if value < 0 else ""
        if unit == "usd":
            return f"{sign}${text}"
        return f"{sign}{text}" + {"percent": "%", "points": " pts", "months": " months"}.get(unit, "")
    if unit in ("percent", "points"):
        text = _trim(round_half_up(value, 2)) if small else _trim(round_half_up(value, 1))
        return f"{text}%" if unit == "percent" else f"{text} {'pt' if text.lstrip('-') == '1' else 'pts'}"
    if unit == "usd":
        if float(value).is_integer() or abs(value) >= 100:
            return ("-$" if value < 0 else "$") + round_half_up(abs(value), 0)
        return ("-$" if value < 0 else "$") + round_half_up(abs(value), 2)
    if unit == "ratio":
        return round_half_up(value, 2) + "x"
    if unit in ("count", "months", "other"):
        if float(value).is_integer():
            text = round_half_up(value, 0)
        elif abs(value) >= 10:
            text = round_half_up(value, 0)
        else:
            text = _trim(round_half_up(value, 2)) if small else _trim(round_half_up(value, 1))
        return text + (" months" if unit == "months" else "")
    return _trim(round_half_up(value, 2))


def same_option(name, chosen):
    """The checker matches the recommended option without regard to case; so does every file."""
    return name.strip().lower() == chosen.strip().lower()


# --- text helpers ---------------------------------------------------------------

def _run(paragraph, text, size, color=INK, bold=False, font=None):
    run = paragraph.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = font or FONT
    run.font.color.rgb = color
    return run


def _rich(paragraph, text, size, color=INK, bold=False, font=None):
    """Write ``text`` with each [F#] tag printed as its figure's verified value, followed
    by a raised grey reference that never wraps away from it."""
    figures = _FIGURES.get()
    pos = 0
    for m in _TAG_RE.finditer(text):
        before = text[pos:m.start()]
        if before:
            _run(paragraph, before, size, color, bold, font)
        _run(paragraph, format_value(figures[m.group(1)], figures), size, color, bold, font)
        ref = _run(paragraph, f"\u00a0{m.group(1)}", max(size - 2, 9), FAINT if color != WHITE else RULE)
        ref._r.get_or_add_rPr().set("baseline", "30000")
        pos = m.end()
    rest = text[pos:]
    if rest:
        _run(paragraph, rest, size, color, bold, font)


def _printed(text):
    """``text`` as it will be drawn, for measuring."""
    figures = _FIGURES.get()
    return _TAG_RE.sub(lambda m: f"{format_value(figures[m.group(1)], figures)} {m.group(1)}" if m.group(1) in figures
                       else m.group(0), text)


def _fit(texts, width, height, largest, smallest=9, gap=0, indent=0.0):
    """The largest size at which ``texts`` fit a text box of this width and height (EMU)."""
    inner = Emu(int(width)).inches - 2 * PAD - indent
    return house.fit_size([_printed(t) for t in texts], inner, Emu(int(height)).inches - 2 * PAD, largest, smallest, gap)


def _need(text, size, width):
    """Inches ``text`` takes, with the box's own padding, at ``size`` in a box ``width`` wide."""
    return house.text_height([_printed(text)], size, Emu(int(width)).inches - 2 * PAD) + 2 * PAD


def _clip(text, size, width, height):
    """``text``, or as many whole words as fit the box followed by an ellipsis."""
    words = text.split()
    while len(words) > 1 and _need(" ".join(words) + "…", size, width) > Emu(int(height)).inches:
        words.pop()
    return text if len(words) == len(text.split()) else " ".join(words).rstrip(",;:") + "…"


def _textbox(slide, left, top, width, height, anchor=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(int(left), int(top), int(width), int(height))
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(frame, side, Inches(PAD))
    return box, frame


def _hang(paragraph, indent):
    """A hanging indent: wrapped lines start under the text, not under the bullet."""
    ppr = paragraph._p.get_or_add_pPr()
    ppr.set("marL", str(int(indent)))
    ppr.set("indent", str(-int(indent)))


def _bullet(frame, text, size, color=INK, space=6, first=False):
    paragraph = frame.paragraphs[0] if first else frame.add_paragraph()
    paragraph.space_after = Pt(space)
    _hang(paragraph, Pt(size * 1.1))
    _run(paragraph, "•\t", size, ACCENT, bold=True)
    _rich(paragraph, text, size, color)
    return paragraph


def _bullets(slide, left, top, width, height, items, largest, space=9):
    """``items`` as bullets at the largest size that fits the box."""
    size = _fit(items, width, height, largest, 9, space, indent=largest * 1.1 / 72)
    _, frame = _textbox(slide, left, top, width, height)
    for i, item in enumerate(items):
        _bullet(frame, item, size, space=space, first=(i == 0))
    return size


def _rect(slide, left, top, width, height, fill, line=None):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, int(left), int(top), int(width), int(height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
        shape.line.width = Pt(0.75)
    shape.shadow.inherit = False
    return shape


def _line(slide, left, top, width, color=RULE, weight=0.75):
    """A horizontal rule, drawn as a thin bar so no theme shadow can attach to it."""
    return _rect(slide, left, top, width, Pt(weight), color)


def _label(slide, left, top, width, text, color=ACCENT):
    _, frame = _textbox(slide, left, top, width, Inches(0.32))
    _run(frame.paragraphs[0], text, 12, color, bold=True)


# --- the frame every slide shares --------------------------------------------------------

def _frame(prs, spec, title, figure_ids, number, total):
    slide = prs.slides.add_slide(prs.slide_layouts[5])  # "Title Only": a real title for outline view and screen readers
    height = Inches(1.0)
    holder = slide.shapes.title
    holder.left, holder.top, holder.width, holder.height = MARGIN, Inches(0.4), CONTENT_W, height
    frame = holder.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(frame, side, Inches(PAD))
    frame.paragraphs[0].alignment = PP_ALIGN.LEFT
    size = _fit([title], CONTENT_W * 0.88, height, 26, 13)  # Georgia bold runs wider than the measuring face
    _rich(frame.paragraphs[0], title, size, INK, bold=True, font=TITLE_FONT)
    _line(slide, MARGIN + Inches(PAD), Inches(1.44), CONTENT_W - Inches(2 * PAD), ACCENT, 1.25)

    figures = {f["id"]: f for f in spec["content"]["figures"]}
    used = [fid for fid in figure_ids if fid in figures]
    note = ""
    if used:
        assumptions = [fid for fid in used if figures[fid]["basis"] == "assumption"]
        dependent = [fid for fid in used if house.assumption_note(figures[fid], figures).startswith("depends")]
        note = "Figures: " + ", ".join(used) + " - see Sources."
        if assumptions:
            note += "  Includes assumption " + ", ".join(assumptions) + ": not from client data."
        if dependent:
            note += "  Calculated from an assumption: " + ", ".join(dependent) + "."
    width = CONTENT_W - Inches(1.5)
    _, foot = _textbox(slide, MARGIN, FOOTER_TOP, width, Inches(0.35))
    _run(foot.paragraphs[0], note or "Prepared by AnalystOS", 9, MUTED)
    _, page = _textbox(slide, SLIDE_W - MARGIN - Inches(1.4), FOOTER_TOP, Inches(1.4), Inches(0.35))
    page.paragraphs[0].alignment = PP_ALIGN.RIGHT
    _run(page.paragraphs[0], f"{number} / {total}", 9, MUTED)
    return slide


def _stat_tiles(slide, spec, figure_ids, left, top, width, height, limit=3, stacked=False):
    """Big-number tiles for the verified figures a slide already uses - no new claims."""
    figures = {f["id"]: f for f in spec["content"]["figures"]}
    chosen = [figures[f] for f in dict.fromkeys(figure_ids) if f in figures][:limit]
    if not chosen:
        return
    n = len(chosen)
    gap = Inches(0.3)
    tile_w = width if stacked else (width - gap * (n - 1)) / n
    tile_h = min(height / n, Inches(1.75)) if stacked else height
    for i, fig in enumerate(chosen):
        x = left if stacked else left + i * (tile_w + gap)
        y = top + i * tile_h if stacked else top
        note = house.assumption_note(fig, figures)
        _line(slide, x, y, tile_w, ASSUMED if note else ACCENT, 1.5)
        _, frame = _textbox(slide, x, y + Inches(0.06), tile_w, tile_h - Inches(0.12))
        _run(frame.paragraphs[0], standing_value(fig, figures), 30 if tile_h >= Inches(1.4) else 24, MUTED if note else ACCENT, bold=True)
        p = frame.add_paragraph()
        _run(p, fig["label"], 12 if len(fig["label"]) <= 60 else 10, INK)
        p = frame.add_paragraph()
        basis = {"client": "client data", "computed": "calculated", "assumption": "assumption"}[fig["basis"]]
        _run(p, f"{fig['id']} · {basis}" + (f", {note}" if note.startswith("depends") else ""), 10, MUTED)


# --- one function per slide kind ---------------------------------------------------------

def _title_slide(prs, spec, s, number, total):
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    _rect(slide, 0, 0, Inches(0.35), SLIDE_H, ACCENT)
    left, width = Inches(1.2), Inches(10.8)
    _, brand = _textbox(slide, left, Inches(0.8), width, Inches(0.4))
    _run(brand.paragraphs[0], "AnalystOS", 14, ACCENT, bold=True)
    holder = slide.shapes.title
    holder.left, holder.top, holder.width, holder.height = left, Inches(1.9), width, Inches(2.6)
    frame = holder.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = MSO_ANCHOR.BOTTOM
    frame.margin_left = Inches(PAD)
    frame.paragraphs[0].alignment = PP_ALIGN.LEFT
    _rich(frame.paragraphs[0], s["title"], _fit([s["title"]], width * 0.88, Inches(2.5), 36, 18), INK, bold=True, font=TITLE_FONT)
    _line(slide, left + Inches(PAD), Inches(4.75), Inches(1.6), ACCENT, 2.25)
    _, sub = _textbox(slide, left, Inches(4.95), width, Inches(0.8))
    _run(sub.paragraphs[0], spec["_role_title"], 16, INK)
    if spec.get("_date"):
        p = sub.add_paragraph()
        p.space_before = Pt(4)
        _run(p, spec["_date"], 14, MUTED)
    _, note = _textbox(slide, left, Inches(6.5), width, Inches(0.6))
    _run(note.paragraphs[0], "Every number shown is printed from a figure traced to the client's own words, a stated "
                             "calculation, or a labelled assumption.", 11, MUTED)
    return slide


def _bullets_slide(prs, spec, s, number, total):
    """The executive summary: the answer as the title, its bullets, and the figures it
    leans on beside them."""
    slide = _frame(prs, spec, s["title"], s["figure_ids"], number, total)
    headline = [m.group(1) for text in [s["title"], *s["bullets"]] for m in _TAG_RE.finditer(text)]
    left_w = Inches(7.7) if headline else CONTENT_W
    _bullets(slide, MARGIN, BODY_TOP + Inches(0.1), left_w, BODY_H - Inches(0.1), s["bullets"], 20, space=16)
    if headline:
        x = MARGIN + left_w + Inches(0.5)
        _stat_tiles(slide, spec, headline, x, BODY_TOP + Inches(0.15), SLIDE_W - MARGIN - x, BODY_H - Inches(0.2), stacked=True)
    return slide


def _situation_slide(prs, spec, s, number, total):
    slide = _frame(prs, spec, s["title"], s["figure_ids"], number, total)
    gap = Inches(0.45)
    width = (CONTENT_W - 2 * gap) / 3
    parts = [text.partition(": ") for text in s["bullets"]]
    height = BODY_H - Inches(0.75)
    size = min(_fit([body], width - Inches(0.3), height, 20, 11) for _, _, body in parts)
    tallest = max(house.text_height([_printed(body)], size, Emu(int(width - Inches(0.4))).inches, leading=1.4) for _, _, body in parts)
    panel_h = min(BODY_H - Inches(0.25), Inches(tallest + 1.0))
    for i, (label, _, body) in enumerate(parts):
        left = MARGIN + i * (width + gap)
        last = i == len(parts) - 1
        if last:
            _rect(slide, left - Inches(0.15), BODY_TOP + Inches(0.15), width + Inches(0.15), panel_h, ACCENT_SOFT)
        _line(slide, left - (Inches(0.15) if last else 0), BODY_TOP + Inches(0.15), width + (Inches(0.15) if last else 0), ACCENT, 1.5)
        _label(slide, left, BODY_TOP + Inches(0.25), width, label)
        _, frame = _textbox(slide, left, BODY_TOP + Inches(0.65), width - Inches(0.1), height)
        frame.paragraphs[0].line_spacing = 1.1
        _rich(frame.paragraphs[0], body, size, INK, bold=last)
    return slide


def _issue_tree_slide(prs, spec, s, number, total):
    slide = _frame(prs, spec, s["title"], s["figure_ids"], number, total)
    tree = s["tree"]
    top, height = BODY_TOP + Inches(0.1), BODY_H - Inches(0.15)
    q_w = Inches(2.9)
    _rect(slide, MARGIN, top, q_w, height, ACCENT)
    question = spec["content"]["key_question"]
    _, q = _textbox(slide, MARGIN + Inches(0.15), top, q_w - Inches(0.3), height, MSO_ANCHOR.MIDDLE)
    _rich(q.paragraphs[0], question, _fit([question], q_w - Inches(0.3), height, 17, 10), WHITE, bold=True)
    left = MARGIN + q_w + Inches(0.35)
    width = SLIDE_W - MARGIN - left
    branch_w, verdict_w = Inches(2.7), Inches(1.45)
    text_w = width - branch_w - verdict_w - Inches(0.1)
    rows = sum(max(len(b["hypotheses"]), 1) for b in tree)
    unit = height / rows
    size = min([14] + [_fit([h["text"]], text_w, unit, 14, 9) for b in tree for h in b["hypotheses"]])
    y = top
    for branch in tree:
        n = max(len(branch["hypotheses"]), 1)
        _line(slide, left, y, width, ACCENT if branch is tree[0] else RULE, 1)
        _, frame = _textbox(slide, left, y, branch_w - Inches(0.1), unit * n, MSO_ANCHOR.MIDDLE)
        _rich(frame.paragraphs[0], branch["branch"], _fit([branch["branch"]], branch_w - Inches(0.1), unit * n, 15, 10), ACCENT, bold=True)
        for j, hyp in enumerate(branch["hypotheses"]):
            _, hf = _textbox(slide, left + branch_w, y + j * unit, text_w, unit, MSO_ANCHOR.MIDDLE)
            # Too many long hypotheses for one page are shortened here; each finding slide has them in full.
            _rich(hf.paragraphs[0], hyp["text"] if _need(hyp["text"], size, text_w) <= Emu(int(unit)).inches
                  else _clip(hyp["text"], size, text_w, unit), size, INK)
            _verdict(slide, left + width - verdict_w, y + j * unit, verdict_w, unit, hyp["verdict"])
        y += unit * n
    _line(slide, left, top + height, width, ACCENT, 1)
    return slide


def _verdict(slide, left, top, width, height, verdict):
    _, frame = _textbox(slide, left, top, width, height, MSO_ANCHOR.MIDDLE)
    frame.paragraphs[0].alignment = PP_ALIGN.RIGHT
    _run(frame.paragraphs[0], house.VERDICT[verdict], 11, VERDICT_COLORS[verdict], bold=True)


def _chart(slide, spec, chart, left, top, width, height):
    """A native, editable chart whose bars are the charted figures' verified values:
    columns for short labels, bars across the page when a label needs the room."""
    figures = {f["id"]: f for f in spec["content"]["figures"]}
    charted = [figures[fid] for fid in chart["figure_ids"]]
    across = len(charted) > 4 or max(len(str(label)) for label in chart["labels"]) > 20
    data = CategoryChartData(number_format=NUMBER_FORMATS[charted[0]["unit"]])
    data.categories = list(chart["labels"])
    data.add_series("Value", [f["value"] for f in charted])
    kind = XL_CHART_TYPE.BAR_CLUSTERED if across else XL_CHART_TYPE.COLUMN_CLUSTERED
    graphic = slide.shapes.add_chart(kind, int(left), int(top), int(width), int(height), data)
    graphic_chart = graphic.chart
    graphic_chart.has_legend = False
    graphic_chart.has_title = True
    graphic_chart.chart_title.text_frame.text = ""
    _rich(graphic_chart.chart_title.text_frame.paragraphs[0], chart["title"], 13 if len(chart["title"]) <= 80 else 11, INK, bold=True)
    graphic_chart.font.name = FONT
    plot = graphic_chart.plots[0]
    plot.gap_width = 70
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.position = XL_LABEL_POSITION.OUTSIDE_END
    value_axis = graphic_chart.value_axis
    value_axis.visible = False
    value_axis.has_major_gridlines = False
    if all(f["value"] >= 0 for f in charted):  # a negative bar needs the axis below zero
        value_axis.minimum_scale = 0
    category_axis = graphic_chart.category_axis
    category_axis.reverse_order = across  # the first label at the top
    category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    category_axis.major_tick_mark = XL_TICK_MARK.NONE
    category_axis.tick_labels.font.size = Pt(12)
    category_axis.tick_labels.font.color.rgb = INK
    category_axis.format.line.color.rgb = FAINT
    series = plot.series[0]
    series.invert_if_negative = False
    for i, fig in enumerate(charted):
        point = series.points[i]
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = ASSUMED if house.rests_on_assumption(fig, figures) else ACCENT
        # Each bar's label is written with the same formatter as the text, so a chart
        # can never show a value differently from the sentence beside it.
        label = point.data_label
        label.position = XL_LABEL_POSITION.OUTSIDE_END
        label.text_frame.text = ""
        _run(label.text_frame.paragraphs[0], standing_value(fig, figures), 14, INK, bold=True)
    return graphic


def _finding_slide(prs, spec, s, number, total):
    """The evidence on the left, the picture on the right, what it means across the bottom."""
    slide = _frame(prs, spec, s["title"], s["figure_ids"], number, total)
    band_h = Inches(0.85) if s.get("so_what") else 0
    height = BODY_H - band_h - Inches(0.15)
    hyps = s["hypotheses"]
    has_chart = "chart" in s
    ids = [f for f in s["figure_ids"]]
    verdict_w = Inches(1.4)

    def layout(right_w, hyp_size, body_size, across=False):
        """(right, gap, left, hypotheses width, row heights, hypotheses block, room for the bullets) and whether it fits."""
        gap = Inches(0.45) if right_w else 0
        left_w = CONTENT_W - right_w - gap
        hyp_w = CONTENT_W if across else left_w
        rows = [Inches(max(0.36, _need(h["text"], hyp_size, hyp_w - verdict_w))) for h in hyps]
        hyp_h = Inches(0.4) + sum(rows) if hyps else 0
        room = height - hyp_h - Inches(0.45)
        fits = room > 0 and _fit(s["bullets"], left_w, room, body_size, 8, 3 if across else 9, indent=body_size * 1.1 / 72) == body_size
        return right_w, gap, left_w, hyp_w, rows, hyp_h, room, fits
    # The chart gets the larger half; a slide with a lot to say gives the words more of it.
    widths = [Inches(w) for w in ((6.6, 5.6, 4.6) if has_chart else (3.6,) if ids else (0,))]
    tries = [(w, *z) for z in ((12, 14), (10, 12), (9, 10), (9, 9)) for w in widths]
    tries.append((min(widths[-1], Inches(3.8)), 9, 9, True))  # last resort: the hypotheses run under the chart as well
    for attempt in tries:
        hyp_size, across = attempt[1], len(attempt) > 3
        right_w, gap, left_w, hyp_w, rows, hyp_h, room, fits = layout(*attempt)
        if fits:
            break
    _label(slide, MARGIN, BODY_TOP, left_w, s["branch"])
    space = 3 if across else 9
    size = _fit(s["bullets"], left_w, room, 17, 9, space, indent=(9 if across else 17) * 1.1 / 72)
    _, frame = _textbox(slide, MARGIN, BODY_TOP + Inches(0.4), left_w, room)
    for i, item in enumerate(s["bullets"]):
        _bullet(frame, item, size, space=space, first=(i == 0))
    if hyps:
        top = BODY_TOP + height - hyp_h
        _line(slide, MARGIN + Inches(PAD), top, hyp_w - Inches(PAD), RULE)
        _label(slide, MARGIN, top + Inches(0.04), left_w, "Hypotheses considered", MUTED)
        top += Inches(0.38)
        for hyp, row in zip(hyps, rows):
            _, hf = _textbox(slide, MARGIN, top, hyp_w - verdict_w, row, MSO_ANCHOR.MIDDLE)
            _rich(hf.paragraphs[0], hyp["text"], hyp_size, INK)
            _verdict(slide, MARGIN + hyp_w - verdict_w, top, verdict_w, row, hyp["verdict"])
            top += row
    x = MARGIN + left_w + gap
    right_h = height - Inches(0.1) - (hyp_h if across else 0)
    if has_chart:
        _chart(slide, spec, s["chart"], x, BODY_TOP + Inches(0.05), right_w, right_h)
    elif ids:
        _stat_tiles(slide, spec, ids, x, BODY_TOP + Inches(0.1), right_w, right_h, stacked=True)
    if band_h:
        y = BODY_TOP + BODY_H - band_h
        _rect(slide, MARGIN, y, CONTENT_W, band_h, ACCENT_SOFT)
        _rect(slide, MARGIN, y, Inches(0.07), band_h, ACCENT)
        _, frame = _textbox(slide, MARGIN + Inches(0.2), y, CONTENT_W - Inches(0.3), band_h, MSO_ANCHOR.MIDDLE)
        size = _fit(["Implication: " + s["so_what"]], CONTENT_W - Inches(0.3), band_h, 16, 10)
        _run(frame.paragraphs[0], "Implication: ", size, ACCENT, bold=True)
        _rich(frame.paragraphs[0], s["so_what"], size, INK)
    return slide


def _table(slide, rows, col_widths, top, header, size=12, highlight=None, height=None, right=()):
    """A ruled table at the largest size up to ``size`` that fits ``height``; the room left
    over is shared between the rows, so a short table does not huddle at the top."""
    height = int(height if height is not None else BODY_TOP + BODY_H - top)
    total = sum(col_widths)
    widths = [int(CONTENT_W * w / total) for w in col_widths]
    widths[-1] = int(CONTENT_W) - sum(widths[:-1])  # exactly the content width, no rounding overflow
    pad_x, pad_y = 0.1, 0.05

    def heights(at):
        return [max(house.text_height([_printed(t)], at, Emu(w).inches - 2 * pad_x) for t, w in zip(row, widths)) + 2 * pad_y + 0.04
                for row in rows]
    head_h = 0.36
    room = Emu(height).inches - head_h
    at = next((z for z in range(size, 9, -1) if sum(heights(z)) <= room), 9)
    row_h = heights(at)
    spare = min(max(room - sum(row_h), 0) / max(len(rows), 1), 0.45)
    row_h = [h + spare for h in row_h]
    shape = slide.shapes.add_table(len(rows) + 1, len(header), int(MARGIN), int(top), int(CONTENT_W), int(Inches(head_h + sum(row_h))))
    table = shape.table
    props = shape._element.graphic.graphicData.tbl.tblPr
    props.set("bandRow", "0")
    style = props.find(qn("a:tableStyleId"))
    if style is not None:
        style.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # "No Style, No Grid": the rules below are the only lines
    for i, w in enumerate(widths):
        table.columns[i].width = Emu(w)
    for r, h in enumerate([head_h] + row_h):
        table.rows[r].height = Inches(h)
    for r, row in enumerate([header] + rows):
        for c, text in enumerate(row):
            cell = table.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = ACCENT if r == 0 else ACCENT_SOFT if highlight == r - 1 else WHITE
            cell.margin_left = cell.margin_right = Inches(pad_x)
            cell.margin_top = cell.margin_bottom = Inches(pad_y)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.text_frame.word_wrap = True
            p = cell.text_frame.paragraphs[0]
            if c in right:
                p.alignment = PP_ALIGN.RIGHT
            if r == 0:
                _run(p, text, min(at, 12), WHITE, bold=True)
            else:
                _rich(p, text, at, INK, bold=(c == 0))
                _bottom_rule(cell)
    return table


def _bottom_rule(cell):
    tc_pr = cell._tc.get_or_add_tcPr()
    line = parse_xml(f'<a:lnB {nsdecls("a")} w="9525"><a:solidFill><a:srgbClr val="{house.RULE}"/></a:solidFill></a:lnB>')
    tc_pr.insert(0, line)  # the schema wants borders before the fill


def _options_slide(prs, spec, s, number, total):
    slide = _frame(prs, spec, s["title"], s["figure_ids"], number, total)
    chosen = spec["content"]["recommendation"]["option"].strip().lower()
    rows, highlight = [], None
    for i, o in enumerate(s["options"]):
        recommended = o["name"].strip().lower() == chosen
        if recommended:
            highlight = i
        rows.append([o["name"] + ("  (recommended)" if recommended else ""), o["description"], o["effort"].title()])
    _table(slide, rows, [3.2, 7, 1.2], BODY_TOP + Inches(0.1), ["Option", "What it means", "Effort"], 17, highlight)
    return slide


def _recommendation_slide(prs, spec, s, number, total):
    slide = _frame(prs, spec, s["title"], s["figure_ids"], number, total)
    rec = spec["content"]["recommendation"]
    boundary = spec.get("_boundary", "deliverable-only")
    ids = s["figure_ids"]
    left_w = Inches(7.9) if ids else CONTENT_W
    header = "Prepared for your decision" if boundary == "human-decides" else "We recommend"
    _label(slide, MARGIN, BODY_TOP + Inches(0.1), left_w, header, MUTED)
    _, top = _textbox(slide, MARGIN, BODY_TOP + Inches(0.42), left_w, Inches(1.0), MSO_ANCHOR.MIDDLE)
    _rich(top.paragraphs[0], rec["option"], _fit([rec["option"]], left_w * 0.88, Inches(1.0), 28, 14), ACCENT, bold=True, font=TITLE_FONT)
    limit = house.boundary_line({"boundary": boundary, "human_decides": spec.get("_human_decides", []),
                                 "gated_actions": spec.get("_gated_actions", [])})
    limit_h = Inches(1.05) if limit else 0
    why_h = BODY_H - Inches(1.95) - limit_h
    _label(slide, MARGIN, BODY_TOP + Inches(1.55), left_w, "Why")
    _, why = _textbox(slide, MARGIN, BODY_TOP + Inches(1.9), left_w, why_h)
    why.paragraphs[0].line_spacing = 1.1
    _rich(why.paragraphs[0], rec["rationale"], _fit([rec["rationale"]], left_w, why_h, 20, 11), INK)
    if limit:
        y = BODY_TOP + BODY_H - limit_h
        _rect(slide, MARGIN, y, left_w, limit_h, ACCENT_SOFT)
        _, note = _textbox(slide, MARGIN + Inches(0.15), y, left_w - Inches(0.3), limit_h, MSO_ANCHOR.MIDDLE)
        _run(note.paragraphs[0], limit, _fit([limit], left_w - Inches(0.3), limit_h, 14, 9), INK, bold=True)
    if ids:
        x = MARGIN + left_w + Inches(0.5)
        _stat_tiles(slide, spec, ids, x, BODY_TOP + Inches(0.15), SLIDE_W - MARGIN - x, BODY_H - Inches(0.2), stacked=True)
    return slide


def _roadmap_slide(prs, spec, s, number, total):
    slide = _frame(prs, spec, s["title"], s["figure_ids"], number, total)
    gap = Inches(0.4)
    width = (CONTENT_W - 2 * gap) / 3
    height = BODY_H - Inches(0.8)
    size = min(_fit(step["actions"], width, height, 17, 9, 10, indent=17 * 1.1 / 72) for step in s["roadmap"])
    for i, step in enumerate(s["roadmap"]):
        left = MARGIN + i * (width + gap)
        shape = slide.shapes.add_shape(MSO_SHAPE.PENTAGON, int(left), int(BODY_TOP + Inches(0.1)), int(width if i == len(s["roadmap"]) - 1 else width + gap * 0.6), int(Inches(0.5)))
        shape.adjustments[0] = 0.3
        shape.fill.solid()
        shape.fill.fore_color.rgb = ACCENT
        shape.line.fill.background()
        shape.shadow.inherit = False
        head = shape.text_frame
        head.margin_left = Inches(0.15)
        head.vertical_anchor = MSO_ANCHOR.MIDDLE
        head.paragraphs[0].alignment = PP_ALIGN.LEFT
        _run(head.paragraphs[0], step["horizon"], 15, WHITE, bold=True)
        _, body = _textbox(slide, left, BODY_TOP + Inches(0.8), width, height)
        for j, action in enumerate(step["actions"]):
            _bullet(body, action, size, space=10, first=(j == 0))
    return slide


def _two_column_table_slide(key, headers, fields, widths):
    def render(prs, spec, s, number, total):
        slide = _frame(prs, spec, s["title"], s["figure_ids"], number, total)
        rows = [[item[f] for f in fields] for item in s[key]]
        _table(slide, rows, widths, BODY_TOP + Inches(0.1), headers, 17)
        return slide
    return render


EFFECT_TEXT = {"add_to_a": "adds to side A", "subtract_from_a": "comes off side A",
               "add_to_b": "adds to side B", "subtract_from_b": "comes off side B"}
CODE_LINES = 40


def _reconciliation_rows(item):
    rows = [[item["side_a"]["label"], f"[{item['side_a']['figure_id']}]", "side A"]]
    rows += [[line["label"], f"[{line['figure_id']}]", EFFECT_TEXT[line["effect"]]] for line in item.get("items", [])]
    rows.append([item["side_b"]["label"], f"[{item['side_b']['figure_id']}]", "side B"])
    return rows + [[f"Proposed entry: debit {e['debit']}, credit {e['credit']}", f"[{e['figure_id']}]", e["memo"]]
                   for e in item.get("entries", [])]


PAGE_SIZE = 11  # points: a work product that would need smaller type continues on another slide


def _paged(entries, room, tall):
    """``entries`` split, in order, into pages whose heights (``tall``, inches) fit ``room``."""
    pages, used = [[]], 0.0
    for entry in entries:
        need = tall(entry)
        if pages[-1] and used + need > room:
            pages.append([])
            used = 0.0
        pages[-1].append(entry)
        used += need
    return pages


def work_pages(spec, s):
    """The slides one work product takes: ``s`` itself when it fits, else ``s`` once per page
    with that page's rows, paragraphs or points. Nothing is dropped or shortened."""
    item, token = s["work"], _FIGURES.set({f["id"]: f for f in spec["content"]["figures"]})
    room, wide = Emu(BODY_H).inches - 0.05, Emu(CONTENT_W).inches

    def row_height(weights):
        widths = [wide * w / sum(weights) - 0.2 for w in weights]
        return lambda row: max(house.text_height([_printed(t)], PAGE_SIZE, w) for t, w in zip(row, widths)) + 0.14
    try:
        if item["kind"] == "register":
            tall = row_height([4, 1.1, 2, 1.4, 4])
            pages = [{"work": dict(item, rows=p)} for p in _paged(
                item["rows"], room - 0.4, lambda r: tall([r["item"], r["rating"], r["owner"], r["status"], r["action"]]))]
        elif item["kind"] == "plan":
            tall = row_height([1.6, 4.5, 2.2, 3.5])
            pages = [{"work": dict(item, steps=p)} for p in _paged(
                item["steps"], room - 0.4, lambda st: tall([st["when"], st["task"], st["owner"], st["done_when"]]))]
        elif item["kind"] == "reconciliation":
            pages = [{"_rows": p} for p in _paged(_reconciliation_rows(item), room - 0.85, row_height([5, 1.8, 5]))]
        elif item["kind"] == "draft":
            pages = [{"work": dict(item, body=p)} for p in _paged(
                item["body"], room - 0.95, lambda t: house.text_height([_printed(t)], PAGE_SIZE, wide - 0.6, gap=10))]
        elif item["kind"] == "case_file":
            groups = [k for k in ("facts", "evidence", "open_questions") if item.get(k)]
            col = (wide - 0.4 * (len(groups) - 1)) / max(len(groups), 1) - 0.1 - 15 * 1.1 / 72
            split = {k: _paged(item[k], room - 1.75, lambda t: house.text_height([_printed(t)], PAGE_SIZE, col, gap=9)) for k in groups}
            count = max(len(p) for p in split.values())
            pages = [{"work": dict(item, **{k: p[i] if i < len(p) else [] for k, p in split.items()})} for i in range(count)]
        else:
            pages = [{}]
    finally:
        _FIGURES.reset(token)
    return [dict(s, **page, _page=i, _pages=len(pages)) for i, page in enumerate(pages, start=1)]


def _work_slide(prs, spec, s, number, total):
    """One role-written work product (Slice 126), every number printed from its figure."""
    item = s["work"]
    slide = _frame(prs, spec, s["title"], s["figure_ids"], number, total)
    kind = item["kind"]
    if s.get("_pages", 1) > 1:
        _run(slide.shapes.title.text_frame.paragraphs[0], f" ({s['_page']} of {s['_pages']})", 16, MUTED, font=TITLE_FONT)
    top, width, height = BODY_TOP + Inches(0.05), CONTENT_W, BODY_H - Inches(0.05)
    if kind == "draft":
        _label(slide, MARGIN, top, width, f"For: {item['for']}", MUTED)
        # A draft is read as prose: a narrower column than the slide, on a panel of its own.
        panel_h = height - Inches(0.45)
        _rect(slide, MARGIN, top + Inches(0.4), width, panel_h, ACCENT_SOFT)
        inner_w, inner_h = width - Inches(0.5), panel_h - Inches(0.3)
        size = _fit(item["body"], inner_w, inner_h, 17, 9, 10)
        _, frame = _textbox(slide, MARGIN + Inches(0.25), top + Inches(0.55), inner_w, inner_h)
        for i, paragraph_text in enumerate(item["body"]):
            paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            paragraph.space_after = Pt(10)
            _rich(paragraph, paragraph_text, size, INK)
    elif kind == "register":
        rows = [[r["item"], r["rating"].title(), r["owner"], r["status"].title(), r["action"]] for r in item["rows"]]
        _table(slide, rows, [4, 1.1, 2, 1.4, 4], top, ["Item", "Rating", "Owner", "Status", "Action"], 14)
    elif kind == "case_file":
        groups = [(h, item[k]) for h, k in (("Facts", "facts"), ("Evidence", "evidence"), ("Open questions", "open_questions")) if item.get(k)]
        decision_h = Inches(0.95)
        gap = Inches(0.4)
        col_w = (width - gap * (len(groups) - 1)) / max(len(groups), 1)
        for i, (heading, lines) in enumerate(groups):
            x = MARGIN + i * (col_w + gap)
            _line(slide, x, top + Inches(0.05), col_w, ACCENT, 1.5)
            _label(slide, x, top + Inches(0.12), col_w, heading)
            _bullets(slide, x, top + Inches(0.5), col_w, height - decision_h - Inches(0.65), lines, 15)
        y = top + height - decision_h
        _rect(slide, MARGIN, y, width, decision_h, ACCENT_SOFT)
        _, frame = _textbox(slide, MARGIN + Inches(0.2), y, width - Inches(0.4), decision_h, MSO_ANCHOR.MIDDLE)
        lead = "For decision by a qualified person: "
        size = _fit([lead + item["for_decision"]], width - Inches(0.4), decision_h, 15, 9)
        _run(frame.paragraphs[0], lead, size, ACCENT, bold=True)
        _rich(frame.paragraphs[0], item["for_decision"], size, INK)
    elif kind == "reconciliation":
        _table(slide, s.get("_rows") or _reconciliation_rows(item), [5, 1.8, 5], top, ["Line", "Amount", "Effect"], 14, height=height - Inches(0.45), right=(1,))
        _, frame = _textbox(slide, MARGIN, top + height - Inches(0.38), width, Inches(0.36))
        _run(frame.paragraphs[0], "The sides agree once every item is applied; code checked this on the verified "
                                  "figures. Entries are proposals for approval.", 11, MUTED)
    elif kind == "plan":
        rows = [[st["when"], st["task"], st["owner"], st["done_when"]] for st in item["steps"]]
        _table(slide, rows, [1.6, 4.5, 2.2, 3.5], top, ["When", "Task", "Owner", "Done when"], 14)
    elif kind == "code":
        lines = item["code"].splitlines()
        _, frame = _textbox(slide, MARGIN, top, width, Inches(0.5))
        _run(frame.paragraphs[0], work_products.LANGUAGE_NAMES[item["language"]] + " \u00b7 ", 11, MUTED)
        _rich(frame.paragraphs[0], item["purpose"], 11, MUTED)
        note = "  \u2014  Draft: not run or reviewed. Numbers inside the code are not figures."
        if len(lines) > CODE_LINES:
            note += " Showing the first forty lines; the full code is in the source file."
        _run(frame.paragraphs[0], note, 11, MUTED)
        panel_h = height - Inches(0.6)
        _rect(slide, MARGIN, top + Inches(0.55), width, panel_h, ACCENT_SOFT)
        shown = lines[:CODE_LINES]
        # Courier New is 0.6 em wide: the size at which both the longest line and the line count fit.
        longest = max((len(line) for line in shown), default=1)
        size = max(7, min(13, int(Emu(int(width)).inches * 72 / (0.6 * max(longest, 1)) - 0.5),
                          int((Emu(int(panel_h)).inches - 0.2) * 72 / (1.2 * max(len(shown), 1)))))
        _, frame = _textbox(slide, MARGIN + Inches(0.1), top + Inches(0.62), width - Inches(0.2), panel_h - Inches(0.1))
        for i, line in enumerate(shown):
            paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            run = paragraph.add_run()
            run.text = line
            run.font.size = Pt(size)
            run.font.name = "Courier New"
            run.font.color.rgb = INK
    return slide


def formula(operation, inputs):
    """A calculated figure's formula, written the way a reader checks it by hand."""
    a = inputs
    if operation == "sum":
        return " + ".join(a)
    if operation in ("difference", "remainder"):
        return " − ".join(a)
    if operation == "average":
        return f"average of {', '.join(a)}"
    if operation == "ratio" and len(a) == 2:
        return f"{a[0]} ÷ {a[1]}"
    if operation == "growth_percent" and len(a) == 2:
        return f"({a[1]} − {a[0]}) ÷ {a[0]} × 100"
    if operation == "percent_of_total" and len(a) == 2:
        return f"{a[0]} ÷ {a[1]} × 100"
    if operation == "product":
        return " × ".join(a)
    if operation == "percent_of" and len(a) == 2:
        return f"{a[0]} × {a[1]} ÷ 100"
    return f"{operation.replace('_', ' ')} of {', '.join(a)}"


def _source_text(figure):
    if figure["basis"] == "client":
        return f"Client's words: “{figure['quote']}”"
    if figure["basis"] == "computed":
        return f"Calculated: {formula(figure['operation'], figure['inputs'])}"
    figures = _FIGURES.get()
    rationale = _TAG_RE.sub(lambda m: f"{format_value(figures[m.group(1)], figures)} ({m.group(1)})"
                            if m.group(1) in figures else m.group(0), figure["rationale"])
    return f"Assumption: {rationale}"


def _sources_slides(prs, spec, s, number, total):
    figures = spec["content"]["figures"]
    slides = []
    chunks = [figures[i:i + SOURCES_PER_SLIDE] for i in range(0, len(figures), SOURCES_PER_SLIDE)]
    for k, chunk in enumerate(chunks):
        title = s["title"] if len(chunks) == 1 else f"{s['title']} ({k + 1} of {len(chunks)})"
        slide = _frame(prs, spec, title, [], number + k, total)
        rows = [[f["id"], f["label"], value_cell(f, {x["id"]: x for x in figures}), house.BASIS[f["basis"]], _source_text(f)] for f in chunk]
        _table(slide, rows, [0.6, 3.2, 1.6, 1.2, 5.6], BODY_TOP + Inches(0.05), ["Ref", "Figure", "Value", "Basis", "Where it comes from"], 13, right=(2,))
        slides.append(slide)
    return slides


RENDERERS = {
    "title": _title_slide,
    "executive-summary": _bullets_slide,
    "situation": _situation_slide,
    "issue-tree": _issue_tree_slide,
    "finding": _finding_slide,
    "options": _options_slide,
    "recommendation": _recommendation_slide,
    "roadmap": _roadmap_slide,
    "kpis": _two_column_table_slide("kpis", ["Measure", "Target"], ["name", "target"], [4, 7]),
    "risks": _two_column_table_slide("risks", ["Risk", "Mitigation"], ["risk", "mitigation"], [5, 6]),
    "work": _work_slide,
}


def slide_count(spec):
    figures = len(spec["content"]["figures"])
    sources = max(1, -(-figures // SOURCES_PER_SLIDE))
    return sum(sources if s["kind"] == "sources" else len(work_pages(spec, s)) if s["kind"] == "work" else 1 for s in spec["slides"])


def checked_role(spec, engagement, catalog=None):
    """The catalog role for ``spec``, or ValueError. Every renderer (deck, memo, workbook)
    calls this first (Slice 123): the content is re-verified, the client's text is
    recomputed from the engagement (which must be valid, accepted and the spec's), and
    the role must be one the engagement asked for."""
    catalog = catalog if catalog is not None else load_catalog()
    problems = check_deck_spec(spec)
    if problems:
        raise ValueError("refusing to render: " + "; ".join(problems[:3]))
    if not isinstance(engagement, dict) or validate_engagement(engagement, catalog):
        raise ValueError("refusing to render: the engagement is not valid")
    if engagement.get("state") != "accepted" or engagement.get("id") != spec["engagement_id"]:
        raise ValueError("refusing to render: the spec does not belong to this accepted engagement")
    if client_text_of(engagement) != spec["client_text"]:
        raise ValueError("refusing to render: the spec's client text is not the engagement's")
    roles = {r["id"]: r for r in catalog["roles"]}
    if spec["role"] not in roles or spec["role"] not in engagement["roles"]:
        raise ValueError("refusing to render: the role is not one this engagement asked for")
    if spec.get("work_kinds", []) != work_products.required_kinds(roles[spec["role"]]):
        raise ValueError("refusing to render: the spec's work products are not the ones this role delivers")
    return roles[spec["role"]]


def render_deck(spec, engagement, catalog=None):
    """PowerPoint bytes for a deck spec, or ValueError.

    Trusts nothing in the spec it can derive: the client's text is recomputed from
    the engagement (which must be valid and accepted, and the spec's), the role's
    title comes from the catalog, and the content is re-verified and the slides
    rebuilt before anything is drawn. Any drawing error is a ValueError."""
    role = checked_role(spec, engagement, catalog)
    drawn = dict(spec, _role_title=role["title"], _boundary=role["boundary"],
                 _human_decides=list(role.get("human_decides", [])), _gated_actions=list(role.get("gated_actions", [])),
                 _date=house.long_date(engagement["created"]))
    token = _FIGURES.set({f["id"]: f for f in spec["content"]["figures"]})
    try:
        prs = Presentation()
        prs.slide_width, prs.slide_height = SLIDE_W, SLIDE_H
        total = slide_count(spec)
        number = 1
        for s in spec["slides"]:
            if s["kind"] == "sources":
                number += len(_sources_slides(prs, drawn, s, number, total))
            else:
                for page in work_pages(spec, s) if s["kind"] == "work" else [s]:
                    RENDERERS[s["kind"]](prs, drawn, page, number, total)
                    number += 1
        props = prs.core_properties
        props.title = spec["content"]["key_question"][:250]
        props.author = "AnalystOS"
        props.last_modified_by = "AnalystOS"  # never the library template's author
        props.subject = role["title"]
        props.keywords = f"{SPEC_FORMAT}; engagement {spec['engagement_id']}; spec sha256 {spec_digest(spec)}"
        props.comments = ("Every number shown is printed from a figure traced to the client's own words, "
                          "a stated calculation, or a labelled assumption.")
        buffer = io.BytesIO()
        prs.save(buffer)
        return buffer.getvalue()
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001 - a drawing failure is reported, never raised raw
        raise ValueError(f"could not draw the deck: {type(exc).__name__}") from exc
    finally:
        _FIGURES.reset(token)
