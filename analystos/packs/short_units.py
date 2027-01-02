"""What a short unit ("m", "mm", "k", "b") in a client's quote stands for (Slice 165).

``numbers.find_numbers`` is given a few words and reads every "m" as a million, so "6.8 m long" was
6,800,000. Here the quote's number is judged where the client wrote it, by the main checker's own rule
(``seal_verify``, Slice 164). That rule also serves product labels, and leaves "We turn over 12m" open. A client
writes most amounts like that, so an "m" touching its number, which the rule leaves open, is millions when the
word it belongs to is an amount ("Payroll is", "we owe"), or a business is growing to it. The reverse also holds:
"We sold 500m of ribbon" has a word of trade in it and is still no million. Anything else stays open.
"""
import re
from functools import lru_cache

from analystos.l4.seal_verify import (_BIG_OF_RE, _COUNT_RE, _FINANCE_RE, _GOES_ON_RE, _GOODS_NAME_RE, _HINT_RE, _LIMIT_RE, _MONEY_RE,
                                      _PHYSICAL_RE, _PLAIN_WORD, _SECURITY_RE, _clause_before, _words, detect_scale, document_classes,
                                      match_key, supported_values)

_SHORT_RE = re.compile(r"\d\s?-?(mm|[kmb])$", re.IGNORECASE)
_SIGN_RE = re.compile(r"[$\u20ac\u00a3]")
_FEW = r"(?:\s+(?:about|over|around|nearly|almost|roughly|approximately|just|only|some|another|up|to|at|of|currently|now|still|a|an|total)){0,4}\s*$"
# What an amount can be the amount of. The word must be the one the number belongs to: "market" is, "market stall" is not.
_AMOUNT = (r"turnover|revenues?|sales|profits?|loss(?:es)?|income|earnings|takings|ebitda|arr|mrr|gmv|aum|costs?|expenses?|overheads?|bills?|invoices?|rent|payroll|wages|salar(?:y|ies)|"
           r"budgets?|spend(?:ing)?|marketing|capex|debts?|loans?|overdraft|mortgage|borrowings?|bonds?|cash|savings|reserves?|funds?|funding|grants?|donations?|legac(?:y|ies)|endowment|"
           r"investments?|valuation|market|subsid(?:y|ies)|memberships?|rounds?|penalt(?:y|ies)|fuel|energy|targets?|offers?|bids?|quotes?|estimates?|prices?|fees?|fines?|tax|stock|inventory|backlog|pipeline|order\s+book|burn|total|number|figure|"
           r"traffic|footfall|attendance|downloads|views|users|customers|members|subscribers|visitors|visits|audience|followers")
_HEAD_RE = _words(rf"\b(?:{_AMOUNT})(?:\s+(?:needed|required|sought|overall|today|now|alone|combined|limit|plan|gap|cap|bill|totals?|(?:bring|brings|brought)\s+in|made\s+up|cut\s+to|(?:fell|rose|grew|down|up)\s+to))?\s*$")
_IS_RE = _words(r"(?:\s*[:=]|\s+(?:(?:is\s+|are\s+)?sitting\s+at|is|are|was|were|will\s+be|would\s+be|comes?\s+to|came\s+to|stands?\s+at|stood\s+at|(?:is\s+|are\s+)?sit(?:s|ting)?\s+at|runs?\s+at))" + _FEW)
_WHOSE_RE = _words(r",|\s(?:on|for|of|in|at|from|to|per|with|across|over|last|this|next|that|which|we)\s")
_PRONOUN_RE = _words(r"\b(?:it|that|this|they|we|which|what|who|there|those|these|he|she)\s*$|^\W*$")
# A verb whose object is money, straight before its amount.
_PAYS_RE = _words(r"\b(?:turn(?:s|ed|ing)?\s+over|spen[dt]s?|spending|ow(?:e|es|ed|ing)(?:\s+(?:the\s+)?(?:bank|hmrc|lenders?|suppliers|creditors|them|him|her))?|borrow(?:s|ed|ing)?|rais(?:e|es|ed|ing)|invest(?:s|ed|ing)?|writ(?:e|es|ing)\s+off|wrote\s+off|"
                  r"written\s+off|sav(?:e|es|ed|ing)|burn(?:s|ed|ing)?(?:\s+through)?|pa(?:y|ys|id|ying)|cost(?:s|ing)?(?:\s+(?:us|them|you))?|los(?:e|es|ing)|lost|worth|"
                  r"quoted(?:\s+us)?|earn(?:s|ed|ing)?|fin(?:e|ed)(?:\s+us)?|claim(?:s|ed|ing)?|(?:bring|brings|brought|bringing)\s+in|(?:put|putting)\s+in)" + _FEW)
_SOLD_FOR_RE = _words(r"\b(?:sold|sell|buy|bought|acquired|hit\s+us|fined\s+us|sued\s+us)\b[^.,;\d]{0,40}\sfor\s*$")
_IN_MONEY_RE = _words(r"\s*(?:in|from|at)\s+(?:the|our)\s+bank\b|\s+(?:of|in)\s+(?:annual\s+)?(?:cash|revenues?|sales|debt|savings|funding|stock|turnover|profit|costs|income|donations|grants|arr)\b")
_SEEN_RE = _words(r"\s+(?:page\s?)?(?:views|hits|streams|plays|clicks|visits|downloads|impressions|passengers|visitors|followers|subscribers|users|customers|members|people|listeners|readers|viewers|players|fans)\b|\s+(?:business|company|turnover)\b")
_SENDS_RE = _words(r"\b(?:sell|ship|send|carry|deliver|handle|make|print|process|move|serve|bake|brew|pack|get)(?:s|es)?" + _FEW)
# Growth, years and "we need 15m to open" say "amount" only of a business, in a text that talks of money and prints no physical unit.
_WE_RE = _words(r"\b(?:we|i|they|rivals?|competitors?|compan(?:y|ies)|business(?:es)?|firms?|groups?|investors)\b|^\W*(?:did|made|want|hoping|aiming|need|hit|do)\b")
_GROWTH_RE = _words(r"\b(?:(?:get|go|going|grow|grew|growing|grown|move|scal\w+)\s+(?:it\s+|sales\s+)?(?:from|to)|from\s+(?:about\s+)?\d[\d.]*m\s+to|doubl\w+(?:\s+to)?|tripl\w+(?:\s+to)?|reach\w*|hit|hits|did|does|do|doing|made|"
                    r"make|makes|want(?:s|ed)?|(?:aim\w*|hop(?:e|es|ing))\s+for|goal\s+(?:is|of))" + _FEW)
_GROWING_RE = _words(r"\b(?:costs?|margins?|prices?|growth|grow(?:s|ing)?|revenue|investors?|board)\b")
_TO_FUND_RE = _words(r"\s+to\s+(?:open|build|fund|buy|invest|expand|launch|hire|grow|finish|refit|acquire|start|scale)\b")
_NEED_RE = _words(r"\b(?:need|needs|needed|want|wants|have|find|raise)" + _FEW)
_REACH_RE = _words(r"\b(?:up|down|out|back)\s+to\s*$")  # "drones go up to 120m"
# Signs of a length that the shared rule reads past: "500m of ribbon", "Sales of 3m poles", "most profit on 6m".
_OF_STUFF_RE = _words(rf"\s*of\s+(?!(?:[a-z]+\s+)?(?:{_AMOUNT}|people|them|these|those|it|which|that|what|our|the|us|new|product|goods|business|work|equity|assets|damage|value|losses)\b)[a-z]+")
_PLURAL_RE = _words(r"\s+(?!(?:across|plus|less|is|was|as|this|its|has|does|always|perhaps|versus|vs|yes|ours|theirs|us|years?|months?)\b)(?-i:[a-z]+)s\b")
_COMES_FROM_RE = _words(r"\b(?:com(?:e|es|ing)\s+from|(?:profits?|margins?)\s+on)\s*$")
_A_HIGH_RE = _words(r"\s*(?:high|low)\s*(?:$|[.,;]|(?:in|of|for|last|this|set|back)\b)")
_LASTS_RE = _words(r"\b(?:contracts?|leases?|terms?|warrant(?:y|ies)|subscriptions?|agreements?|tenanc(?:y|ies)|deals?|loans?|notice|payback|projects?)\b[^.;,\d]{0,20}$")
# These count as money in an annual report and not in a client's note: "Site notes: north wall 8m".
_WEAK = ("notes", "equipment", "interest", "consideration", "provision", "provisions", "guidance", "securities", "plant")
# "Flat 3B", "Gate 14M": part of a name.
_PLACE_RE = _words(r"\b(?:flat|gate|unit|room|suite|bay|plot|floor|row|seat|platform|apartment|apt|building|block|route|bus|stand|stall|no\.?|number|at|highway|hwy|exit)\s*$")
_K_NAME_RE = _words(r"\b(?:couch|train(?:s|ing)?|park\s?run|runs?|running|race[sd]?|racing|marathon|shoot(?:s|ing)?|film(?:s|ed|ing)?|footage|video|edit(?:s|ing)?|won\s+the)\b")


_CONTEXT = 300  # characters on each side of a number that can say what it is


@lru_cache(maxsize=8)
def _document(client_text):
    """What one client text says as a whole, and its lines folded as quotes are."""
    money = detect_scale(client_text) != 1 or any(regex.search(client_text) for regex in (_FINANCE_RE, _GROWING_RE, _SIGN_RE))
    return (detect_scale(client_text), document_classes(client_text), money, bool(_PHYSICAL_RE.search(client_text)),
            [match_key(line) for line in client_text.splitlines()], match_key(client_text))


def _places(quote, token, client_text):
    """``{(words before, words after)}`` the number, for each place in ``client_text`` that ``quote`` can come from."""
    key, found = match_key(quote), set()
    lead = len(match_key(quote[:token.start] + "0")) - 1  # where the number starts, spaces before it kept
    tail = len(match_key(quote[:token.end]))
    *_, lines, whole = _document(client_text)
    for folded in (*lines, None):
        if folded is None:
            if found:
                break
            folded = whole  # a quote may run over a line break: "We turn over\n12m a year"
        start = 0
        while key and (start := folded.find(key, start)) >= 0:
            found.add((folded[max(0, start + lead - _CONTEXT):start + lead], folded[start + tail:start + tail + _CONTEXT]))
            start += 1
    return found


def _sentence(before):
    return re.split(r"[.!?]\s+", before)[-1]


def _rest(after):
    """The words after a number that belong to its own clause."""
    return re.split(r"[;|,]|[.!?](?:\s|$)|\s(?:and|but|while|whereas|so)\s", after)[0]


def _belongs_to(before):
    """The words a number is said to be: "offer" of "Our offer on the table is 45m". ``None`` without an "is"."""
    found = _IS_RE.search(before)
    if not found:
        return None
    clause = _clause_before(re.split(r"[.!?;]\s+", before[:found.start()])[-1])
    return _WHOSE_RE.split(clause.strip(" -*\u2022"))[0]


def _a_length(before, after):
    """True if the words say a length although money is near: the shared rule then reads a million."""
    if _IN_MONEY_RE.match(after) or _SEEN_RE.match(after):
        return False
    if _A_HIGH_RE.match(after) and re.search(r"\b(?:an?|record|the)\s*$", before):
        return True  # "We hit a 9m high in 2024": not nine metres either
    if _OF_STUFF_RE.match(after) or _COMES_FROM_RE.search(before):
        return True
    noun = _PLURAL_RE.match(after)
    if noun and not any(regex.search(noun.group(0)) for regex in (_COUNT_RE, _SECURITY_RE, _FINANCE_RE, _MONEY_RE, _SEEN_RE, _GOES_ON_RE)) and not _GOODS_NAME_RE.match(after):
        return True
    owner = _belongs_to(before)
    said = [word.lower() for word in _MONEY_RE.findall(_clause_before(_sentence(before)))]
    if said and set(said) <= set(_WEAK) and not _PAYS_RE.search(before) and not re.search(rf"\b(?:{'|'.join(_WEAK)})\b\W*(?:(?:is|are|was|were|of|at)\s+)?$", before, re.IGNORECASE):
        return True
    return bool(owner) and not (_HEAD_RE.search(owner) or _PRONOUN_RE.search(owner) or _COUNT_RE.search(owner.split()[-1]) or _MONEY_RE.fullmatch(owner.split()[-1]))


def _an_amount(before, after, money, physical):
    """True if the client's words say that one "12m" is money or a count."""
    before = _sentence(before)
    clause, rest, owner = _clause_before(before), _rest(after), _belongs_to(before)
    word = re.match(r"\s*([a-z][\w'-]*)", rest, re.IGNORECASE)
    noun = word and word.group(1).lower() not in _PLAIN_WORD and not _GOES_ON_RE.match(word.group(1)) and word.group(1).lower() != "so"
    if _IN_MONEY_RE.match(after) or _SEEN_RE.match(after):
        return True
    if not noun and (_HEAD_RE.search(owner) if owner else _PAYS_RE.search(before) or _SOLD_FOR_RE.search(before) or _HEAD_RE.search(re.sub(_FEW, "", before, flags=re.IGNORECASE))):
        return True
    if _HINT_RE.search(f"{clause} | {rest}") or _LIMIT_RE.search(before) or _BIG_OF_RE.search(before) or _REACH_RE.search(before):
        return False
    if _GOODS_NAME_RE.match(after):
        return bool(_SENDS_RE.search(before))
    if noun or not money or physical or not _WE_RE.search(clause):
        return False
    return bool(_GROWTH_RE.search(before) or _NEED_RE.search(before) and _TO_FUND_RE.match(after))


def read(quote, token, client_text):
    """``(value, is_length)`` for the one number ``token`` of ``quote``. ``value`` is ``None`` where the client's
    text does not say what its short unit is."""
    unit = _SHORT_RE.search(token.text.strip())
    if token.value is None or token.kind is not None or not unit:
        return token.value, False
    scale, classes, money, physical, *_ = _document(client_text)
    sure = {value for value, certain in supported_values(quote, scale, classes) if certain}
    places, letter = _places(quote, token, client_text), unit.group(1).lower()
    tight = not re.search(r"[\s-](?:m?m|b)$", token.text.strip(), re.IGNORECASE)
    if sure == {token.value}:
        if letter == "b" and not all(_FINANCE_RE.search(_sentence(before)) or _PAYS_RE.search(before) or _HEAD_RE.search(_belongs_to(before) or "")
                                     or _IN_MONEY_RE.match(after) or _SEEN_RE.match(after) or _COUNT_RE.match(after.strip()) or token.text.strip()[-2].isdigit() and _PLURAL_RE.match(after) for before, after in places):
            return None, False  # "We store 64 b per record", "12B Station Road"
        if not re.search(r"\s[a-z]+$", token.text.strip(), re.IGNORECASE) and any(
                _PLACE_RE.search(before) and re.match(r"\s*(?:$|[.,;]|(?:is|was|has)\b)", after) and not (_FINANCE_RE.search(_sentence(before)) or money and re.search(r"\bat\s*$", before)) for before, after in places):
            return None, False  # "Flat 3B is empty"
        if letter == "k" and re.fullmatch(r"(?:4|5|8|10)\s?k", token.text.strip(), re.IGNORECASE) and any(
                _K_NAME_RE.search(_clause_before(before) + " | " + _rest(after)) for before, after in places):
            return None, False  # "couch to 5k", "we shoot in 4k"
        if letter in ("m", "mm") and any(_a_length(before, after) for before, after in places):
            return None, False
    elif len(sure) == 1 and letter == "m" and any(
            _LASTS_RE.search(before) or _A_HIGH_RE.match(after) and re.search(r"\b(?:an?|record|the)\s*$", before) for before, after in places):
        return None, False  # "Every contract is 12m long" may be months
    if sure:
        value = sure.pop() if len(sure) == 1 else None
        return value, value is not None and value != token.value
    if letter in ("m", "b") and tight and places:
        if all(_an_amount(before, after, money and letter == "m", physical) for before, after in places) and not any(_a_length(before, after) for before, after in places):
            return token.value, False
    return None, False
