"""L4 - render a working-paper section with a footnote trail.

The caller supplies a title and a list of *findings*. Each finding is a dict::

    {
        "text": "Total FY2024 revenue was {answer}.",   # must contain {answer}
        "answer": 4200000.0,
        "citation": {"source": <hash>, "row": 3, "column": "revenue"},
        "format": "usd",                                # optional
    }

A ``citation`` is either one cell (a dict) or, for a computed metric, a list
of the cells it was derived from.

``format`` is optional and controls how ``answer`` is rendered before it
replaces ``{answer}``:

- omitted        -> ``str(answer)``, unchanged (the old behaviour)
- ``"number"``    -> thousands commas: ``4,200,000``
- ``"percent"``   -> one decimal plus a percent sign: ``57.1%``
- ``"usd"``       -> a dollar amount, compactly scaled: ``$1.2K`` / ``$4.2M`` / ``$1.3B``

- ``"number g"`` -> the number with its unit, ``200 g``: see ``analystos.l4.units``

A negative value renders in parentheses under any format but the last - ``($500.3M)`` -
the standard accounting convention for a loss.

``"usd"`` alone does not say what scale the raw number is *in* - a table's
"revenue" column might hold ``4200000`` meaning $4.2M, or ``4200000`` meaning
$4.2M-in-millions ($4.2 trillion). Getting this wrong produces a confidently
wrong figure, not an error (see docs/decisions.md, 2026-09-04 - hit twice
while demoing before this fix). So it is never guessed or set per finding:
``render_section`` takes one ``currency_unit`` for the *whole* section -
``"actual"`` (default, raw dollars), ``"thousands"``, or ``"millions"`` - and
every ``"usd"``-formatted answer in it is scaled the same way. Set it once,
by reading what the source document itself says ("$ in millions" is standard
on a real income statement), and every figure in the report is consistent
with it - there is no per-sentence choice left to get wrong.

``render_section`` fills each ``{answer}`` in, appends a numbered ``[n]``
marker, and lists the citations as footnotes underneath. It returns the
section as a string; it does not write a file.

``render_html`` turns that string into a standalone, printable HTML page.
``render_pdf`` turns it into a real generated PDF - not "open the HTML and
print" (see docs/decisions.md, Slice 24) - with `reportlab`. Both are
purpose-built for the format ``render_section`` produces - not a general
Markdown renderer - and both render the exact same parsed structure
(``_parse_section``): a title, body paragraphs, and footnote lines. A `[n]`
marker becomes a same-page anchor link in the HTML but only a plain
superscript in the PDF - a PDF has no equivalent low-effort mechanism, a
disclosed gap, not an oversight.
"""

import html
import io
import math
import re
from decimal import ROUND_HALF_UP, Decimal, localcontext
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

from analystos.l4.units import repeats_rate, shown_format, starts_with_unit

_MARKER_RE = re.compile(r"\[(\d+)\]")
_FOOTNOTE_RE = re.compile(r"^\[(\d+)\]\s*(.*)$")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_NARRATIVE_PLACEHOLDER_RE = re.compile(r"\{\{(\d+)\}\}")

_STYLE = """
body{font:16px/1.65 Georgia,'Times New Roman',serif;max-width:42rem;
  margin:3rem auto;padding:0 1.5rem;color:#1a1a1a}
h1{font-size:1.5rem;line-height:1.3;margin:0 0 1.75rem;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}
p{margin:0 0 1rem}
sup{line-height:0}
sup a{text-decoration:none;color:#2f5ce0;font-size:.72em;padding:0 .1em}
hr{border:0;border-top:1px solid #ccc;margin:2.5rem 0 1.25rem}
.footnotes{font-size:12.5px;line-height:1.5;color:#555;
  font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}
.footnotes p{margin:.35rem 0}
.footnotes .n{color:#1a1a1a;font-weight:600;margin-right:.3em}
.footnotes a{color:#2f5ce0;text-decoration:none;margin-left:.3em}
@media print{body{margin:0;max-width:none;font-size:12pt}
  sup a,.footnotes a{color:#000}}
"""


_FORMATS = ("number", "percent", "usd")
_CURRENCY_UNITS = {"actual": 1, "thousands": 1_000, "millions": 1_000_000}


def round_half_up(value, decimals=1):
    """``value`` rounded half away from zero at ``decimals`` places and
    formatted with thousands separators.

    Rounds the shortest decimal form of the float (``repr``), so 1.95 is
    exactly a half-way case and becomes 2.0 - ``format(1.95, ".1f")`` gives
    "1.9" because the float is stored as 1.9499999999999999556.

    Runs in a decimal context wide enough for any finite float (about 310
    digits): the default 28-digit context raised ``InvalidOperation`` for a
    value of ~1e30 or more.
    """
    with localcontext() as context:
        context.prec = _DECIMAL_PRECISION
        exact = Decimal(repr(float(value)))
        quantum = Decimal(1).scaleb(-decimals)
        return format(exact.quantize(quantum, rounding=ROUND_HALF_UP), f",.{decimals}f")


_COMPACT_UNITS = ((1_000, "K"), (1_000_000, "M"), (1_000_000_000, "B"), (10 ** 12, "T"))
_DECIMAL_PRECISION = 400  # > the ~310 digits of the largest finite float plus any sane number of decimals


def _compact_usd(raw_dollars, decimals=1, sign="$"):
    """Render a raw dollar amount as $X.XK / $X.XM / $X.XB, else $X.XX.

    ``decimals`` defaults to 1 (unchanged historical behaviour) but a caller
    building a footnote's visible arithmetic can ask for more - $1.95B
    compacted to 1 decimal is "$1.9B", which no longer adds up against the
    other operands in the same expression (see ``analystos.l4.rich_export
    ._arithmetic``, Slice 38).

    A value that rounds up to 1,000 of its unit moves to the next unit
    ($999,999 is "$1.0M", not "$1,000.0K"); the largest unit, T, has none above it.
    """
    with localcontext() as context:
        context.prec = _DECIMAL_PRECISION
        # Scale in Decimal so the division cannot itself introduce a float error.
        exact = Decimal(repr(float(raw_dollars)))
        index = max((i for i, (size, _) in enumerate(_COMPACT_UNITS) if raw_dollars >= size), default=None)
        if index is None:
            return f"{sign}{round_half_up(exact, max(2, decimals))}"
        while True:
            size, suffix = _COMPACT_UNITS[index]
            scaled = round_half_up(exact / size, decimals)
            if Decimal(scaled.replace(",", "")) >= 1000 and index + 1 < len(_COMPACT_UNITS):
                index += 1
                continue
            return f"{sign}{scaled}{suffix}"


def _measured(n):
    """``n`` with every decimal it has. One that does not end (a mean of three), or carries
    float noise (40 - 32.1), is rounded: to 2 decimals, or 3 significant digits below 1."""
    if n == int(n):
        return f"{int(n):,}"
    tidy = Decimal(repr(float(f"{n:.10g}")))
    if len(tidy.as_tuple().digits) < 10:
        return f"{tidy:,f}"
    text = round_half_up(n, 2) if n >= 1 else f"{Decimal(f'{n:.3g}'):f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def format_number(value, spec, currency_unit="actual", decimals=1):
    """Render ``value`` per ``spec`` (see module docstring); ``None`` = unchanged.

    Falls back to ``str(value)`` for a non-numeric answer even if a format was
    requested, so a text finding with a stray "format" key never crashes.
    Public (not ``_``-prefixed) because ``analystos.l2.narrate`` also needs
    it - a fact's displayed value must be computed exactly the same way
    whether it ends up in Slice 26's plain rendering or Slice 27's
    narrative, so there is exactly one implementation of "how a value
    gets formatted," not two that could drift apart. ``decimals`` only
    affects ``"usd"``'s compact K/M/B suffix (see ``_compact_usd``).
    """
    if not spec:
        return str(value)
    try:
        n = float(value)
    except (TypeError, ValueError, OverflowError):  # OverflowError: an int too large for a float
        return str(value)

    if not math.isfinite(n):
        return str(value)  # inf / nan are not amounts: show them as the text they are rather than format or raise

    negative = n < 0
    n = abs(n)

    if spec.startswith("number "):
        # A measured quantity: every printed decimal matters (0.05 mg is not 0.1 mg), and a
        # minus sign, because parentheses for a negative are an accounting convention.
        unit = spec.partition(" ")[2]
        return f"{'-' if negative else ''}{_measured(n)}{'' if unit == 'x' else ' '}{unit}"

    if spec == "percent":
        body = f"{round_half_up(n, decimals)}%"
    elif spec == "number":
        body = f"{n:,.0f}" if n == int(n) else round_half_up(n, decimals)
    elif spec.startswith("money "):
        sign = spec.partition(" ")[2]  # "\u20ac", "C$", "NOK", or "" when the document does not say
        body = _compact_usd(n, decimals, sign + " " if sign.isalpha() else sign)
    elif spec == "usd":
        if currency_unit not in _CURRENCY_UNITS:
            raise ValueError(
                f"unknown currency_unit {currency_unit!r}; "
                f"expected one of {tuple(_CURRENCY_UNITS)}"
            )
        amount = n * _CURRENCY_UNITS[currency_unit]
        if not math.isfinite(amount):
            return str(value)  # the unit scaling overflowed a float
        body = _compact_usd(amount, decimals)
    else:
        raise ValueError(f"unknown format {spec!r}; expected one of {_FORMATS}")

    return f"({body})" if negative else body


def _one_cell(cell):
    return f'source {cell["source"]} - row {cell["row"]}, column "{cell["column"]}"'


def _footnote(n, citation):
    if isinstance(citation, list):
        return f"[{n}] computed from: " + "; ".join(_one_cell(c) for c in citation)
    return f"[{n}] {_one_cell(citation)}"


def render_section(title, findings, currency_unit="actual"):
    """Return the section as text: heading, body with ``[n]`` markers, footnotes.

    ``currency_unit`` - ``"actual"`` (default), ``"thousands"``, or
    ``"millions"`` - is the scale every ``"usd"``-formatted finding's answer
    is expressed in; see the module docstring for why this is a single
    section-wide setting rather than a per-finding choice.
    """
    body = []
    footnotes = []
    for n, finding in enumerate(findings, start=1):
        text = finding["text"]
        if "{answer}" not in text:
            raise ValueError(
                f"finding {n}: text has no {{answer}} placeholder: {text!r}"
            )
        rendered = format_number(finding["answer"], finding.get("format"), currency_unit)
        body.append(text.replace("{answer}", rendered) + f" [{n}]")
        footnotes.append(_footnote(n, finding["citation"]))

    return (
        f"# {title}\n\n"
        + "\n\n".join(body)
        + "\n\n---\n"
        + "\n".join(footnotes)
        + "\n"
    )


def _para_html(text):
    """Escape a body paragraph, turn ``**text**`` into bold, and ``[n]`` into
    a superscript link (used by ``render_narrated_section``'s stat lines -
    see that function).
    """
    esc = html.escape(text)
    esc = _BOLD_RE.sub(lambda m: f"<strong>{m.group(1)}</strong>", esc)
    return _MARKER_RE.sub(
        lambda m: (
            f'<sup><a href="#fn{m.group(1)}" id="ref{m.group(1)}">'
            f"{m.group(1)}</a></sup>"
        ),
        esc,
    )


def _note_html(line):
    """Turn a ``[n] ...`` footnote line into an anchored, back-linked <p>."""
    m = _FOOTNOTE_RE.match(line.strip())
    if not m:
        return f"<p>{html.escape(line.strip())}</p>"
    n, rest = m.group(1), html.escape(m.group(2))
    return (
        f'<p id="fn{n}"><span class="n">{n}.</span>{rest}'
        f' <a href="#ref{n}">&#8617;</a></p>'
    )


def _quoted(source_hash, exact_text):
    # A footnote is one line everywhere it is read back, so a quote that runs over
    # a line break is shown with a space there; the stored citation is not changed.
    exact_text = re.sub(r"[ \t]*[\r\n]+[ \t]*", " ", exact_text)
    return f'source {source_hash} - "{exact_text}"'


def narrated_footnote(n, source_hash, citation):
    """Public (not ``_``-prefixed) because ``analystos.l4.rich_export``
    also needs it - the same "one implementation, not two that could
    drift" reasoning as ``format_number``/``display_value`` above.
    """
    if isinstance(citation, list):
        return f"[{n}] computed from: " + "; ".join(_quoted(source_hash, c) for c in citation)
    return f"[{n}] {_quoted(source_hash, citation)}"


def event_line(segment):
    """Compose a verified ``event`` segment's parts into one timeline
    string - ``what`` always, then ``(date)``, ``status``, and
    ``next: next_step`` only where the source actually supplied them
    (Slice 32). Every digit here is a verified substring; the model never
    typed it. One implementation, shared by every renderer.
    """
    line = segment["what"]
    if segment.get("date"):
        line += f" ({segment['date']})"
    if segment.get("status"):
        line += f" — {segment['status']}"
    if segment.get("next_step"):
        line += f" — next: {segment['next_step']}"
    return line


def usd_decimals(value, currency_unit="actual"):
    """Decimals a compact dollar amount needs to say what the source said (Slice 157):
    $1.95 billion is "$1.95B", never "$2.0B". The fewest of one to three that lose nothing;
    an amount no short form can hold (a computed average) keeps one, or two in billions."""
    try:
        amount = abs(float(value)) * _CURRENCY_UNITS.get(currency_unit, 1)
    except (TypeError, ValueError, OverflowError):
        return 1
    if not math.isfinite(amount):
        return 1
    if amount < 1_000:  # "$0.105" is not "$0.11"; a computed amount with no end keeps cents
        return max(2, printed_decimals(amount, 8))
    size = max(size for size, _ in _COMPACT_UNITS if amount >= size)
    with localcontext() as context:
        context.prec = _DECIMAL_PRECISION
        # 2.01 * 1e6 is 2009999.9999999998: noise, not digits
        digits = Decimal(f"{amount:.12g}").normalize()
        places = -(digits / size).normalize().as_tuple().exponent
    if places <= 3:
        return max(1, places)
    count = len(digits.as_tuple().digits)
    if count <= 6 and size > 1_000:
        return places  # "$1.23456T"
    if count <= 10 and size == 1_000:
        return None  # no short form holds it: "$1,250.75"
    return 2 if size == 1_000_000_000 else 1


def printed_decimals(value, most=4):
    """The fewest decimals, at least one, that lose nothing: 5.125 keeps three. One for a value that needs
    more than ``most``, which was computed (12.345678...) and not printed."""
    try:
        text = f"{Decimal(f'{abs(float(value)):.10g}'):f}"
    except (TypeError, ValueError, OverflowError, ArithmeticError):
        return 1
    places = len(text.partition(".")[2].rstrip("0"))
    return max(1, places) if places <= most and len(text.replace(".", "").strip("0")) < 10 else 1


def format_shown(value, spec, currency_unit="actual"):
    """``format_number`` at the precision a report prints: see ``usd_decimals`` and ``printed_decimals``."""
    if spec == "usd" or str(spec).startswith("money "):
        decimals = usd_decimals(value, currency_unit if spec == "usd" else "actual")
        if decimals is not None:
            return format_number(value, spec, currency_unit, decimals)
        amount = abs(float(value)) * (_CURRENCY_UNITS.get(currency_unit, 1) if spec == "usd" else 1)
        sign = "$" if spec == "usd" else spec.partition(" ")[2]
        places = printed_decimals(amount, 6) if amount != int(amount) else 0
        text = f"{sign}{' ' if sign.isalpha() else ''}{round_half_up(amount, max(2, places) if places else 0)}"
        return f"({text})" if value < 0 else text
    return format_number(value, spec, currency_unit, printed_decimals(value, 10))


def display_value(segment, currency_unit="actual"):
    """The final string a verified segment's value renders as - a
    formatted number for a quote/computed segment that has one, an
    event's composed timeline line for an ``event`` segment, else its
    plain (qualitative) quoted text. Shared by ``render_narrated_section``
    below and ``render_narrative_section``/``analystos.l2.narrate`` (which
    builds the manifest a narrative pass is shown) - a fact's displayed
    value must be identical wherever it appears, not two implementations
    that could quietly drift apart.
    """
    if segment["type"] == "event":
        return event_line(segment)
    if "value" in segment:
        spec = shown_format(segment)
        if segment["type"] == "computed" and spec in ("percent", "number"):
            return format_number(segment["value"], spec, currency_unit, worked_decimals(segment["value"]))
        return format_shown(segment["value"], spec, currency_unit)
    return segment["text"]


def worked_decimals(value):
    """One decimal for a figure that was worked out, or two significant digits when one would print zero."""
    return 1 if value == 0 or not math.isfinite(value) or abs(value) >= 0.05 else min(12, 1 - math.floor(math.log10(abs(value))))


def bare_value(segment):
    """The number alone, for a sentence that names its unit itself."""
    n = abs(segment["value"])
    return ("-" if segment["value"] < 0 else "") + (_measured(n) if math.isfinite(n) else str(n))


def value_in(text, segment, currency_unit="actual"):
    """A figure as it reads before ``text``: without its rate where ``text`` names it ("{{3}} points")."""
    if "value" in segment and segment.get("value") is not None and repeats_rate(text, segment):
        return bare_value(segment)
    return display_value(segment, currency_unit)


def render_narrated_section(title, source_hash, segments, currency_unit="actual"):
    """Render verified segments from ``analystos.l2.analyze.analyze_document``
    as a section - same overall shape ``render_section`` produces (title,
    body paragraphs, ``---``, numbered footnotes), so ``render_html`` and
    ``render_pdf`` need no changes to render this too.

    Each segment is one of ``"quote"``, ``"computed"``, ``"event"``, or
    ``"prose"`` (see ``analystos.l2.analyze`` for the verified shape). A
    quote/computed/event segment becomes one paragraph - a plain sentence
    if its ``"display"`` is ``"inline"``, a standalone bold stat line if
    ``"stat"`` - with a footnote quoting the exact source text it was
    verified against; an ``event`` renders its composed timeline line
    (``event_line``). Prose has no footnote - it never carries a citable
    number in the first place.
    """
    body = []
    footnotes = []
    n = 0
    for segment in segments:
        if segment["type"] == "prose":
            body.append(segment["text"])
            continue

        n += 1
        if "value" in segment:
            rendered = display_value(segment, currency_unit)
            after = segment["sentence"].partition("{value}")[2]
            if starts_with_unit(after, segment) or repeats_rate(after, segment):
                rendered = bare_value(segment)
            text = segment["sentence"].replace("{value}", rendered)
        else:
            # a qualitative quote (its quoted text) or an event (its
            # composed timeline line) - display_value handles both.
            text = display_value(segment, currency_unit)

        # A forward-looking figure is marked inline so this plain fallback
        # can't mislead any more than the rich path can (Slice 31). Plain
        # text - no markup - so it flows through render_html/render_pdf
        # untouched.
        horizon = segment.get("horizon", "reported")
        if horizon in ("guidance", "projected"):
            text = f"{text} ({horizon})"

        if segment.get("display") == "stat" and segment.get("label"):
            body.append(f"**{segment['label']}:** {text} [{n}]")
        else:
            body.append(f"{text} [{n}]")
        footnotes.append(narrated_footnote(n, source_hash, segment["citation"]))

    return (
        f"# {title}\n\n"
        + "\n\n".join(body)
        + "\n\n---\n"
        + "\n".join(footnotes)
        + "\n"
    )


def render_narrative_section(title, source_hash, segments, paragraphs, currency_unit="actual"):
    """Render ``analystos.l2.narrate.write_narrative``'s paragraphs as a
    section - same shape every other renderer here produces, so
    ``render_html``/``render_pdf`` need no changes.

    ``segments`` are Slice 26's already-verified facts (unchanged); each
    ``paragraph["text"]`` may contain ``{{N}}`` placeholders referencing
    one by index - ``write_narrative`` has already checked every ``N`` is
    in range and points at a citable (non-``prose``) segment, so this
    function trusts that and just substitutes. A fact referenced more than
    once keeps the same footnote number every time (assigned by first
    appearance, not by segment order) - real citations, not one per use.
    """
    footnote_number = {}
    footnotes = []

    def _substitute(match):
        index = int(match.group(1))
        if index not in footnote_number:
            footnote_number[index] = len(footnotes) + 1
            footnotes.append(
                narrated_footnote(footnote_number[index], source_hash, segments[index]["citation"])
            )
        rendered = value_in(match.string[match.end():], segments[index], currency_unit)
        return f"{rendered} [{footnote_number[index]}]"

    body = [_NARRATIVE_PLACEHOLDER_RE.sub(_substitute, paragraph["text"]) for paragraph in paragraphs]

    return (
        f"# {title}\n\n"
        + "\n\n".join(body)
        + "\n\n---\n"
        + "\n".join(footnotes)
        + "\n"
    )


def _parse_section(section_md):
    """Split a rendered section into (title, body paragraphs, footnote lines).

    Shared by every L4 renderer (``render_html``, ``render_pdf``) - each is
    just a different rendering of this same parsed structure, so there is
    exactly one place that does the parsing.
    """
    body_part, _, notes_part = section_md.partition("\n---\n")
    chunks = [c.strip() for c in body_part.strip().split("\n\n") if c.strip()]

    title = ""
    paragraphs = []
    for chunk in chunks:
        if chunk.startswith("# ") and not title:
            title = chunk[2:].strip()
        else:
            paragraphs.append(chunk)

    notes = [line.strip() for line in notes_part.strip().split("\n") if line.strip()]
    return title, paragraphs, notes


def render_html(section_md):
    """Render a section produced by ``render_section`` as a standalone HTML page.

    Idempotent on a finished page: since Slice 30 the narrated default path
    returns a complete HTML document (``analystos.l4.rich_export``), and
    ``api/analyze.py`` / ``pipeline.main`` still call this on whatever
    ``build_report`` returned. Given something that is already a full
    document, return it untouched rather than wrapping ``<!doctype html>``
    in another ``<!doctype html>``.
    """
    if section_md.lstrip().lower().startswith("<!doctype html"):
        return section_md
    title, paragraphs, notes = _parse_section(section_md)

    esc_title = html.escape(title)
    body = "\n".join(f"<p>{_para_html(p)}</p>" for p in paragraphs)
    notes_html = "\n".join(_note_html(line) for line in notes)

    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f"<title>{esc_title}</title>\n<style>{_STYLE}</style>\n</head>\n<body>\n"
        f"<h1>{esc_title}</h1>\n{body}\n<hr>\n"
        f'<div class="footnotes">\n{notes_html}\n</div>\n</body>\n</html>\n'
    )


_FOOTNOTE_STYLE = ParagraphStyle(
    "AnalystOSFootnote", fontSize=8, leading=11, textColor=colors.HexColor("#555555")
)


def _para_pdf_markup(text):
    """Escape a body paragraph for reportlab's markup, turn ``**text**`` into
    bold and ``[n]`` into a superscript (used by ``render_narrated_section``'s
    stat lines - see that function).
    """
    esc = xml_escape(text)
    esc = _BOLD_RE.sub(lambda m: f"<b>{m.group(1)}</b>", esc)
    return _MARKER_RE.sub(lambda m: f"<super>{m.group(1)}</super>", esc)


def _note_pdf_markup(line):
    """Turn a ``[n] ...`` footnote line into reportlab markup with a bold number."""
    m = _FOOTNOTE_RE.match(line.strip())
    if not m:
        return xml_escape(line.strip())
    n, rest = m.group(1), xml_escape(m.group(2))
    return f"<b>{n}.</b> {rest}"


def render_pdf(section_md):
    """Render a section produced by ``render_section`` as real PDF bytes.

    A real generated PDF via ``reportlab`` - not "open the HTML and print"
    (see docs/decisions.md, Slice 24). Returns bytes; does not write a file,
    same contract as ``render_section`` returning a string.
    """
    title, paragraphs, notes = _parse_section(section_md)
    styles = getSampleStyleSheet()

    story = [Paragraph(xml_escape(title), styles["Title"]), Spacer(1, 16)]
    for paragraph in paragraphs:
        story.append(Paragraph(_para_pdf_markup(paragraph), styles["BodyText"]))
        story.append(Spacer(1, 10))
    if notes:
        story.append(Spacer(1, 8))
        story.append(HRFlowable(width="100%", color=colors.HexColor("#cccccc")))
        story.append(Spacer(1, 10))
        for line in notes:
            story.append(Paragraph(_note_pdf_markup(line), _FOOTNOTE_STYLE))
            story.append(Spacer(1, 3))

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=letter, title=title).build(story)
    return buf.getvalue()
