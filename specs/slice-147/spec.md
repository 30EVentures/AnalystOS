# Slice 147 - each record entry links to its proof on Flashy's log

Flashy plan item C-REC-10. Flashy registered AnalystOS's record on its transparency
log (F-REC-1): every entry of `/.well-known/shiplog.json` is a leaf there. A reader of
our record should be able to go from an entry to proof that the log holds it, and
check that proof without trusting either of us.

## Goal

`tools/log_links.py` writes `/.well-known/shiplog-inclusion.json`: for each record
entry the log holds, its leaf index, its leaf hash, the row the leaf commits to, and
the URL that returns its current inclusion proof. Every link is checked before it is
written, from our side alone:

- **The row** is derived from our own entry: `hash` is `0x` + the entry's seal digest,
  `kind` is `ship/1`, `source` is `analystos`, `time` is the entry's `at` in UTC with
  milliseconds, `ref` is the entry id. Measured: true for all 57 entries on 2026-12-03.
- **The leaf** is `sha256(0x00 || hash|kind|source|time|ref)` and **a node** is
  `sha256(0x01 || left || right)` (RFC 6962). Flashy's verify page names RFC 6962 but
  not the leaf input; the rule was found from a real proof and reproduced on 15
  random rows of two kinds.
- **The proof** climbs from that leaf to the root Flashy's log head publishes, at the
  head's size.

An entry not yet on the log (folds run every six hours) is listed as `not_yet`, not
as missing. A network failure keeps yesterday's links and changes nothing. An entry
that was linked and is now absent from the log is a failure: the log is append-only.

The practice job runs it daily and commits the file with its pages.

## Done when

- Run today it links every record entry folded at least six hours ago, each proof
  verified as above.
- Tests, offline: the leaf and node rules against a real proof captured today; an
  edited row, an edited path and a wrong root are each refused; a 404 is `not_yet`;
  an outage keeps the previous file; a vanished link fails. Mutation-tested.
- Served as JSON with CORS; documented with a recipe a stranger can run.
- Full suite OK; the freeze moves with a stated reason.

## Not in this slice

Report seals are not on the log yet (C-REC-7, waiting on F-REC-7). Devlog and
checkpoint leaves are on the log too; this links the shipped/1 record, which is the
one whose rows we can derive entirely from our own file.
