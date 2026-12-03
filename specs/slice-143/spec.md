# Slice 143 - the Flashy plan's 74 items, tracked in the roadmap

Flashy's two-sided integration plan (25 Nov 2026) gives 30E Ventures 74 items
(C-ID, C-REC, C-PAR, C-RIT, C-GLO, C-MAG, C-MESH, C-FIN). Until now their status
lived in a separate status page written on 28 Nov, which went stale within days,
and a check on 2026-12-03 found two items (C-PAR-9, C-GLO-9) and several of the
plan's asks outside its item tables (the joint drills, two hardening checks, two
decisions, two Concierge questions) tracked nowhere. The owner asked to track them
here instead.

## Goal

`ROADMAP.md` gets one section holding all 74 items, one row each, with a status
from a closed set and the evidence for it, plus a list of the plan's asks that have
no item id. The separate status page is no longer the place to look.

A test reads the table, so an item cannot silently drop out of it.

## Done when

- `ROADMAP.md` has a table between `<!-- flashy-plan:start -->` and
  `<!-- flashy-plan:end -->` with exactly 74 rows, one per item id, in the plan's
  family counts: ID 10, REC 10, PAR 8, RIT 7, GLO 9, MAG 10, MESH 10, FIN 10.
- Every row's status is one of: done, in review, ours, you, Flashy, optional.
- Every `done` row names its evidence (a slice that exists under `specs/`, or a
  pull request), and every slice it names exists.
- The asks without an item id are listed under the table.
- `tests/test_flashy_plan_tracker.py` checks all of the above and fails when a row
  is removed or a status is misspelt (mutation-tested).
- The full suite reports OK.

## Not in this slice

Doing the open items. C-ID-1's last part (the agent authors declared in a served
directory) is the studio's pull request #22.
