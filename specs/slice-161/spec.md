# Slice 161 - a number is credited to the product the document gives it for

The owner asked on 2026-12-31 for the checker to know which product a number belongs to. A partner's
question found the gap. Builds on slice 160.

## Fault, measured on slice 160 at 71bb38a

One document, two labels: A is 200 g and 8 hours, B is 180 g with no battery life.

- "Label B's battery life is 8 hours", quoting A's "Battery life: 8 hours", is accepted: the quote is
  real and the number matches it. Nothing looks at where in the document the quote is.
- The written report has the same gap: a sentence may put A's verified figure beside B's name.

## Goal

1. **The document says whose number it is.** Its headings, table rows and columns, "Field: value" lines and
   the names in its own sentences give a quoted number an owner, where they show one plainly. Names found only in
   running text are known in a few forms. The model's label is never evidence.
2. **A claim that credits a number to another product is refused**, in its label or its sentence. So is one
   that credits it to another field ("B's weight is 8 hours").
3. **A calculation is held to the same rule**: a comparison may name only products its inputs came from, and
   a total credited to one product must be made of that product's figures, and one credited to several may not name
   a product that is not in it.
4. **The written report too**: each sentence, headline figure and chart bar that names a product must cite
   that product's figure. A bad sentence is sent back to be corrected; a bad label is replaced.
5. **No guessing.** If the document does not show whose number it is, the claim is judged as before.

## Not in this slice

- Statements with no number in them ("B lasts longer").
- The field check on calculations: "operating margin" is rightly worked out from rows with other names.
- Periods: a 2022 figure called a 2023 one.
- The seal verifier: it re-checks quotes and arithmetic, not whose number it is.
- The memo, workbook and deck, which do not go through this path.

## Done when

- [x] the false claim above is refused with both labels in one document, and every true claim is accepted;
- [x] the same holds for tables either way round, one-line labels, prose, and names with no word in common;
- [x] no claim the existing tests, samples and replay runs accept is newly refused, unless it is wrong;
- [x] both Everywear label runs still give the full report in replay;
- [x] an independent review finds nothing blocking; full suite OK.
