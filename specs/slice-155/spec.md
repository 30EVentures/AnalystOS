# Slice 155 - the usage ledger is live; compute/1 waits on Flashy

Bookkeeping. Slice 154 (PR #135) merged and was checked live on 2026-12-07. The
tracker in ROADMAP.md moves with it, and `docs/decisions.md` records Slice 154,
which had no entry.

## Goal

- C-FIN-2 is done, with its live evidence: the site matched main byte for byte, and
  the live OpenAPI receipt schema names `ledger`. The row also says what is not yet
  proven: the Postgres store has never run on a real database. On 2026-12-08 the
  owner chose not to run the branch test; the first paid job will be its first run.
- C-FIN-9 moves to `Flashy`: its refund half is live; its settlement half waits on a
  payment path (F-FIN-6).
- C-FIN-3 moves to `Flashy`: compute/1 is not published. `@flashyos/compute` is not
  on npm and `https://flashyos.com/schema/compute-1.schema.json` answers 404
  (2026-12-08), and the plan's "check exits 0" needs that checker.
- `tools/flashy_watch.py` maps both rows, and watches npm for `@flashyos/compute`
  under the key `F-compute` (not a plan id: the plan names no Flashy fix for it).

## Done when

- The tracker reads 30 done, 13 you, 28 Flashy, 3 declined, and nothing is `ours`
  or `in review`.
- The tracker and watcher tests pass: every `Flashy` row is mapped.
- Full suite OK.
