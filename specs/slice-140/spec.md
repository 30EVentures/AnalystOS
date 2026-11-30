# Slice 140 - daily practice pages, and a witness of FlashyOS's Daily Office

Flashy's two-sided plan, C-RIT-2 and C-RIT-6. Owner's go-ahead, 2026-11-30.

## Goal

Two things a stranger can read, every day, without trusting anyone's word:
what AnalystOS checked about itself, and what AnalystOS checked about Flashy.

## Done when

1. `tools/practice.py` writes, once a day and never rewritten:
   - `site/practice/<liturgy>/<date>.json` for three read-only self-checks of
     the live site: `deployment-smoke` (`tools/smoke.py --json --no-post
     --expect-seal-key`), `deployed-bytes` (`tools/smoke.py --deployed --json`:
     the live site is this repository, which covers the handshake, charter, seal
     key, JWKS and record) and `record-verify` (every live seal recomputes). Each
     page carries the tool's JSON output, the commit and start and end times.
   - `site/witness/flashyos/<observance-id>.json` for each FlashyOS Daily
     Office observance at most 72 hours old that AnalystOS has not yet
     witnessed. Five checks, all recomputed here from Flashy's public files with
     the recipes Flashy's own evidence record states: the digest, that
     Flashy's evidence names it, that Flashy's notary fragment carries
     `0x<digest>`, that the earlier observances were not removed or reordered,
     and that `npx @flashyos/conformance@0.2.3 flashyos.com --level 2` passes.
   - an index for each.
2. `.github/workflows/practice.yml` runs it daily at 06:17 UTC on `main` only,
   commits the pages even when a check fails (a failed day is part of the
   record) under `ritual/1: observe the office` (the emitter's bookkeeping
   subject, so practice is never sealed as shipped work), then fails the job if
   any check failed.
3. Statements say what they are: AnalystOS's own run, not a ritual/1 witness
   block (FlashyOS has not yet defined a served witness statement, its F-RIT-1),
   and protocol hardening between two parties, not independent track record.
4. The freeze fences the tool and the workflow; the dated pages are outside its
   mention scan because they are evidence, not integration.
5. Rehearsed on a copy before merge (2026-11-30): `record-verify` ok; the
   witness of `office-2026-11-28` passed all five checks; `deployment-smoke`
   and `deployed-bytes` failed, correctly, because production has not deployed
   since Slice 139 (Vercel status `failure` on 138dea3 and aa07276).

## Not in this slice

- `seal-reverify` (C-RIT-5): needs a public sealed bundle, which needs a paid
  model call (C-RIT-3).
- A ritual/1 calendar of AnalystOS's own (C-RIT-4): needs Flashy's checker,
  which is not yet obtainable (F-RIT-3).
- Backfilling: no page is ever written for a day that has passed.
