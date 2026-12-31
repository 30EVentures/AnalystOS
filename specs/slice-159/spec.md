# Slice 159 - a number with its unit attached is read whole

Slice 158 recorded these faults in the number reader and left them for their own decision.
The owner asked for them to be fixed on 2026-12-30.

## Fault, measured on `main` at 9f8afda

When letters follow the digits directly, the pattern gives digits back until something
fits. So the true value is refused and a cut-short one is accepted as "verified":

| Printed | Read as |
|---|---|
| 200g | 20 |
| 128GB | 12 |
| 12.5x | 12 |
| 25bps | 2 |
| 50mn | 5 |
| 2024E | 202 |
| 8h | nothing |

Separately, "Width: 200 mm" and "Length: 5 m" are read as 200 million and 5 million.

## Goal

1. **Digits are never given back.** A number is read whole or not at all, whatever follows it.
2. **An attached unit on a fixed list does not hide the number**: "200g" is 200, "12x" is 12,
   "25bps" is 25. Any other attached letters ("50mn", "2024E", "1,842a"), or a currency with a
   unit ("$45min"), mean the number is not read: refused, not guessed.
   Where the document declares a scale, only a rate ("12x", "25bps") may touch a number.
3. **"mm" is millimetres only where the document's own lines say so** ("Width: 200 mm"), with no
   other use of "mm" in it and no declared scale. "m" stays million. (Narrowed after review:
   the first version took "m" and "mm" from the words of the quote, and read money as metres.)
4. **The unit is shown**: "200g" appears as "200 g" and "Width: 200 mm" as "200 mm".
5. One rule, in the seal verifier; the analyzer imports it instead of keeping a copy.

## Not in this slice

- "50 mn", "5 trillion" (with a space) at their printed size: unchanged.
- A difference between two different units is still accepted.
- "Length: 5 m", "500 m²", and lengths in a document that declares a scale: still million.
- A quote that stops before the size word ("Revenue: 50" from "Revenue: 50mn") still verifies at
  the printed digits. This is about where a quote may end, not how a number is read.

## Done when

- [ ] every row above, quoted in full, is refused at the wrong value and accepted at the true one,
      or refused outright where rule 2 says so, through `analyze_document` and `value_supported`;
- [ ] finance wording ("$5m", "5m users", "revenue of 5m", "$200mm") reads as before;
- [ ] on the repo's finance fixtures every number reads as before, or was cut short before;
- [ ] the unit is shown in the HTML report;
- [ ] docs/seal.md rule 10 says all this; the fence is moved with a reason; full suite OK;
- [ ] Everywear's two labels, printed without spaces, meet the partner's four goals in a
      replay run (no API call).
