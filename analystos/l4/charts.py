"""L4 - chart rendering as plain inline SVG. No charting library and no
new dependency: a browser renders SVG natively with zero JavaScript, and
pulling in something like ``matplotlib`` for this would add real weight
to Vercel's serverless functions for what a few hundred lines of string-
built markup already does. ``reportlab`` (already a dependency) has
``reportlab.graphics.charts`` for a PDF equivalent - deliberately not
built yet, see ``specs/slice-28/spec.md``.

Every function here takes already-resolved ``(label, value)`` pairs and
a format spec - this module knows nothing about verification, the same
separation ``analystos.l4.export.format_number`` already has from the
segments that feed it. Resolving a chart spec's ``fact_index`` list
against verified segments (and dropping an unverifiable point, or the
whole chart) is ``analystos.l4.rich_export``'s job, not this module's.
"""

import html

from analystos.l4 import house
from analystos.l4.export import format_shown, round_half_up

_WIDTH = 640
_HEIGHT = 280
# One colour carries every reported figure (Slice 157); a lighter one marks a figure that is
# guidance, projected or read from an image. Only a bridge uses a second hue, for a decrease.
_BAR = "#" + house.ACCENT
_LIGHT = "#" + house.ASSUMED
_ADD = "#6C8AA8"
_NEG = "#9B4A3F"
_PALETTE = (_BAR, "#6C8AA8", _LIGHT, "#8C95A1", _NEG)  # the donut's slices, the one chart that needs several
_AXIS_COLOR = "#" + house.FAINT
_TEXT_COLOR = "#" + house.INK
_LABEL_COLOR = "#" + house.MUTED


def _esc(text):
    return html.escape(str(text))


def _value_label(value, value_format, currency_unit):
    return _esc(format_shown(value, value_format, currency_unit))


def _svg_open(title):
    return (
        f'<svg viewBox="0 0 {_WIDTH} {_HEIGHT}" xmlns="http://www.w3.org/2000/svg" '
        f'role="img" aria-label="{_esc(title)}">'
    )


def columns(kind, values, value_format, currency_unit="actual", light=()):
    """The bars of a "bar" or "waterfall" chart as ``(from, to, colour, text)`` in the data's
    own units, plus the ``(low, high)`` range to draw. One definition for the SVG and the
    PDF, so a negative value goes below the line in both (Slice 157: the PDF used to draw a
    loss as a gain, and the SVG gave it a negative height)."""
    bars, running = [], 0.0
    last = len(values) - 1
    for i, value in enumerate(values):
        text = format_shown(value, value_format, currency_unit)
        if kind == "waterfall" and 0 < i < last:
            bars.append((running, running + value, _ADD if value >= 0 else _NEG, ("+" if value >= 0 else "") + text))
            running += value
        else:
            bars.append((0.0, value, _LIGHT if i < len(light) and light[i] else _BAR, text))
            running = value
    ends = [edge for start, end, _, _ in bars for edge in (start, end)]
    low, high = min(0.0, *ends), max(0.0, *ends)
    return bars, (low, high if high > low else low + 1)


def line_range(values):
    """``(low, high, zero_based)`` for a line chart: from zero unless every value sits in the
    top half of that range, where the movement would be invisible; the caller then says so."""
    low, high = min(values), max(values)
    if low >= 0 and low < high * 0.5:
        return 0.0, high, True
    pad = (high - low) * 0.35 or abs(high) * 0.1 or 1
    return low - pad, high, False


def _labels_svg(label, x, y, width, size=12):
    face = house.font(100)
    lines = house.clip_lines(house.wrap(str(label), face, width / size * 100), 3)
    return "".join(f'<text x="{x:.1f}" y="{y + i * size * 1.2:.1f}" text-anchor="middle" font-size="{size}" '
                   f'fill="{_LABEL_COLOR}">{_esc(line)}</text>' for i, line in enumerate(lines))


def needs_rows(kind, labels, width, size):
    """True when a label would not fit under its column in three lines, so bars run across."""
    slot = (width / len(labels) - 6) / size * 100
    return kind == "bar" and any(len(house.wrap(str(label), house.font(100), slot)) > 3 for label in labels)


def _rows_svg(title, categories, values, value_format, currency_unit, light):
    """The bar chart turned on its side, one row per label, for labels too long for columns."""
    bars, (low, high) = columns("bar", values, value_format, currency_unit, light)
    label_w, room = 230, 80
    face = house.font(100)
    wrapped = [house.clip_lines(house.wrap(str(c), face, (label_w - 12) / 12 * 100), 3) for c in categories]
    rows = [max(30, 15 * len(lines) + 10) for lines in wrapped]
    left = label_w + (room if low < 0 else 0)
    plot = _WIDTH - left - room

    def x_of(value):
        return left + (value - low) / (high - low) * plot
    parts, y = [], 6
    for (start, end, color, text), lines, row in zip(bars, wrapped, rows):
        middle = y + row / 2
        x0, x1 = x_of(min(start, end)), x_of(max(start, end))
        parts.append(f'<rect x="{x0:.1f}" y="{middle - 9:.1f}" width="{max(x1 - x0, 1):.1f}" height="18" fill="{color}"/>'
                     f'<text x="{x0 - 6 if end < 0 else x1 + 6:.1f}" y="{middle + 4.5:.1f}" text-anchor="{"end" if end < 0 else "start"}" '
                     f'font-size="13" font-weight="600" fill="{_TEXT_COLOR}">{_esc(text)}</text>')
        for i, line in enumerate(lines):
            parts.append(f'<text x="{label_w - 10}" y="{middle + 4 + (i - (len(lines) - 1) / 2) * 14.5:.1f}" text-anchor="end" '
                         f'font-size="12" fill="{_LABEL_COLOR}">{_esc(line)}</text>')
        y += row
    zero = x_of(0)
    return (_svg_open(title).replace(f"{_WIDTH} {_HEIGHT}", f"{_WIDTH} {y + 6}") + "".join(parts)
            + f'<line x1="{zero:.1f}" y1="6" x2="{zero:.1f}" y2="{y}" stroke="{_AXIS_COLOR}" stroke-width="1"/></svg>')


def _columns_svg(kind, title, categories, values, value_format, currency_unit, light):
    if needs_rows(kind, categories, _WIDTH - 20, 12):
        return _rows_svg(title, categories, values, value_format, currency_unit, light)
    pad_x, pad_top, pad_bottom = 10, 26, 52
    bars, (low, high) = columns(kind, values, value_format, currency_unit, light)
    if low < 0:
        pad_bottom += 16  # room for a value written under its bar
    plot_h = _HEIGHT - pad_top - pad_bottom

    def y_of(value):
        return pad_top + (high - value) / (high - low) * plot_h
    slot = (_WIDTH - 2 * pad_x) / len(values)
    bar_w = min(slot * 0.55, 96)
    parts = []
    for i, ((start, end, color, text), label) in enumerate(zip(bars, categories)):
        middle = pad_x + (i + 0.5) * slot
        top, bottom = y_of(max(start, end)), y_of(min(start, end))
        below = kind == "bar" and end < 0
        parts.append(
            f'<rect x="{middle - bar_w / 2:.1f}" y="{top:.1f}" width="{bar_w:.1f}" '
            f'height="{max(bottom - top, 1):.1f}" fill="{color}"/>'
            f'<text x="{middle:.1f}" y="{bottom + 16 if below else top - 7:.1f}" text-anchor="middle" '
            f'font-size="13" font-weight="600" fill="{_TEXT_COLOR}">{_esc(text)}</text>'
            + _labels_svg(label, middle, _HEIGHT - pad_bottom + (34 if low < 0 else 20), slot - 6))
        if kind == "waterfall" and i < len(bars) - 1:
            level = y_of(end)
            parts.append(f'<line x1="{middle + bar_w / 2:.1f}" y1="{level:.1f}" x2="{middle + slot - bar_w / 2:.1f}" '
                         f'y2="{level:.1f}" stroke="{_AXIS_COLOR}" stroke-dasharray="3,3"/>')
    zero = y_of(0)
    return (_svg_open(title) + "".join(parts)
            + f'<line x1="{pad_x}" y1="{zero:.1f}" x2="{_WIDTH - pad_x}" y2="{zero:.1f}" stroke="{_AXIS_COLOR}" stroke-width="1"/>'
            + "</svg>")


def bar_chart_svg(title, categories, values, value_format="number", currency_unit="actual", light=()):
    """A vertical bar chart comparing ``values`` across ``categories`` -
    the shape for a segment/peer/region comparison. Returns an ``<svg>``
    string sized to fill its container; embed directly in HTML. The title is
    the drawing's accessible name; the page prints it as the caption.
    """
    return _columns_svg("bar", title, categories, values, value_format, currency_unit, light)


def waterfall_chart_svg(title, labels, values, value_format="usd", currency_unit="actual", light=()):
    """A bridge / waterfall: ``values[0]`` is a start level, ``values[1:-1]``
    are signed components that add up to the move, ``values[-1]`` is the end
    level. Callers (``rich_export._resolve_chart``) must have already
    confirmed ``values[0] + sum(values[1:-1]) ≈ values[-1]`` - this only
    draws it.
    """
    return _columns_svg("waterfall", title, labels, values, value_format, currency_unit, light)


def line_chart_svg(title, x_labels, values, value_format="usd", currency_unit="actual", light=()):
    """A line chart tracing ``values`` across ``x_labels`` (periods) - the
    shape for a trend over time. See ``line_range`` for the scale.
    """
    pad_x, pad_top, pad_bottom = 44, 28, 44
    plot_h = _HEIGHT - pad_top - pad_bottom
    low, high, _ = line_range(values)
    step = (_WIDTH - 2 * pad_x) / max(len(values) - 1, 1)
    points = [(pad_x + i * step, pad_top + (high - v) / ((high - low) or 1) * plot_h) for i, v in enumerate(values)]
    dots = []
    for i, ((x, y), value, label) in enumerate(zip(points, values, x_labels)):
        fill = _LIGHT if i < len(light) and light[i] else _BAR
        dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{fill}"/>'
                    f'<text x="{x:.1f}" y="{y - 11:.1f}" text-anchor="middle" font-size="13" font-weight="600" '
                    f'fill="{_TEXT_COLOR}">{_value_label(value, value_format, currency_unit)}</text>'
                    + _labels_svg(label, x, pad_top + plot_h + 20, step - 6))
    base = pad_top + plot_h
    return (_svg_open(title)
            + f'<line x1="{pad_x - 34}" y1="{base}" x2="{_WIDTH - pad_x + 34}" y2="{base}" stroke="{_AXIS_COLOR}" stroke-width="1"/>'
            + '<polyline points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
            + f'" fill="none" stroke="{_BAR}" stroke-width="2.25"/>' + "".join(dots) + "</svg>")


def donut_chart_svg(title, categories, values, value_format="usd", currency_unit="actual"):
    """A donut chart showing ``values`` as a share of their total - the
    shape for a composition/mix breakdown, with a legend since a ring
    alone can't carry category labels legibly.
    """
    total = sum(values) or 1
    cx, cy, r, stroke = 130, _HEIGHT / 2, 85, 34
    circumference = 2 * 3.14159265 * r

    arcs = []
    offset = 0.0
    for i, val in enumerate(values):
        fraction = val / total
        dash = fraction * circumference
        color = _PALETTE[i % len(_PALETTE)]
        arcs.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" '
            f'stroke-width="{stroke}" '
            f'stroke-dasharray="{dash:.2f} {circumference - dash:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 {cx} {cy})"/>'
        )
        offset += dash

    legend = []
    legend_x, legend_y = 260, cy - (len(categories) * 26) / 2 + 8
    for i, (cat, val) in enumerate(zip(categories, values)):
        y = legend_y + i * 26
        pct = val / total * 100
        color = _PALETTE[i % len(_PALETTE)]
        legend.append(
            f'<rect x="{legend_x}" y="{y - 11}" width="14" height="14" rx="3" fill="{color}"/>'
            f'<text x="{legend_x + 22}" y="{y:.1f}" font-size="13" fill="{_TEXT_COLOR}">'
            f'{_esc(cat)}</text>'
            f'<text x="{legend_x + 22}" y="{y + 16:.1f}" font-size="12" fill="{_LABEL_COLOR}">'
            f'{_value_label(val, value_format, currency_unit)} ({round_half_up(pct, 0)}%)</text>'
        )

    return (
        _svg_open(title)
        + f'<text x="30" y="24" font-size="15" font-weight="600" '
        + f'fill="{_TEXT_COLOR}">{_esc(title)}</text>'
        + "".join(arcs)
        + "".join(legend)
        + "</svg>"
    )
