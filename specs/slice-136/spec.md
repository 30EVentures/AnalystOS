# Slice 136 - the record refresh always deploys last

Follow-up to Slice 134 (Flashy plan C-REC-9). Owner's go-ahead, 2026-11-26.

## Goal

Slice 134's first run worked: it committed the refreshed record to `main`
(885c73a, 49 entries). But Vercel deployed the merge that triggered the run
(a2e32e3) and the refresh at the same moment, and the merge's deploy finished
about 80 seconds later and took production. The site kept serving the
45-entry record from before the refresh. Measured: the live `shiplog.json`
was byte-identical to a2e32e3's and differed from 885c73a's.
It happened again on the next merge (#115): the merge deploy 3947d1f finished
after the refresh ca216dd, and the live record (49 entries) matched 3947d1f
while `main` held 50. Twice in two runs: a race, not bad luck.

## Done when

1. Before pushing a refresh, the workflow waits for the triggering commit's own
   `Vercel` commit status to leave `pending` (checked every 15 seconds, up to 15
   minutes), so the refresh's deploy starts after the merge's has finished and
   is the one production keeps.
2. If Vercel never reports, the job warns and pushes anyway: the record still
   lands on `main`; the worst case is the race this slice removes.
3. The workflow gains only `statuses: read`. Nothing waits when the record did
   not change.
4. The status query was run against real commits before merge: `success` for
   a2e32e3, 885c73a and 1550b76, and `none` for a commit Vercel never reported
   on.
5. `tests/test_record_workflow.py` pins the wait and its order; the freeze moves
   once with the reason logged; the full suite reports OK.

## Not in this slice

- Promoting the stuck deployment: that is the owner's click in Vercel.
