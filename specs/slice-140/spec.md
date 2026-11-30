# Slice 140 - daily practice pages, and a witness of FlashyOS's Daily Office

Flashy's two-sided plan, C-RIT-2 and C-RIT-6. Owner's go-ahead, 2026-11-30.

## Goal

Two things a stranger can read, every day, without trusting anyone's word:
what AnalystOS checked about itself, and what AnalystOS checked about Flashy.

## Done when

1. `tools/practice.py` writes, once a day and never rewritten:
   - `site/practice/<liturgy>/<date>.json` for three read-only self-checks of
     the live site, `deployment-smoke` (`tools/smoke.py --json --no-post
     --expect-seal-key`), `deployed-bytes` (`tools/smoke.py --deployed --json`,
     which now skips the dated pages this job publishes after it runs) and
     `record-verify` (every live seal recomputes, and an empty log fails), plus
     `witness-run`, which records what the witness step did: due, checked,
     failed, refused (an id that is not a plain id, evidence not on
     flashyos.com over https), deferred, or the error that stopped it.
   - `site/witness/flashyos/<observance-id>.json` for each due FlashyOS Daily
     Office observance. The first run records the earlier observances in
     `baseline.json` and claims nothing about them; after that every new id is
     due whatever date it claims. Four checks: three recomputed from Flashy's
     public files with the recipes Flashy's evidence record states (evidence
     names this observance and the recomputed digest; a ritual/1 notary leaf
     with that hash and ref; append-only order), and one AnalystOS check of
     Flashy's live property (`@flashyos/conformance@0.2.3 flashyos.com --level
     2`). Not checked, and said so on each statement: the calendar against
     Flashy's own checker (not obtainable), and that the described run happened.
   - an index for each. Pages are bounded at 200 KB (a bulky field keeps its
     sha256 instead), and the conformance report is kept as a summary.
2. `.github/workflows/practice.yml` runs it daily at 06:17 UTC on `main` only,
   with no push token on disk while the pinned conformance package (installed
   with `--ignore-scripts`) runs; only the commit step gets the token. It
   commits the pages even when a check fails (a failed day is part of the
   record) under `ritual/1: observe the office` (the emitter's bookkeeping
   subject, so practice is never sealed as shipped work), then fails the job if
   any check failed.
3. Statements say what they are: AnalystOS's own run, not a ritual/1 witness
   block (FlashyOS has not yet defined a served witness statement, its F-RIT-1),
   and protocol hardening between two parties, not independent track record.
4. The freeze fences the tool and the workflow; only the exact page shapes the
   tool writes are outside its mention scan. `record.yml` now replays its
   refresh on top when `main` moved (for example by this job's commit, which
   starts no run of its own) instead of standing down and losing it.
5. Rehearsed on a copy before merge (2026-11-30): `record-verify` ok; the
   witness of `office-2026-11-28` passed all four checks; `deployment-smoke`
   and `deployed-bytes` failed, correctly, because production has not deployed
   since Slice 139 (Vercel status `failure` on 138dea3 and aa07276).

## Not in this slice

- `seal-reverify` (C-RIT-5): needs a public sealed bundle, which needs a paid
  model call (C-RIT-3).
- A ritual/1 calendar of AnalystOS's own (C-RIT-4): needs Flashy's checker,
  which is not yet obtainable (F-RIT-3).
- Backfilling: no page is ever written for a day that has passed.

## Review

A fresh-context review of the first version found two errors and nine risks,
all fixed before merge: deployed-bytes failed every day on its own unpublished
pages; witness pages were not size-bounded; third-party npm code ran with a
push token in `.git/config`; observance ids and evidence URLs were trusted;
a witness crash published nothing; checks could pass vacuously; a back-dated
observance was skipped; this job's commit could make a record refresh stand
down and be lost; and the statement overclaimed its checks.
