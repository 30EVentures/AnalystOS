"""Signed invoices and receipts, as Flashy's wallet plane exchanges them (Slice 149).

Flashy plan C-FIN-1 (owner's decision 2026-12-03: a Python port, no Node service).
A port of the interop documents in Flashy's published ``@flashyos/wallet-wdk@0.1.0``
(``src/interop.ts``): the payee signs an invoice, the paying side's plane signs a
receipt that names the invoice by hash. Both are Ed25519 over a canonical form: the
listed fields only, keys sorted at every depth, compact JSON, UTF-8 (JavaScript's
``JSON.stringify``, so non-ASCII stays as is and an absent field is dropped).

Checked against vectors produced by Flashy's own code
(``fixtures/flashy-wallet/vectors-0.1.0.json``): the canonical bytes, the invoice
hash, the key fingerprints and, because Ed25519 signing is deterministic, the
signatures themselves are byte-identical.

One deliberate difference: Flashy's ``verifyReceipt`` checks a receipt against the
key the receipt itself carries unless the caller pins one. Here a receipt verifies
only against keys the caller already holds; with none, it is refused (``NO_PIN``).

Amounts are base-unit integer strings (no floats anywhere). Nothing here moves money.
"""

import base64
import hashlib
import json
import re
from datetime import datetime, timezone

INVOICE_SIGNED_FIELDS = ("version", "id", "payee", "chain", "asset", "amount", "destination", "memo",
                         "issuedAt", "expiresAt")
RECEIPT_SIGNED_FIELDS = ("version", "invoiceId", "invoiceHash", "payer", "payee", "chain", "asset", "amount",
                         "destination", "txHash", "outcome", "authorizationId", "settledAt")
AMOUNT = re.compile(r"^(0|[1-9][0-9]*)$")
CHAIN = re.compile(r"^(evm|tron|ton|solana|btc):[A-Za-z0-9_-]+$")
SKEW_SECONDS = 30
# The invoice id names the engagement, so a retry can never pay twice (C-FIN-7).
INVOICE_ID = re.compile(r"^engagement:[a-z0-9][a-z0-9-]{0,62}:[a-z0-9][a-z0-9-]{0,62}$")


def _b64u(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def canonical(fields, document):
    """The bytes that are signed: JavaScript's ``JSON.stringify`` of the picked fields
    with keys sorted at every depth. A field the document lacks is left out, as
    ``JSON.stringify`` drops an undefined value; a field present as ``None`` is kept as
    ``null``, as ``JSON.stringify`` keeps a null one."""
    picked = {key: document[key] for key in fields if key in document}
    return json.dumps(picked, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def canonical_invoice(invoice):
    return canonical(INVOICE_SIGNED_FIELDS, invoice)


def canonical_receipt(receipt):
    return canonical(RECEIPT_SIGNED_FIELDS, receipt)


def invoice_hash(invoice):
    return hashlib.sha256(canonical_invoice(invoice)).hexdigest()


def _public(pem):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    key = load_pem_public_key(pem.encode("ascii"))
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("not an Ed25519 public key")
    return key


def key_fingerprint(public_pem):
    """sha256 of the key's SPKI DER, Flashy's ``keyFingerprint``."""
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    return hashlib.sha256(_public(public_pem).public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)).hexdigest()


def _sign(data, private_pem):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    key = load_pem_private_key(private_pem.encode("ascii"), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("not an Ed25519 private key")
    return _b64u(key.sign(data))


def _verify(data, public_pem, sig):
    from cryptography.exceptions import InvalidSignature

    try:
        _public(public_pem).verify(_b64u_decode(sig), data)
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def _when(text):
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return moment if moment.tzinfo else None


def sign_invoice(payload, private_pem):
    """The invoice with ``sig``. Refuses an id that does not name an engagement and
    a role, and an amount that is not a base-unit integer string."""
    if not isinstance(payload.get("id"), str) or not INVOICE_ID.match(payload["id"]):
        raise ValueError("invoice id must be engagement:<engagement id>:<role id>")
    if not isinstance(payload.get("amount"), str) or not AMOUNT.match(payload["amount"]):
        raise ValueError("amount must be a base-unit integer string")
    return {**payload, "sig": _sign(canonical_invoice(payload), private_pem)}


def _invoice_shape(i):
    payee = i.get("payee") if isinstance(i, dict) else None
    return (isinstance(i, dict) and i.get("version") == 1 and type(i.get("version")) is int
            and isinstance(i.get("id"), str) and i["id"]
            and isinstance(payee, dict) and isinstance(payee.get("name"), str) and isinstance(payee.get("publicKey"), str)
            and isinstance(i.get("chain"), str) and CHAIN.match(i["chain"])
            and isinstance(i.get("asset"), str) and i["asset"]
            and isinstance(i.get("amount"), str) and AMOUNT.match(i["amount"])
            and isinstance(i.get("destination"), str) and i["destination"]
            and isinstance(i.get("memo"), str)
            and _when(i.get("issuedAt")) is not None and _when(i.get("expiresAt")) is not None
            and isinstance(i.get("sig"), str) and i["sig"])


def verify_invoice(invoice, now=None, pinned_payee_keys=None):
    """``{"ok": True}`` or ``{"ok": False, "code": ...}``, Flashy's codes plus
    ``WRONG_KEY`` when the payer pinned the payee's key and the invoice carries another."""
    if not _invoice_shape(invoice):
        return {"ok": False, "code": "MALFORMED"}
    key = invoice["payee"]["publicKey"]
    if pinned_payee_keys is not None and not any(_same_pem(key, k) for k in pinned_payee_keys):
        return {"ok": False, "code": "WRONG_KEY"}
    if not _verify(canonical_invoice(invoice), key, invoice["sig"]):
        return {"ok": False, "code": "BAD_SIGNATURE"}
    now = now or datetime.now(timezone.utc)
    if (now.timestamp() + SKEW_SECONDS) < _when(invoice["issuedAt"]).timestamp():
        return {"ok": False, "code": "NOT_YET_VALID"}
    if now > _when(invoice["expiresAt"]):
        return {"ok": False, "code": "EXPIRED"}
    return {"ok": True}


def _same_pem(a, b):
    return re.sub(r"\s+", "", a) == re.sub(r"\s+", "", b)


def _receipt_shape(r):
    payer = r.get("payer") if isinstance(r, dict) else None
    payee = r.get("payee") if isinstance(r, dict) else None
    return (isinstance(r, dict) and r.get("version") == 1 and type(r.get("version")) is int
            and isinstance(r.get("invoiceId"), str)
            and isinstance(r.get("invoiceHash"), str) and re.fullmatch(r"[0-9a-f]{64}", r["invoiceHash"])
            and isinstance(payer, dict) and all(isinstance(payer.get(k), str) for k in ("org", "agentName", "publicKey"))
            and isinstance(payee, dict) and all(isinstance(payee.get(k), str) for k in ("name", "publicKey"))
            and all(isinstance(r.get(k), str) for k in ("chain", "asset", "destination", "txHash", "authorizationId"))
            and isinstance(r.get("amount"), str) and AMOUNT.match(r["amount"])
            and r.get("outcome") in ("CONFIRMED", "REVERTED")
            and _when(r.get("settledAt")) is not None and isinstance(r.get("sig"), str))


def verify_receipt(receipt, trusted_keys, invoice=None):
    """Verify a receipt under keys the caller already holds, never the key it carries.
    With an invoice, the receipt must name that invoice's hash and terms."""
    if not _receipt_shape(receipt):
        return {"ok": False, "code": "MALFORMED"}
    if not trusted_keys:
        return {"ok": False, "code": "NO_PIN"}
    signer = next((k for k in trusted_keys if _same_pem(k, receipt["payer"]["publicKey"])), None)
    if signer is None:
        return {"ok": False, "code": "WRONG_KEY"}
    if not _verify(canonical_receipt(receipt), signer, receipt["sig"]):
        return {"ok": False, "code": "BAD_SIGNATURE"}
    if invoice is not None:
        if invoice_hash(invoice) != receipt["invoiceHash"] or invoice.get("id") != receipt["invoiceId"]:
            return {"ok": False, "code": "OTHER_INVOICE"}
        for field in ("chain", "asset", "amount", "destination"):
            if invoice.get(field) != receipt.get(field):
                return {"ok": False, "code": "TERMS_DIFFER"}
    return {"ok": True}
