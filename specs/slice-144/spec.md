# Slice 144 - a seal names the agent that made it and the person who answers for it

Flashy plan item C-ID-9. A sealed report says which model, caller and code made it
(Slice 83), but not which of AnalystOS's agents acted or who is accountable. In a
network where an agent can be the caller, a stranger holding a seal should be able to
read both from the signed bytes, and later check the agent's authority on the mesh.

## Goal

Two more optional fields in the signed seal payload, the same additive pattern as
Slice 83 (no version bump):

- `acting_agent`: `agent:analystos/evidence`, the charter role whose capabilities include
  `seal`. Shape `agent:<org>/<role>`, the holder form flashyID and the platform use.
- `accountable`: `person/30e-founder`, the person the record and the studio directory
  name as accountable. Shape `person/<slug>` or `org/<slug>`.

Both are derived, not hand-typed: a test fails if the charter's `seal` capability moves to
another role, or if the accountable id stops matching the record's author.

## Done when

- Every new seal carries both fields, inside the signature: changing either after
  signing fails the signature check.
- The verifier accepts a seal without them (made before this slice), with them null,
  or with them in shape, and refuses a malformed value as a structure failure.
- The conformance corpus gains a valid case with both fields and refusal cases for
  each malformed shape; `docs/seal.md`, its served copy and the OpenAPI description
  say what the fields mean and what they do not prove.
- Mutation-tested: dropping the shape check makes a test fail.
- The full suite reports OK; the Flashy freeze moves with a stated reason.

## Not in this slice

The other half of C-ID-9's done-when, "the authority read shows a bound chain with the
seal scope", needs one mesh agent per role (C-ID-4, C-ID-5), which waits on Flashy's
F-ID-7. Until then the field names the role; it does not prove the mesh agrees.
