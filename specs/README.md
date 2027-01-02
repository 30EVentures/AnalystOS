# Specs

One folder per slice: `specs/slice-N/spec.md` holds the goal, what is and is not
included, and the "Done when" checks, written before the code. This index lists
every slice number so a gap is visible rather than silent. Regenerate it with
`python3 tools/build_specs_index.py`.

**Known gaps.** Slices 35-39 were built without a spec of their own (the work is
recorded in git and in `docs/decisions.md`; see their rows). There is no Slice 14.
A test (`tests/test_specs_index.py`) keeps this list truthful: every existing
spec folder must appear below, and every slice without one must be marked.

| Slice | What | Spec |
|---|---|---|
| 1 | Repo skeleton + test harness | [spec](slice-1/spec.md) |
| 2 | L0: store one source, return its hash | [spec](slice-2/spec.md) |
| 3 | L0: retrieve a source by its hash | [spec](slice-3/spec.md) |
| 4 | L1: extract one table to structured data | [spec](slice-4/spec.md) |
| 5 | L2: answer one question with a citation | [spec](slice-5/spec.md) |
| 6 | L4: export one working-paper section with the citation trail | [spec](slice-6/spec.md) |
| 7 | the AAO manifest + a local check | [spec](slice-7/spec.md) |
| 8 | glue: one command runs the whole rush | [spec](slice-8/spec.md) |
| 9 | scaffold a job.json from a CSV | [spec](slice-9/spec.md) |
| 10 | write the section to a file automatically | [spec](slice-10/spec.md) |
| 11 | a one-page guide for analysts | [spec](slice-11/spec.md) |
| 12 | L2 computed metrics (growth %, ratio %) | [spec](slice-12/spec.md) |
| 13 | styled HTML output that auto-opens | [spec](slice-13/spec.md) |
| 14 | (no slice 14 - the roadmap goes from Slice 13 to Slice 15; an empty folder existed locally and was never in git) | none |
| 15 | harden for real-world data and executive-ready numbers | [spec](slice-15/spec.md) |
| 16 | L1: read a table from an Excel (.xlsx) sheet | [spec](slice-16/spec.md) |
| 17 | L1: read a table from a Word (.docx) document | [spec](slice-17/spec.md) |
| 18 | L1: read a table from a PowerPoint (.pptx) deck | [spec](slice-18/spec.md) |
| 19 | report templates, and closing two real gaps | [spec](slice-19/spec.md) |
| 20 | the API: `api/analyze.py` (Flask, on Vercel) | [spec](slice-20/spec.md) |
| 21 | the upload page on `site/` | [spec](slice-21/spec.md) |
| 22 | access gating (not public on day one) | [spec](slice-22/spec.md) |
| 23 | L1: PDF input, extraction + human confirm-before-cite step | [spec](slice-23/spec.md) |
| 24 | L4: real `.pdf` output (`reportlab`) | [spec](slice-24/spec.md) |
| 25 | universal upload: no hand-typed schema, every format treated the same | [spec](slice-25/spec.md) |
| 26 | narrated analysis: read any document, verify every number | [spec](slice-26/spec.md) |
| 27 | a second pass writes the narrative; verification stays untouched | [spec](slice-27/spec.md) |
| 28 | rich report rendering: charts, sections, a distinct outlook block | [spec](slice-28/spec.md) |
| 29 | L2 extraction contract: guarantee the comparisons, tag the horizon | [spec](slice-29/spec.md) |
| 30 | structured narrator, wired end to end | [spec](slice-30/spec.md) |
| 31 | horizon made visible in the rendered report | [spec](slice-31/spec.md) |
| 32 | dated events as a verified, structured fact | [spec](slice-32/spec.md) |
| 33 | verification that survives a real filing's tables and scale | [spec](slice-33/spec.md) |
| 34 | the output-token ceiling on a dense document | [spec](slice-34/spec.md) |
| 35 | L2 data for the v4 report: computed arithmetic and event milestones (commit `149ca4d`) | none - see `docs/decisions.md` and the commit |
| 36 | the v4 report renderer, all 8 reference patterns (commit `e3bae95`) | none - see the commit |
| 37 | Download PDF button via the browser's print dialog, on every report (commit `6c84b9d`) | none - see the commit |
| 38 | Gate 1 correctness checks and Gate 2 blind language pass (commits `815c6e6`, `c74f384`) | none - `docs/decisions.md` 2026-09-11 "Two mandatory quality gates" |
| 39 | growth_percent operand order made order-independent (commit `0ce4908`) | none - `docs/decisions.md` 2026-09-11 |
| 40 | repair instead of regenerate, for both quality gates | [spec](slice-40/spec.md) |
| 41 | per-IP rate limiting on the access-code endpoints | [spec](slice-41/spec.md) |
| 42 | in-code hard-stop budget on Anthropic API calls | [spec](slice-42/spec.md) |
| 43 | L0 encryption at rest + a retention/expiry policy | [spec](slice-43/spec.md) |
| 44 | one real table-parsing standard + footnote detection | [spec](slice-44/spec.md) |
| 45 | detect and correctly label GAAP vs. non-GAAP figures | [spec](slice-45/spec.md) |
| 46 | GAAP/non-GAAP table proof + legal boilerplate exclusion | [spec](slice-46/spec.md) |
| 47 | organic-vs-inorganic derived splits + code-owned chart type | [spec](slice-47/spec.md) |
| 48 | a real server-side PDF for the rich (v4) report | [spec](slice-48/spec.md) |
| 49 | Gate 2's full prose-quality rubric | [spec](slice-49/spec.md) |
| 50 | multi-column PDF reading order + image/OCR-derived facts | [spec](slice-50/spec.md) |
| 51 | a deliberate, real-money live-test suite | [spec](slice-51/spec.md) |
| 52 | a mandatory, deterministic "advanced" floor | [spec](slice-52/spec.md) |
| 53 | root cause: a fake, non-numeric placeholder | [spec](slice-53/spec.md) |
| 54 | the deterministic floor didn't recognize "Q3 FY2026" | [spec](slice-54/spec.md) |
| 55 | Gate 1 checks the relationships between numbers, not only the numbers | [spec](slice-55/spec.md) |
| 56 | the basis of a figure is shown wherever the figure is shown | [spec](slice-56/spec.md) |
| 57 | public claims match what the code does | [spec](slice-57/spec.md) |
| 58 | an AAO checker that follows the published schema, with rule codes | [spec](slice-58/spec.md) |
| 59 | AnalystOS publishes who it is (mesh identity files) | [spec](slice-59/spec.md) |
| 60 | seal every narrated report so a stranger can re-verify it | [spec](slice-60/spec.md) |
| 61 | an API an agent can call: analyses, sealed reports, verification | [spec](slice-61/spec.md) |
| 62 | navigable by machines; documentation brought up to date | [spec](slice-62/spec.md) |
| 63 | reports go to the reader's own Downloads, not to a server | [spec](slice-63/spec.md) |
| 64 | displayed figures round half up (roadmap Q1) | [spec](slice-64/spec.md) |
| 65 | an honest spec record (roadmap Q2) | [spec](slice-65/spec.md) |
| 66 | the standalone verifier checks each quote's value against its citation (roadmap Q3) | [spec](slice-66/spec.md) |
| 67 | a live-suite PASS means the report was good, not that nothing raised (roadmap Q4) | [spec](slice-67/spec.md) |
| 68 | a post-deploy smoke script (roadmap Q5) | [spec](slice-68/spec.md) |
| 69 | the homepage's test and spec counts are generated, not typed (roadmap Q6) | [spec](slice-69/spec.md) |
| 70 | the model is one setting, and every report says which one made it (roadmap Q7) | [spec](slice-70/spec.md) |
| 71 | cleanup pass (roadmap Q8) | [spec](slice-71/spec.md) |
| 72 | the evidence store says out loud when it uses the public key (roadmap Q9) | [spec](slice-72/spec.md) |
| 73 | a human review, recorded (agent-native queue, item 1 of 3) | [spec](slice-73/spec.md) |
| 74 | async analysis jobs (agent-native queue, item 2 of 3) | [spec](slice-74/spec.md) |
| 75 | citation matching stops accepting a number inside a bigger one | [spec](slice-75/spec.md) |
| 76 | a published schema for a sealed report's facts (agent-native queue, item 3 of 3) | [spec](slice-76/spec.md) |
| 77 | a non-Python checker for a seal's facts | [spec](slice-77/spec.md) |
| 78 | the 30E Ventures studio bar and footer on the public site | [spec](slice-78/spec.md) |
| 79 | the homepage credits 30E Ventures, not an individual | [spec](slice-79/spec.md) |
| 80 | one public identity: 30E Ventures, and its own email | [spec](slice-80/spec.md) |
| 81 | an upload's filename never decides where it is saved | [spec](slice-81/spec.md) |
| 82 | text from a document or a caller never reads as an instruction to the narrator | [spec](slice-82/spec.md) |
| 83 | the signed seal says which model, which caller and which code made the report | [spec](slice-83/spec.md) |
| 84 | the audit log is a hash chain, signed with the seal key | [spec](slice-84/spec.md) |
| 85 | a PDF cannot cost unbounded model calls or quadratic extraction time | [spec](slice-85/spec.md) |
| 86 | a public key a stranger can pin, and the means to publish it safely (hardening plan item A2) | [spec](slice-86/spec.md) |
| 87 | a refusal-first conformance corpus for seal and audit-log verification (Flashy integration J1) | [spec](slice-87/spec.md) |
| 88 | a test that the site's machine-readable surface agrees with itself (Flashy integration J2) | [spec](slice-88/spec.md) |
| 89 | a deployed-bytes check: are the live files the repository's files? (Flashy integration J3) | [spec](slice-89/spec.md) |
| 90 | pin the key out of band, never see the seed, and never mistake "no check failed" for "authentic" | [spec](slice-90/spec.md) |
| 91 | the homepage's machine-discovery links work from every domain that serves it | [spec](slice-91/spec.md) |
| 92 | hardening: a size cap before the paid call, no upload text in the audit log, a logged verifier fault | [spec](slice-92/spec.md) |
| 93 | audit lines are strict JSON, and the conformance corpus covers non-finite numbers | [spec](slice-93/spec.md) |
| 94 | the handshake declares the charter's role names | [spec](slice-94/spec.md) |
| 95 | draft and validate the seven-role team charter | [spec](slice-95/spec.md) |
| 96 | a measures/1 document, computed from the real audit log | [spec](slice-96/spec.md) |
| 97 | a playbook for the document-analysis offer, and acceptance as a check | [spec](slice-97/spec.md) |
| 98 | a defined/1 vocabulary fragment for AnalystOS's own terms | [spec](slice-98/spec.md) |
| 99 | adopt shipped/1 and devlog/1 for real, with @flashyos/shiplog@0.2.0 | [spec](slice-99/spec.md) |
| 100 | AnalystOS's own MCP server, with fenced untrusted text | [spec](slice-100/spec.md) |
| 101 | the findings-register schema, validator and generator | [spec](slice-101/spec.md) |
| 102 | prepared live-API scripts, never executed | [spec](slice-102/spec.md) |
| 103 | a bare scaled-table number is stored at its real size, not as-is | [spec](slice-103/spec.md) |
| 104 | prepared, not executed: decision records on FlashyOS's governance feed | [spec](slice-104/spec.md) |
| 105 | the coordination role's accept/assign/schedule/escalate, honestly | [spec](slice-105/spec.md) |
| 106 | the public devlog, with a real privacy leak found and closed before it shipped | [spec](slice-106/spec.md) |
| 107 | the Flashy fence: freeze the FlashyOS integration before the rebuild | [spec](slice-107/spec.md) |
| 108 | the role catalog: 73 entry-level jobs, every one honestly "planned" | [spec](slice-108/spec.md) |
| 109 | engagement intake: a problem in, a scoped engagement out | [spec](slice-109/spec.md) |
| 110 | close the engagement gate's bypasses (review of Slice 109) | [spec](slice-110/spec.md) |
| 111 | the homepage's test and spec figures say what they actually count | [spec](slice-111/spec.md) |
| 112 | the consulting skill: a scoped engagement in, a verified deck spec out | [spec](slice-112/spec.md) |
| 113 | the deck renderer: a verified deck spec in, a PowerPoint file out | [spec](slice-113/spec.md) |
| 114 | charts and a "so what" on every finding | [spec](slice-114/spec.md) |
| 115 | make "every number is traced" true (review of Slices 112-114) | [spec](slice-115/spec.md) |
| 116 | code writes every number; the model only points at figures | [spec](slice-116/spec.md) |
| 117 | every role on the verified pipeline, each family with a worked example | [spec](slice-117/spec.md) |
| 118 | the website: hire any of the 73 roles | [spec](slice-118/spec.md) |
| 119 | survive the live model's natural writing (first paid test failed) | [spec](slice-119/spec.md) |
| 120 | close the release review of PR #100 before the second paid test | [spec](slice-120/spec.md) |
| 121 | problem messages that say where (second paid test) | [spec](slice-121/spec.md) |
| 122 | a short homepage: specialist work, ready when you need it | [spec](slice-122/spec.md) |
| 123 | role-specific output formats, phase 1: memo and workbook | [spec](slice-123/spec.md) |
| 124 | wire the role formats into hiring and the homepage | [spec](slice-124/spec.md) |
| 125 | deck quality: what a board reader caught in the first live deck | [spec](slice-125/spec.md) |
| 126 | role-written work products (phase 2), framework | [spec](slice-126/spec.md) |
| 127 | realistic worked examples for every work kind (phase 2 loop) | [spec](slice-127/spec.md) |
| 128 | per-role samples in the homepage role explorer | [spec](slice-128/spec.md) |
| 129 | every role has a worked example and a sample of its own | [spec](slice-129/spec.md) |
| 130 | dropdown navigation, the AnalystOS footer, an institutional look, a glossary | [spec](slice-130/spec.md) |
| 131 | correct the record once, then serve it where Flashy reads it | [spec](slice-131/spec.md) |
| 132 | signing keys as a JWKS, two mesh mistakes made impossible, and the charter differential | [spec](slice-132/spec.md) |
| 133 | metered hiring: a budget that only narrows, usage, and a receipt | [spec](slice-133/spec.md) |
| 134 | the public record refreshes itself after every merge | [spec](slice-134/spec.md) |
| 135 | preflight: check a hire before spending anything | [spec](slice-135/spec.md) |
| 136 | the record refresh always deploys last | [spec](slice-136/spec.md) |
| 137 | verify flashyID from Python, and a nightly canary on its keys | [spec](slice-137/spec.md) |
| 138 | one unit of work, and the invoice id that names it | [spec](slice-138/spec.md) |
| 139 | an OpenAPI description of the hiring API | [spec](slice-139/spec.md) |
| 140 | daily practice pages, and a witness of FlashyOS's Daily Office | [spec](slice-140/spec.md) |
| 141 | FlashyOS's term map, locked, and "the agentic internet" cited | [spec](slice-141/spec.md) |
| 142 | one owner per term: the AnalystOS glossary cites the studio's | [spec](slice-142/spec.md) |
| 143 | the Flashy plan's 74 items, tracked in the roadmap | [spec](slice-143/spec.md) |
| 144 | a seal names the agent that made it and the person who answers for it | [spec](slice-144/spec.md) |
| 145 | daily drills: try to break our own public surfaces | [spec](slice-145/spec.md) |
| 146 | a watcher that says when a Flashy fix has landed | [spec](slice-146/spec.md) |
| 147 | each record entry links to its proof on Flashy's log | [spec](slice-147/spec.md) |
| 148 | AnalystOS and 30E Ventures each root their own agents | [spec](slice-148/spec.md) |
| 149 | Flashy's signed invoice and receipt, ported to Python | [spec](slice-149/spec.md) |
| 150 | the tracker after Slices 144 to 149 went live | [spec](slice-150/spec.md) |
| 151 | a person approves before an engagement runs | [spec](slice-151/spec.md) |
| 152 | approval before a job runs is live | [spec](slice-152/spec.md) |
| 153 | the invoice and receipt port matches Flashy's current release | [spec](slice-153/spec.md) |
| 154 | a usage ledger per engagement, with refunds as reversals | [spec](slice-154/spec.md) |
| 155 | the usage ledger is live; compute/1 waits on Flashy | [spec](slice-155/spec.md) |
| 156 | AnalystOS witnesses Flashy's log head | [spec](slice-156/spec.md) |
| 157 | institutional output | [spec](slice-157/spec.md) |
| 158 | the final report keeps what is missing, and its units | [spec](slice-158/spec.md) |
| 159 | a number with its unit attached is read whole | [spec](slice-159/spec.md) |
| 160 | every number and unit is read, and shown, as the document prints it | [spec](slice-160/spec.md) |
| 161 | a number is credited to the product the document gives it for | [spec](slice-161/spec.md) |
| 162 | names that appear only in ordinary sentences | [spec](slice-162/spec.md) |
| 163 | a number the document gives to "one" of two products is marked unclear | [spec](slice-163/spec.md) |
| 164 | a length is not millions | [spec](slice-164/spec.md) |
| 165 | the consulting pack reads a length as a length | [spec](slice-165/spec.md) |
