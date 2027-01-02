"""L2 - a number the document gives to "one" of several names (Slice 163)

"We tested Moss and Fern. One lasted 8 hours and the other lasted 6." The quote is real and the number is
right, but the document does not say which of the two it is. A claim that says "Moss" may be true, so it is not
refused; it is marked, and the reader is told. Only the plain case is read: the names, then a clause about
"one" or "the other" with the number in it, and nobody named after that.
"""

import re

from analystos.l2.spoken import _NUMBER_RE, _SCALE_RE, _VERB, is_place

_KIND = r"(?:product|model|device|option|item|brand|version)"
_ONE = (rf"(?:(?:the\s+)?(?:other|others)|another|one)(?:\s+of\s+(?:them|these|those|(?:the|these|those)\s+(?:two|three|four|five|six|pair|{_KIND}s)(?:\s+{_KIND}s)?)|\s+{_KIND})?")
_DOES = rf"\s+(?:(?:[a-z]+ly|still|only|also|just|then)\s+)?(?:{_VERB}|(?:can|could|would|may|might|must)\b|[a-z]{{2,}}ing\b)"
_BARE = r"\s*,?\s*(?:(?:at|only|just|about|around|nearly|roughly|for|with)\s+){0,2}[$\u20ac\u00a3\u00a5]?\d"
# "One lasted 8 hours", ", the other 6"
_SUBJECT_RE = re.compile(rf"\b({_ONE})(?:(?={_DOES})|(?<!\bone)(?={_BARE}))", re.IGNORECASE)
_OPENS_RE = re.compile(r"(?:^[\s\"'\u201c\u2018(*\u2022\u00b7-]*|[,;:(\u2013\u2014]\s*|\b(?:and|but|while|whereas|that|because|with|although|though|since|as|where)\s+)$", re.IGNORECASE)
# "8 hours for one and 6 for the other"
_OBJECT_RE = re.compile(rf"[^\d.;:]{{0,30}}?\b(?:for|in|with|on|at)\s+({_ONE})(?=\s*(?:[,.;:)]|$|(?:and|but|while|whereas|against|versus)\b))", re.IGNORECASE)
_JOINED_RE = re.compile(r"\s*(?:[,/&]|,?\s*(?:and|or|with|against|versus|vs\.?|to|from)\b)\s*(?:the\s+|both\s+)?$", re.IGNORECASE)
_NEW_SUBJECT_RE = re.compile(r";|,?\s+(?:and|but|while|whereas)\s+(?:the(?!\s+others?\b)|its?|they|we|he|she|an?|both|each|this|these|our|their)\s", re.IGNORECASE)
_PAIR_RE = re.compile(r"\bone\b.*\b(?:the\s+other|another)\b", re.IGNORECASE | re.DOTALL)
_BACK = 3  # sentences between the names and "one", none of which names anybody


def _joined(text, names):
    """The one run of names set side by side - "Moss and Fern", "Moss, Fern and Reed" - or nothing."""
    runs = [[names[0]]] if names else []
    for before, name in zip(names, names[1:]):
        if _JOINED_RE.fullmatch(text[before[1]:name[0]]):
            runs[-1].append(name)
        else:
            runs.append([name])
    runs = [list(dict.fromkeys(n[2] for n in run)) for run in runs]
    runs = [run for run in runs if len(run) > 1]
    return runs[0] if len(runs) == 1 else []


def _candidates(text, start, names, pair):
    found = _joined(text, names)
    if not found and pair:  # "Moss was tested against Fern. One lasted 8 hours and the other 6."
        apart = list(dict.fromkeys(n[2] for n in names if not is_place(text[max(start, n[0] - 12):n[0]])))
        found = apart if len(apart) == 2 else []
    return found


def read(spoken, items):
    """``{where a number is: (the names it could be for, the number and its unit as printed)}``."""
    text, out, read_so_far = spoken.text, {}, []
    for start, end, _ in spoken.sentences:
        listed = [(start + a, start + b, name) for a, b, name in items.mentions(text[start:end])]
        said = [(a, b, " ".join(text[a:b].split())) for a, b, _ in spoken._spans(start, end) if not any(a < q and p < b for p, q, _ in listed)]
        names = sorted(listed + said)
        sure = [n for n, after in zip(names, [*names[1:], None]) if spoken._key(n[2]) not in spoken.doubtful
                or after and _JOINED_RE.fullmatch(text[n[1]:after[0]])]  # not the "Battery" of "Battery life was 8 hours for one"
        read_so_far.append((start, end, names, sure))
        subjects = [m for m in _SUBJECT_RE.finditer(text, start, end) if _OPENS_RE.search(text[start:m.start()])]
        figures = [m for m in _NUMBER_RE.finditer(text, start, end)]
        spots = {}
        for m, after in zip(subjects, [*(s.start() for s in subjects[1:]), end]):
            stop = _NEW_SUBJECT_RE.search(text, m.end(), after)
            stop = stop.start() if stop else after
            spots.update({f.start(1): (m.start(), f) for f in figures if m.end() <= f.start(1) < stop})
        for f in figures if not subjects else ():
            m = _OBJECT_RE.match(text, f.end(), end)
            if m:
                spots[f.start(1)] = (f.start(), f)
        if not spots:
            continue
        first = min(at for at, _ in spots.values())
        if any(n[0] >= first for n in sure):
            continue  # "One lasted 8 hours and the other, Fern, lasted 6"
        pair = bool(_PAIR_RE.search(text, start, end))
        could_be = (_candidates(text, start, sure, pair) or _candidates(text, start, names, pair)) if sure else []
        later = start
        for s, e, before, sure_before in reversed(read_so_far[:-1][-_BACK:]) if not sure else ():
            if text[e:later].strip():
                break  # a table or a heading stands between
            if sure_before:
                could_be = _candidates(text, s, sure_before, pair) or _candidates(text, s, before, pair)
                break
            later = s
        if could_be:
            for at, (_, f) in spots.items():
                scale = _SCALE_RE.match(text, f.end(), end)
                unit = re.compile(r"[\s-]*[^\W\d_]+").match(text, scale.end() if scale else f.end(), end)
                out[at] = (tuple(sorted(could_be)), text[f.start():unit.end() if unit else scale.end() if scale else f.end()])
    return out
