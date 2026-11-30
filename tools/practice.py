#!/usr/bin/env python3
"""Daily practice pages and AnalystOS's witness of FlashyOS's Daily Office (Slice 140).

    python3 tools/practice.py            run today's practice and witness, write pages
    python3 tools/practice.py --index    only rebuild the two index files

Flashy's two-sided plan, C-RIT-2 and C-RIT-6. Run once a day by
.github/workflows/practice.yml; every page is written once and never rewritten,
so a missed day stays missing.

Practice: what AnalystOS checks about itself, each run published as
site/practice/<liturgy>/<YYYY-MM-DD>.json with the tool's own JSON output, the
commit that ran it, and start and end times. No document content, no secret:

  deployment-smoke  tools/smoke.py --json --no-post --expect-seal-key (GETs only)
  deployed-bytes    tools/smoke.py --deployed --json: is the live site this repo?
                    (covers the handshake, the charter, the seal key, the JWKS
                    and the record)
  record-verify     every seal in the live shiplog.json recomputes

Witness: FlashyOS publishes a Daily Office (https://flashyos.com/.well-known/ritual.json).
For each observance AnalystOS has not yet witnessed and that is at most 72 hours
old, AnalystOS checks it with its own run and publishes a statement at
site/witness/flashyos/<observance-id>.json:

  digest            recomputed with the recipe Flashy's own evidence record states
                    (drop witness and consecration, state "performed", keys sorted
                    at every depth, no whitespace, sha256)
  evidence          Flashy's evidence record names the same digest
  notary-leaf       Flashy's ritual notary fragment carries 0x<digest>
  append-only       the calendar's earlier observance ids hash to the evidence's
                    orderBefore (nothing before it was removed or reordered)
  conformance       npx @flashyos/conformance flashyos.com --level 2 --json passes

A statement is AnalystOS's own evidence about Flashy, served from analystos.dev.
It is not a ritual/1 witness block (Flashy has not yet defined a served witness
statement, its F-RIT-1), and it is protocol hardening between two parties who
planned it together, not independent track record.

Exit 1 if any check failed (the pages are written first, so a failure is public).
"""

import datetime
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRACTICE_DIR = ROOT / "site" / "practice"
WITNESS_DIR = ROOT / "site" / "witness" / "flashyos"
BASE = "https://analystos.dev"
CALENDAR = "https://flashyos.com/.well-known/ritual.json"
NOTARY = "https://flashyos.com/.well-known/ritual-notary.fragment.json"
CONFORMANCE = "@flashyos/conformance@0.2.3"
FRESH = datetime.timedelta(hours=72)
MAX_OUTPUT = 200_000  # characters of tool output kept on a page


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def commit():
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha
    done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return done.stdout.strip() or None


def fetch(url, timeout=30):
    request = urllib.request.Request(url, headers={"User-Agent": "analystos-practice/1"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def run(command, timeout=300):
    """Run a tool; return (exit code, parsed JSON stdout or a truncated text)."""
    try:
        done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, {"error": f"timed out after {timeout}s"}
    try:
        return done.returncode, json.loads(done.stdout)
    except ValueError:
        return done.returncode, {"text": (done.stdout + done.stderr)[-4000:]}


def write_once(path, document):
    """A page is written once and never rewritten: a re-run on the same day
    keeps the first observation."""
    if path.exists():
        return False
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    if len(text) > MAX_OUTPUT:
        document = {**document, "output": {"truncated": True}}
        text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


# ── practice ─────────────────────────────────────────────────────────────────

def record_verify():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "shiplog.json"
        path.write_bytes(fetch(f"{BASE}/.well-known/shiplog.json"))
        code, out = run(["node", "vendor-shiplog.mjs", "verify", str(path)], timeout=60)
    return code, out


LITURGIES = {
    "deployment-smoke": lambda: run([sys.executable, "tools/smoke.py", BASE, "--json", "--no-post", "--expect-seal-key"]),
    "deployed-bytes": lambda: run([sys.executable, "tools/smoke.py", BASE, "--deployed", "--json"]),
    "record-verify": record_verify,
}


def practice(day):
    results = {}
    for liturgy, check in LITURGIES.items():
        started = now()
        try:
            code, output = check()
        except Exception as exc:  # a check that cannot run is a failed observation, recorded
            code, output = 1, {"error": f"{type(exc).__name__}: {exc}"}
        page = {
            "format": "analystos-practice/1",
            "subject": "org/analystos",
            "liturgy": liturgy,
            "date": day,
            "started": started,
            "ended": now(),
            "code": {"repo": "repo/analystos", "commit": commit()},
            "ok": code == 0,
            "exit": code,
            "output": output,
        }
        write_once(PRACTICE_DIR / liturgy / f"{day}.json", page)
        results[liturgy] = code == 0
    return results


# ── witness ──────────────────────────────────────────────────────────────────

def observance_digest(observance):
    """The recipe Flashy's evidence record states for observance.digest."""
    body = {k: v for k, v in observance.items() if k not in ("witness", "consecration")}
    body["state"] = "performed"
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def order_hash(ids):
    return hashlib.sha256(json.dumps(ids, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def parse_time(value):
    return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))


def witness_one(observance, calendar, notary_text, conformance):
    digest = observance_digest(observance)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    check("digest", True, digest)
    try:
        evidence = json.loads(fetch(observance["evidence"]))
        named = evidence.get("observance", {}).get("digest")
        check("evidence", named == digest, f"evidence names {named}")
        before = evidence.get("calendar", {}).get("observancesBefore")
        ids = [o["id"] for o in calendar["observances"]]
        ok = isinstance(before, int) and order_hash(ids[:before]) == evidence.get("calendar", {}).get("orderBefore")
        check("append-only", ok, f"first {before} observance ids")
    except Exception as exc:
        check("evidence", False, f"{type(exc).__name__}: {exc}")
    check("notary-leaf", f'"0x{digest}"' in notary_text, f"0x{digest}")
    check("conformance", conformance[0] == 0,
          f"flashyos.com --level 2: exit {conformance[0]}, level {conformance[1].get('level') if isinstance(conformance[1], dict) else None}")
    ok = all(c["ok"] for c in checks)
    return {
        "format": "analystos-witness/1",
        "witness": "org/analystos",
        "subject": calendar.get("subject"),
        "calendar": CALENDAR,
        "observance": {"id": observance["id"], "liturgy": observance.get("liturgy"),
                       "at": observance.get("at"), "digest": digest},
        "at": now(),
        "code": {"repo": "repo/analystos", "commit": commit(), "conformance": CONFORMANCE},
        "verdict": "checked" if ok else "check failed",
        "checks": checks,
        "conformance": conformance[1],
        "note": ("AnalystOS's own run, served from analystos.dev. Not a ritual/1 witness block "
                 "(a served witness statement is not yet defined by FlashyOS), and protocol "
                 "hardening between two parties who planned it together, not independent track record."),
    }


def witness():
    calendar = json.loads(fetch(CALENDAR))
    notary_text = fetch(NOTARY).decode("utf-8")
    cutoff = datetime.datetime.now(datetime.timezone.utc) - FRESH
    due = [o for o in calendar.get("observances", [])
           if not (WITNESS_DIR / f"{o['id']}.json").exists() and parse_time(o["at"]) >= cutoff]
    if not due:
        return {}
    conformance = run(["npx", "-y", CONFORMANCE, "flashyos.com", "--level", "2", "--json"], timeout=300)
    results = {}
    for observance in due:
        statement = witness_one(observance, calendar, notary_text, conformance)
        write_once(WITNESS_DIR / f"{observance['id']}.json", statement)
        results[observance["id"]] = statement["verdict"] == "checked"
    return results


# ── indexes ──────────────────────────────────────────────────────────────────

def build_indexes():
    pages = []
    for path in sorted(PRACTICE_DIR.glob("*/*.json")):
        page = json.loads(path.read_text(encoding="utf-8"))
        pages.append({"liturgy": page["liturgy"], "date": page["date"], "ok": page["ok"],
                      "url": f"{BASE}/practice/{page['liturgy']}/{page['date']}.json"})
    statements = []
    for path in sorted(WITNESS_DIR.glob("*.json")):
        if path.name == "index.json":
            continue
        s = json.loads(path.read_text(encoding="utf-8"))
        statements.append({"observance": s["observance"]["id"], "at": s["at"], "verdict": s["verdict"],
                           "url": f"{BASE}/witness/flashyos/{path.name}"})
    PRACTICE_DIR.mkdir(parents=True, exist_ok=True)
    WITNESS_DIR.mkdir(parents=True, exist_ok=True)
    (PRACTICE_DIR / "index.json").write_text(json.dumps(
        {"format": "analystos-practice-index/1", "liturgies": sorted(LITURGIES), "pages": pages}, indent=2) + "\n")
    (WITNESS_DIR / "index.json").write_text(json.dumps(
        {"format": "analystos-witness-index/1", "calendar": CALENDAR, "statements": statements}, indent=2) + "\n")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--index" not in argv:
        day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        results = {**practice(day), **{f"witness:{k}": v for k, v in witness().items()}}
        for name, ok in results.items():
            print(f"{'ok  ' if ok else 'FAIL'} {name}")
    else:
        results = {}
    build_indexes()
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
