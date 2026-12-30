# Slice 158 - the final report keeps what is missing, and its units

A partner's test (30 Dec 2026): two made-up labels, one giving weight and battery life,
the other giving weight only. On `main` at 13d078c the reading and checking were right
(6 of 6 segments verified) and so was the first draft, but the delivered report was wrong:
it never said the second label's battery life is missing, listed five financial metrics
nobody asked about, and printed "180" instead of "180 g". Evidence:
`drafts-local/label-example/run-1/` (not in the repo).

## Causes, each reproduced against 13d078c

1. `proofread._report_text` gives the proofreader the disclosure gaps with no heading, so
   they read as a stray repeated line. The reader sees them under a heading.
2. `narrate.repair_language_issues` ignores an empty repair, so "remove this repeated line"
   can never be done; the same text is rejected until the run falls back.
3. `deterministic_report._disclosure_gap_sentences` checks a fixed finance list whatever
   the document is about, and drops gaps the run had already found.
4. A verified figure is stored as a value and a format. The unit is only in its citation
   ("Weight: 180 g") and nothing reads it back, so neither the writer nor a renderer has it.

## Goal

For any document, not only this one:

1. **The proofreader sees the headings the reader sees** for the gap list and the outlook,
   marked as fixed headings, and is told that the gap list restates gaps on purpose.
2. **A repair may delete**, but only a true repeat. A deletion is refused when it would
   - empty a required part (the summary, a section, a heading);
   - remove the only sentence in the report that states a gap;
   - remove the only sentence that cites a verified fact.
   A rewrite that drops the only statement of a gap is refused too.
3. **The backup report keeps the gaps already found**: those stated in the analysis's prose
   segments, then those in the rejected draft. Each is shown once, and none that a verified
   figure contradicts. The finance checklist applies only when the document reports
   financial-statement figures, and never claims a metric is undisclosed when the
   document's own text names it.
4. **Units come from the quoted text and nowhere else.** The unit printed next to the
   number in the citation (or in brackets in its row label, "Weight (g)") is shown,
   verbatim, wherever the value is: writer's manifest, prose, KPI strip, charts, footnote
   arithmetic, HTML and PDF. A sum, difference, average or remainder has a unit only when
   every operand has the same one. If the quote gives no recognised unit, none is shown.
   Units are derived when shown, so the sealed fact record does not change.
5. **An undated comparison says which is less.** In the backup report "a change of 20"
   becomes "20 g less than <the other> (200 g)", worked out from the two verified values.
   The same phrase in a written draft is checked against those values.
6. One chart never mixes units.

The analysis and writing prompts also say, in general terms, to report a measure that is
given for one compared item and not another, and to judge gaps by the document's subject.

## Added while testing

A replay run crashed after passing every check: a cited quote that spans two lines broke the
HTML footnotes. The fault is on main too. It is fixed here because it decides whether a
document like this one gets a report at all.

## Not in this slice

- No fact check is loosened. Three existing gaps in the number parser were found and left
  alone, because they are changes to the verifier itself: "200g" (no space) reads as 20;
  "200 mm" reads as 200 million; and a difference between different units is accepted.
- Basis points and percentage points keep today's rendering.
- A gap nobody noticed (no prose segment, no draft gap) is not invented by the backup.

## Done when

Tests, offline, failing before and passing after:

- [ ] the proofreader's text has the gap heading before the gaps, and the outlook heading;
- [ ] an empty repair removes a repeated gap; it does not remove the only mention of a gap,
      a gap about a different item, the only citation of a fact, or a required part;
- [ ] the backup carries a prose gap and a draft gap once each, lists no finance metric for
      a non-finance document, and still lists them for a finance one;
- [ ] units appear in the manifest, HTML, PDF, charts and footnotes; an unrecognised word
      after a number is not shown as a unit; no unit is doubled;
- [ ] an ordinary dated finance document renders exactly as before in the rich HTML, apart from
      any gap it had been losing.

By hand, in replay mode with no API call, evidence kept in `drafts-local/label-example/`:

- [ ] three complete runs from empty folders, one forced backup, and one other non-finance
      document with something missing all meet the partner's four goals;
- [ ] the five wrong claims in `run_example.py` are still refused.
