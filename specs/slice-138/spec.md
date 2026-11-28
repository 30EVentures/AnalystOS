# Slice 138 - one unit of work, and the invoice id that names it

Item C-FIN-4 of the AnalystOS x Flashy two-sided plan (25 Nov 2026), started at
the owner's request of 28 Nov. No price is set for anything, and this slice sets
none.

## Goal

Before anyone can pay for AnalystOS's work, payer and payee must agree what one
unit of it is, and name each unit so that it is paid at most once. The plan's
answer: per offered role, one verified deliverable for one engagement, named by
an invoice id derived from the engagement and never from a clock.

1. **The unit, stated where callers read.** `GET /api/v2/catalog` says what one
   unit of work is, beside its existing "Price: to be determined".
2. **The name, in every receipt that delivered.** A delivered receipt
   (Slice 133) carries `invoice_id: "engagement:<engagement id>:<role id>"`, the
   role being the one whose work was delivered. A receipt with nothing delivered
   carries `invoice_id: null`: there is nothing to invoice.
3. **Documented** in the hiring guide and the glossary, including what is not
   true yet: receipts are unsigned, so a payer cannot yet verify a unit offline
   under a pinned key, and a retried request is a new engagement with a new id.

## Done when

- [x] The catalog states the unit of work and still says no price is set.
- [x] A delivered receipt's `invoice_id` is `engagement:<id>:<role>` for the
  engagement and role it delivered; `not_verified` and `unavailable` receipts
  carry `null`; the receipt digest covers it.
- [x] Two hires never share an invoice id; the id has no time in it.
- [x] The hiring guide and the glossary describe the unit, the id, and the two
  limits above.
- [x] `python3 -m unittest discover -s tests` OK (apart from gaps for slices not
  yet on main); refresh, samples, studio chrome, site machine and Flashy fence
  checks clean.

## Not in this slice

Prices, invoices themselves, payment, signing receipts (waits on the owner's
decision about one key per purpose), and an idempotency key a caller can send so
that a retry reuses its engagement.
