"""Usage per engagement, on the ledger (Slice 154, plan items C-FIN-2 and C-FIN-9).

After every run that reached the model, delivered or not, each meter becomes one
``SPEND`` entry: the engagement used it. The identity is the engagement id (32 hex
characters, opaque, never a person), the tenant is ``analystos``, and the key is
``usage:<engagement id>:<asset>``, so recording the same engagement twice writes
nothing new. Usage is a debit: an engagement's balance is minus what it used.

No money is involved. No price exists; these are calls and tokens.
"""

from datetime import datetime, timezone

from analystos.ledger import core

TENANT = "analystos"
OUTCOMES = ("recorded", "nothing_used", "not_recorded", "no_store")
ASSETS = (("model-call", "model_calls"), ("input-token", "input_tokens"), ("output-token", "output_tokens"))


def _key(engagement_id, asset):
    return f"usage:{engagement_id}:{asset}"


def commands(engagement_id, usage, at):
    """The entries a receipt's ``usage`` implies. A meter the model did not report
    (``None``) is left out, never guessed; a count of zero moves nothing."""
    out = []
    for asset, field in ASSETS:
        count = usage.get(field)
        if count is None or count == 0:
            continue
        out.append({"tenant_id": TENANT, "identity_id": engagement_id, "asset_id": asset, "amount": -core.minor(count),
                    "kind": "SPEND", "source": {"type": "engagement", "id": engagement_id},
                    "idempotency_key": _key(engagement_id, asset), "occurred_at": at, "allow_negative": True})
    return out


def record_usage(store, engagement_id, usage, at=None):
    """For the receipt: ``"recorded"``, ``"nothing_used"`` (no meter had a count, so
    nothing was written: never reported as recorded), ``"not_recorded"`` or
    ``"no_store"``. A failing store never takes a delivery away; it is reported, not hidden."""
    if store is None:
        return "no_store"
    at = at or datetime.now(timezone.utc)
    try:
        todo = commands(engagement_id, usage, at)
        if not todo:
            return "nothing_used"
        for command in todo:
            core.record(store, command)
    except Exception:  # noqa: BLE001 - any failure is reported on the receipt, never raised into the request
        return "not_recorded"
    return "recorded"


def refund(store, engagement_id, reason, at=None):
    """Reverse every usage entry of one engagement. Returns the reversals written now;
    a second refund writes none (each reversal's key is derived from the original's)."""
    at = at or datetime.now(timezone.utc)
    written = []
    for asset, _ in ASSETS:
        original = store.by_key(TENANT, _key(engagement_id, asset))
        if original is None:
            continue
        proposed = core.reverse(store.read_state(TENANT, engagement_id, asset), original, reason, at)
        entry, deduplicated = store.append(proposed)
        if not core.same_intent(entry, proposed):
            raise core.ReplayMismatch("REPLAY_MISMATCH", f"{proposed['idempotency_key']!r} holds a different entry")
        if not deduplicated:
            written.append(entry)
    return written


def balances(store, engagement_id):
    """``{asset: balance}`` for one engagement (minus what it used, net of refunds)."""
    return {asset: store.read_state(TENANT, engagement_id, asset)["balance"] for asset, _ in ASSETS}
