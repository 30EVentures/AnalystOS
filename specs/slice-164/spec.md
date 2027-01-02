# Slice 164 - a length is not millions

An independent tester found this while measuring slice 162; it is older and live. Product labels are full of
lengths, and the checker takes "mm" and "m" for millions. Builds on slices 159 and 160.

## Fault, measured on main at 3698e5a

Document: "The tent groundsheet is rated to a hydrostatic head of 5,000 mm. The pole is 6.8 m long."

- "5,000 mm" is refused at 5,000 and **accepted at 5,000,000,000**. So is the bare quote "5,000".
- "6.8 m" is refused at 6.8 (and at 6,800,000).
- "Filter thread: 82 mm" is accepted at 82,000,000, "range 30m" after "10 hours" at 30,000,000, "3000K" on a lamp at
  3,000,000, "18K gold" at 18,000, and "64 b" at 64 billion.

Cause, in `analystos/l4/seal_verify.py`: every short unit is multiplied first. "mm" is undone only if *every* line with
"mm" in the document is nothing but "Width: 200 mm"; one sentence turns all of them into millions. "m" is never undone.

## Goal

1. **A length reads at face value** where the document shows it is one: the words beside it ("6.8 m long", "Width: 200 mm",
   "hydrostatic head of 5,000 mm"), its row or column heading, or, for "mm", a product sheet with no finance in it. The words must be
   attached to the number: one that is only near it proves nothing, either way.
2. **A million needs evidence of its own**: a currency, a money word, a declared scale, or a counted thing ("2.1m users").
3. **With neither, or with both, the figure is left out.** It is never accepted a million times too large.
4. **Each number is judged where it is printed**, so one "$5 mm" no longer decides every other "mm".
5. **The other short units that are also sizes**: "K" that may be kelvin, karat or a name, and "b" or "B" that may be bits or bytes, are left out.
6. A verified length is shown with its unit ("6.8 m").
7. **A quote of a whole table row credits each length to its own product.** Found while checking this slice: the second product's
   length went to the first (live for "mm"), because slice 161 looked for it as millions.

## Not in this slice

- A length in a document that declares a scale ("in millions"): left out, never multiplied.
- The consulting pack's own number reader (`analystos/packs/numbers.py`).
- "45m" as minutes: left out, as before.

## Done when

- [x] the fault above is a test that failed first and now passes, through the analyzer and the seal verifier;
- [x] "$5 mm", "revenue of 6.8m", "$ in mm", "2.1m users" still read as millions, also beside lengths in one document;
- [x] a text with no evidence either way is refused at both sizes;
- [x] the quote cannot supply the evidence: adding "$" or "million" to a length is refused;
- [x] a whole row of g, mm and m: the right product accepted, the wrong one refused, also where a number is printed twice;
- [x] `docs/seal.md` states the rule; no golden case or saved replay run changes; full suite OK;
- [x] an independent review finds nothing blocking (three reviews; what the third found was closed afterwards and not reviewed again);
- [ ] on fresh documents, no money is read as a length (met: 0 of 176) and no length as millions (**not met**: 5 of 179, against 103 on main;
  those five are closed, but a money word in the same clause still misleads it: see `docs/decisions.md`).
