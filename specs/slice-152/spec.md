# Slice 152 - approval before a job runs is live

Bookkeeping. Slice 151 went live on 2026-12-03 once the owner connected Neon and set
`ANALYSTOS_APPROVER_KEYS`.

## Done when

- ROADMAP.md marks the "person before a job runs" ask done, with its evidence:
  - the owner's `ops/approver.py review` of a missing draft answered 404 (key
    recognised, database reached);
  - the Postgres contract test passed on a separate Neon branch, run by the owner.
- `docs/decisions.md` records what was learned: the first approver-key value failed
  closed (500, never open), and Vercel applies a changed setting only on the next
  deployment.
- Full suite OK.
