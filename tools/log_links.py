#!/usr/bin/env python3
"""Link each public record entry to its proof on Flashy Network's log (Slice 147).

    python3 tools/log_links.py      refresh site/.well-known/shiplog-inclusion.json

Flashy plan C-REC-10. Flashy Network folds AnalystOS's record
(/.well-known/shiplog.json) into its transparency log every six hours. For each
entry the log holds, this writes the leaf index, the leaf hash, the row the leaf
commits to, and the URL that returns its current inclusion proof. Nothing is taken
on trust from the log: every link is checked from our own file first.

  row   derived from our entry: hash "0x" + its seal digest, kind "ship/1", source
        "analystos", time its `at` in UTC with milliseconds, ref its id
  leaf  sha256(0x00 || "hash|kind|source|time|ref")         (RFC 6962 leaf)
  node  sha256(0x01 || left || right)                         (RFC 6962 node)
  proof climbs from the leaf to the root of the log head Flashy publishes

Flashy's verify page names RFC 6962 but not the leaf input; the rule was found from
a real proof and reproduced on 15 rows of two kinds (2026-12-03). If Flashy changes
it, every proof stops checking and this fails loudly rather than linking anything.

An entry not on the log yet is listed in `not_yet`. A network failure keeps the
previous file unchanged. An entry linked before and absent now is a failure: the log
is append-only. Exit 1 on any failure, 0 otherwise.
"""

import datetime
import hashlib
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "site" / ".well-known" / "shiplog.json"
OUT = ROOT / "site" / ".well-known" / "shiplog-inclusion.json"
API = "https://www.flashynetwork.com/api/v1/public/notary"  # the apex 308s here
LOG = "https://flashynetwork.com/.well-known/notary-log.json"
FIELDS = ("hash", "kind", "source", "time", "ref")
SOURCE = "analystos"
UA = {"User-Agent": "analystos-log-links/1"}


class Unread(Exception):
    """The log could not be read; nothing is concluded from it."""


class Refused(Exception):
    """The log answered, and its answer does not check."""


def get_json(url, timeout=30):
    """``(status, document)``; 404 is an answer, a network error is ``Unread``."""
    if not url.startswith("https://"):
        raise ValueError(f"refusing {url!r}: only https")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as response:
            return response.status, json.loads(response.read(2_000_000))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return 404, None
        raise Unread(f"{url} answered {exc.code}") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise Unread(f"{type(exc).__name__}: {exc}") from exc


def utc_millis(at):
    when = datetime.datetime.fromisoformat(at)
    if when.tzinfo is None:
        raise ValueError(f"entry time {at!r} has no offset")
    return when.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def row(entry):
    """The log row for one of our entries, from our file alone."""
    digest = entry["digest"].removeprefix("sha256:")
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError(f"{entry.get('id')}: digest is not 64 lowercase hex")
    return {"hash": "0x" + digest, "kind": "ship/1", "source": SOURCE, "time": utc_millis(entry["at"]), "ref": entry["id"]}


def leaf_hash(r):
    for field in FIELDS:
        if "|" in r[field]:
            raise ValueError(f"{field} contains the separator")
    return "0x" + hashlib.sha256(b"\x00" + "|".join(r[f] for f in FIELDS).encode("utf-8")).hexdigest()


def node_hash(left, right):
    return hashlib.sha256(b"\x01" + left + right).digest()


def climb(leaf, path):
    current = bytes.fromhex(leaf.removeprefix("0x"))
    for step in path:
        sibling = bytes.fromhex(step["sibling"].removeprefix("0x"))
        if step["side"] == "right":
            current = node_hash(current, sibling)
        elif step["side"] == "left":
            current = node_hash(sibling, current)
        else:
            raise Refused(f"path step side {step['side']!r}")
    return "0x" + current.hex()


def proof_url(content_hash):
    return f"{API}?{urllib.parse.urlencode({'proof': 'inclusion', 'hash': content_hash})}"


def head(get=get_json):
    status, doc = get(API)
    if status != 200 or not isinstance(doc, dict) or "head" not in doc:
        raise Unread("the log head could not be read")
    return {"size": doc["head"]["size"], "root": doc["head"]["root"]}


def link(entry, at_head, get=get_json):
    """The checked link for one entry, or ``None`` when the log does not hold it yet."""
    r = row(entry)
    status, proof = get(proof_url(r["hash"]))
    if status == 404:
        return None
    expected = leaf_hash(r)
    if proof.get("leaf") != expected:
        raise Refused(f"{entry['id']}: the log's leaf {proof.get('leaf')} is not {expected}")
    if (proof.get("size"), proof.get("root")) != (at_head["size"], at_head["root"]):
        raise Unread(f"{entry['id']}: the head moved during the run")
    index = proof.get("index")
    if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < at_head["size"]:
        raise Refused(f"{entry['id']}: index {index!r} is outside the log")
    if climb(expected, proof.get("path") or []) != at_head["root"]:
        raise Refused(f"{entry['id']}: the proof does not climb to the head's root")
    return {"id": entry["id"], "leaf_index": index, "leaf": expected, "row": r, "proof": proof_url(r["hash"])}


def build(record, previous, get=get_json):
    """The new document. Raises ``Unread`` when the log cannot be read at all."""
    at_head = head(get)
    links, not_yet, problems = [], [], []
    before = {e["id"] for e in (previous or {}).get("entries", [])}
    for entry in record["entries"]:
        try:
            found = link(entry, at_head, get)
        except Refused as exc:
            problems.append(str(exc))
            continue
        if found is None:
            (problems.append(f"{entry['id']}: linked before, absent from the log now")
             if entry["id"] in before else not_yet.append(entry["id"]))
        else:
            links.append(found)
    document = {
        "format": "analystos-log-inclusion/1",
        "record": "https://analystos.dev/.well-known/shiplog.json",
        "log": LOG,
        "rules": {
            "row": "hash 0x+digest; kind ship/1; source analystos; time = entry.at in UTC, .000Z; ref = entry.id",
            "leaf": "sha256(0x00 || hash|kind|source|time|ref)",
            "node": "sha256(0x01 || left || right) (RFC 6962)",
        },
        "checked_at_head": at_head,
        "entries": sorted(links, key=lambda x: x["leaf_index"]),
        "not_yet": not_yet,
    }
    return document, problems


def main(argv=None):
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    try:
        document, problems = build(record, previous)
    except Unread as exc:
        print(f"log-links: the log could not be read ({exc}); {OUT.name} left unchanged")
        return 0
    OUT.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    print(f"log-links: {len(document['entries'])} linked, {len(document['not_yet'])} not on the log yet, "
          f"head {document['checked_at_head']['size']}")
    for problem in problems:
        print(f"FAIL {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
