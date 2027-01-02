"""What a short unit ("m", "mm", "k", "b") in a client's quote stands for (Slice 165).

``numbers.find_numbers`` is given a few words and reads every "m" as a million, so "6.8 m long" was
6,800,000. Here the quote's number is judged where the client wrote it, by the main checker's own rule
(``seal_verify``, Slice 164). That rule also serves product labels, and leaves "We turn over 12m" open. A client
writes most amounts like that, so an "m" touching its number, which the rule leaves open, is millions when the
words around it are about money or growth and none of them is about a length. Anything else stays open.
"""
import re
from functools import lru_cache

from analystos.l4.seal_verify import (_BIG_OF_RE, _FINANCE_RE, _GOES_ON_RE, _GOODS_NAME_RE, _HINT_RE, _LIMIT_RE, _MONEY_RE,
                                      _PHYSICAL_RE, _PLAIN_WORD, _TRADE_RE, _clause_before, _words, detect_scale, document_classes,
                                      match_key, supported_values)

_SHORT_RE = re.compile(r"\d\s?-?(mm|[kmb])$", re.IGNORECASE)
_SIGN_RE = re.compile(r"[$\u20ac\u00a3]")
_FEW = r"(?:\s+(?:about|over|around|nearly|almost|roughly|approximately|just|only|some|up|to|at|is|was|are|were|of|currently|now|still)){0,4}\s*$"
# Straight before the number, these are about money whatever else the sentence mentions.
_TURNS_OVER_RE = _words(r"\b(?:turn(?:s|ed|ing)?\s+over|turnover|payroll|wages|salaries|revenues?|sales|profits?|ebitda|overheads?|arr|mrr)" + _FEW)
_BUSINESS_RE = _words(r"\b(?:turn(?:s|ed|ing)?\s+over|market|payroll|wages|salar(?:y|ies)|bank|overheads?|burn(?:s|ed|ing)?|saves?|saved|budget\w*|paying|pays?|paid|quoted|los(?:e|es|ing)|lost|rent|runs?\s+at)\b")
_IN_BANK_RE = _words(r"\s*(?:in|from|at)\s+(?:the|our)\s+bank\b|\s+(?:of|in)\s+(?:cash|revenue|sales|debt|savings|funding)\b")
# Growth and years say "amount" only in a text that talks of money and prints no physical unit.
_GROWTH_RE = _words(r"\b(?:get|go|going|grow|grew|growing|grown|move|scale[ds]?|scaling|doubl\w+|tripl\w+|reach\w*|hit|hits|did|do|want|aim\w*|goal)\b")
_GROWING_RE = _words(r"\b(?:growth|grow(?:s|ing)?|revenue|investors?|board)\b")
_YEAR_RE = _words(r"\s*(?:a|per|each|every|last|this|next)\s+(?:year|quarter|month)\b|\s*(?:annually|yearly)\b|\s*(?:by|in)\s+(?:19|20)\d\d\b")


@lru_cache(maxsize=8)
def _document(client_text):
    return detect_scale(client_text), document_classes(client_text)


def _places(quote, token, client_text):
    """``[(words before, words after)]`` for each line of ``client_text`` that holds ``quote``, or ``[]`` where the
    quote is not within one line."""
    key, found = match_key(quote), []
    lead = len(match_key(quote[:token.start] + "0")) - 1  # where the number starts, spaces before it kept
    tail = len(match_key(quote[:token.end]))
    for line in client_text.splitlines():
        folded, start = match_key(line), 0
        while key and (start := folded.find(key, start)) >= 0:
            found.append((folded[:start + lead], folded[start + tail:]))
            start += 1
    return found


def _an_amount(before, after, money, physical):
    """True if the client's words around one "12m" are about money or growth, and nothing there is a length."""
    before = re.split(r"[.!?]\s+", before)[-1]
    clause, rest = _clause_before(before), re.split(r"[;|,]|[.!?](?:\s|$)", after)[0]
    if _TURNS_OVER_RE.search(clause):
        return True
    if _HINT_RE.search(f"{clause} | {rest}") or _LIMIT_RE.search(before) or _BIG_OF_RE.search(before):
        return False
    if _GOODS_NAME_RE.match(after):
        return True
    word = re.match(r"\s*([a-z][\w'-]*)", rest, re.IGNORECASE)
    if word and word.group(1).lower() not in _PLAIN_WORD and not _GOES_ON_RE.match(word.group(1)):
        return False  # "6m poles"
    if any(regex.search(clause) for regex in (_FINANCE_RE, _MONEY_RE, _TRADE_RE, _BUSINESS_RE)) or _IN_BANK_RE.match(after):
        return True
    return money and not physical and bool(_GROWTH_RE.search(clause) or _YEAR_RE.match(after))


def read(quote, token, client_text):
    """``(value, is_length)`` for the one number ``token`` of ``quote``. ``value`` is ``None`` where the client's
    text does not say what its short unit is."""
    unit = _SHORT_RE.search(token.text.strip())
    if token.value is None or token.kind is not None or not unit:
        return token.value, False
    scale, classes = _document(client_text)
    sure = {value for value, certain in supported_values(quote, scale, classes) if certain}
    if sure == {token.value} and unit.group(0)[1:].strip() == "b" and unit.group(0) != unit.group(0).replace(" ", ""):
        # "We store 64 b per record": a counted thing in the sentence does not make bits into billions.
        if not all(_FINANCE_RE.search(before) or _BUSINESS_RE.search(before) for before, _ in _places(quote, token, client_text)):
            return None, False
    if sure:
        value = sure.pop() if len(sure) == 1 else None
        return value, value is not None and value != token.value
    if unit.group(1).lower() == "m" and not re.search(r"[\s-]m$", token.text.strip(), re.IGNORECASE):
        money = scale != 1 or any(regex.search(client_text) for regex in (_FINANCE_RE, _GROWING_RE, _SIGN_RE))
        physical = bool(_PHYSICAL_RE.search(client_text))
        places = _places(quote, token, client_text)
        if places and all(_an_amount(before, after, money, physical) for before, after in places):
            return token.value, False
    return None, False
