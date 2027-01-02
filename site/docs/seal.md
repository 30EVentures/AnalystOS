# The AnalystOS seal

A seal lets someone who did not run AnalystOS check a delivered report without
trusting AnalystOS. It is a JSON bundle; checking it needs only
`analystos/l4/seal_verify.py` (Python standard library, plus `cryptography`
for the signature) or your own port of the ten rules below.

```
python3 -m analystos.l4.seal_verify bundle.json \
    [--public-key <base64url ed25519 key you trust>] \
    [--text extracted.txt]
```

Exit `0` if no check failed, `1` if one did, `2` for unreadable input. Output
is JSON: `{"ok", "authentic", "content_checked", "checks": [{"name","status","detail"}]}`,
each status `pass`, `fail` or `skipped`.

## What each level means

| Flag | True when | It does **not** mean |
|---|---|---|
| `ok` | No check failed: the bundle is internally consistent. | The report is right, or that AnalystOS made it. |
| `authentic` | `ok`, and the Ed25519 signature verifies under a public key **you supplied**. | A key that came inside the bundle proves nothing: anyone can sign with their own key and include it. |
| `content_checked` | `ok`, and with the extracted text: it is the sealed text, every citation is in it, every number equals a number its citation spells, every calculation recomputes. | That the *choice* of figures is good. |

The `checks` list, in order (each `pass`, `fail` or `skipped`):

| Check | Needs the text? | What it proves |
|---|---|---|
| `structure` | no | it is an `analystos-seal/1` bundle with at least one fact, every required payload field (any accountability field present is a string or null), no raw JSON numbers, and a `signature` that is an object or null |
| `fact_hashes` | no | every fact hashes to its recorded hash; no duplicate keys |
| `merkle_root` | no | the facts make the signed root; `entries` is right |
| `report_hash` | no | the report is the one that was sealed (or there is none) |
| `report_refs` | no | every fact the report cites was sealed |
| `signature` | no | Ed25519 over the payload; `pass` only under a key you pinned |
| `source_text_hash` | yes | the supplied text is the sealed text |
| `citations_in_text` | yes | every citation is in the text |
| `values_match_citations` | yes | every quote value and calculation operand equals a number its citation spells |
| `calculations` | yes | every calculation recomputes from its operands |

An unsigned bundle (no `ANALYSTOS_SEAL_KEY` when it was made) is `ok` but never
`authentic`. AnalystOS never signs with a built-in default key.

## Bundle format (`analystos-seal/1`)

```json
{
  "format": "analystos-seal/1",
  "payload": {
    "version": 1, "org": "analystos", "entries": 2,
    "created": "2026-09-25T00:00:00Z",
    "nonce": "<16 hex chars, random per seal>",
    "root": "<hex sha256 Merkle root>",
    "source_sha256": "<sha256 of the uploaded file's bytes>",
    "text_sha256": "<sha256 of the UTF-8 extracted text the facts were verified against>",
    "report_sha256": "<sha256 of canonical(report)> or null",
    "tier": "written | deterministic | plain",
    "model_id": "<the model the run asked, e.g. claude-sonnet-5> or null",
    "caller_id": "<the API-key name, \"(cli)\", \"(legacy-access-code)\"> or null",
    "code_version": "<deployed commit id or version label> or null",
    "acting_agent": "agent:analystos/evidence or null",
    "accountable": "person/30e-founder or null"
  },
  "facts":  [ { "key": "fact/000000", "record": { ... }, "hash": "<hex>" } ],
  "report": { ... } or null,
  "signature": { "alg": "ed25519", "sig": "<base64url>", "public_key": "<base64url>", "key_id": "<16 hex>" } or null
}
```

`nonce` makes every seal's payload (and therefore the report id, `sha256(canonical(payload))`) unique even for identical content in the same second. `tier` is inside the signed payload so a fallback report cannot be relabelled
as a written one. `source_sha256` is the same SHA-256 the evidence store names
files by.

`model_id`, `caller_id` and `code_version` (Slice 83) say who and what produced the
report, inside the signed payload so a signed seal cannot be relabelled after the fact:

- `model_id` is the model id the run asked for (`ANALYSTOS_MODEL`, read when the run
  finished; the same value the audit log records). It is the *requested* id, not a
  statement from the model provider.
- `caller_id` is the `/api/v1` API-key **name** that made the run (an operator-chosen
  label, never the key). Runs outside `/api/v1` carry `"(cli)"` or
  `"(legacy-access-code)"`; those contain parentheses, which no key name can, so they
  never collide with a real caller. `null` means the sealer did not say.
- `code_version` is the deployed code's commit id or label, taken from the deployment's
  environment (`ANALYSTOS_CODE_VERSION`, else Vercel's `VERCEL_GIT_COMMIT_SHA`), never
  looked up at request time. `null` means the deployment does not say.

**Compatibility.** These three fields are an additive change to `analystos-seal/1`, with
no version bump. They are optional: a seal made before Slice 83 lacks them and still
verifies, and a verifier that ignores unknown payload fields (as `seal_verify.py` always
did) verifies a new seal unchanged, because the signature covers the whole payload
including them. A *strict* port that rejected unknown payload keys would reject new
seals; ports should ignore unknown payload fields, and may check that each of these
three, when present, is a non-empty string (at most 128 characters) or `null`. As with
every field here, a field is only as trustworthy as the key that signed it: unsigned
seals carry them unauthenticated.

`acting_agent` and `accountable` (Slice 144) say which AnalystOS agent sealed the
report and who answers for it, so a reader, human or agent, can tell an agent's act
from its operator's without asking either:

- `acting_agent` is `agent:<org>/<role>`, the holder form flashyID and the FlashyOS
  platform use. AnalystOS seals as `agent:analystos/evidence`: the charter role whose
  capabilities include `seal` (`/.well-known/flashyos-charter.json`).
- `accountable` is `person/<slug>` or `org/<slug>`: the party that answers for the
  seal. AnalystOS names `person/30e-founder`, the person its public record and the
  studio's `/.well-known/directory.json` name as accountable.

Same compatibility as above: both are optional, a seal made before Slice 144 lacks
them and still verifies, and ports should ignore them if unknown. A verifier that
checks them refuses a value of the wrong shape. They name a role and a party; they do
not prove that the FlashyOS mesh has bound an agent to that role, which a reader
checks there.

## Fact records

`facts[].record` is one of four shapes, discriminated by `type`. Numbers are
already strings (rule 1). The machine-readable definition is the `SealFact`
schema in `https://analystos.dev/api/v1/openapi.json`
(`components.schemas.SealFact`, JSON Schema 2020-12 keywords); validate a
bundle's facts against it before running the ten rules. It checks **shape
only**: a record can fit it and still fail every content check.

| `type` | Required | Also present |
|---|---|---|
| `quote` | `citation` | `value` (numeric string, must equal a number `citation` spells), `sentence` with one `{value}`, `text` when there is no value, `label`, `format`, `display` |
| `computed` | `operation`, `value`, `operands`, `total`, `citation` (array) | `sentence`, `label`, `format`, `display`. `operation` is one of `sum average ratio growth_percent percent_of_total difference remainder`; `citation[i]` is operand `i`; `total` is null except for `percent_of_total` |
| `event` | `what`, `citation` (equals `what`) | `date`, `status`, `next_step`, `milestones` (`{date, detail}` list); each part is a substring of the document |
| `prose` | `text` | none of its own; it carries no figure |

Every type may also carry `horizon` (`reported`, `guidance`, `projected`) and
`gaap_status` (`gaap`, `non_gaap`, `n/a`). "Required" is what a verifier
reads; unknown extra properties are allowed and ignored.

## The ten rules

1. **Normalize.** In every `record` and in `report`, each JSON number is
   written as a string (`repr` of a float, `str` of an int). Booleans, null,
   strings, arrays and objects stay. This is why no verifier has to agree with
   another about how to print a float. **A verifier rejects a bundle** (a
   `structure` failure) in which any `record`, the `report`, or any `payload`
   field other than `version` and `entries` contains a JSON number. Those two
   are the only numbers in a bundle and must be integers: `1`, not `1.0`.
2. **Canonical JSON.** Keys sorted at every level, separators `,` and `:` with
   no whitespace, UTF-8, non-ASCII characters not escaped.
3. **Fact hash.** `sha256(canonical(record))`, lowercase hex.
4. **Leaf.** `sha256(0x00 || utf8(key + "\0" + fact_hash))`.
5. **Node.** `sha256(0x01 || left_bytes || right_bytes)` over the 32 raw bytes.
6. **Root.** Sort leaves by `key`; pair neighbours left to right; an odd node
   at the end of a level is promoted unchanged; repeat until one is left.
   `entries` is the number of facts. (This is the construction in Flashy's own
   published provenance code, `flashyos-wdk` `provenance.ts`.)
7. **Report hash.** `sha256(canonical(report))`, or `null` with no report
   (the plain tier). A report that cites `{{N}}`, or `fact_index` /
   `value_fact` / `delta_fact` N, must cite a sealed fact (`N < entries`).
8. **Signature.** Ed25519 over `canonical(payload)`, base64url without padding.
9. **Text.** `text_sha256` must equal `sha256(utf8(extracted_text))`.
10. **Content.** With the text, fold both text and each citation
    (lowercase; `–`, `—`, `−` to `-`; drop `$` and `|`; remove a thousands
    comma between digits; collapse whitespace). A citation passes if the folded
    citation, or the folded citation with one trailing scale word
    (`thousand million billion bn mm k m b`) removed, occurs in the folded text
    **as a whole number**: if it starts with a digit, no ASCII digit, and no `.`
    or `,` that follows a digit, may come immediately before it; if it ends with
    a digit, no digit, and no `.` or `,` that is followed by a digit, may come
    immediately after it. A full stop or comma that merely ends a sentence or
    separates a list does not count. If one occurrence fails this test, later
    occurrences are tried. **Values:** read every
    number a citation spells (optional `(` or `-` makes it negative; optional `$`;
    digits with commas and a decimal point; an optional size word multiplies it:
    `k thousand`, `lakh`, `m mm mn mln mio million`, `crore`, `b bn bln mrd billion`,
    `tn trn trillion`, each spelled-out one also in the plural). A number is read whole or not at all: if
    a letter of any alphabet touches its last digit, it is read only when the
    letters are a scale word, or a unit or currency code on the list below this
    section (`200g`, `12.5x`, `25bps`). So `2024E` gives no number, and
    never `202`. The section below gives the exceptions: money, a declared
    scale, and short units, and the next one how sizes are found. The document's *declared scale* is the
    largest a heading in the text declares, else 1. A quote's `value`, and each
    calculation operand's value (`citation[i]` is operand `i`; a `percent_of_total`
    total is the citation after the operands), must equal one of those numbers at the
    size it has in the text: as printed for a percentage, a per-share figure or a count,
    times the declared scale for an amount, times the size word the text prints after it. A `computed` fact then passes if its
    operation recomputes from its `operands`: `sum`; `difference` and `remainder` =
    first minus the rest; `average`; `ratio` = first / second; `growth_percent` =
    (second - first) / first x 100 (either operand order); `percent_of_total` =
    operand / total x 100 - within relative 1e-9.

### Units and codes that may touch a number (rule 10)

Any case, except that `h` must be lower case. `x` may be followed by a digit
(`200x100`); nothing else may. A currency code gives no number when a scale word
follows it (`450EUR million`, `450EUR Mio`). `min` is not listed, because `45m in 2023` often
loses its space.

<!-- attached units -->
`g gm gms gram grams kg kgs mg mcg µg μg lb lbs oz s sec secs ms mins h hr hrs
hour hours d day days wk wks yr yrs cm km kms nm µm μm in inch inches ft yd mi
miles sqm sqft ha l ml cl dl gal bbl w mw kw gw wh kwh mwh gwh twh j kj mj
kcal cal hp v mv kv ma mah ah n kn pa kpa mpa psi hz khz mhz ghz kb mb gb tb
kbps mbps gbps db dba lm rpm mph kph kmh ppm px fps dpi x fold bp bps pp ppt
pt pts pct percent usd eur gbp cad aud chf jpy 円 元 원`
<!-- attached units -->

- *Rates* are `x fold bp bps pp ppt pt pts pct percent`.
- *Money:* a listed unit that is not a rate gives no number when a currency comes
  right before the number: a sign (`$ € £ ¥ ₹ ₩ ₽ ₺ ₪ ₫ ₱ ฿`), `Rs`, or one of
  `USD EUR GBP CAD AUD CHF JPY INR SEK NOK DKK CNY RMB HKD SGD NZD BRL MXN ZAR KRW`
  in capitals. If the text prints a number that way, the same digits with a unit
  touching them give no number in a citation that leaves the currency out.
- *Declared scale:* where the text declares one, only a rate or a currency code may touch a number. In
  `1,842d` and `1,842in 2023` the letters are a footnote or the next word.
- *Footnote marks:* superscript letters and digits, and circled numbers, do not count as letters.
- *`m`, `mm`, `K` and `b`* may be lengths, kelvin, karat or bits: see "Short units" below.

### How a size is found (rule 10, since Slice 160)

- *A size word* may touch the number, follow a space, follow a hyphen if it is spelled out
  (`$200-million`), or follow the closing bracket of a negative (`(200) million`). `T`, `t`, `Cr`,
  `lac(s)`, `mil` and `bil` are sizes only after a currency, and `L` only after rupees; otherwise a number before one is not read, except
  tonnes (`t`) and litres (`L`). Two words multiply (`hundred million`, `lakh crore`), and `milliard` is a billion.
- *A size joined to a currency code* counts, before or after the number: `MSEK 412`, `12.5 MEUR`, `EURm 412`, and `TEUR 450`,
  where `T` is thousand.
- *A range* shares its size: in `$200 to $250 million`, `1.2-1.4bn` and `between $5 and $6bn` both
  numbers have it. If the first number is the larger, it is not read.
- *A sign* is a hyphen or `−` touching the number or its currency, unless a letter, digit, `%` or `)` comes before it (`10-20` is a
  range); with a space after it, only at the start of a table cell. An en dash counts at the start of a cell or after a word. Brackets
  make a number negative only if they close right after it and its size or `%`; and if a size word is inside them, only at the start of a cell or a
  line or after a word such as `of` or `was`, so `RMB 27.7 billion (US$3.8 billion)` is not below zero.
- *Not read,* because they can be misread: a comma that does not separate groups (`12,5`), a second
  separator (`1.234,56`, `1.2.3`), an apostrophe group (`1'234`), and groups split by a no-break or thin space, or by a
  space when a size word follows (`NOK 1 234 million`); fractions (`5 1/8%`) and powers (`5 x 10^8`). A quote of only
  such a number's digits is not read either.
- *Not certain:* a short unit with no evidence, or with both kinds (see "Short units"); an amount with a `$` of seven or
  more digits, or of five ending in `000`, under a scale of millions; `6.118` where the text writes thousands with a full stop, or declares thousands; and any bare amount if a heading names a size in words not listed here.
- *`negative $12 million`* and `was minus $12 million` are below zero.
- *A heading* declares a size as: `in [currency] thousands/millions/billions/trillions/crore/lakhs`; `in 000s`;
  `in million euros`; `millions of [currency]`; a currency sign and a short size with no number (`£m`, `$'000`); or,
  alone in brackets, a cell or a line, a currency and a size (`(NOK million)`) or a plural size (`(millions)`); a currency, `in` and a size
  (`$ in MM`); a joined code (`MSEK`, `USDm`, `TEUR`); `(000s omitted)`; `Unit: million yen`; and with a count, `(100 million yen)`, `in hundreds of
  millions of yen`, `NOK 1,000` in a table's corner or in brackets on a line of its own.
- *A table's headings* are all its rows above the first with a figure in it, dates and periods aside.
- *A row* that declares its own size (`Revenue (£m) | 200`) uses that one.
- *A citation that stops before the size word* has the text's size: `Revenue: 50` from `Revenue: 50 million`
  is 50 million. Where the text prints the same digits both with and without a size word, either is supported.

### Short units that are also sizes (rule 10, since Slice 164)

`mm` and `m` are million in finance and a length on a label; `K` is also kelvin and karat, and `b` bits. Each number printed
with one is judged where the text prints it, never by the citation, and by words attached to it: a word of length that is only near it
proves nothing. A money word counts anywhere in the number's own clause or heading, so `the fee rises once excavation passes 6m` is still read as a size. The word lists and patterns are in `seal_verify.py`, from `LENGTH_NAMES` on, and are part of this rule. The first of these that applies decides:

1. *A size:* a currency beside it (`$5 mm`, `5mm EUR`), or the plural of a counted thing right after it (`2.1m users`). Not certain where
   that thing is itself metres long: `6 m centres`, `18 m vessels`.
2. *As printed,* where it is marked as a length: after it `long`, `wide`, `tall`, `high`, `deep`, `thick`, `in diameter`, `above sea level`, `x 3 m`, or a thing
   with a length, if no other noun follows (`3 m cable`, `600 m of rope`, not `4 m wire transfers`); or before it, joined by words such as `of`, `is` or `:`, one of the names listed here; or such a name
   at the end of its row or column heading. Where its clause or heading also speaks of money or trade (`price`, `won`, `Partners`, `2026`), it is not certain.
   An `m` touching its number is how millions are written, so there `long`, `high` and the like count only if no noun or a thing with a length follows, only a few
   things count (`10m hose`, not `26m panel`), and a name that firms also carry does not (`Altitude | 12m`): otherwise it is not certain.
3. *As printed:* an area or speed (`120 m²`, `5 m/s`) in a text without money words; and a thing as a label (`Rope: 60 m`, `Depth: 90 mm`) in such a text, if it
   also prints a weight or a plain length.
4. *A size:* a money word in its clause or heading, or a counted thing that leads up to it (`Downloads: 5m`, `users in Europe hit 12m`).
   Not certain instead if a word of length is there (an `m` or `mm` touching its number still is a size, unless the label ends in one: `Cash drawer depth: 415mm`), if the number
   belongs to one thing that is no sum (`the loan paid for a 28m yacht`), if any other noun follows an `mm` or a spaced `m` (`sales of 20 mm pavers`), if a place does (`60m down`), or if it is the size of a thing (`a viaduct of 340m`) or a limit (`beyond 50m`).
5. *As printed:* any other `mm` with no word after it, in a text without money words that prints a plain length in `mm` and no `mm` that is a size.
6. Otherwise not certain. Where the text declares a scale, `mm` and `b` touching their number are still sizes if nothing else is said, and a length is not certain.

A capital `M` is a million unless rule 2 applies or a word of length is near it. `K` is a thousand, as printed after `Colour temperature:`, and not certain where it may be kelvin, karat or
a name (`3000K` beside `lamp`, `18K` beside `gold`, `4K video`, `401K`), nor, without money or a count, for a round hundred from 1,800 to 10,000 (`Fixture, 4000K`) or a `K` with a space before it (`77 K`). `b` is a size with a count or a money word, and `B` always is, except beside words such as `packet` or `memory`.
A number taken as printed supports only the value of its digits, and nothing if the citation adds a `$` the text does not print, or a size word.
Where one text prints the same digits both ways, the citation's own place decides; if it fits both, it is not certain.
*Not certain* means the analyzer leaves the number out. This verifier still supports it at its size, as before, so that earlier seals hold: a seal made by hand
with 18,000,000 for `The frontage is 18 m` passes here. A number this rule takes *as printed* does not support its size, so an earlier seal of a length as millions fails.

<!-- length names -->
`length`, `width`, `height`, `breadth`, `diameter`, `radius`, `circumference`, `perimeter`, `wingspan`, `wheelbase`, `dimensions`, `thickness`,
`altitude`, `elevation`, `wavelength`, `rainfall`, `snowfall`, `hydrostatic head`, `water column`, `waterproof rating`, `waterproof`,
`water resistance`, `water resistant`, `water resist`
<!-- length names -->

A record may also carry `shown_as` and `inputs_shown_as`: the unit the report printed. They are sealed with
the record but no rule above checks them.

### Worked vector

Two facts, keys `fact/000000` and `fact/000001`:

| key | canonical record | fact hash |
|---|---|---|
| `fact/000000` | `{"text":"Momentum continued.","type":"prose"}` | `86c4578bbaddfca5459cf5c8f86be65c3eb6aa12153a57749b74f8c5180a7c0b` |
| `fact/000001` | `{"citation":"$498.0 million","label":"Revenue","type":"quote","value":"498000000.0"}` | `94e5d1320d014c7eaf7e500190415425449d075fd49b37b7e367543685b23d3a` |

Leaves: `788741d444405b11399adb37f76b01291428567136aec8909efac24a210dfe3a` and
`289899dacf126d005f2d43c47230b956fc51549a4910d369fbe01853c89f5970`.
Root: `7093b80cc076808b59c1500f0cc425003408f757add4afad1963e40c8e044747`.
If your port does not reproduce that root, it is not the same seal.

## Making one

- The CLI (`python3 -m analystos <job-dir>`) writes `section.seal.json` next to
  `section.html` for every narrated run.
- From Python: `build_report(path, ..., trace=t)` then
  `analystos.l4.seal.build_bundle(t, signing_key=...)`.
- Signing: `python3 -m analystos.l4.seal keygen` prints a new key pair once and
  stores nothing. Put the secret line in `ANALYSTOS_SEAL_KEY` and publish the public
  half as described in "The published public key" below. A malformed key is an
  error, not a silent downgrade to unsigned.

## The published public key

A signature only counts under a key you obtained **independently of the seal**
(a key inside the bundle proves nothing). When signing is on, AnalystOS publishes
its public key at

    https://analystos.dev/.well-known/analystos-seal-key.json

and **until that file exists, seals are unsigned and cannot be authenticated by
anyone**. (The file is added by an operator, not by the code; see "Turning it on".)

```json
{
  "format": "analystos-seal-key/1",
  "keys": [
    {"added": "2026-10-02", "algorithm": "ed25519", "key_id": "<16 hex>",
     "public_key": "<base64url, 43 chars>", "status": "active"}
  ],
  "org": "analystos",
  "seal_spec": "https://analystos.dev/docs/seal.md"
}
```

Rules a reader (or a port) should enforce: `format` is exactly `analystos-seal-key/1`;
`public_key` is the canonical unpadded base64url of 32 bytes; `key_id` is the first
16 hex characters of `sha256(those 32 bytes)` and equals the `key_id` in a seal's
`signature` block; ids are unique; at least one key is `active`; the file never
contains a private key (`validate_key_file` rejects fields named `private_key`,
`seed`, `secret` and similar). Unknown extra fields are ignored.

Verify a seal against it:

```
curl -sO https://analystos.dev/.well-known/analystos-seal-key.json
python3 -m analystos.l4.seal_verify section.seal.json --key-file analystos-seal-key.json \
    --expect-key-id <the key_id you recorded out of band> --require-authentic [--text extracted.txt]
```

The key is selected by the seal's `key_id`. A seal whose key is **not in the file**,
a seal from another `org`, and an invalid file are all **failures** (`key_file` check),
never a silent check without a pinned key. An unsigned seal cannot be authentic.

- `--expect-key-id ID` (16 lowercase hex characters, only with `--key-file`) is the pin you
  recorded out of band: the seal must be signed by exactly that key and the file must list
  it, or the `key_file` check fails. A seal can *name* any `key_id` (the field is not signed),
  so naming the pinned id proves nothing by itself; the listed key with that id still has to
  verify the signature. A malformed id is a usage error (exit 2).
- `--require-authentic` makes the exit status non-zero unless the seal is authentic.
  **Exit status 0 does not mean authentic**: it means no check failed. An unsigned seal, a seal
  with no pinned key, and a run where the `cryptography` package is missing all exit 0 with
  `authentic` false. Read `authentic` in the JSON, or pass this flag in any script that depends on it.

**What this does and does not give you.** The file is trusted exactly as far as a TLS
connection to analystos.dev is: whoever controls the site can publish a different key.
For more than that, record the `key_id` out of band when you first adopt AnalystOS and
pass it as `--expect-key-id`. Get it through at least two channels that do not share a host
(for example a message from the owner, a signed git tag in the repository, and a page on a
different website) and proceed only if they agree. Pin the full public key with `--public-key`
for the strongest check; the key file's advantage is that rotation does not need a new pin
distributed, only a new `key_id`.
**Rotation** adds a new `active` key and marks the old one `retired` (old seals keep
verifying). **Revocation is removal**: delete a compromised key from the file and its
seals stop being authentic.

### Turning it on (an operator's steps)

Nothing in the repository does this for you, and nothing here ever needs a private key
in a file, a chat or git.

1. In a terminal window of your own: `python3 -m analystos.l4.seal keygen`. Do **not** do this in a
   terminal an AI assistant can read (for instance the Claude app's built-in terminal panel), under
   screen sharing or recording, or in a session that is being logged. `keygen` prints the **private**
   seed (`ANALYSTOS_SEAL_KEY=...`) once and stores nothing. Put it straight into your host's secret
   store (Vercel: Project Settings, Environment Variables, **Production only** and marked sensitive,
   `ANALYSTOS_SEAL_KEY`; not Preview, because preview deployments run branch code) and a password
   manager. Never commit it. Keep this window open for step 2, then clear the scrollback and close it.
2. In the same window write the **public** file. The recommended way asks for the seed with a hidden
   prompt, so it is never on a command line, in the environment, in your shell history or on screen:
   `python3 tools/seal_key_file.py --from-prompt`
   Paste the seed when asked. The tool prints a `public_key` and `key_id`; **compare that `public_key`
   with the line `keygen` labelled "public key"**. They must be identical. (The seed and the public key
   are both 32 bytes, so the tool cannot tell if you pasted the wrong half; a mismatch here is how you
   find out.) It creates `site/.well-known/analystos-seal-key.json`. Alternatives:
   `ANALYSTOS_SEAL_KEY=<the seed> python3 tools/seal_key_file.py --from-env` works but leaves the seed in
   your shell history (run `unset HISTFILE` first, or delete that history line), and
   `--public-key <the line keygen labels "public key">` never touches the seed (the tool refuses a value
   equal to the seed in your environment).
3. `python3 tools/refresh.py`, run the tests, commit the file (public data only), open
   the pull request and merge. Redeploy so the new environment variable is live.
4. Prove the two halves match: run one analysis in production, download its seal, and run
   `python3 tools/smoke.py --expect-seal-key --seal ~/Downloads/<name>.seal.json`. It
   must report `a seal from this deployment verifies under the published key`. This is
   the check for the one dangerous mistake, a signing key in the host that is not the
   key on the site.
5. Record the `key_id` the tool printed in at least two channels that do not share a host, and give it
   to anyone who will verify your seals so they can pass it as `--expect-key-id`.
6. To rotate later: generate a new key, run `tools/seal_key_file.py --from-prompt --add` (new key
   active, old one retired), deploy the file, then switch `ANALYSTOS_SEAL_KEY`, then record the new
   `key_id` as in step 5. `tools/seal_key_file.py --check <file>` validates a file.

Either half alone is safe: the key in the environment without the file means signed
seals nobody can yet authenticate; the file without the key means unsigned seals.

## A conformance corpus for porting the verifier

If you write your own verifier, `conformance/seal-1.json` in the repository is a data file of inputs
and the verdict each must get, most of them things that must be **refused**: tampered facts, roots
and signatures, a signature under a key you did not pin, duplicate keys, raw JSON numbers, and for the
audit log edited, deleted, reordered, inserted and signature-stripped lines. It is generated, runs
over one JSON object per line (`python3 -m analystos.conformance` is our adapter), and is the quickest
way to find where a port is more lenient than this one. A few cases are marked `known_gap`: places
where this verifier is itself known to be lenient, kept strict so the gap stays visible.

## Limits, stated plainly

- The extracted text is **not** in the bundle (it may be confidential). To
  check content you must supply text whose hash matches; otherwise the hash
  check fails and the content checks still run on what you supplied.
- Event facts (dates, milestones) and prose carry no numeric value; the checks
  above do not cover them beyond the citation being in the text.
- The seal proves the report was built from these facts. It does not prove the
  facts are the important ones, that a relationship between two figures is right
  (Slice 55 checks some), or that the model's GAAP/guidance labels are correct.
- There is no chain between reports and no transparency log yet.
- A citation with its scale word stripped (rule 10) matches any standalone
  occurrence of the bare number, even one the scale was never meant to apply
  to - `$5 million` is satisfied by a document that only ever says "5" on its
  own. Rule 10 proves the number is genuinely present as a whole number, not
  that it is the right one; that is still `values_match_citations`'s job where
  it applies, and a human's job otherwise.
