# Slice 165 - the consulting pack reads a length as a length

Slice 164 fixed this in the main checker. The consulting pack has its own number reader
(`analystos/packs/numbers.py`), with the same fault. Builds on slices 129, 160 and 164.

## Fault, measured on main at a2266ad

Client text: "The pole is 6.8 m long and the groundsheet has a hydrostatic head of 5,000 mm."

- A figure of 6.8 quoting "pole is 6.8 m long" is refused; **6,800,000 is accepted**.
- "hydrostatic head of 5,000 mm" is refused at 5,000 and **accepted at 5,000,000,000**.
- "Each aisle is 3.2m wide" is accepted at 3,200,000, and "Our lamp is 3000K" at 3,000,000.

Cause: `find_numbers` multiplies every "m", "mm", "k" and "b" it sees. It is given the quote alone, and never the client's text.

## Goal

1. **A short unit is judged in the client's text, by slice 164's rule**, not by a second one.
2. **A length is worth what its digits say**, is shown with its unit, and is never months.
3. **A client's own amounts still read.** Clients write "We turn over 12m" with no currency. Slice 164 leaves that open, because it
   also reads product labels. Where it is open, an "m" touching its number is millions if the word it belongs to is an amount
   ("Payroll is", "we owe"), or a business is growing to it.
   The reverse holds too: a word of trade is not enough ("sold 500m of ribbon", "the sales counter is 4m").
4. **Anything still open is refused**, at either size, and the message tells the model to leave it out.
5. Figures with a currency, and "million", "bn" and "mn", are not touched.

## Not in this slice

- "mm" and a spaced "m" or "b" with no evidence: refused, never guessed from the tone of the text.
- A number the model writes in prose beside a tag ("6.8 m [F1]"): refused, as before.

## Done when

- [x] the fault above is a test that failed first and now passes, through `_figure_problems` and a whole deck spec;
- [x] "$5 mm", "revenue of 6.8m", "2.1m users", "turn over 12m", "from 8m to 12m" still read as millions;
- [x] a length is refused as months, and cannot be added to another unit;
- [x] an unclear figure is refused at both sizes, with a message that says what to do;
- [x] no golden case, sample or saved consulting run changes; full suite OK;
- [ ] an independent review on client texts written before seeing the code finds nothing blocking, and its first result is recorded
  (two reviews; the second found a blocking fault, which is fixed and tested but was not reviewed again).
