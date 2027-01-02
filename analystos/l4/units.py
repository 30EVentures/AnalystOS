"""L4 - the unit a verified figure was printed with, read back from its own citation.

A verified segment stores a value and a format ("number"), and its citation keeps the exact
source text ("Weight: 180 g"). Until Slice 158 nothing read the unit back, so every report
showed a bare "180". ``shown_unit`` does, under one rule: a unit is only ever text that is
in the quote, next to the number (or in brackets in the row label, "Weight (g)"), and is
shown verbatim. The word must also be on the list below, because the word after a number is
usually not a unit ("1,240 at year end"). When there is no recognised unit, or any doubt about
whose it is, the answer is "" and the figure is shown as before: a missing unit is a blemish, a
wrong one is a false statement under a "verified" mark.

Derived when shown, never stored: the sealed fact record is unchanged and a verifier can
derive the same unit from the same citation.
"""

import math
import re

# One canonical name per unit, then its spellings. "mm" can only match where the
# verifier read it as a length: as million, the value would not equal the number beside it.
# So can "m", and never in brackets ("Revenue (m)"). Left out on purpose: "in" (a word), "min" (also "minimum"), a bare "degrees" (of which scale?), and
# basis/percentage points, which the reports already word for themselves.
_UNITS = """
gram: g gram grams gm gms gramme grammes
kilogram: kg kgs kilogram kilograms kilo kilos
milligram: mg milligram milligrams
microgram: µg μg mcg microgram micrograms
tonne: tonne tonnes
ton: ton tons
pound: lb lbs
ounce: oz ounce ounces
second: s sec secs second seconds
millisecond: ms millisecond milliseconds
minute: mins minute minutes
hour: h hr hrs hour hours
day: day days
week: week weeks
month: month months
year: yr yrs year years
metre: m metre metres meter meters
centimetre: cm centimetre centimetres centimeter centimeters
millimetre: mm millimetre millimetres millimeter millimeters
kilometre: km kms kilometre kilometres kilometer kilometers
inch: inch inches
foot: ft foot feet
yard: yd yard yards
mile: mi mile miles
square-metre: m² m2 sqm
square-foot: ft² ft2 sqft
hectare: ha hectare hectares
acre: acre acres
litre: L l litre litres liter liters
millilitre: mL ml millilitre millilitres milliliter milliliters
cubic-metre: m³ m3
gallon: gal gallon gallons
barrel: bbl barrel barrels
watt: W watt watts
milliwatt: mW
kilowatt: kW kilowatt kilowatts
megawatt: MW megawatt megawatts
gigawatt: GW gigawatt gigawatts
watt-hour: Wh
kilowatt-hour: kWh
megawatt-hour: MWh
gigawatt-hour: GWh
joule: J joule joules
kilojoule: kJ
megajoule: MJ
calorie: cal calorie calories
kilocalorie: kcal kcals
horsepower: hp horsepower
volt: V volt volts
millivolt: mV
kilovolt: kV
amp: amp amps ampere amperes
milliamp: mA
milliamp-hour: mAh
amp-hour: Ah
newton: N newton newtons
newton-metre: Nm
pascal: Pa
kilopascal: kPa
megapascal: MPa
bar: bar bars
psi: psi
hertz: Hz hertz
kilohertz: kHz
megahertz: MHz
gigahertz: GHz
kilobyte: KB kilobytes
megabyte: MB megabytes
gigabyte: GB gigabytes
terabyte: TB terabytes
kilobit-per-second: kbps
megabit-per-second: Mbps
gigabit-per-second: Gbps
celsius: °C
fahrenheit: °F
decibel: dB dBA decibel decibels
lumen: lm lumen lumens
rpm: rpm
mph: mph
kph: kph kmh
ppm: ppm
pixel: px pixel pixels
"""
_CANONICAL = {}
for _line in _UNITS.strip().splitlines():
    _name, _spellings = _line.split(": ")
    for _spelling in _spellings.split():
        _CANONICAL[_spelling] = _name
# Case is part of a symbol (5 mW is not 5 MW), so only spelled-out words ignore it.
_WORDS = {spelling: name for spelling, name in _CANONICAL.items() if len(spelling) > 3 and spelling.islower()}
# "30 year", "2025 second": before a noun, or as an ordinal, the singular is rarely the unit of
# the number, so it needs a value of one.
# Rates have no plural or article to be careful of; ``measure`` finds them.
_RATES = {"bps": "basis-point", "bp": "basis-point", "basis points": "basis-point", "basis point": "basis-point",
          "percentage points": "percentage-point", "percentage point": "percentage-point", "x": "multiple", "times": "multiple",
          "points": "point", "cents": "cent", "pence": "penny"}
_SINGULAR = {w for w in _CANONICAL if w.islower() and w.isalpha() and (len(w) > 3 or w == "day")
             and (w + "s" in _CANONICAL or w + "es" in _CANONICAL)} | {"foot"}
_TIME = {"second", "millisecond", "minute", "hour", "day", "week", "month", "year"}

_WORD = r"[A-Za-zµμ°²³][A-Za-zµμ°²³0-9-]*"
_NUMBER_RE = re.compile(
    r"(?<![\w.,])(?:[-−(]\s?)?(\d[\d,]*(?:\.\d+)?|\.\d+)(?:[ \t\xa0]*(thousand|million|billion)\b)?", re.IGNORECASE)
_GAP = r"[ \t\xa0]?"
_AFTER_RE = re.compile(rf"({_GAP})({_WORD})(?:({_GAP}/{_GAP}|(?: of(?: [a-z]+){{1,2}})?[ \xa0]per[ \xa0])({_WORD}))?(?![\w²³°])")
# What may not come next: more of a rate, a second number ("5 min 30 s", "8 g per 100 g"), or,
# after a one-letter unit, a name ("200 W Main Street").
_MORE_RATE_RE = re.compile(r"\s*[/*×·^]|\s+(?:per|a|an|each|every|daily|weekly|monthly|yearly|annually|hourly)\b", re.IGNORECASE)
_NEXT_NUMBER_RE = re.compile(r"[ \t\xa0]+\d")
_LATER_RATE_RE = re.compile(  # "3 hours of work a day", "1,240 kg CO2e/employee"
    r"[^.,;:\n\r]*?(?:/|\b(?:per|each|every)\b|\b(?:a|an) (?:second|minute|hour|day|week|month|year)\b|\bto the\b)", re.IGNORECASE)
_NEXT_PART_RE = re.compile(rf"\s*(?:,|\band\b)\s*\d[\d.,]*{_GAP}({_WORD})", re.IGNORECASE)  # "1 year and 6 months"
_NEXT_WORD_RE = re.compile(r"[ \t\xa0]+([A-Za-zµμ°]+)")
_YEAR_LABEL_RE = re.compile(r"[:=|\t]\s*$")
_NEXT_NAME_RE = re.compile(r"[ \t\xa0]+[A-Z]")
_ENDS_RE = re.compile(r"\s*(?:$|[\n\r.,;)\]|])")
# "Drivers: 48 Miles: 12,400": the word after 48 is the next label. A spelled-out unit is not
# trusted when a label's colon and another number follow; nor a capitalised one when the next
# table cell holds a number without the same unit ("48 Miles | 12,400", not "12 Hours | 10 Hours").
_NEXT_LABEL_RE = re.compile(r"[^.,;:=|\t\n\r\d]*[:=]\s*[$€£]?\d")
_NEXT_CELL_RE = re.compile(rf"[ \xa0]*[|\t]\s*[$€£]?\d[\d.,]*{_GAP}({_WORD})?")
# "Weight (g): 200": the bracket belongs to the label right before this number.
_BRACKET_RE = re.compile(rf"\w[ \t\xa0]+[(\[](?:in )?({_WORD}(?:/{_WORD})?)[)\]][ \t\xa0:=|]*$")
_NOT_IN_BRACKETS = {"m", "s", "h", "L", "l", "W", "J", "V", "N"}
_SCALE = {"thousand": 1e3, "million": 1e6, "billion": 1e9}


def _one(word):
    return _CANONICAL.get(word) or _WORDS.get(word.lower(), "")


def _split(text):
    return re.split(r"\s?/\s?|(?:\s+of(?:\s+[a-z]+){1,2})?\s+per\s+", (text or "").strip())


def canonical(text):
    """A comparable name for a unit's text ("hrs" and "hours" match), or "" if it is not one.
    A rate needs a recognised unit on top only: "8 g/serving", "40 L/min"."""
    if (text or "").strip().lower() in _RATES:
        return _RATES[text.strip().lower()]
    parts = _split(text)
    top = _one(parts[0])
    if not top or len(parts) > 2:
        return ""
    return top if len(parts) == 1 else f"{top}/{_one(parts[1]) or parts[1].lower()}"


def _unit_after(citation, start, end, number):
    """The unit printed right after the number that ends at ``end``, or "" when there is none
    or when anything about it is in doubt: a bare number is the safe answer."""
    m = _AFTER_RE.match(citation, end)
    if not m or not _one(m.group(2)):
        return ""
    space, word, _per, below = m.groups()
    rest = citation[m.end():]
    ends = bool(_ENDS_RE.match(rest))
    if _MORE_RATE_RE.match(rest) or _NEXT_NUMBER_RE.match(rest) or _LATER_RATE_RE.match(rest):
        return ""
    part, following = _NEXT_PART_RE.match(rest), _NEXT_WORD_RE.match(rest)
    if part and _one(part.group(1)) not in ("", _one(word)):
        return ""  # half of a longer quantity
    if following and (following.group(1) == "m" or following.group(1) in _CANONICAL):
        return ""  # a product of units: "50 ft lbs", "9.8 N m"
    if len(word) > 3 and _NEXT_LABEL_RE.match(rest):
        return ""
    cell = _NEXT_CELL_RE.match(rest)
    if cell and len(word) > 3 and word[0].isupper() and _one(cell.group(1) or "") != _one(word):
        return ""
    if word == "bar" and not ends:
        return ""  # "3 bar areas"
    if below and not _one(below) and not ends:
        return ""  # "hours per working day" cut short
    if len(word) == 1 and ((not space and word in "sNJ") or _NEXT_NAME_RE.match(rest)):
        return ""  # "the 1990s", "200 W Main Street"
    if word[0].isupper() and word not in _CANONICAL and not ends:
        return ""  # "Employees 1,240 Hours worked 5,000": the next label
    if word.lower() in _SINGULAR and number > 1:
        return ""
    if (_one(word) in _TIME and 1900 <= number < 2100 and re.search(r"\d{4}\s*$", citation[start:end])
            and not _YEAR_LABEL_RE.search(citation[:start])):
        return ""  # a calendar year
    return m.group(0).strip()


def unit_in(citation, value):
    """The unit ``citation`` prints for ``value``, verbatim, or "". If the value is printed more
    than once, every place must agree."""
    if not isinstance(citation, str) or isinstance(value, bool) or not isinstance(value, (int, float)):
        return ""
    found = {}
    for m in _NUMBER_RE.finditer(citation):
        number = float(m.group(1).replace(",", "")) * _SCALE.get((m.group(2) or "").lower(), 1)
        if not math.isclose(number, abs(value), rel_tol=1e-9, abs_tol=0.0):
            continue
        unit = _unit_after(citation, m.start(), m.end(), number)
        if not unit:
            label = _BRACKET_RE.search(citation[:m.start()])
            if label and label.group(1) not in _NOT_IN_BRACKETS and not re.match(r"[ \t\xa0]*[(\[A-Za-z]", citation[m.end():]):
                unit = label.group(1) if canonical(label.group(1)) else ""
        found.setdefault(canonical(unit), unit)
    return next(iter(found.values())) if len(found) == 1 else ""


def operand_units(segment):
    """The unit of each operand of a computed segment (then of its total, if it has one)."""
    values = list(segment.get("operands") or [])
    if segment.get("total") is not None:
        values.append(segment["total"])
    citations = segment.get("citation")
    if not isinstance(citations, list) or len(citations) != len(values):
        return [""] * len(values)
    return [unit_in(c, v) for c, v in zip(citations, values)]


def shown_unit(segment):
    """The unit to show after a verified segment's value, or ""."""
    if segment.get("shown_as"):  # settled against the whole document (``analystos.l4.measure``)
        kind, _, unit = segment["shown_as"].partition(" ")
        return unit if kind == "number" else ""
    if segment.get("format") != "number" or segment.get("value") is None:
        return ""
    if segment.get("type") == "quote":
        return unit_in(segment.get("citation"), segment["value"])
    if segment.get("type") == "computed" and segment.get("operation") in ("sum", "difference", "average", "remainder"):
        units = operand_units(segment)
        if units and all(units) and len({canonical(u) for u in units}) == 1:
            return max(units, key=len)  # "1 hour" + "2 hours" -> "3 hours"
    return ""


def shown_format(segment):
    """``segment``'s format for ``format_number``, with its unit: "number g"."""
    if segment.get("shown_as"):
        return segment["shown_as"]
    unit = shown_unit(segment)
    return f"number {unit}" if unit else segment.get("format")


def unit_key(segment):
    """What two figures must share to stand on one axis, beyond their format; "" if nothing."""
    if str(segment.get("shown_as") or "").startswith("money"):
        return segment["shown_as"]
    return canonical(shown_unit(segment)) or shown_unit(segment)


_RATE_AGAIN_RE = re.compile(r"[\s*_(\-\u2013]*(basis[\s-]points?|bps?|percentage[\s-]points?|points?|pts|pp|times|x|cents?|pence)\b", re.IGNORECASE)


def repeats_rate(text, segment):
    """True if ``text``, what follows a figure, names its rate again: "points" after "1.8 percentage points"."""
    named = _RATE_AGAIN_RE.match(text)
    if canonical(shown_unit(segment)) not in set(_RATES.values()) or not named:
        return False
    word = re.sub(r"[\s-]+", " ", named.group(1).lower())
    said = {"pts": "point", "pp": "percentage-point", "cent": "cent", "point": "point"}.get(word) or canonical(word)
    own = canonical(shown_unit(segment))
    return said == own or (said == "point" and own in ("percentage-point", "basis-point"))


_NAMED_AGAIN_RE = re.compile(rf"[\s(\[\-–]*({_WORD})")
_BELOW_AGAIN_RE = re.compile(rf"\s*(?:/|\b(?:per|a|an|each|every)\b)\s*({_WORD})", re.IGNORECASE)


def starts_with_unit(text, segment):
    """True if ``text`` (what follows a figure) begins by naming the figure's own unit again,
    or either half of it: "hours", "-hour", "(hours)", and "per week" after "hours per week"."""
    top, _, below = canonical(shown_unit(segment)).partition("/")
    if not top:
        return False
    if " of " in shown_unit(segment) and re.match(r"\s+of\b", text):
        return True
    named, rate = _NAMED_AGAIN_RE.match(text), _BELOW_AGAIN_RE.match(text)
    if named and _one(re.split("-", named.group(1))[0]) == top:
        return True
    return bool(below and rate) and (_one(rate.group(1)) or rate.group(1).lower()) == below


_QUOTED_UNIT_RE = re.compile(r"[\d.](?:\s?(?:thousand|million|billion|trillion|bn|mn|mm|[kKmMbB])\b)?\s?(bps?|basis points?|times|cents?|pence|kg|km|[MGk]Wh?|[GTM]B|tonnes?)(?![\w/\u00b2\u00b3])(?:(?<=cent)|(?<=cents)|(?<=pence)|(?!\s+(?:a|per|each|every)\b))", re.IGNORECASE)


def quoted_unit(figure, figures=None):
    """The unit a client's own words print beside a plain figure ("25 bps", "180 g"), or "". A sum,
    difference or average of ``figures`` that all have one unit has it too."""
    if figures and figure.get("basis") == "computed" and figure.get("unit") in ("count", "other") \
            and figure.get("operation") in ("sum", "difference", "remainder", "average"):
        units = [quoted_unit(figures[i], figures) if i in figures else "" for i in figure.get("inputs") or []]
        if units and all(units) and len({canonical(u) for u in units}) == 1:
            return max(units, key=len)
    if figure.get("unit") not in ("count", "other") or figure.get("basis") != "client":
        return ""
    quote = str(figure.get("quote") or "")
    found = _QUOTED_UNIT_RE.search(quote)
    return found.group(1) if found else unit_in(quote, figure["value"])
