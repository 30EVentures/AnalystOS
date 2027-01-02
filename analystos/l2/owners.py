"""L2 - whose number is it? (Slice 161)

A quote can be real and its number right while the claim credits it to the wrong product: "Label
B's battery life is 8 hours", quoting the "Battery life: 8 hours" printed under Label A. This
module reads, from the document alone, what each number stands under - the heading of a block, a
table's row and column, a "Field: value" line, a name in its own sentence - and says when a claim
names a different one. The model's label and sentence are what is judged, never evidence.

Two kinds of name. An *item* (a product, a site, a company) must be the right one wherever the
claim puts it. A *field* (weight, revenue) has synonyms, so a claim is refused over one only when
it names another field of the same document and nothing of its own.

It answers only when the document does, and refuses only a claim that is plain. "Label A outsold
Label B, with 500" names both and could mean either, so it is judged by the quote and the number
as before; so is a claim about a number the document puts under no name.
"""

import re
from collections import Counter

from analystos.l2 import unclear
from analystos.l2.spoken import Spoken, has_it, is_place, leads_to
from analystos.l4.seal_verify import _digit_after, _digit_before, _numbers, _TRAILING_SCALE_RE, match_key
from analystos.l4.two_items import _OTHER_PERIOD_RE, period_token

LESS = "less|lower|lighter|fewer|smaller|shorter|cheaper"
MORE = "more|higher|heavier|greater|larger|bigger|longer|dearer"
_COMPARES = ("difference", "ratio", "growth_percent")
_MOST_NAMES = 80  # a list longer than this is data, not a set of things being compared

_MONEY_ROWS = frozenset((  # rows such as these make a list of measures, whatever the column is called
    "revenue revenues sales income profit loss earnings ebitda ebit margin cost costs expense expenses tax taxes assets liabilities equity "
    "cash debt depreciation amortization dividends capex").split())
_MEASURE_WORDS = _MONEY_ROWS | frozenset((
    "rate rates price prices weight size length width height margin growth headcount budget actual variance forecast revenue premium fee fees rent "
    "capacity output occupancy volume volumes distance duration score return returns yield share area amount balance limit deductible excess age "
    "time hours days employees staff customers users orders units visits enrollment enrolment attendance spend salary salaries overtime bonus rating "
    "mean median total average count calories fat sugar sugars protein sodium fibre fiber temperature speed power range life storage memory").split())
_MONTHS = frozenset("january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec".split())
_PERIOD_PART_RE = re.compile(r"\b(?:FY ?'?\d{2,4}|Q[1-4](?: ?'?\d{2,4})?|H[12](?: ?'?\d{2,4})?|(?:19|20)\d\d)\b[,:]?", re.IGNORECASE)
_WORD_RE = re.compile(r"[^\W_]+(?:[.&+/-][^\W_]+)*")
_FIELD_RE = re.compile(r"\s*(?:[-*\u2022\u00b7]\s*)?([^\W\d_][^:|=\t]{0,60}?)\s*(?:[:=\t]|\s[\u2013\u2014-]\s)\s*(\S.*)?$")
_SPACED_FIELD_RE = re.compile(r"\s*(?:[-*\u2022\u00b7]\s*)?([^\W\d_][^:|=\d]{1,40}?)\s+(?:[$\u20ac\u00a3\u00a5]\s?\d[\d,.]*\S*|\d(?:[\d,.]*\d)?\s?(?:%|[^\W\d_]\S*)(?:\s\S+)?)\s*$")
_LISTED_FIELD_RE = re.compile(r"(?:^\s*[:=\t\u2013\u2014-]|[,;])\s*([^\W\d_][^\d,;:|]{1,40}?)\s+[$\u20ac\u00a3\u00a5]?\d")
_VALUE_LINE_RE = re.compile(r"\s*[(\-$\u20ac\u00a3\u00a5]*\d")
_LETTERED_RE = re.compile(r"\b([A-Z][a-z]+|[A-Z]{2,})[ \u00a0-]([A-Z])\b(?!['\u2019]?[a-z])")
_NOT_LETTERED = frozenset("table figure fig note notes appendix exhibit schedule section part item annex page chapter form rule vitamin".split())
_NOT_ITEMS = frozenset((
    "total totals subtotal other others change changes result results outlook guidance summary overview highlights notes note budget "
    "actual forecast plan target average median source sources introduction background conclusion details description comments "
    "company group board bank management issuer borrower lender buyer seller parent registrant corporation fund partnership trust "
    "low high mean min max minimum maximum range score rank count share prior previous gaap reported adjusted yes no variance difference growth "
    "value values amount amounts unit units figure figures number data table contents quarter year month half period date").split())
_ITEM_HEADERS = frozenset((
    "product products item model name label brand company business region country segment division site store plant vendor supplier "
    "customer option device version variant sku fund entity plan tier package department team location city state office hotel branch "
    "channel category project contractor drug treatment arm bank school university hospital service client employee person asset property "
    "building facility warehouse market sector industry programme program course route airline portfolio security stock ticker holding "
    "candidate borrower tenant venue unit group class type system machine vehicle destination area district").split())
_TITLES = _ITEM_HEADERS | {"property", "location", "department", "team", "project", "plan"}
_FIELD_HEADERS = frozenset("kpi kpis indicator indicators endpoint endpoints outcome outcomes response responses question nutrient spec specs specification feature features metric metrics measure attribute property field characteristic parameter criterion criteria".split())
_CONTRAST_RE = re.compile(r"(?:\b(?:than|unlike|versus|vs|against|beside|besides|excluding|except|without|outside|minus|instead of|over|ahead of|behind|apart from|aside from)|\b(?:compared|relative|next|contrast|opposed)\s+(?:to|with))\.?\s+(?:the\s+|that\s+of\s+|for\s+|an?\s+|one\s+)*$", re.IGNORECASE)
_DIRECT_RE = re.compile(r"['\u2019]s?\s+(?:[^\s,;:]+\s+){0,3}$|\s*,?\s*\(?(?:which|whose|at)\b[^,;.]*$")  # "than Label B's 180 g", "than Label B, which weighs 180 g"
_JOINED_RE = re.compile(r"\s*(?:,|/|&|\+|,?\s*and|,?\s*or|plus)\s*(?:the\s+|both\s+|an?\s+|one\s+)?$", re.IGNORECASE)
# What follows a name that is not the one doing or having something: "outsold Label B, with 500".
_OBJECT_RE = re.compile(r"\s*$|(?:['\u2019]s?)?\s*(?:[,;:)(\u2013\u2014-]|(?:with|at|by|to|for|on|in|from|and|or|but|while|as|of|after|before|over|than)\b)", re.IGNORECASE)
_CLAUSE_START_RE = re.compile(r"(?:^|[.;:,(|\u2022*\u2013\u2014-]|\d[\d.,]*%?(?:\s*(?!(?:of|in|for|from|at|on|by|with|to|through|via|than|over|under|within|across)\b)[^\W\d_]\S*)?|\b(?:and|but|while|whereas|that|says|states|shows|lists|gives|so|if|because|where|when|whether|both|only))\s*(?:the\s+)?$", re.IGNORECASE)
_PREPOSED_RE = re.compile(r"\b(?:of|for|in|at|from)\s+(?:the\s+)?$", re.IGNORECASE)
_PREPS = "of|in|for|from|at|on|by|with|to|through|via|under|within|across"
_THEN_NAME = rf"[^\s(),;:]*(?:\s+(?!(?:{_PREPS}|and|or|than|that)\b)[^\W\d_][^\s,;:.()]*){{0,3}}(?:\s+(?:{_PREPS}|that)\s+(?:the\s+|an?\s+)?|\s*\(\s*)$"
_NAME_NEXT_RE = re.compile(_THEN_NAME, re.IGNORECASE)  # from a number to its name: "900 units of Product A", "900 (Product A)"
_TAKEN_RE = re.compile(r"(?:(?<![\w.,])(?!(?:19|20)\d\d\b)\d(?:[\d.,]*\d)?|\{+\w+\}+)" + _THEN_NAME, re.IGNORECASE)
_PRICED_RE = re.compile(r"\b(?:the|an?|its|their|our)\s+(?:[$\u20ac\u00a3\u00a5]?\d[\d.,]*\S*|\{+\w+\}+)\s+$", re.IGNORECASE)
_BRACKETED_RE = re.compile(r"\s*\(\s*[$\u20ac\u00a3\u00a5]?\s*$")  # "Product A (900 units)"
_ASIDE_RE = re.compile(r",?\s*(?:[^\W\d_]+\s+){0,2}(?:than|unlike|versus|vs|against|over|behind|ahead\s+of|compared\s+(?:to|with))\.?\s+(?:the\s+)?$", re.IGNORECASE)
_BREAK_RE = re.compile(r"[;:(\u2013\u2014]|,(?!\s*(?:and|but)\b)")
_TOTAL_RE = re.compile(r"\b(?:total|totals|subtotal|overall|combined|together|sum|altogether|consolidated|group|all)\b", re.IGNORECASE)
# The only words that may stand between a field's name and its number for the claim to be about that field.
_FIELD_GAP_RE = re.compile(r"(?:['\u2019]s|[\s,:()]|\b(?:is|was|were|are|of|for|in|at|to|as|a|an|the|just|only|about|around|stands|stood|came|comes|totall?ed|reached|hit|(?:rose|fell|grew|dropped)\s+to|listed|given|stated|q[1-4]|fy|year|quarter)\b|\d+)*", re.IGNORECASE)
_WITH_RE = re.compile(r"\b[A-Z][\w&.-]*\s+(?:and|&)\s+(?:the\s+|its\s+|their\s+)?$")
_WINDOW = 600  # characters either side of a number that can say whose it is
_AFTER_A_RE = re.compile(r"['\u2019]s\b|\s+(?:is|has|was|had|weighs|lasts|costs|runs|gives|lists|states|offers|and|or|vs|versus|to)\b|\s*(?:$|[,;:()|/])")
_ALL_OF_THEM_RE = re.compile(r"\b(?:both|each|every|all|either|neither|together|combined|respectively|other)\b", re.IGNORECASE)
_LISTED_RE = re.compile(r"\s*(?:(?:,|and|or|to|from|over|/|-|\u2013|\()\s*)*", re.IGNORECASE)
_ORDINARY = frozenset((
    "the a an and of for home best new old first last next great good big little top one two our your my all pure true real fresh simple smart "
    "super general national international united royal public open home free fast easy high low full general central main other more most "
    "american modern classic green blue red black white gold silver early late long short large small major minor prime premier core global").split())
_OPENS_RE = re.compile(r"(?:^|[.!?:;]\s+)$")
_DOES_RE = re.compile(r"['\u2019]s?\b|\s+(?:is|was|has|had|have|were|are|will|can|sold|sells|made|makes|earned|earns|lasts|lasted|weighs|weighed|costs|cost|holds|held|leads|led|"
                      r"gives|gave|offers|offered|lists|states|reached|reaches|posted|reported|brought|generated|grew|fell|rose|runs|ran|measures|carries|draws|delivers|delivered|"
                      r"returned|returns|gained|lost|added|adds|spent|spends|paid|pays|employs|charges|shipped|produced|took|takes|got|came|comes|stands|stood|accounts|accounted|"
                      r"contributed|contributes|bid|bids|asked|asks|quoted|needs|plus|versus|vs|minus|beat|beats|outsold|trails|trailed|and|or)\b|\s*(?:$|[&/+,:(\u2013\u2014{-])", re.IGNORECASE)
_KIN_RE = re.compile(r"\s+(?:sub-?segments?|segments|sub-?units|units|divisions|brands|lines|businesses|subsidiaries|entities|parts|family)\b", re.IGNORECASE)
_QUALIFIERS = {w[:5] for w in "total net gross adjusted reported overall consolidated annual quarterly current".split()}
_SMALL = frozenset("the and for per with from that this its was were are has had net total average".split())
_VALUE_RE = re.compile(r"\{value\}")
_FACT_RE = re.compile(r"\{\{(\d+)\}\}")


def _fold(name):
    return " ".join(w.lower() for w in _WORD_RE.findall(name))


def _content(name):
    return {w[:5] for w in _fold(name).split() if len(w) > 2 and w not in _SMALL}


def _is_period(name):
    token = period_token(name)
    if token and token[0].isalpha() and re.match(r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)", token, re.IGNORECASE):
        month = re.match(r"[^\W\d_]+", token).group(0).lower()
        if month not in _MONTHS and not re.search(r"\b(?:19|20)\d\d\b", token):
            token = None  # "Marlow 210" is not a day in March
    return bool(token or _OTHER_PERIOD_RE.search(name))


def _is_measure(name):
    """True if a name reads as something measured - "Occupancy (%)", "Average wait", "Price" - and not as a thing."""
    words = _WORD_RE.findall(re.sub(r"\([^)]*\)", "", name))
    return "(" in name or "%" in name or bool(words) and words[-1].lower() in _MEASURE_WORDS or any(len(w) > 3 and w.islower() for w in words[1:])


def _mostly_measures(names):
    return sum(map(_is_measure, names)) * 2 >= len(names) if names else False


def _is_total(name):
    words = _fold(name).split()
    return bool(words) and (words[0] in ("total", "totals", "subtotal", "overall", "consolidated", "combined") or words[-1] in ("total", "totals", "subtotal", "average"))


def _can_be_item(name):
    words = _fold(name).split()
    return bool(words) and len(name) <= 60 and not _is_period(name) and not all(w in _NOT_ITEMS or w.isdigit() for w in words) \
        and words[0] not in _NOT_LETTERED and not _is_total(name)


def _has_figure(line):
    """True for "Weight: 200 g" and a bare "200 g"; false for "Loan: Term Loan 2"."""
    return bool(_VALUE_LINE_RE.match(re.split(r"[:=\t|]", line, maxsplit=1)[-1]) or _SPACED_FIELD_RE.match(line) or re.search(r"[:\u2013\u2014-]\s*(?:[^\W\d_]+\.?\s+){0,3}[$\u20ac\u00a3\u00a5]?\d", line))


def _unique(names):
    seen = {}
    for name in names:
        seen.setdefault(_fold(name), " ".join(name.split()))
    seen.pop("", None)
    return list(seen.values())


def _differ_by_name(a, b):
    """"Label A" and "Label B": the same words but for some that stand in the same place."""
    a, b = _fold(a).split(), _fold(b).split()
    return len(a) == len(b) > 1 and a != b and bool(set(a) & set(b))


class _Axis:
    """Names of which a number stands under one: the products, or the fields, of one block or table."""

    def __init__(self, names, items, short=None, more=None):
        self.names, self.items = _unique(names), items
        words = {n: set(_fold(n).split()) for n in self.names}
        whole, self.named, self.aliases, self.sure_names = {}, {_fold(n): n for n in self.names}, {}, set()
        for name in self.names:
            plain = re.sub(r"\s*\([^)]*\)", "", name)  # "Output (GWh)"
            if _fold(plain) and sum(_fold(re.sub(r"\s*\([^)]*\)", "", n)) == _fold(plain) for n in self.names) == 1:
                self.named[_fold(plain)] = name
            else:
                plain = name
            whole[name] = r"[\s_&+/.,'\u2019()-]+".join(re.escape(w) for w in _WORD_RE.findall(plain))
            kind = set.intersection(*words.values()) if len(words) > 1 else set()  # the "plan" of "Starter plan", "Enterprise plan"
            proper = all(w[0].isupper() or w[0].isdigit() or len(w) < 4 or w in kind for w in _WORD_RE.findall(name))
            if short is None and items and proper and len(words[name]) > 1 and len(words) > 1:
                shared = set().union(*(w for n, w in words.items() if n != name))
                parts = _WORD_RE.findall(name)
                while parts and parts[-1].lower() in shared:
                    parts.pop()
                if len(parts) == 1 and len(_WORD_RE.findall(name)) > 1 and parts[0].lower() not in _ORDINARY:
                    self.sure_names.add(parts[0])
                if 1 < len(parts) < len(_WORD_RE.findall(name)):  # "Core Bond" for "Core Bond Fund"
                    self.aliases.setdefault(" ".join(parts), name)
                for word in _WORD_RE.findall(name):  # "B" for "Label B", "Heron" for "Heron X2"
                    if word.lower() not in shared and not word.isdigit() and word[0].isupper() and word.lower() not in _NOT_ITEMS | _ORDINARY:
                        self.aliases.setdefault(word, name)
            if short is not None and len(words[name]) > 1:  # read from running text: its own short names, and a telling first word
                first = _WORD_RE.findall(name)[0]
                if len(first) > 2 and first[0].isupper() and first.lower() not in _ORDINARY | _NOT_ITEMS and not any(first.lower() in w for n, w in words.items() if n != name):
                    self.sure_names.add(first)
                    self.aliases.setdefault(first, name)
        self.aliases.update({s: n for s, n in {**(short or {}), **(more or {})}.items() if _fold(s) not in self.named})
        self.sure_names.update(more or {})
        self.lower = {n for n in self.names if n.islower()} if short is not None else set()  # "mid-market"
        names = "|".join(sorted(whole.values(), key=len, reverse=True))
        short = "|".join(re.escape(a) for a in sorted(self.aliases, key=len, reverse=True))
        self.pattern = re.compile(rf"(?<![^\W_])(?:(?i:{names}){'|' + short if short else ''})(?![^\W_])") if names else None

    def mentions(self, text):
        """``(start, end, name)`` for every name in ``text``, the longest where two overlap."""
        found = []
        for m in self.pattern.finditer(text) if self.pattern else ():
            said = m.group(0)
            name = self.named.get(_fold(said))
            if name is None:
                name = self.aliases.get(said)
                if name is None or said in ("A", "I") and not _AFTER_A_RE.match(text, m.end()):
                    continue  # "A 200 g pack"
                if len(said) > 1 and " " not in said and said not in self.sure_names and _OPENS_RE.search(text[max(0, m.start() - 4):m.start()]) and not _DOES_RE.match(text, m.end()):
                    continue  # "Home sales": any word has a capital there, so only "Heron lasts" is the Heron
            elif self.items and " " not in said and name not in self.lower and not any(w[0].isupper() or w[0].isdigit() for w in _WORD_RE.findall(said)):
                continue  # "the heron" is a bird; "Heron" is the product
            if not re.search(r"\bnon[ -]$", text[max(0, m.start() - 5):m.start()], re.IGNORECASE):  # "Non-Cloud revenue"
                found.append((m.start(), m.end(), name))
        return found

    def names_any(self, text, own):
        """True if ``text`` names one of ``own`` even loosely: "the bank" for "Acme Bank"."""
        if any(m[2] in own for m in self.mentions(text)):
            return True
        said = {w[:4] for w in _fold(text).split() if len(w) > 3 and w.isalpha()}
        for name in own:
            others = set().union(set(), *(_fold(n).split() for n in self.names if n not in own))
            if any(w[:4] in said for w in _fold(name).split() if len(w) > 3 and w.isalpha() and w not in others):
                return True
        return False

    def credits(self, text, at):
        """``(names, sure)``: who ``text`` gives the number at ``at`` to. Sure only when the name is
        plainly the one that has it: "Label B lasts 8 hours", not "Label B lost to Label A, with 8"."""
        text, at = text[max(0, at - _WINDOW):at + _WINDOW], min(at, _WINDOW)
        priced = self._priced(text, at)
        if priced:
            return priced, True
        contrast, usual = [], []
        lead_of, end = {}, 0
        for m in self.mentions(text):
            # what leads up to a name, from the name before it: the "14" of "AeroBook 14 trails" is no figure
            lead_of[m] = "\0" * bool(end or m[0] > 80) + text[max(end, m[0] - 80):m[0]]
            end = m[1]
            if m[1] <= at and _BRACKETED_RE.fullmatch(text[m[1]:at]):
                return {m[2]}, True
            if m[1] <= at and _CONTRAST_RE.search(text[max(0, m[0] - 40):m[0]]) and has_it(text[m[1]:at]) and re.search(r"\d|\{\{", text[:m[0]]):
                return {m[2]}, True  # "with 13.6, ahead of Mirabel on 12.3"
            if m[1] <= at and (_TAKEN_RE.search(lead_of[m]) or _PRICED_RE.search(lead_of[m])) and not _DIRECT_RE.match(text[m[1]:at]):
                continue  # "500 in Cloud and ...": that name has its number already
            aside = _CONTRAST_RE.search(text[max(0, m[0] - 40):m[0]]) and not (m[1] <= at and _DIRECT_RE.match(text[m[1]:at]))
            (contrast if aside else usual).append(m)
        blocked, k = False, len(usual) - 1
        while k >= 0:
            if usual[k][1] > at:
                k -= 1
                continue
            last = first = usual[k]
            group = {last[2]}
            while k and _JOINED_RE.fullmatch(text[usual[k - 1][1]:first[0]]):
                k -= 1
                first = usual[k]
                group.add(first[2])
            tail, lead = text[last[1]:at], lead_of[first]
            starts = bool(_CLAUSE_START_RE.search(lead)) and not blocked
            if starts or _PREPOSED_RE.search(lead) or not _OBJECT_RE.match(tail):
                alone = not any(m[0] < first[0] for m in usual)  # "switching from A to B would cut the price from 12"
                return group, not blocked and (starts or alone and not _OBJECT_RE.match(tail)) and not _BREAK_RE.search(self._without(contrast, text, last[1], at))
            blocked, k = True, k - 1
        for m in usual:
            if m[0] >= at:
                after = self.after(text, at)
                return (after or {m[2]}, bool(after)) if not blocked else (set(), False)
        return set(), False

    def _priced(self, text, at):
        """"The $199 Studio": a number between "the" and the name."""
        if not re.search(r"\b(?:the|an?|its|their|our)\s+[$\u20ac\u00a3\u00a5]?$", text[:at], re.IGNORECASE):
            return set()
        m = next((m for m in self.mentions(text[:at + _WINDOW]) if m[0] >= at), None)
        return {m[2]} if m and re.fullmatch(r"[^\s(),;:]+\s+", text[at:m[0]]) else set()

    def after(self, text, at):
        """The names straight after a number: "900 units of Product A and Product B"."""
        names, last = set(), None
        for m in self.mentions(text[:at + 2 * _WINDOW]):
            if m[0] >= at:
                if not (_NAME_NEXT_RE.fullmatch(text[at:m[0]]) if last is None else _JOINED_RE.fullmatch(text[last:m[0]])):
                    break
                names.add(m[2])
                last = m[1]
        return names

    @staticmethod
    def _without(contrast, text, start, end):
        """``text[start:end]`` less its asides: "weighs 180 g, less than Label A, and lasts"."""
        parts = []
        for m in contrast:
            if start <= m[0] and m[1] <= end:
                parts.append(_ASIDE_RE.sub(" ", text[start:m[0]]))
                start = m[1] + len(re.match(r"\s*,?", text[m[1]:end]).group(0))
        return " ".join(parts + [text[start:end]])


class _Place:
    """What one printed number stands under: ``(axis, own names)`` pairs, and every item its line names."""

    def __init__(self, stands, nearby=(), total=False, rows=(), spoken=None, one_of=None):
        self.one_of = one_of
        self.rows, self.spoken = rows, spoken or {}
        self.nearby = frozenset(nearby)
        self.stands = [(axis, frozenset(own)) for axis, own in stands if own and len(axis.names) > 1]
        self.total = total and not any(axis.items for axis, _ in self.stands)


class Owners:
    def __init__(self, document_text):
        self.text = str(document_text or "")
        self.starts, self.lines, at = [], [], 0
        for line in self.text.split("\n"):
            self.starts.append(at)
            self.lines.append(line)
            at += len(line) + 1
        self.key, self.map = _folded(self.text)
        self._tables()
        self._blocks()
        self._places = {}
        self.spoken = Spoken(self.text, self.lines, self.starts, _can_be_item, _MEASURE_WORDS, _MOST_NAMES, self.items.names)
        self.groups = [_Axis(names, True, self.spoken.short[k]) for k, names in enumerate(self.spoken.groups)]
        self.everyone = _Axis(self.spoken.names, True, self.spoken.also)
        self.one_of, left = unclear.read(self.spoken, self.items)  # Slice 163
        for at, name in left.items():  # "Bracken Farm pays 14 pounds, the other grower 11": of two, the 11 is the second's
            for k in list(self.spoken.owners.get(at, ())):
                rest = [n for n in self.spoken.groups[k] if self.spoken._whole(self.spoken._key(n)) != name]
                if len(rest) == 1 and len(self.spoken.groups[k]) == 2:
                    self.spoken.owners[at][k] = (frozenset(rest), frozenset())
                elif len(rest) < len(self.spoken.groups[k]):
                    del self.spoken.owners[at][k]

    # --- the document's own structure ---

    def _tables(self):
        self.table_at, self.plain, tables, i = {}, {}, [], 0
        while i < len(self.lines):
            j = i
            while j < len(self.lines) and "|" in self.lines[j] and self.lines[j].count("|") == self.lines[i].count("|") \
                    and not (j > i and self._opens_table(self.lines[j])):
                j += 1
            plain = [self._plain_field(line) for line in self.lines[i:j]]
            if plain[:1] and plain[0] and sum(map(bool, plain)) * 2 > len(plain):  # "Year built | 1998" may be among them
                plain = [name or self.lines[i + k].split("|")[0].strip() for k, name in enumerate(plain)]
            if plain and all(plain):
                self.plain.update(zip(range(i, j), plain))
            elif j - i >= 2:
                tables.append((i, [[c.strip() for c in line.split("|")] for line in self.lines[i:j]]))
            i = max(j, i + 1)
        self.table_items = []
        self.row_names = Counter(_fold(r[0]) for _, rows in tables for r in rows if r[0] and any(re.search(r"\d", c) for c in r[1:]))
        last = head = None
        for start, rows in tables:
            gap = [line for line in self.lines[last:start] if line.strip()] if head else []
            near = head and len(head) == len(rows[0]) and len(gap) == 1 and gap[0].strip().endswith(":")
            head, last = self._table(start, rows, head if near else None), start + len(rows)

    @staticmethod
    def _plain_field(line):
        """The field of an "Asking price | $2,350,000" line: two cells and no header above them."""
        cells = [c.strip() for c in line.split("|")]
        if len(cells) == 2 and re.search(r"[^\W\d_]", cells[0]) and _VALUE_LINE_RE.match(cells[1]) and not _is_period(cells[0]) and not _is_period(cells[1]):
            return cells[0]
        return None

    @staticmethod
    def _opens_table(line):
        """A second header row, "Segment | Revenue | Profit", straight after another table."""
        cells = [c.strip() for c in line.split("|")]
        return all(cells) and not re.search(r"\d", line) and _fold(cells[0]).split()[-1:] and _fold(cells[0]).split()[-1] in _ITEM_HEADERS | _FIELD_HEADERS

    def _table(self, start, rows, inherited=None):
        head, body = rows[0], rows[1:]
        if head[0] and any(head[1:]) and all(_VALUE_LINE_RE.match(c) and not _is_period(c) and not re.search(r"[^\W\d_]{3,}", c) for c in head[1:] if c):  # no header of its own: rows under a "Net sales:" line
            head, body, headless = inherited or [""] * len(head), rows, True
        else:
            headless = False
        numeric = [sum(bool(re.search(r"\d", r[c])) for r in body) * 2 > sum(bool(r[c]) for r in body) for c in range(len(head))]
        first = next((c for c, n in enumerate(numeric) if n), len(head))
        corner = _fold(head[0]).split()[-1:]
        columns = [" ".join(_PERIOD_PART_RE.sub(" ", h).split()) for h in head[max(first, 1):]]
        timed = columns != [" ".join(h.split()) for h in head[max(first, 1):]] or any(_is_period(h) for h in head[max(first, 1):])
        columns = _unique(h for h in columns if h and not _is_total(h) and not _is_period(h))
        named_columns = len(columns) > 1
        filled = [r[0] for r in body if r[0] and any(re.search(r"\d", c) for c in r[1:]) and not _is_total(r[0]) and not _is_period(r[0])]
        measures = any(_fold(n).split()[-1:] and _fold(n).split()[-1] in _MONEY_ROWS for n in filled) or \
            _mostly_measures(filled) and not (corner and corner[0] in _ITEM_HEADERS - {"item"})  # "Office supplies" under "Product"
        by_field = bool(corner) and corner[0] in _FIELD_HEADERS
        rows_are_items = len(filled) > 1 and not measures and not by_field and (
            bool(corner) or _mostly_measures(columns) or any(self.row_names[_fold(n)] > 1 for n in filled))
        columns_are_items = named_columns and not timed and not rows_are_items and all(_can_be_item(h) for h in columns) and not _mostly_measures(columns) and (
            by_field or measures or all(_differ_by_name(columns[0], h) for h in columns[1:]) or self._units_by_row(body, first))
        axes = {}  # text column -> its axis
        for c in range(max(first, 1)):
            names = [r[c] for r in body if r[c] and re.search(r"[^\W\d_]", r[c]) and not _is_period(r[c])]
            names = _unique(names)
            if 1 < len(names) <= _MOST_NAMES:
                title = _fold(head[c]).split()
                if c == 0:
                    names = [n for n in names if n in {" ".join(f.split()) for f in filled}] or names
                items = rows_are_items if c == 0 else bool(title) and title[-1] in _ITEM_HEADERS
                items = items or c == 0 and not columns_are_items and all(_differ_by_name(names[0], n) for n in names[1:])
                axes[c] = _Axis(names, items)
                if items:
                    axes[c] = _Axis([n for n in names if not _is_total(n)], True)
                    self.table_items += [n for n in names if _can_be_item(n)]
        across = _Axis(columns, columns_are_items) if named_columns and len(columns) <= _MOST_NAMES else None
        if across and columns_are_items:
            self.table_items += columns
        for r, row in enumerate(rows):
            self.table_at[start + r] = (row if r or headless else None, head, axes, across)
        return head

    @staticmethod
    def _units_by_row(body, first):
        """True if a row's cells share a unit and the rows differ: "Weight | 200 g | 180 g" over
        "Battery | 8 hours | 10 hours" has a product in each column."""
        units = [{re.sub(r"[\d,.\s()-]", "", c).lower() for c in row[max(first, 1):] if re.search(r"\d", c)} for row in body]
        units = [u for u in units if u]
        return len(units) > 1 and all(len(u) == 1 for u in units) and len(set().union(*units)) > 1

    def _heading(self, i):
        line = self.lines[i].strip().strip("#*_ ").rstrip(":")
        if not line or len(line) > 60 or "|" in line or ":" in line or len(line.split()) > 8 or line[-1] in ".;,!?" or not line[0].isalnum():
            return None
        if line[0].isdigit() and not re.match(r"\d+[A-Za-z]", line) or re.search(r"[$\u20ac\u00a3%]", line) or _SPACED_FIELD_RE.match(line):
            return None
        return line

    def _next(self, i):
        return next((j for j in range(i + 1, len(self.lines)) if self.lines[j].strip()), None)

    def _field(self, i):
        """The field a "Weight: 200 g" line states, or that a lone "Weight:" gives the next line."""
        if "|" in self.lines[i]:
            return self.plain.get(i)
        m = _FIELD_RE.match(self.lines[i])
        if m and m.group(2) and re.search(r"[^\W_]", m.group(2)):
            return m.group(1).strip()
        if m and ":" in self.lines[i] and not m.group(2):
            j = self._next(i)
            if j is not None and _VALUE_LINE_RE.match(self.lines[j]):
                return m.group(1).strip()
            return None
        m = _SPACED_FIELD_RE.match(self.lines[i])
        return m.group(1).strip() if m else None

    def _blocks(self):
        fields = [self._field(i) for i in range(len(self.lines))]
        heads = [None if fields[i] else self._heading(i) for i in range(len(self.lines))]
        for i, line in enumerate(self.lines):
            if not heads[i] and not fields[i] and re.fullmatch(r"\s*\d+ [A-Z][a-z]+(?: [A-Z][a-z]+){1,4}\s*", line) and self._next(i) is not None and fields[self._next(i)]:
                heads[i] = line.strip()  # "14 Dockside Road"
        titled = {}
        for i, field in enumerate(fields):
            if field and ":" in self.lines[i]:
                name = self.lines[i].split(":", 1)[1].strip()
                if _can_be_item(name) and not re.fullmatch(r"[\d\W]*\d.*[%$]?", name) and len(name.split()) <= 8 and name[-1] not in ".;,":
                    titled.setdefault(_fold(field), {})[i] = name
        repeats = Counter(_fold(f) for f in fields if f)
        opener = next((_fold(f) for f in fields if f and repeats[_fold(f)] > 1), None)
        titled = {k: lines for k, lines in titled.items() if k == opener or k.split() and k.split()[-1] in _TITLES}
        titled = {i: n for lines in titled.values() if len(_unique(lines.values())) > 1 for i, n in lines.items()}
        for i, name in titled.items():  # "Product: Maple" opens Maple's block
            fields[i], heads[i] = None, name
        blocks = {}  # heading line -> the fields right under it
        current = None
        for i, line in enumerate(self.lines):
            if not line.strip():
                continue
            if heads[i] and not (i and _VALUE_LINE_RE.match(line) and " " not in heads[i]):
                current = i if _can_be_item(heads[i]) else None
                if current is not None:
                    blocks[current] = set()
            elif fields[i] and current is not None:
                blocks[current].add(_fold(fields[i]))
        items = list(titled.values())
        for i, mine in blocks.items():
            for j, theirs in blocks.items():
                if _fold(heads[i]) != _fold(heads[j]) and (mine & theirs or (mine or theirs) and _differ_by_name(heads[i], heads[j])):
                    items.append(heads[i])
                    break
            if len(blocks) > 400:
                break
        # "North America" and "Europe", each over a "Tractors" of its own
        lines = [i for i, line in enumerate(self.lines) if line.strip()]
        parents, self.parents = {}, set()
        for i, j in zip(lines, lines[1:]):
            if heads[i] and heads[j] and _can_be_item(heads[i]):
                parents.setdefault(_fold(heads[j]), []).append(heads[i])
        for names in parents.values():
            if len(_unique(names)) > 1:
                items += names
                self.parents.update(names)
        # "Label A: weight 200 g, battery 8 hours" - a name, not a field, before the colon.
        lettered = {}
        for m in _LETTERED_RE.finditer(self.text):
            if m.group(1).lower() not in _NOT_LETTERED:
                lettered.setdefault(m.group(1).lower(), {}).setdefault(m.group(2), f"{m.group(1)} {m.group(2)}")
        for names in lettered.values():
            if len(names) > 1:
                items += names.values()
        items += self._listed_items(fields)
        items = _unique(items + self.table_items)
        self.items = _Axis(items[:_MOST_NAMES] if len(items) <= _MOST_NAMES else [], True)
        known = {_fold(n): n for n in self.items.names}
        repeated = {}
        for i, h in enumerate(heads):
            if h:
                repeated[_fold(h)] = repeated.get(_fold(h), 0) + 1
        self.block_of, self.field_of, owner, parent, field = {}, {}, (), (), None
        shared = {f for i, mine in blocks.items() for j, theirs in blocks.items() if i < j for f in mine & theirs} if len(blocks) <= 400 else set()
        spaced = begun = ended = False  # blank line under the heading; a field seen; blank line after it
        for i, line in enumerate(self.lines):
            if not line.strip():
                spaced, ended = spaced or not begun, begun
                continue
            if heads[i] and not re.match(r"Table \d+:?$", line.strip()):
                name = known.get(_fold(heads[i]))
                once = repeated[_fold(heads[i])] < 2
                if once:
                    owner = parent = (name,) if name else ()
                elif name:
                    owner = (*parent, name)
                if name:
                    spaced, begun, ended = False, False, False
                field = None
                continue
            if fields[i]:
                field = fields[i] if _fold(fields[i]) not in known else None
                mine = not _is_total(fields[i]) and (not ended or spaced or _fold(fields[i]) in shared)
            elif field and _VALUE_LINE_RE.match(line):
                mine = True
            else:  # prose or a table: only what follows the heading, or plainly goes on about it
                field = None
                mine = not ended and (not begun or bool(re.match(r"\s*(?:[-*\u2022\u00b7]|It\b|Its\b)", line)))
            if "|" not in line or i in self.plain:
                begun = True
            if owner and mine and not _ALL_OF_THEM_RE.search(line):
                self.block_of[i] = owner
            if field and (i in self.plain or re.search(r"\d", line) or _VALUE_LINE_RE.match(line)) and _has_figure(line) and not (_is_total(field) and len(_fold(field).split()) == 1):  # "Total: 800" does not say of what
                self.field_of[i] = field
        names = _unique(self.field_of.values())
        if len(names) > _MOST_NAMES:
            names = _unique(f for i, f in self.field_of.items() if i in self.block_of)
        self.fields = _Axis(names if len(names) <= _MOST_NAMES else [], False)

    def _listed_items(self, fields):
        """"Kestrel: weight 200 g, range 90 km" over "Heron: weight 180 g": names, not fields, before the colon."""
        by_field = {}
        for i, name in enumerate(fields):
            if name and _can_be_item(name):
                rest = self.lines[i].split(name, 1)[1]
                for field in _LISTED_FIELD_RE.findall(rest[:2000]):
                    by_field.setdefault(_fold(field), []).append(name)
        return _unique(n for names in by_field.values() if len(_unique(names)) > 1 for n in names)

    # --- where a quoted number stands ---

    def _line(self, at):
        low, high = 0, len(self.starts)
        while high - low > 1:
            mid = (low + high) // 2
            low, high = (mid, high) if self.starts[mid] <= at else (low, mid)
        return low

    def places(self, citation, value=None):
        """A ``_Place`` for every spot in the document the citation could have been copied from."""
        cached = self._places.get((citation, value))
        if cached is None:
            spots = set()
            for start, end in self._found(citation):
                spots |= self._number_spots(start, end, value)
            cached = self._places[citation, value] = [self._place(at) for at in sorted(spots)]
        return cached

    def _found(self, citation):
        key = match_key(str(citation or ""))
        for k in (key, _TRAILING_SCALE_RE.sub("", key).strip()):
            out, start = [], 0
            while k:
                i = self.key.find(k, start)
                if i < 0 or len(out) >= 500:
                    break
                j = i + len(k)
                if not (k[0].isdigit() and _digit_before(self.key, i)) and not (k[-1].isdigit() and _digit_after(self.key, j)):
                    out.append((self.map[i], self.map[j - 1] + 1))
                start = i + 1
            if out:
                return out
        return []

    def _number_spots(self, start, end, value):
        """Where in the quoted span the claimed number is: a quoted table row has several."""
        text, spots, first = self.text[start:end], set(), None
        for number in _numbers(text):
            offset = start + number.start(2)
            first = offset if first is None else first
            if value is None or number.value is None:
                continue
            printed = float(number.group(2).replace(",", ""))  # "5.2 m" is read as millions, and is 5.2 as a length
            for size in (printed, *(abs(number.value) * k for k in (1, 1e3, 1e5, 1e6, 1e7, 1e9, 1e12))):
                if abs(size - abs(value)) <= 1e-6 * max(1.0, abs(value)):
                    spots.add(offset)
        return spots or {start if first is None else first}

    def _place(self, at):
        i = self._line(at)
        line, inside = self.lines[i], at - self.starts[i]
        stands = []
        block = self.block_of.get(i)
        if i in self.table_at:
            row, head, axes, across = self.table_at[i]
            c = line[:inside].count("|")
            if row is not None:
                stands += [(axis, [row[k]]) for k, axis in axes.items() if k != c and row[k] and _fold(row[k]) in map(_fold, axis.names)]
                column = " ".join(_PERIOD_PART_RE.sub(" ", head[c]).split()) if c < len(head) else ""
                if across and _fold(column) in map(_fold, across.names):
                    stands.append((across, [n for n in across.names if _fold(n) == _fold(column)]))
            named = self._as_items([n for axis, own in stands if axis.items for n in own])
            stands.append((self.items, named + list(block or ())))
            total = row is not None and (any(_is_total(row[k]) for k in axes if k != c) or c < len(head) and _is_total(head[c]))
            rows = [row[k] for k in axes if k != c and row[k]] if row is not None else []
            return _Place([] if total else stands, {m[2] for m in self.items.mentions(line[:4 * _WINDOW])}, total, rows)
        low = max(0, inside - _WINDOW)
        begin = max((low + m.end() for m in re.finditer(r"[.!?]\s+", line[low:inside])), default=low)
        stop = re.compile(r"[.!?](?:\s|$)").search(line, inside, inside + _WINDOW)
        text = line[begin:stop.start() if stop else inside + _WINDOW]
        named = {m[2] for m in self.items.mentions(text)}
        stands.append((self.items, self._told(text, inside - begin, named) if named else block or ()))
        if i in self.field_of:
            told = [m for m in self.fields.mentions(line[low:inside]) if re.match(r"\s*(?:[:=\t]|[\u2013\u2014-]\s|$)", line[low + m[1]:inside]) or low + m[0] == len(line) - len(line.lstrip())]
            stands.append((self.fields, [told[-1][2]] if told else [self.field_of[i]]))
        digit = re.compile(r"\d").search(self.text, at, at + 4)
        return _Place(stands, named, spoken=self.spoken.owners.get(digit.start()) if digit else None, one_of=self.one_of.get(digit.start()) if digit else None)

    def _every_name(self, text):
        return sorted(m for axis in (self.items, *self.groups) for m in axis.mentions(text))

    def _told(self, text, at, named):
        """Who a sentence of the document gives a number to, when it is plain; otherwise nobody."""
        before, sure = self.items.credits(text, at)
        after = self.items.after(text, at)
        if after:
            return after if not sure or before == after else ()
        if sure or len(named) == 1:
            return before if sure else named
        spoken = [m for m in self.items.mentions(text) if m[1] <= at]
        # "Label A: weight 200 g, battery life 8 hours" - each name opens its own stretch
        return {spoken[-1][2]} if spoken and _CLAUSE_START_RE.search(text[max(0, spoken[-1][0] - 60):spoken[-1][0]]) else ()

    def _as_items(self, names):
        known = {_fold(n): n for n in self.items.names}
        return [known[_fold(n)] for n in names if _fold(n) in known]

    # --- judging a claim ---

    def problem(self, segment):
        """Why a verified segment credits its number to the wrong name, or ``None``."""
        label, sentence, value = str(segment.get("label") or ""), str(segment.get("sentence") or ""), segment.get("value")
        if segment.get("type") == "quote":
            return self.quote_problem(label, sentence, segment.get("citation"), value)
        if segment.get("type") == "computed":
            return self.computed_problem(label, sentence, segment.get("citation") or [], segment.get("operands") or [], segment.get("operation"))
        return None

    def unclear(self, segment):
        """The names a verified segment's number could be for, when the document gives it to "one" of them and
        the segment says which; otherwise ``()``. The claim may be true, so this is not a ``problem``."""
        at = _VALUE_RE.search(str(segment.get("sentence") or ""))
        return self._unclear(segment, [(str(segment.get("label") or ""), None)] + ([(str(segment["sentence"]), at.start())] if at else []))

    def _unclear(self, segment, texts):
        if segment.get("value") is None or not self.one_of:
            return ()
        pairs = [(segment.get("citation"), segment["value"])] if segment.get("type") == "quote" else \
            zip(segment.get("citation") or [], segment.get("operands") or []) if segment.get("type") == "computed" else ()
        for citation, value in pairs:
            names = self._could_be(citation, value)
            axis = self._any_of(names)
            for text, at in texts if names else ():
                if at is not None and at > _WINDOW:
                    text, at = text[at - _WINDOW:], _WINDOW
                text = text[:2 * _WINDOW]
                said = self._label_names(axis, text) if at is None else axis.credits(text, at)[0]
                if said and said != set(names):
                    return names
        return ()

    def _any_of(self, names):
        """An axis of just these names, which also knows their short forms: "Holm" for "Anders Holm"."""
        words, more = {n: set(self.spoken._key(n).split()) for n in names}, {}
        for key, form in self.spoken.known.items():
            whose = [n for n in names if set(key.split()) <= words[n]]
            if len(whose) == 1 and form != whose[0]:
                more[form] = whose[0]
        return _Axis(names, True, more=more)

    def _could_be(self, citation, value):
        """The names one printed number could be for, unless the same number stands with one of them elsewhere."""
        found = {place.one_of for place in self.places(citation, value)}
        if len(found) != 1 or None in found:
            return ()
        names, printed = found.pop()
        axis = self._any_of(names)
        number = re.match(r"[^\s\d]*\d(?:[\d,.]*\d)?", printed)
        bare = [] if not number or number.group(0) == printed else [  # "the Helio Nine stores 13."
            (a, b) for a, b in self._found(number.group(0)) if re.match(r"\s*(?:$|[.,;:)](?!\d)|(?:and|while|but|whereas)\b)", self.text[b:b + 12])]
        for start, end in [*self._found(printed), *bare]:
            for at in self._number_spots(start, end, value):
                place, i = self._place(at), self._line(at)
                line, inside = self.lines[i], at - self.starts[i]
                begin = max((m.end() for m in re.finditer(r"[.!?]\s+", line[:inside])), default=0)
                stop = re.compile(r"[.!?](?:\s|$)").search(line, inside)
                own = set().union(*(own for a, own in place.stands if a.items), *(who for who, _ in (place.spoken or {}).values()))
                if not place.one_of and (own & set(names) or axis.mentions(line[begin:stop.start() if stop else len(line)])):
                    return ()
        return names

    def quote_problem(self, label, sentence, citation, value):
        label, at = label[:_WINDOW], _VALUE_RE.search(sentence)
        if at and at.start() > _WINDOW:
            sentence, at = sentence[at.start() - _WINDOW:][:2 * _WINDOW], _VALUE_RE.search(sentence, _WINDOW)
            at = _VALUE_RE.search(sentence, _WINDOW)
        texts = [(label, None)] + ([(sentence, at.start())] if at else [])
        return self._first_problem(texts, self.places(citation, value))

    def _first_problem(self, texts, places):
        return self._structure_problem(texts, places) or self._spoken_problem(texts, places)

    def _spoken_problem(self, texts, places):
        """The same for names that only sentences give. Every place the number could be from must be another's,
        and a name its sentence mentions without a number of its own may have a share in it."""
        for k, axis in enumerate(self.groups):
            problem = None
            for place in places:
                own, beside = place.spoken.get(k, ((), ()))
                problem = next((f"credits it to {_list(said)}, but the document gives it for {_list(own)}" for text, at in texts if own
                                for said, sure in [(self._label_names(axis, text), False) if at is None else self._said_of(axis, text, at)]
                                if said and not said & (own | beside) and self._plainly(axis, text, own, sure, at)), None)
                if not problem:
                    break
            if problem:
                return problem
        return None

    @staticmethod
    def _plainly(axis, text, own, sure, at):
        """The text credits another name. If it names the owner too, the owner must be there only to be compared
        ("more than Granite") or with a figure of its own."""
        if not axis.names_any(text, own):
            return True
        mine = [m for m in axis.mentions(text) if m[2] in own]
        if at is None or not sure or not mine:
            return False
        for m in mine:
            after = min((n[0] for n in axis.mentions(text) if n[0] >= m[1]), default=len(text))
            before = re.search(r"(?:\{+\w+\}+|\d[\d.,]*)([^{}\d]*)$", text[:m[0]])
            if not (_CONTRAST_RE.search(text[max(0, m[0] - 40):m[0]]) or re.search(r"\b(?:like|as)\s+(?:the\s+)?$", text[:m[0]]) or re.search(r"\{\{\d", text[m[1]:after]) or before and leads_to(before.group(1))):
                return False
        return True

    def _said_of(self, axis, text, at):
        """``_said_in``, unless a name that is not compared with these stands nearer to the number."""
        said, sure = self._said_in(axis, text, at)
        if said:
            named = [m for m in self.everyone.mentions(text) if m[2] not in axis.names and not is_place(text[max(0, m[0] - 12):m[0]])]
            mine = [m for m in axis.mentions(text) if m[2] in said]
            stop = at + len(re.match(r"(?:\{+\w+\}+)?", text[at:]).group(0))
            if any(_WITH_RE.search(text[:m[0]]) and not axis.mentions(_WITH_RE.search(text[:m[0]]).group(0)) for m in mine):
                return set(), False  # "the Voltaic and Daehan plant": theirs together
            if any(m[1] <= at and m[0] > max((n[0] for n in mine if n[1] <= at), default=-1) or m[0] >= stop and leads_to(text[stop:m[0]]) for m in named):
                return set(), False
        return said, sure

    @staticmethod
    def _said_in(axis, text, at):
        """``credits`` for names that only sentences give: a name right behind the number has it ("the decline to 40
        in Desktop"), and one further on without a link to it is only mentioned ("40, twice that of the Customer")."""
        mark = re.match(r"\{+\w+\}+", text[at:])
        stop = at + (mark.end() if mark else 0)
        behind = next((m for m in axis.mentions(text[:stop + _WINDOW]) if m[0] >= stop), None)
        if behind and leads_to(text[stop:behind[0]]):
            figures = [m for m in re.finditer(r"\{+\w+\}+|(?<!\w)\d[\d.,]*", text[:at])]
            before = [m for m in axis.mentions(text) if m[1] <= at]
            taken = before and (figures and figures[-1].start() >= before[-1][1] or any(f.end() <= before[-1][0] and leads_to(text[f.end():before[-1][0]]) for f in figures[-1:]))
            return {behind[2]}, bool(not before or taken)
        last = next((m for m in reversed(axis.mentions(text)) if m[1] <= at), None)
        if last and has_it(text[last[1]:at]):
            return {last[2]}, True  # "ahead of Ridewell with 27"
        said, sure = axis.credits(text, at)
        return (said, sure) if sure or any(m[1] <= at for m in axis.mentions(text)) else (set(), False)

    def _structure_problem(self, texts, places):
        """``None`` if any place the number could come from fits every text. A place that names no
        item ("the longest battery life is 8 hours") is no evidence that it is the claimed one's,
        when another place says whose it is."""
        said = {n for text, at in texts for n in (self._label_names(self.items, text) if at is None else self.items.credits(text, at)[0])}
        problem = wrong_item = None
        silent = False
        for place in places:
            mine, is_item = next((p for text, at in texts for p in [self._clash(text, at, place)] if p), (None, False))
            if mine is None:
                if place.total or any(axis.items for axis, _ in place.stands) or said & place.nearby or \
                        any(re.search(rf"(?<!\w){re.escape(r)}(?!\w)", text) for r in place.rows for text, _ in texts):
                    return None
                silent = True
            problem = problem or mine
            wrong_item = wrong_item or (mine if is_item else None)
        return wrong_item if silent else problem

    def _clash(self, text, at, place):
        if place.total:
            said = self._label_names(self.items, text) if at is None else self._alone(text, at)
            return (f"credits it to {_list(said)}, but the document gives it as a total", True) if len(said) == 1 and not _TOTAL_RE.search(text) else None
        for axis, own in place.stands:
            if axis.items:
                said, sure = (self._label_names(axis, text), False) if at is None else axis.credits(text, at)
                level = {n for n in own if (n in self.parents) == bool(said & self.parents)}  # "Europe sold 4,120 tractors": the region is judged
                if said and not said & own and self._wrong(axis, text, level or own, sure):
                    return f"credits it to {_list(said)}, but the document gives it for {_list(own)}", True
            else:
                said = self._field_said(axis, text, at)
                if said and not said & own and not self._names_own(text, own, said):
                    return f"credits it to {_list(said)}, but the document gives it for {_list(own)}", False
        return None

    @staticmethod
    def _wrong(axis, text, own, sure):
        """The text credits another name. If it names the owner too, it must be plain which one it means."""
        if not axis.names_any(text, own):
            return True
        return sure and any(m[2] in own for m in axis.mentions(text))

    @staticmethod
    def _label_names(axis, text):
        return {m[2] for m in axis.mentions(text) if not re.search(r"\b(?:than|unlike|versus|vs|by|against|over|excluding|except|without|outside|ex)\.?\s+(?:the\s+)?$", text[max(0, m[0] - 40):m[0]], re.IGNORECASE)}

    def _alone(self, text, at, axis=None):
        """The one name a total is plainly given to: "Europe sold 280.7", not "Europe helped take sales to 280.7"."""
        axis = axis or self.items
        said, sure = axis.credits(text, at)
        before = [m for m in axis.mentions(text) if m[1] <= at]
        return said if sure and len(said) == 1 and before and len(text[before[-1][1]:at].split()) <= 2 + (text[before[-1][1]:at][:1] in "'\u2019") else set()

    @staticmethod
    def _names_own(text, own, said):
        """True if the text has a word of the number's own field that the field it names does not share."""
        words = _fold(text).split()
        stems, theirs = {w[:5] for w in words}, set().union(*(_content(n) for n in said))
        for name in own:
            mine = _content(name)
            apart = {w for w in mine - theirs if w not in _QUALIFIERS} if mine & theirs else mine
            if not apart and theirs - mine - _QUALIFIERS:
                continue  # "operating income" does not name net income
            if apart & stems if apart else mine or set(_fold(name).split()) & set(words):
                return True
        return False

    def _field_said(self, axis, text, at):
        mentions = axis.mentions(text if at is None else text[:at])
        if not mentions:
            return set()
        start, end, name = mentions[-1]
        if re.search(r"\b(?:of|on|per|to|from|in|by|for|with|over|before|after|as|than|and|or|against|under|above|below|versus|vs)\s+(?:the\s+)?$", text[:start], re.IGNORECASE):
            return set()  # "share of revenue", "profit on sales"
        gap = text[end:] if at is None else text[end:at]
        for m in reversed(self._every_name(gap)):
            gap = gap[:m[0]] + " " + gap[m[1]:]
        if at is None:
            return set() if re.sub(r"\([^)]*\)", " ", gap).split() else {name}
        after = re.match(r"\{+\w+\}+\s+(?:of|in)\s+[^\W\d]", text[at:])  # "revenue generated 480 of profit"
        return {name} if _FIELD_GAP_RE.fullmatch(gap) and not after else set()

    def computed_problem(self, label, sentence, citations, values, operation):
        return next((p for axis in (self.items, *self.groups) for p in [self._computed_problem(axis, label, sentence, citations, values, operation)] if p), None)

    def _computed_problem(self, axis, label, sentence, citations, values, operation):
        """The same for a calculation. A comparison may be credited only to items its inputs came from,
        and say "lighter" only of the lower one. A total given to one item must be all that item's, and one
        given to several may not name an item that is not in it."""
        label, sentence = label[:_WINDOW], sentence[:4 * _WINDOW]
        if operation not in _COMPARES and any(_KIN_RE.match(text, m[1]) for text in (label, sentence) for m in axis.mentions(text)):
            return None  # "the Cloud units" are the rows under Cloud, by other names
        inputs = [self._item_of(c, v, axis) for c, v in zip(citations, values)]
        if operation == "percent_of_total" and axis is not self.items and len(inputs) == 2 and not inputs[1]:
            inputs.pop()  # a share of a figure that is nobody's is still the share of the one it was taken from
        if not inputs or any(not own for own in inputs):
            return None
        at = _VALUE_RE.search(sentence or "")
        every = set().union(*inputs)
        said, sure = axis.credits(sentence, at.start()) if at else (set(), False)
        for text, names, plain in ((label, self._label_names(axis, label), False), (sentence, said, sure)):
            if names and not names & every and self._wrong(axis, text, every, plain):
                return f"credits it to {_list(names)}, but its inputs are for {_list(every)}"
        if operation in _COMPARES:
            other = re.match(r"[^,;:.]*\bthan\s+(?:the\s+)?$", sentence[at.end():at.end() + 80][:self._next_name(sentence, at.end(), axis)], re.IGNORECASE) if at else None
            than = {m[2] for m in axis.mentions(sentence) if at and m[0] == at.end() + other.end()} if other else set()
            if than - every:
                return f"compares with {_list(than)}, but its inputs are for {_list(every)}"
            if at and sure and operation == "difference" and len(inputs) == 2:
                return self._wrong_way_round(sentence, at, said, inputs, values)
            return None
        if sure and len(said) > 1 and said - every:
            return f"adds up {_list(said)}, but its inputs are for {_list(every)}"
        alone = self._alone(sentence, at.start(), axis) if at else set()
        for names in (self._label_names(axis, label), alone):
            for own in inputs:
                if len(names) == 1 and not names & own:
                    return f"credits it to {_list(names)}, but an input is for {_list(own)}"
        return None

    @staticmethod
    def _next_name(text, at, axis):
        return next((m[0] - at for m in axis.mentions(text) if m[0] >= at), 0)

    def _item_of(self, citation, value, axis):
        """Every item the number could be for; empty if no place it could come from names one."""
        places = self.places(citation, value)
        if axis is not self.items:
            found = [p.spoken.get(self.groups.index(axis)) for p in places]
            return set().union(*(own | beside for own, beside in found)) if found and all(found) else set()
        found = [set(own) for place in places for axis, own in place.stands if axis is self.items]
        return set().union(*found, *(place.nearby for place in places)) if found and not any(p.total for p in places) else set()

    @staticmethod
    def _wrong_way_round(text, at, subject, inputs, values):
        word = re.match(rf"\s*(?:[^\W\d_]+\s+){{0,2}}?({LESS}|{MORE})\b", text[at.end():], re.IGNORECASE)
        sides = [i for i, own in enumerate(inputs) if subject and subject & own]
        if not word or len(sides) != 1 or min(values) < 0 or values[0] == values[1]:
            return None
        mine, other = values[sides[0]], values[1 - sides[0]]
        if (word.group(1).lower() in LESS.split("|")) != (mine < other):
            return f"says {_list(subject)} is {word.group(1)}, but its figure is {mine:g} against {other:g}"
        return None

    # --- the written report ---

    def text_problem(self, text, segments):
        """Why a written sentence puts a fact beside the wrong name, or ``None``. ``{{n}}`` is fact n."""
        for sentence in re.split(r"(?<=[.!?])\s+", str(text or "")):
            if re.search(r"\brespectively\b", sentence, re.IGNORECASE):
                continue
            last = 0
            for m in _FACT_RE.finditer(sentence):
                index, gap, last = int(m.group(1)), sentence[last:m.start()], m.end()
                fact = segments[index] if index < len(segments) else {}
                unnamed = _CONTRAST_RE.search(gap) or _ALL_OF_THEM_RE.search(gap[max((n[1] for n in self._every_name(gap)), default=0):])  # "against {{0}}", "the other {{1}}"
                listed = "{{" in sentence[:m.start()] and _LISTED_RE.fullmatch(gap)  # "weigh {{0}} and {{1}}"
                if fact.get("value") is None or unnamed or listed:
                    continue
                problem = self._fact_problem(sentence, m.start(), fact)
                if problem:
                    return f"fact {index}: the sentence {problem}"
        return None

    def _fact_problem(self, text, at, fact):
        if at is not None and at > _WINDOW:
            text, at = text[at - _WINDOW:], _WINDOW
        text = text[:2 * _WINDOW]
        could_be = self._unclear(fact, [(text, at)]) if fact.get("attribution") != "unresolved" else ()
        if could_be:
            return f"credits it to one name, but the document does not say whether it is {' or '.join(could_be)}"
        if fact.get("type") == "quote":
            return self._first_problem([(text, at)], self.places(fact.get("citation"), fact.get("value")))
        values = list(fact.get("operands") or [])
        for axis in (self.items, *self.groups):
            said, sure = axis.credits(text, at) if at is not None else (self._label_names(axis, text), False)
            inputs = [self._item_of(c, v, axis) for c, v in zip(fact.get("citation") or [], values)]
            every = set().union(*inputs) if inputs and all(inputs) else set()
            if said and every and not said & every and self._wrong(axis, text, every, sure):
                return f"credits it to {_list(said)}, but its inputs are for {_list(every)}"
        return None

    def label_problem(self, label, fact):
        """The same for a headline figure's or a chart bar's own label."""
        return self._fact_problem(str(label or ""), None, fact) if fact.get("value") is not None else None


class Facts(list):
    """The verified segments, with what the document says about whose they are. The report writer
    needs both; keeping ``owners`` off the segments keeps it out of what is sealed."""

    def __init__(self, segments, document_text):
        super().__init__(segments)
        self.owners = Owners(document_text)


def _list(names):
    return " and ".join(sorted(names))


def _folded(text):
    """``match_key(text)``, and for each of its characters where in ``text`` it came from."""
    out, where = [], []
    for i, c in enumerate(text):
        if c == "," and i and text[i - 1].isdigit() and re.match(r"\d{3}(?:\D|$)", text[i + 1:i + 5]):
            continue
        c = "-" if c in "\u2013\u2014\u2212" else " " if c in "$|" or c.isspace() else c.lower()
        if c == " " and (not out or out[-1] == " "):
            continue
        for part in c:
            out.append(part)
            where.append(i)
    if out and out[-1] == " ":
        out.pop(), where.pop()
    return "".join(out), where
