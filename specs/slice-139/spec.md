# Slice 139 - an OpenAPI description of the hiring API

The hiring API (`/api/v2`) had only prose: the hiring guide and a line in
llms.txt. An agent that reads OpenAPI, which is how most agent frameworks load a
tool, could not learn how to preflight, hire, set a budget or read a receipt
without a person translating the guide. `/api/v1` has had OpenAPI since Slice 61.

## Goal

`GET /api/v2/openapi.json` serves an OpenAPI 3.1 description of every `/api/v2`
operation, and `GET /api/v2` a short machine-readable index (where everything is,
and the limits), like `/api/v1`'s; the API catalog's v2 entry anchors there. The
description covers the catalog, preflight, hiring (file and JSON modes, the receipt
headers) and this document. Every limit in it is read from the code that
enforces it (budget limits, body cap, receipt and preflight formats), and real
responses are checked against its schemas, so it cannot drift silently. It is
advertised where agents look: llms.txt, robots.txt (allowed), the sitemap, and a
second entry in `/.well-known/api-catalog` (RFC 9727) with the hiring guide as
its service-doc. The v1 entry is unchanged.

## Done when

- [x] Every `/api/v2` route and method is documented, and nothing else is.
- [x] The budget maxima and the body cap in the document equal the code's.
- [x] The catalog, preflight (ready and not), a hire in both modes, the
  receipt header, and the 400, 401, 413, 422 and 502 errors each fit the
  document's own schemas; a deliberately wrong value does not.
- [x] The document is served at `/api/v2/openapi.json` (and the bare path the
  Vercel rewrite lands on), with a door file and a rewrite; it is advertised in
  llms.txt, robots.txt, the sitemap and the API catalog; the hiring guide links it.
- [x] `python3 -m unittest discover -s tests` OK; refresh, samples, studio
  chrome, site machine and Flashy fence checks clean.

## Fix after merge (2026-11-30)

The merge (#118) failed every Vercel deploy: two new door files took the API
from 11 to 13 functions, and the Vercel plan allows 12 per deployment
[INFERENCE: the deploy logs were not read; the count matches]. Production kept
the last good build, so `/api/v2` and `/api/v2/openapi.json` were 404 and the
machine files stale. The PR's own preview deploy had failed too, and the PR was
called ready while that check was pending. The fix removes both doors and
rewrites the two paths onto the catalog's function (`?view=index`,
`?view=openapi`). A test now fails if the API exceeds 12 functions, and another
if any API rewrite lands on no function.

- [x] 11 functions; `/api/v2` and `/api/v2/openapi.json` served through the
  catalog's door; both guards in place; the PR's preview deploy succeeds before
  it is called ready.

## Not in this slice

A JSON Schema library (the tests carry a small validator for the subset used);
any change to v1 or its OpenAPI.
