# Slice 142 - one owner per term: the AnalystOS glossary cites the studio's

The studio glossary (www.30eventures.com/learn/) and the AnalystOS glossary
shared six spellings, and one shared word meant two things: the studio's
receipt is signed, and AnalystOS's hiring receipt is not. The vocabulary proposal
(Flashy plan C-GLO-1, 2026-11-28) gave every term one owner. General ideas belong
to the studio, and AnalystOS's own mechanisms belong to AnalystOS. A product term
that narrows a studio idea keeps its own spelling and cites the studio's entry.
The owner accepted the recommendations on 2026-12-02 ("Yes, go with them").

This slice is the AnalystOS half. The studio half (Human gate cites FlashyOS,
Front door becomes Intake contract, and the studio cites AnalystOS for Seal,
Quality gate, Citation-backed report and Recomputed figure) lives in the studio's
own repository.

## Goal

In `site/glossary.html`:

- Receipt becomes **Engagement receipt**, says plainly that it is unsigned, and
  cites the studio's Receipt.
- Verifier becomes **Work verifier** and cites the studio's Verifier.
- Reconciliation becomes **Reconciliation (work product)** and cites the studio's.
- Calculated figure becomes **Recomputed figure**, the glossary's spelling, owned by
  AnalystOS. Files still label these figures "Calculated", and the entry says so.
- Fail closed and llms.txt lose their own definitions. Each stays findable as a
  pointer to the studio's entry.
- Budget says it holds no money and cites the studio's Spend envelope.
- Unit of work says "Engagement receipts", because a bare "receipt" now means the
  studio's signed one.
- Two new entries the studio will cite, owned here: **Quality gate** and
  **Citation-backed report**, both on the document-upload path.

Each renamed entry's anchor follows its new name, so `#recomputed-figure` is the
address the studio cites.

## Done when

- [x] The four renamed terms appear under their new names, with anchors
  `engagement-receipt`, `work-verifier`, `reconciliation-work-product` and
  `recomputed-figure`. The old names and anchors are gone from the glossary, and
  no page on this site still links to an old anchor.
- [x] Engagement receipt, Work verifier, Reconciliation (work product) and Budget
  each link the matching studio entry (`/learn/#t-receipt`, `#t-verifier`,
  `#t-reconciliation`, `#t-spend-envelope`) on `https://www.30eventures.com/`.
- [x] Fail closed and llms.txt carry no definition of their own. Each links
  `/learn/#t-fail-closed` or `#t-llms-txt`, and the filter still finds them.
- [x] Engagement receipt still says it is not signed. The unit-of-work and budget
  wording that tests already hold stays true.
- [x] Every studio anchor the glossary links to is one the studio glossary
  serves. A pinned list in the test is checked against the live page by hand,
  and the date of that check is recorded in the decision.
- [x] Quality gate, Citation-backed report, Seal and Recomputed figure are defined
  here under those anchors, with no citation back to the studio.
- [x] Every test passes, and the generated files' `--check` runs pass, apart from
  `tools/build_measures.py --check`, which was already stale on main before this
  slice and has no input in it.
