"""What a report can show beyond its prose, taken from the verified facts alone (Slice 157).

The PDF and the web page both print these: each change with the two values it runs between,
the facts a section cites, dated events, and every verified figure whether or not the text
uses it. No model writes any of it and nothing here states a number of its own: each value
is a verified segment's, shown by the same formatter as the prose.
"""

import re

from analystos.l4.basis import basis_text
from analystos.l4.export import display_value, format_shown
from analystos.l4.two_items import two_items
from analystos.l4.units import operand_units

_PLACEHOLDER_RE = re.compile(r"\{\{(\d+)\}\}")


def is_figure(segment):
    return segment.get("type") in ("quote", "computed") and segment.get("value") is not None


_CALENDAR_RE = re.compile(
    r"\b(?:[1-4]Q|[12]H|Q[1-4]|H[12]|FY)\s*'?\s*(?:FY\s*'?\s*)?(?:\d{4}|\d{2})?\b|\b(?:19|20)\d{2}\b|\b\d{1,2}(?:st|nd|rd|th)\b"
    r"|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b", re.IGNORECASE)
_NUMBER_RE = re.compile(r"[$\u20ac\u00a3\u00a5\u20b9]?\s?\d[\d,]*(?:\.\d+)?\s?%?")


def _numbers(text):
    return {re.sub(r"[\s,]", "", n) for n in _NUMBER_RE.findall(_CALENDAR_RE.sub(" ", str(text or "")))}


def unsourced_number(text, segments):
    """True when ``text`` (a label or heading, which no gate reads) states a number that is
    neither a date nor in the words or the value of one of ``segments``."""
    stated = _numbers(text)
    if not stated:
        return False
    known = set()
    for s in segments:
        citation = s.get("citation")
        for words in citation if isinstance(citation, list) else [citation]:
            known |= _numbers(words)
        if is_figure(s):
            known |= _numbers(display_value(s, "actual"))
    return not stated <= known


def _short(words, most=70):
    words = " ".join(str(words or "").split())
    return words if len(words) <= most else (words[:most].rsplit(" ", 1)[0] or words[:most]) + "…"


_OPERATION_NAMES = {"growth_percent": "Change", "difference": "Difference", "remainder": "Remainder", "sum": "Sum",
                    "average": "Average", "ratio": "Ratio", "percent_of_total": "Share of total"}


def label_of(segment):
    """The fact's own label, unless it has none or states a number the fact does not support;
    then the words it was quoted from, or the calculation and its first inputs."""
    label = " ".join(str(segment.get("label") or "").split())
    if label and not unsourced_number(label, [segment]):
        return label
    citation = segment.get("citation")
    if segment.get("type") == "computed":
        inputs = [_short(c, 40) for c in (citation if isinstance(citation, list) else [citation]) if c]
        name = _OPERATION_NAMES.get(segment.get("operation"), "Calculated figure")
        return name + (f": {'; '.join(inputs[:2])}" + (" and others" if len(inputs) > 2 else "") if inputs else "")
    return _short((citation[0] if isinstance(citation, list) and citation else citation) or "Figure")


_AMOUNT_RE = re.compile(r"(?P<usd>\$\s*)?\(?\s*[-−–]?\s*(?P<usd2>\$\s*)?(?P<n>\d[\d,]*(?:\.\d+)?)\)?\s*"
                        r"(?:(?P<pct>%|percent\b)|(?P<scale>thousand|million|billion|trillion|bn|mm|[kmb])\b)?", re.IGNORECASE)
_SCALES = {"thousand": 1e3, "k": 1e3, "million": 1e6, "mm": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9, "trillion": 1e12}
_SAME_UNIT = ("growth_percent", "percent_of_total", "difference", "remainder", "sum", "average")


def _unit(segments, citation, value):
    """The unit one input was stated in: the sign on the number itself (its words may hold
    several), else the format of the figure it was also quoted as, else ``None``."""
    size = abs(value)
    found = {}
    for m in _AMOUNT_RE.finditer(str(citation or "")):
        number = float(m["n"].replace(",", ""))
        own = number * _SCALES.get((m["scale"] or "").lower(), 1)
        unit = "usd" if m["usd"] or m["usd2"] else "percent" if m["pct"] else None
        if abs(own - size) <= 1e-6 * max(size, 1):
            found.setdefault("exact", unit)
        elif unit != "percent" and any(abs(number * k - size) <= 1e-6 * max(size, 1) for k in (1e3, 1e6, 1e9)):
            found.setdefault("scaled", unit)
    unit = found["exact"] if "exact" in found else found.get("scaled")
    if unit:
        return unit
    for same_words in (True, False):
        for s in segments:
            if s.get("type") == "quote" and s.get("value") == value and s.get("format") in ("usd", "percent", "number") \
                    and (not same_words or s.get("citation") == citation):
                return s["format"]
    return None


def prepared(segments):
    """Copies of the segments ready to print, each calculated one knowing the unit of its inputs.
    A unit is read from the source, never guessed from size: that printed 1,200 employees as
    dollars. Inputs that must share a unit take it from one another; with none, a plain number."""
    out = []
    for s in segments:
        s = {**s, "format": "number"} if s.get("format") == "text" else dict(s)
        operands, cited = s.get("operands") or [], s.get("citation")
        if operands and len(s.get("inputs_shown_as") or []) >= len(operands):
            units = s["inputs_shown_as"]
            s["operand_formats"], s["total_format"] = units[:len(operands)], units[-1]
            if s.get("operation") == "growth_percent" and two_items(segments, s):
                s["between_items"] = True
        elif operands:
            cited = cited if isinstance(cited, list) else [cited]
            values = [*operands, *([s["total"]] if s.get("total") is not None else [])]
            units = [_unit(segments, cited[i] if i < len(cited) else "", v) for i, v in enumerate(values)]
            operation = s.get("operation")
            if operation in _SAME_UNIT:
                shared = next((u for u in units if u), None)
                if shared is None and operation not in ("growth_percent", "percent_of_total"):
                    shared = s.get("format")
                units = [u or shared for u in units]
            units = [u or "number" for u in units]
            measured = operand_units(s)
            units = [f"number {m}" if u == "number" and m else u for u, m in zip(units, measured)]
            s["operand_formats"], s["total_format"] = units[:len(operands)], units[-1]
            if operation == "growth_percent" and two_items(segments, s):
                s["between_items"] = True
        out.append(s)
    return out


def growth_ends(segment):
    """``(from, to)`` of a growth fact. The verifier accepts its two operands in either order
    (the change is what was checked), so the order is settled by which one gives the value."""
    first, second = segment["operands"]
    value = segment["value"]

    def miss(a, b):
        return abs((b - a) / a * 100 - value) if a else float("inf")
    return (first, second) if miss(first, second) <= miss(second, first) else (second, first)


def changes(segments, currency_unit="actual"):
    """Over ``prepared`` segments: ``[(index, label, from, to, change)]`` for every verified growth fact. A "difference"
    is left out: its sign says which number was listed first, not which came later."""
    out = []
    for i, segment in enumerate(segments):
        if segment.get("between_items"):
            continue  # two sites or two products: nothing moved "from" one "to" the other
        if segment.get("operation") != "growth_percent" or len(segment.get("operands") or []) != 2 or not is_figure(segment):
            continue
        ends = growth_ends(segment)
        if ends[0] <= 0:
            continue  # a percent change from a loss has the wrong sign
        spec = segment["operand_formats"][0]
        start, end = (format_shown(v, spec, currency_unit) for v in ends)
        shown = display_value(segment, currency_unit)
        tag = basis_text(segment)
        out.append((i, label_of(segment) + (f" ({tag})" if tag else ""), start, end, ("+" if segment["value"] > 0 else "") + shown))
    return out


def cited_figures(section, segments):
    """Indexes of the numeric facts behind a section: those its paragraphs cite, in order, then
    those of its chart, which a table shows when the chart cannot be drawn."""
    found = [int(n) for p in section.get("paragraphs", []) for n in _PLACEHOLDER_RE.findall(p.get("text", ""))]
    found += [p.get("fact_index") for p in (section.get("chart") or {}).get("series", []) if isinstance(p.get("fact_index"), int)]
    return [i for i in dict.fromkeys(found) if 0 <= i < len(segments) and is_figure(segments[i])]


def figure_row(segment, currency_unit="actual"):
    """``(label, value, basis)`` as a table prints them."""
    basis = "Calculated" if segment.get("type") == "computed" else "Quoted"
    extra = basis_text(segment)
    return label_of(segment), display_value(segment, currency_unit), basis + (f", {extra}" if extra else "")


def all_figures(segments):
    """Every numeric fact's index: what was reported first, then guidance and projections."""
    numeric = [i for i, s in enumerate(segments) if is_figure(s)]
    return ([i for i in numeric if segments[i].get("horizon", "reported") == "reported"]
            + [i for i in numeric if segments[i].get("horizon", "reported") != "reported"])


def timeline(segments):
    """``[(date, what happened)]`` over every verified event, in the source's own words."""
    rows = []
    for segment in segments:
        if segment.get("type") != "event":
            continue
        horizon = segment.get("horizon", "reported")
        tag = "" if horizon == "reported" else f" ({horizon})"
        if segment.get("date") or segment.get("status"):
            rows.append((segment.get("date") or "Not dated", segment["what"] + (f": {segment['status']}" if segment.get("status") else "") + tag))
        rows += [(m["date"], m["detail"]) for m in segment.get("milestones") or []]
        if segment.get("next_step"):
            rows.append(("Next", f"{segment['what']}: {segment['next_step']}{tag}"))
    return list(dict.fromkeys(rows))


_METHOD = ("Figures were extracted from the source document and checked by code: a quoted figure must appear in the "
          "document, and a calculated one is recomputed from quoted figures. A figure that failed either check was left out.",
          "The wording is written by software from those figures. The analysis, implications, outlook, points to watch and "
          "questions are interpretation, and they are not investment, legal or accounting advice.",
          "The source document itself was not audited, and nothing outside it was consulted.")
_IMAGE_METHOD = ("Figures marked as read from an image were transcribed from a picture or scan in the document. "
                 "Check them against the original.")


def method(segments):
    """How the report was prepared, one paragraph each."""
    return [*_METHOD, *([_IMAGE_METHOD] if any(s.get("source") == "image" for s in segments) else [])]
