"""L2 - which sentences say that the source leaves something out, and whether another
sentence says the same (Slice 158). Used when a repair wants to delete a line, and when the
backup report collects the gaps a run already found.

Plain word matching, not understanding. It is built to err one way: ``covered`` says yes only
when the other sentence names every distinctive word of the gap *in its own statement of
absence*, so a missed match keeps a line that could have gone, and never the reverse.
"""

import re

from analystos.l4.two_items import _PERIOD_TOKEN_RE
from analystos.l4.units import shown_unit

_SAID = (r"(?:disclos\w*|stat(?:e|ed|es|ing)|giv(?:e|en|es|ing)|provid\w*|report(?:ed|s|ing)?|list(?:ed|s)?|"
         r"specif\w*|includ\w*|contain\w*|quantif\w*|mention\w*|show(?:n|s)?|suppl\w*|publish\w*|cover\w*|"
         r"br(?:eak|oken)|availab\w*|record\w*|measured)")
_DATUM = r"(?:figures?|data|values?|numbers?|information|details?|breakdown|equivalent|counterpart|mention)"
_ELLIPSIS = r"\bnone\b|\bneither\b|\b(?:but|and)\s+not\s+(?:for|in|on|by)\b"
_ABSENT_RE = re.compile(
    rf"(?:\bnot|n['’]t|\bnever)(?:\s+\w+){{0,3}}?\s+{_SAID}\b"
    rf"|\bno\b[^.;,]{{0,80}}?\b{_SAID}\b"
    rf"|\b(?:no|without\s+(?:a|an|any))\s+(?:[\w-]+\s+){{0,3}}{_DATUM}\b"
    rf"|\b{_SAID}\s+no\b"
    r"|\b(?:missing|absent|omits?|omitted|leaves?\s+out|left\s+out|undisclosed|unstated|unspecified|unreported|unavailable|lacks?|lacking)\b"
    rf"|{_ELLIPSIS}", re.IGNORECASE)
_WEAK_RE = re.compile(r"\b(?:unknown|unclear|not\s+(?:known|clear))\b", re.IGNORECASE)
# The patterns above are loose, which is right for refusing to delete a line. Publishing a
# sentence under "What the source does not disclose" needs more: "No data breach was reported"
# is something the source does say. So the sentence must be about what is written down.
_DOCUMENT = r"\b(?:documents?|sources?|filings?|text|brochures?|the\s+(?:report|label|page|table|statement|release|material))\b"
_NO_THING = r"\bno\b(?![^.;,]*\b(?:was|were|is|are|has|had|have|will)\b)"
_WITHHELD = r"(?:disclosed|stated|specified|quantified|published|mentioned|broken\s+out)"
_A_DATUM = r"(?:figures?|values?|numbers?|data|information|breakdown|equivalent|counterpart|details?)"
_MEASURE = r"(?:count|price|weight|size|length|rate|level|capacity|life|duration|speed|date|total|amount|percentage)"
_REPORTED_RES = [re.compile(p, re.IGNORECASE) for p in (
    rf"\b(?:not|never|n['’]t)\s+(?:\w+\s+){{0,2}}?{_WITHHELD}\b",
    rf"\bno\b[^.;,]{{1,80}}?\b(?:is|are|was|were|has\s+been|have\s+been)\s+(?:\w+\s+)?{_WITHHELD}\b",
    r"\b(?:do|does|did)(?:\s+not|n['’]t)\s+(?:\w+\s+)?(?:disclose|state|specify|quantify|mention)\b",
    rf"\b(?:discloses?|specif(?:y|ies)|states?)\s+no\s+(?:(?!(?:of|in|to|on|for)\b)[\w-]+\s+){{0,2}}?{_MEASURE}(?=\s*(?:[.,;]|$|(?:for|of|on|in|by|or|and|at)\b))",
    # "discloses no weaknesses" is a finding; "discloses no figure" and "states no price for Site B" are gaps
    rf"\b(?:discloses?|specif(?:y|ies)|states?)\s+no\s+(?:[\w-]+\s+){{0,3}}?{_A_DATUM}\b",
    rf"{_DOCUMENT}[^.;]*?\b(?:discloses?|specif(?:y|ies)|states?)\s+no\b[^.;,]*?\bfor\s+(?-i:(?!Q\d|FY|H\d|\d)(?:the\s+)?(?:[A-Z]|(?:first|second|third|other|former|latter|rest)\b))",
    r"\b(?:undisclosed|unstated|unspecified)\b",
    rf"{_DOCUMENT}[^.;]*?\b(?:do|does|did)(?:\s+not|n['’]t)\s+(?:\w+\s+)?(?:give(?!\s+up)|provide|say|break)\b",
    rf"{_DOCUMENT}[^.;]*?\b(?:gives?|provides?)\s+{_NO_THING}",
    # "shows no debt" is a finding, "shows no figure for debt" is a gap
    rf"{_DOCUMENT}[^.;]*?\b(?:contains?|includes?|has|offers?|shows?|lists?)\s+no\s+(?:[\w-]+\s+){{0,3}}?{_A_DATUM}\s+(?:for|on|about|of)\b",
    rf"{_DOCUMENT}[^.;]*?\b(?:omits?|lacks?|leaves?\s+out)\b",
    rf"\bno\s+(?:[\w-]+\s+){{0,2}}?{_A_DATUM}\b[^.;,]*?\b(?:is|are|was|were)\s+(?:given|provided|available|shown|listed|supplied|included)\b",
)]
_CANNOT_COMPARE_RE = re.compile(
    r"\b(?:cannot|can\s+not|can['’]t|neither)\b.*\b(?:compar\w+|rank\w*|calculated|determined|judged|assessed)\b", re.IGNORECASE)
_PART_RE = re.compile(r"\b(?:breakdown|details?|equivalent|counterpart|mention|split|drivers?)\b", re.IGNORECASE)
_CANNOT_RE = re.compile(r"\b(?:cannot|can\s+not|can['’]t|neither)\b", re.IGNORECASE)
_NEGATIVE_RE = re.compile(r"\b(?:not|no|never|none|neither|nor|without|cannot)\b|n['’]t\b", re.IGNORECASE)
_ASIDE_RE = re.compile(  # a clause about the gap, not one more missing thing
    r"\s*(?:(?:and\s+)?(?:which|that|this|it|so|therefore)|so|while|whereas|but|because|although|though|since|leaving|making|limiting)\b", re.IGNORECASE)
_CONTRAST_RE = re.compile(r"\b(?:unlike|as\s+(?:it|there|they)\s+(?:is|are)|compared|than)\b", re.IGNORECASE)
_ELLIPSIS_RE = re.compile(_ELLIPSIS, re.IGNORECASE)
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
_CLAUSE_RE = re.compile(
    r"[,;:()]|\s[-–—]\s|\s+(?=(?:so|because|but|while|whereas|and|which|although|though)\b)", re.IGNORECASE)
_TOKEN_RE = re.compile(r"\{\{\d+\}\}|[A-Za-z0-9]+")
_COMMON = set(
    "a an the of for in on at by to from with without as is are was were be been it its this that these those there "
    "here and or but so because while whereas which although though not no none neither nor never any either both s t "
    "has have had does do did can cannot could would will may might also only however yet still corresponding item "
    "document source report figure value data number information detail breakdown equivalent counterpart mention level "
    "amount missing absent omit omitted undisclosed unstated unspecified unreported unavailable lack lacking unknown "
    "unclear separately anywhere".split())
_SAID_RE = re.compile(rf"{_SAID}$", re.IGNORECASE)


def sentences(text):
    return [s.strip() for s in _SENTENCE_RE.split(text or "") if s.strip()]


def _tokens(text):
    return set(_sequence(text))


def _sequence(text):
    """The distinctive words of ``text`` in order."""
    out = []
    for i, m in enumerate(_TOKEN_RE.finditer(text)):
        word = m.group(0)
        if len(word) == 1 and word.isupper() and i:
            out.append(word)  # "Label A", "Site B": a name, not the article
            continue
        word = word.lower()
        if word in _COMMON or _SAID_RE.match(word):
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        if word not in _COMMON:
            out.append(word)
    return out


def _absent_clauses(sentence, weak=True):
    return [c for c in _CLAUSE_RE.split(sentence) if _ABSENT_RE.search(c) or (weak and _WEAK_RE.search(c))]


def _absences(sentence, weak=True):
    """The distinctive words of each statement of absence in ``sentence``. A clause that only
    points back ("... and none for Site B") needs the whole sentence to say what is missing."""
    return [(_tokens(c), bool(_ELLIPSIS_RE.search(c))) for c in _absent_clauses(sentence, weak)]


def states_gap(sentence, weak=True):
    return bool(_absences(sentence, weak))


def gap_sentences(text):
    """The sentences of ``text`` that say something is missing; ones that only say a thing is
    "unknown" count when nothing plainer does."""
    all_of_them = sentences(text)
    return ([s for s in all_of_them if states_gap(s, weak=False)]
            or [s for s in all_of_them if states_gap(s)])


def reported_gaps(text):
    """The sentences of ``text`` that say the source leaves something out, strictly enough to be
    listed as disclosure gaps."""
    return [s for s in sentences(text) if any(r.search(s) for r in _REPORTED_RES)
            or (states_gap(s, weak=False) and _CANNOT_COMPARE_RE.search(s))]


def repeats(text, texts):
    """True if one sentence in ``texts`` has every distinctive word of each sentence of ``text``,
    in the same order ("A is heavier than B" does not repeat "B is heavier than A") (a figure's ``{{N}}`` counts as one), and is negative if it is. For a gap that ``texts``
    already states, only what it says beyond the gap and its "so it cannot be ranked" counts."""
    others = [(_sequence(s), bool(_NEGATIVE_RE.search(s))) for t in texts for s in sentences(t)]

    def within(words, other):
        left = iter(other)
        return all(word in left for word in words)
    for sentence in sentences(text):
        if states_gap(sentence) and covered(sentence, texts):
            absent = _absent_clauses(sentence)
            rest = [c for c in _CLAUSE_RE.split(sentence) if c not in absent and not _CANNOT_RE.search(c)]
            if all(any(within(_sequence(c), other) for other, _ in others) for c in rest):
                continue
            return False
        words, negative = _sequence(sentence), bool(_NEGATIVE_RE.search(sentence))
        if words and not any(within(words, other) and negative == n for other, n in others):
            return False
    return True


def _names(sentence):
    """The words of ``sentence`` that look like names: capitalised after the first word, or a
    lone capital ("Site B"). Lower-cased, except a lone capital."""
    return {w if len(w) == 1 else w.lower() for i, w in enumerate(re.findall(r"[A-Za-z0-9]+", sentence))
            if w[0].isupper() and (i or len(w) == 1) and w.lower() not in _COMMON}


def same_gap(old, new, segments=()):
    """True if a rewrite ``new`` is still about the gap ``old``: it states one, about the same
    named items, with most of its words, and no verified figure is what it calls missing."""
    if not states_gap(new) or contradicted(new, segments):
        return False
    old_words, new_words = _tokens(old), _tokens(new)
    if not _names(old) <= new_words or not _names(new) <= old_words:
        return False
    return all(len(words & new_words) >= 0.6 * len(words) for words, _ in _absences(old))


def covered(gap, texts):
    """True if some sentence in ``texts`` states every absence that the sentence ``gap`` does.
    One that names the gap's item only as the contrast ("not given for A as it is for B") does
    not count."""
    others = [(_tokens(s), [(_tokens(c), None) for c in _absent_clauses(s) if not _CONTRAST_RE.search(c)])
              for text in texts for s in sentences(text)]

    def stated(wanted):
        return bool(wanted) and any(
            wanted <= clause or (clause and clause <= wanted <= whole)
            for whole, absences in others for clause, _ in absences)

    whole = _tokens(gap)
    return all(stated(whole if points_back else words) for words, points_back in _absences(gap))


def contradicted(gap, segments):
    """True if a verified figure is exactly the thing ``gap`` calls missing: the figure's label
    says so, apart from its period ("Q3 2026 Gross margin"), or the label names the item and
    the quote the measure ("Site B loudness", "Noise: 58 dB"). A missing breakdown of a figure
    is not contradicted by the figure."""
    if _PART_RE.search(gap):
        return False
    absent = _absent_clauses(gap)
    said = set().union(*map(_tokens, absent)) if absent else set()
    if any(_tokens(c) - said for c in _CLAUSE_RE.split(gap) if c not in absent and not _CANNOT_RE.search(c) and not _ASIDE_RE.match(c)):
        return False  # "revenue, by segment", "gross margin, cash flow or ...": more is missing than the figure
    figures = []
    for s in segments:
        if s.get("type") == "quote" and s.get("value") is not None:
            label, citation = s.get("label") or "", str(s.get("citation") or "")
            quoted = set()
            if not states_gap(citation) and len(re.findall(r"\d[\d.,]*", citation)) == 1:
                quoted = {w for w in _tokens(citation) if not w[0].isdigit() and w not in _tokens(shown_unit(s))}
            figures.append((_tokens(label), _tokens(_PERIOD_TOKEN_RE.sub(" ", label)), quoted))
    return any(
        words and not points_back
        and any(words in (label, undated) or (words == quoted and _names(gap)) or (quoted and words & label and words - label == quoted - label != set())
                for label, undated, quoted in figures)
        for words, points_back in _absences(gap))
