"""L4 - does a calculated fact compare two things, or one thing at two times? (Slice 158)

"Declined 10%" and "from 200 to 180" are right for one company over two quarters and wrong for
two products. The backup report's sentences and the reports' table of changes both ask here.
"""

import re

from analystos.l4.units import unit_key

_PERIOD_TOKEN_RE = re.compile(
    # The combined "Q3 FY2026" form MUST come before the bare quarter and
    # bare FY alternatives - found live 2026-09-12: a real document
    # labelled quarters "Q2 FY2027" (quarter + "FY" + year, a common
    # real-world fiscal-quarter convention this hadn't accounted for).
    # With the bare alternatives tried first, this token search only
    # ever matched the trailing "FY2027" part, silently losing the
    # quarter number - which broke metric grouping (every quarter of
    # "Revenue" looked like a different, undeduplicated metric),
    # chronological ordering (_period_sort_key had no quarter to sort
    # by), and time-series/trend detection (no group of 3+ ever formed)
    # all at once.
    r"(Q[1-4]\s*'?\s*FY\s*'?\s*\d{2,4}"
    r"|Q[1-4]\s*'?\s*\d{2,4}"
    r"|FY\s*'?\s*\d{2,4}"
    r"|(?:H[12]|1H|2H)\s*'?\s*\d{2,4}"
    r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s*'?\s*\d{2,4}"
    r"|\b\d{4}\b)",
    re.IGNORECASE,
)


def period_token(*texts):
    for text in texts:
        if not text:
            continue
        m = _PERIOD_TOKEN_RE.search(text)
        if m:
            return m.group(1).strip()
    return None


def _same_number(a, b):
    return abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b))


def _operand_quotes(segments, computed):
    """The quote segments a two-operand computed fact was worked out from, in operand order:
    same value, and one citation holding the other. ``None`` unless each is found exactly."""
    found = []
    for citation, value in zip(computed.get("citation") or [], computed.get("operands") or []):
        same = [
            i for i, s in enumerate(segments)
            if s.get("type") == "quote" and s.get("value") is not None and _same_number(s["value"], value)
            and (citation == s["citation"] or citation in s["citation"] or s["citation"] in citation)
        ]
        exact = [i for i in same if segments[i]["citation"] == citation]
        same = exact or same
        if len(same) != 1:
            return None
        found.append(same[0])
    return found if len(found) == 2 and found[0] != found[1] else None


_OVER_TIME_RE = re.compile(
    r"\b(?:prior|previous\w*|last|earlier|former|current|now|today|new|old|original|initial|opening|closing|starting|ending|"
    r"before|after|baseline|years?|quarters?|months?|weeks?|days?|half|h[12]|fy\w*|period|comparative|comparable|ago|"
    r"jan(?:uary)?|feb(?:ruary)?|march|april|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"to[- ]date|ytd|ltm|ttm|target|goal|budget\w*|forecast|actual|plan(?:ned)?|"
    r"start|end|begin\w*|finish|pre|post|then|since|from|until|phase|stage|wave|round|launch|first|second|third|fourth|final|"
    r"issue|listing|acquisition|disposal|(?:mon|tues|wednes|thurs|fri|satur|sun)day|purchase|sale|ipo|exit|entry|series|pilot|roll-?out|bid|contract|season|spring|summer|autumn|fall|winter|morning|evening|night|"
    r"peak|trough|high|low|base|revised|restated|adjusted|estimated|expected|projected|gross|net|recent\w*|latest)\b", re.IGNORECASE)
# Period spellings that ``_PERIOD_TOKEN_RE`` does not sort by: 4Q25, 9M25, CY25, 2025A, 3/31/25.
_OTHER_PERIOD_RE = re.compile(
    r"\b[1-4]Q\b|\b(?:[1-4]Q|\d{1,2}M|CY|[HQ][1-4])\s*'?\s*\d{2,4}\b|\b(?:19|20)\d\d[AEFP]\b|\b\d{1,4}[/-]\d{1,2}[/-]\d{1,4}\b|'\d\d\b",
    re.IGNORECASE)
_LABEL_WORD_RE = re.compile(r"[^\W_]+")


def _differ_by_name(first, second):
    """True if two figures' labels differ by what reads as a name on both sides: a letter
    ("Site A"), or a word capitalised after the first ("Pump North flow"), in the label or in
    the quote ("The Heron crosses ..."). The first word of a label always has a capital, so
    there it proves nothing ("Purchase price", "Sale price"), nor does a number ("Phase 1")."""
    labels = [_LABEL_WORD_RE.findall(q["label"]) for q in (first, second)]
    shared = {w.lower() for w in labels[0]} & {w.lower() for w in labels[1]}
    for q, words in zip((first, second), labels):
        only = [w for w in words if w.lower() not in shared]
        inside = {*words[1:], *_LABEL_WORD_RE.findall(str(q.get("citation") or ""))[1:]}
        if any(c.isdigit() for w in only for c in w) or not any(w[0].isupper() and (len(w) == 1 or w in inside) for w in only):
            return False
    return True


def two_items(segments, computed):
    """The operand quotes of a two-operand fact, in operand order, when it compares two things
    (two sites, two products) and not one thing over time. That needs positive evidence: labels
    that differ by a name, no period and no word of time on either. In any doubt ``None``, and
    the change is reported as a change: a wrong guess here takes a real one out of a report."""
    pair = _operand_quotes(segments, computed)
    if pair is None:
        return None
    quotes = [segments[i] for i in pair]

    def dated(q):
        """A period in the label, or in the quote apart from the figure itself ("2000 hours")."""
        token = period_token(q["label"]) or period_token(str(q.get("citation") or ""))
        return bool(token) and not _same_number(float(token) if token.isdigit() else -1.0, q["value"])

    if any(q.get("horizon") != "reported" or q["value"] < 0  # which loss is "less"?
           or not (q.get("label") or "").strip() or _OVER_TIME_RE.search(q["label"])
           or _OTHER_PERIOD_RE.search(f"{q['label']} {q.get('citation') or ''}") or dated(q) for q in quotes):
        return None
    if unit_key(quotes[0]) != unit_key(quotes[1]) or not _differ_by_name(*quotes):
        return None
    return pair
