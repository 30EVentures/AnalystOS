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
from bisect import bisect_left

from analystos.l4 import seal_verify as sv
from analystos.l4.units import canonical, unit_in

USD, PERCENT, NUMBER, OPEN_MONEY = "usd", "percent", "number", "money "
COUNT = "count"  # a number of people, shares, sites...: shown as NUMBER, but never added to money
POINTS = "number percentage points"
_MANY_PLACES = 60

_CODES = sv.CURRENCY_CODES
_SIGN = rf"(?-i:[A-Z]{{1,3}})?\$|[{sv._SIGNS}]|(?-i:{_CODES}|Rs|RM|Rp|kr|R(?=\s?\d|\s?$))(?![A-Za-z])\.?"
_WORDS = {"dollar": "$", "euro": "€", "sterling": "£", "pound sterling": "£", "yen": "¥", "rupee": "₹", "franc": "CHF",
          "kroner": "kr", "krone": "kr", "kronor": "kr", "renminbi": "RMB", "yuan": "RMB"}
_WORD = r"(?:U\.?\s?S\.?\s+|(?-i:[A-Z][a-z]+)\s+(?:(?-i:[A-Z][a-z]+)\s+)?)?dollars?|euros?|pounds?\s+sterling|sterling|yen|rupees?|(?:Swiss\s+)?francs?|kroner|kronor|krone|renminbi|yuan"
_FOREIGN_DOLLAR = {"canadian": "C$", "australian": "A$", "hong": "HK$", "singapore": "S$", "new": "NZ$"}
_DOLLAR_CODES = ("CAD", "AUD", "HKD", "SGD", "NZD", "TWD", "MXN", "CLP", "COP", "ARS")  # printed with a plain "$"
_MONEY_BEFORE = re.compile(rf"(?<![A-Za-z])({_SIGN})\s*[(\-\u2212\u2013]?\s*$", re.IGNORECASE)
_MONEY_AFTER = re.compile(rf"\s*\)?[\s-]*(?:({_WORD})\b|((?-i:{_CODES}))\b|([€£¥]))", re.IGNORECASE)
_CURRENCIES = re.compile(rf"(?<![A-Za-z])(?:{_SIGN})|\b(?:{_WORD})\b", re.IGNORECASE)
_RATE = re.compile(
    r"\s*\)?[\s-]*(?:(?P<pct>%(?![\s-]*(?:points?|pts?)\b|p\b)|per\s?cent\b(?!\s*points?\b)|pct\b(?!\s*(?:points?|pts?)\b))(?!p\b)"
    r"|(?P<points>%p\b|(?:%|per\s?cent(?:age)?|pct)[\s-]*(?:points?|pts?)\b|ppts?\b|pp\b)"
    r"|(?P<bps>bps?\b|b\.\s?p\.(?:\s?s\.)?|basis[\s-]+points?\b)|(?P<index>points?\b|pts\b)"
    r"|(?P<x>x\b(?!\s*\d))|(?P<times>times\b(?!\s+(?:a|per|each|every|in)\b))"
    r"|(?P<cents>(?:U\.?S\.?\s+)?cents?\b)|(?P<pence>pence\b|p\b(?!\.)))", re.IGNORECASE)
_THROUGH = re.compile(rf"[^\S\n]*(?:[-\u2010-\u2014]|\b(?:to|and)\b)[^\S\n]*(?:{_SIGN})?\s*\d[\d,]*(?:\.\d+)?", re.IGNORECASE)
_FROM = re.compile(rf"(?<![A-Za-z])({_SIGN})\s*\d[\d,.]*\s*(?:(?:{sv._SCALE})\b)?\s*(?:[-\u2010-\u2014]|\b(?:to|and)\b)\s*$", re.IGNORECASE)
_COUNTED = re.compile(r"[^\S\n]+(?:(?!(?:in|of|for|at|and|or|to|from|by|on|with|as|than|per|a|an|the)\b)[a-z][a-z'-]*[^\S\n]+){0,2}?", re.IGNORECASE)
_SHARES_AS_MONEY = re.compile(r"\b(?:repurchases|buy-?backs?|treasury (?:shares|stock)|(?:share|stock)-based|issuance|proceeds)\b", re.IGNORECASE)
_TRAFFIC = re.compile(r"\b(?:passenger|seat|ton(?:ne)?)[ -](?:miles|kilomet(?:re|er)s|km)\b", re.IGNORECASE)
_NEVER_MONEY = re.compile(r"\b(?:returns?|tenor|maturity|duration|rank|ranking|score|passengers?|miles|additions|volumes?|production|asms?|rpms?|asks?|rpks?|capacity|load factor|ratio|index|age|temperature|dose)\b", re.IGNORECASE)
_LABEL_PERCENT = re.compile(r"%|\b(?:per\s?cent|pct|percentage(?! (?:rents?|leases?)\b))\b", re.IGNORECASE)
_LABEL_CENTS = re.compile(r"\b(cents|pence)\b|\((p|c|\u00a2)\)", re.IGNORECASE)
_LABEL_RATE = re.compile(r"\b(?:margins?|growth|(?<!frequency )(?<!incident )(?<!accident )(?<!injury )(?<!exchange )(?<!hourly )(?<!day )(?<!pay )rate|yields?|churn|occupancy|utili[sz]ation|retention|penetration|(?:market|wallet) share|share of|return on|roe|roa|roic|(?:expense|combined|loss|cost|cost-income|payout|efficiency|capital|tier 1|cet1|npl|loan-to-value|equity) ratio|conversion)\b", re.IGNORECASE)


def currency_spec(sign):
    """The format for money printed with ``sign`` ("$", "€", "NOK", "euros")."""
    sign = " ".join(sign.split()).strip(".")
    word = sign.lower()
    if word in ("$", "us$", "usd"):
        return USD
    if re.fullmatch(_WORD, sign, re.IGNORECASE):
        first = word.split()[0]
        if word.rstrip("s").endswith("dollar"):
            if first in _FOREIGN_DOLLAR:
                return f"money {_FOREIGN_DOLLAR[first]}"
            return USD if first.startswith(("dollar", "u", "american", "united")) else OPEN_MONEY
        base = next(symbol for name, symbol in _WORDS.items() if name in word)
        return f"money {base}"
    named = {"EUR": "€", "GBP": "£", "JPY": "¥", "INR": "₹", "RS": "₹", "CAD": "C$", "CA$": "C$", "AUD": "A$", "AU$": "A$",
             "HKD": "HK$", "SGD": "S$", "NZD": "NZ$", "BRL": "R$", "CNY": "RMB", "TWD": "NT$",
             "MXN": "MX$", "MYR": "RM", "ZAR": "R", "KR": "kr", "RP": "Rp", "IDR": "Rp"}
    return f"money {named.get(sign.upper(), sign.upper())}"


def currencies(text):
    """The formats of every currency ``text`` names."""
    return {currency_spec(m.group(0)) for m in _CURRENCIES.finditer(text)}


_USED_BEFORE = re.compile(rf"(?:\d|\b(?:{sv._SCALE})|\b(?:in|of)|[(:|,])\s*(?:(?:{sv._PLURAL})\s+(?:of\s+)?)?$", re.IGNORECASE)
_USED_AFTER = re.compile(rf"\s*(?:[(\-\u2212]?\s*\d|[)|:]|(?:in\s+)?(?:{sv._PLURAL}|million|billion|thousand)\b)", re.IGNORECASE)


def _priced_in(text):
    """The currencies ``text`` gives amounts in. "Revenue was 50 million and the euro fell" names one but uses none."""
    return {currency_spec(m.group(0)) for m in _CURRENCIES.finditer(text)
            if not m.group(0)[-1].isalpha() or _USED_BEFORE.search(text[max(0, m.start() - 30):m.start()]) or _USED_AFTER.match(text, m.end())}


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
        spec = currency_spec(sign.group(1))
        # "$5 million CAD", "CAD $4 million": the code says whose dollars; "\u20ac5m USD" says two things
        code = re.search(rf"(?-i:({_CODES}))\s*$", head[:sign.start(1)])
        codes = {c for c in (code and code.group(1), after and after.group(2)) if c}
        for code in codes:
            if spec == USD and code in _DOLLAR_CODES:
                return currency_spec(code)
            if currency_spec(code) != spec:
                return "conflict"
        return spec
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


def _folded(line):
    """``line`` with single spaces and every table cell kept, the empty ones too: a blank corner cell
    or a blank in the middle would otherwise move each heading one column over."""
    words = " ".join(line.split())
    if words.startswith("| ") and line[:1].isspace():
        words = " " + words
    return re.sub(r"\|(?= \|)", "| ", words)


class Source:
    """The document, for finding what stands around a citation."""

    def __init__(self, text):
        self.text = str(text or "")
        self.scale = sv.detect_scale(self.text)
        self._money, self._sizes_of = {}, {}
        self.lines = [_folded(line) for line in sv._lines(self.text)]
        self._read, self._starts = {}, {}
        self.keys = [sv.match_key(line) for line in self.lines]
        self.named = _priced_in(self.text)
        self.declared = {spec for m, _ in sv._declarations(self.text) for spec in currencies(m.group(0))}
        self._tables, self._heads = {}, {}

    def places(self, citation):
        """``(line index, line, start)`` for each line that holds ``citation``; ``start`` is where it
        begins, or ``None`` when only its folded form matches."""
        words, key, found = _folded(citation).strip(), sv.match_key(citation), []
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

    def numbers(self, line):
        """Every number in ``line``, read once."""
        if line not in self._read:
            self._read[line] = list(sv._numbers(line))
        return self._read[line]

    def near(self, line, start, length):
        """The numbers of ``line`` inside a citation of ``length`` that begins at ``start``."""
        numbers = self.numbers(line)
        if line not in self._starts:
            self._starts[line] = [m.start(2) for m in numbers]
        starts = self._starts[line]
        return numbers[bisect_left(starts, start - 3):bisect_left(starts, start + length)]

    def other_sign(self, citation, value):
        """True where every place ``citation`` comes from prints ``value`` with the other sign: "45.2"
        out of "(45.2)" in a table or out of "-45.2", or "(US$3.8" out of "RMB 27.7 billion (US$3.8 billion)"."""
        own = {m.group(2) for m in sv._numbers(citation) if m.value}
        signs = set()
        for index, line, start in self.places(citation):
            for m in (self.numbers(line) if start is None else self.near(line, start, len(citation))):
                if m.group(2) not in own or m.value is None or not _same(m, abs(value) if m.value > 0 else -abs(value), self.sizes(line)):
                    continue
                aside = re.search(rf"(?<![{sv._SIGNS}])\([^()]{{0,5}}$", line[max(0, m.start(2) - 7):m.start(2)]) and not (
                    " | " in line or (self.is_row(index) and len(self.numbers(line)) > 1) or re.match(r"\)\s?%", line[m.start(2) + len(m.group(2)):][:3])
                    or re.search(r"\b(?:of|was|were|is|to|at|from|by)\s+\([^()]{0,5}$", line[max(0, m.start(2) - 14):m.start(2)]))
                signs |= {True, False} if aside and m.value < 0 else {m.value > 0}
        return signs == {value < 0}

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
        """The currency of an amount printed without one. In a table its row says, then its table, then
        the lines above; in a sentence only the document does: "20 million, of which \u20ac3 million"."""
        if index not in self._money:
            row = currencies(_row_marks(self.lines[index])) if index is not None and self.is_row(index) else set()
            if len(row) == 1:
                self._money[index] = row.pop()
            else:
                block = self.table(index) if index is not None and " | " in self.lines[index] else None
                if block not in self._money:
                    self._money[block] = self._find_money(block)
                self._money[index] = self._money[block]
        return self._money[index]

    def corner(self, index):
        """The heading over the labels: "Response (%) | 2025"."""
        first, _ = self.table(index)
        self.heading(index, self.lines[index], len(self.lines[index]))
        head = self._heads.get(first)
        return head[1][0] if head and head[1] and index >= first + head[0] else ""

    def priced(self, index):
        """True if the table around line ``index`` states a currency in its heading, or the line above does."""
        first, _ = self.table(index)
        self.heading(index, self.lines[index], len(self.lines[index]))
        head = list(self._heads[first][1] if first in self._heads else []) + self.lines[max(0, first - 2):first]
        return bool(currencies("\n".join(head)))

    def is_row(self, index):
        """True for a table row, printed with or without rules."""
        line = self.lines[index]
        return " | " in line or not re.search(r"[A-Za-z]{2}", re.sub(rf"{_CODES}", "", line[re.search(r"\d|$", line).start():]))

    def _find_money(self, block):
        if block is not None:
            first, last = block
            for text in ("\n".join([self.lines[first], *map(_row_marks, self.lines[first + 1:last + 1])]), "\n".join(self.lines[max(0, first - 4):first])):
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
        first, last = self.table(index)
        if first not in self._heads:
            rows = [sv.cells_of(self.lines[i]) for i in range(first, min(last + 1, first + 6))]
            top = sv.heading_rows(rows)
            self._heads[first] = (top, sv.heading_cells(rows, top))
        top, cells = self._heads[first]
        if index < first + top or len(cells) != len(sv.cells_of(line)) or not column:
            return ""
        return cells[column]


def _row_marks(line):
    """The parts of a table row that can state its currency: its cells, and the end of its label in
    brackets or after a comma. "Euro senior notes | 812.4" is a name, not a currency."""
    label, _, cells = line.partition(" | ")
    if not cells:
        at = re.search(r"\d|$", line).start()
        label, cells = line[:at], line[at:]
    sign = re.findall(rf"[{sv._SIGNS}]|(?-i:[A-Z]{{0,2}})\$|(?<=\w\s)(?:{_CODES})\s*$", label)
    ends = [a or b for a, b in re.findall(r"\(([^()]*)\)|,\s*(\w+)\s*$", label)]
    return " ".join([cells, *sign, *ends])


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
        if len(seen) > _MANY_PLACES:  # a figure printed this often is not told apart by its digits alone
            return NUMBER
        numbers = source.numbers(line)
        # Only numbers of the citation itself; a folded match gives no position, so any equal one counts.
        near = numbers if start is None else source.near(line, start, len(citation))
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
    if marked and bare:  # "12" is a percentage in one place and a headcount in another: each place has its say
        marked |= {_from_place(index, line, m, value, claimed, source) for index, line, m in bare}
        if len(marked) > 1 and not all(map(is_money, marked)):
            return NUMBER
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
        found = {unit_in(line, value) for line in {line for _, line, start in source.places(citation) if start is not None}}
        unit = found.pop() if len(found) == 1 else ""
    return f"number {unit}" if unit else spec


def _from_place(index, line, number, value, claimed, source):
    """The unit of a number with nothing beside it, from its row, column, table and heading."""
    start = number.start(2)
    barred = " | " in line
    digits = sv._digits(number)
    small = len(digits.split(".")[0]) <= 3
    if barred:
        label, column = line.split(" | ")[0], source.heading(index, line, start) if index is not None else ""
        place = line[:start].count(" | ")
        cells = [cell.strip() for cell in line.split(" | ")]
        if value == number.value and place > 1:  # a "Unit" column: "Uptime | % | 99.95"
            at, cell = 1, cells[1]
            if re.fullmatch(rf"(?:{sv._SPELLED}|'?000s?)\s+(?!of\b)[A-Za-z][^|]{{0,20}}", cell, re.IGNORECASE) and not currencies(cell):
                return f"number {cell}"  # "Water used | thousand m3 | 1,204"
            unit = None if at in (0, place) else _RATE.fullmatch(cell)
            if unit and unit.lastgroup in ("pct", "points", "bps", "x"):
                return {"pct": PERCENT, "points": POINTS, "bps": "number bps", "x": "number x"}[unit.lastgroup]
            if at not in (0, place) and canonical(cell) and len(cell) > 1:
                return f"number {cell}"
        rate = f"{column} {sv._PERCENT_RE.sub(' ', label)}"
    else:
        # Only words that lead up to the number: "Margin (bps): 25", not "fell 25 basis points and we signed 60".
        clause = re.split(r"[.;,]\s|\b(?:and|while|but|with|as|whereas)\b", line[max(0, start - 300):start])[-1]
        label, column = " ".join(clause.split()[-8:]), ""
        rate = (re.search(r"(?:%|\bbps|\bbasis points|\bper\s?cent(?:age)?|\bpct)\W*(?:was|is|were|of|at|to)?\W*$", label, re.IGNORECASE) or [""])[0]
    size = value / number.value if number.value else 1
    rows_own = {s for _, s in sv._declarations(label)}  # "Subscribers (millions)"
    scaled = abs(size) != 1 and not rows_own  # the document's own scale applies to amounts, not to counts
    printed = value == number.value and not number.group(3)
    cents = _LABEL_CENTS.search(label) or _LABEL_CENTS.search(column)
    if barred and small and printed and column:
        if re.search(r"\bbps\b|basis points", column, re.IGNORECASE):
            return "number bps"
        if _LABEL_PERCENT.search(column):
            return PERCENT  # "EPS (cents) | 512.4 | 468.0 | 9.5" under "% change"
        if re.search(r"\b(?:change|chg|var|variance|growth|yoy|qoq)\b", column, re.IGNORECASE):
            return PERCENT if claimed == PERCENT else NUMBER
    if barred and small and printed and index is not None and not sv._COUNT_RE.search(label) and not currencies(column) \
            and _LABEL_PERCENT.search(source.corner(index)):
        return PERCENT  # "Performance (%) | 1 year | 3 years"
    if cents and printed:
        return "number pence" if (cents.group(1) or cents.group(2)).lower() in ("pence", "p") else "number cents"
    if small and printed:
        if re.search(r"\bbps\b|basis points", rate, re.IGNORECASE):
            return "number bps"
        if _LABEL_PERCENT.search(rate) or line[number.end():].lstrip(" )").startswith("| %"):
            return PERCENT
    if claimed == PERCENT:
        rated = _LABEL_RATE.search(label) or re.search(r"\b(?:change|chg|growth|yoy|qoq|margin|rate|yield)\b", column, re.IGNORECASE)
        return PERCENT if small and printed and rated and not sv._PER_SHARE_LABEL_RE.search(label) else NUMBER
    bought = _SHARES_AS_MONEY.search(label)
    if sv._STRONG_COUNT_RE.search(label) or sv._HEADCOUNT_END_RE.search(label.strip(" :|")):
        return COUNT
    if sv._SECURITY_RE.search(label) and not bought and not sv._SECURITY_AMOUNT_RE.search(label) and not sv._PER_SHARE_LABEL_RE.search(label):
        return COUNT
    if not bought and not scaled and sv._COUNT_RE.search(label) and not sv._MONEY_RE.search(label) and not sv._PER_SHARE_LABEL_RE.search(label):
        return NUMBER  # "Buildings | 4,500": a count or an amount, and nothing says which
    if (_NEVER_MONEY.search(label) and not sv._MONEY_RE.search(label) or _TRAFFIC.search(label)) and not currencies(column):
        return NUMBER
    scaled = scaled and bool(source.declared or source.money(index) != OPEN_MONEY)
    told = scaled or bought or sv._MONEY_RE.search(label) or sv._PER_SHARE_LABEL_RE.search(label) or sv._PAID_RE.search(label) or sv._PRICE_LABEL_RE.search(label) \
        or currencies(column) or (barred and index is not None and source.priced(index)) \
        or (not barred and sv._MONEY_RE.search(" ".join(re.findall(r"[A-Za-z]+", line[number.end():number.end() + 60])[:4])))
    named = " ".join(re.findall(r"[A-Za-z]+", label)[-2:])
    if not barred and sv._COUNT_RE.search(named) and not sv._MONEY_RE.search(named) and not scaled:
        return NUMBER  # "paid seats 340k"
    noun = re.match(r"\s([A-Za-z]{2,})", line[number.end():])
    if noun and noun.group(1).lower() not in sv._PLAIN_WORD and not scaled and not sv._MONEY_RE.search(noun.group(1)):
        return NUMBER  # "210 kcal": it is said what they are, and it is not money
    if not barred and small and printed and not source.is_row(index if index is not None else -1):
        return NUMBER  # "not more than 3.00 to 1.00", "a 5-year loan": money this small is written with a sign
    if (claimed == USD and told) or ((sv._MONEY_RE.search(label) or bought) and not sv._VAGUE_LABEL_RE.search(label) and (scaled or claimed is None)):
        before = re.search(r"(?<![A-Za-z])([A-Za-z\u00c0-\u024f]{1,3})\s?$", line[:start])
        if before and before.group(1).lower() not in sv._PLAIN_WORD and not barred:
            return OPEN_MONEY  # "z\u0142 200 million": a mark that is not on any list here
        over = currencies(column)  # "2025 US$" over a column of a table in RMB
        return over.pop() if len(over) == 1 else source.money(index)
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
        if kinds & {_family("number cents"), _family("number pence")} and len(kinds) > 1:
            return None  # $500 million over 25 cents
        if len(kinds) == 2 and is_money(top) and (below == COUNT or below.startswith("number ")):
            return top  # dollars per person, per share, per tonne
        if len(kinds) > 1:
            return NUMBER if not any(is_money(u) or u in (PERCENT, POINTS) for u in units) or units[0] == COUNT else None
        return "number x" if kinds and NUMBER not in units else NUMBER
    rates = {PERCENT, _family(POINTS)}
    if NUMBER in units and kinds:
        # 700 less 12.5% is nothing; 4,500 less $12 may be money, but the document does not say so
        return None if kinds & rates or any(k.startswith("unit ") for k in kinds) else NUMBER
    if kinds == rates:  # 12.5% less 2.5 points is 10%
        return PERCENT if units[0] == PERCENT and operation != "average" and all(_family(u) != PERCENT for u in units[1:]) else None
    if (kinds == {PERCENT} and operation in ("difference", "remainder")):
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
_WRAP = r"[\s*_()\[\]\u00a0]*"
_BEFORE_PLACE = re.compile(rf"(?:{_SIGN}){_WRAP}$|(?:(?<=\s)|(?<=\()|^)[-\u2212]$|\b(?:negative|minus)\s*$", re.IGNORECASE)
_AFTER_PLACE = re.compile(
    rf"{_WRAP}-?(?:%|(?:{sv._SPELLED}|bn|bln|mn|mln|tn|trn|per\s?cent|pct|pounds?|{_WORD}|hundred|crs?|lacs?|mil|bil|bps?|basis[\s-]+points?|x|kgs?|mg|km|[kmg]wh?|[gmt]b|(?-i:{_CODES}|g|[mMbBkKT]))\b)", re.IGNORECASE)


# "Revenue (EUR billions)", "{value} (USD millions)": a unit in brackets that nothing checks.
_BRACKETED = re.compile(rf"\s*\((?:in\s+)?[^()]*(?:{_SIGN}|\b(?:{_WORD}|{sv._SPELLED}|bn|mn|bps|per\s?cent|(?-i:{_CODES}))\b|%)[^()]*\)", re.IGNORECASE)


def clean_label(label):
    """The model's name for a figure, without a unit in brackets: the figure shows its own."""
    return _BRACKETED.sub("", label).strip() or label if isinstance(label, str) else label


def adds_unit(before, after):
    """True if the words beside a figure's place add a currency, a size or a percent sign to it."""
    return bool(_BEFORE_PLACE.search(before) or _AFTER_PLACE.match(after) or _BRACKETED.match(after))


def clean_template(sentence, place="{value}"):
    """``sentence`` without a currency, size or percent word the model wrote next to the figure's place."""
    before, found, after = sentence.partition(place)
    if not found:
        return sentence
    before = _BEFORE_PLACE.sub("", before)
    after = _BRACKETED.sub("", after, count=1) if _BRACKETED.match(after) else after
    while _AFTER_PLACE.match(after):
        after = after[_AFTER_PLACE.match(after).end():]
    return before + place + after
