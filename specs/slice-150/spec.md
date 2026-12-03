# Slice 150 - the tracker after Slices 144 to 149 went live

Bookkeeping. Slices 144 to 149 and studio PRs #22 and #23 merged and were checked
live on 2026-12-03. The tracker in ROADMAP.md moves with them.

## Goal

- Done, each with its live evidence: C-ID-1 (studio PR #22: every record author is
  a declared node), C-ID-2 (Slice 148 and studio PR #23), C-REC-10 (Slice 147).
- C-ID-9 moves to `Flashy`: its seal half is live (Slice 144); its other half, the
  mesh authority read, waits on C-ID-5. The watcher maps it, so it is not lost.
- C-FIN-1 moves to `you`: the port is live (Slice 149); confirming it against the
  current `@flashyfinancial` package needs the owner's yes to download it.

## Done when

- The tracker reads 25 done, 20 you, 26 Flashy, 3 declined, and the tracker and
  watcher tests pass (every `Flashy` row is mapped). Full suite OK.
