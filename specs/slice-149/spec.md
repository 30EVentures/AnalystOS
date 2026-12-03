# Slice 149 - Flashy's signed invoice and receipt, ported to Python

Flashy plan item C-FIN-1. Owner's decision 2026-12-03: a Python port checked
against Flashy's Node code, not a Node service beside the Python app.

## Goal

`analystos/settlement/interop.py` signs and verifies the two documents Flashy's
wallet plane exchanges between organisations (`@flashyos/wallet-wdk@0.1.0`,
`src/interop.ts`): an invoice the payee signs, and a receipt the paying plane signs
naming the invoice by hash. Same canonical bytes, invoice hash, key fingerprint and
codes as Flashy's code, with two deliberate tightenings:

- A receipt verifies only under keys the caller already holds; with no pinned key it
  is refused (`NO_PIN`). Flashy's `verifyReceipt` trusts the key inside the receipt
  when none is pinned (its own verdict on our vectors: `ok`).
- Signing an invoice requires an id of the form `engagement:<engagement>:<role>`
  (C-FIN-7: the id is the idempotency key) and a base-unit integer amount.

With an invoice in hand, a receipt for another invoice (`OTHER_INVOICE`) or with
other terms (`TERMS_DIFFER`) is refused.

## Done when

- `fixtures/flashy-wallet/vectors-0.1.0.json`, produced by Flashy's own published
  code with throwaway keys from fixed seeds, records the package and the sha256 of
  the file that made it.
- Python reproduces the canonical bytes (including non-ASCII and U+2028), the
  invoice hash, both key fingerprints, and both signatures byte for byte (Ed25519 is
  deterministic), and reaches Node's verdicts where the two agree by design.
- Tampered amount, wrong key, expired, not yet valid, malformed and unpinned cases
  are refused. Mutation-tested; full suite OK; the freeze moves with a reason.

## Not in this slice

Fetching `@flashyfinancial/wallet-wdk@0.1.0` (the current scope; 890 bytes larger
than the copy used) to confirm byte-identity: that download waits for the owner's
yes. Keys, a testnet address and a real invoice: C-FIN-5 to C-FIN-7.
