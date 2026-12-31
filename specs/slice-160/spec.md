# Slice 160 - every number and unit is read, and shown, as the document prints it

The owner asked on 2026-12-31 for numbers and units to be read correctly ("m" as millions, "b" as
billions, "bps" never as billions), and for every one a report prints to be correct. Builds on slice 159.

## Fault, measured on `main` at 9d1ed37

Reading, over about 3,100 written forms:

| Printed | Read as |
|---|---|
| 5 trillion, $5tn | 5, or nothing |
| 200 mn, 200 bln | 200 |
| $200-million, (200) million | 200 |
| a table headed "($ millions)", "£m", "EUR million", "$000s" | as printed, a thousand to a billion times too small |

Showing: the model picks `usd`, `percent` or `number` and nothing checks it. "£5bn" is printed as
"$5.0B", "NOK 200 million" as "$200.0M", "25 bps" as "25.0%", "7,840 people" as "$7.84K", all "verified".

## Goal

1. **One list of size words**, read attached, spaced, hyphenated or after a closing bracket: thousand k,
   million m mm mn mln mio, billion b bn bln mrd, trillion tn trn (and "T" after a currency), lakh, crore.
2. **A range shares its size**: in "$200 to $250 million" both ends are millions.
3. **A heading declares its size however it is written**: "in £ millions", "(NOK million)", "£m", "$'000".
   A row that states its own ("Revenue (£m) | 200") uses that.
4. **A quote may not stop before the size word.** "Revenue: 50" from "Revenue: 50 million" is 50 million.
5. **A number written in a style that could be misread is not read**: "12,5", "1.234,56", "1'234", "NOK 1 234 million".
6. **The shown unit comes from the document**, never from the model: the mark beside the number, else its row,
   column, table or heading. The model's choice stands only where the document supports it. Money whose currency
   the document does not settle is shown with no sign.
7. **Units that cannot be combined are not combined**: dollars minus percent, euros minus dollars.
   A difference of two percentages is in percentage points.
8. **A shown number keeps the decimals that were printed**: 5.125% is not "5.1%".
9. A sentence or chart that would add a second or a different unit is corrected or refused.
10. The memo, workbook and deck read the same size words, refuse a foreign currency code as they do "€", and
    show "bps" and other printed units.

## Not in this slice

- Two tables in different scales in one document: their bare amounts are still left out, not guessed.
- Converting currencies. "$" is shown as printed, whichever dollar the document means.

## Done when

- [ ] every form measured above is right or left out, through `analyze_document` and `value_supported`, with none wrong;
- [ ] a wrong format from the model cannot change the unit shown, in the HTML, PDF and plain report;
- [ ] slice 157's figure sets show no new wrong sizes;
- [ ] an independent review on documents it writes itself finds no wrong number or unit left unfixed;
- [ ] docs/seal.md says what changed; the fence is moved with a reason; full suite OK.
