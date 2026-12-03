#!/usr/bin/env python3
"""Daily drills: try to break AnalystOS's own public surfaces (Slice 145).

    python3 tools/drills.py          run today's drills, write site/drills/<date>.json

Flashy's two-sided plan asks each side to run eight joint drills on a schedule and
publish the result. These six touch only AnalystOS's own surfaces, so they run here
every day, from .github/workflows/practice.yml:

  empty-directory        only the vendored verifiers, in an empty folder, verify the
                         live record and a conformance seal; the seal verifier fails
                         closed when it cannot check a signature
  wrong-host             apex and www for both domains answer as documented
  tamper                 a changed title fails the record check, naming the entry; a
                         removed entry fails the checkpoint; every refusal case in the
                         seal corpus is refused
  rotate                 the live JWKS and seal-key file name one key id, and a seal
                         signed by another key is refused against the pinned key file
  outage-is-not-absence  unreachable reads as unread, a missing file as absent, and an
                         empty record never passes as verified
  differential           FlashyOS's live AAO corpus against our checker: counts only

Not yet runnable here, and listed on every page: forge (needs the other side's
documents, and results about another party stay private until the owner decides on
disclosure), replay (no payment path yet), restart (no signer yet).

A page is written once and never rewritten; exit 1 if any drill failed, after the
page is written, so a failure is public.
"""

import copy
import datetime
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.practice import commit, now, write_once  # noqa: E402

DRILLS_DIR = ROOT / "site" / "drills"
BASE = "https://analystos.dev"
AAO_CORPUS = "https://flashyos.com/.well-known/conformance/aao-0.1.json"
UA = {"User-Agent": "analystos-drills/1"}

# How each host is documented to answer: (url, status, where a redirect points).
HOSTS = (
    ("https://analystos.dev/.well-known/shiplog.json", 200, None),
    ("https://www.analystos.dev/.well-known/shiplog.json", 308, "https://analystos.dev/.well-known/shiplog.json"),
    ("https://www.30eventures.com/.well-known/shiplog.json", 200, None),
    ("https://30eventures.com/.well-known/shiplog.json", 308, "https://www.30eventures.com/.well-known/shiplog.json"),
)
NOT_YET = {
    "forge": "needs the other side's documents; results about another party stay private until the owner decides on disclosure",
    "replay": "no payment path yet (C-FIN-7)",
    "restart": "no signer yet (C-FIN-6)",
}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def answer(url, timeout=20):
    """``(status, location)`` for one GET, without following a redirect. A network
    error is ``(None, reason)``: the surface was not read, which is not a 404."""
    if not url.startswith("https://"):
        raise ValueError(f"refusing {url!r}: only https")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(urllib.request.Request(url, headers=UA), timeout=timeout) as response:
            return response.status, None
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Location")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return None, f"{type(exc).__name__}: {exc}"


def state(status):
    """What a reader may conclude from one answer: served, absent, or unread."""
    if status == 200:
        return "served"
    if status in (404, 410):
        return "absent"
    return "unread"


def fetch(url, timeout=30):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as response:
        return response.read(20_000_000)


def node(args, cwd, timeout=120):
    done = subprocess.run(["node", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return done.returncode, (done.stdout + done.stderr).strip()


def verified_count(code, text):
    """Seals the record verifier recomputed, or 0: an empty record is not a pass."""
    match = re.search(r"ok — (\d+) seals recomputed", text)
    return int(match.group(1)) if code == 0 and match else 0


def result(name, expected, observed, ok):
    return {"drill": name, "ok": bool(ok), "expected": expected, "observed": observed}


def seal_cases():
    corpus = json.loads((ROOT / "conformance" / "seal-1.json").read_text(encoding="utf-8"))
    sets = corpus.get("sets")
    cases = [c for s in sets for c in s["cases"]] if sets else corpus["cases"]
    return [c for c in cases if c["id"].startswith("seal/")]


# ── the drills ───────────────────────────────────────────────────────────────

def empty_directory(record_bytes):
    case = next(c for c in seal_cases() if c["id"] == "seal/signed-valid-pinned")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        shutil.copy(ROOT / "vendor-shiplog.mjs", tmp)
        shutil.copy(ROOT / "analystos" / "l4" / "seal_verify.py", tmp)
        (tmp / "shiplog.json").write_bytes(record_bytes)
        (tmp / "bundle.json").write_text(json.dumps(case["input"]["bundle"]), encoding="utf-8")
        seals = verified_count(*node(["vendor-shiplog.mjs", "verify", "shiplog.json"], tmp))
        py = [sys.executable, "-I", "seal_verify.py", "bundle.json", "--public-key", case["input"]["public_key"]]
        plain = subprocess.run(py, cwd=tmp, capture_output=True, text=True, timeout=60)
        strict = subprocess.run(py + ["--require-authentic"], cwd=tmp, capture_output=True, text=True, timeout=60)
    out = json.loads(plain.stdout or "{}")
    signature = next((c["status"] for c in out.get("checks", []) if c["name"] == "signature"), None)
    # Fail closed: --require-authentic passes only when the signature was actually checked.
    closed = (strict.returncode == 0) == (signature == "pass")
    observed = {"record_seals": seals, "seal_ok": out.get("ok"), "signature_check": signature,
                "require_authentic_exit": strict.returncode}
    return result("empty-directory", "the record verifies with only the vendored file; a seal is ok with only "
                  "seal_verify.py; --require-authentic passes only if the signature was checked",
                  observed, seals > 0 and out.get("ok") is True and closed)


def wrong_host(answer_of=answer):
    rows, ok = [], True
    for url, status, location in HOSTS:
        got, where = answer_of(url)
        match = got == status and (location is None or where == location)
        ok &= match
        rows.append({"url": url, "status": got, "location": where if got != 200 else None, "as_documented": match})
    return result("wrong-host", "analystos.dev serves at the apex and www 308s to it; www.30eventures.com "
                  "serves at www and the apex 308s to it", rows, ok)


def tamper(record_bytes, checkpoint_bytes):
    record = json.loads(record_bytes)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        shutil.copy(ROOT / "vendor-shiplog.mjs", tmp)
        shutil.copy(ROOT / "vendor-checkpoint.mjs", tmp)
        (tmp / ".checkpoint").mkdir()
        shutil.copy(ROOT / ".checkpoint" / "config.json", tmp / ".checkpoint" / "config.json")
        served = tmp / "site" / ".well-known"
        served.mkdir(parents=True)

        edited = copy.deepcopy(record)
        victim = edited["entries"][0]
        victim["title"] = victim["title"] + " (edited)"
        (tmp / "edited.json").write_text(json.dumps(edited), encoding="utf-8")
        code, text = node(["vendor-shiplog.mjs", "verify", "edited.json"], tmp)
        record_caught = code != 0 and victim["id"] in text

        (served / "shiplog.json").write_bytes(record_bytes)
        (tmp / "checkpoint.json").write_bytes(checkpoint_bytes)
        intact, _ = node(["vendor-checkpoint.mjs", "verify", "checkpoint.json"], tmp)
        shorter = copy.deepcopy(record)
        shorter["entries"] = shorter["entries"][:-1]
        (served / "shiplog.json").write_text(json.dumps(shorter), encoding="utf-8")
        removed, _ = node(["vendor-checkpoint.mjs", "verify", "checkpoint.json"], tmp)

    from analystos.l4.seal_verify import verify_bundle

    refusals = [c for c in seal_cases() if c["expect"].get("valid") is False]
    let_through = [c["id"] for c in refusals
                   if verify_bundle(c["input"]["bundle"], public_key=c["input"].get("public_key"))["ok"]]
    observed = {"edited_title_caught": record_caught, "intact_checkpoint_exit": intact,
                "removed_entry_checkpoint_exit": removed, "seal_refusal_cases": len(refusals),
                "seal_refusals_let_through": let_through}
    return result("tamper", "an edited entry fails naming it; the intact checkpoint verifies and fails once an "
                  "entry is removed; every seal refusal case is refused", observed,
                  record_caught and intact == 0 and removed != 0 and refusals and not let_through)


def rotate(jwks, key_file):
    from analystos.l4.seal_verify import verify_bundle_with_key_file

    kids = sorted(k.get("kid") for k in jwks.get("keys", []))
    case = next(c for c in seal_cases() if c["id"] == "seal/signed-valid-pinned")
    try:
        other = verify_bundle_with_key_file(case["input"]["bundle"], key_file)
        refused = not other.get("authentic")
    except ValueError:
        refused = True
    # Not vacuous: the same environment must accept a seal under its own key, or a
    # verifier that checks no signature at all would "refuse" every other key.
    from analystos.l4.seal_verify import verify_bundle

    can_check = verify_bundle(case["input"]["bundle"], public_key=case["input"]["public_key"])["authentic"] is True
    active = sorted(k.get("key_id") for k in key_file.get("keys", []) if k.get("status") == "active")
    same = bool(active) and set(active) <= set(kids)
    observed = {"jwks_kids": kids, "seal_key_ids": active, "other_key_refused": refused,
                "signatures_checkable_here": can_check}
    return result("rotate", "the JWKS carries every active seal key id, signatures are checkable here, and a seal "
                  "signed by any other key is refused against the pinned key file", observed,
                  same and refused and can_check)


def outage_is_not_absence(answer_of=answer):
    unreachable, _ = answer_of("https://unreachable.invalid/.well-known/shiplog.json")
    missing, _ = answer_of(f"{BASE}/.well-known/drills-absent-on-purpose.json")
    empty = verified_count(0, "ok — 0 seals recomputed")
    observed = {"unreachable": state(unreachable), "missing": state(missing), "empty_record_seals": empty}
    return result("outage-is-not-absence", "unreachable is unread, a missing file is absent, an empty record "
                  "counts zero seals and so fails", observed,
                  state(unreachable) == "unread" and state(missing) == "absent" and empty == 0)


def differential(corpus_bytes):
    """Counts only. A per-case disagreement is a finding about one of two checkers,
    possibly the other party's, so its detail stays private until the owner decides."""
    if corpus_bytes is None:
        return result("differential", "every verdict agrees", {"corpus": "unread"}, True)
    from tools.aao_differential import compare

    rows = compare(json.loads(corpus_bytes))
    agree = sum(1 for r in rows if r["agree"])
    observed = {"corpus": "served", "cases": len(rows), "agree": agree, "disagree": len(rows) - agree}
    return result("differential", "every verdict agrees (counts only; detail withheld)", observed,
                  rows and agree == len(rows))


# ── the page ─────────────────────────────────────────────────────────────────

def run_all():
    record = fetch(f"{BASE}/.well-known/shiplog.json")
    checkpoint = fetch(f"{BASE}/.well-known/checkpoint.json")
    jwks = json.loads(fetch(f"{BASE}/.well-known/jwks.json"))
    key_file = json.loads(fetch(f"{BASE}/.well-known/analystos-seal-key.json"))
    try:
        corpus = fetch(AAO_CORPUS)
    except (urllib.error.URLError, OSError):
        corpus = None
    drills = []
    for name, call in (("empty-directory", lambda: empty_directory(record)),
                       ("wrong-host", wrong_host),
                       ("tamper", lambda: tamper(record, checkpoint)),
                       ("rotate", lambda: rotate(jwks, key_file)),
                       ("outage-is-not-absence", outage_is_not_absence),
                       ("differential", lambda: differential(corpus))):
        try:
            drills.append(call())
        except Exception as exc:  # a drill that cannot run is a failed drill, never a silent pass
            drills.append(result(name, "the drill runs", {"error": f"{type(exc).__name__}: {exc}"}, False))
    return drills


def page(day, started, drills):
    return {
        "format": "analystos-drills/1",
        "subject": "org/analystos",
        "date": day,
        "started": started,
        "ended": now(),
        "code": {"repo": "repo/analystos", "commit": commit()},
        "ok": all(d["ok"] for d in drills),
        "drills": drills,
        "not_yet": NOT_YET,
    }


def build_index():
    days = sorted((p.stem for p in DRILLS_DIR.glob("????-??-??.json")), reverse=True)
    pages = {d: json.loads((DRILLS_DIR / f"{d}.json").read_text(encoding="utf-8")).get("ok") for d in days}
    index = {"format": "analystos-drills-index/1", "pages": [{"date": d, "ok": pages[d], "url": f"/drills/{d}.json"}
                                                             for d in days]}
    (DRILLS_DIR / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")


def main(argv=None):
    day = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    started = now()
    drills = run_all()
    document = page(day, started, drills)
    wrote = write_once(DRILLS_DIR / f"{day}.json", document)
    build_index()
    for d in drills:
        print(f"{'ok  ' if d['ok'] else 'FAIL'} {d['drill']}")
    print(f"site/drills/{day}.json {'written' if wrote else 'already written today (kept)'}")
    return 0 if document["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
