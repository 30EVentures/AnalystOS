"""L4 - what a figure is measured in, read from the document (Slice 160).

The model used to say whether a figure was dollars, a percentage or a plain number, and nothing
checked it: "£5bn" was printed as "$5.0B" and "25 bps" as "25.0%", each marked verified. Here the
unit comes from the document: the mark beside the number, else its row, its column, its table or
the heading above it. The model's word stands only where one of those supports it. The answer is a
format for ``export.format_number``:

    "usd"  "percent"  "number"            as before
    "number bps", "number g", "number x"  a printed unit
    "money €", "money NOK"                another currency
    "money "                              money whose currency the document does not settle
"""

import re

from analystos.l4 import seal_verify as sv
from analystos.l4.units import canonical, unit_in

USD, PERCENT, NUMBER, OPEN_MONEY = "usd", "percent", "number", "money "
COUNT = "count"  # a number of people, shares, sites...: shown as NUMBER, but never added to money
POINTS = "number percentage points"

_CODES = "USD|EUR|GBP|CAD|AUD|CHF|JPY|INR|SEK|NOK|DKK|CNY|RMB|HKD|SGD|NZD|BRL|MXN|ZAR|KRW|PLN|AED|SAR|ILS|TRY"
_SIGN = rf"(?:US|CA|AU|HK|NZ|[CASRN])?\$|[{sv._SIGNS}]|(?-i:{_CODES}|Rs)\b\.?"
_WORDS = {"dollar": "$", "euro": "€", "sterling": "£", "pound sterling": "£", "yen": "¥", "rupee": "₹", "franc": "CHF",
          "kroner": "kr", "krone": "kr", "kronor": "kr", "renminbi": "RMB", "yuan": "RMB"}
_WORD = r"(?:U\.?\s?S\.?\s+|Canadian\s+|Australian\s+|Hong Kong\s+|Singapore\s+)?dollars?|euros?|pounds?\s+sterling|sterling|yen|rupees?|(?:Swiss\s+)?francs?|kroner|kronor|krone|renminbi|yuan"
_FOREIGN_DOLLAR = {"canadian": "C$", "australian": "A$", "hong": "HK$", "singapore": "S$"}
_MONEY_BEFORE = re.compile(rf"(?<![A-Za-z])({_SIGN})\s*[(\-\u2212\u2013]?\s*$", re.IGNORECASE)
_MONEY_AFTER = re.compile(rf"\s*\)?[\s-]*(?:({_WORD})\b|((?-i:{_CODES}))\b|([€£¥]))", re.IGNORECASE)
_CURRENCIES = re.compile(rf"(?<![A-Za-z])(?:{_SIGN})|\b(?:{_WORD})\b", re.IGNORECASE)
_RATE = re.compile(
    r"\s*\)?[\s-]*(?:(?P<pct>%(?!\s*(?:points?|pts?)\b)|per\s?cent\b(?!\s*points?\b)|pct\b(?!\s*(?:points?|pts?)\b))"
    r"|(?P<points>(?:%|per\s?cent(?:age)?|pct)[\s-]*(?:points?|pts?)\b|ppts?\b|pp\b)"
    r"|(?P<bps>bps?\b|basis[\s-]+points?\b)|(?P<index>points?\b|pts\b)"
    r"|(?P<x>x\b(?!\s*\d))|(?P<times>times\b(?!\s+(?:a|per|each|every|in)\b))"
    r"|(?P<cents>(?:U\.?S\.?\s+)?cents?\b)|(?P<pence>pence\b|p\b(?!\.)))", re.IGNORECASE)
_THROUGH = re.compile(rf"[^\S\n]*(?:[-\u2010-\u2014]|\b(?:to|and)\b)[^\S\n]*(?:{_SIGN})?\s*\d[\d,]*(?:\.\d+)?", re.IGNORECASE)
_FROM = re.compile(rf"(?<![A-Za-z])({_SIGN})\s*\d[\d,.]*\s*(?:(?:{sv._SCALE})\b)?\s*(?:[-\u2010-\u2014]|\b(?:to|and)\b)\s*$", re.IGNORECASE)
_COUNTED = re.compile(r"[^\S\n]+(?:(?!(?:in|of|for|at|and|or|to|from|by|on|with|as|than|per|a|an|the)\b)[a-z][a-z'-]*[^\S\n]+){0,2}?", re.IGNORECASE)
_LABEL_PERCENT = re.compile(r"%|\b(?:per\s?cent|pct|percentage)\b", re.IGNORECASE)
_LABEL_RATE = re.compile(r"\b(?:margins?|growth|rate|yields?|churn|occupancy|utili[sz]ation|retention|penetration|share|return on|roe|roa|roic|change|ratio|conversion)\b", re.IGNORECASE)


def currency_spec(sign):
    """The format for money printed with ``sign`` ("$", "€", "NOK", "euros")."""
    sign = " ".join(sign.split()).strip(".")
    word = sign.lower()
    if word in ("$", "us$", "usd"):
        return USD
    if re.fullmatch(_WORD, sign, re.IGNORECASE):
        first = word.split()[0]
        if word.rstrip("s").endswith("dollar"):
            foreign = _FOREIGN_DOLLAR.get(first)
            return f"money {foreign}" if foreign else USD
        base = next(symbol for name, symbol in _WORDS.items() if name in word)
        return f"money {base}"
    named = {"EUR": "€", "GBP": "£", "JPY": "¥", "INR": "₹", "RS": "₹", "CAD": "C$", "CA$": "C$", "AUD": "A$", "AU$": "A$",
             "HKD": "HK$", "SGD": "S$", "NZD": "NZ$", "BRL": "R$", "CNY": "RMB"}
    return f"money {named.get(sign.upper(), sign.upper())}"


def currencies(text):
    """The formats of every currency ``text`` names."""
    return {currency_spec(m.group(0)) for m in _CURRENCIES.finditer(text)}


def is_money(spec):
    return spec == USD or str(spec).startswith("money ")


def _beside(text, number):
    """The unit printed at one number, or ``None`` when nothing next to it says."""
    head = text[max(0, number.start() - 60):number.start(2)]
    sign = _MONEY_BEFORE.search(head) or _FROM.search(head)
    end = number.end()
    rate = _RATE.match(text, end)
    if not rate and not number.group(3):
        through = _THROUGH.match(text, end)
        if through:
            rate, end = _RATE.match(text, through.end()), through.end()
    if rate and not (sign and (rate.group("index") or rate.group("pence"))):
        kind = rate.lastgroup
        if sign and kind != "x":
            return "conflict"
        return {"pct": PERCENT, "points": POINTS, "bps": "number bps", "index": "number points", "x": "number x",
                "times": "number times", "cents": "number cents", "pence": "number pence"}[kind]
    after = _MONEY_AFTER.match(text, number.end())
    if sign:
        return currency_spec(sign.group(1))
    if after:
        return currency_spec(next(g for g in after.groups() if g))
    gap = _COUNTED.match(text, number.end())
    if gap:
        words = re.match(r"[^\S\n]+((?:[A-Za-z][\w'-]*[^\S\n]*){1,3})", text[number.end():number.end() + 60])
        said = []
        for word in (words.group(1).split() if words else []):
            if word.lower() in sv._PLAIN_WORD:
                break
            said.append(word)
        said = " ".join(said)
        if said and not sv._MONEY_RE.search(said) and (sv._COUNT_RE.search(said) or sv._SECURITY_RE.search(said)):
            return COUNT
    return None


class Source:
    """The document, for finding what stands around a citation."""

    def __init__(self, text):
        self.text = str(text or "")
        self.scale = sv.detect_scale(self.text)
        self._money, self._sizes_of = {}, {}
        self.lines = [" ".join(line.split()) for line in sv._lines(self.text)]
        self.keys = [sv.match_key(line) for line in self.lines]
        self.named = currencies(self.text)
        self.declared = {spec for m, _ in sv._declarations(self.text) for spec in currencies(m.group(0))}
        self._tables = {}

    def places(self, citation):
        """``(line index, line, start)`` for each line that holds ``citation``; ``start`` is where it
        begins, or ``None`` when only its folded form matches."""
        words, key, found = " ".join(citation.split()), sv.match_key(citation), []
        if not key:
            return found
        for index, line in enumerate(self.lines):
            at = line.find(words)
            if at >= 0:
                while at >= 0:
                    inside = (words[0].isdigit() and sv._digit_before(line, at)) or (words[-1].isdigit() and sv._digit_after(line, at + len(words)))
                    if not inside:
                        found.append((index, line, at))
                    at = line.find(words, at + 1)
            elif sv.found_as_whole(key, self.keys[index]):
                found.append((index, line, None))
        return found

    def table(self, index):
        """``(first, last)`` line of the table or paragraph around line ``index``, with its heading."""
        if index not in self._tables:
            barred, first, last = " | " in self.lines[index], index, index
            while first > 0 and self.lines[first - 1] and (" | " in self.lines[first - 1]) == barred:
                first -= 1
            while last + 1 < len(self.lines) and self.lines[last + 1] and (" | " in self.lines[last + 1]) == barred:
                last += 1
            for line in range(first, last + 1):
                self._tables[line] = (first, last)
        return self._tables[index]

    def sizes(self, line):
        """The sizes a number in ``line`` may have been multiplied by."""
        if line not in self._sizes_of:
            sizes = {1, self.scale, 1_000, 1_000_000, 1_000_000_000} if self.scale != 1 else {1}
            self._sizes_of[line] = sizes | {size for _, size in sv._declarations(line)}
        return self._sizes_of[line]

    def money(self, index=None):
        """The currency of an amount printed without one."""
        if index not in self._money:
            row = currencies(self.lines[index]) if index is not None else set()
            block = None if index is None or len(row) == 1 else self.table(index)
            if block not in self._money or block is None:
                self._money[block] = self._find_money(index)
            self._money[index] = self._money[block] if len(row) != 1 else row.pop()
        return self._money[index]

    def _find_money(self, index):
        if index is not None:
            first, last = self.table(index)
            above = "\n".join(self.lines[max(0, first - 4):first])
            for text in ("\n".join(self.lines[first:last + 1]), above):
                found = currencies(text)
                if len(found) == 1:
                    return found.pop()
                if found:
                    break
        for found in (self.declared, self.named):
            if len(found) == 1:
                return next(iter(found))
        return OPEN_MONEY

    def heading(self, index, line, start):
        """The words over the column that position ``start`` of a table row is in."""
        if " | " not in line:
            return ""
        column = line[:start].count(" | ")
        first, _ = self.table(index)
        cells = self.lines[first].split(" | ")
        return cells[column] if 0 < column < len(cells) and first != index else ""


def _same(number, value, sizes):
    return number.value is not None and any(sv._same(number.value * size, value) for size in sizes)


def printed_unit(citation, value, claimed, source):
    """The format ``value`` is to be shown with. ``claimed`` is the model's."""
    citation = " ".join(str(citation or "").split())
    inside = [m for m in sv._numbers(citation)]
    marked, bare = set(), []
    seen = set()
    for index, line, start in source.places(citation) or [(None, citation, 0)]:
        place = (line, start, source.table(index) if index is not None else None)
        if place in seen:
            continue
        seen.add(place)
        numbers = list(sv._numbers(line))
        # Only numbers of the citation itself; a folded match gives no position, so any equal one counts.
        near = [m for m in numbers if start is None or start - 3 <= m.start(2) < start + len(citation)]
        for m in near:
            if not (_same(m, value, source.sizes(line)) or any(
                    m.group(2) == own.group(2) and _same(own, value, source.sizes(line)) for own in inside)):
                continue
            said = _beside(line, m)
            if said:
                marked.add(said)
            else:
                bare.append((index, line, m))
    if not marked and not bare:
        bare = [(None, citation, m) for m in inside if _same(m, value, source.sizes(citation))]
    if len(marked) == 1 and "conflict" not in marked:
        spec = marked.pop()
        return _measured(citation, value, source, spec) if spec == COUNT else spec
    if marked:  # printed twice, in two units
        return OPEN_MONEY if all(map(is_money, marked)) else NUMBER
    measured = _measured(citation, value, source, NUMBER)
    if measured != NUMBER:
        return measured
    specs = {_from_place(index, line, m, value, claimed, source) for index, line, m in bare} or {NUMBER}
    spec = specs.pop() if len(specs) == 1 else NUMBER
    return _measured(citation, value, source, spec) if spec in (NUMBER, COUNT) else spec


def _measured(citation, value, source, spec):
    unit = unit_in(citation, value)
    if not unit:  # the quote may stop just before it: "Weight: 180" of "Weight: 180 g"
        found = {unit_in(line, value) for _, line, start in source.places(citation) if start is not None}
        unit = found.pop() if len(found) == 1 else ""
    return f"number {unit}" if unit else spec


def _from_place(index, line, number, value, claimed, source):
    """The unit of a number with nothing beside it, from its row, column, table and heading."""
    start = number.start(2)
    barred = " | " in line
    label = line.split(" | ")[0] if barred else re.split(r"[.;]\s", line[:start])[-1]
    label = label if barred else " ".join(label.split()[-8:])
    column = source.heading(index, line, start) if index is not None else ""
    digits = sv._digits(number)
    small = len(digits.split(".")[0]) <= 3
    next_cell = line[number.end():].lstrip(" )")
    if small and (_LABEL_PERCENT.search(column) or next_cell.startswith("| %")):
        return PERCENT
    if re.search(r"\bbps\b|basis points", f"{column} {label}", re.IGNORECASE) and small:
        return "number bps"
    if small and _LABEL_PERCENT.search(sv._PERCENT_RE.sub(" ", label)) and not number.group(3):
        return PERCENT
    counted = sv._STRONG_COUNT_RE.search(label) or sv._HEADCOUNT_END_RE.search(label.strip(" :|")) \
        or (sv._SECURITY_RE.search(label) and not sv._SECURITY_AMOUNT_RE.search(label) and not sv._PER_SHARE_LABEL_RE.search(label)) \
        or (sv._COUNT_RE.search(label) and not sv._MONEY_RE.search(label) and not sv._PER_SHARE_LABEL_RE.search(label) and value == number.value)
    if claimed == PERCENT:
        return PERCENT if small and not number.group(3) and _LABEL_RATE.search(f"{label} {column}") else NUMBER
    if counted:
        return COUNT
    if claimed == USD or (sv._MONEY_RE.search(label) and not sv._VAGUE_LABEL_RE.search(label)
                           and (value != number.value or claimed is None)):
        return source.money(index)
    return NUMBER


def _family(spec):
    """What two figures must share to be added or subtracted; "any" where the document does not say."""
    if spec == NUMBER:
        return "any"
    return "unit " + (canonical(spec[7:]) or spec[7:]) if spec.startswith("number ") else spec


def result_unit(operation, units):
    """The unit of a calculation over figures in ``units``; ``None`` if they cannot be combined."""
    kinds = {_family(u) for u in units} - {"any"}
    if OPEN_MONEY in kinds and any(is_money(k) and k != OPEN_MONEY for k in kinds):
        kinds.discard(OPEN_MONEY)  # money printed without a sign, beside money printed with one
    if operation in ("growth_percent", "percent_of_total"):
        return PERCENT if len(kinds) <= 1 else None
    if operation == "ratio":
        top, below = units
        if len(kinds) == 2 and is_money(top) and (below == COUNT or below.startswith("number ")):
            return top  # dollars per person, per share, per tonne
        if len(kinds) > 1:
            return NUMBER if not any(is_money(u) or u in (PERCENT, POINTS) for u in units) or units[0] == COUNT else None
        return "number x" if kinds and NUMBER not in units else NUMBER
    rates = {PERCENT, _family(POINTS)}
    if kinds == rates or (kinds == {PERCENT} and operation in ("difference", "remainder")):
        return POINTS
    if len(kinds) > 1:
        return None
    return max((u for u in units if _family(u) in kinds), key=len, default=NUMBER)


def shown_as(spec):
    return NUMBER if spec == COUNT else spec


def stored_format(spec):
    """The ``format`` a segment keeps: the closed list a seal allows."""
    return spec if spec in (USD, PERCENT) else NUMBER


# Written round a figure's place by the model; the figure carries its own.
_BEFORE_PLACE = re.compile(rf"(?:{_SIGN})\s*$", re.IGNORECASE)
_AFTER_PLACE = re.compile(rf"\s*(?:%|-?\s?(?:{sv._SPELLED}|bn|mn|mln|per\s?cent|{_WORD}|(?-i:{_CODES}|[MBK]))\b)", re.IGNORECASE)


def clean_template(sentence, place="{value}"):
    """``sentence`` without a currency, size or percent word the model wrote next to the figure's place."""
    before, found, after = sentence.partition(place)
    if not found:
        return sentence
    before = _BEFORE_PLACE.sub("", before)
    while _AFTER_PLACE.match(after):
        after = after[_AFTER_PLACE.match(after).end():]
    return before + place + after
