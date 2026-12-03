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
_NUMBER_TOKEN_RE = re.compile(
    r"(\(?-?)\$?\s*(\d[\d,]*\.?\d*|\.\d+)\s*"
    r"(thousand|million|billion|bn|mm|k|m|b)?(?![a-zA-Z])",
    re.IGNORECASE,
)
_SCALE_WORDS = {
    "k": 1_000, "thousand": 1_000,
    "m": 1_000_000, "mm": 1_000_000, "million": 1_000_000,
    "b": 1_000_000_000, "bn": 1_000_000_000, "billion": 1_000_000_000,
}
_SCALE_DECLARATION_RE = re.compile(
    r"\bin\s+(thousands|millions|billions)\b"
    r"|\b(thousands|millions|billions)\s+of\s+(?:u\.?\s?s\.?\s+)?dollars\b",
    re.IGNORECASE,
)
_DECLARED_SCALE = {"thousands": 1_000, "millions": 1_000_000, "billions": 1_000_000_000}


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
    """Every number ``text`` spells, in order: ``$`` and commas stripped, a
    trailing scale word applied, a leading ``-`` or ``(`` making it negative."""
    out = []
    for match in _NUMBER_TOKEN_RE.finditer(text):
        sign_part, digits, scale = match.groups()
        value = float(digits.replace(",", ""))
        if scale:
            value *= _SCALE_WORDS[scale.lower()]
        if not math.isfinite(value):
            continue  # a digit run too long for a float is "inf", not a number: it supports no value
        if "-" in sign_part or "(" in sign_part:
            value = -value
        out.append(value)
    return out


def detect_scale(text):
    """The multiplier a document declares once ("in millions" -> 1_000_000); the
    largest if several; 1 if none."""
    found = {_DECLARED_SCALE[(m.group(1) or m.group(2)).lower()] for m in _SCALE_DECLARATION_RE.finditer(text)}
    return max(found) if found else 1


def _has_own_scale_word(text):
    """True if ``text`` spells its own scale word anywhere ("$1.2 million"), as
    opposed to being a bare number a document-wide scale declaration applies to
    ("1,842.0"). Mirrors ``analystos.l2.analyze._has_own_scale_word`` (Slice 103)
    so this independent verifier reaches the same verdict as the analyzer."""
    for match in _NUMBER_TOKEN_RE.finditer(text):
        if match.group(3):
            return True
    return False


def value_supported(value, citation, doc_scale=1):
    """True if ``value`` equals a number ``citation`` spells, as printed (if
    ``citation`` carries its own scale word) or times ``doc_scale`` (if it is
    bare under a document-wide declared scale). Sign matters: -1050 never
    matches 1050.

    Slice 103: for a bare citation under a declared scale, only the scaled
    value is supported - the unscaled literal is refused, even though it also
    appears in the text, matching ``analystos.l2.analyze._value_matches_text``
    so the offline verifier never disagrees with the analyzer."""
    scale = 1 if _has_own_scale_word(citation) else doc_scale
    return any(_same(parsed * scale, value) for parsed in parse_numbers(citation))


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
                if not isinstance(cite, str) or not value_supported(_num(value), cite, doc_scale):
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
