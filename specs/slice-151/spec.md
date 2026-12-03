# Slice 151 - a person approves before an engagement runs

Owner-approved design (2026-12-03, `drafts-local/design-person-before-a-job-runs.md`
on the owner's machine): draft, approve, run, on `/api/v2` engagements only, with a
separate approver key only the owner holds, and drafts kept in Neon Postgres (owner's
choice of store, 2026-12-03). Today `POST /api/v2/engagements` makes the paid model
call at once for anyone holding the access code, and nothing a person does can stop it.

## Goal

1. **Draft.** `POST /api/v2/engagements` with `"approval": "required"` (always, for a
   role whose boundary is `approval-gated`) runs the same intake as a hire and, if
   the engagement would be taken on, stores a draft and answers `202`: draft id, its
   `draft_sha256`, the worst case, and an expiry (24 hours). No model call.
2. **Review.** `GET /api/v2/engagements/drafts/{id}` (approver key, or the access
   code) shows the draft and its digest.
3. **Approve.** `POST /api/v2/engagements/drafts/{id}/approve` with `X-Approver-Key`
   and `{"draft_sha256"}`. The digest must match the stored draft, so the person
   approves exactly what they reviewed. Atomic: only a `drafted`, unexpired draft
   becomes `approved`, once. The approver is the `person/<slug>` the key belongs to.
4. **Run.** `POST /api/v2/engagements/drafts/{id}/run` with the access code. Atomic
   and single-use: only an `approved`, unexpired draft becomes `running`. It runs the
   stored engagement under the stored budget, never one sent again, and its receipt
   carries `approval` (draft id, digest, approver, time).

**Approver keys** are configured as `ANALYSTOS_APPROVER_KEYS`, a JSON object of
`person/<slug>` to the sha256 of the key: the server holds no key. An approver key
equal to the access code is refused, and nothing in a request body can approve.

**Store:** `analystos/api_v2/drafts.py`, an in-memory store for tests and a Postgres
store (`DATABASE_URL`, which Vercel's Neon integration sets) with the same rules.
Every state change is one `UPDATE ... WHERE status = ... RETURNING`. With no
database configured, an approval-required request answers `503` and runs nothing.

## Done when

- The flow works end to end against the in-memory store, with a replayed model
  client: draft, review, approve, run, receipt with `approval`.
- Refused: run before approval; a second run; approval with a stale digest, an
  unknown key, the access code as key, or after expiry; a draft for an approval-gated
  role sent without approval; any of it with no store configured.
- The Postgres store passes the same contract tests when a test database URL is set
  (skipped otherwise; it cannot run here until the owner creates the Neon database).
- No new Vercel function (11 of 12); the dependency is pinned and recorded;
  mutation-tested; full suite OK.
