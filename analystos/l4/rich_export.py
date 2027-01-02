"""L4 - render a *rich* report: an executive summary, a section-by-section
body (each section optionally carrying a chart), and a visually distinct
outlook block - real structure, not the flat title/paragraphs/footnotes
shape every other renderer in ``analystos.l4.export`` shares.

That flat shape is exactly why this is a separate module rather than an
addition to ``export.py``: ``render_section``/``render_narrated_section``/
``render_narrative_section`` all produce one text intermediate
(``_parse_section`` then turns it into HTML or PDF), and a rich report's
sections/charts/outlook genuinely don't fit that shape. ``render_rich_report``
builds HTML directly instead.

``report`` is::

    {
        "executive_summary": [{"text": "..."}, ...],
        "sections": [
            {"heading": "...", "paragraphs": [{"text": "..."}, ...],
             "chart": {"type": "bar"|"line"|"donut", "title": "...",
                       "format": "usd"|"percent"|"number",
                       "series": [{"label": "...", "fact_index": N}, ...]}
             or None},
            ...
        ],
        "outlook": [{"text": "..."}, ...] or None,
    }

Every paragraph uses the exact ``{{N}}`` placeholder mechanism
``analystos.l2.narrate``/``render_narrative_section`` already established
- this module trusts that input the same way ``render_narrative_section``
does (validation is L2's job, already built). A chart's ``fact_index``
values are different: nothing upstream validates them yet (no L2 stage
produces chart specs today - see ``specs/slice-28/spec.md``), so
``_resolve_chart`` does its own defensive check here, dropping a single
bad point or the whole chart rather than ever rendering something
misleading. See ``docs/decisions.md``, 2026-09-06, for why this scope
line is drawn where it is.
"""

import html
import re

from analystos.l4.charts import (
    bar_chart_svg,
    donut_chart_svg,
    line_chart_svg,
    line_range,
    waterfall_chart_svg,
)
from analystos.l4.basis import FORWARD_HORIZONS, IMAGE_FOOTNOTE, UNCLEAR, basis_text, unclear_note
from analystos.l4.report_data import (all_figures, changes, cited_figures, figure_row, growth_ends, method,
                                      prepared, timeline)
from analystos.l4.export import (
    _BOLD_RE,
    display_value,
    format_number,
    format_shown,
    round_half_up,
    worked_decimals,
    value_in,
)
from analystos.l4.headings import GAPS_HEADING, OUTLOOK_HEADING, QUESTIONS_HEADING, WATCH_HEADING
from analystos.l4.units import shown_format, unit_key

_PLACEHOLDER_RE = re.compile(r"\{\{(\d+)\}\}")
# Plain-text sentinels emitted by _substitute (before html.escape) and
# turned into real markup by _para_html (after it) - the same escape-then-
# convert two-pass the [n] markers use. U+27E6/27E7 never occur in
# financial prose and pass through html.escape untouched.
#   guidance/projected -> a forward-looking marker
_TAG_RE = re.compile("⟦(guidance|projected|non-gaap|image|unclear)⟧")
_FORWARD_HORIZONS = FORWARD_HORIZONS
# Our own note marker. A bracketed number in the source ("Clause [2]") is the source's text, not a note.
NOTE_RE = re.compile("⟦#(\\d+)⟧")


def plain(text):
    """Source or model text with our marker brackets taken out, so it cannot forge one."""
    return str(text).replace("⟦", "[").replace("⟧", "]")

_CHART_RENDERERS = {
    "bar": bar_chart_svg,
    "line": line_chart_svg,
    "donut": donut_chart_svg,
    "waterfall": waterfall_chart_svg,
}

_STYLE = """
:root{
  --ink:#16202E; --ink-soft:#5A6472; --paper:#FFFFFF; --panel:#EEF2F6;
  --rule:#C9CFD7; --verified:#1B3A5C; --verified-bg:#EEF2F6;
  --computed:#1B3A5C; --computed-bg:#EEF2F6;
  --interp:#7A5C1E; --interp-bg:#F8F5EC;
  --neg:#9B2C2C; --pos:#1E6B45;
  --font-display:"IBM Plex Serif",Georgia,"Times New Roman",serif;
  --font-sans:"IBM Plex Sans",-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;
  --font-mono:"IBM Plex Mono",ui-monospace,"SF Mono",Menlo,Consolas,monospace;
}
*{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{margin:0;background:var(--paper);color:var(--ink);font-family:var(--font-sans);
  font-size:15px;line-height:1.6;font-variant-numeric:tabular-nums;-webkit-font-smoothing:antialiased}
.wrap{max-width:55rem;margin:0 auto;padding:0 28px 100px}
.pdf-btn{position:fixed;top:20px;right:24px;z-index:10;font-family:var(--font-sans);
  font-size:.82rem;font-weight:600;color:var(--paper);background:var(--ink);
  border:none;border-radius:5px;padding:9px 16px;cursor:pointer;
  box-shadow:0 2px 8px rgba(0,0,0,.18)}
.pdf-btn:hover{background:var(--verified)}
header.masthead{padding:38px 0 20px;border-bottom:2px solid var(--ink);
  display:flex;justify-content:space-between;align-items:flex-end;gap:24px;flex-wrap:wrap}
header.masthead h1{font-family:var(--font-display);font-weight:600;font-size:1.8rem;
  margin:0 0 6px;letter-spacing:-0.01em}
header.masthead .sub{color:var(--ink-soft);font-size:.9rem}
header.masthead .meta{text-align:right;font-size:.8rem;color:var(--ink-soft);line-height:1.5}
p{margin:0 0 .8rem;max-width:74ch}

.kpi-strip{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:0;
  margin:28px 0 6px;border-top:1px solid var(--ink)}
.kpi{padding:14px 12px 6px;border-right:1px solid var(--rule)}
.kpi:last-child{border-right:none}
.kpi .label{font-size:.72rem;color:var(--ink-soft);margin-bottom:6px}
.kpi .value{font-family:var(--font-display);font-size:1.4rem;font-weight:600}
.kpi .delta{font-size:.8rem;margin-top:3px}
.kpi .delta.pos{color:var(--pos)} .kpi .delta.neg{color:var(--neg)}
.kpi .delta.neutral{color:var(--ink-soft)}
.kpi .basis,.chart-card .basis{font-family:var(--font-mono);font-size:.6rem;text-transform:uppercase;letter-spacing:.04em;color:var(--interp)}
.kpi .basis{margin-top:3px}
.basis-note{font-size:.8rem;color:var(--ink-soft);margin:12px 0 0}

section{margin-top:40px}
h2{font-family:var(--font-display);font-weight:600;font-size:1.2rem;
  padding-bottom:8px;border-bottom:1px solid var(--rule);margin:0 0 14px}

sup a{color:var(--computed);text-decoration:none;font-size:.7rem;font-weight:600;padding:0 1px}
.horizon-tag{font-family:var(--font-mono);font-size:.6rem;font-weight:600;
  letter-spacing:.06em;text-transform:uppercase;color:var(--interp);
  vertical-align:.15em;margin-left:.2em;white-space:nowrap}

.exec-summary{background:var(--panel);border:1px solid var(--rule);border-width:1px 0;
  padding:22px 24px;margin-top:24px}
.exec-summary h2{border:none;padding:0;margin-bottom:12px}
.analysis-block{background:var(--interp-bg);border-left:3px solid var(--interp);
  padding:14px 16px;margin:16px 0;border-radius:0}
.analysis-block .tag{font-size:.68rem;font-weight:700;color:var(--interp);
  text-transform:uppercase;letter-spacing:.04em;margin-bottom:6px;display:block}
.analysis-block p{margin-bottom:0}

.chart-card{margin:18px 0 6px}
.chart-card svg{width:100%;height:auto;display:block}
.chart-card figcaption{font-weight:600;font-size:.9rem;margin-bottom:6px}
.chart-card .note{font-size:.76rem;color:var(--ink-soft);margin:4px 0 0}

table.data{width:100%;border-collapse:collapse;font-size:.86rem;margin:10px 0 6px}
table.data th{background:var(--verified);color:#fff;font-weight:600;text-align:left;padding:8px 10px}
table.data td{padding:8px 10px;border-bottom:1px solid var(--rule);vertical-align:top}
table.data td:first-child{font-weight:600}
table.data .r{text-align:right;white-space:nowrap}
table.data a{color:var(--computed);text-decoration:none}
.table-title{font-weight:600;font-size:.9rem;margin:16px 0 0}
.table-scroll{overflow-x:auto}
.implication{background:var(--panel);border-left:3px solid var(--verified);padding:12px 16px;margin:16px 0 0}
.implication b{color:var(--verified)}

.gaps{margin:0;padding-left:1.2em}
.gaps li{margin-bottom:.5rem;max-width:74ch}

.timeline{border-left:2px solid var(--rule);padding-left:18px;margin:14px 0}
.tl-item{position:relative;margin-bottom:14px;font-size:.9rem}
.tl-item::before{content:'';position:absolute;left:-23px;top:5px;width:9px;height:9px;
  border-radius:50%;background:var(--verified)}
.tl-date{font-size:.78rem;color:var(--ink-soft);font-weight:600;display:block}

.outlook{background:var(--interp-bg);border-top:2px solid var(--interp);
  padding:20px 24px;margin-top:36px}
.outlook h2{border:none;padding:0;color:var(--interp);margin-bottom:10px}
.outlook .interp{color:var(--ink)}
.outlook .interp b{color:var(--interp)}

footer.footnotes{margin-top:52px;padding-top:16px;border-top:1px solid var(--ink);
  font-size:.8rem;color:var(--ink-soft)}
footer.footnotes code{font-family:var(--font-mono);font-size:.72rem;overflow-wrap:anywhere}
footer.footnotes .heading{font-family:var(--font-sans);font-weight:600;font-size:.72rem;
  letter-spacing:.06em;text-transform:uppercase;color:var(--ink-soft);margin-bottom:8px}
footer.footnotes p{margin:.35rem 0;max-width:none}
footer.footnotes .n{color:var(--ink);font-weight:600;margin-right:.35em}
footer.footnotes a{color:var(--computed);text-decoration:none;margin-left:.35em}

@media print{
  body{background:#fff}
  .pdf-btn{display:none}
  .exec-summary,.outlook,.chart-card,.analysis-block,.gaps li,
  .kpi-strip,.tl-item,section{break-inside:avoid}
}
"""


def _substitute(text, segments, source_hash, currency_unit, footnote_number, footnotes):
    """Replace every ``{{N}}`` in ``text`` with its verified display value
    and a plain ``[n]`` marker - text only, no HTML yet (that happens in
    ``_para_html``, after escaping - inserting real ``<sup><a>`` markup
    here would just get HTML-escaped again downstream). Assigns footnote
    numbers by first appearance across the *whole* document (shared state
    passed in, not reset per paragraph/section). Trusts ``N`` is valid,
    the same way ``render_narrative_section`` trusts it; validating
    placeholders is Slice 27's job (``analystos.l2.narrate
    ._validate_paragraph``), already done before this ever runs.
    """
    def _sub(match):
        index = int(match.group(1))
        segment = segments[index]
        if index not in footnote_number:
            footnote_number[index] = len(footnotes) + 1
            footnotes.append(note_text(segment, currency_unit))
        n = footnote_number[index]
        # An event's display_value() is the FULL composed timeline ("what
        # (date) - status - next: ...") - right for the dedicated .timeline
        # widget, wrong mid-sentence: a model writing "the {{N}} closed in
        # May" expects a short phrase, not the whole timeline dumped inline.
        # Found live 2026-09-11: the full string leaking into 6+ places,
        # verbatim, with "next:" showing through as a raw artifact.
        rendered = plain(segment["what"] if segment.get("type") == "event" else value_in(match.string[match.end():], segment, currency_unit))
        horizon = segment.get("horizon", "reported")
        h_tag = f" ⟦{horizon}⟧" if horizon in _FORWARD_HORIZONS else ""
        # A non-GAAP figure carries its own visible tag the same way a
        # forward-looking one does - never let an adjusted figure read as
        # though it were the audited measure. See specs/slice-45/spec.md.
        g_tag = " ⟦non-gaap⟧" if segment.get("gaap_status") == "non_gaap" else ""
        i_tag = " ⟦image⟧" if segment.get("source") == "image" else ""
        u_tag = " ⟦unclear⟧" if segment.get("attribution") == "unresolved" else ""
        # Whether it was quoted or calculated is said in the note itself (Slice 157).
        return f"{rendered}{h_tag}{g_tag}{i_tag}{u_tag}\u00a0⟦#{n}⟧"

    return _PLACEHOLDER_RE.sub(_sub, plain(text))


def _para_html(text, footnotes):
    """Escape a paragraph, then turn ``**bold**`` and ``[n]`` markers into
    real HTML - in that order, so nothing inserted here ever gets
    re-escaped. A marker becomes a same-page anchor link carrying the
    real citation text as a native ``title`` (hover-visible with zero
    JavaScript), looked up from ``footnotes`` by its number.
    """
    esc = html.escape(text)
    esc = _BOLD_RE.sub(lambda m: f"<strong>{m.group(1)}</strong>", esc)

    def _tag(match):
        kind = match.group(1)
        label = {"image": "from image", "unclear": UNCLEAR}.get(kind, kind)
        return f'<span class="horizon-tag">{label}</span>'

    esc = _TAG_RE.sub(_tag, esc)

    def _marker(match):
        n = match.group(1)
        title = html.escape(footnotes[int(n) - 1])
        return f'<sup><a href="#fn{n}" id="ref{n}" title="{title}">{n}</a></sup>'

    return NOTE_RE.sub(_marker, esc)


def _paragraphs_html(paragraphs, segments, source_hash, currency_unit, footnote_number, footnotes):
    return "\n".join(
        f"<p>{_para_html(_substitute(p['text'], segments, source_hash, currency_unit, footnote_number, footnotes), footnotes)}</p>"
        for p in paragraphs
    )


def _fmt(value, spec, currency_unit, decimals=1):
    if decimals is None:
        return format_shown(value, spec or "number", currency_unit)
    return format_number(value, spec or "number", currency_unit, decimals)


def _operand_fmt(value, currency_unit, decimals=1, spec=None):
    return _fmt(value, spec or ("usd" if abs(value) >= 1000 else "number"), currency_unit, decimals)


_COMPACT_NUM_RE = re.compile(r"-?[\d,]*\.?\d+")
_COMPACT_SCALE = {"T": 10 ** 12, "B": 1_000_000_000, "M": 1_000_000, "K": 1_000}


def _parse_compact_usd(rendered):
    """Reverse of ``_operand_fmt``'s usd branch - "$1.95B" -> 1_950_000_000.0
    - used only to confirm an arithmetic footnote's *displayed* numbers
    actually foot, never to change what's shown. ``None`` if it isn't a
    compact usd string (a percent, a plain count - nothing to re-derive).
    """
    match = _COMPACT_NUM_RE.search(rendered)
    if not match:
        return None
    scale = _COMPACT_SCALE.get(rendered.rstrip(")")[-1], 1)
    return float(match.group(0).replace(",", "")) * scale * (-1 if rendered.startswith("(") else 1)


def _ties_out(op, operand_strs, result_str):
    """Does the expression foot using the numbers exactly as displayed?

    A footnote showing "$1.9B - $498.0M - ... = $565.0M" only proves the
    math if $1.9B really is $1.9 billion to the precision shown - but
    $1.9B is the 1-decimal *compaction* of $1,950,000,000, and
    1.9B - 498M - 455M - 432M = $515M, not $565M. The underlying
    recomputation (analystos.l2.analyze) is still correct; the *display*
    silently dropped the precision that made it correct. Found live,
    2026-09-11. Returns True (nothing to check) for a non-usd expression.
    """
    parsed_ops = [_parse_compact_usd(s) for s in operand_strs]
    parsed_result = _parse_compact_usd(result_str)
    if any(p is None for p in parsed_ops) or parsed_result is None:
        return True
    if op in ("difference", "remainder") and len(parsed_ops) >= 2:
        recomputed = parsed_ops[0] - sum(parsed_ops[1:])
    elif op == "sum" and parsed_ops:
        recomputed = sum(parsed_ops)
    else:
        return True
    tolerance = max(abs(parsed_result) * 0.0005, 1.0)
    return abs(recomputed - parsed_result) <= tolerance


def _arithmetic(segment, currency_unit):
    """The visible math for a computed segment - "$142.0M - $88.0M - $34.0M
    = $20.0M" - built from the canonical operand values Slice 35 carries.
    Returns "" if the shape isn't one we can spell out.

    Each number has the decimals the report prints it with. For
    "difference"/"sum" in usd they are escalated (2, then 3) until the displayed numbers actually foot (see
    ``_ties_out``) - never left showing an expression that looks wrong
    even though the real recomputation behind it is right.
    """
    op = segment.get("operation")
    ops = segment.get("operands") or []
    fmt = shown_format(segment) or "number"
    result_val = segment.get("value", 0)
    total = segment.get("total")
    specs = segment.get("operand_formats") or [None] * len(ops)

    escalate = op in ("difference", "remainder", "sum") and (fmt == "usd" or fmt.startswith("money ")) and len(ops) >= 1
    # First each number exactly as the report prints it; more decimals only if that does not add up.
    for decimals in ((None, 2, 3) if escalate else (None,)):
        o = [_operand_fmt(v, currency_unit, decimals, spec) for v, spec in zip(ops, specs)]
        result = _fmt(result_val, fmt, currency_unit, 1 if fmt in ("percent", "number") else decimals)
        if not escalate or _ties_out(op, o, result):
            expr = _build_expr(op, o, result, segment, currency_unit, decimals, total)
            if expr:
                return expr
            break
    return ""


def _build_expr(op, o, result, segment, currency_unit, decimals, total):
    if op in ("difference", "remainder") and len(o) >= 2:
        return f"{o[0]} − {' − '.join(o[1:])} = {result}"
    if op == "sum" and o:
        return f"{' + '.join(o)} = {result}"
    if op == "average" and o:
        return f"mean of {', '.join(o)} = {result}"
    if op == "growth_percent" and len(o) == 2:
        start, end = o if growth_ends(segment)[0] == segment["operands"][0] else reversed(o)
        return f"({end} − {start}) / {start} = {result}"
    if op == "ratio" and len(o) == 2:
        return f"{o[0]} / {o[1]} = {result}"
    if op == "percent_of_total" and len(o) == 1 and total is not None:
        return f"{o[0]} / {_operand_fmt(total, currency_unit, decimals, segment.get('total_format'))} = {result}"
    return ""


def note_text(segment, currency_unit):
    """What stands behind one figure, shared by the HTML and the PDF: the source's own words,
    or the arithmetic with the words its inputs came from. The source document is named once,
    with its hash, at the head of the notes rather than on every line."""
    citation = segment.get("citation")
    # A quote may run over a line break in the source; the note is one line of prose.
    quotes = [" ".join(str(c).split()) for c in (citation if isinstance(citation, list) else [citation]) if c]
    quoted = "; ".join(f"“{q}”" for q in quotes)
    if segment.get("type") == "computed":
        expr = _arithmetic(segment, currency_unit)
        text = f"Calculated: {expr}." if expr else "Calculated."
        text += f" Inputs: {quoted}." if quoted else ""
    else:
        text = f"Quoted: {quoted}." if quoted else "Stated in the source document."
    text += " " + IMAGE_FOOTNOTE if segment.get("source") == "image" else ""
    return f"{text} {unclear_note(segment)}".rstrip()


BASIS_NOTE = ("Every figure is quoted from the source document or calculated from it and recomputed. "
              "The notes at the end give the source of each one.")


NOT_MEANINGFUL = "Percent change not meaningful"  # from a loss, the sign would be wrong


def delta_text(segment, currency_unit):
    """A tile's second line, saying what the figure is rather than leaving a bare percent."""
    shown = display_value(segment, currency_unit)
    if segment.get("operation") == "growth_percent" and len(segment.get("operands") or []) == 2 and growth_ends(segment)[0] <= 0:
        return NOT_MEANINGFUL
    if segment.get("operation") == "growth_percent":
        value = segment.get("value") or 0
        word = "difference" if segment.get("between_items") else "change"
        return f"{'+' if value > 0 else ''}{shown} {word}"
    if segment.get("operation") == "percent_of_total":
        return f"{shown} of total"
    return shown


def _kpi_strip_html(kpis, segments, currency_unit):
    if not kpis:
        return ""
    cells = []
    for k in kpis:
        vi = k.get("value_fact", -1)
        if not isinstance(vi, int) or not (0 <= vi < len(segments)):
            continue  # defence in depth; write_narrative already filtered
        seg = segments[vi]
        if seg.get("value") is None:
            continue
        delta = ""
        di = k.get("delta_fact", -1)
        if di is not None and di >= 0 and di < len(segments):
            dseg = segments[di]
            # Only "growth_percent" has a sign this codebase actually
            # defines (operands are [from, to], so positive is a real
            # increase) - a "difference"'s sign only reflects which
            # operand the model listed first, so it is never colored as
            # a rise or a fall (found live 2026-09-11: a $2.8M net-income
            # *decline*, computed as a "difference", rendered green/"pos"
            # because the raw subtraction happened to come out positive).
            if dseg.get("operation") == "growth_percent" and delta_text(dseg, currency_unit) != NOT_MEANINGFUL:
                cls = "pos" if (dseg.get("value") or 0) >= 0 else "neg"
            else:
                cls = "neutral"
            delta = (f'<div class="delta {cls}">{html.escape(delta_text(dseg, currency_unit))}</div>')
        basis = basis_text(seg, segments[di]) if delta else basis_text(seg)
        basis_html = f'<div class="basis">{html.escape(basis)}</div>' if basis else ""
        cells.append(
            f'<div class="kpi"><div class="label">{html.escape(k.get("label") or "")}</div>'
            f'<div class="value">{html.escape(display_value(seg, currency_unit))}</div>'
            f"{delta}{basis_html}</div>"
        )
    return f'<div class="kpi-strip">{"".join(cells)}</div><p class="basis-note">{BASIS_NOTE}</p>'


def _as_text(value):
    """``executive_insight`` / ``outlook_interpretation`` arrive from
    ``write_narrative`` as a plain string (or None); tolerate a
    ``{"text": ...}`` dict too, in case a caller passes the raw shape."""
    if isinstance(value, dict):
        value = value.get("text")
    return (value or "").strip()


def _timeline_html(segment):
    rows = []
    if segment.get("date") and segment.get("what"):
        rows.append((segment["date"], segment["what"]))
    for m in segment.get("milestones") or []:
        rows.append((m["date"], m["detail"]))
    if len(rows) < 2:
        return ""
    items = "".join(
        f'<div class="tl-item"><span class="tl-date">{html.escape(d)}</span>{html.escape(t)}</div>'
        for d, t in rows
    )
    return f'<div class="timeline">{items}</div>'


_PERIOD_LABEL_RE = re.compile(
    r"^(Q[1-4]\s*'?\s*FY\s*'?\s*\d{2,4}"                          # "Q3 FY2026", "Q3 FY'26"
    r"|Q[1-4]\s*'?\s*\d{2,4}"                                     # "Q3 2026", "Q3 '26"
    r"|FY\s*'?\s*\d{2,4}"                                          # "FY2026", "FY '26"
    r"|(?:H[12]|1H|2H)\s*'?\s*\d{2,4}"                             # "H1 2026", "1H26"
    r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
    r"[a-z]*\.?\s*'?\s*\d{2,4}"                                    # "March 2026", "Mar '26"
    r"|\d{4})\s*$",                                                # a bare year, "2026"
    re.IGNORECASE,
)


def _is_bridge_shape(values):
    """True if ``values`` has a genuine start -> components -> end shape -
    the exact tie-out property the waterfall renderer's own post-hoc
    check (below, kept as a separate safety layer) already requires:
    the first point plus the signed middle points equals the last."""
    if len(values) < 3:
        return False
    return abs(values[0] + sum(values[1:-1]) - values[-1]) <= 0.01 * max(abs(values[-1]), 1.0)


def _is_time_series_shape(labels):
    """True if there are three or more points and *every* label reads as
    a period (a quarter, fiscal year, half, month, or bare calendar
    year) - the same "three or more periods" bar the writer's own prompt
    guidance already names for a trend chart. A mixed set of labels -
    some periods, some not - is a categorical comparison, not a trend,
    so this requires all of them to match, not a majority.
    """
    if len(labels) < 3:
        return False
    return all(_PERIOD_LABEL_RE.match(label.strip()) for label in labels)


def _detect_chart_type(labels, values):
    """Code, not the model, decides the chart type from the verified
    data's own shape - see specs/slice-47/spec.md. A start -> components
    -> end bridge is a waterfall; three or more period-labelled points
    are a line (a trend over time); anything else - a discrete,
    non-chronological comparison (segments, categories, two arbitrary
    figures side by side) - renders as a bar chart, the safe default
    shape for "these are different things, compared." Donut (parts of a
    stated whole) is not auto-detected in this slice - deliberately out
    of scope, not a silent regression; see the spec's "Not in this
    slice." A chart spec's own ``type`` field is no longer consulted for
    rendering at all once this runs.
    """
    if _is_bridge_shape(values):
        return "waterfall"
    if _is_time_series_shape(labels):
        return "line"
    return "bar"


def _resolve_chart(chart, segments):
    """Turn a chart spec's ``fact_index`` list into real ``(label, value)``
    pairs, or ``None`` if what's left isn't a real chart.

    A ``fact_index`` is only trustworthy if it's in range and points at a
    quantitative fact - a ``quote`` with a real ``value`` or a ``computed``
    segment, never ``prose`` (nothing to plot) or a qualitative quote
    (no number at all). Every point that fails this is dropped, not
    rendered as a zero or a guess. A chart left with fewer than two
    points is dropped entirely - a one-bar "comparison" isn't one, and
    rendering it would suggest a shape the data doesn't actually have.
    """
    labels, values = [], []
    if len({(s.get("format"), unit_key(s)) for _, s in chart_points(chart, segments) if s.get("shown_as")}) > 1:
        return None  # dollars and percentages, or euros and dollars, on one axis
    for label, segment in chart_points(chart, segments):
        labels.append(label)
        value = segment["value"]
        if segment["type"] == "computed" and shown_format(segment) in ("percent", "number"):
            value = float(round_half_up(value, worked_decimals(value)).replace(",", ""))  # as the prose prints it
        values.append(value)
    if len(values) < 2:
        return None
    return labels, values


def chart_points(chart, segments):
    """``(label, segment)`` for each plottable point of a chart spec - the
    single definition of "plottable" shared by the drawn chart and its
    basis note, so the note can never describe a point that is not drawn.
    """
    for point in chart.get("series", []):
        index = point.get("fact_index")
        if index is None or index < 0 or index >= len(segments):
            continue
        segment = segments[index]
        if segment["type"] == "prose" or "value" not in segment:
            continue
        yield (point.get("label") or display_value(segment)), segment


def chart_format(chart, segments):
    """The format for a chart's printed values, with the points' unit when they share one."""
    points = [segment for _label, segment in chart_points(chart, segments)]
    specs = {segment.get("shown_as") for segment in points}
    if len(specs) == 1 and None not in specs:
        return specs.pop()  # what the document prints, whatever the model called the axis
    if points and unit_key(points[0]) and len({unit_key(p) for p in points}) == 1:
        return max(map(shown_format, points), key=len)  # "years" fits one year and two
    return chart.get("format", "number")


def chart_basis_note(chart, segments):
    """"Basis: Adj. NI: non-GAAP; FY27 guide: guidance" - only points that
    have a basis; "" when none do."""
    parts = []
    for label, segment in chart_points(chart, segments):
        text = basis_text(segment)
        if text:
            parts.append(f"{label}: {text}")
    return "Basis: " + "; ".join(parts) if parts else ""


def _chart_html(chart, segments, currency_unit, number=1):
    resolved = _resolve_chart(chart, segments)
    if resolved is None:
        return ""
    labels, values = resolved
    # The model's own chart.get("type") is no longer consulted for
    # rendering at all - code decides from the verified data's shape.
    # See specs/slice-47/spec.md.
    chart_type = _detect_chart_type(labels, values)
    renderer = _CHART_RENDERERS.get(chart_type)
    if renderer is None:
        return ""
    if chart_type == "waterfall":
        # Kept as a separate, independent safety layer on top of
        # _detect_chart_type's own bridge check above - not a
        # replacement for it. Defence in depth: only draw a bridge that
        # actually bridges, even if a future change to the detector
        # above ever got this wrong.
        if len(values) < 3 or abs(
            values[0] + sum(values[1:-1]) - values[-1]
        ) > 0.01 * max(abs(values[-1]), 1.0):
            return ""
    svg = renderer(chart.get("title", ""), labels, values, chart_format(chart, segments), currency_unit,
                   light=chart_light(chart, segments))
    note = chart_note(chart, segments, chart_type, values)
    note_html = f'<p class="note">{html.escape(note)}</p>' if note else ""
    return (f'<figure class="chart-card"><figcaption>Exhibit {number}. {html.escape(chart.get("title", ""))}</figcaption>'
            f"{svg}{note_html}</figure>")


def chart_light(chart, segments):
    """Which plotted points carry a basis a reader must notice, so they are drawn lighter."""
    return [bool(basis_text(segment)) for _, segment in chart_points(chart, segments)]


def chart_note(chart, segments, chart_type, values):
    """The line under a chart: each point's basis, and a scale that does not start at zero."""
    parts = [chart_basis_note(chart, segments)]
    light = chart_light(chart, segments)
    if any((light[0], light[-1]) if chart_type == "waterfall" and light else light):  # a bridge's steps keep their colours
        parts.append("Shown lighter.")
    if chart_type == "line" and not line_range(values)[2]:
        parts.append("Scale does not start at zero.")
    return " ".join(part if part.endswith(".") else part + "." for part in parts if part)


def _table_html(header, rows, right=()):
    """A data table; every cell arrives already escaped."""
    def row(cells, tag):
        return "<tr>" + "".join(f'<{tag}{" class=r" if c in right else ""}>{t}</{tag}>' for c, t in enumerate(cells)) + "</tr>"
    return (f'<div class="table-scroll"><table class="data"><thead>{row([html.escape(h) for h in header], "th")}</thead>'
            f'<tbody>{"".join(row(r, "td") for r in rows)}</tbody></table></div>')


def render_rich_report(report, segments, source_hash, currency_unit="actual", issued=None):
    """Render ``report`` as a standalone HTML page in the v4 structure: a
    masthead, a KPI strip (each metric tagged direct-quote or computed), an
    executive summary with one boxed cross-section insight, section-by-
    section body with charts, disclosure-gap callouts, and a visually
    distinct outlook block with its interpretation set apart. Every figure
    still traces to a verified segment. ``issued`` is the date line, when the
    caller has one. Returns a full ``<!doctype html>``.
    """
    fn_num, footnotes = {}, []
    segments = prepared(segments)

    def paras(items):
        return _paragraphs_html(items, segments, source_hash, currency_unit, fn_num, footnotes)

    def inline(text):
        return _para_html(_substitute(text, segments, source_hash, currency_unit, fn_num, footnotes), footnotes)

    def note(index):
        """A link to a figure's note, written now if the text has not cited it yet."""
        if index not in fn_num:
            fn_num[index] = len(footnotes) + 1
            footnotes.append(note_text(segments[index], currency_unit))
        return f'<a href="#fn{fn_num[index]}">{fn_num[index]}</a>'

    def figures_table(indexes):
        return _table_html(["Figure", "Value", "Basis", "Note"], [
            [*(html.escape(t) for t in figure_row(segments[i], currency_unit)), note(i)] for i in indexes], right=(1, 3))

    kpi_html = _kpi_strip_html(report.get("kpis"), segments, currency_unit)

    exec_body = paras(report.get("executive_summary", []))
    insight = _as_text(report.get("executive_insight"))
    if insight:
        exec_body += (
            '<div class="analysis-block"><span class="tag">Analysis</span>'
            f"<p>{inline(insight)}</p></div>"
        )

    changes_html = ""
    moved = changes(segments, currency_unit)
    if moved:
        changes_html = "<section><h2>What changed</h2>" + _table_html(["Measure", "From", "To", "Change", "Note"], [
            [*(html.escape(t) for t in row), note(i)] for i, *row in moved], right=(1, 2, 3, 4)) + "</section>"

    sections_html = []
    exhibits = 0
    shown_events = set()
    for section in report.get("sections", []):
        body = paras(section.get("paragraphs", []))
        extra = ""
        if section.get("chart"):
            figure = _chart_html({**section["chart"], "title": section["chart"].get("title") or section["heading"]}, segments,
                                 currency_unit, exhibits + 1)
            exhibits += bool(figure)
            extra += figure
        cited = cited_figures(section, segments)
        if not extra and len(cited) >= 2:
            exhibits += 1
            extra = f'<p class="table-title">Exhibit {exhibits}. Figures behind this section</p>' + figures_table(cited)
        referenced = {
            int(m)
            for p in section.get("paragraphs", [])
            for m in _PLACEHOLDER_RE.findall(p.get("text", ""))
        }
        for i in sorted(referenced):
            if 0 <= i < len(segments) and segments[i].get("type") == "event":
                drawn = _timeline_html(segments[i])
                extra += drawn
                if drawn and not (segments[i].get("status") or segments[i].get("next_step")):
                    shown_events.add(i)
        if section.get("takeaway"):
            extra += f'<div class="implication"><b>Implication:</b> {inline(section["takeaway"])}</div>'
        sections_html.append(
            f'<section><h2>{html.escape(section["heading"])}</h2>{body}{extra}</section>'
        )

    dated = timeline([s for i, s in enumerate(segments) if i not in shown_events])
    timeline_html = ("<section><h2>Timeline</h2>" + _table_html(
        ["Date", "Event, in the source's words"], [[html.escape(d), html.escape(t)] for d, t in dated]) + "</section>") if dated else ""

    outlook_html = ""
    outlook_paragraphs = report.get("outlook")
    interp = _as_text(report.get("outlook_interpretation"))
    if outlook_paragraphs or interp:
        body = paras(outlook_paragraphs or [])
        if interp:
            body += (
                '<p class="interp"><b>Interpretation.</b> '
                f'{inline(interp)}</p>'
            )
        outlook_html = (
            f'<div class="outlook"><h2>{OUTLOOK_HEADING}</h2>'
            f"{body}</div>"
        )

    watch = report.get("what_to_watch") or []
    watch_html = (f"<section><h2>{WATCH_HEADING}</h2>" + _table_html(
        ["Sign", "What it would show"], [[inline(w["item"]), inline(w["why"])] for w in watch]) + "</section>") if watch else ""
    questions = report.get("questions") or []
    questions_html = (f'<section><h2>{QUESTIONS_HEADING}</h2><ul class="gaps">' + "".join(
        f'<li>{inline(q["text"])}</li>' for q in questions) + "</ul></section>") if questions else ""

    gaps = report.get("disclosure_gaps") or []
    gaps_html = ""
    if gaps:
        gaps_html = f'<section><h2>{GAPS_HEADING}</h2><ul class="gaps">' + "".join(
            f'<li>{inline(g["text"])}</li>'
            for g in gaps
        ) + "</ul></section>"

    method_html = "<section><h2>How this was prepared</h2>" + "".join(f"<p>{html.escape(t)}</p>" for t in method(segments)) + "</section>"
    figures = all_figures(segments)
    figures_html = f"<section><h2>Every verified figure</h2>{figures_table(figures)}</section>" if figures else ""
    body_html = (f'\n<section class="exec-summary"><h2>Executive summary</h2>{exec_body}</section>\n' + changes_html
                 + "\n".join(sections_html) + timeline_html + outlook_html + watch_html + questions_html + gaps_html
                 + method_html + figures_html)
    notes_html = "\n".join(
        f'<p id="fn{i + 1}"><span class="n">{i + 1}.</span>{html.escape(note)}'
        + (f' <a href="#ref{i + 1}">&#8617;</a>' if f'id="ref{i + 1}"' in body_html else "") + "</p>"
        for i, note in enumerate(footnotes)
    )

    seen_refs = set()

    def one_id(match):  # a figure cited twice: the note links back to its first use
        first = match.group(1) not in seen_refs
        seen_refs.add(match.group(1))
        return match.group(0) if first else ""
    body_html = re.sub(r' id="ref(\d+)"', one_id, body_html)

    esc_title = html.escape(report.get("title", ""))
    return (
        "<!doctype html>\n"
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{esc_title}</title>\n"
        '<link rel="preconnect" href="https://fonts.googleapis.com">\n'
        '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Serif:'
        "ital,wght@0,400;0,600;1,400&family=IBM+Plex+Mono:wght@400;500;600&family=IBM+Plex+Sans:"
        'wght@400;500;600;700&display=swap">\n'
        f"<style>{_STYLE}</style>\n</head>\n<body>\n"
        # Native browser print, not a generated file - the browser already
        # renders this page pixel-for-pixel (real fonts, real inline SVG
        # charts), so "print to PDF" reproduces it exactly with no second
        # renderer to keep in sync. class="no-print" (via the .pdf-btn rule
        # in @media print) removes the button itself from the output.
        '<button class="pdf-btn" onclick="window.print()" aria-label="Download this report as a PDF">'
        "Download PDF</button>\n"
        '<div class="wrap">\n'
        '<header class="masthead"><div>'
        f"<h1>{esc_title}</h1>"
        '<div class="sub">Prepared by AnalystOS</div></div>'
        f'<div class="meta">{html.escape(issued) + "<br>" if issued else ""}Source: uploaded document</div></header>\n'
        + kpi_html
        + body_html
        + '\n<footer class="footnotes"><p class="heading">Sources and calculations</p>\n'
        + f"<p>Source document SHA-256: <code>{html.escape(source_hash)}</code></p>\n"
        + notes_html
        + "\n</footer>\n</div>\n</body>\n</html>\n"
    )
