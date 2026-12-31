"""L2 - names that appear only in ordinary sentences (Slice 162)

``owners.py`` knows a product by the heading, table or list that introduces it. This module reads the
rest from running text: "Granite has offered $31.50 per share. Ostrava has offered $33.00."

Two things have to be plain before a claim can be refused over such a name. The names must be ones the
document *compares*: it gives each a figure in the same way. A company and its unit, or a bidder and its
target, are not. And the sentence must say plainly whose the number is. Anything else is left alone.
"""

import re
from collections import Counter

_ABBREVIATIONS = frozenset("st mt ft dr mr mrs ms prof inc ltd corp co no vs approx jr sr dept est fig".split())
_END_RE = re.compile(r"[.!?]['\"\u201d\u2019)]*(?:\s+|$)")
_CAP = r"[A-Z][^\W_]{0,40}(?:[&-][^\W_]{1,40}|['\u2019](?!s\b)[^\W\d_]{1,40}){0,3}(?![^\W_])"
_NAME_RE = re.compile(rf"(?<![\w$\u20ac\u00a3-])(?:(?:St|Mt|Ft)\.\s{{1,4}})?{_CAP}(?:\s{{1,4}}(?:&\s{{1,4}})?{_CAP}){{0,7}}")
_MODEL_RE = re.compile(rf"(?<![\w-]){_CAP}(?:\s{{1,4}}{_CAP}){{0,4}}\s{{1,4}}\d{{1,4}}[A-Za-z]{{0,2}}\b(?![.,]?\d|\s?%)")
_HYPHENATED_RE = re.compile(r"(?<![\w-])[a-z]{2,}-[a-z]{3,}(?![\w-])")
_NUMBER_RE = re.compile(r"(?<![\w.,])(?:[$\u20ac\u00a3\u00a5]\s?)?[-\u2212]?(\d(?:[\d,.]*\d)?)(?![\d])(\s?%)?")
_SCALE_RE = re.compile(r"\s*-?(?:thousand|million|billion|trillion|percent|per cent|mn|bn|[mkb])\b\.?", re.IGNORECASE)
_WORD_RE = re.compile(r"[^\W\d_]+")
_CLAUSE_RE = re.compile(r";|,?\s+(?:while|whereas|but)\s+", re.IGNORECASE)
_PREPS = "of|in|at|for|from|on|by|to|with|among"
_LINK_RE = re.compile(rf"(?:\s+(?!(?:and|or|but|than|as|that|which|who|when|after|before)\b)[^\s,;:()]+){{0,7}}?\s+({_PREPS})\s+(?:the\s+)?$|\s*(\()\s*$", re.IGNORECASE)
_PREP_ONLY_RE = re.compile(rf"\s+({_PREPS}|had|has|was|is)\s+$", re.IGNORECASE)
_JOINED_RE = re.compile(r"\s*(?:,|/|&|,?\s*and|,?\s*or)\s*(?:the\s+)?$", re.IGNORECASE)
_AWAY_RE = re.compile(r"\b(?:to|after|before|following|since|despite|against|than|over|under|from|by|with|via|unlike|like|versus|vs\.?|without|excluding|except|see|per)\s+(?:the\s+)?$", re.IGNORECASE)
_HAS_RE = re.compile(r"['\u2019]s?\s+$|\s+(?:at|with|on|had|has|was|is)\s+$", re.IGNORECASE)  # "ahead of Ridewell at 27%", "topping Ostrava's $30"
_SHARED_RE = re.compile(r"\b(?:both|each|every|all|either|neither|together|combined|jointly|respectively|total|average of)\b", re.IGNORECASE)
_CONTRAST_RE = re.compile(r";|\b(?:while|whereas|but|against|versus|vs|compared (?:with|to)|than|ahead of|behind|topping)\b", re.IGNORECASE)
_GOES_ON_RE = re.compile(r"\s*(?:It|Its)\b")
_ACTS_RE = re.compile(r"['\u2019]s\b|\s+(?:(?:has|have|had|will|also)\s+)?(?:[^\W\d_]+(?:ed|s)|sold|held|made|won|lost|led|took|got|gave|paid|spent|built|grew|bid|cost|ran|flew|drew|kept|cut|has|have|had)\b(?!\s+(?:is|was|are|were|rose|fell|grew|of)\b)")
_FUNCTION = frozenset((
    "the a an in at on of for from by to with and or but while whereas as if when where although though however meanwhile also this that these those "
    "its it their our his her my your they we he she there here both each all some many most no not only after before during since until under over "
    "between among against per about around unlike like despite following compared overall today yesterday now then thus so yet still even just "
    "first second third finally separately elsewhere is was are were has have had will would can could may might must should did does do what which who "
    "why how given based including excluding part last next one two three four five six seven eight nine ten").split())
_CALENDAR = frozenset("january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec "
                      "monday tuesday wednesday thursday friday saturday sunday spring summer autumn winter fall christmas easter".split())
_ACRONYMS = frozenset("ARR MRR NRR GRR EBITDA EBIT EPS GAAP IFRS CEO CFO COO CTO CIO ROE ROI ROIC ROA CET1 CAC LTV ACV TCV AUM NAV IRR FCF OPEX CAPEX COGS SGA SG&A R&D TEU "
                      "MW GW MWH GWH KWH KG KM US USA UK EU UN USD EUR GBP ID IT HR PR FY YTD QOQ YOY PE VAT NPS KPI SKU API AI TV PC II III IV".split())
_NOT_COMPARED = frozenset("year-over-year year-on-year quarter-over-quarter month-over-month week-long day-to-day so-called well-known up-to-date follow-up built-in".split())
_PLAIN = frozenset("about approximately around roughly nearly almost over under only just more than less year last month quarter during million billion thousand "
                   "have been were with from that this into which same first second also still total some their there expects expected".split())
_MOST_GROUPS = 40
_NEAR = 600  # characters; a longer stretch without a full stop is not a sentence


def _stem(word):
    return word.lower()[:5]


def _unique_keys(keys):
    return list(dict.fromkeys(keys))


def leads_to(gap):
    """True for what stands between a number and the name it belongs to: "14 hours for a berth at Velden"."""
    return not re.search(r"[\d{]", gap) and bool(_LINK_RE.fullmatch(gap))


class Spoken:
    """``groups``: lists of names that are compared. ``owners``: where each number of the running text is,
    ``{group: (names it belongs to, names its sentence also has but gives no number)}``."""

    def __init__(self, text, lines, starts, is_name, measure_words, most_names, listed=()):
        """``listed``: names a table or a list of the document already compares."""
        self.text, self.is_name, self.measures = text, is_name, measure_words
        self.groups, self.short, self.owners = [], {}, {}
        sentences = [s for paragraph in self._paragraphs(lines, starts) for s in self._sentences(*paragraph)]
        self._collect(sentences, lines)
        if len(self.known) < 2:
            return
        read = [(start, end, opens, *self._tokens(start, end)) for start, end, opens in sentences]
        read = [r for r in read if r[3] or r[4]]
        self._compare(read, most_names, [n for n in _unique_keys(self._whole(self._key(name)) for name in listed) if n in self.known])
        if self.groups:
            self._own(read)

    # --- sentences ---

    @staticmethod
    def _paragraphs(lines, starts):
        """``(start, end)`` of each run of lines that reads as prose: no tables, headings or bare fields."""
        out, open_at, end = [], None, 0
        for line, start in zip(lines, starts):
            text = line.strip()
            prose = text and "|" not in line and (text[-1] in ".!?)\"\u201d" or len(text) >= 40)
            fresh = text[:1] in ("-", "*", "\u2022", "\u00b7") and prose
            if open_at is not None and (not prose or fresh):
                out.append((open_at, end))
                open_at = None
            if prose:
                open_at, end = start if open_at is None else open_at, start + len(line)
        return out + ([(open_at, end)] if open_at is not None else [])

    def _sentences(self, start, end):
        """``(start, end, opens the paragraph)``, not stopping at the point in "St. Brigid's"."""
        out, at = [], start
        for m in _END_RE.finditer(self.text, start, end):
            word = re.search(r"[^\W_]+$", self.text[max(start, m.start() - 12):m.start()])
            if self.text[m.start()] == "." and word and m.end() < end and (word.group(0).lower() in _ABBREVIATIONS or len(word.group(0)) == 1 and word.group(0).isupper()) \
                    and not self.text[m.start() + 1:m.start() + 2] in ("\n", ""):
                continue
            if m.end() - at <= _NEAR:
                out.append((at, m.end(), at == start))
            at = m.end()
        return out + ([(at, end, at == start)] if 0 < end - at <= _NEAR else [])

    # --- names ---

    def _collect(self, sentences, lines):
        """The proper names of the running text. A lone word that is only ever first in its sentence has a
        capital anyway, so it is kept as ``doubtful``."""
        self.models = Counter(self._key(m.group(0)) for m in _MODEL_RE.finditer(self.text))
        middle, first, shown = Counter(), Counter(), {}
        for start, end, _ in sentences:
            for s, e, opens in self._spans(start, end):
                key = self._key(self.text[s:e])
                shown.setdefault(key, " ".join(self.text[s:e].split()))
                (first if opens else middle)[key] += 1
        self.middle, self.doubtful, self.known = middle, set(), {}
        for key in list(middle) + [k for k in first if k not in middle]:
            words = key.split()
            if key not in middle and len(words) > 1 and " ".join(words[1:]) in middle:
                continue  # "Yesterday Granite"
            if key not in middle and len(words) == 1:
                self.doubtful.add(key)
            self.known[key] = shown[key]
        # "Granite" for "Granite Partners", "Moreno" for "Jane Moreno"
        longer = {}
        for key in self.known:
            words = key.split()
            for k in range(1, len(words)):
                longer.setdefault(" ".join(words[:k]), set()).add(key)
                longer.setdefault(" ".join(words[k:]), set()).add(key)
        self.same = {}
        for key in self.known:
            whole = longer.get(key, set())
            whole = {w for w in whole if not longer.get(w, set()) & whole}
            if len(whole) == 1:
                self.same[key] = whole.pop()
        for key in self.same:
            while self.same[key] in self.same:
                self.same[key] = self.same[self.same[key]]
        titles = [line for line in lines if line.strip()][:1]
        self.title = {self._whole(self._key(" ".join(words[i:j]))) for line in titles if line.strip()[-1] not in ".!?" and len(line) <= 160
                      for words in [_NAME_WORDS.findall(line)] for i in range(len(words)) for j in range(i + 1, min(len(words), i + 6) + 1)}

    @staticmethod
    def _key(name):
        return " ".join(w.lower() for w in re.findall(r"[^\W_]+(?:[&-][^\W_]+)*", name))

    def _whole(self, key):
        return self.same.get(key, key)

    def _spans(self, start, end):
        """``(start, end, first in the sentence)`` of each name-shaped stretch, less the words that are not name."""
        begin = start + len(re.match(r"[\s\"'\u201c\u2018(*\u2022\u00b7-]*", self.text[start:end]).group(0))
        for m in _NAME_RE.finditer(self.text, start, end):
            words = [(w.start(), w.end(), w.group(0)) for w in re.finditer(r"(?:St|Mt|Ft)\.\s+|[^\s]+", self.text[m.start():m.end()])]
            words = [(m.start() + a, m.start() + b, w) for a, b, w in words]
            while words and (words[0][2].lower() in _FUNCTION or words[0][2] == "&"):
                words.pop(0)
            while words and (words[-1][2].lower() in self.measures or words[-1][2] in _ACRONYMS or words[-1][2].lower() in _FUNCTION | _CALENDAR):
                words.pop()
            if not words or words[0][2].lower() in _CALENDAR or words[0][2] in _ACRONYMS:
                continue
            s, e = words[0][0], words[-1][1]
            model = _MODEL_RE.match(self.text, s, end)
            if e == m.end() and model and self.models[self._key(model.group(0))] > 1:
                e = model.end()
            name = self.text[s:e]
            if len(name) <= 60 and self.is_name(name) and not re.match(r"\s+of\s+[A-Z]", self.text[e:e + 12]) and not (len(words) == 1 and words[0][2].lower() in self.measures):
                yield s, e, s == begin
        for m in _HYPHENATED_RE.finditer(self.text, start, end):
            if m.group(0) not in _NOT_COMPARED:
                yield m.start(), m.end(), False

    def _tokens(self, start, end):
        """The names and the numbers of one sentence, in order: ``(names, numbers)``."""
        names = []
        for s, e, opens in self._spans(start, end):
            key = self._key(self.text[s:e])
            if key not in self.known:
                rest = re.match(r"\S+\s+", self.text[s:e])
                key = key.split(" ", 1)[-1]
                if not rest or key not in self.known:
                    continue
                s += rest.end()
            if key in self.doubtful and not _ACTS_RE.match(self.text, e):
                continue  # "Net revenue was", "Food costs were"
            names.append((s, e, self._whole(key)))
        numbers = []
        for m in _NUMBER_RE.finditer(self.text, start, end):
            if any(s <= m.start(1) < e for s, e, _ in names) or re.fullmatch(r"(?:19|20)\d\d", m.group(1)) and not re.match(r"[$\u20ac\u00a3\u00a5]", m.group(0)):
                continue
            stop = m.end()
            scale = _SCALE_RE.match(self.text, stop, end)
            stop = scale.end() if scale else stop
            percent = m.group(2) or scale and "per" in scale.group(0).lower()
            word = re.match(r"[\s-]*([^\W\d_]+)", self.text[stop:end])
            unit = "%" if percent else "$" if m.group(0)[0] in "$\u20ac\u00a3\u00a5" else _stem(word.group(1)) if word and word.group(1).lower() not in _FUNCTION else ""
            numbers.append((m.start(1), stop, unit))
        return sorted(names), numbers

    # --- whose number ---

    def _assign(self, start, end, names, numbers):
        """``{number: (names, how)}`` for the numbers one sentence plainly gives to a name."""
        out, cuts = {}, [start] + [m.end() for m in _CLAUSE_RE.finditer(self.text, start, end)] + [end]
        for low, high in zip(cuts, cuts[1:]):
            mine = [n for n in names if low <= n[0] < high]
            figures = [n for n in numbers if low <= n[0] < high]
            clause = self.text[low:high]
            if not mine or "espectively" in clause or len({n[2] for n in mine}) > 1 and _SHARED_RE.search(clause):
                continue
            taken = set()
            for number in figures:
                after = next((n for n in mine if n[0] >= number[1]), None)
                before = [n for n in mine if n[1] <= number[0]]
                between = [f for f in figures if before and before[-1][1] <= f[0] < number[0]]
                link = after and not any(number[0] < f[0] < after[0] for f in figures) and _LINK_RE.fullmatch(self.text[number[1]:after[0]])
                free = before and not between and before[-1] not in taken
                if link and not free:
                    group = [after]
                    for n in mine:
                        if n[0] > group[-1][1] and _JOINED_RE.fullmatch(self.text[group[-1][1]:n[0]]):
                            group.append(n)
                    taken.update(group)
                    out[number] = ({n[2] for n in group}, (link.group(1) or "(").lower(), "")
                elif before and not link and before[-1] not in taken:
                    group = [before[-1]]
                    for n in reversed(before[:-1]):
                        if _JOINED_RE.fullmatch(self.text[n[1]:group[0][0]]):
                            group.insert(0, n)
                    earlier = [n for n in before if n not in group and n[2] not in {g[2] for g in group}]
                    gap, lead = self.text[group[-1][1]:number[0]], self.text[max(low, group[0][0] - 30):group[0][0]]
                    if earlier and (between or not any(earlier[-1][1] <= f[0] < group[0][0] for f in figures) or
                                    not _HAS_RE.fullmatch(re.sub(r"[$\u20ac\u00a3\u00a5]\s?$", "", gap)) and _AWAY_RE.search(lead)):
                        continue
                    if _AWAY_RE.search(lead) and "," in gap:
                        continue  # "After the sale to Ostrava, profit was 40"
                    out[number] = ({n[2] for n in group}, "", gap)
        return out

    # --- which names are compared ---

    def _compare(self, read, most_names, listed):
        links, seen = {}, {}

        def link(a, b):
            for one in a:
                for other in b:
                    if one != other:
                        links.setdefault(one, set()).add(other)
                        links.setdefault(other, set()).add(one)

        for name in listed[1:]:
            link(listed[:1], [name])
        parents = {}
        for start, end, _, names, numbers in read:
            for one, other in zip(names, names[1:]):
                gap = self.text[one[1]:other[0]]
                if re.fullmatch(r"['\u2019]s?\s+(?:[^\s,;.]+\s+)?", gap) or re.search(r"\b[Ii]ts\s+(?:[^\s,;.]+\s+)?$", gap) or \
                        re.search(r"\b(?:owns|operates|runs|includes|comprises|acquired|bought)\s+(?:the\s+)?$", gap):
                    parents.setdefault(one[2], set()).add(other[2])
            given = self._assign(start, end, names, numbers)
            previous = None
            for number in numbers:
                if number not in given:
                    continue
                who, prep, gap = given[number]
                bare = _PREP_ONLY_RE.fullmatch(re.sub(r"[$\u20ac\u00a3\u00a5]\s?$", "", gap)) if gap else None
                prep = prep or (bare.group(1).lower() if bare else "")
                words = {_stem(w) for w in _WORD_RE.findall(gap) if len(w) > 3 and w.lower() not in _PLAIN | _FUNCTION}
                sure = not who & self.doubtful
                if previous:
                    then, its_prep, its_words, its_unit, its_end, its_sure = previous
                    alike = number[2] == its_unit or not number[2] or not its_unit
                    between = self.text[its_end:number[0]]
                    if alike and (sure and its_sure and (prep and prep == its_prep or number[2] == its_unit and _CONTRAST_RE.search(between)) or words & its_words):
                        link(then, who)
                for word in words | ({"\0"} if number[2] not in ("", "$", "%") and not words and sure else set()):
                    others = seen.setdefault((word, number[2]), {})
                    for name in who:
                        if others and name not in others:
                            link([next(iter(others))], [name])
                        others[name] = True
                previous = who, prep, words, number[2], number[1], sure
        done = set()
        for name in links:
            if name in done:
                continue
            group, queue = [], [name]
            while queue:
                n = queue.pop()
                if n not in done:
                    done.add(n)
                    group.append(n)
                    queue += links[n]
            if len(group) > 2 * most_names:
                continue
            titled, members = [n for n in group if n in self.title], set(group)
            group = [n for n in group if not parents.get(n, set()) & members and not (len(titled) == 1 and n in titled)]
            if 1 < len(group) <= most_names and len(self.groups) < _MOST_GROUPS:
                self.groups.append(group)

    def _own(self, read):
        """Read every sentence again, now with only the names of one group."""
        where = {}
        for i, r in enumerate(read):
            for name in {n[2] for n in r[3]}:
                where.setdefault(name, set()).add(i)
        for k, group in enumerate(self.groups):
            members, last = set(group), None
            near = set().union(*(where.get(n, ()) for n in group))
            for i in sorted(near | {i + step for i in near for step in (1, 2, 3)}):
                if i >= len(read):
                    break
                start, end, opens, names, numbers = read[i]
                mine = [n for n in names if n[2] in members]
                named = {n[2] for n in mine}
                if named:
                    given = self._assign(start, end, mine, numbers)
                    having = set().union(set(), *(g[0] for g in given.values()))
                    for number, (who, _, _) in given.items():
                        self.owners.setdefault(number[0], {})[k] = (frozenset(who), frozenset(named - having))
                    last = (end, named)
                elif last and not opens and last[0] == start and len(last[1]) == 1 and _GOES_ON_RE.match(self.text, start):
                    for number in numbers:
                        self.owners.setdefault(number[0], {})[k] = (frozenset(last[1]), frozenset())
                    last = (end, last[1])
        for k, group in enumerate(self.groups):
            self.short[k] = {self.known[key]: self.known[whole] for key, whole in self.same.items() if whole in group}
            self.groups[k] = [self.known[n] for n in group]
        shown = self.known
        self.owners = {at: {k: (frozenset(shown[n] for n in who), frozenset(shown[n] for n in beside)) for k, (who, beside) in found.items()} for at, found in self.owners.items()}


_NAME_WORDS = re.compile(r"[^\W_]+(?:[&-][^\W_]+)*")
