"""The house style shared by every file AnalystOS hands over (Slice 157).

One palette, one pair of typefaces, one way to draw a chart as a picture, and the lines of
context a reader looks for first (who it is for, what decision it informs, the date), which
come from the accepted engagement and nowhere else. Nothing here states a number: a chart's
labels are passed in already formatted by the caller.
"""

import io
import unicodedata
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

INK = "16202E"
MUTED = "5A6472"
FAINT = "8C95A1"
RULE = "C9CFD7"
ACCENT = "1B3A5C"        # the one brand colour: headings, bars, emphasis
ACCENT_SOFT = "EEF2F6"   # panels and table headers
ASSUMED = "A9B6C5"       # a bar or tile that rests on an assumption
INPUT_BLUE = "0000FF"    # workbook convention: a typed input
LINK_GREEN = "00703C"    # workbook convention: a link to another sheet
ASSUMPTION_FILL = "FFF8E1"

SERIF = "Georgia"  # headings: on every Windows and Mac machine
SANS = "Arial"     # text and tables: the same

BASIS = {"client": "Client", "computed": "Calculated", "assumption": "Assumption"}
VERDICT = {"supported": "Supported", "refuted": "Refuted", "untested": "Not yet tested"}

_FONTS = Path(__file__).resolve().parent / "fonts"
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December")


def rests_on_assumption(fig, figures):
    """True when ``fig`` is an assumption or is calculated from one, however many steps back.
    A total built on a guess is still a guess, so it is marked wherever it is drawn."""
    seen, queue = set(), [fig["id"]]
    while queue:
        fid = queue.pop()
        if fid in seen or fid not in figures:
            continue
        seen.add(fid)
        if figures[fid]["basis"] == "assumption":
            return True
        queue += figures[fid].get("inputs") or []
    return False


def assumption_note(fig, figures):
    """"assumption", "depends on an assumption", or "" for a figure that rests on neither."""
    if fig["basis"] == "assumption":
        return "assumption"
    return "depends on an assumption" if rests_on_assumption(fig, figures) else ""


def long_date(timestamp):
    """"23 November 2026" from the engagement's ISO timestamp."""
    when = datetime.strptime(timestamp[:10], "%Y-%m-%d")
    return f"{when.day} {_MONTHS[when.month - 1]} {when.year}"


def context_lines(engagement):
    """[(label, text)] for the title block: the client's own answers, word for word. A
    question the client left unanswered is left out rather than filled in."""
    answers = engagement["answers"]
    family_scope = next((answers[q["id"]] for q in engagement["questions"]
                         if q["id"] in answers and q["id"].endswith(".scope")), None)
    lines = [("Prepared for", answers.get("common.audience")), ("Decision", answers.get("common.decision")),
             ("Timing", answers.get("common.deadline")), ("Scope", family_scope),
             ("Out of scope", answers.get("common.out-of-scope"))]
    return [(label, text) for label, text in lines if text]


def boundary_line(role):
    """What the reader must still do, or "" for work that only informs."""
    if role["boundary"] == "human-decides":
        return "For the decision of a qualified person: " + "; ".join(role.get("human_decides", [])) + "."
    if role["boundary"] == "approval-gated":
        return "Drafts for approval before anything happens: " + "; ".join(role.get("gated_actions", [])) + "."
    return ""


def font(size, bold=False):
    return ImageFont.truetype(str(_FONTS / ("IBMPlexSans-SemiBold.ttf" if bold else "IBMPlexSans-Regular.ttf")), size)


def measure(face, text):
    """The width of ``text``. The bundled face has no East Asian letters or emoji and reports a
    narrow box for them; the font a reader's machine substitutes sets them a full em wide."""
    wide = "".join(ch for ch in text if unicodedata.east_asian_width(ch) in "WF")
    if not wide:
        return face.getlength(text)
    return face.getlength("".join(ch for ch in text if unicodedata.east_asian_width(ch) not in "WF")) + len(wide) * face.size


def can_draw(text):
    """True when the bundled face has every character of ``text``; a missing one draws as a box."""
    face = font(40)
    missing = bytes(face.getmask("\uffff"))
    return all(ch.isspace() or bytes(face.getmask(ch)) != missing for ch in text)


def clip_lines(lines, most):
    """At most ``most`` lines, the last ending in an ellipsis when some are left out."""
    return lines if len(lines) <= most else lines[:most - 1] + [lines[most - 1].rstrip() + "…"]


def wrap(text, face, width):
    """``text`` broken into lines no wider than ``width``; an over-long word is broken too."""
    lines, line = [], ""
    for word in text.split():
        while measure(face, word) > width:
            cut = next((i for i in range(len(word) - 1, 0, -1) if measure(face, word[:i]) <= width), 1)
            if line:
                lines.append(line)
                line = ""
            lines.append(word[:cut])
            word = word[cut:]
        trial = f"{line} {word}".strip()
        if line and measure(face, trial) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line] if line else lines or [""]


def text_height(texts, size, width_in, gap=0.0, leading=1.2):
    """Estimated height in inches of ``texts`` set at ``size`` points in a ``width_in`` column.
    IBM Plex Sans is slightly wider than Arial, so the estimate errs on the safe side."""
    face = font(100)
    width = width_in * 72 / size * 100
    lines = sum(len(wrap(t, face, width)) for t in texts)
    return (lines * size * leading + gap * len(texts)) / 72


def fit_size(texts, width_in, height_in, largest, smallest=9, gap=0.0):
    """The largest whole point size at which ``texts`` fit the box, never under ``smallest``."""
    for size in range(largest, smallest, -1):
        if text_height(texts, size, width_in, gap) <= height_in:
            return size
    return smallest


def bar_chart_png(labels, values, shown, assumed, width_in=6.5):
    """(PNG bytes, height in inches) of a horizontal bar chart drawn from zero.

    ``shown`` are the values as the document prints them; ``assumed`` marks bars that rest on
    an assumption, drawn lighter. Horizontal, so a long label is read without turning it."""
    px = 300  # per inch: sharp in print
    unit = px / 72
    width = int(width_in * px)
    label_font, value_font = font(int(9 * unit)), font(int(9 * unit), True)
    label_w = int(width * 0.30)
    wrapped = [wrap(label, label_font, label_w - 8 * unit) for label in labels]
    line_h = int(11.5 * unit)
    rows = [max(int(24 * unit), line_h * len(w) + int(9 * unit)) for w in wrapped]
    top = int(4 * unit)
    height = top * 2 + sum(rows)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    value_w = max(value_font.getlength(s) for s in shown) + 10 * unit
    low, high = min(0, *values), max(0, *values)
    span = (high - low) or 1
    left = label_w + (value_w if low < 0 else 0)
    plot = width - left - value_w
    zero = left + (0 - low) / span * plot
    y = top
    for lines, row, value, text, is_assumed in zip(wrapped, rows, values, shown, assumed):
        middle = y + row / 2
        for i, line in enumerate(lines):
            draw.text((label_w - 8 * unit, middle + (i - (len(lines) - 1) / 2) * line_h), line,
                      font=label_font, fill="#" + INK, anchor="rm")
        end = left + (value - low) / span * plot
        half = min(8 * unit, row * 0.34)
        if value:
            draw.rectangle([min(zero, end), middle - half, max(zero, end), middle + half],
                           fill="#" + (ASSUMED if is_assumed else ACCENT))
        if value < 0:
            draw.text((end - 5 * unit, middle), text, font=value_font, fill="#" + INK, anchor="rm")
        else:
            draw.text((end + 5 * unit, middle), text, font=value_font, fill="#" + INK, anchor="lm")
        y += row
    draw.line([zero, top, zero, height - top], fill="#" + FAINT, width=max(1, int(0.75 * unit)))
    out = io.BytesIO()
    image.save(out, "PNG", dpi=(px, px), optimize=True)
    return out.getvalue(), height / px
