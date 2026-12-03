# Slice 146 - a watcher that says when a Flashy fix has landed

26 of our 74 plan items wait on a Flashy release or fix. Nobody should have to
remember to look: Flashy registered our record on its log (F-REC-1) before we asked,
and we found out only by checking by hand.

## Goal

`tools/flashy_watch.py` reads only public signals (npm versions, well-known files,
the flashyID sign-in page) and reports, for each Flashy fix we wait on: `landed`,
`not yet`, `unread` (the signal could not be read; never reported as not yet), or
`by hand` (no public signal exists; listed so it is not forgotten). It then lists
each of our tracker rows marked `Flashy` with what it still waits on, and names the
rows whose every automatic signal has landed: those are ready to build.

`.github/workflows/flashy-watch.yml` runs it every Monday and on demand. It only
reads: no secret, no write, no commit. `--json` prints the same as JSON.

## Done when

- Every tracker row marked `Flashy` in ROADMAP.md is mapped to its Flashy fixes, and
  a test fails if a row is added or dropped without a mapping.
- A network error reads `unread`, never `not yet`; a version check compares numbers,
  not strings (0.10.0 is above 0.9.0).
- Run today it reports F-REC-1 landed, and C-REC-10 moves from `Flashy` to `ours`
  in the tracker. C-REC-6 records that Flashy registered AnalystOS's three files.
- Mutation-tested; full suite OK; the freeze moves with a stated reason.
