# Slice 148 - AnalystOS and 30E Ventures each root their own agents

Flashy plan item C-ID-2. Owner's decision 2026-12-03: separate roots, `org/analystos`
and `org/30e-ventures`, keeping the shared address as the contact.

flashyID's SDK derives the roots a relying party trusts from each charter's
`accountableTo` (`trustedRootsFromCharters`). Both charters name the same address,
so both organisations would get one root, and a chain rooted for the studio would
pass as AnalystOS's (and the same for any further product that reuses the address).

## Goal

- The AnalystOS charter (and its two byte-identical copies) states
  `"x-delegationRoot": "org/analystos"`. `x-` keys are extensions: our checker and
  Flashy's published `@flashyos/aao@0.4.2` (`validateCharterDocument`,
  `runStaticConformance`) treat the charter exactly as before (checked 2026-12-03).
- `analystos/identity/roots.py` derives trusted roots from `x-delegationRoot` only,
  never from `accountableTo`, and checks a delegation chain's root, link continuity
  and leaf holder (`agent:<org>/<role>`), with flashyID's refusal codes.
- The studio's charter gains `"x-delegationRoot": "org/30e-ventures"` in its own
  repository.

## Done when

- A chain rooted at `org/30e-ventures`, or at the shared address, is refused for an
  AnalystOS agent with `untrusted_root`; one rooted at `org/analystos` passes.
- A charter whose root is missing, malformed, another organisation's, or claimed by
  two charters is refused.
- The served charter carries the field, its copies stay identical, and the handshake
  still matches it. Mutation-tested; full suite OK; the freeze moves with a reason.

## Not in this slice

Asking Flashy to read `x-delegationRoot` in `trustedRootsFromCharters` (added to the
drafted message), and building the chains themselves (C-ID-5, after Flashy's F-ID-7).
