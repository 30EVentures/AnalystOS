# Slice 145 - daily drills: try to break our own public surfaces

Flashy's two-sided plan asks both sides to run eight joint drills on a schedule and
publish the results. None ran here. This slice runs the ones that touch only
AnalystOS's own surfaces, every day, from the existing practice job.

## Goal

`tools/drills.py` runs six drills against the live site and writes one page a day,
`site/drills/<YYYY-MM-DD>.json` (format `analystos-drills/1`), written once and never
rewritten, plus `site/drills/index.json`. Each drill states what it expected, what
it observed, and whether they matched. Exit 1 if any drill failed; the page is
written first, so a failure is public.

1. **empty-directory**: only the vendored files, copied into an empty folder, verify
   the live record (`vendor-shiplog.mjs verify`) and a conformance seal
   (`seal_verify.py`). Also checks the seal verifier fails closed when it cannot
   check a signature (`--require-authentic` with the signature check skipped).
2. **wrong-host**: apex and www for both domains answer as documented (analystos.dev
   serves at the apex; www.30eventures.com serves at www; the other host 308s to it).
3. **tamper**: one changed title in the live record fails `verify` naming that entry;
   one removed entry fails the checkpoint; every refusal case in our seal corpus is
   refused.
4. **rotate**: the live JWKS and the live seal-key file name the same key id, and a
   seal signed by another key is refused against the pinned key file.
5. **outage-is-not-absence**: an unreachable host reads as `unread`, a missing file as
   `absent`, and an empty record does not pass as verified.
6. **differential**: FlashyOS's live AAO corpus against our checker. Only the counts
   are published (agree, disagree); per-case detail about another party's checker is
   withheld until the owner decides on disclosure. An unreachable corpus is `unread`,
   not a failure.

Not yet runnable here, and listed on every page as such: **forge** (needs the other
side's documents; results about them stay private), **replay** (no payment path yet),
**restart** (no signer yet).

## Done when

- The practice workflow runs `tools/drills.py` daily and commits `site/drills/` under
  its existing bookkeeping subject; `smoke.py --deployed` and the freeze's mention
  scan treat the exact drill page shapes like the practice pages.
- `tests/test_drills.py` covers each drill's logic offline (no network) and is
  mutation-tested; a live run from this machine passes all six.
- Full suite OK; the freeze moves with a stated reason.
