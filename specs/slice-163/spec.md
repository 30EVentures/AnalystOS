# Slice 163 - a number the document gives to "one" of two products is marked unclear

The owner asked on 2027-01-02 for both faults in Everywear's three-case check to be fixed. Slice 162 fixes the first
("Fern lasts 8 hours and Moss lasts 6" no longer supports "Moss lasts 8 hours"). This is the second.

## Fault, measured on slice 162

"We tested Moss and Fern. One lasted 8 hours and the other lasted 6." The claim "Moss lasts 8 hours" is accepted, and
nothing tells the reader that the source does not say which product it was.

## Goal

1. **A third result.** Such a claim is neither refused (it may be true) nor passed as plain fact. It is kept and carries
   `attribution: "unresolved"` and the names it could be (`attribution_names`), so a program can read it as well as a person.
2. **The reader sees it** wherever the figure is shown: a tag beside it, and a line in its source note.
3. **Only a plain case is marked**: the number's own clause is about "one", "another", "the other" or "one of them"; the
   sentence names nobody after that; the names come just before it; and the document does not say elsewhere whose it is.
4. A claim that names nobody, or all of them, is not marked. A calculation is marked if one of its inputs is unclear.
5. A written sentence may not give an unmarked number of this kind to one of the names.
6. The analysis counts these apart from verified and dropped.

## Not in this slice

- "The former", "the latter", "the first", "respectively": the order says whose they are. Judged as before.
- Working out the answer from a later sentence ("Moss was the longer-lasting").
- Other vague wording ("some models lasted 8 hours").

## Done when

- [x] Everywear's three cases give refused, accepted and unresolved;
- [x] the tag and note show in the HTML and PDF reports, tiles and tables, and the sealed record verifies;
- [x] no claim in the earlier tests, samples or replay runs changes its result (25 saved reports came out identical);
- [x] a blind test by a separate agent, on documents the author has not seen, is reported as measured;
- [x] full suite OK.
