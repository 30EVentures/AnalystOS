# Slice 157 - institutional output

**Goal.** Every file AnalystOS hands over (Word memo, Excel workbook, PowerPoint deck,
PDF/HTML report) reads as finished professional work: a reader at a bank, a fund or a law
firm could file it or forward it without reformatting it. The verification rules do not
change: every number is still printed from a verified figure, and every renderer still
calls `deck.checked_role` first.

## What was wrong (measured on origin/main 13d078c)

- PDF: guidance of $1.95B printed as "$2.0B"; a bar's label printed over the chart title;
  a line chart with a cut-off scale and no axis; bar colours that mean nothing; the 64-character
  source hash repeated on every note; no page numbers, running header or date.
- Deck: most slides more than half empty, 9-11 pt text, two-row tables at the top of a blank slide.
- Memo: charts printed as small tables; no header, footer, page number, addressee, date or
  scope; assumptions only visible in the last table.
- Workbook: raw cells, no print setup, no charts, no integrity check; formula cells carry no
  stored value, so a previewer or Protected View shows them empty.

## Done when

1. **One house style** (`analystos/l4/house.py`): palette, typefaces, chart drawing and the
   engagement's context lines, used by the memo, workbook and deck.
2. **Amounts keep the source's precision** in the PDF/HTML report: $1.95B prints "$1.95B".
3. **Memo**: title block (prepared for, prepared by, date, decision, scope) taken from the
   accepted engagement; numbered headings; charts as numbered exhibits with alternative text;
   an "Assumptions and limits" section; running header, page X of Y; repeated table headers.
4. **Workbook**: input/formula/link colour convention with a legend; native charts linked to
   the Inputs cells; a Checks sheet comparing each live calculation with the issued value;
   print setup on every sheet; every formula cell stores its value.
5. **Deck**: body text fits its box at the longest allowed length and no text is under 9 pt;
   findings slides give the chart the larger half.
6. **PDF**: running header, "Page X of Y", date, labelled chart axis, one bar colour, the
   source hash stated once in full, notes that say Quoted or Calculated.
7. No renderer adds a number that is not a figure, the engagement's own words, the issue
   date, or an exhibit/page number. The tests' leftover-number check still proves it.
8. Text beginning with "=" is still never a live formula.
9. The full suite passes; `flashy_freeze.py --check` holds; samples are rebuilt.

## The report has the deck's depth (added after the owner's review)

The owner accepted the deck, workbook and memo, and asked for the PDF to look better and to
carry as much as the deck. Done when:

10. The PDF opens with a cover and a contents list whose page numbers are right, states the
    conclusion in display type, and shows the key figures as tiles.
11. It adds, from verified facts alone and with no model call: each change with the values it
    runs between, the figures behind a section that has no chart, a timeline, every verified
    figure with its note, and how the report was prepared.
12. The writer may also supply an implication per section, what to watch and questions for
    management. Each passes the same number check; one that fails is dropped on its own. A report
    without them still renders.
13. The web report has the same parts. A count is never printed as money in a calculation.

## Follow-up: a weak outlook comment costs only itself

The outlook comment (`outlook_interpretation`) must cite two verified figures. The writer was not
told, and a comment that failed cost up to five more calls and then the full report (found in a
free dry run with simulated replies). Done when:

14. A comment that fails any check is left out, with no further call and the rest of the report kept;
    one that passes is unchanged; and the prompt states the rule.
15. A bad executive summary, section, outlook paragraph or `executive_insight` is still repaired or
    rejected. The insight keeps its gate: it is the report's central judgment.

## Follow-up: "in millions" applies to amounts, not to every number

A document that declares a scale once had it applied to every number without its own scale word, so
"40.3%", "$0.10 per share" and "164 clinics" could not verify and "7,840 people" verified as 7.84
billion. Found by checking a realistic earnings release before a paid run. Done when:

16. Each number is read from the words attached to it, its row and its column: percentages, per-share
    figures and counts keep their printed size, amounts take the declared scale.
17. A number whose size the document leaves open is left out of the report, never guessed.
18. The seal verifier uses the same rule, so whatever the analyzer accepts verifies. An earlier seal
    still verifies unless it holds a figure the document shows to be wrongly scaled.
19. With no declared scale nothing changes, and the largest allowed document is read in seconds
    whatever it contains.

`analystos/l4/seal_verify.py` is inside the Flashy fence; the owner approved moving it for this file
on 2026-12-30. `docs/seal.md`, also fenced, is unchanged: its rule 10 allows a value "as printed or
times the declared scale", which is still true and now less specific than the code.

## Not in this slice

- No paid model call. The writing prompt gains depth and plain-style rules; their effect on a
  live answer is unmeasured until the owner approves a paid run.
- The worked examples' content is unchanged; only how it is drawn.
