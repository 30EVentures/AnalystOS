"""L2 - a number the document gives to "one" of several names (Slice 163)

"We tested Moss and Fern. One lasted 8 hours and the other lasted 6." The quote is real and the number is
right, but the document does not say which of the two it is. A claim that says "Moss" may be true, so it is not
refused; it is marked, and the reader is told.

Three things have to be plain: which names were set side by side, that "one" or "the other" stands for one of
them (not "one customer", "one day", "one in five"), and that the number is in its clause. If the document says
who it is ("One, the Ashby bakery, sold 40", "That was Moss"), nothing is marked.
"""

import re

from analystos.l2.spoken import _FUNCTION, _NUMBER_RE, _SCALE_RE, _VERB, is_place

_COUNT = {"two": 2, "pair": 2, "couple": 2, "both": 2, "three": 3, "trio": 3, "four": 4, "five": 5, "six": 6}
_MANY = r"two|three|four|five|six|several|both|(?:a|the)\s+(?:pair|couple|trio)\s+of"
_KINDS = frozenset("product model device option item brand version one".split())  # say nothing about what the thing is
# Plain words for what is compared. "One drug ... the other" needs no more than this; "one test ... the other" does.
_THINGS = frozenset(("drug treatment medicine therapy vaccine site carrier company firm supplier vendor fund plant factory store shop hotel restaurant school hospital clinic building tower property house flat car van truck "
                     "bike boat ship phone laptop tablet headset camera kettle lamp battery machine tool printer vacuum team club town city village region country bank airline route line farm vineyard field mine well "
                     "turbine product model device brand option version item candidate applicant hire trainee worker bidder offer bid loan bond policy tenant landlord variety breed mill bakery brewery ferry port airport").split())
_TIMES = frozenset("day week month year hour minute second night morning evening time occasion thing reason way point hand side end half quarter season".split())
_PEOPLE = frozenset("customer patient judge user reader visitor tester buyer reviewer person man woman client expert analyst critic witness resident neighbour neighbor colleague friend child".split())
_REF_RE = re.compile(r"\b(?:(the\s+other|another|one)\b(?:\s+of\s+(?:(them|the\s+(?:pair|trio)|(?:the\s+(?:two|three|four|five|six)|these|those)(?=\s+(?:" + _VERB + r"|can\b|could\b|would\b|may\b|might\b|also\b)|(?![\s-]+[a-z])))\b"
                     r"|(the\s+(?:two|three|four|five|six)|these(?:\s+(?:two|three|four))?|those(?:\s+(?:two|three|four))?|the)\s+((?:[a-z]+[\s-]+){0,2}?[a-z]{3,}s)\b))?)", re.IGNORECASE)
# What may stand before "one": the start of a clause, or a word that leads to it. Not "no one", "the cheaper one".
_LEAD_RE = re.compile(r"(?:^[\s\"'\u201c\u2018(*\u2022\u00b7-]*|[.!?]\s+|[,;:(\u2013\u2014\"\u201c]\s*|\b(?:and|but|or|while|whereas|that|because|although|though|since|as|when|if|so|then|than|before|after|until|once|"
                      r"of|for|in|inside|with|on|at|to|from|by|about|where|only|just)\s+)$", re.IGNORECASE)
# "On high beam one ran for 9 hours", "Last year one produced 88"; not "in the newer one".
_OPENING_RE = re.compile(r"^\W*(?:(?:in|on|at|after|during|over|under|with|for|by|from|before|since|within)\s+(?:[\w-]+\s+){1,5}|(?:last|this|next)\s+[a-z]+\s+|[a-z]+ly\s+)$", re.IGNORECASE)
_ENDS_ADJ_RE = re.compile(r"\b(?:the|an?|this|that|each|every|no|any|which)\s+(?:[a-z-]+\s+)?$", re.IGNORECASE)
_DID_RE = re.compile(rf"\s+(?:of\s+them\s+|[a-z]+\s+)?(?:{_VERB})", re.IGNORECASE)
_GAVE_RE = re.compile(r"\b(?:gave|give|gives|awarded|scored|rated|paid|sold|charged|cost|priced|timed|weighed|measured|found|fined|offered|sent|lent)\s+$", re.IGNORECASE)
_FOR_ONE_RE = re.compile(r",\s*for\s+$", re.IGNORECASE)  # "Moss, for one, lasted 8 hours"
_DOES_RE = re.compile(rf"\s+(?:(?:[a-z]+ly|still|only|also|just|then|even|never|later|soon|now|alone)\s+)*(?:{_VERB}|(?:can|could|would|may|might|must|did|does|do|came|went|sat|stood|ate|drank|hit|put|let|set|shut|burnt|burst|lay|"
                      r"saw|wrote|shed|needs|uses|takes|costs|reaches|manages|contains|includes|remains|requires|returns|stays|shows|records|goes|comes|does|says|said|thought|taught|caught|brought|bought|left|felt|meant|read|sent|"
                      r"spread|stuck|struck|sank|swam|drove|rode|wore|tore|broke|spoke|froze|chose|threw|knew|began|became|beat|bore|dealt|fed|fought|found|hung|lent|lit|met|quit|rang|sang|shook|shot|slept|slid|spun|swung|told|woke)\b|"
                      r"[a-z]{2,}ing\b)", re.IGNORECASE)
_ENDS_RE = re.compile(r"\s*(?:$|[,.;:)!?\u2013\u2014\"\u201d]|(?:and|but|while|whereas|against|versus|vs|compared|than|as|when|during|after|before|over|last|this|at|on|by|within|because|with)\b(?!\s+(?:the\s+other|another)\b))", re.IGNORECASE)
_BARE_RE = re.compile(r"\s*,?\s*(?:(?:at|only|just|about|around|nearly|roughly|for|with|a|mere|some|almost|over|under|in)\s+){0,2}[$\u20ac\u00a3\u00a5]?\d", re.IGNORECASE)
_NOUN_RE = re.compile(r"\s+((?:[a-z]+[\s-]+)??)([a-z]{3,})\b", re.IGNORECASE)
_CUT_RE = re.compile(r"[;:,\u2013\u2014]\s+|,?\s+(?=(?:and|but|while|whereas|though|although)\s)", re.IGNORECASE)
_NEW_SUBJECT_RE = re.compile(r"\s*(?:(?:and|but|while|whereas|though|although|so)\s+)?(?:(?:the(?!\s+others?\b)|its?|they|we|i|he|she|an?|both|each|these|our|their|my|your|neither|all)\s|(?:this|that)\s+(?!of\b))", re.IGNORECASE)
_JOINED_RE = re.compile(r"\s+(?:was|were|is|has\s+been|had\s+been)\s+[a-z]+ed\s+(?:with|against|alongside|versus)\s+(?:the\s+)?$|(?:\s+(?!(?:in|on|at|for|from|of|by|to|with|during|over|is|was|are|were|has|had)\b)[a-z]+){0,2}?\s*(?:\([^()]{0,60}\)\s*)?(?:[,/&]|,?\s*(?:and|or|with|against|versus|vs\.?|to|from|alongside|plus)\b)\s*(?:and\s+)?(?:the\s+|both\s+|a\s+|an\s+|its\s+)?$", re.IGNORECASE)
_SET_RE = re.compile(rf"\b({_MANY})\s+((?:[a-z-]+\s+){{0,2}}?[a-z]{{3,}}s)\b", re.IGNORECASE)
_ADDS_RE = re.compile(r"\b(?:by|from|with|to|had|has|have|at|in|on|across|over|comes?|came|using|for)\s+(?:the\s+)?$", re.IGNORECASE)
_BOTH_RE = re.compile(r"\b(?:(?:the|these|all)\s+)?(two|both|three)\s+(?:of\s+the\s+)?(?:[a-z-]+\s+)?([a-z]{3,}s)\b", re.IGNORECASE)
_BACK = 8  # sentences between the names and "one"


def _single(word):
    word = word.lower()
    return word[:-3] + "y" if word.endswith("ies") else word[:-2] if re.search(r"(?:ch|sh|x|ss|z)es$", word) else word[:-1] if word.endswith("s") and not word.endswith("ss") else word


class _Reader:
    def __init__(self, spoken, items):
        self.spoken, self.text = spoken, spoken.text
        self.called = {}
        self.lines = []  # (start, end, [(start, end, name)])
        for start, end, _ in spoken.sentences:
            listed = [(start + a, start + b, name) for a, b, name in items.mentions(self.text[start:end])]
            said = [(a, b, " ".join(self.text[a:b].split())) for a, b, _ in spoken._spans(start, end) if not any(a < q and p < b for p, q, _ in listed)]
            names = sorted(listed + said)
            self.lines.append((start, end, [n for n, after in zip(names, [*names[1:], None]) if spoken._key(n[2]) not in spoken.doubtful
                                            or after and _JOINED_RE.fullmatch(self.text[n[1]:after[0]])]))  # not the "Battery" of "Battery life was 8 hours for one"
        self.groups = [{self._id(n) for n in names} for names in (*spoken.groups, items.names)]

    def _id(self, name):
        return self.spoken._whole(self.spoken._key(name))

    def _same(self, a, b):
        a, b = set(self._id(a).split()), set(self._id(b).split())
        return a <= b or b <= a

    def _names(self, found):
        """One entry per thing, in its fullest form."""
        out = {}
        for n in found:
            key = self._id(n[2])
            if len(n[2]) > len(out.get(key, "")):
                out[key] = n[2]
        return list(out.values())

    def _side_by_side(self, names):
        """The names one sentence sets side by side: "Moss and Fern", or two it compares further apart."""
        runs = [[names[0]]] if names else []
        for before, name in zip(names, names[1:]):
            if _JOINED_RE.fullmatch(self.text[before[1]:name[0]]):
                runs[-1].append(name)
            else:
                runs.append([name])
        runs = [run for run in map(self._names, runs) if len(run) > 1]
        if len(runs) == 1:
            return runs[0]
        every = self._names(names)
        return every if not runs and len(every) > 1 and any({self._id(n) for n in every} <= g for g in self.groups) else []

    def _what(self, at, could_be):
        """What the document calls these names: {"drug"} for "two drugs, Veltraxin and Ormadine"."""
        start, end, names = self.lines[at]
        mine = [n for n in names if any(self._same(n[2], c) for c in could_be)]
        out = set()
        if mine:
            lead, tail = self.text[start:mine[0][0]], self.text[mine[-1][1]:end]
            for m in re.finditer(r"\b([a-z]{3,}s)\b(?=\s*(?:[,:(\u2013\u2014-]|(?:called|named|such\s+as|are|were)\b)[^.]{0,25}$)", lead):
                out.add(_single(m.group(1)))
            m = re.search(rf"\b(?:{_MANY})\s+(?:[a-z-]+\s+){{0,2}}?([a-z]{{3,}}s)\b[^,;]{{0,25}}$", lead, re.IGNORECASE)
            out.update({_single(m.group(1))} if m else ())
            m = re.match(r"\s*,?\s+(?:are|were|as|both|our|the|its)\s+(?:the\s+|our\s+|its\s+|both\s+)?(?:[a-z-]+\s+){0,3}?([a-z]{3,}s)\b", tail)
            out.update({_single(m.group(1))} if m else ())
            m = re.match(r"\s+([a-z]{3,}s)\b", tail)
            out.update({_single(m.group(1))} if m else ())
        out |= self._called(tuple(could_be))
        if at and not self.lines[at - 1][2]:  # "We use two carriers. Osmond and Brackley ..."
            s, e, _ = self.lines[at - 1]
            out.update(_single(m.group(2).split()[-1]) for m in _SET_RE.finditer(self.text, s, e) if _COUNT.get(m.group(1).lower(), len(could_be)) == len(could_be))
        for part in (w for c in could_be for w in c.lower().split()[1:]):
            out.add(part)  # "one farm" of Bracken Farm
        return out - _PEOPLE | _KINDS

    def _called(self, could_be):
        """The same, from the whole document: "the Tarn kettle", "both kettles"."""
        if could_be not in self.called:
            out = self.called[could_be] = set()
            for s, e, found in self.lines:
                for n in found:
                    m = re.match(r"\s+([a-z]{3,})\b", self.text[n[1]:e]) if any(self._same(n[2], c) for c in could_be) else None
                    if m and m.group(1) not in _FUNCTION and not re.fullmatch(_VERB, m.group(1)):
                        out.add(_single(m.group(1)))
                for m in _BOTH_RE.finditer(self.text, s, e):
                    if {"two": 2, "both": 2, "three": 3}[m.group(1).lower()] == len(could_be):
                        out.add(_single(m.group(2)))
        return self.called[could_be]

    def _set_in(self, at, before=None):
        """A set of other things this sentence brings in - "two judges scored them" - after ``before``, or ``None``."""
        start, end, _ = self.lines[at]
        for m in _SET_RE.finditer(self.text, before if before is not None else start, end):
            if before is None or _ADDS_RE.search(self.text[start:m.start()]):
                return _single(m.group(2).split()[-1])
        return None

    def _refers(self, m, start, end, paired):
        """``(word, noun)`` if "one" here can stand for one of the names, else ``None``."""
        text, word = self.text, " ".join(m.group(1).lower().split())
        lead, other = text[start:m.start()], word == "the other"
        if word == "one" and _FOR_ONE_RE.search(lead) or not _LEAD_RE.search(lead) and not (paired and _GAVE_RE.search(lead)) \
                and not (word == "one" and _OPENING_RE.match(lead) and (m.group(2) or not _ENDS_ADJ_RE.search(lead) or re.search(r"\bthe\s+(?:first|second|third|last)\s+[a-z]+\s+$", lead, re.IGNORECASE)) and (m.group(2) or _DID_RE.match(text[m.end():end]))):
            return None
        if m.group(2):
            return word, None
        if m.group(4):
            noun = _single(re.split(r"[\s-]+", m.group(4))[-1])
            return None if noun in _TIMES else (word, None if m.group(3).lower() != "the" and noun not in _PEOPLE else noun)
        rest = text[m.end():end]
        if word == "one" and not paired and re.match(r"\s+(?:can|could|would|may|might|must|should|has\s+to|needs\s+to|hopes?|expects?)\b", rest):
            return None  # "as one would expect"
        if _DOES_RE.match(rest) or _ENDS_RE.match(rest) and (word != "one" or paired or not re.match(r"\s*(?:$|[.!?])", rest)) or re.match(r"['\u2019]s\s", rest):
            return word, None
        if (other or paired) and _BARE_RE.match(rest) and (word != "another" or re.search(r"[,;]\s*$|\b(?:and|while|but)\s+$", lead)):
            return word, None
        noun = _NOUN_RE.match(rest)
        if noun:
            for w in (noun.group(1).strip(), noun.group(2)):
                if w and w.lower() not in _TIMES | _FUNCTION:
                    return word, _single(w) if w == noun.group(2) else (_single(w), _single(noun.group(2)))
            if noun.group(2).lower() == "one" and word != "one":  # "the other one needed"
                return word, None
        return None

    def _candidates(self, at, first, other, pair):
        """``(names "one" could be, the sentence that names them)``."""
        start, _, names = self.lines[at]
        early = [n for n in names if n[1] <= first]
        found = self._side_by_side(early)
        if found or pair and len(self._names(early)) == 2 and not any(is_place(self.text[max(start, n[0] - 12):n[0]]) for n in early) and self._no_role(early):
            return found or self._names(early), at
        later, apart, alone = start, None, []
        for k in range(at - 1, max(-1, at - 1 - _BACK), -1):
            s, e, names = self.lines[k]
            if self.text[e:later].strip():
                break  # a table or a heading stands between
            found = self._side_by_side(names)
            if found:
                if self._set_in(k, max(n[1] for n in names)) and self._set_in(k, max(n[1] for n in names)) not in self._what(k, found):
                    return [], k
                if other and any(self._same(a, f) for a in alone for f in found):
                    return [], k  # "Moss lasted 8 hours. The other lasted 6."
                for j in range(k - 1, max(-1, at - 1 - _BACK), -1):  # "its three funds: ...", and since then only two of them
                    whole = self._side_by_side(self.lines[j][2])
                    if len(whole) > len(found) and all(any(self._id(f) == self._id(w) for w in whole) for f in found):
                        return whole, j
                return found, k
            here = self._names(n for n in names if not is_place(self.text[max(s, n[0] - 12):n[0]]))
            if apart is None and len(here) == 2 and pair:
                apart = (here, k)
            if len(here) == 1:
                alone += here
            brought = self._set_in(k)
            if brought and brought not in _KINDS:
                near = next((c for j in range(k - 1, max(-1, k - _BACK), -1) for c in [self._side_by_side(self.lines[j][2])] if c), [])
                if not near or brought not in self._what(k, near):
                    break
            later = s
        if apart and not (other and any(self._same(a, f) for a in alone for f in apart[0])):
            return apart
        return [], at

    def _no_role(self, names):
        return not re.search(r"\b(?:says?|said)\b", self.text[names[0][0]:names[-1][1]])

    def _more_than_two(self, noun):
        """True for "site" in a document that has "18 sites"."""
        many = {m.group(1).lower() for m in re.finditer(rf"\b(\d[\d,]*|[a-z]+)\s+(?:[a-z-]+\s+)?{re.escape(noun)}e?s\b", self.text, re.IGNORECASE)}
        return any(w[0].isdigit() and w != "2" or w in ("three", "four", "five", "six", "seven", "eight", "nine", "ten", "several", "many", "dozen") for w in many)

    def _told_next(self, at, could_be):
        """True when the next sentence says who it was: "That was Moss"."""
        for s, e, names in self.lines[at + 1:at + 2]:
            for n in names:
                if any(self._same(n[2], c) for c in could_be) and re.match(r"[^,;]{0,80}?\b(?:is|was|were|being|namely)\s+(?:the\s+)?$|\W*(?:that|this|the)\s+[a-z]+(?:\s+[a-z]+)?,\s+(?:the\s+)?$", self.text[s:n[0]], re.IGNORECASE) and not _NUMBER_RE.search(self.text, s, n[0]):
                    return True
        return False

    def _clauses(self, start, end, refs, names):
        """``{number: reference}`` by clause; a clause with no subject of its own goes on with the last one."""
        cuts = [start] + [m.end() for m in _CUT_RE.finditer(self.text, start, end)] + [end]
        figures, out, last = list(_NUMBER_RE.finditer(self.text, start, end)), {}, None
        for low, high in zip(cuts, cuts[1:]):
            mine = [r for r in refs if low <= r[0] < high]
            if not mine and (_NEW_SUBJECT_RE.match(self.text, low, high) or any(low <= n[0] < high for n in names)):
                last = None
            for f in figures:
                if low <= f.start(1) < high:
                    ref = next((r for r in reversed(mine) if r[1] <= f.start(1)), mine[0] if mine else last)
                    if ref:
                        out[f.start(1)] = (ref, f)
            last = mine[-1] if mine else last
        return out

    def read(self):
        text, out, self.left = self.text, {}, {}
        for at, (start, end, names) in enumerate(self.lines):
            found = list(_REF_RE.finditer(text, start, end))
            if not found:
                continue
            around = text[self.lines[at - 1][0] if at else start:self.lines[at + 1][1] if at + 1 < len(self.lines) else end]
            words = {" ".join(w.lower().split()) for w in re.findall(r"\b(?:one|another|the\s+other)\b", text[start:end], re.IGNORECASE)}
            paired = "one" in words and len(words) > 1
            pair = paired or bool(re.search(r"\b(?:the\s+other|another|one\s+of\s+(?:them|the|these|those))\b", around, re.IGNORECASE))
            refs, alien = [], False
            for m in found:
                ref = self._refers(m, start, end, paired)
                if ref and not (alien and ref[1] is None and ref[0] != "one" and not m.group(2)):
                    refs.append((m.start(), m.end(), *ref))
                elif m.group(1).lower() == "one":
                    alien = True  # "52 in one month and 31 in another"
            if not refs:
                continue
            self._the_rest(start, end, refs, names)
            could_be, where = self._candidates(at, refs[0][0], refs[0][2] != "one", pair)
            if len(could_be) < 2:
                continue
            what = self._what(where, could_be)
            if pair and len(could_be) == 2:
                what = what | {r[3] for r in refs if r[3] in _THINGS and not self._more_than_two(r[3])}
            fits = [r[3] is None or r[3] in what or isinstance(r[3], tuple) and bool(set(r[3]) & what) for r in refs]
            refs = [r for i, r in enumerate(refs) if fits[i] and (r[2] == "one" or r[3] is not None or all(fits[:i]))]  # "one customer bought 8, the other 6"
            early = {n for n in names if n[1] <= refs[0][0]} if refs and where == at else set()
            if not refs or any(self._same(n[2], c) for n in names if n not in early for c in could_be) or self._told_next(at, could_be):
                continue  # "One lasted 8 hours and the other, Fern, lasted 6"
            for spot, (_, f) in self._clauses(start, end, refs, names).items():
                scale = _SCALE_RE.match(text, f.end(), end)
                unit = re.compile(r"[\s-]*[^\W\d_]+").match(text, scale.end() if scale else f.end(), end)
                out[spot] = (tuple(sorted(could_be)), text[f.start():unit.end() if unit else scale.end() if scale else f.end()])
        return out

    def _the_rest(self, start, end, refs, names):
        """"Bracken Farm pays 14 pounds, the other grower 11": the 11 is not Bracken Farm's, but the other one's."""
        others = [r for r in refs if r[2] == "the other"]
        before = self._names(n for n in names if others and n[1] <= others[0][0])
        if others and len(before) == 1 and len(refs) == len(others) and not any(n[0] > others[0][0] for n in names):
            for spot in [s for s, (r, _) in self._clauses(start, end, refs, names).items() if s > others[0][0]]:
                self.left[spot] = self._id(before[0])


def read(spoken, items):
    """``({where a number is: (the names it could be for, the number and its unit as printed)}, {where a number of
    "the other" is: the one name it is not for})``."""
    reader = _Reader(spoken, items)
    return reader.read(), reader.left
