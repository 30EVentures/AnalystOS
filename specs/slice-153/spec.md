# Slice 153 - the invoice and receipt port matches Flashy's current release

C-FIN-1's last check. Slice 149's Python port was proven byte-identical against
vectors made with `@flashyos/wallet-wdk@0.1.0`, the copy already on disk. The
current release is `@flashyfinancial/wallet-wdk@0.1.0`, 890 bytes larger. The owner
said yes to downloading it on 2026-12-03.

## Done when

- The current release is fetched with `npm pack` (no install scripts) into a
  scratch folder, and its npm integrity is recorded.
- Its `src/interop.ts` section is compared with the older copy's.
- The same vectors are re-run with it: canonical bytes, invoice hash, key
  fingerprints, both signatures and every verdict.
- The result is a fenced fixture, a test reads it, and C-FIN-1 is done in the
  tracker. Full suite OK.
