#!/usr/bin/env python3
"""Daily practice pages and AnalystOS's checks of FlashyOS's Daily Office (Slice 140).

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
                    (the handshake, charter, seal key, JWKS and record; the dated
                    pages this job writes are excluded, being published after it)
  record-verify     every seal in the live shiplog.json recomputes, and there is
                    at least one (an empty log is not a pass)
  witness-run       what the witness step below did today: how many observances
                    were due, which were checked, which were refused and why

Witness: FlashyOS publishes a Daily Office (https://flashyos.com/.well-known/ritual.json).
The first run records a baseline (every observance but the newest) in
site/witness/flashyos/baseline.json. From then on, every observance not in the
baseline and not yet checked is due, whatever date it claims, so a back-dated
observance is still checked. Each is checked and published at
site/witness/flashyos/<observance-id>.json. Four checks are recomputed from
Flashy's public files:

  evidence      Flashy's evidence record for the observance names it (same id and
                URL) and states the digest AnalystOS recomputes with the recipe
                that record gives (drop witness and consecration, state
                "performed", keys sorted at every depth, no whitespace, sha256)
  notary-leaf   a leaf in Flashy's ritual notary fragment has hash 0x<digest>,
                kind ritual/1 and a ref ending in #<observance-id>
  append-only   the calendar's earlier observance ids hash to the evidence's
                orderBefore (nothing before it was removed or reordered)
  conformance   @flashyos/conformance@0.2.3 flashyos.com --level 2 passes (an
                AnalystOS check of Flashy's live property, not one of Flashy's
                recipes)

Not checked: the calendar against Flashy's own ritual/1 checker (not yet
obtainable, Flashy's F-RIT-3), or that the run Flashy describes happened.
A statement is AnalystOS's own evidence about Flashy, served from analystos.dev:
not a ritual/1 witness block (Flashy has not yet defined a served witness
statement, its F-RIT-1), and protocol hardening between two parties who planned
it together, not independent track record.

Exit 1 if any check failed. Pages are written first, so a failure is public.
"""

import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRACTICE_DIR = ROOT / "site" / "practice"
WITNESS_DIR = ROOT / "site" / "witness" / "flashyos"
BASELINE = WITNESS_DIR / "baseline.json"
BASE = "https://analystos.dev"
CALENDAR = "https://flashyos.com/.well-known/ritual.json"
NOTARY = "https://flashyos.com/.well-known/ritual-notary.fragment.json"
EVIDENCE_PREFIX = "https://flashyos.com/"
CONFORMANCE = "@flashyos/conformance@0.2.3"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,100}$")
MAX_BYTES = 200_000  # a page larger than this keeps a digest of its bulky fields instead
MAX_DUE = 10  # observances checked per run; the rest are due tomorrow


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def commit():
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha
    done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True)
    return done.stdout.strip() or None


def fetch(url, timeout=30):
    if not url.startswith("https://"):
        raise ValueError(f"refusing to fetch {url!r}: only https")
    request = urllib.request.Request(url, headers={"User-Agent": "analystos-practice/1"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(MAX_BYTES * 20)


def run(command, timeout=300):
    """Run a tool; return (exit code, parsed JSON stdout or a truncated text)."""
    try:
        done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return 124, {"error": f"{type(exc).__name__}: {exc}"}
    try:
        return done.returncode, json.loads(done.stdout)
    except ValueError:
        return done.returncode, {"text": (done.stdout + done.stderr)[-4000:]}


def bounded(document, bulky=("output", "conformance")):
    """The page as text, never larger than MAX_BYTES: an oversized bulky field is
    replaced by its size and sha256, so the page still says what it saw."""
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    if len(text.encode("utf-8")) <= MAX_BYTES:
        return text
    slim = dict(document)
    for key in bulky:
        if key in slim:
            raw = json.dumps(slim[key], ensure_ascii=False).encode("utf-8")
            slim[key] = {"truncated": True, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    return json.dumps(slim, indent=2, ensure_ascii=False) + "\n"


def write_once(path, document):
    """A page is written once and never rewritten: a re-run on the same day keeps
    the first observation."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(bounded(document), encoding="utf-8")
    return True


def page(liturgy, day, started, ok, code, output):
    return {
        "format": "analystos-practice/1",
        "subject": "org/analystos",
        "liturgy": liturgy,
        "date": day,
        "started": started,
        "ended": now(),
        "code": {"repo": "repo/analystos", "commit": commit()},
        "ok": ok,
        "exit": code,
        "output": output,
    }


# ── practice ─────────────────────────────────────────────────────────────────

def record_verify():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "shiplog.json"
        path.write_bytes(fetch(f"{BASE}/.well-known/shiplog.json"))
        code, out = run(["node", "vendor-shiplog.mjs", "verify", str(path)], timeout=60)
    text = out.get("text", "") if isinstance(out, dict) else ""
    match = re.search(r"ok — (\d+) seals recomputed", text)
    if code == 0 and not (match and int(match.group(1)) > 0):
        code = 1  # an empty or unreadable log is not a pass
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
        write_once(PRACTICE_DIR / liturgy / f"{day}.json", page(liturgy, day, started, code == 0, code, output))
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


def conformance_summary(result):
    code, report = result
    if not isinstance(report, dict):
        return {"exit": code}
    return {"exit": code, "domain": report.get("domain"), "checkedAt": report.get("checkedAt"),
            "level": report.get("level"), "mark": report.get("mark"),
            "checks": [{"id": c.get("id"), "status": c.get("status")} for c in report.get("checks", [])
                       if isinstance(c, dict)][:50]}


def witness_one(observance, calendar, notary, conformance):
    oid = observance["id"]
    digest = observance_digest(observance)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    try:
        evidence = json.loads(fetch(observance["evidence"]))
        named = evidence.get("observance", {})
        check("evidence", named.get("id") == oid and evidence.get("url") == observance["evidence"]
              and named.get("digest") == digest,
              f"evidence names {named.get('id')} with digest {named.get('digest')}")
        before = evidence.get("calendar", {}).get("observancesBefore")
        ids = [o.get("id") for o in calendar["observances"]]
        position = ids.index(oid) if oid in ids else None
        ok = (isinstance(before, int) and position == before
              and order_hash(ids[:before]) == evidence.get("calendar", {}).get("orderBefore"))
        check("append-only", ok, f"first {before} observance ids; this one is at position {position}")
    except Exception as exc:
        check("evidence", False, f"{type(exc).__name__}: {exc}")
        check("append-only", False, "no evidence to check against")
    leaves = notary.get("leaves", []) if isinstance(notary, dict) else []
    leaf = next((l for l in leaves if isinstance(l, dict) and l.get("hash") == f"0x{digest}"), None)
    check("notary-leaf", bool(leaf) and leaf.get("kind") == "ritual/1" and str(leaf.get("ref", "")).endswith(f"#{oid}"),
          f"0x{digest}")
    summary = conformance_summary(conformance)
    check("conformance", conformance[0] == 0, f"flashyos.com --level 2: exit {summary['exit']}, level {summary.get('level')}")
    ok = all(c["ok"] for c in checks)
    return {
        "format": "analystos-witness/1",
        "witness": "org/analystos",
        "subject": calendar.get("subject"),
        "calendar": CALENDAR,
        "observance": {"id": oid, "liturgy": observance.get("liturgy"), "at": observance.get("at"), "digest": digest},
        "at": now(),
        "code": {"repo": "repo/analystos", "commit": commit(), "conformance": CONFORMANCE},
        "verdict": "checked" if ok else "check failed",
        "checks": checks,
        "conformance": summary,
        "notChecked": ["the calendar against Flashy's own ritual/1 checker (not yet obtainable)",
                       "that the run Flashy describes happened"],
        "note": ("AnalystOS's own run, served from analystos.dev. Not a ritual/1 witness block "
                 "(a served witness statement is not yet defined by FlashyOS), and protocol "
                 "hardening between two parties who planned it together, not independent track record."),
    }


def conformance_command():
    """The workflow installs the pinned package with --ignore-scripts and points
    CONFORMANCE_BIN at it; locally, npx is the fallback."""
    binary = os.environ.get("CONFORMANCE_BIN")
    if binary:
        return ["node", binary, "flashyos.com", "--level", "2", "--json"]
    return ["npx", "-y", CONFORMANCE, "flashyos.com", "--level", "2", "--json"]


def witness(day):
    """Check every due observance; always returns a witness-run page body."""
    started = now()
    report = {"due": [], "checked": [], "failed": [], "refused": [], "deferred": [], "error": None}
    try:
        calendar = json.loads(fetch(CALENDAR))
        notary = json.loads(fetch(NOTARY))
        observances = [o for o in calendar.get("observances", []) if isinstance(o, dict)]
        report["latest"] = observances[-1].get("id") if observances else None
        if not BASELINE.exists() and observances:
            BASELINE.parent.mkdir(parents=True, exist_ok=True)
            BASELINE.write_text(json.dumps({
                "format": "analystos-witness-baseline/1", "calendar": CALENDAR, "at": now(),
                "note": "Observances published before AnalystOS began checking; none is checked or claimed.",
                "ids": [o.get("id") for o in observances[:-1]]}, indent=2) + "\n")
        baseline = set(json.loads(BASELINE.read_text())["ids"]) if BASELINE.exists() else set()
        due = []
        for o in observances:
            oid = o.get("id")
            if oid in baseline:
                continue
            if not (isinstance(oid, str) and ID_RE.match(oid) and ".." not in oid):
                report["refused"].append({"id": str(oid)[:120], "why": "not a plain observance id"})
                continue
            if not str(o.get("evidence", "")).startswith(EVIDENCE_PREFIX):
                report["refused"].append({"id": oid, "why": "evidence is not on flashyos.com over https"})
                continue
            if not (WITNESS_DIR / f"{oid}.json").exists():
                due.append(o)
        report["due"] = [o["id"] for o in due]
        report["deferred"] = [o["id"] for o in due[MAX_DUE:]]
        if due:
            conformance = run(conformance_command(), timeout=300)
            for o in due[:MAX_DUE]:
                statement = witness_one(o, calendar, notary, conformance)
                write_once(WITNESS_DIR / f"{o['id']}.json", statement)
                report["checked" if statement["verdict"] == "checked" else "failed"].append(o["id"])
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    ok = not report["error"] and not report["failed"] and not report["refused"]
    write_once(PRACTICE_DIR / "witness-run" / f"{day}.json", page("witness-run", day, started, ok, 0 if ok else 1, report))
    return {"witness-run": ok}


# ── indexes ──────────────────────────────────────────────────────────────────

def build_indexes():
    pages = []
    for path in sorted(PRACTICE_DIR.glob("*/*.json")):
        p = json.loads(path.read_text(encoding="utf-8"))
        pages.append({"liturgy": p["liturgy"], "date": p["date"], "ok": p["ok"],
                      "url": f"{BASE}/practice/{p['liturgy']}/{p['date']}.json"})
    statements = []
    for path in sorted(WITNESS_DIR.glob("*.json")):
        if path.name in ("index.json", "baseline.json"):
            continue
        s = json.loads(path.read_text(encoding="utf-8"))
        statements.append({"observance": s["observance"]["id"], "at": s["at"], "verdict": s["verdict"],
                           "url": f"{BASE}/witness/flashyos/{path.name}"})
    PRACTICE_DIR.mkdir(parents=True, exist_ok=True)
    WITNESS_DIR.mkdir(parents=True, exist_ok=True)
    (PRACTICE_DIR / "index.json").write_text(json.dumps(
        {"format": "analystos-practice-index/1", "liturgies": sorted([*LITURGIES, "witness-run"]), "pages": pages},
        indent=2) + "\n")
    (WITNESS_DIR / "index.json").write_text(json.dumps(
        {"format": "analystos-witness-index/1", "calendar": CALENDAR, "statements": statements}, indent=2) + "\n")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    results = {}
    try:
        if "--index" not in argv:
            day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
            results = {**practice(day), **witness(day)}
            for name, ok in results.items():
                print(f"{'ok  ' if ok else 'FAIL'} {name}")
    finally:
        build_indexes()
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
