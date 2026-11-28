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

## Not in this slice

A JSON Schema library (the tests carry a small validator for the subset used);
any change to v1 or its OpenAPI.
