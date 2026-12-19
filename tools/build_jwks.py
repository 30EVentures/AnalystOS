#!/usr/bin/env python3
"""Serve AnalystOS's public signing keys as a JWKS (Slice 132, Flashy plan C-ID-6).

    python3 tools/build_jwks.py           # write site/.well-known/jwks.json
    python3 tools/build_jwks.py --check   # exit 1 if it is stale

Derived from the per-purpose key documents in site/.well-known/, never typed by hand,
so the files cannot disagree: each key's `kid` is its document's `key_id`, and `x` is
its `public_key`. The shape is a standard OKP JWK ({kty, crv, x, kid, use, alg}), which
Flashy's key reader and any JOSE library accept. A key's purpose is stated by the
document it comes from, not here: a verifier that cares which key signs what reads
that document (seals: analystos-seal-key.json; log cosignatures:
analystos-witness-key.json, Slice 156). A kid in two documents is refused.

Flashy's plan asks for one key per purpose (seals, agent assertions, organisation
signatures, invoices, witnessing) so that a compromised key for one cannot be used
for another. Each key is added here when the slice that signs with it exists;
publishing a key nothing signs with would claim a capability AnalystOS does not have.
"""

import base64
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SEAL_KEY_PATH = ROOT / "site" / ".well-known" / "analystos-seal-key.json"
WITNESS_KEY_PATH = ROOT / "site" / ".well-known" / "analystos-witness-key.json"  # Slice 156
KEY_DOCUMENTS = (SEAL_KEY_PATH, WITNESS_KEY_PATH)
JWKS_PATH = ROOT / "site" / ".well-known" / "jwks.json"


def jwk_for(key: dict) -> dict:
    if key.get("algorithm") != "ed25519":
        raise ValueError(f"key {key.get('key_id')}: only ed25519 is published")
    x = key["public_key"]
    if len(base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))) != 32:
        raise ValueError(f"key {key['key_id']}: an Ed25519 public key is 32 bytes")
    return {"kty": "OKP", "crv": "Ed25519", "x": x, "kid": key["key_id"], "use": "sig", "alg": "EdDSA"}


def validator(doc):
    """The checker for a key document's own format; an unknown format is refused."""
    from analystos.l4.seal_verify import KEY_FILE_FORMAT, validate_key_file as seal_problems
    from tools.flashy_witness import KEY_FORMAT, validate_key_file as witness_problems

    checkers = {KEY_FILE_FORMAT: seal_problems, KEY_FORMAT: witness_problems}
    fmt = doc.get("format") if isinstance(doc, dict) else None
    if fmt not in checkers:
        raise ValueError(f"no key document format {fmt!r}")
    return checkers[fmt]


def build(documents=KEY_DOCUMENTS) -> str:
    keys, every_id = [], []
    for path in documents:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))  # a missing document fails loudly
        problems = validator(doc)(doc)
        if problems:
            raise ValueError(f"{Path(path).name} does not check: " + "; ".join(problems))
        every_id += [k["key_id"] for k in doc["keys"]]
        keys += [jwk_for(k) for k in doc["keys"] if k.get("status") == "active"]
    if len(every_id) != len(set(every_id)):
        raise ValueError("a kid appears in more than one key document")
    return json.dumps({"keys": keys}, indent=2) + "\n"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    text = build()
    current = JWKS_PATH.read_text(encoding="utf-8") if JWKS_PATH.exists() else None
    if "--check" in argv:
        if current != text:
            print("site/.well-known/jwks.json is stale")
            return 1
        print("jwks.json matches the key documents")
        return 0
    if current == text:
        print("jwks.json: nothing to do")
        return 0
    JWKS_PATH.write_text(text, encoding="utf-8")
    print("wrote site/.well-known/jwks.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
