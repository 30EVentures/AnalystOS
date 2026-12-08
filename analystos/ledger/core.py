"""The ledger rules (Slice 154): a Python port of FlashyLabs' flashy-ledger.

Ported from ``src/domain/entry.ts`` and ``src/domain/post.ts`` at commit ``ed3f80c``
(2026-10-13). One entry is one movement of one asset for one identity. Entries are
never updated or deleted: a mistake is corrected by posting a mirror image
(``reverse``). Amounts are whole numbers of an asset's smallest unit, never floats.

``hash_entry`` must stay byte-compatible with Flashy's ``hashEntry``: the fields, their
order, the NUL (U+0000) separator and the timestamp format (JavaScript's ``toISOString``,
milliseconds and ``Z``) are part of the format. ``tests/test_ledger.py`` checks it
against hashes Flashy's own code produced.
"""

import hashlib
import re
from datetime import datetime, timezone

KINDS = ("EARN", "SPEND", "TRANSFER_IN", "TRANSFER_OUT", "ADJUSTMENT", "REVERSAL", "EXPIRY", "MIGRATION", "DECAY")
MAX_SAFE = 2 ** 53 - 1  # JavaScript's exact-integer range; the two ports must agree on every amount


class LedgerError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class ReplayMismatch(LedgerError):
    """A stored entry answered an idempotency key, but it is not what was sent (C-FIN-9)."""


def minor(value):
    """A whole number of minor units. ``True``, ``0.5`` and ``"5"`` are refused, never coerced."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise LedgerError("PRECISION", f"minor units must be whole numbers, got {value!r}")
    if abs(value) > MAX_SAFE:
        raise LedgerError("PRECISION", f"{value} exceeds the exact integer range")
    return value


# Flashy's identity guard (src/domain/identity.ts): values with no innocent reading.
_NATURAL_KEYS = (
    ("an email address", re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$"), False),
    ("a phone number", re.compile(r"^\+\d{8,15}$"), True),
    ("an EVM wallet address", re.compile(r"^0x[0-9a-fA-F]{40}$"), False),
    ("a public key or raw digest", re.compile(r"^0x[0-9a-fA-F]{64}$"), False),
    ("a TON wallet address", re.compile(r"^[EUkO0]Q[A-Za-z0-9_-]{46}$"), False),
)


def assert_opaque_identity(identity_id):
    """Refuse an identity that names a person: once hashed into a chain it can never be removed."""
    if not isinstance(identity_id, str) or not identity_id.strip():
        raise LedgerError("NATURAL_KEY_IDENTITY", "identity_id is empty; an entry must belong to someone")
    for kind, pattern, strip in _NATURAL_KEYS:
        value = re.sub(r"[\s()-]", "", identity_id) if strip else identity_id
        if pattern.match(value):
            raise LedgerError("NATURAL_KEY_IDENTITY",
                              f"identity_id looks like {kind}, which must never enter an append-only record")


def iso(moment):
    """JavaScript's ``Date.prototype.toISOString``: UTC, milliseconds, ``Z``."""
    if not isinstance(moment, datetime) or moment.tzinfo is None:
        raise LedgerError("BAD_TIME", "occurred_at must be a timezone-aware datetime")
    moment = moment.astimezone(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def hash_entry(entry):
    """sha256 over the hashed fields, in Flashy's fixed order, joined by U+0000. ``post``
    refuses U+0000 inside any field, so no two different entries share a canonical string."""
    source = entry["source"]
    canonical = "\x00".join([
        entry["previous_hash"] or "",
        entry["tenant_id"],
        entry["identity_id"],
        entry["asset_id"],
        str(entry["amount"]),
        str(entry["balance_before"]),
        str(entry["balance_after"]),
        entry["kind"],
        source["type"],
        source.get("id") or "",
        entry["idempotency_key"],
        entry["occurred_at"],
    ])
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def post(state, command):
    """The entry a command should produce, or an error. Pure: no store, no clock.

    ``state`` is ``{"balance", "head_hash"}`` for this (tenant, identity, asset).
    ``command`` names tenant_id, identity_id, asset_id, amount (signed: positive
    credits, negative debits), kind, source {type, id?, description?},
    idempotency_key, occurred_at (aware datetime) and optionally allow_negative.
    """
    for field in ("tenant_id", "identity_id", "asset_id", "kind", "source", "idempotency_key", "occurred_at"):
        if command.get(field) in (None, ""):
            raise LedgerError("MISSING_FIELD", f"{field} is required")
    source = command["source"]
    if not isinstance(source, dict) or not isinstance(source.get("type"), str) or not source["type"]:
        raise LedgerError("MISSING_FIELD", "source.type is required")
    hashed_text = [command[f] for f in ("tenant_id", "identity_id", "asset_id", "idempotency_key")]
    hashed_text += [source[key] for key in ("type", "id", "description") if source.get(key) is not None]
    for value in hashed_text:
        if not isinstance(value, str) or "\x00" in value:
            raise LedgerError("BAD_TEXT", "ids, keys and source fields must be text with no U+0000, the hash separator")
    assert_opaque_identity(command["identity_id"])
    amount = minor(command["amount"])
    if amount == 0:
        raise LedgerError("ZERO_AMOUNT", "an entry must move something")
    if command["kind"] not in KINDS:
        raise LedgerError("BAD_KIND", f"kind must be one of {', '.join(KINDS)}")
    before = minor(state["balance"])
    after = minor(before + amount)
    if after < 0 and command.get("allow_negative") is not True:
        raise LedgerError("INSUFFICIENT_BALANCE", f"balance {before} cannot absorb {amount}")
    entry = {
        "tenant_id": command["tenant_id"],
        "identity_id": command["identity_id"],
        "asset_id": command["asset_id"],
        "amount": amount,
        "balance_before": before,
        "balance_after": after,
        "kind": command["kind"],
        "source": {key: source[key] for key in ("type", "id", "description") if source.get(key) is not None},
        "idempotency_key": command["idempotency_key"],
        "occurred_at": iso(command["occurred_at"]),
        "previous_hash": state.get("head_hash"),
    }
    entry["hash"] = hash_entry(entry)
    return entry


def reverse(state, original, reason, occurred_at):
    """Undo an entry by posting its mirror image; history is never rewritten."""
    return post(state, {
        "tenant_id": original["tenant_id"], "identity_id": original["identity_id"],
        "asset_id": original["asset_id"], "amount": -original["amount"], "kind": "REVERSAL",
        "source": {"type": "reversal", "id": original["id"], "description": reason},
        "idempotency_key": f"reversal:{original['idempotency_key']}",
        "occurred_at": occurred_at, "allow_negative": True,
    })


def verify_chain(entries):
    """``(valid, problems)`` for one chain, oldest first: every hash, link and balance."""
    problems, previous = [], None
    for entry in entries:
        name = entry.get("id", "?")
        if hash_entry(entry) != entry.get("hash"):
            problems.append(f"{name}: content does not match its hash")
        expected = previous["hash"] if previous else None
        if entry.get("previous_hash") != expected:
            problems.append(f"{name}: previous_hash does not follow {expected or 'the start of the chain'}")
        if previous and entry["balance_before"] != previous["balance_after"]:
            problems.append(f"{name}: opens at {entry['balance_before']} but the previous entry closed at "
                            f"{previous['balance_after']}")
        if entry["balance_before"] + entry["amount"] != entry["balance_after"]:
            problems.append(f"{name}: amount does not account for its own balance movement")
        previous = entry
    return not problems, problems


INTENT = ("tenant_id", "identity_id", "asset_id", "amount", "kind")


def same_intent(stored, proposed):
    """Whether a stored entry is the one a replay asked for. Balances, links and times
    legitimately differ on a later replay; what moved, for whom and why may not."""
    return (all(stored[key] == proposed[key] for key in INTENT)
            and stored["source"].get("type") == proposed["source"].get("type")
            and stored["source"].get("id") == proposed["source"].get("id"))


def record(store, command):
    """Post against the store's current state and append. A replay of the same key returns
    the stored entry, unless it differs from what was sent, which raises (C-FIN-9)."""
    ref = (command["tenant_id"], command["identity_id"], command["asset_id"])
    proposed = post(store.read_state(*ref), command)
    entry, deduplicated = store.append(proposed)
    if not same_intent(entry, proposed):
        raise ReplayMismatch("REPLAY_MISMATCH",
                             f"key {command['idempotency_key']!r} already holds a different entry "
                             f"({entry['kind']} {entry['amount']} of {entry['asset_id']}); nothing was written")
    return entry, deduplicated
