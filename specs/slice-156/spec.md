# Slice 156 - AnalystOS witnesses Flashy's log head

Flashy plan item F-REC-10; our room request 6 (3 Dec 2026). Flashy Network's
transparency log publishes a head (`size`, `root`) that anyone can rebuild from its
leaf stream, but nobody outside Flashy attests to it. Its own API says so:
`"witness": {"witnessed": 0, ...}` and "not tamper-evident until an external witness
cosigns it". The owner approved on 2026-12-17 publishing a dedicated witness key so
AnalystOS can be that first outside witness.

## Goal

A witness that checks before it signs, and a cosignature nobody has to take on trust.

1. **A dedicated key.** A new Ed25519 key, used for nothing but cosigning log heads.
   The private seed lives only in the macOS Keychain (service
   `analystos-witness-key`, account `analystos`); it is never in the repo, a file, the
   environment, a command line or any output. The public half is published in its
   own document, `site/.well-known/analystos-witness-key.json`
   (`analystos-witness-key/1`): key id (same rule as the seal key: the first 16 hex
   of sha256 of the raw key), `purpose: "log-witness"`, the cosigner name
   `analystos.dev/witness`, and its C2SP vkey (signature type `0x04`, which marks a
   cosignature key). The seal-key file is unchanged, so the seal verifier can never
   accept the witness key, and the witness verifier reads only the witness file, so
   the seal key can never verify a cosignature.
2. **The JWKS carries it.** `tools/build_jwks.py` derives `jwks.json` from both key
   documents (active keys only, standard Ed25519 JWK members, `kid` = `key_id`); a
   `kid` in both files is refused. Regenerated, never hand-edited.
3. **The tool that signs with it,** `tools/flashy_witness.py`:
   - reads the head from Flashy's notary API and the leaf stream it names;
   - rebuilds the RFC 6962 root over the first `size` leaves (leaf rule as in Slice
     147) and refuses to sign unless it equals the published root;
   - refuses to sign a head that does not extend the last head it cosigned (smaller
     size, a prefix that no longer rebuilds to the old root, or an earlier time: a
     fork is evidence, reported, never signed). That record is kept outside the repo,
     beside the key, and its absence is refused unless `--first`;
   - refuses to sign unless the Keychain seed's public key is the active published key;
   - writes a C2SP `cosignature/v1` (Ed25519) over the checkpoint
     `origin / size / base64(root)` into `site/witness/flashy-log/cosignature.json`,
     checking it with its own verifier first.
   The origin line is `flashynetwork.com/.well-known/notary-log.json`: the log URL the
   API itself names, without the scheme. Flashy has not named an origin; if it does,
   this changes with it.
4. **A verifier that trusts only the served key.** `verify` checks a cosignature
   against the witness key document fetched from the one pinned URL,
   `https://analystos.dev/.well-known/analystos-witness-key.json` (or a key file the
   relying party chose, offline). It never reads a key, vkey, JWK or key URL from the
   cosignature, and never fetches a URL the cosignature names.

## Done when

- [ ] A witness key exists in the Keychain; its public half is the only active key
      in `analystos-witness-key.json` and appears in `jwks.json`; the seal key is
      still in both, unchanged.
- [ ] Run against the live log, the tool rebuilds the root from the leaf stream,
      matches the published head, and produces a cosignature that the verifier
      accepts against the key file (run once by hand, output kept out of the repo).
- [ ] Tests, offline:
  - the C2SP key-id and vkey rules reproduce the spec's published vkey
    (`example.com/foo+530d903a+...`), and that key verifies the spec's example note;
  - a cosignature that carries its own key (vkey, JWK, `public_key`, key URL), signed
    by that key, is refused; the verifier fetches only the pinned URL;
  - the seal key cannot verify a cosignature; the witness key file is not a seal
    key file;
  - a head whose root does not rebuild from the leaves, a short leaf stream, a
    malformed leaf, a log URL that changed, a smaller head, and a fork are each
    refused and nothing is signed;
  - a Keychain seed that is not the published key is refused;
  - an edited size, root, time, cosigner name or signature fails verification;
  - the JWKS holds both keys, refuses a duplicate kid, and matches the builder;
  - the seed never appears in any output or written file.
- [ ] The Flashy fence moves with a stated reason (new tool, changed JWKS builder,
      new `.well-known` document, the cosignature's served path).
- [ ] `docs/decisions.md` records why; `ROADMAP.md`'s "Witness Flashy's log head"
      item says what is done and what waits on Flashy.
- [ ] `python3 -m unittest discover -s tests` OK; no secret anywhere in the diff.

## Not in this slice

- Serving a cosignature. Committing `site/witness/flashy-log/cosignature.json` and
  deploying it is the owner's call, as is telling Flashy the key and URL exist.
- Signing on a schedule. The seed is on the owner's Mac, not in CI; a scheduled
  witness needs a decision about where the key may live.
- ES256. Flashy's witness slot takes ES256 only today; we asked (room item 6) for an
  Ed25519 cosignature checked against a key served at the witness's own domain. This
  slice builds our side of that request; it does not change Flashy's.
