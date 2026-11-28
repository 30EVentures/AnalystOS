# Slice 137 - verify flashyID from Python, and a nightly canary on its keys

Item C-ID-8 of the AnalystOS x Flashy two-sided plan (25 Nov 2026). The owner
asked on 28 Nov to start the 30E-side items that need nobody else; this one and
C-FIN-4 and C-ID-9 are this session's share (the Flashy Phase 0 session took
the mesh, record and studio items).

## Goal

flashyID is Flashy's identity issuer. Every later identity step (an enrolled
person, a flashyID client, agents rooted at a verified person) ends with
AnalystOS checking something flashyID signed. Today AnalystOS cannot: it has no
code that reads flashyID's discovery document or keys, and nothing would notice
if flashyID changed its signing key.

1. **A verifier from discovery and keys alone.** `analystos/identity/flashyid.py`
   checks a compact JWS against flashyID's published JWKS: EdDSA only, the key
   chosen by `kid`, an Ed25519 key only, no `crit` header, the signature checked
   with `cryptography`. On top of it:
   - an **ID token** check: issuer, audience (and `azp` when there are several
     audiences), expiry, not-before, issued-at, with a small leeway;
   - a **revocation feed** check for `revocation/1`, which flashyID serves signed
     at `/.well-known/revocations.json`: issuer, type, a whole-number `head`, a
     list of entries no longer than `head`.
   Every failure is a refusal with a reason; nothing passes by default.
2. **A pin and a canary.** `ops/flashyid-pin.json` records the issuer, the JWKS
   address, and the key id and RFC 7638 thumbprint of the key that signed the
   feed on 28 Nov. `python3 -m analystos.identity.flashyid canary` fetches the
   discovery document, the keys and the feed, verifies the feed and compares the
   key with the pin. It exits non-zero, naming what changed, on a new key, a
   missing key, a bad signature, a redirect or an unreachable issuer.
   `.github/workflows/flashyid-canary.yml` runs it nightly and on demand. It only
   reads: no secrets, no writes, no commits.

## Done when

- [ ] Tokens are refused with a named reason for: `alg` none, HS256, RS256, an
  unknown `kid`, a key that is not Ed25519, a `crit` header, a tampered payload or
  signature, malformed base64 or JSON, a wrong issuer, a wrong audience, an
  expired token, a token not yet valid, several audiences without a matching
  `azp`.
- [ ] A valid ID token signed by a test key verifies, and its claims come back.
- [ ] The real feed and keys captured on 28 Nov (`fixtures/flashyid/`) verify
  offline, as a test vector; one changed byte fails.
- [ ] The canary passes against the captured documents, and fails with a named
  reason when the key, the kid, the issuer or the signature differs, when a fetch
  redirects, or when the issuer is unreachable.
- [ ] The workflow runs the canary with read-only permissions.
- [ ] `python3 -m unittest discover -s tests` OK; refresh, samples, studio chrome,
  site machine and the Flashy fence checks clean.

## Not in this slice

Delegation-chain checks (the plan says to ask Flashy for shared test vectors
first); a flashyID client or sign-in (blocked on Flashy's F-ID-1 to F-ID-3);
acting on revocation entries (the feed is empty, and what an entry holds is not
yet published, so entries are counted, not interpreted).
