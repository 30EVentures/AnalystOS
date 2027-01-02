"""Verify an AnalystOS seal with the standard library only. Slice 60.

This file is the whole specification of the seal in executable form, kept
small on purpose so a stranger can port it (see ``docs/seal.md``). It imports
nothing from the rest of AnalystOS - not the analyzer, not the model client -
so checking a report does not require trusting, or even installing, the
thing that wrote it. Ed25519 checking needs the ``cryptography`` package; if
it is missing the signature check says so instead of passing.

    python3 -m analystos.l4.seal_verify bundle.json [--public-key B64URL | --key-file F [--expect-key-id ID]]
                                         [--text extracted.txt] [--require-authentic]

Exit code: 0 no check failed, 1 a check failed (or, with ``--require-authentic``,
the seal is not authentic), 2 unreadable or invalid input. **0 does not mean
authentic**: an unsigned seal, a seal with no pinned key, and a run without the
``cryptography`` package all exit 0 with ``authentic`` false. Read ``authentic``
in the JSON, or pass ``--require-authentic`` when a script depends on it.

What a pass means, level by level (reported separately, never merged):

* ``ok``            - the bundle is internally consistent: every fact hashes
                      to what it claims, the facts make the signed Merkle
                      root, the report is the one that was sealed, and every
                      figure the report cites is one of the sealed facts.
* ``authentic``     - additionally, the signature verifies under a public key
                      *you supplied* (a key inside the bundle proves nothing).
* ``content_checked`` - additionally, with the extracted text: it is the text
                      that was sealed, every citation is in it *as a whole
                      number, not merely as a substring*, and every
                      calculation recomputes from its operands.

With the text, ``values_match_citations`` also checks that each quote's (and each
calculation operand's) numeric value equals a number its citation spells, as
printed or times the document's declared scale. Events and prose carry no
numeric value and are not covered. See ``docs/seal.md``.
"""

import base64
import datetime
import hashlib
import json
import math
import re
import sys

SEAL_FORMAT = "analystos-seal/1"
PAYLOAD_VERSION = 1
# Optional payload fields added by Slice 83. Bundles made before it lack them
# and stay valid; a bundle that carries them has them signed with the rest.
ACCOUNTABILITY_FIELDS = ("model_id", "caller_id", "code_version")
# Slice 144 (Flashy plan C-ID-9): who acted and who answers for it. Optional like the
# three above, but with a shape: a typo here would name nobody, so it is refused.
ACTOR_FIELDS = {
    "acting_agent": re.compile(r"^agent:[a-z0-9][a-z0-9-]{0,62}/[a-z0-9][a-z0-9-]{0,62}$"),
    "accountable": re.compile(r"^(person|org)/[a-z0-9][a-z0-9-]{0,62}$"),
}
LEAF_PREFIX = b"\x00"
NODE_PREFIX = b"\x01"

_REF_KEYS = ("fact_index", "value_fact", "delta_fact")
_MAX_REF_DIGITS = 18
_PAST_ANY_FACT = 10 ** 18
_PLACEHOLDER_RE = re.compile(r"\{\{(\d+)\}\}")
_THOUSANDS_SEP_RE = re.compile(r"(?<=\d),(?=\d{3}(?:\D|$))")
_TRAILING_SCALE_RE = re.compile(r"\s*(?:thousand|million|billion|bn|mm|k|m|b)\s*$", re.IGNORECASE)
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
# Units that may touch the number ("200g", "12x"). Other touching letters ("50mn", "2024E") may be
# a size not known here, so that number is not read at all. docs/seal.md prints both lists.
ATTACHED_UNITS = (
    "g gm gms gram grams kg kgs mg mcg µg μg lb lbs oz s sec secs ms mins h hr hrs hour hours d day days wk wks yr yrs "
    "cm km kms nm µm μm in inch inches ft yd mi miles sqm sqft ha l ml cl dl gal bbl w mw kw gw wh kwh mwh gwh twh j kj mj kcal "
    "cal hp v mv kv ma mah ah n kn pa kpa mpa psi hz khz mhz ghz kb mb gb tb kbps mbps gbps db dba lm rpm mph kph kmh ppm px fps "
    "dpi x fold bp bps pp ppt pt pts pct percent").split()
ATTACHED_CODES = "usd eur gbp cad aud chf jpy 円 元 원".split()
# A letter of any alphabet; superscripts and circled numbers are footnote marks.
_LETTER = "[^\\W\\d_\u00aa\u00b2\u00b3\u00b9\u00ba\u02b0-\u02b8\u1d2c-\u1dbf\u2070-\u2079\u2460-\u2473]"
_SCALE_WORDS = {
    "k": 1_000, "thousand": 1_000, "thousands": 1_000, "lakh": 100_000, "lakhs": 100_000,
    "m": 1_000_000, "mm": 1_000_000, "mn": 1_000_000, "mln": 1_000_000, "mio": 1_000_000, "million": 1_000_000, "millions": 1_000_000,
    "crore": 10_000_000, "crores": 10_000_000,
    "b": 1_000_000_000, "bn": 1_000_000_000, "bln": 1_000_000_000, "mrd": 1_000_000_000, "billion": 1_000_000_000, "billions": 1_000_000_000,
    "milliard": 1_000_000_000, "milliards": 1_000_000_000,
    "tn": 10 ** 12, "trn": 10 ** 12, "trillion": 10 ** 12, "trillions": 10 ** 12,
}
_SCALE = "|".join(sorted(_SCALE_WORDS, key=len, reverse=True))
# Sizes of more than one word, and short ones that mean a size only beside a currency.
_LONG_SIZES = {f"{a} {b}": x * _SCALE_WORDS.get(b, 10_000_000) for a, x in (("hundred", 100), ("thousand", 1_000), ("lakh", 100_000), ("million", 1_000_000))
               for b in ("thousand", "lakh", "million", "crore", "cr", "billion", "trillion")}
_MONEY_SIZES = {"t": 10 ** 12, "cr": 10_000_000, "crs": 10_000_000, "l": 100_000, "lac": 100_000, "lacs": 100_000, "mil": 1_000_000, "mill": 1_000_000, "bil": 1_000_000_000}
_SCALE_WORDS.update({**_LONG_SIZES, **_MONEY_SIZES, "hundred": 100})
_SPELLED = "thousands?|millions?|billions?|trillions?|crores?|lakhs?"
# "h" only in lower case ("1H25"). "min" is left out: "45m in 2023" often loses its space.
_UNIT = "|".join("(?-i:h)" if u == "h" else u for u in ATTACHED_UNITS)
# "(?=(...))\\2" takes the longest run of digits and never gives one back: "200g" was read as 20.
# The last branch consumes a number that may not be read, so that no part of it is tried again.
_NUMBER_TOKEN_RE = re.compile(
    r"(\(?-?)\$?\s*"
    rf"(?=(\d+(?:,+\d+)*(?:,+(?!{_LETTER}|[\d,]))?(?:\.\d+|\.(?!{_LETTER}|\d)|\.(?=(?:{_SCALE})(?!{_LETTER})))?|\.\d+))\2"
    rf"(?:\s*({_SCALE})?(?!{_LETTER}|\.{_LETTER}\b)"
    rf"|(?P<unit>(?=x\d|(?:{_UNIT})(?!{_LETTER}|\d)))"
    rf"|(?=[\u5186\u5143\uc6d0]|(?:{'|'.join(ATTACHED_CODES)})(?!{_LETTER}|\d|\s*(?:{_SCALE})\b))"
    r"|(?P<unread>))",
    re.IGNORECASE,
)
_SIGNS = "$\u20ac\u00a3\u00a5\u20b9\u20a9\u20bd\u20ba\u20aa\u20ab\u20b1\u0e3f"
_MONEY_BEFORE_RE = re.compile(
    rf"(?:[{_SIGNS}]|\b(?:USD|EUR|GBP|CAD|AUD|CHF|JPY|INR|SEK|NOK|DKK|CNY|RMB|HKD|SGD|NZD|BRL|MXN|ZAR|KRW|Rs\.?))\s*$")


def _touches_unit(text, match):
    """True if a unit that is not a rate touches the number: "200g", but not "12x" or "25bps"."""
    return match.group("unit") is not None and not _RATE_AFTER_RE.match(text, match.end())


def _money_with_unit(text, match):
    """"$45min", from "$45m in"; a rate after a currency is fine ("USD 2.0x")."""
    return _touches_unit(text, match) and bool(
        "$" in match.group(0) or _MONEY_BEFORE_RE.search(text[max(0, match.start() - 8):match.start()]))


# A minus sign before the number and its currency. After a digit, a letter or a bracket a dash is a range
# or a hyphen ("10-20", "Q3-2026"), and one with a space after it starts a list, except in a table cell.
_MONEY_MARK = rf"(?:[A-Z]{{0,3}}[{_SIGNS}]|[A-Z]{{3}}\b)\s?"
_NEGATIVE_RE = re.compile(
    rf"(?:(?:^|(?<=[^\w%)\]]))[-\u2212]|(?:(?<=\|)|(?<=\|\s)|(?<=\())[-\u2212\u2013]\s?|(?:^|(?<=[|(])|(?<=[^\d\s]\s))\u2013)(?:{_MONEY_MARK})?$"
    rf"|\b(?:[Nn]egative|(?:was|is|were|of|at|to)\s+minus)\s+(?:{_MONEY_MARK})?$")
_OPEN_BRACKET_RE = re.compile(rf"\(\s?-?\s?(?:{_MONEY_MARK})?$")
_LEADS_TO_RE = re.compile(rf"(?:^|[|:(]|\b(?:of|was|were|is|are|to|at|from|by|and|or|versus|vs\.?|with)|[{_SIGNS}])\s*$", re.IGNORECASE)


def _bracketed(text, start, end, sized):
    """True if the brackets round a number make it negative. They must close right after it, so
    "(40.3% of revenue)" is an aside, and so is "RMB 27.7 billion (US$3.8 billion)"."""
    opened = _OPEN_BRACKET_RE.search(text[max(0, start - 8):start])
    if not opened:
        return False
    closed = re.match(rf"\s?(?:(?:{_SCALE})\b)?\s?(?:%|x\b|bps\b)?\s?(?:\)|\|)", text[end:end + 16], re.IGNORECASE)
    if not closed:
        return end >= len(text.rstrip())  # a quote cut off there
    return not sized or bool(_LEADS_TO_RE.search(text[:start - (len(opened.group(0)))][-24:]))


class _Number:
    """One number in a text: the pattern's match, with a size word found beyond it."""

    __slots__ = ("_match", "_word", "_end")

    def __init__(self, match, word=None, end=None):
        self._match, self._word, self._end = match, word or match.group(3), end or match.end()

    def group(self, *names):
        found = tuple(self._word if n == 3 else self._match.string[self.start():self._end] if n == 0 else None if n == "unit" and self._word else self._match.group(n)
                      for n in names or (0,))
        return found if len(found) > 1 else found[0]

    def start(self, name=0):
        return self._match.start(name)

    def end(self):
        return self._end

    @property
    def value(self):
        """Its size with its own word applied, or ``None`` when it is too long to be a number."""
        value = float(self._match.group(2).replace(",", "")) * (_SCALE_WORDS[self._word.lower()] if self._word else 1)
        if not math.isfinite(value):
            return None
        text, start = self._match.string, self._match.start(2)
        negative = _bracketed(text, start, self._match.end(2), bool(self._word)) or _NEGATIVE_RE.search(text[max(0, start - 24):start])
        return -value if negative else value


# "(200) million", "$200-million": the size word is not next to the digits.
_WORD_AFTER_BRACKET_RE = re.compile(rf"\s*\)\s*({_SCALE})(?!{_LETTER})", re.IGNORECASE)
_WORD_AFTER_HYPHEN_RE = re.compile(rf"[-\u2010\u2011]({_SPELLED})(?!{_LETTER})", re.IGNORECASE)
# "\u20b95 thousand crore", "$3 hundred million", "\u20b9450 Cr", "$5 mil".
_LONG_SIZE_RE = re.compile(r"\s{0,3}\b(hundred|thousand|lakh|million)[\s-]{1,3}(thousand|lakh|million|crore|cr|billion|trillion)s?\b|\s{0,3}\b(hundred)\b", re.IGNORECASE)
_MONEY_SIZE_RE = re.compile(rf"\s?((?-i:[TtL])|crs?|lacs?|mill?|bil)(?!{_LETTER}|\d)", re.IGNORECASE)
# "MSEK 412", "12.5 MEUR", "TEUR 450", "USDm 40", "\u20ac in one word": the size is joined to the currency. T is thousand here.
_JOINED_SIZES = {"t": 1_000, "k": 1_000, "m": 1_000_000, "mio": 1_000_000, "mn": 1_000_000, "mm": 1_000_000, "bn": 1_000_000_000, "mrd": 1_000_000_000}
_JOINED_CODES = "USD|EUR|GBP|CAD|AUD|CHF|JPY|INR|SEK|NOK|DKK|CNY|RMB|HKD|SGD|NZD|BRL|ZAR|KRW|PLN"
_JOINED = (rf"(?-i:(?P<%s>[TtkKmM]|Mio\.?\s?|Mrd\.?\s?|bn)(?:{_JOINED_CODES}|\u20ac)|(?:{_JOINED_CODES})(?P<%s>k|K|m|M|mn|mm|bn|Mio|Mrd))(?!{_LETTER})")
_JOINED_BEFORE_RE = re.compile(rf"(?<!{_LETTER})" + _JOINED % ("a", "b") + r"\s*[(\-\u2212]?\s*$")
_JOINED_AFTER_RE = re.compile(r"\s{0,2}\)?\s{0,2}" + _JOINED % ("a", "b"))
# "$200 to $250 million", "1.2-1.4bn": the first number has the second one's size.
_RANGE_RE = re.compile(
    rf"[^\S\n]*(?:[-\u2010-\u2014]|\b(to|and)\b)[^\S\n]*(?:[A-Z]{{0,3}}[{_SIGNS}]|[A-Z]{{3}}\b)?[^\S\n]*(\d[\d,]*(?:\.\d+)?)[\s-]*({_SCALE})(?!{_LETTER})",
    re.IGNORECASE)
_BETWEEN_RE = re.compile(rf"\bbetween\s+(?:[A-Z]{{0,3}}[{_SIGNS}]|[A-Z]{{3}}\b)?\s*$", re.IGNORECASE)
_GROUPED_RE = re.compile(r"\d+(?:\.\d*)?|\.\d+|\d{1,3}(?:,\d{2,3})*,\d{3}(?:\.\d*)?")


_MISREAD = [re.compile(p, re.IGNORECASE) for p in (
    r"\s?[\u00bc-\u00be\u2150-\u215e]|/\d|\s\d/\d",
    r"\d/$",
    r"\s?[x\u00d7*]\s?10(?:\s?\^|[\u2070-\u209f\u00b2\u00b3\u00b9]|\*\*)|\s?\^|\*\*\d",
    r"\^-?$",
    r"[\u2070-\u209f\u00b2\u00b3\u00b9]",
    r"\d[.,'\u2019]$",
    r"['\u2019]\d{3}(?!\d)|[.,]\d",
    r"(?<![\d.,])\d{1,3}[\u00a0\u202f\u2009]$",
    r"\d{3}(?!\d)",
    r"\d{1,3}",
    r"[\u00a0\u202f\u2009]\d{3}(?!\d)",
    r"(?<![\d.,])\d{1,3} $",
    r"\d{3}(?!\d)",
    r"\d{1,3}",
    rf"(?: \d{{3}})+(?:[.,]\d+)?\s*(?:{_SPELLED}|bn|mn|mln|mio|bln)(?!{_LETTER})",
)]


def _misreadable(text, match):
    """True where the digits may be part of a number written another way: "12,5", "1.234,56",
    "1'234", "NOK 1 234 million". Such a number is not read."""
    start, end = match.start(2), match.end(2)
    digits = match.group(2)
    if not _GROUPED_RE.fullmatch(digits.rstrip(",")):
        return True
    before, after = text[max(0, start - 5):start], text[end:end + 5]
    if _MISREAD[0].match(after) or _MISREAD[1].search(before):
        return True  # "5\u215b%", "5 1/8%"
    if _MISREAD[2].match(text[end:end + 9]) or _MISREAD[3].search(before):
        return True  # "5 x 10^8"
    if digits == "10" and _MISREAD[4].match(after):
        return True
    if (digits[0] == "0" and len(digits) == 3 and re.search(r"\d $", before)) or re.match(r" 0\d\d(?!\d)", after):
        return True  # "93 000 tonnes"
    if digits[0] == "." and before[-1:].isdigit():
        return True  # the end of "1.2.3"
    if _MISREAD[5].search(before) or _MISREAD[6].match(after):
        return True
    if _MISREAD[7].search(before) and _MISREAD[8].match(digits):
        return True
    if _MISREAD[9].fullmatch(digits) and _MISREAD[10].match(after):
        return True
    grouped = _MISREAD[11].search(before) and _MISREAD[12].match(digits)
    if grouped and match.group(3) and len(match.group(3)) > 1:
        return True
    return bool(_MISREAD[13].fullmatch(digits) and _MISREAD[14].match(text[end:end + 40]))


def _numbers(text):
    """A ``_Number`` for every number in ``text`` that can be read."""
    for match in _NUMBER_TOKEN_RE.finditer(text):
        if _misreadable(text, match):
            continue
        if not match.group(3):
            money = "$" in match.group(0) or _MONEY_BEFORE_RE.search(text[max(0, match.start() - 8):match.start()])
            joined = _JOINED_BEFORE_RE.search(text[max(0, match.start(2) - 16):match.start(2)]) or _JOINED_AFTER_RE.match(text, match.end(2))
            if joined:
                size = (joined.group("a") or joined.group("b")).strip(". ").lower()
                yield _Number(match, {1_000: "k", 1_000_000: "million", 1_000_000_000: "bn"}[_JOINED_SIZES[size]], max(match.end(), joined.end()) if joined.re is _JOINED_AFTER_RE else None)
                continue
            short = _MONEY_SIZE_RE.match(text, match.end(2))
            if short:  # a size after a currency; tonnes, a credit, a footnote or a name elsewhere
                rupees = re.search(r"(?:\u20b9|Rs\.?|INR)\s*$", text[max(0, match.start(2) - 6):match.start(2)])
                if money and (rupees or short.group(1) != "L"):
                    yield _Number(match, short.group(1), short.end())
                    continue
                if short.group(1) not in ("t", "L"):  # "450 t" is tonnes and "85 L" litres
                    continue
        long = _LONG_SIZE_RE.match(text, match.end(2))
        if long:
            yield _Number(match, long.group(3) or f"{long.group(1)} {long.group(2)}".lower(), long.end())
            continue
        if match.group("unread") is not None or _money_with_unit(text, match):
            continue
        if not match.group(3) and match.group("unit") is None:
            word = _WORD_AFTER_BRACKET_RE.match(text, match.end()) if "(" in match.group(1) else None
            word = word or _WORD_AFTER_HYPHEN_RE.match(text, match.end())
            if word:
                yield _Number(match, word.group(1), word.end())
                continue
            other = _RANGE_RE.match(text, match.end())
            if other and ((other.group(1) or "").lower() != "and" or _BETWEEN_RE.search(text[max(0, match.start() - 20):match.start()])):
                if float(match.group(2).replace(",", "")) <= float(other.group(2).replace(",", "")):
                    yield _Number(match, other.group(3))
                continue  # "from $900 to $1.2 million": 900 of what is not said
        yield _Number(match)


# Every currency code read as one, wider than the list a unit may not follow above.
CURRENCY_CODES = "USD|EUR|GBP|CAD|AUD|CHF|JPY|INR|SEK|NOK|DKK|CNY|RMB|HKD|SGD|NZD|BRL|MXN|ZAR|KRW|PLN|AED|SAR|ILS|TRY|THB|MYR|IDR|HUF|CZK|TWD|PHP|VND|CLP|COP|ARS|EGP|NGN|KES|PKR|BDT|LKR|QAR|KWD|BHD|OMR|RON|BGN|UAH|ISK|RUB|KZT|MAD|GHS"


# --- the size a heading declares ------------------------------------------------------
_CURRENCY = (
    rf"(?:(?-i:[A-Z]{{1,3}})?\$|[{_SIGNS}]|(?-i:{CURRENCY_CODES}|Rs|RM|kr)\b\.?|(?-i:R)(?=\s?(?:mn?|million|bn|billion|'?000)\b)"
    r"|(?:(?:U\.?\s?S\.?|United States|Canadian|Australian|Hong Kong|Singapore|New Zealand)\s+)?dollars\b|euros?\b|pounds?(?:\s+sterling\b|\b(?!\s+of\b))|sterling\b"
    r"|(?:Japanese\s+)?yen\b|(?:Indian\s+)?rupees\b|(?:Swiss\s+)?francs\b|(?:(?:Norwegian|Swedish|Danish)\s+)?(?:kroner|kronor|krone)\b|renminbi\b|yuan\b)")
_PLURAL = "thousands|millions|billions|trillions|crores?|lakhs?|lacs?"
_THOUSANDS = "(?:['\u2019]?000(?:['\u2019]?s)?)"
_SHORT = f"crs?|lacs?|mil|bil|b|m|mn|mm|mln|mio|bn|bln|tn|trn|k|{_THOUSANDS}"
_EDGE_BEFORE, _EDGE_AFTER = r"(?:(?<=\()|(?<=\|)|(?<=\n)|^)[^\S\n]*", r"(?=[^\S\n]*(?:[,;)|\n]|$))"
_SCALE_DECLARATION_RE = re.compile(
    rf"\bin\s+(?:{_CURRENCY}\s*)?(?:(?:hundreds|tens)\s+of\s+)?(?P<a>{_PLURAL}|{_THOUSANDS})(?!\w|,\d)"                      # in millions, in £ millions, in 000s
    rf"|\bin\s+{_CURRENCY}\s*(?P<b>{_SCALE}|{_THOUSANDS})(?!\w|,\d)"                            # in NOK million, in €m
    rf"|\bin\s+(?P<c>{_SCALE}|mil|bil|crs?|lacs?)\.?\s*(?:of\s+)?{_CURRENCY}(?!\s?\d)"                              # in million euros
    rf"|\b(?:(?:hundreds|tens)\s+of\s+)?(?P<d>{_PLURAL})\s+of\s+{_CURRENCY}(?!\s?\d)"                                        # thousands of U.S. dollars
    rf"|(?<![\w.]){_CURRENCY}\s?(?P<e>(?-i:mm|m|M|MM|mn|mln|mil|bn|Bn|BN|B|tn|k|K|[Cc]rs?|[Ll]acs?)|{_THOUSANDS})(?!\w|,?\s?\d)(?<!\d\s\$000)"  # £m, $'000
    rf"|{_EDGE_BEFORE}(?:{_CURRENCY}\s*,?\s*)(?P<f>{_SPELLED}|{_SHORT}){_EDGE_AFTER}"           # (NOK million), | EUR millions |
    rf"|\([^\S\n]*(?P<g>{_PLURAL}|{_THOUSANDS})(?:\s+omitted)?{_EDGE_AFTER}"                                  # (millions), (000s)
    rf"|{_EDGE_BEFORE}(?P<h>{_SPELLED})\s+{_CURRENCY}{_EDGE_AFTER}"                           # (millions USD)
    rf"|{_CURRENCY}\s*,?\s*in\s+(?P<i>{_SCALE}|crs?|lacs?|{_THOUSANDS})\b(?!\s?\d)"                 # $ in MM
    rf"|\bunits?\s*:\s*(?:(?P<n>10|100)\s+)?(?:{_CURRENCY}\s*)?(?P<j>{_SPELLED})\b"                # Unit: million yen
    rf"|(?:^|(?<=\n))[^\S\n]*\(\s*(?P<o>10|100)\s+(?P<k>{_SPELLED})\s+{_CURRENCY}\s*\)"             # (100 million yen)
    rf"|(?<![\w])" + _JOINED % ("p", "q") + r"(?!\s*[(\-\u2212]?\s*\d)(?<!\d\s.{4})(?<!\d.{4})"    # MSEK, EURm, TEUR
    rf"|(?:\bin\s+|(?:^|(?<=\n))[^\S\n]*)(?P<l>{_CURRENCY}\s*1[,.]?000)(?![\d,.])",               # in NOK 1,000
    re.IGNORECASE,
)


# A corner cell or a bracket on a line of its own: "NOK 1,000 | 2026", "(in units of 100 million yen)", "(RMB ten thousand)".
# Read from a short piece with single spaces, so that no long line is ever searched for it.
_UNITS_OF_RE = re.compile(
    rf"(?:(?:all )?(?:figures|amounts|values|units?)(?: are)? ?:? ?)?(?:in )?(?:units? of )?(?:{_CURRENCY} ?,? ?)?(?:in )?"
    rf"(?:(10{{0,2}}|1[,. ]?000|ten|hundred) ?)(?:({_SPELLED}) ?)?(?:of )?(?:{_CURRENCY})?", re.IGNORECASE)
_LINE_START_RE = re.compile(r"^[^|\n]{2,80}(?=\||$)", re.MULTILINE)
_TIMES = {"1": 1, "10": 10, "ten": 10, "100": 100, "hundred": 100, "1000": 1_000}


def _units_of(match):
    """The size a corner cell or a line in brackets declares in this shape, or ``None``."""
    piece = " ".join(match.group(0).split())
    cell = match.end() < len(match.string) and match.string[match.end()] == "|"
    if piece[:1] == "(" and piece[-1:] == ")":
        piece = piece[1:-1].strip()
    elif not cell and not re.search(r"\bin (?:ten|hundred|10|100|1[,. ]?000)\b", piece, re.IGNORECASE):
        return None
    found = _UNITS_OF_RE.fullmatch(piece)
    if not found or not re.search(rf"{_CURRENCY}|\bin\b|\bunits?\b", piece, re.IGNORECASE):
        return None
    size, word = _TIMES[re.sub(r"[,. ]", "", found.group(1)).lower()], found.group(2)
    return size * _SCALE_WORDS[word.lower()] if word else size if size == 1_000 else None


def _declarations(text):
    """``(match, multiplier)`` for every place ``text`` declares the size of its amounts."""
    for match in _LINE_START_RE.finditer(text):
        size = _units_of(match)
        if size:
            yield match, size
    for match in _SCALE_DECLARATION_RE.finditer(text):
        joined = match.group("p") or match.group("q")
        if joined:
            yield match, _JOINED_SIZES[joined.strip(". ").lower()]
            continue
        word = next(g for g in match.group("a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l") if g)
        size = 1_000 if "000" in word else _SCALE_WORDS[word.lower()]
        times = re.search(r"\b(hundreds|tens)\s+of\b", match.group(0), re.IGNORECASE)
        size *= int(match.group("n") or match.group("o") or (1 if not times else 100 if times.group(1).lower() == "hundreds" else 10))
        yield match, size


def normalize(value):
    """Make a value canonical-JSON-safe: every number becomes a string
    (``repr`` for a float, ``str`` for an int), so no verifier has to agree
    with another about how to print a float. Booleans and null stay."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValueError("cannot seal a NaN or infinite number")
        return repr(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return {str(k): normalize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [normalize(v) for v in value]
    raise ValueError(f"cannot seal a value of type {type(value).__name__}")


def canonical_bytes(value):
    """Keys sorted at every level, no whitespace, UTF-8, non-ASCII unescaped."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def fact_hash(record):
    return sha256_hex(canonical_bytes(record))


def leaf_hash(key, content_hash):
    return sha256_hex(LEAF_PREFIX + f"{key}\0{content_hash}".encode("utf-8"))


def node_hash(left_hex, right_hex):
    return sha256_hex(NODE_PREFIX + bytes.fromhex(left_hex) + bytes.fromhex(right_hex))


def merkle_root(leaves):
    """``leaves``: (key, leaf_hex) pairs. Sorted by key; an odd node is
    promoted unchanged. ``None`` for no leaves."""
    level = [h for _, h in sorted(leaves, key=lambda kv: kv[0])]
    if not level:
        return None
    while len(level) > 1:
        nxt = []
        for i in range(0, len(level), 2):
            nxt.append(node_hash(level[i], level[i + 1]) if i + 1 < len(level) else level[i])
        level = nxt
    return level[0]


def match_key(text):
    """The folding used to compare a citation with the source: lowercase,
    unify dashes, drop ``$`` and ``|``, strip thousands separators, collapse
    whitespace."""
    t = text.lower().replace("–", "-").replace("—", "-").replace("−", "-")
    t = t.replace("$", " ").replace("|", " ")
    t = _THOUSANDS_SEP_RE.sub("", t)
    return " ".join(t.split())


_DIGITS = frozenset("0123456789")


def _digit_before(text, i):
    """True if an ASCII digit, or a '.'/',' that itself follows a digit, is
    immediately before index ``i`` - i.e. ``i`` sits inside a longer number."""
    if i == 0:
        return False
    c = text[i - 1]
    return c in _DIGITS or (c in ".," and i >= 2 and text[i - 2] in _DIGITS)


def _digit_after(text, j):
    """True if an ASCII digit, or a '.'/',' that is itself followed by a
    digit, is immediately at index ``j`` - i.e. the match continues past ``j``
    into a longer number."""
    if j >= len(text):
        return False
    c = text[j]
    return c in _DIGITS or (c in ".," and j + 1 < len(text) and text[j + 1] in _DIGITS)


def found_as_whole(key, folded_text):
    """True if ``key`` occurs in ``folded_text`` without being part of a
    longer number (Slice 75: a citation used to match as a plain substring,
    so "22.4" was found "in" "122.4" or "22.45"). A key that starts with a
    digit must not have a digit, or a '.'/',' joined to a digit, right before
    it; a key that ends with a digit must not have one right after it. A
    sentence-ending full stop or a list-separating comma does not count. If
    one occurrence fails, later occurrences are tried."""
    start = 0
    while True:
        i = folded_text.find(key, start)
        if i < 0:
            return False
        j = i + len(key)
        starts_inside = key[0] in _DIGITS and _digit_before(folded_text, i)
        ends_inside = key[-1] in _DIGITS and _digit_after(folded_text, j)
        if not starts_inside and not ends_inside:
            return True
        start = i + 1


def citation_in_text(citation, folded_text):
    key = match_key(citation)
    if not key:
        return False
    if found_as_whole(key, folded_text):
        return True
    stripped = _TRAILING_SCALE_RE.sub("", key).strip()
    return bool(stripped) and stripped != key and found_as_whole(stripped, folded_text)


def parse_numbers(text):
    """Every number ``text`` spells, in order: ``$`` and commas stripped, a trailing scale word
    applied, a leading ``-`` or ``(`` making it negative. A number is read whole or not at all."""
    return [number.value for number in _numbers(text) if number.value is not None]


def detect_scale(text):
    """The multiplier a document declares once ("in millions" -> 1_000_000); the
    largest if several; 1 if none."""
    found = {size for _, size in _declarations(text)}
    return max(found) if found else 1


def _has_own_scale_word(text):
    """True if ``text`` spells its own scale word anywhere ("$1.2 million"), as
    opposed to being a bare number a document-wide scale declaration applies to
    ("1,842.0"). Mirrors ``analystos.l2.analyze._has_own_scale_word`` (Slice 103)
    so this independent verifier reaches the same verdict as the analyzer."""
    for match in _numbers(text):
        if match.group(3):
            return True
    return False


# --- what a document-wide "in millions" applies to (Slice 157 follow-up) ------------
# It applies to amounts. It used to be applied to every number without its own scale word,
# so "40.3%" could never verify and "7,840 people" verified as 7.84 billion. Each number is
# now read from its own surroundings: UNIT is printed at its real size (a percentage, a
# per-share figure, a count), AMOUNT takes the declared scale, UNCLEAR could be either. UNIT
# and AMOUNT need positive evidence; a new wording that gives none should stay UNCLEAR.

UNIT, AMOUNT, UNCLEAR = "unit", "amount", "unclear"


def _words(pattern):
    return re.compile(pattern, re.IGNORECASE)


_RATE_AFTER_RE = _words(r"\s*\)?\s*-?(?:%|(?:per\s?cent|pct|percentage|basis[\s-]+points?|bps?|ppt?|points?|pts?|times|x|-?fold)\b)")
_PER_SHARE = r"per\s+(?:[a-z]+\s+){0,3}(?:shares?|ads|warrant)\b"
_PER_SHARE_AFTER_RE = _words(rf"\s*(?:(?:basic|diluted)\s+)?(?:{_PER_SHARE}|a\s+share\b)")
_PER_SHARE_LABEL_RE = _words(rf"\b{_PER_SHARE}|\beps\b")
_PER_SHARE_FILLER = frozenset(
    "a an the was were is are be of at to from by in and for or rose fell increased decreased grew declined improved reached "
    "expected reported approximately about basic diluted adjusted quarter year period first second third fourth fiscal same".split())
# "$9.99 per month", "$9.85/Boe", "$1,000 each", "$3.9 trillion"
_OTHER_BASIS_AFTER_RE = _words(
    r"\s*(?:/\s*[a-z]|(?:per|each|every)\b|trillion\b|tn\b|hundred\b|crore\b|lakh\b"
    r"|an?\s+(?:year|quarter|month|week|day|unit|customer|user|seat)\b(?!\s+(?:earlier|ago|before|prior)))")
_PERCENT_RE = _words(r"\d[\d,.]*\s*(?:%|per\s?cent\b|bps\b|basis points\b)")
_PERCENT_LABEL_RE = _words(r"%|\b(?:per\s?cent|pct|percentage(?! (?:rents?|leases?)\b)|bps|basis points)\b")
_NAMED_RATE_RE = _words(
    r"\b(?:tax|churn|occupancy|retention|utili[sz]ation|vacancy|attrition|conversion|combined|loss|expense|efficiency|current|"
    r"coverage|payout|capital|leverage)\s+(?:rate|ratio)\s*$|^\W*(?:[a-z-]+\s+)?churn\s*$")
_VAGUE_LABEL_RE = _words(
    r"\b(?:margins?|growth|variance|ratio|rate|churn|yields?|multiple|coverage|roe|roa|roic|roce|rotce|cet1|tier|occupancy|leverage|"
    r"comparable|same-store|same store|like-for-like|arpu|arppu|arr above|revpar|adr|nps|utili[sz]ation|retention|penetration|"
    r"basic|diluted|score|index|return on|over \w+ days|percent|to (?:total|(?:adjusted )?ebitda|equity|deposits?)|days|turns|turnover|cycle|gross-up|yoy|headcount)\b"
    r"|\btotal capital\b|\bchange\b(?! in (?:cash|fair|work|operat|account|inventor|receiv|payab|other|deferred|net))|\$\s*/|/\s*[a-z]")
_PRICE_LABEL_RE = _words(r"\bper\s+(?!cent\b)[a-z]|\b(?:average|averaged|price|priced|prices|wage|closed at|brent|wti|crude)\b")
_AVERAGE_BALANCE_RE = _words(r"\baverage\s+(?:[a-z-]+\s+){0,2}(?:loans|assets|deposits|liabilities|equity|debt|borrowings|balances?)\s*$")
_PER_SHARE_KIN_RE = _words(r"\b(?:dividends?|stock|fair value|book value|option|warrant)\b")
_PART_OF_RE = _words(r"\b(?:for|used|numerator|denominator|effect|impact|computing|calculat\w+)\b")
_STRONG_COUNT_RE = _words(
    r"^\W*(?:total\s+)?number of (?!.*\b(?:shares?|options?|warrants?|customers|subscribers|users|members|accounts)\b)"
    r"|^\W*(?:(?:total|full-time|part-time|average)\s+)*(?:employees|ftes?)\W*(?:\(.*\))?\s*$"
    r"|^\W*(?:net\s+)?new (?:clinics|stores|locations|hospitals|branches|hires)\s*$"
    r"|^\W*days (?:sales|payables?|inventory)\b.{0,20}$|^\W*d[sip]o\s*$")
_HEADCOUNT_END_RE = _words(r"\b(?:headcount|number of (?:employees|people|staff|stores|clinics|customers|subscribers|locations))$")
_COUNT_RE = _words(
    r"\b(?:people|persons?|employees?|associates|staff|workers?|personnel|ftes?|positions?|jobs?|roles?|customers?|clients?|"
    r"subscribers?|subscriptions?|users?|members?|patients?|physicians?|doctors?|nurses?|students?|households?|accounts|merchants?|"
    r"suppliers?|vendors?|partners?|shareholders?|clinics?|hospitals?|cent(?:re|er)s?|stores?|shops?|branches|branch|offices?|"
    r"sites?|locations?|facilities|facility|plants?|warehouses?|restaurants?|hotels?|rooms?|beds?|properties|buildings?|homes?|"
    r"vehicles?|aircraft|ships?|vessels?|trucks?|rigs?|wells?|atms|countries|country|states|provinces?|cities|markets|segments?|"
    r"products?|visits?|scans?|tests?|orders?|transactions?|shipments?|deliveries|trips?|flights?|downloads?|installs?|contracts?|"
    r"agreements?|patents?|licen[cs]es?|claims?|cases?|lawsuits?|incidents?|units?|tonnes?|tons?|barrels?|ounces?|pounds?|"
    r"kilograms?|kg|seats?|litres?|liters?|gallons?|kilomet(?:re|er)s?|km|miles?|acres?|hectares?|megawatts?|mw|gw|square|"
    r"days?|weeks?|months?|years?|hours?|minutes?|quarters?)\b")
_SECURITY_RE = _words(r"\b(?:shares?|warrants?|options?)\b")
_SECURITY_AMOUNT_RE = _words(r"\b(?:re)?purchases? of\b|\bproceeds\b|\bissuance of\b|\bcost\b")
_MONEY_RE = _words(
    r"\b(?:revenues?|sales|income|profits?|loss(?:es)?|earnings|costs?|expenses?|cash|debt|ebitda|ebit|assets?|liabilit(?:y|ies)|"
    r"capital|capex|expenditures?|dividends?|proceeds|tax(?:es)?|interest|payables?|receivables?|inventor(?:y|ies)|equity|"
    r"amorti[sz]ation|depreciation|dollars|backlog|bookings|billings|consideration|goodwill|borrowings?|loans?|notes|fees?|"
    r"savings|damages|spend(?:ing)?|funding|payments?|provisions?|deposits?|premiums?|turnover|guidance|equipment|securities|"
    r"compensation|obligations|charge-offs|administrative|research and development|technology and development|"
    r"sales and marketing)\b")
# With a currency sign, a verb of paying is evidence enough: "returned $412 to shareholders".
_PAID_RE = _words(r"\b(?:returned|invested|spent|paid|repaid|raised|(?:re)?purchased?|(?:re)?purchases|acquired|contributed|borrowed|drew|totall?ed|totall?ing)\b")
_ROW_SCALE_RE = _words(rf"\((?:\$\s*)?(?:in\s+)?(?:thousands|millions|billions|000s?|000's|mm|mn|bn)\b|{_SCALE_DECLARATION_RE.pattern}")


def _row_scale(label):
    """The size a row states for itself ("Revenue (\u00a3m)"), or UNCLEAR if it states two."""
    sizes = {size for _, size in _declarations(label)}
    return sizes.pop() if len(sizes) == 1 else UNCLEAR


_PLAIN_WORD = frozenset(
    "a an the in on of at for from to and or but with by as is was were are be been compared versus vs against than while which "
    "during up down over under after before since until between through respectively at both when where because also including "
    "excluding net gross".split())
_COMPARED_RE = _words(r"\b(?:compared (?:with|to)|versus|vs\.?|up from|down from|from|against)\s*(?:[$\u20ac\u00a3\u00a5]|\b[A-Z]{3})?\s*\(?$")
_CALENDAR_BEFORE_RE = _words(r"(?:\b(?:jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.?\s+|\bFY\s*'?|\b[QH])$")
_CURRENCY_BEFORE_RE = re.compile(r"(?:[$\u20ac\u00a3\u00a5]|\b(?:USD|EUR|GBP|CAD|AUD|CHF|JPY))\s*$")
_FOOTNOTE_AFTER_RE = re.compile(r"\s*(?:\(\w{1,2}\)|\*+)?\s*\)?\s*$")
_BARE_CELL = frozenset(("", "$", "%", ")", "\u20ac", "\u00a3", "\u00a5"))
_LETTER_RE = re.compile(r"[^\W\d_]|%")
_LINKING = frozenset("was were is are of at".split())
_NEARBY = 160  # characters of context read on each side of a number


def _digits(match):
    return match.group(2).replace(",", "").rstrip(".")


def _cents(digits):
    """"2.31": two decimals and under a thousand, the shape of a price or a per-share figure."""
    return bool(re.fullmatch(r"\d{0,3}\.\d\d", digits))


def _skipped(text, match):
    """True for a date, or for a number with a unit touching it that is not a rate. Only used where
    a scale is declared: there "1,842d" and "1,842in 2023" are amounts beside a footnote or a word."""
    if _touches_unit(text, match):
        return True
    if "$" in match.group(0) or match.group(3):
        return False
    return bool(re.fullmatch(r"(?:19|20)\d\d", match.group(2).rstrip(".,"))
                or _CALENDAR_BEFORE_RE.search(text[max(0, match.start(2) - 20):match.start(2)]))


def _label_class(label, digits):
    """What a row label says about a bare number beside it, or ``None``."""
    label = _PERCENT_RE.sub(" ", label[:_NEARBY])
    if _ROW_SCALE_RE.search(label):
        return _row_scale(label)  # "ARR (in millions)"
    if _PER_SHARE_LABEL_RE.search(label):
        return UNIT if "." in digits and not _PART_OF_RE.search(label) else UNCLEAR
    if _PERCENT_LABEL_RE.search(label):
        return UNIT if len(digits.split(".")[0]) <= 3 else UNCLEAR
    if re.search(r"\b(?:market|wallet|audience)\s+share\b|\bshare of (?!.*\b(?:profits?|loss(?:es)?|results?|income|earnings))", label, re.IGNORECASE):
        return UNCLEAR
    if _SECURITY_RE.search(label):
        if _SECURITY_AMOUNT_RE.search(label):
            return AMOUNT
        if "." in digits:
            return UNCLEAR if _cents(digits) else AMOUNT
        return UNIT if len(digits) >= 7 else UNCLEAR  # "except share data" is printed in full
    if _NAMED_RATE_RE.search(label):
        return UNIT if len(label.split()) <= 4 and not _PART_OF_RE.search(label) else UNCLEAR
    if _VAGUE_LABEL_RE.search(label):
        return UNCLEAR  # "Gross margin" heads both 40.3 (percent) and 1,458 (dollars)
    if _STRONG_COUNT_RE.search(label):
        return UNIT if "." not in digits and (len(digits) > 3 or "employee" not in label.lower()) else UNCLEAR
    if _AVERAGE_BALANCE_RE.search(label):
        return AMOUNT
    if _PRICE_LABEL_RE.search(label) or (_cents(digits) and _PER_SHARE_KIN_RE.search(label)):
        return UNCLEAR
    if _MONEY_RE.search(label):
        # "Production taxes | 3.47" may be a cost per barrel; a heading that says so can be lost
        return UNCLEAR if _cents(digits) else AMOUNT
    if _COUNT_RE.search(label) and "." not in digits:
        return UNCLEAR  # "Clinics" may be a count of clinics or a segment called Clinics
    return None


def _header_class(header):
    """What a column header says about the numbers under it, or ``None``."""
    header = _PERCENT_RE.sub(" ", header[:_NEARBY])
    if _PER_SHARE_LABEL_RE.search(header) and "except" not in header.lower():
        return UNIT
    if _PERCENT_LABEL_RE.search(header):
        return UNIT
    if "$" in header:
        return None
    if re.search(r"\b(?:change|chg|var|variance|growth|yoy|qoq|rate|ratio|margin|shares|units|number|count|price|average)\b|\b[yq]/[yq]\b",
                 header, re.IGNORECASE) and "except" not in header.lower():
        return UNCLEAR
    return None


def _section_class(label):
    """UNIT or UNCLEAR where a heading row puts the rows below it outside the declared scale."""
    if _SCALE_DECLARATION_RE.search(label):
        return None  # "(in millions, except per share data)"
    if _PER_SHARE_LABEL_RE.search(label):
        return UNCLEAR if _PART_OF_RE.search(label) or re.search(r"\bshares\b", label, re.IGNORECASE) else UNIT
    if _PERCENT_LABEL_RE.search(label) or re.search(
            r"\bper\s+[a-z]|\bnumber of\b|\b(?:ratios?|metrics|statistics|kpis?|operating data|store count|shares?|rates?|margins?|growth)\b", label, re.IGNORECASE):
        return UNCLEAR
    return None


def _row_class(label, digits, section):
    named = _label_class(label, digits)
    if isinstance(named, int):
        return named
    if section and named != UNIT:
        basis = re.match(r"\W*(?:basic|diluted)\b", label, re.IGNORECASE)
        return UNIT if section == UNIT and basis and _cents(digits) and not _SECURITY_RE.search(label) else UNCLEAR
    return named


def _prose_class(text, match, previous, section=None):
    """The class of one number in a sentence, from the words attached to it. ``previous`` is
    ``(class, had a currency sign, end)`` of the number before it, percentages aside, for
    "164 clinics, up from 153"."""
    after = text[match.end():match.end() + _NEARBY]
    before = text[max(0, match.start() - _NEARBY):match.start()]
    if not _LETTER_RE.search(before) and not _LETTER_RE.search(after):
        return UNCLEAR
    digits = _digits(match)
    money = "$" in match.group(0) or bool(_CURRENCY_BEFORE_RE.search(before))
    if match.group("unit") is not None or _PER_SHARE_AFTER_RE.match(after) or (not money and _RATE_AFTER_RE.match(after)):
        return UNIT
    if re.match(r"-(?:year|month|week|day|hour|minute|point|star|bed|room|person)\b", after, re.IGNORECASE):
        return UNIT  # "a 5-year loan"
    if _OTHER_BASIS_AFTER_RE.match(after):
        return UNCLEAR
    if _ROW_SCALE_RE.search(before[-80:]):
        return _row_scale(before[-80:])
    context = re.sub(r"\b(?:19|20)\d\d\b", " ", _PERCENT_RE.sub(" ", before))

    following = []
    for word in re.findall(r"[A-Za-z][\w'-]*|\S", after)[:5]:
        if not word[0].isalpha() or word.lower() in _PLAIN_WORD:
            break
        following.append(word)
    following = " ".join(following)

    # In "$0.24 per share, or $105.2" the phrase belongs to the number before it.
    context = re.sub(rf"(\d)\s*(?:(?:basic|diluted)\s+)?{_PER_SHARE}", r"\1", context, flags=re.IGNORECASE)
    per_share = list(_PER_SHARE_LABEL_RE.finditer(context))
    if per_share:
        tail = context[per_share[-1].end():]
        if not re.search(r"\d", tail) and not _MONEY_RE.search(tail):
            plain = all(w.lower() in _PER_SHARE_FILLER for w in re.findall(r"[A-Za-z]+", tail))
            return UNIT if plain and "." in digits else UNCLEAR

    if previous and previous[1] == money and (not following or _COUNT_RE.search(following)):
        ranged = re.fullmatch(r"\s*(?:to|-|\u2013)\s*\$?\s*", text[previous[2]:match.start()][:20])
        between = text[previous[2]:match.start()]
        if ranged or (len(between) < 60 and _COMPARED_RE.search(before) and not re.search(r"\b(?:while|whereas|as|and|with(?<!compared with))\b", between)):
            return previous[0] if not money or _cents(digits) == previous[3] else UNCLEAR

    label = " ".join(re.split(r"[.;,:]\s", context)[-1].split()[-8:])
    if money:
        if _cents(digits) or ("." not in digits and digits.endswith("000")):
            return UNCLEAR  # "$87.50" is a price and "$100,000" is written out
        priced = list(_PRICE_LABEL_RE.finditer(label))
        if priced and not _MONEY_RE.search(label[priced[-1].end():]):
            return UNCLEAR
        vague = _VAGUE_LABEL_RE.search(label)
        if vague and not _MONEY_RE.search(label[vague.end():]):
            return UNCLEAR
        told = _MONEY_RE.search(following) or _MONEY_RE.search(context[-100:]) or _PAID_RE.search(label)
        return AMOUNT if told or re.match(r"\s*(?:in|of)\s+(?:[a-z-]+\s+){0,3}", after) and _MONEY_RE.search(after[:50]) else UNCLEAR
    if following:
        if _MONEY_RE.search(following):
            return UNCLEAR if _COUNT_RE.search(following) else AMOUNT
        if _SECURITY_RE.search(following):
            return UNIT if len(digits) >= 7 and "." not in digits else UNCLEAR
        return UNIT if _COUNT_RE.search(following) and "." not in digits else UNCLEAR
    words = label.split()
    while words and (words[-1].lower() in _LINKING or not re.search(r"[^\W\d_]", words[-1])):
        words.pop()
    name = " ".join(words)
    if _HEADCOUNT_END_RE.search(name) and "." not in digits:
        return UNIT
    if name and re.fullmatch(r"[\s\d$().,:%|\-\u2013\u2014]*", label[len(label.rstrip("$ ")):] or " ") \
            and re.fullmatch(r"[^a-z]*", label[label.rfind(words[-1]) + len(words[-1]):], re.IGNORECASE):
        # "Employees 7,840 7,090": a table row printed without rules
        return _row_class(name, digits, section) or UNCLEAR
    amounts = list(_MONEY_RE.finditer(label))
    if amounts and not _cents(digits) and not re.search(r"\d", label[amounts[-1].end():]) and not _VAGUE_LABEL_RE.search(label):
        return AMOUNT
    return UNCLEAR


def _classes_in_prose(line, section=None):
    """``[(line, match, class)]`` for every number that is not a date; the class is ``None``
    where the number spells its own scale word."""
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z\"\u201c])", line):
        previous, start = None, len(out)
        for match in _numbers(sentence):
            if _skipped(sentence, match):
                continue
            kind = None if match.group(3) else _prose_class(sentence, match, previous, section)
            if not _RATE_AFTER_RE.match(sentence[match.end():match.end() + 20]):
                money = "$" in match.group(0) or bool(_CURRENCY_BEFORE_RE.search(sentence[max(0, match.start() - 8):match.start()]))
                previous = (kind, money, match.end(), _cents(_digits(match))) if kind else None
            out.append((sentence, match, kind))
        if start < len(out) and not re.search(r"[^\W\d_]", sentence[out[start][1].end():]):
            _doubt_mixed_columns(out, start)
    return out


def _doubt_mixed_columns(out, start):
    """Where a table row has no column headings, nothing says which column is a percentage change:
    "Net sales 4,217 3,967 6.3". One printed to other decimals, or equal to the change between two before it, is UNCLEAR."""
    while start < len(out) and out[start][2] in (UNIT, UNCLEAR):
        start += 1  # "5.25% senior notes 512 500": the first amount sets the pattern
    row = out[start:]
    if len(row) < 2:
        return
    numbers = [_digits(match) for _, match, _ in row]
    places = len(numbers[0].partition(".")[2])
    values = [float(n) for n in numbers]
    for i in range(1, len(row)):
        room = 0.06 if "." in numbers[i] else 0.56
        changed = any(values[j + 1] and abs(abs(values[j] / values[j + 1] - 1) * 100 - values[i]) < room
                      for j in {0, i - 2} if 0 <= j < i - 1)
        if (row[i][2] == AMOUNT or isinstance(row[i][2], int)) and (len(numbers[i].partition(".")[2]) != places or changed):
            out[start + i] = (*row[i][:2], UNCLEAR)


def _column_classes(headers, cells):
    """The header class for each cell. A row that does not line up with its header gets
    UNCLEAR wherever any header would have mattered."""
    named = [_header_class(h) for h in headers]
    if len(headers) == len(cells):
        return named
    kept = [i for i, cell in enumerate(cells) if i == 0 or cell.strip() not in _BARE_CELL]
    if len(kept) == len(headers):
        placed = dict(zip(kept, named))
        return [placed.get(i) for i in range(len(cells))]
    return [UNCLEAR if any(named[1:]) else None] * len(cells)


def cells_of(line):
    """The cells of a table row, an empty last one included."""
    if line.endswith((" |", " | ")) and not line.startswith("|"):
        line = line.rstrip()[:-1].rstrip() + " | "
    return line.split(" | ")


def heading_rows(rows):
    """How many rows at the top of a table are headings: "2026 | 2025" and then "$ | % | $ | %"."""
    count = 1
    while count < len(rows) and any(c.strip() for c in rows[count][1:]) and not any(
            re.search(r"\d", _FISCAL_RE.sub(" ", c)) for c in rows[count]):
        count += 1
    return count if count < len(rows) else 1


def heading_cells(rows, top):
    """The heading over each column. A row that does not line up with the figures says nothing about them."""
    width = len(rows[top]) if top < len(rows) else len(rows[0])
    lined = [cells for cells in rows[:top] if len(cells) == width] or [rows[0]]
    return [" ".join(c for c in column if c.strip()).strip() for column in zip(*lined)]


# "2026", "FY26", "2Q26", "Q3", "30 September", "Sept. 30, 2026": digits that are a period.
_FISCAL_RE = _words(
    r"\b(?:FY|CY|[1-4]Q|Q[1-4]|[12]H|H[12]|9M|6M|3M|12M)\s?-?'?(?:\d{4}|\d{2})?[EAF]?\b|\b(?:19|20)\d\d[EAF]?\b"
    r"|\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[\s-]+\d{1,2}\b")


def _classes_in_table(lines, section=None):
    """As ``_classes_in_prose``, for consecutive lines of one pipe-separated table."""
    rows = [cells_of(line) for line in lines]
    top = heading_rows(rows)
    headers = heading_cells(rows, top)
    for i in range(2, len(headers)):
        headers[i] = headers[i] if headers[i].strip() else headers[i - 1]  # a merged heading
    out, unnamed = [], []
    for index, cells in enumerate(rows):
        label = cells[0]
        if index and not any(re.search(r"\w", cell) for cell in cells[1:]):
            section = _section_class(label) if re.search(r"[^\W\d_]", label) else section
        columns, start = _column_classes(headers, cells) if index >= top else [None] * len(cells), len(out)
        notes = {c for c, h in enumerate(headers) if index >= top and len(headers) == len(cells) and _NOTE_COLUMN_RE.fullmatch(h.strip())}
        for column, cell in enumerate(cells):
            if column in notes:
                continue  # "Note | 12" points at a note; it is not a figure
            for order, match in enumerate(_numbers(cell)):
                if _skipped(cell, match):
                    continue
                if match.group(3):
                    out.append((cell, match, None))
                    continue
                digits, lead = _digits(match), cell[:match.start()].strip(" $(-\u2212\u2013\u20ac\u00a3\u00a5")
                if not column or order:
                    kind = _prose_class(cell, match, None)
                    out.append((cell, match, UNIT if kind == UNIT else UNCLEAR))  # "Revenue(1)", "$1,842(2)"
                    continue
                if lead or not _FOOTNOTE_AFTER_RE.match(cell[match.end():match.end() + _NEARBY]):
                    out.append((cell, match, _prose_class(cell, match, None)))
                    continue
                if column + 1 < len(cells) and cells[column + 1].strip().startswith("%"):
                    out.append((cell, match, UNIT))
                    continue
                named = _row_class(label, digits, section)
                said = (named, columns[column])
                kind = UNIT if UNIT in said and UNCLEAR != columns[column] else UNCLEAR if UNCLEAR in said else named
                if kind is None:
                    unnamed.append((column, len(out), float(digits)))
                elif kind == AMOUNT:  # "Clinics" and "Diagnostics" that add up to "Total revenue" are money
                    # 100 may be a total of percentages, and small whole numbers add up by chance
                    chance = float(digits) == 100 or ("." not in digits and float(digits) < 100)
                    parts = [] if chance else [(at, n) for col, at, n in unnamed[-60:] if col == column]
                    for first in range(len(parts) - 1):
                        if math.isclose(sum(n for _, n in parts[first:]), float(digits), rel_tol=0.0005, abs_tol=0.11):
                            for at, _ in parts[first:]:
                                out[at] = (*out[at][:2], AMOUNT)
                            break
                out.append((cell, match, kind or UNCLEAR))
        _doubt_mixed_columns(out, start)
        out += [(cells[c], match, UNCLEAR) for c in notes for match in _numbers(cells[c]) if not match.group(3)]
    return out


_NOTE_COLUMN_RE = _words(r"(?:foot)?notes?(?:\s+(?:no\.?|nos\.?|ref\.?|number))?\.?|refs?\.?|schedule(?:\s+no\.?)?")


def _lines(text):
    return [re.sub(r"\s{3,}", "  ", line) for line in re.sub(r"[^\S\n]{3,}", "  ", str(text or "")).splitlines()]


def _classes_in_text(text):
    out, table, section, percent = [], [], None, False
    for line in _lines(text) + [""]:
        if " | " in line:
            table.append(line)
            continue
        if table:
            out += _classes_in_table(table, section)
            table, section = [], None
        if not line.strip():
            section, percent = None, False
        elif len(line) < 80 and not re.search(r"\d", line) and (line.rstrip().endswith(":") or _section_class(line)):
            section = _section_class(line)
        if len(line) < 120 and re.search(rf"[{_SIGNS}#]\s+%|%.*%", line) and not re.search(r"\d", _FISCAL_RE.sub(" ", line)):
            percent = True  # "$ % $ %" over a table printed without rules: which column is which is lost
        read = _classes_in_prose(line, section)
        if percent and len(read) > 1 and "%" not in line and not re.search(r"[A-Za-z]{2}", line[re.search(r"\d|$", line).start():]):
            read = [(text, match, kind if kind is None else UNCLEAR) for text, match, kind in read]
        out += read
    return out


def _key(text, match):
    percent = re.match(r"\s*\)?\s*%", text[match.end():match.end() + 3])
    return _digits(match) + ("%" if percent else "" if match.group("unit") is None else "~")


METRES, UNREAD = "metres", "unread"  # may be something else; printed in a way that is not read
_DOTTED_RE = re.compile(r"[1-9]\d{0,2}\.\d{3}")
# "1.234.567", "1.234,5", "12,5 %": a document that writes thousands with a full stop.
_EUROPEAN_RE = re.compile(r"(?<![\d.,])\d{1,3}(?:\.\d{3}){2,}(?![\d.])|(?<![\d.,])\d{1,3}(?:\.\d{3})+,\d{1,2}(?!\d)|(?<![\d.,])\d{1,3},\d{1,2}\s?(?:%|\u20ac|EUR|Mio|Mrd)")


# --- short units that are also sizes (Slice 164) --------------------------------------
# "mm" and "m" are million in finance and a length on a label; "K" is also kelvin and karat, and "b"
# bits. Each such number is judged where it is printed, and both readings need words attached to the
# number: a word that is only near it proves nothing ("The bridge spans 420 m and cost $86m", "Elevation
# Partners won 45m"). With neither, or with both, it is METRES: not certain, so the analyzer leaves it out.
AS_PRINTED = "as "  # "as mm": printed in this unit, and worth what its digits say
_PLACES = "places"  # a key no number has: where the digits are that one text prints both ways
_SHORT_UNITS = ("m", "mm", "k", "b")
_IF_SHEET = "sheet"  # a length if the text prints another plain one
LENGTH_NAMES = ("length", "width", "height", "breadth", "diameter", "radius", "circumference", "perimeter", "wingspan", "wheelbase",
                "dimensions", "thickness", "altitude", "elevation", "wavelength", "rainfall", "snowfall", "hydrostatic head", "water column", "waterproof rating", "waterproof",
                "water resistance", "water resistant", "water resist")
_NAMES = "|".join(name.replace(" ", r"[\s-]+") + ("" if name[-1] == "s" or " " in name or name in ("waterproof", "thickness") or name.endswith("fall") else "s?") for name in sorted(LENGTH_NAMES, key=len, reverse=True))
# What may stand between a name and its number: "width of each panel: 200 mm", "length is about 5 m". A verb such as "won" may not.
_LINK = (r"(?:\s*[:=(|,\u2013-]\s*|\s+(?:is|was|are|were|of|to|at|up|down|about|around|approximately|approx\.?|roughly|nearly|over|just|only|between|from|max\.?|maximum|"
         r"min\.?|minimum|a|an|the|and|or|by|rated|measures|measuring|reaches|reached|when|overall|total|packed|folded|unfolded|open|closed|assembled)\b)")
_OF_WHAT = r"(?:\s+(?:range|rating|tolerance|overall)\b)?(?:\s+(?:of|at|across|per|for|from|with)(?:\s+(?-i:[a-z][a-z-]*)){1,3}?|\s*\([^()\d]{1,24}\))?"
_FIGURES = r"(?:[\s\d.,]|(?:mm|cm|m|x|\u00d7|to|and|or|by|[wdhl]|[()|\u2013-])(?![a-z]))*"  # "200 x 100 x", "20 mm -"
_NAME_LEADS_RE = _words(rf"\b(?:{_NAMES})\b{_OF_WHAT}{_LINK}{{0,4}}{_FIGURES}$")
_NAME_ENDS_RE = _words(rf"\b(?:{_NAMES})\b(?:\s+(?-i:[a-z]+)){{0,2}}\s*(?:\([^()]*\))?\s*:?\s*$")  # a row or column called this: "Pole length", "Width (max)"
_ENDS = r"(?=\s*(?:$|[^\w\s-]|-\s|\d|(?:" + "|".join(sorted(_PLAIN_WORD)) + r"|will|can|may|has|have|had|that|weighs?|costs?)\b))"  # no noun follows
_NOT_A_LENGTH = (r"(?!-|\s+(?:positions?|term|dated|calls?|puts?|futures?|options?|yield\w*|quality|value|net|earn\w*|growth|income|risk|grade|discounts?|"
                 r"tail|end|street|school|volume|margin|range|ranging|variety|audience|base|moat|pockets?|cuts?|by|resolution|speed|haul|distance|form|reads?|links?|learning|priority|"
                 r"profile|time|running|standing|lasting|lived|dive|stakes?|achiev\w+|performance|performing)\b)")
_LENGTH_AFTER_RE = _words(
    r"[\s-]*(?:(?:long|wide|tall|high|deep|thick)\b" + _NOT_A_LENGTH +
    r"|apart\b|away\s+from\b|across\s*(?:$|[.,;)])|square\b(?!\s+(?:feet|foot|ft|met|mi|kilo|yard|inch))|water[\s-]?(?:resist|proof)\w*"
    r"|(?:in|of)\s+(?:(?:overall|total)\s+)?(?:length|width|height|depth|diameter|thickness|circumference|altitude|elevation)\b"
    r"|(?:above|below)\s+(?:sea level|ground|grade|water|the\s+(?:surface|ground|floor|water|waterline|sea))\b"
    r"|(?:x|\u00d7|by)\s*\d[\d.,]*\s*(?:mm|cm|m)\b)")
_RANGE_ON_RE = _words(r"\s*(?:[-\u2010-\u2014]|to\b|and\b|or\b)\s*\d[\d.,]*\s*(?:mm|m)?(?![a-z\d])")
_TIMES_BEFORE_RE = _words(r"\d\s?(?:mm|cm|m)\s*(?:\([a-z]\)\s*)?[x\u00d7]\s*$")
_AREA_AFTER_RE = _words(r"\s?(?:[\u00b2\u00b3]|[23](?![\d.,]*\d))|/\s?(?:s|min|h)\b")
# Things with a length. "Cable" is also a segment and "depth" an order book's: as a label they count only on a product sheet.
_THING = (r"rope|cable|cord|hose|pole|pipe|tube|rod|wire|strap|ladder|tape|mast|pool|hull|sleeve|hem|thread|hood|lens|screen|bezel|dial|blade|plate|sheet|panel|"
          r"fabric|foam|hole|lead|reel|roll|spool|fence|fencing|road|track|tunnel|trench|pipeline|piping|tubing|wiring|cabling|bolt|nail|screw|drill|jack|film|glass|board|plank|beam|chain|webbing|zip")
# "m" touching its number is how millions are written, and "26m panel", "45m road scheme" are. Only these stay lengths.
_SURE_THING = r"rope|cord|hose|pole|rod|strap|ladder|mast|hem|tubing|fence|fencing|webbing|trench|hull|sleeve"
_SURE_THING_RE = _words(rf"\b(?:{_SURE_THING}|depth|clearance|(?:bluetooth|wireless|operating|remote|beam|detection|sensor|focus)\s+range)\b")
# Lengths that are also the names of firms: "Altitude | Seed | 12m", "Perimeter reached 12m last month".
_FIRM_RE = re.compile(r"(?:^|[|.]\s*)\s*(?:Altitude|Elevation|Perimeter|Wavelength|Radius|Dimensions)\b(?!\s+(?:of|above)\b)")
_THING_LABEL_RE = _words(rf"\b(?:{_THING}|depth|clearance|span|stroke|pitch|bore|gauge|inseam|chest|waist|guy\s?line|case|focus\s+distance|"
                         r"(?:bluetooth|wireless|operating|remote|beam|detection|sensor|focus)\s+range)s?(?:\s+(?:size|rating))?(?:\s*\([^()\d]*\))?" + rf"{_LINK}{{0,3}}{_FIGURES}$")
_TIGHT_LENGTH_RE = _words(rf"[\s-]*(?:long|wide|tall|high|deep|thick)\b(?:{_ENDS}|[\s-]+(?:(?-i:[a-z]+)\s+)?(?:{_THING}){_ENDS})")
_THING_AFTER_RE = _words(rf"[\s-]*(?:(?-i:[a-z]+)\s+){{0,2}}(?:{_THING}){_ENDS}")
_OF_THING_RE = _words(rf"\s*of\s+(?:(?-i:[a-z]+)\s+){{0,2}}(?:{_THING})s?{_ENDS}")
_HINT_RE = _words(rf"\b(?:{_NAMES}|(?:{_THING})s?|depth|thick\w*|distance|range|clearance|span|beam|draught|draft|deep|tall|wide|metres?|meters?|drill\w*|sprint|swim\w*|walk\w*|climb\w*|ran|runway|kerb|beach|road)\b")
_PHYSICAL_RE = _words(r"\d\s?(?:g|kg|mg|cm|ml|oz|lbs?|inch(?:es)?|grams?|\u00b0\s?[cf]|mah|watts?|lit(?:re|er)s?)\b")
_FINANCE = (
    r"revenues?|sales|income|profits?|earnings|ebitda?|expenses?|capex|expenditures?|dividends?|proceeds|cash|debt|dollars|backlog|bookings|billings|"
    r"goodwill|borrowings?|loans?|fees?|funds?|funding|payments?|turnover|spend(?:ing)?|liabilit(?:y|ies)|assets|receivables?|payables?|amorti[sz]ation|"
    r"depreciation|arr|mrr|gmv|aum|nav|tam|gdp|valuations?|synerg(?:y|ies)|tranches?|notional|liquidity|credit|budgets?|investors?|shareholders?|equity|"
    r"revolvers?|rcf|impairments?|write-?downs?|restructuring|royalt(?:y|ies)|valued|worth|order\s?books?|market\s+(?:cap\w*|depth|value)|(?:enterprise|deal|contract)\s+value")
_FINANCE_RE = _words(rf"\b(?:{_FINANCE})\b")
# More words of trade: no evidence of a million, but a number in their clause is not plainly a length.
_TRADE = (
    r"pric\w+|costs?|offers?|bids?|asks?|cheques?|checks?|tickets?|commitments?|committed|pre-money|post-money|reserves?|positions?|exposure|grants?|awards?|stakes?|deals?|populations?|"
    r"outputs?|production|produced|produces?|makes?|made|shipped|sold|orders?|ordered|lost|won|closed|raised|gave|given|deploy\w*|backers?|backed|traders?|targets?|guidance|forecasts?|"
    r"streams?|views?|traffic|impressions|inc|ltd|llc|plc|corp|group|partners|ventures|capital|holdings|health|gas|oil|term sheet|segments?|series\s+[a-h]")
_TRADE_RE = _words(rf"\b(?:{_FINANCE}|{_TRADE})\b")
_DEAL_TEXT_RE = _words(rf"\b(?:{_FINANCE}|asks?|cheques?|commitments?|pre-money|post-money|term sheet|segments?|stakes?|backers?|bids?|guidance)\b")
_HELD_RE = _words(r"\b(?:positions?|traders?|desk|bank|book|short|net)\b")  # "45m long" of these is an amount held
_MONEY_SIZED_RE = re.compile(rf"(?:[{_SIGNS}]|\b(?:{CURRENCY_CODES})\b)\s?\d[\d,.]*\s?(?:{_SCALE})\b", re.IGNORECASE)
_AUDIENCE = (
    r"people|persons|customers|clients|subscribers|subscriptions|users|members|patients|students|households|homes|accounts|merchants|downloads|installs|"
    r"passengers|admissions|visits|visitors|transactions|orders|shipments|deliveries|trips|flights|contracts|followers|viewers|shares|units|barrels|tonnes|seats")
_GROWN = (r"\s+(?:doubled|tripled|reached|hit|passed|exceeded|topped|surpassed|totall?ed|numbered|grew|rose|fell|increased|decreased|climbed|declined|expanded|jumped|up|down)"
          r"(?:\s+(?:to|at|by|about|over|nearly|almost|around|approximately|some|more|than|a|total|of))*")
# "Downloads: 5m", "Users in Europe hit 12m", "subscribers were 3m"; not "Visitors climb 300 m".
_COUNTED_BEFORE_RE = _words(
    rf"\b(?:{_AUDIENCE})\b(?:\s+[a-z-]+){{0,4}}?{_GROWN}\s*$"
    rf"|\b(?:{_AUDIENCE})\b(?:\s+(?-i:[a-z]+|in\s+[A-Z]\w+)){{0,2}}\s*(?:\([^()]*\)\s*)?(?:[:=|]|\s(?:was|were|is|are|of|totall?ing))\s*(?:(?:about|over|nearly|almost|around|approximately|some)\s+)?$")
_GROWN_RE = _words(rf"{_GROWN}\s*$")
_PER_COUNT_RE = _words(r"\s?(?:boe|bbls?|boepd|bopd|s?cf|cfd|mcf|btu|tonnes|ounces|barrels)\b")
_MANY_RE = _words(r"(?:\w+s|people|staff|personnel|aircraft|square|headcount)")
# A verb of paying straight before its amount: "raised 30m", not "raised the kerb by 30 mm".
_PAID_BEFORE_RE = _words(rf"{_PAID_RE.pattern}\s+(?:(?:about|over|for|nearly|almost|around|approximately|some|up|to|a|total|of|another|an|additional|further)\s+){{0,4}}$")
_GOODS_RE = _words(r"\b(?:sold|shipped|sent|made|produced|delivered|carried|printed|served|handled|processed)\b(?:\s+(?:about|over|nearly|almost|around|some|more|than|another|a|record)){0,3}\s*$")
_MONEY_AFTER_UNIT_RE = _words(rf"\s+(?:(?:of|in)\s+)?(?:(?!(?:and|or|but|while|with|when|as|if)\b)(?-i:[a-z]+)\s+){{0,2}}?(?:{_FINANCE})\b")
_MM_HEADING_RE = _words(r"(?:\(|\bin\s)\s*mm\b")
_KELVIN_LABEL_RE = _words(r"\bcolou?r\s+temp(?:erature|\.)?(?:\s*\([^()\d]*\))?\s*[:=|]?\s*(?:is|of|\d[\d,]*\s?k?\s*(?:to|-|\u2013))?\s*$")
# What "K" may be instead of a thousand, by the number before it: a colour temperature, karats, part of a name
# ("4K video", "10K race", "401K"), or kelvin near absolute zero.
_LAMP_RE = _words(r"\b(?:temp|temperatures?|kelvin|cct|warm|cool|neutral|daylight|\w*lights?|lighting|lamps?|bulbs?|leds?|luminaires?|white)\b")
_GOLD_RE = _words(r"\b(?:gold|karats?|carats?|hallmark\w*|purity|jewell?\w*|rings?|necklaces?|bracelets?)\b")
_K_NAME_RE = _words(r"\b(?:videos?|displays?|tvs?|televisions?|uhd|resolution|screens?|monitors?|cameras?|recording|footage|streaming|projectors?|fps|hdr|models?|races?|runs?|runners?|marathon)\b")
_KARATS = ("8", "9", "10", "12", "14", "18", "20", "21", "22", "24")
_COLD_RE = _words(r"\b(?:kelvin|helium|nitrogen|magnets?|super\w*conduct\w*|cooled|cools|boils|freezes|melts|cryo\w*)\b")
_DATA_RE = _words(r"\b(?:bits?|bytes?|packets?|payload|memory|storage|cache|block|frames?|headers?|buffers?|bandwidth)\b")
_PERIOD_HEAD_RE = re.compile(r"\b(?:19|20)\d\d\b|\bFY\s?\d|\b[QH][1-4]\b|\b[1-4][QH]\b", re.IGNORECASE)
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"\u201c])")
_CLAUSE_RE = _words(r";|,\s|(?<!\d)\s(?:and|while|whereas|but|where|which)\s")
_NO_SUBJECT_RE = _words(r"[\s\d.,$%()-]*(?:mm|m|bn|k|b)?[\s\d.,$%()-]*$|\s*(?:was|were|is|are|rose|fell|grew|reached|totall?ed|up|down|or|to|of|at|compared|versus|vs|from|including|increased|decreased|with|against)\b")


# "the 20 mm fittings", "a 45m footbridge": one thing of that size, whatever was paid for it, unless the thing is a sum.
_ONE_BEFORE_RE = _words(r"\b(?:an?|the|this|that|each|every|one|our|its|their|his|her|your|my|another)\s*$")
_SUM_RE = _words(
    r"\b(?:rounds?|facilit(?:y|ies)|investments?|increases?|decreases?|reductions?|rise|fall|drop|loss(?:es)?|gains?|raise|hit|charges?|overruns?|programmes?|programs?|packages?|"
    r"deficits?|surplus(?:es)?|shortfalls?|savings?|injections?|bonds?|issues?|issuance|notes?|placements?|placings?|buybacks?|refinancings?|acquisitions?|settlements?|fines?|"
    r"taxe?s?|rebates?|refunds?|bonus(?:es)?|improvements?|contributions?|provisions?|deposits?|premiums?)\b")
_SOLD_RE = _words(r"\b(?:sold|made|produced|shipped|ordered|won|lost|closed|raised|gave)\b")
# What may follow an amount without being the thing it measures: "45 mm higher", "45 mm driven by", "45 mm last year".
_GOES_ON_RE = _words(
    r"(?:grew|rose|fell|last|this|next|year\w*|yoy|higher|lower|more|less|better|worse|ahead|annual\w*|per|each|total|today|now|so|due|only|alone|again|if|pre|post|pro|run|driven|"
    r"reflecting|including|excluding|representing|comprising|relating|resulting|related|attribut\w+|recorded|reported|offset|paid|received|drawn|funded|spent|generated|adjusted|"
    r"remain\w*|will|would|could|should|may|might|can|has|have|had|that|who|whose|it|we|they|he|she|there|not|all|primarily|mainly|mostly|largely|approximately|plus|minus|less)\b")
_DOWN_AFTER_RE = _words(r"\s*down\s*(?:$|[.;)])")
_PLACE_AFTER_RE = _words(
    r"\s*(?:(?:away|inland|offshore|upstream|downstream|uphill|downhill|underground|underwater)\b|from\s+(?:the|our|a|an|any)\s+(?:(?-i:[a-z]+)\s+)?(?-i:[a-z]+)\s*(?:$|[.,;)]))")
_DEEP_LABEL_RE = _words(r"\b(?:depth|clearance|bore|gauge|thickness)s?\s*(?:\([^()]*\))?\s*[:=|]?\s*$")
_GOODS_SOLD_RE = _words(r"(?:[a-z]+\s+)?(?:sales|revenues?|spend|turnover)\b")  # "the share of 25 mm sales"
_SPEC_HEAD_RE = _words(r"^(?!.*\b(?:deal|fund|round|ticket|che(?:que|ck)|market|facility|loan|position|lot|order|issue|tranche|portfolio|balance|company|budget)\b).*\b(?:size|gauge|dimension)s?\s*(?:\([^()]*\))?\s*$")
_AMOUNT_HEAD_RE = _words(r"\b(?:amounts?|balances?|audience|actives|raised|customers|users|viewers)\b")
_RATE_RE = _words(r"\b(?:per|a|each|every)\s+(?:second|minute|hour|day|week|month|quarter|year)\b|\b(?:daily|weekly|monthly|quarterly|yearly|annual(?:ly)?)\b")
_SPEED_RE = _words(r"\b(?:speeds?|velocit\w+|winds?|flow|rate|pace|moves?|moving|runs?|travels?|\w*fast\w*|gusts?|ascent|descent|descend\w*|climbs?|belt|lifts?|elevators?|line)\b")
_NOT_MONEY_RE = _words(r"\b(?:cash\s+(?:drawer|box|register|tray|till)|credit\s+card|card\s+(?:wallet|holder)|money\s+(?:belt|clip|box))s?\b")


# Counted things that are themselves metres long: "three 18 m vessels", "joints at 6 m centres".
_LONG_THINGS_RE = _words(r"(?:cent(?:re|er)s|vessels|vehicles|ships|aircraft|trucks|rigs|wells|buildings|rooms|homes|properties|plants|units|products|beds|branches|sites|stores|shops)")
_GOODS_NAME_RE = _words(
    r"\s+(?-i:[a-z]+\s+)?(?:copies|books|magazines|newspapers|tickets|games|cars|phones|handsets|smartphones|devices|consoles|albums|songs|tracks|records|pairs|bottles|cans|cups|pints|"
    r"meals|burgers|pizzas|sandwiches|coffees|drinks|doses|vaccines|tests|tablets|pills|packs|packets|boxes|parcels|packages|letters|emails|messages|items|pieces|toys|shoes|shirts|"
    r"watches|chips|laptops|computers|bags|eggs|cards|leaflets|kits|masks|queries|requests|calls|searches|payments|claims|invoices)\b")
_TRAVEL_RE = _words(r"\b(?:passengers|admissions|commuters|listeners|readers|players|viewers|visitors|followers)\b")
_LIMIT_RE = _words(r"\b(?:beyond|above|below|under|within|deeper than|further than)\s*$")
_LIMIT_OF_MONEY_RE = _words(
    rf"\b(?:{_FINANCE}|costs?|loss(?:es)?)\s+(?:(?:was|were|is|are|be|came\s+in|stay\w*|remain\w*|fell|dropped|rose|grew|to|just|well|slightly|still|comfortably)\s+){{0,4}}"
    r"(?:above|below|under|within)\s*$")
# "a viaduct of 340m", "vessels of up to 24m": how big that thing is, unless it is a sum.
_BIG_OF_RE = _words(r"\b([a-z][a-z-]+)\s+of(?:\s+(?:up|to|at|least|about|around|over|nearly|almost|approximately|some|more|less|than|only|just)){0,4}\s*$")
_SUM_OF_RE = _words(
    r"totals?|values?|sums?|amounts?|averages?|maximum|minimum|peak|records?|targets?|figures?|levels?|rates?|half|quarters?|years?|months?|periods?|excess|order|region|outlay|base|cap|limit|"
    r"price|pipeline|book|burn|run-rate|\w*payroll|wages|salaries")
_PAYROLL_RE = _words(r"\b(?:payroll|wages|salar(?:y|ies)|stipends?|bonus(?:es)?)\b")


def _shouted(text):
    """True for "POLE LENGTH", where a capital "M" says no more than a small one."""
    words = re.findall(r"[A-Za-z]{3,}", text)
    return not re.search(r"[a-z]", text) and (len(words) > 1 or any(len(word) > 4 for word in words))


def _clause_before(before):
    """The words that lead up to a number: its own clause, and the ones before it while that has no subject
    of its own ("Revenue, up from last year, was 45 mm")."""
    cuts = [m.end() for m in _CLAUSE_RE.finditer(before)]
    while cuts and _NO_SUBJECT_RE.match(before[cuts[-1]:]):
        cuts.pop()
    clause = before[cuts[-1]:] if cuts else before
    opened = clause.rfind("(")
    if opened >= 0 and ")" not in clause[opened:] and re.search(r"[A-Za-z]{2}", clause[opened:]):
        clause = clause[opened + 1:]  # "Price: $200 (pole length 2.5 m)"
    return clause


class _Text:
    """What a whole text says that bears on its short units."""

    def __init__(self, text):
        self.scaled = detect_scale(text) != 1
        self.finance = self.scaled or bool(_FINANCE_RE.search(text) or _MONEY_SIZED_RE.search(text))
        self.deals = self.finance or bool(_DEAL_TEXT_RE.search(text))
        self.physical = bool(_PHYSICAL_RE.search(text))


def _thousand_or_kelvin(word, digits, spaced, before, near, after, known):
    number = float(digits)
    if word == "K" and _KELVIN_LABEL_RE.search(before) and 1_000 <= number <= 20_000 and not known.finance:
        return AS_PRINTED + "k"
    doubt = (digits == "401" or 1_000 <= number <= 20_000 and _LAMP_RE.search(near) or digits in _KARATS and _GOLD_RE.search(near)
             or number in (2, 4, 5, 6, 8, 10, 12, 15, 16) and _K_NAME_RE.search(near) or number <= 400 and _COLD_RE.search(near))
    says = any(regex.search(before + " ") for regex in (_FINANCE_RE, _MONEY_RE, _COUNT_RE, _PAYROLL_RE, _PAID_BEFORE_RE))
    if word == "K" and spaced and not says and not _MANY_RE.match(after.strip()):
        return METRES  # "stabilised at 77 K"
    if not doubt and 1_800 <= number <= 10_000 and number % 100 == 0:
        # "4000K" alone is as often a colour as four million: "Fixture, 4000K, dimmable", "the 4000K range sold $1.1M"
        noun = re.match(r"\s*([A-Za-z][\w-]*)", after)
        counts = bool(noun and _MANY_RE.fullmatch(noun.group(1)) and _COUNT_RE.fullmatch(noun.group(1)))
        thing = noun and noun.group(1).lower() not in _PLAIN_WORD and not _GOES_ON_RE.match(noun.group(1)) and not _FINANCE_RE.fullmatch(noun.group(1))
        doubt = not counts and (not says or bool(thing))
    return METRES if doubt else 1_000


def _short_unit(text, match, heads, known):
    """What the short unit after one number stands for: ``AS_PRINTED`` with the unit, its size, METRES where
    there is evidence for both, or ``None`` where nothing attached to it says. ``heads`` are the names over
    it: its row, its column."""
    word, digits = match.group(3), _digits(match)
    unit, size = word.lower(), _SCALE_WORDS[word.lower()]
    before, after = text[max(0, match.start() - 120):match.start()], text[match.end():match.end() + 60]
    if "$" in match.group(0) or _MONEY_BEFORE_RE.search(before[-8:]) or re.match(rf"\s*{_CURRENCY}(?!\s?\d)", after, re.IGNORECASE):
        return size
    for _ in range(2):  # "5 to 10 mm thick"
        ranged = _RANGE_ON_RE.match(after)
        after = after[ranged.end():] if ranged else after
    rest = re.split(r"[;|,]|\.\s", after)[0]
    clause = _clause_before(before)
    over = " | ".join(heads)
    here = f"{over} | {clause} | {rest}"
    spaced = text[match.start(2) + len(match.group(2)):][:1].isspace()
    if unit == "k":
        return _thousand_or_kelvin(word, digits, spaced, f"{over} {before}", f"{over} | {before} | {after}", after, known)
    following = []
    for said in re.findall(r"[A-Za-z][\w'-]*|\S", rest)[:3]:
        if not said[0].isalpha() or said.lower() in _PLAIN_WORD:
            break
        following.append(said)
    following = " ".join(following)
    tight = unit == "m" and not spaced  # how millions are written
    what = _SOLD_RE.split(following)[0]
    one = bool(what and _ONE_BEFORE_RE.search(before) and not _SUM_RE.search(what) and not _TRADE_RE.search(what))
    marked = _LENGTH_AFTER_RE.match(after) or (unit != "b" and _TIMES_BEFORE_RE.search(before))
    if not marked:
        named = [m.group(0) for regex in (_COUNT_RE, _SECURITY_RE, _TRAVEL_RE) for m in regex.finditer(following)] if following else []
        if one and unit == "mm":
            named = [name for name in named if name.lower() not in ("units", "products", "cases")]  # "the 90 mm units sold best"
        long = [name for name in named if _LONG_THINGS_RE.fullmatch(name)]
        if any(_MANY_RE.fullmatch(name) for name in long) and (re.match(r"cent|vessel|ship|rig|well|aircraft", long[0], re.IGNORECASE) or (
                spaced or re.match(r"vehicle|truck", long[0], re.IGNORECASE)) and not (_GOODS_RE.search(before) or _GROWN_RE.search(before))):
            return METRES
        if any(_MANY_RE.fullmatch(name) for name in named) or _PER_COUNT_RE.match(after):
            return size  # "5m active users"; "a 12 m vessel" is not twelve million of them
    if tight and marked and re.match(r"[\s-]*(?:long|wide|tall|high|deep|thick)\b", after, re.IGNORECASE) and not _TIGHT_LENGTH_RE.match(after):
        return METRES  # "10m high resolution images"
    led = _NOT_MONEY_RE.sub(" ", f"{over} | {clause}")
    money = bool(_FINANCE_RE.search(led) or _MONEY_AFTER_UNIT_RE.match(rest) and not (unit == "mm" and _GOODS_SOLD_RE.match(following))) or any(re.search(rf"[{_SIGNS}]", head) for head in heads)
    soft = (bool(_MONEY_RE.search(led)) or bool(_PAID_BEFORE_RE.search(before + " "))) and (known.finance or not spaced)
    if re.match(r"\s*of\s+", rest) and not money:
        soft = False  # "purchased 600 m of fencing"
    counted = bool(_COUNTED_BEFORE_RE.search(before) or _COUNTED_BEFORE_RE.search(f"{over}:") and not re.search(r"[A-Za-z]{2}", before)) or (
        not spaced and bool(_GROWN_RE.search(before)) and bool(_COUNT_RE.search(led)))
    if unit == "b":
        if money or soft or counted or _COUNT_RE.search(led):
            return size
        return METRES if _DATA_RE.search(here) else size if word == "B" or known.finance else None

    trade = bool(_TRADE_RE.search(led) or _TRADE_RE.search(following) or _MONEY_AFTER_UNIT_RE.match(rest)) or any(_PERIOD_HEAD_RE.search(head) or _AMOUNT_HEAD_RE.search(head) for head in heads)
    alone = not re.search(r"[A-Za-z]{2}", clause)
    label = [head for head in heads if _NAME_ENDS_RE.search(head)] if alone else []
    marked = marked or _NAME_LEADS_RE.search(clause) or label
    if marked and _HELD_RE.search(text[max(0, match.start() - 120):match.end() + 60]) and re.match(r"[\s-]*long\b", after, re.IGNORECASE):
        return METRES
    if marked and _FIRM_RE.search(led) and (tight or known.deals):
        return METRES
    named = _OF_THING_RE.match(after) or _THING_AFTER_RE.match(after)
    if not marked and named and (not tight or _SURE_THING_RE.search(named.group(0))) and not re.match(r"[\s-]*\w+[\s-]+\w*(?:sold|made|shipped)", after):
        marked = True
    if marked:
        return METRES if money or soft or trade else AS_PRINTED + unit
    area = _AREA_AFTER_RE.match(after)
    if area:
        doubt = money or soft or trade or counted or known.finance or "/" in area.group(0) and not (_SPEED_RE.search(led) or spaced and not following)
        return METRES if doubt else AS_PRINTED + unit
    thing = _THING_LABEL_RE.search(clause) or (alone and any(_THING_LABEL_RE.search(head + ":") for head in heads))
    if thing and not following and (not tight or _SURE_THING_RE.search(led)) and not (money or soft or trade or known.deals):
        return AS_PRINTED + unit if known.physical else _IF_SHEET
    hinted = bool(_HINT_RE.search(here))
    if not spaced and not hinted and _GOODS_RE.search(clause) and _GOODS_NAME_RE.match(after):
        return size  # "sold 6.5m copies"
    sized = bool(_DEEP_LABEL_RE.search(clause) or alone and any(_DEEP_LABEL_RE.search(head) or not tight and _SPEC_HEAD_RE.search(head) for head in heads))
    noun = bool(following and not tight and not _GOES_ON_RE.match(following) and not _SUM_RE.search(following) and not (_FINANCE_RE.search(following) and not _GOODS_SOLD_RE.match(following)))
    big = _BIG_OF_RE.search(before)
    big = big and not (_SUM_OF_RE.fullmatch(big.group(1)) or any(regex.search(big.group(1)) for regex in (_FINANCE_RE, _MONEY_RE, _SUM_RE, _TRADE_RE)))
    if big or _LIMIT_RE.search(before) and not _LIMIT_OF_MONEY_RE.search(before):
        return METRES
    if (sized and not _FINANCE_RE.search(clause)) or one or noun or _DOWN_AFTER_RE.match(after) or (_PLACE_AFTER_RE.match(after) and not (money or soft)):
        return METRES
    if (money or soft or counted) and not (hinted and not (money and not spaced)):
        return size
    if word == "M" and not (spaced and _shouted(f"{over} {text[:80]}")) and (known.finance or not hinted):
        return size
    return METRES if hinted or trade or following or _RATE_RE.search(led) else None


def _short_units(source_text):
    """``(lines, [(line index, where the digits end, digits, reading)])`` for every number the document prints
    with a short unit."""
    lines, out, unsaid, judged = _lines(source_text), [], [], {}
    known = _Text(source_text)
    in_mm = [line for line in lines if len(line) < 200 and _MM_HEADING_RE.search(line)]
    mm_is_money = any(not (_HINT_RE.search(line) or re.search(r"\b(?:sizes?|measure\w*)\b", line, re.IGNORECASE)) for line in in_mm) and not known.physical

    def judge(index, offset, text, heads):
        for match in _numbers(text):
            unit = (match.group(3) or "").lower()
            if unit not in _SHORT_UNITS:
                continue
            # A text that repeats itself is judged once.
            same = (text[max(0, match.start() - 122):match.end() + 62], min(match.start(), 122), match.end() - match.start(), *heads)
            if same not in judged:
                judged[same] = _short_unit(text, match, heads, known)
            reading = judged[same]
            if str(reading).startswith(AS_PRINTED) and (known.scaled or (unit == "mm" and mm_is_money)):
                reading = METRES
            if reading == _IF_SHEET:
                reading = METRES
                unsaid.append((len(out), _IF_SHEET))
            if reading is None:
                glued = not text[match.start(2) + len(match.group(2)):][:1].isspace()
                if known.scaled and unit != "m" and glued:
                    reading = _SCALE_WORDS[unit]
                else:
                    reading = METRES
                    unsaid.append((len(out), unit))
            out.append((index, offset + match.start(2) + len(match.group(2)), _digits(match), reading))

    index = 0
    while index < len(lines):
        if " | " not in lines[index]:
            line, start = lines[index], 0
            over = lines[index - 1].strip() if index else ""
            over = [over] if over and len(over) < 60 and " | " not in over and not re.search(r"\d", over) else []
            for gap in [*_SENTENCE_RE.finditer(line), None]:
                text = line[start:gap.start() if gap else len(line)]
                lead = text[:re.search(r"\d|$", text).start()]
                judge(index, start, text, over if not start and not re.search(r"[A-Za-z]", lead) else [])
                start = gap.end() if gap else start
            index += 1
            continue
        first = index
        while index < len(lines) and " | " in lines[index]:
            index += 1
        rows = [cells_of(line) for line in lines[first:index]]
        top = heading_rows(rows)
        headers = heading_cells(rows, top)
        for at, cells in enumerate(rows):
            offset, lined = 0, at >= top and len(headers) == len(cells)
            for column, cell in enumerate(cells):
                heads = [cells[0][:_NEARBY]] if column else []
                if lined:
                    heads += [headers[column][:_NEARBY]] + [sign for sign in re.findall(rf"[{_SIGNS}]", headers[0][:_NEARBY])]
                judge(first + at, offset, cell, heads)
                offset += len(cell) + 3
    # A product sheet that prints one plain length in "mm" means millimetres by the others: "Hood: 67 mm".
    readings = {reading for *_, reading in out}
    plain = {AS_PRINTED + "m", AS_PRINTED + "mm"} & readings
    if plain and _SCALE_WORDS["mm"] not in readings and not (known.deals or mm_is_money):
        for at, unit in unsaid:
            if unit == _IF_SHEET or (unit == "mm" and AS_PRINTED + unit in plain):
                line, end = lines[out[at][0]], out[at][1]
                out[at] = (*out[at][:3], AS_PRINTED + ("mm" if re.match(r"\s*mm\b", line[end:end + 8], re.IGNORECASE) else "m"))
    return lines, out


def _where_quoted(citation, digits, known):
    """What ``digits`` stand for at the places ``citation`` can come from, where one document prints them
    both as a length and as a size."""
    lines, places = known[_PLACES]
    key, found = match_key(citation), set()
    if len(places[digits]) > 200:
        return {METRES}
    for index, end, reading in places[digits]:
        line = lines[index]
        if len(line) > 2_000:
            return {METRES}
        folded, at, start = match_key(line), len(match_key(line[:end])), 0
        while key and (start := folded.find(key, start)) >= 0:
            if start < at <= start + len(key):
                found.add(reading)
            start += 1
    return found or {METRES}


def _unread(source_text):
    """``{digits: {UNREAD}}`` for every number the document prints in a way that is not read ("5 x 10^8",
    "450 Cr"), so that a quote of its digits alone is not read either."""
    found = {}
    for line in _lines(source_text):
        read = {m.start(2) for m in _numbers(line)}
        for match in _NUMBER_TOKEN_RE.finditer(line):
            if match.start(2) not in read and not _money_with_unit(line, match):
                found[_digits(match)] = {UNREAD}
    return found


_LARGE_UNIT_MONEY_RE = re.compile(r"[\u00a5\u20a9\u20ab]|\b(?:yen|won|rupiah|dong|pesos|JPY|KRW|IDR|VND|CLP|COP|HUF|NGN)\b")


def number_classes(source_text):
    """``{digits as printed, commas removed: set}`` over the whole document: for each place a
    number appears, its class, or its multiplier where it spells its own scale word. A number
    followed by ``%`` is kept apart, under ``"12.4%"``, and one touching a rate under ``"25~"``."""
    found, base = _unread(source_text), _amount_class(source_text)
    dotted = _EUROPEAN_RE.search(source_text)
    if base == AMOUNT and detect_scale(source_text) == 1_000:
        dotted = True
    # "$4,118,250" in an "in millions" document is written out in full, not four trillion.
    written_out = (base if isinstance(base, int) else detect_scale(source_text)) >= 1_000_000 and not _LARGE_UNIT_MONEY_RE.search(source_text)
    for text, match, kind in _classes_in_text(source_text):
        if not match.group(3) and _DOTTED_RE.fullmatch(_digits(match)) and not _RATE_AFTER_RE.match(text[match.end():match.end() + 20]) and (
                dotted or base == 1_000 or _digits(match).endswith(".000")):
            found.setdefault(_key(text, match), set()).add(METRES)  # "6.118" may be six thousand
            continue
        if (match.group(3) or "").lower() in _SHORT_UNITS:
            continue  # judged below, with its row and heading
        if written_out and "$" in match.group(0) and len(_digits(match)) >= 5 and _digits(match).endswith("000") and not match.group(3):
            kind = UNCLEAR
        if written_out and (kind == AMOUNT or isinstance(kind, int)) and len(_digits(match)) >= 7 and "." not in _digits(match):
            kind = UNCLEAR
        entry = base if kind == AMOUNT else kind or _SCALE_WORDS[match.group(3).lower()]
        entries = found.setdefault(_key(text, match), set())
        entries.discard(UNREAD)
        entries.add(entry)
    lines, short = _short_units(source_text)
    places = {}
    for index, end, digits, reading in short:
        found[digits] = found.get(digits, set()) - {UNREAD} | {reading}
        places.setdefault(digits, []).append((index, end, reading))
    both = {digits: at for digits, at in places.items() if len({reading for _, _, reading in at}) > 1}
    if both:
        found[_PLACES] = (lines, both)
    return found


def _unread_money(source_text):
    """``{"45~": {UNCLEAR}}`` for money printed with a unit touching it, so that a quote that leaves
    out the currency ("45min" from "$45min") is not read either."""
    return {_digits(m) + "~": {UNCLEAR} for line in _lines(source_text) for m in _NUMBER_TOKEN_RE.finditer(line) if _money_with_unit(line, m)}


_SIZE_NAMED_RE = _words(rf"\b(?:{_SPELLED}|hundreds?|mil|mio|mrd|bn|mn|mln|tsd|cr|tausend|millionen|milliarden|milliers|millions?|milliards|milhares|milh\u00f5es|miles|millones|migliaia|milioni|tusen|tusental|miljoner|miljarder|millioner|duizenden|miljoen)\b|\b000s?\b|'000")
_UNREAD_HEADING = "heading"  # a key no number has


def _unread_heading(text):
    """True if a heading names a size in words ``_declarations`` does not know: "(figures in thousand-millions)".
    What a bare amount stands for is then not known either."""
    lines = _lines(text)
    for index, line in enumerate(lines):
        if " | " in line and (index == 0 or " | " not in lines[index - 1]) and index + 1 < len(lines) and " | " in lines[index + 1]:
            parts = line.split(" | ")
            if any(re.search(r"\d", _FISCAL_RE.sub(" ", cell)) for cell in parts[1:]):
                continue  # a table with no headings: "Wafer starts (thousands per month) | 118 | 114"
        elif len(line) < 80 and re.match(r"\s*(?:\(.*\)\s*$|(?:all |figures|amounts|values|units?\b|in |en |em |i |[A-Z]{3} in ))", line, re.IGNORECASE):
            parts = [line]
        else:
            continue
        for part in parts:
            if _SIZE_NAMED_RE.search(part) and not any(True for _ in _declarations(part)) and not any(m.group(3) for m in _numbers(part)):
                return True
    return False


def document_classes(source_text):
    """What ``supported_values`` needs to know about the document a citation came from."""
    classes = number_classes(source_text)
    if _unread_heading(source_text):
        classes = {**{k: {UNCLEAR if c == AMOUNT else c for c in v} if k != _PLACES else v for k, v in classes.items()}, _UNREAD_HEADING: {UNCLEAR}}
    return classes if detect_scale(source_text) != 1 else {**classes, **_unread_money(source_text)}


def _amount_class(text):
    """What a bare amount stands for: AMOUNT where the document declares one scale. A row's own
    scale and "shares in thousands" are not the document's; where two others compete, nothing says
    which governs an amount."""
    scales = set()
    for line in _lines(text):
        for match, size in _declarations(line):
            before, after = line[max(0, match.start() - _NEARBY):match.start()], line[match.end():match.end() + _NEARBY]
            row = re.search(r"\d", _FISCAL_RE.sub(" ", after).split("(")[0]) and not re.search(r"\b(?:19|20)\d\d\b", after)
            if row or re.search(r"\bshares?\b[^,;()]{0,25}$", before, re.IGNORECASE):
                continue
            scales.add(size)
    declared = detect_scale(text)
    if len(scales) == 1:
        scale = scales.pop()
        return AMOUNT if scale == declared else scale
    if declared == 1:
        return AMOUNT
    return UNCLEAR


def supported_values(citation, doc_scale=1, classes=None):
    """``[(value, certain)]``: every value ``citation`` can stand for. ``classes`` is
    ``document_classes`` of the document it came from; without it only the citation's own words
    are read. ``certain`` is false where the document leaves the number's unit open."""
    citation = "\n".join(line for line in _lines(citation) if line.strip())
    if doc_scale == 1:
        known, out = classes or {}, []
        for match in _numbers(citation):
            value, word, digits = match.value, match.group(3), _digits(match)
            touched = _touches_unit(citation, match)
            if value is None or (touched and UNCLEAR in known.get(digits + "~", ())):
                continue
            if touched and known and digits + "~" not in known and any(isinstance(c, int) for c in known.get(digits, ())):
                continue  # "85L" out of "\u20b985L"
            in_source = known.get(digits, set())
            if digits in known.get(_PLACES, ((), ()))[1]:
                in_source = _where_quoted(citation, digits, known)
            sizes = {c for c in in_source if isinstance(c, int)}
            as_printed = {c for c in in_source if str(c).startswith(AS_PRINTED)}
            if METRES in in_source or in_source == {UNREAD} or (as_printed and sizes):
                out.append((value, False))
            elif as_printed:  # a length takes no size, and the citation may not give it a "$" or another unit
                sign = "$" in match.group(0) and (word or in_source == as_printed)  # "$20" where "20 mm" is also printed is a price
                if not sign and (not word or AS_PRINTED + word.lower() in as_printed):
                    out.append((math.copysign(float(digits), value), True))
            elif word:  # the document may print these digits without the word the citation adds
                out.append((value, not in_source or _SCALE_WORDS[word.lower()] in sizes))
            elif not sizes or _key(citation, match) != digits:
                out.append((value, _UNREAD_HEADING not in known or _key(citation, match) != digits))
            else:  # the document prints a size the citation leaves out: "50" from "50 million"
                printed = sizes != in_source
                whole = bool(re.match(r"\s*[^\W\d_]", citation[match.end():]))  # "50 clinics" is not cut short
                out += [(value * size, len(sizes) == 1 and not printed) for size in sorted(sizes)]
                if printed:
                    out.append((value, whole))
        return out
    own_word = _has_own_scale_word(citation)
    local = {}
    for text, match, kind in _classes_in_text(citation):
        local.setdefault(_key(text, match), kind)
    out = []
    for match in _numbers(citation):
        if _touches_unit(citation, match):
            continue
        if match.value is None:
            continue
        numbers = [match.value]
        digits, key, word = _digits(match), _key(citation, match), match.group(3)
        plain, percent = (classes or {}).get(digits, set()), (classes or {}).get(digits + "%", set())
        if METRES in plain or plain == {UNREAD} and not percent:
            out.append((numbers[0], False))
            continue
        plain = plain - {UNREAD}
        if key.endswith("~"):
            in_source = (classes or {}).get(key, set())
        elif key != digits:
            in_source = percent or plain
        elif "$" in match.group(0) or word:
            in_source = plain or percent
        else:
            in_source = plain | percent
        sizes = {1 if c == UNIT else doc_scale if c in (AMOUNT, UNCLEAR) else c for c in in_source}
        if word:
            multiplier = _SCALE_WORDS[word.lower()]
            if classes is None or multiplier in in_source:
                out.append((numbers[0], True))
            elif multiplier in sizes or not in_source or UNCLEAR in in_source:
                # the citation adds the word; unless the document contradicts it, it may be right
                out.append((numbers[0], multiplier in sizes and UNCLEAR not in in_source))
            continue
        if local.get(key) == UNIT and (classes is None or UNIT in in_source):
            out.append((numbers[0], True))
            continue
        if own_word:  # beside a number with its own word, a bare one was always read as printed
            out.append((numbers[0], classes is None))
            if classes is None:
                continue
        entries = in_source or {AMOUNT if classes is None else UNCLEAR}
        sizes = sizes or {doc_scale}
        certain = len(sizes) == 1 and UNCLEAR not in entries
        out += [(numbers[0] * size, certain) for size in sorted(sizes)]
    return out


def value_supported(value, citation, doc_scale=1, classes=None):
    """True if ``value`` equals a number ``citation`` spells, at the size it has in the
    document: as printed if it carries its own scale word or is a percentage, a per-share
    figure or a count; times ``doc_scale`` if it is an amount under a document-wide scale.
    Sign matters: -1050 never matches 1050. Where the document leaves the size open, the
    scaled value is supported, as it always was; the analyzer is stricter and leaves such a
    figure out, so whatever it accepts passes here."""
    return any(_same(n, value) for n, _certain in supported_values(citation, doc_scale, classes))


def recompute(operation, values, total=None):
    if operation in ("sum",):
        return sum(values)
    if operation in ("difference", "remainder"):
        return values[0] - sum(values[1:]) if len(values) >= 2 else None
    if operation == "average":
        return sum(values) / len(values) if values else None
    if operation == "ratio":
        return values[0] / values[1] if len(values) == 2 and values[1] != 0 else None
    if operation == "growth_percent":
        return (values[1] - values[0]) / values[0] * 100 if len(values) == 2 and values[0] != 0 else None
    if operation == "percent_of_total":
        return values[0] / total * 100 if len(values) == 1 and total else None
    return None


def _num(text):
    """A sealed number string as a float. NaN and infinity are not amounts: ``float("inf")``
    accepts the text and ``isclose(inf, inf)`` is true, so a sealed "inf" would agree with a
    citation that is a run of hundreds of digits."""
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"not a finite number: {text!r}"[:60])
    return value


def _same(a, b):
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)


def payload_bytes(payload):
    return canonical_bytes(payload)


def _b64u_decode(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _check(name, status, detail):
    return {"name": name, "status": status, "detail": detail}


def _ed25519_verify(public_key_b64, signature_b64, message):
    """True/False, or None when the ``cryptography`` package is unavailable."""
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        return None
    try:
        Ed25519PublicKey.from_public_bytes(_b64u_decode(public_key_b64)).verify(_b64u_decode(signature_b64), message)
        return True
    except (InvalidSignature, ValueError):
        return False


def _report_refs(node, out):
    if isinstance(node, dict):
        for key, value in node.items():
            if key in _REF_KEYS and isinstance(value, str) and re.fullmatch(r"-?\d+", value):
                # int() refuses a string of more than 4300 digits (ValueError). No bundle has that
                # many facts, so a non-negative reference that long is simply one past the last fact.
                if len(value.lstrip("-")) > _MAX_REF_DIGITS:
                    if not value.startswith("-"):
                        out.add(_PAST_ANY_FACT)
                elif int(value) >= 0:
                    out.add(int(value))
            else:
                _report_refs(value, out)
    elif isinstance(node, list):
        for item in node:
            _report_refs(item, out)
    elif isinstance(node, str):
        out.update(int(m.group(1)) for m in _PLACEHOLDER_RE.finditer(node))


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _raw_numbers(node, path, out):
    """Collect the paths of JSON numbers (int or float, not bool) under
    ``node`` (Slice 75: rule 1 says every number in a sealed record, report or
    payload field is a string; nothing enforced it)."""
    if node is None or isinstance(node, (str, bool)):
        return
    if isinstance(node, (int, float)):
        out.append(path)
    elif isinstance(node, dict):
        for key, value in node.items():
            _raw_numbers(value, f"{path}.{key}", out)
    elif isinstance(node, (list, tuple)):
        for i, value in enumerate(node):
            _raw_numbers(value, f"{path}[{i}]", out)


def verify_bundle(bundle, public_key=None, source_text=None):
    """Verify a seal bundle; see the module docstring for what each level means.

    Always returns a verdict, never raises: whatever a hostile bundle makes the checks
    trip over (a value of the wrong type, JSON nested past the recursion limit, an
    absurdly long number) is a failing ``structure`` check, not an exception. A verifier
    that crashes is only failing closed for a caller that happens to treat a crash as a
    refusal; ``POST /api/v1/verify`` is unauthenticated and would have answered 500."""
    try:
        return _verify_bundle(bundle, public_key=public_key, source_text=source_text)
    except Exception as exc:  # noqa: BLE001 - the point is to cover every way a hostile input can break a check
        # The class name only (never the message, which can quote the bundle), so a bug in the
        # verifier is distinguishable from a hostile bundle in the host's logs. Still fails closed.
        print(f"[analystos.l4.seal_verify] verify_bundle fault: {type(exc).__name__}", file=sys.stderr)
        return {
            "ok": False, "authentic": False, "content_checked": False,
            "checks": [_check("structure", "fail",
                              f"the bundle could not be verified: it is malformed or nested too deeply ({type(exc).__name__})")],
        }


def _verify_bundle(bundle, public_key=None, source_text=None):
    checks = []

    def result():
        failed = any(c["status"] == "fail" for c in checks)
        by = {c["name"]: c["status"] for c in checks}
        content_names = ("source_text_hash", "citations_in_text", "values_match_citations", "calculations")
        return {
            "ok": not failed,
            "authentic": not failed and by.get("signature") == "pass",
            "content_checked": not failed and all(by.get(n) == "pass" for n in content_names),
            "checks": checks,
        }

    try:
        ok_shape = (
            isinstance(bundle, dict) and bundle.get("format") == SEAL_FORMAT
            and isinstance(bundle.get("payload"), dict) and isinstance(bundle.get("facts"), list)
        )
    except Exception:
        ok_shape = False
    if not ok_shape:
        checks.append(_check("structure", "fail", f"not an {SEAL_FORMAT} bundle"))
        return result()
    payload, facts = bundle["payload"], bundle["facts"]
    needed = ("version", "org", "entries", "created", "nonce", "root", "source_sha256", "text_sha256", "report_sha256", "tier")
    missing = [k for k in needed if k not in payload]
    problem = None
    if missing:
        problem = f"payload missing {missing}"
    elif not facts:
        problem = "a seal must contain at least one fact (build_bundle never makes an empty one); an empty bundle would verify vacuously"
    elif bundle.get("signature") is not None and not isinstance(bundle.get("signature"), dict):
        problem = "signature must be an object or null"
    elif not _is_int(payload["version"]) or payload["version"] != PAYLOAD_VERSION:
        problem = f"payload.version must be the integer {PAYLOAD_VERSION}"
    elif not _is_int(payload["entries"]):
        problem = "payload.entries must be an integer"
    elif any(k in payload and payload[k] is not None
             and (not isinstance(payload[k], str) or not payload[k] or len(payload[k]) > 128)
             for k in ACCOUNTABILITY_FIELDS):
        problem = f"payload {'/'.join(ACCOUNTABILITY_FIELDS)} must each be absent, null, or a non-empty string of at most 128 characters"
    elif any(k in payload and payload[k] is not None
             and (not isinstance(payload[k], str) or not shape.match(payload[k]))
             for k, shape in ACTOR_FIELDS.items()):
        problem = "payload acting_agent must be absent, null or agent:<org>/<role>, and accountable absent, null or person/<slug> or org/<slug>"
    else:
        offenders = []
        _raw_numbers({k: v for k, v in payload.items() if k not in ("version", "entries")}, "payload", offenders)
        for i, fact in enumerate(facts):
            if isinstance(fact, dict):
                _raw_numbers(fact.get("record"), f"facts[{i}].record", offenders)
        _raw_numbers(bundle.get("report"), "report", offenders)
        if offenders:
            problem = f"raw JSON numbers are not allowed (rule 1); first at {offenders[0]}"
    if problem:
        checks.append(_check("structure", "fail", problem))
        return result()
    checks.append(_check("structure", "pass", f"{len(facts)} facts, tier {payload['tier']}"))

    bad = []
    keys = []
    for i, fact in enumerate(facts):
        try:
            key, record, claimed = fact["key"], fact["record"], fact["hash"]
            if not isinstance(key, str) or not isinstance(record, dict):
                bad.append(f"#{i}")  # a key must be a string and a record an object; checked before they are used
                continue
            if not _HEX64_RE.match(claimed) or fact_hash(record) != claimed:
                bad.append(key)
            keys.append(key)
        except (KeyError, TypeError, ValueError):
            bad.append(f"#{i}")
    if bad or len(set(keys)) != len(keys):
        checks.append(_check("fact_hashes", "fail", f"facts that do not hash to what they claim, or duplicate keys: {bad[:5]}"))
        return result()
    checks.append(_check("fact_hashes", "pass", "every fact hashes to its recorded hash"))

    root = merkle_root([(f["key"], leaf_hash(f["key"], f["hash"])) for f in facts])
    if root != payload["root"] or payload["entries"] != len(facts):
        checks.append(_check("merkle_root", "fail", f"facts give root {root}, payload says {payload['root']} over {payload['entries']} entries"))
        return result()
    checks.append(_check("merkle_root", "pass", f"root {root}"))

    report = bundle.get("report")
    if payload["report_sha256"] is None:
        checks.append(_check("report_hash", "pass" if report is None else "fail",
                             "no report sealed (plain tier)" if report is None else "a report is present but none was sealed"))
    elif report is None or sha256_hex(canonical_bytes(report)) != payload["report_sha256"]:
        checks.append(_check("report_hash", "fail", "the report is missing or is not the one that was sealed"))
        return result()
    else:
        checks.append(_check("report_hash", "pass", "the report is the one that was sealed"))
        refs = set()
        _report_refs(report, refs)
        dangling = sorted(r for r in refs if r >= len(facts))
        checks.append(_check("report_refs", "fail" if dangling else "pass",
                             f"the report cites facts that were not sealed: {dangling}" if dangling
                             else f"all {len(refs)} cited facts are sealed"))

    sig = bundle.get("signature")
    if not sig:
        checks.append(_check("signature", "skipped", "unsigned: integrity only, no claim about who made it"))
    else:
        message = payload_bytes(payload)
        malformed = not (isinstance(sig.get("public_key", ""), str) and isinstance(sig.get("sig", ""), str))
        embedded = False if malformed else _ed25519_verify(sig.get("public_key", ""), sig.get("sig", ""), message)
        if embedded is None:
            checks.append(_check("signature", "skipped", "install `cryptography` to check the ed25519 signature"))
        elif embedded is False:
            checks.append(_check("signature", "fail", "the signature fields must be strings" if malformed
                                 else "the signature does not verify under the key in the bundle"))
        elif public_key is None:
            checks.append(_check("signature", "skipped",
                                 "valid under the key inside the bundle, but no pinned key was supplied, so authenticity is not established"))
        else:
            pinned = _ed25519_verify(public_key, sig["sig"], message)
            checks.append(_check("signature", "pass" if pinned else "fail",
                                 "valid under the pinned public key" if pinned else "does not verify under the pinned public key"))

    if source_text is None:
        for name in ("source_text_hash", "citations_in_text", "values_match_citations", "calculations"):
            checks.append(_check(name, "skipped", "no extracted text supplied"))
        return result()

    same = sha256_hex(source_text.encode("utf-8")) == payload["text_sha256"]
    checks.append(_check("source_text_hash", "pass" if same else "fail",
                         "the text is the text that was sealed" if same
                         else "the supplied text is not the text that was sealed; the checks below ran on it anyway"))
    folded = match_key(source_text)
    missing_cites, bad_calcs, checked_cites, checked_calcs = [], [], 0, 0
    for fact in facts:
        record = fact["record"]
        cites = record.get("citation")
        cites = [cites] if isinstance(cites, str) else cites if isinstance(cites, list) else []
        for c in cites:
            checked_cites += 1
            if not isinstance(c, str) or not citation_in_text(c, folded):
                missing_cites.append(f"{fact['key']}: {c!r}"[:80])
        if record.get("type") == "computed":
            checked_calcs += 1
            try:
                values = [_num(v) for v in record["operands"]]
                total = _num(record["total"]) if record.get("total") is not None else None
                claimed = _num(record["value"])
                expected = recompute(record["operation"], values, total)
                if record["operation"] == "growth_percent" and (expected is None or not _same(expected, claimed)):
                    expected = recompute("growth_percent", list(reversed(values)), total)
                if expected is None or not _same(expected, claimed):
                    bad_calcs.append(f"{fact['key']}: {record['operation']} gives {expected!r}, sealed {claimed!r}")
            except (KeyError, TypeError, ValueError):
                bad_calcs.append(f"{fact['key']}: malformed calculation")
    doc_scale = detect_scale(source_text)
    classes = document_classes(source_text)
    mismatched, checked_values = [], 0
    for fact in facts:
        record = fact["record"]
        pairs = []
        try:
            if record.get("type") == "quote" and record.get("value") is not None and isinstance(record.get("citation"), str):
                pairs.append((record["value"], record["citation"]))
            elif record.get("type") == "computed":
                cites = record.get("citation") or []
                operands = list(record.get("operands") or [])
                pairs += list(zip(operands, cites))
                if record.get("total") is not None and len(cites) > len(operands):
                    pairs.append((record["total"], cites[len(operands)]))
            for value, cite in pairs:
                checked_values += 1
                if not isinstance(cite, str) or not value_supported(_num(value), cite, doc_scale, classes):
                    mismatched.append(f"{fact['key']}: {value} vs {cite!r}"[:90])
        except (TypeError, ValueError):
            mismatched.append(f"{fact['key']}: malformed value or citation")
    checks.append(_check("values_match_citations", "fail" if mismatched else "pass",
                         f"values that no number in their citation supports: {mismatched[:5]}" if mismatched
                         else f"all {checked_values} values equal a number their citation spells"))
    checks.append(_check("citations_in_text", "fail" if missing_cites else "pass",
                         f"citations not found in the text: {missing_cites[:5]}" if missing_cites
                         else f"all {checked_cites} citations are in the text"))
    checks.append(_check("calculations", "fail" if bad_calcs else "pass",
                         f"calculations that do not recompute: {bad_calcs[:5]}" if bad_calcs
                         else f"all {checked_calcs} calculations recompute"))
    return result()


# --- the published public key (Slice 86) -------------------------------------------
# A key file is how a stranger obtains a key independently of any seal. It is trusted
# exactly as far as the channel it was fetched over; see docs/seal.md.

KEY_FILE_FORMAT = "analystos-seal-key/1"
KEY_FILE_PATH = "/.well-known/analystos-seal-key.json"
KEY_FILE_MAX_KEYS = 16
KEY_FILE_MAX_BYTES = 64 * 1024
_KEY_ID_RE = re.compile(r"^[0-9a-f]{16}$")
_B64U_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")  # 32 bytes, unpadded base64url
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_PRIVATE_FIELD_NAMES = frozenset({"private_key", "privatekey", "seed", "secret", "secret_key", "secretkey", "private"})


def _b64u_encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _find_private_fields(node, path="$"):
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(key, str) and key.lower() in _PRIVATE_FIELD_NAMES:
                found.append(f"{path}.{key}")
            found += _find_private_fields(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, item in enumerate(node):
            found += _find_private_fields(item, f"{path}[{i}]")
    return found


def validate_key_file(doc):
    """Problems with a published key file (a list of strings; empty means valid).

    Strict on purpose: canonical unpadded base64url, a key whose ``key_id`` is the
    first 16 hex characters of the SHA-256 of its public key bytes, unique ids, at
    least one ``active`` key, and no field that looks like a private key. Unknown
    extra fields are ignored so the format can grow."""
    if not isinstance(doc, dict):
        return ["a key file must be a JSON object"]
    problems = []
    if doc.get("format") != KEY_FILE_FORMAT:
        problems.append(f"format must be {KEY_FILE_FORMAT!r}")
    if not isinstance(doc.get("org"), str) or not doc["org"]:
        problems.append("org must be a non-empty string")
    try:
        for where in _find_private_fields(doc):
            problems.append(f"{where}: a key file must never contain a private key")
    except RecursionError:  # nested so deep that "no private key anywhere in it" cannot be established
        problems.append("a key file must not be nested this deeply, so it cannot be checked for a private key")
    keys = doc.get("keys")
    if not isinstance(keys, list) or not keys:
        problems.append("keys must be a non-empty list")
        return problems
    if len(keys) > KEY_FILE_MAX_KEYS:
        problems.append(f"at most {KEY_FILE_MAX_KEYS} keys")
    seen, active = set(), 0
    for i, key in enumerate(keys[:KEY_FILE_MAX_KEYS]):
        where = f"keys[{i}]"
        if not isinstance(key, dict):
            problems.append(f"{where} must be an object")
            continue
        if key.get("algorithm") != "ed25519":
            problems.append(f"{where}.algorithm must be 'ed25519'")
        key_id, public = key.get("key_id"), key.get("public_key")
        if not (isinstance(key_id, str) and _KEY_ID_RE.match(key_id)):
            problems.append(f"{where}.key_id must be 16 lowercase hex characters")
        elif key_id in seen:
            problems.append(f"{where}.key_id {key_id} is listed twice")
        else:
            seen.add(key_id)
        if not (isinstance(public, str) and _B64U_KEY_RE.match(public)):
            problems.append(f"{where}.public_key must be an unpadded base64url encoding of 32 bytes")
        else:
            raw = _b64u_decode(public)
            if len(raw) != 32 or _b64u_encode(raw) != public:
                problems.append(f"{where}.public_key must be a canonical encoding of exactly 32 bytes")
            elif isinstance(key_id, str) and hashlib.sha256(raw).hexdigest()[:16] != key_id:
                problems.append(f"{where}.key_id is not the first 16 hex characters of sha256(public key)")
        status = key.get("status")
        if status not in ("active", "retired"):
            problems.append(f"{where}.status must be 'active' or 'retired'")
        elif status == "active":
            active += 1
        added = key.get("added")
        if not (isinstance(added, str) and _DATE_RE.match(added)):
            problems.append(f"{where}.added must be a YYYY-MM-DD date")
        else:
            try:
                datetime.date.fromisoformat(added)
            except ValueError:
                problems.append(f"{where}.added is not a real date")
    if not active:
        problems.append("at least one key must be active")
    return problems


def _check_expected_key_id(expect_key_id):
    if expect_key_id is not None and not (isinstance(expect_key_id, str) and _KEY_ID_RE.match(expect_key_id)):
        raise ValueError("expect_key_id must be 16 lowercase hex characters (the key_id you pinned)")


def pinned_public_key(bundle, key_file, expect_key_id=None):
    """``(public_key_b64url, None)`` for the key a seal names, taken from the key
    file, or ``(None, reason)``. Never guesses: an invalid file, an unsigned seal, a
    seal from another org, or a ``key_id`` the file does not list gives a reason.

    ``expect_key_id`` is a key id the caller recorded *out of band* (Slice 90): the
    seal must name exactly that key, or there is no key and a reason. The seal's own
    ``key_id`` field is not signed, so naming the pinned id proves nothing by itself;
    what matters is that the listed key with that id then has to verify the signature."""
    _check_expected_key_id(expect_key_id)
    problems = validate_key_file(key_file)
    if problems:
        return None, "the key file is not valid: " + "; ".join(problems[:3])
    signature = bundle.get("signature") if isinstance(bundle, dict) else None
    payload = bundle.get("payload") if isinstance(bundle, dict) else None
    if not isinstance(signature, dict):
        return None, "the bundle is unsigned"
    key_id = signature.get("key_id")
    if not isinstance(key_id, str):
        return None, "the bundle's signature names no key_id"
    org = payload.get("org") if isinstance(payload, dict) else None
    if org != key_file["org"]:
        return None, f"the bundle is from org {org!r} but the key file is for {key_file['org']!r}"
    if expect_key_id is not None and key_id != expect_key_id:
        return None, f"the seal is signed by key {key_id}, but you pinned key {expect_key_id}"
    for key in key_file["keys"]:
        if key["key_id"] == key_id:
            return key["public_key"], None
    return None, f"key_id {key_id} is not in the published key file (a removed key is no longer trusted)"


def verify_bundle_with_key_file(bundle, key_file, source_text=None, expect_key_id=None):
    """``verify_bundle`` with the public key taken from a published key file.

    Adds a first ``key_file`` check. A seal whose key is not listed, from another
    org, or checked against an invalid file **fails** (``ok`` and ``authentic``
    false); it is never quietly checked without a pinned key. An unsigned seal
    cannot be authentic: the check is ``skipped`` and the rest is reported as usual.

    ``expect_key_id`` pins the key id you recorded out of band (see ``pinned_public_key``);
    a seal signed by any other key fails the ``key_file`` check. A malformed id is a
    ``ValueError``, not a verdict."""
    public_key, reason = pinned_public_key(bundle, key_file, expect_key_id=expect_key_id)
    unsigned = isinstance(bundle, dict) and not bundle.get("signature")
    outcome = verify_bundle(bundle, public_key=public_key, source_text=source_text)
    if public_key is not None:
        check = _check("key_file", "pass", f"key {bundle['signature']['key_id']} is listed in the published key file")
    elif unsigned:
        check = _check("key_file", "skipped", reason)
    else:
        check = _check("key_file", "fail", reason)
        outcome["ok"] = outcome["authentic"] = outcome["content_checked"] = False
    outcome["checks"].insert(0, check)
    return outcome


def main(argv=None, stdout=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    stdout = stdout or sys.stdout
    public_key = source_text = path = key_file = expect_key_id = None
    require_authentic = False
    usage = ("usage: python3 -m analystos.l4.seal_verify bundle.json "
             "[--public-key B64URL | --key-file analystos-seal-key.json [--expect-key-id KEY_ID]] "
             "[--text extracted.txt] [--require-authentic]")
    try:
        i = 0
        while i < len(argv):
            if argv[i] == "--public-key":
                public_key = argv[i + 1]
                i += 2
            elif argv[i] == "--key-file":
                with open(argv[i + 1], "rb") as handle:
                    raw = handle.read(KEY_FILE_MAX_BYTES + 1)
                if len(raw) > KEY_FILE_MAX_BYTES:
                    raise ValueError(f"the key file is larger than {KEY_FILE_MAX_BYTES} bytes")
                key_file = json.loads(raw.decode("utf-8"))
                i += 2
            elif argv[i] == "--expect-key-id":
                expect_key_id = argv[i + 1]
                i += 2
            elif argv[i] == "--require-authentic":
                require_authentic = True
                i += 1
            elif argv[i] == "--text":
                with open(argv[i + 1], encoding="utf-8") as handle:
                    source_text = handle.read()
                i += 2
            else:
                path, i = argv[i], i + 1
        if path is None:
            raise ValueError(usage)
        if public_key is not None and key_file is not None:
            raise ValueError("give --public-key or --key-file, not both")
        if expect_key_id is not None and key_file is None:
            raise ValueError("--expect-key-id pins a key id within a key file: use it with --key-file")
        _check_expected_key_id(expect_key_id)
        with open(path, encoding="utf-8") as handle:
            bundle = json.load(handle)
    except (OSError, ValueError, IndexError, RecursionError) as exc:
        stdout.write(json.dumps({"error": str(exc)}) + "\n")
        return 2
    if key_file is not None:
        outcome = verify_bundle_with_key_file(bundle, key_file, source_text=source_text, expect_key_id=expect_key_id)
    else:
        outcome = verify_bundle(bundle, public_key=public_key, source_text=source_text)
    stdout.write(json.dumps(outcome, indent=2) + "\n")
    # Exit 0 means "no check failed". That is NOT "authentic": a seal with no pinned key, an unsigned
    # seal, or a missing `cryptography` package all exit 0 with authentic=false. A script that needs
    # authenticity must pass --require-authentic (Slice 90).
    if not outcome["ok"] or (require_authentic and not outcome["authentic"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
