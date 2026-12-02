# Slice 141 - FlashyOS's term map, locked, and "the agentic internet" cited

Flashy's two-sided plan, C-GLO-4. Owner's decision, 2026-11-30: cite FlashyOS for
"agentic internet".

## Goal

FlashyOS publishes a term map (`vocabulary.terms` in flashyos.com's canon facts:
nine terms, one owner each). A consumer locks it so a change to the map is seen,
never applied silently, and links each mapped term it uses to its owner. Of the
nine, only "agentic internet" appears on AnalystOS's pages: in the header's
Learn blurb and the footer, on all five served pages, linking nowhere.

## Done when

1. `canon.lock.json` holds `vocabulary.terms` from flashyos.com at revision 3
   (nine terms), written by `npx @flashyos/canon@0.1.0 add`; `canon check`
   reports it current. The freeze fences it: accepting a new revision is a
   decision, not a side effect.
2. `tools/studio_chrome.py` links "the agentic internet" in both places through
   `_cited(key, text)`, which takes the canonical URL from the lock, so the link
   cannot drift from the map; an unknown key is an error. Pages regenerated.
3. `tests/test_canon_lock.py`: the lock's authority, revision and terms; every
   served page that says a mapped term (or an alias) links that term's
   canonical; the check is not vacuous.
4. The freeze moves once, with the reason logged; the full suite reports OK.

## Not in this slice

- A scheduled `canon check` (it needs the network): a candidate for the daily
  practice job once Slice 140 is merged.
- The studio site's own glossary and its three collisions (C-GLO-1 to C-GLO-3).
