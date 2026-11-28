"""Verify what flashyID signs, from its discovery document and keys alone (Slice 137, plan item C-ID-8).

flashyID (https://id.flashyid.com) is Flashy's identity issuer. It signs ID tokens and a
revocation feed as compact JWS with Ed25519 (``EdDSA``). This module checks them against the
issuer's published JWKS and fails closed: every refusal raises ``Refused`` with a reason, and
nothing is accepted by default.

    python3 -m analystos.identity.flashyid canary     # nightly: fetch, verify, compare with the pin

What a pass means: the document was signed by the key flashyID publishes, and (for the canary)
that key is the one pinned in ``ops/flashyid-pin.json``. It does not mean the key really belongs
to Flashy: the pin is trust on first use (28 Nov 2026), until a second channel exists.
"""

import base64
import binascii
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ROOT = Path(__file__).resolve().parents[2]
PIN_PATH = ROOT / "ops" / "flashyid-pin.json"
REVOCATION_PATH = "/.well-known/revocations.json"
MAX_BYTES = 1_000_000
MAX_TOKEN_CHARS = 64_000
LEEWAY_SECONDS = 60
MAX_LEEWAY_SECONDS = 300
FEED_MAX_AGE_SECONDS = 3600  # flashyID re-signs the feed on every request (cache 30 s); an hour-old copy is a replay


class Refused(ValueError):
    """The document was not accepted; the message says why."""


def _b64(part, what):
    if not isinstance(part, str) or not part or any(c not in
                                                     "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
                                                     for c in part):
        raise Refused(f"{what} is not base64url")
    try:
        raw = base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
    except (binascii.Error, ValueError):
        raise Refused(f"{what} is not base64url") from None
    # One spelling per value: spare bits in the last character would let several texts carry the same bytes.
    if base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=") != part:
        raise Refused(f"{what} is not canonical base64url")
    return raw


def _json_object(raw, what):
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):  # JSONDecodeError, huge integers, deep nesting
        raise Refused(f"{what} is not JSON") from None
    if not isinstance(value, dict):
        raise Refused(f"{what} is not a JSON object")
    return value


def _whole(value):
    return isinstance(value, int) and not isinstance(value, bool)


def thumbprint(jwk):
    """RFC 7638 thumbprint of an OKP key: sha256 over {crv, kty, x}, base64url without padding."""
    canonical = json.dumps({"crv": jwk["crv"], "kty": jwk["kty"], "x": jwk["x"]}, separators=(",", ":"), sort_keys=True)
    return base64.urlsafe_b64encode(hashlib.sha256(canonical.encode("utf-8")).digest()).decode("ascii").rstrip("=")


def key_for(jwks, kid):
    """The Ed25519 signing key with this ``kid``; refused if absent, duplicated or of another kind."""
    keys = jwks.get("keys") if isinstance(jwks, dict) else None
    if not isinstance(keys, list):
        raise Refused("the key set has no keys list")
    matches = [k for k in keys if isinstance(k, dict) and k.get("kid") == kid]
    if not matches:
        raise Refused(f"no published key has kid {kid!r}")
    if len(matches) > 1:
        raise Refused(f"more than one published key has kid {kid!r}")
    jwk = matches[0]
    if jwk.get("kty") != "OKP" or jwk.get("crv") != "Ed25519":
        raise Refused(f"key {kid!r} is not an Ed25519 key")
    if jwk.get("use", "sig") != "sig" or jwk.get("alg", "EdDSA") != "EdDSA":
        raise Refused(f"key {kid!r} is not published for EdDSA signatures")
    if "d" in jwk:
        raise Refused(f"key {kid!r} is published with its private part")
    x = _b64(jwk.get("x"), f"key {kid!r}")
    if len(x) != 32:
        raise Refused(f"key {kid!r} is not 32 bytes")
    return jwk


def verify_jws(token, jwks):
    """``(header, payload)`` of a compact JWS signed with EdDSA by a key in ``jwks``, or ``Refused``."""
    if not isinstance(token, str):
        raise Refused("the token is not text")
    if len(token) > MAX_TOKEN_CHARS:
        raise Refused(f"the token is longer than {MAX_TOKEN_CHARS} characters")
    parts = token.strip().split(".")
    if len(parts) != 3:
        raise Refused("the token is not a compact JWS (three dot-separated parts)")
    header = _json_object(_b64(parts[0], "the header"), "the header")
    if header.get("alg") != "EdDSA":
        raise Refused(f"algorithm {header.get('alg')!r} is not accepted; only EdDSA is")
    if "crit" in header:
        raise Refused("a critical header extension is not understood")
    kid = header.get("kid")
    if not isinstance(kid, str) or not kid:
        raise Refused("the header names no key id")
    jwk = key_for(jwks, kid)
    signature = _b64(parts[2], "the signature")
    payload_raw = _b64(parts[1], "the payload")
    try:
        Ed25519PublicKey.from_public_bytes(_b64(jwk["x"], "the key")).verify(
            signature, f"{parts[0]}.{parts[1]}".encode("ascii"))
    except InvalidSignature:
        raise Refused("the signature does not verify") from None
    return header, _json_object(payload_raw, "the payload")


def _leeway(leeway):
    if not _whole(leeway) or not 0 <= leeway <= MAX_LEEWAY_SECONDS:
        raise ValueError(f"leeway must be 0 to {MAX_LEEWAY_SECONDS} seconds")
    return leeway


def verify_id_token(token, jwks, *, issuer, audience, nonce=None, max_age=None, now=None, leeway=LEEWAY_SECONDS):
    """The claims of a flashyID ID token for ``audience``, or ``Refused`` (OIDC Core 3.1.3.7).

    ``nonce``: the value this caller sent in its authorization request, required back exactly.
    ``max_age``: when the caller asked for one, ``auth_time`` must be no older."""
    header, claims = verify_jws(token, jwks)
    leeway = _leeway(leeway)
    now = time.time() if now is None else now
    if header.get("typ", "JWT") != "JWT":
        raise Refused(f"a token of type {header.get('typ')!r} is not an ID token")
    if "events" in claims:
        raise Refused("a token carrying events is a logout or event token, not an ID token")
    if claims.get("iss") != issuer:
        raise Refused(f"issuer {claims.get('iss')!r} is not {issuer!r}")
    aud = claims.get("aud")
    audiences = [aud] if isinstance(aud, str) else aud if isinstance(aud, list) else None
    if not audiences or not all(isinstance(a, str) for a in audiences):
        raise Refused("the token names no audience")
    if audience not in audiences:
        raise Refused(f"the token is not for audience {audience!r}")
    if len(audiences) > 1:
        raise Refused("the token names audiences besides this one, which this verifier does not trust")
    if "azp" in claims and claims["azp"] != audience:
        raise Refused(f"the token was issued to {claims['azp']!r} (azp), not to {audience!r}")
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise Refused("the token names no subject")
    for name in ("exp", "iat"):
        if not _whole(claims.get(name)):
            raise Refused(f"the token has no whole-number {name}")
    if claims["exp"] <= now - leeway:
        raise Refused("the token has expired")
    if claims["iat"] > now + leeway:
        raise Refused("the token was issued in the future")
    if "nbf" in claims and (not _whole(claims["nbf"]) or claims["nbf"] > now + leeway):
        raise Refused("the token is not valid yet")
    if nonce is not None and claims.get("nonce") != nonce:
        raise Refused("the token's nonce is missing or is not the one this caller sent")
    if max_age is not None:
        if not _whole(claims.get("auth_time")):
            raise Refused("max_age was asked for but the token has no whole-number auth_time")
        if now - claims["auth_time"] > max_age + leeway:
            raise Refused("the sign-in behind the token is older than max_age")
    return claims


def verify_revocation_feed(token, jwks, *, issuer, max_age=FEED_MAX_AGE_SECONDS, now=None, leeway=LEEWAY_SECONDS):
    """The payload of flashyID's signed ``revocation/1`` feed, or ``Refused``.

    ``max_age`` (seconds, or None for none) refuses an old copy, which could hide later revocations.
    Entries are counted, not interpreted: what an entry holds is not published yet. [INFERENCE] ``head``
    is read as a count, so a feed listing more entries than ``head`` is refused; if flashyID's ``head``
    turns out to be something else, this check refuses its real feed and the canary fails loudly."""
    _, feed = verify_jws(token, jwks)
    leeway = _leeway(leeway)
    now = time.time() if now is None else now
    if feed.get("typ") != "revocation/1" or feed.get("v") != "revocation/1":
        raise Refused("the feed is not revocation/1")
    if feed.get("iss") != issuer:
        raise Refused(f"feed issuer {feed.get('iss')!r} is not {issuer!r}")
    if not _whole(feed.get("head")) or feed["head"] < 0:
        raise Refused("the feed's head is not a whole number of at least 0")
    if not isinstance(feed.get("entries"), list):
        raise Refused("the feed's entries are not a list")
    if len(feed["entries"]) > feed["head"]:
        raise Refused("the feed lists more entries than its head counts")
    if not _whole(feed.get("iat")) or feed["iat"] > now + leeway:
        raise Refused("the feed has no issue time, or one in the future")
    if max_age is not None and now - feed["iat"] > max_age:
        raise Refused(f"the feed was issued {int(now - feed['iat'])} s ago, more than {max_age} s: an old copy")
    return feed


# -- fetching, the pin and the canary ------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Refused(f"{req.full_url} redirects to {newurl}; redirects are refused")


def fetch(url, opener=None):
    """The body of ``url``: https only, no redirect, at most 1 MB; ``Refused`` otherwise."""
    if not url.startswith("https://"):
        raise Refused(f"{url} is not https")
    opener = opener or urllib.request.build_opener(_NoRedirect)
    request = urllib.request.Request(url, headers={"User-Agent": "analystos-flashyid-check/1"})
    try:
        with opener.open(request, timeout=20) as response:
            body = response.read(MAX_BYTES + 1)
    except Refused:
        raise
    except urllib.error.HTTPError as exc:
        raise Refused(f"{url} answered {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", None) or exc
        raise Refused(f"{url} could not be reached ({exc.__class__.__name__}: {reason})") from None
    if len(body) > MAX_BYTES:
        raise Refused(f"{url} answered more than {MAX_BYTES} bytes")
    return body


def load_pin(path=PIN_PATH):
    try:
        pin = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused(f"the pin {path} cannot be read ({exc.__class__.__name__})") from None
    if not isinstance(pin, dict):
        raise Refused("the pin is not a JSON object")
    for name in ("issuer", "jwks_uri", "kid", "thumbprint"):
        if not isinstance(pin.get(name), str) or not pin[name]:
            raise Refused(f"the pin has no {name}")
    keys = pin.get("keys")
    if (not isinstance(keys, list) or not keys
            or not all(isinstance(k, dict) and set(k) == {"kid", "thumbprint"} for k in keys)):
        raise Refused("the pin has no list of keys, each a kid and a thumbprint")
    if {"kid": pin["kid"], "thumbprint": pin["thumbprint"]} not in keys:
        raise Refused("the pinned signing key is not in the pinned key set")
    return pin


def key_set(jwks):
    """Every published key as (kid, thumbprint); refused if any key is not a usable Ed25519 key."""
    keys = jwks.get("keys") if isinstance(jwks, dict) else None
    if not isinstance(keys, list) or not keys:
        raise Refused("the key set has no keys")
    out = set()
    for jwk in keys:
        kid = jwk.get("kid") if isinstance(jwk, dict) else None
        if not isinstance(kid, str) or not kid:
            raise Refused("a published key has no kid")
        out.add((kid, thumbprint(key_for(jwks, kid))))
    return out


def canary(pin, get=fetch, now=None):
    """Fetch discovery, keys and feed; verify the feed; compare the signing key with the pin.

    Returns a short report on success; raises ``Refused`` naming what changed otherwise."""
    issuer = pin["issuer"]
    discovery = _json_object(get(issuer + "/.well-known/openid-configuration"), "the discovery document")
    if discovery.get("issuer") != issuer:
        raise Refused(f"discovery names issuer {discovery.get('issuer')!r}, the pin says {issuer!r}")
    if discovery.get("jwks_uri") != pin["jwks_uri"]:
        raise Refused(f"discovery moved the keys to {discovery.get('jwks_uri')!r} (pinned {pin['jwks_uri']!r})")
    if discovery.get("id_token_signing_alg_values_supported") != ["EdDSA"]:
        raise Refused("discovery no longer signs ID tokens with EdDSA only: "
                      f"{discovery.get('id_token_signing_alg_values_supported')!r}")
    jwks = _json_object(get(pin["jwks_uri"]), "the key set")
    published = key_set(jwks)
    pinned = {(k["kid"], k["thumbprint"]) for k in pin["keys"]}
    if published != pinned:
        added = sorted(k for k, _ in published - pinned)
        gone = sorted(k for k, _ in pinned - published)
        raise Refused(f"flashyID's key set changed (added or changed: {added or 'none'}; removed or changed: "
                      f"{gone or 'none'}): every published key can sign ID tokens, so check with Flashy through a "
                      "second channel before re-pinning")
    feed_token = get(issuer + REVOCATION_PATH).decode("ascii", errors="replace")
    header, _ = verify_jws(feed_token, jwks)  # signature first, so a key change is reported precisely below
    if header["kid"] != pin["kid"]:
        raise Refused(f"the feed is now signed by kid {header['kid']!r}, not the pinned {pin['kid']!r}: "
                      "the signing key changed; check with Flashy through a second channel before re-pinning")
    found = thumbprint(key_for(jwks, header["kid"]))
    if found != pin["thumbprint"]:
        raise Refused(f"kid {pin['kid']!r} now has thumbprint {found}, not the pinned {pin['thumbprint']}: "
                      "the key changed under the same id")
    feed = verify_revocation_feed(feed_token, jwks, issuer=issuer, now=now)
    return (f"ok: flashyID feed verified under the pinned key {pin['kid']} ({pin['thumbprint']}); "
            f"{len(published)} key(s) published, all pinned; head {feed['head']}, {len(feed['entries'])} entries, "
            f"issued at {feed['iat']}")


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args != ["canary"]:
        print("usage: python3 -m analystos.identity.flashyid canary", file=sys.stderr)
        return 2
    try:
        print(canary(load_pin()))
    except Refused as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
