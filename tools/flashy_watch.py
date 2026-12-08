#!/usr/bin/env python3
"""Say when a Flashy fix we wait on has landed (Slice 146).

    python3 tools/flashy_watch.py           a table: each fix, then our rows it unblocks
    python3 tools/flashy_watch.py --json    the same, as JSON

26 of the 74 items Flashy's two-sided plan gives 30E Ventures wait on a Flashy
release or fix. This reads only public signals (npm versions, well-known files, the
flashyID sign-in page, the public mesh API) and reports each fix as:

  landed     the public signal shows it
  not yet    the signal was read and does not show it
  unread     the signal could not be read: an outage is never reported as "not yet"
  by hand    no public signal exists; listed so it is not forgotten

Then, for each tracker row marked `Flashy` in ROADMAP.md, what it still waits on.
A row is ready to build when every fix it waits on has landed. It holds no secret,
writes nothing and always exits 0 unless a row in ROADMAP.md has no mapping here
(exit 2), so a new row cannot silently go unwatched.
"""

import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORG_ID = "cmtkurcbs00je12tigb1rc6t1"  # analystos on the mesh (ops/mesh_ids.py)
UA = {"User-Agent": "analystos-flashy-watch/1"}
LANDED, NOT_YET, UNREAD, BY_HAND = "landed", "not yet", "unread", "by hand"


class Unread(Exception):
    """The signal could not be read (network, status, or shape)."""


def get(url, timeout=20):
    """``(status, body)``. A network failure raises ``Unread``; a 4xx/5xx is returned."""
    if not url.startswith("https://"):
        raise ValueError(f"refusing {url!r}: only https")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as response:
            return response.status, response.read(5_000_000)
    except urllib.error.HTTPError as exc:
        # Keep the body: an error page is often the signal itself (flashyID's
        # invalid_client_metadata arrives on a 400), and dropping it reads as success.
        try:
            return exc.code, exc.read(5_000_000)
        except OSError:
            return exc.code, b""
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise Unread(f"{type(exc).__name__}: {exc}") from exc


def version_tuple(text):
    return tuple(int(part) for part in re.findall(r"\d+", text.split("-")[0])[:3])


def npm_version(name, get_=get):
    status, body = get_(f"https://registry.npmjs.org/{name.replace('/', '%2F')}/latest")
    if status == 404:
        return None
    if status != 200:
        raise Unread(f"npm answered {status} for {name}")
    try:
        return json.loads(body)["version"]
    except (ValueError, KeyError) as exc:
        raise Unread(f"npm sent no version for {name}") from exc


# ── the signals: each returns True (landed) or False (not yet), or raises Unread ──

def served(url):
    def check(get_=get):
        status, _ = get_(url)
        if status == 200:
            return True
        if status in (404, 410):
            return False
        raise Unread(f"{url} answered {status}")
    return check


def npm_above(name, version):
    def check(get_=get):
        found = npm_version(name, get_)
        return found is not None and version_tuple(found) > version_tuple(version)
    return check


def npm_exists(name):
    def check(get_=get):
        return npm_version(name, get_) is not None
    return check


def registered_on_log(get_=get):
    status, body = get_("https://www.flashynetwork.com/.well-known/notary-sources.json")
    if status != 200:
        raise Unread(f"notary-sources answered {status}")
    sources = json.loads(body)
    lists = ("shiplogs", "devlogs", "checkpoints")
    return all(any(row.get("name") == "analystos" for row in sources.get(name, [])) for name in lists)


def flashyid_signs_in(get_=get):
    """Landed only on positive evidence: the sign-in page answered and does not carry
    the error. An empty or 5xx answer is unread, never a pass."""
    status, body = get_("https://id.flashyid.com/auth?client_id=flashyos")
    if status >= 500 or not body:
        raise Unread(f"id.flashyid.com answered {status} with {len(body)} bytes")
    return b"invalid_client_metadata" not in body


def mesh_cleaned_up(get_=get):
    stray, _ = get_("https://api.flashyos.com/api/v1/public/orgs/analystos-agent")
    status, body = get_("https://api.flashyos.com/api/v1/capabilities?type=analytics")
    if status != 200:
        raise Unread(f"capability search answered {status}")
    stale = [a for a in json.loads(body).get("agents", []) if a.get("orgId") == ORG_ID and a.get("agentName") == "AnalystOS"]
    return stray == 404 and not stale


# Each Flashy fix we wait on, the public signal for it, and what it means.
FIXES = {
    "F-REC-1": (registered_on_log, "AnalystOS is registered on the log in shiplogs, devlogs and checkpoints"),
    "F-REC-6": (npm_above("@flashyos/shiplog", "0.2.0"), "a shiplog release above 0.2.0 (the IntentMesh emitter is checked by hand)"),
    "F-ID-1": (flashyid_signs_in, "id.flashyid.com no longer answers invalid_client_metadata"),
    "F-PAR-2": (npm_above("@flashyos/countersign", "0.1.1"), "a countersign release above 0.1.1 (the one that crashes at load)"),
    "F-PAR-5": (served("https://flashyos.com/.well-known/directory-keys.json"), "FlashyOS serves its own signing key"),
    "F-RIT-3": (served("https://flashyos.com/ritual/vendor-ritual.mjs"), "the ritual checker is served at a public URL"),
    "F-GLO-3": (npm_exists("@flashyos/defined"), "the defined/1 checker is on npm"),
    "F-MAG-1": (npm_above("@magician-network/core", "0.1.0"), "Magician core above 0.1.0"),
    "F-MESH-8": (mesh_cleaned_up, "the stray analystos-agent org is gone and the stale analytics row under AnalystOS is removed"),
    "F-FIN-5": (served("https://api.flashyos.com/.well-known/flashyos-plane.json"), "the payment plane document is served"),
    # Not a plan id: the plan asks for compute/1 (C-FIN-3) but names no Flashy fix for it.
    "F-compute": (npm_exists("@flashyos/compute"), "the compute/1 checker (@flashyos/compute) is on npm"),
}
# Fixes with no public signal: someone has to look.
BY_HAND_FIXES = {
    "F-ID-2": "client registration open to 30E Ventures",
    "F-ID-3": "the flashyID callback that backs a person root",
    "F-ID-7": "flashyid init and roster --bind emit chains the platform binds",
    "F-REC-3": "declared kinds enforced at fold time",
    "F-REC-7": "a content-free leaf kind for sealed reports",
    "F-PAR-1": "invitations re-issued so the signature covers the basis and date",
    "F-PAR-4": "key locations registered for org/30e-ventures and org/analystos",
    "F-RIT-1": "a witness defined as a statement served from the witness's domain",
    "F-RIT-5": "Flashy's witness job for our calendar",
    "F-RIT-8": "outside calendars folded, one leaf per transition",
    "F-GLO-1": "the defined/1 assertion fix merged",
    "F-MAG-2": "the steward relay", "F-MAG-3": "authenticated consent", "F-MAG-4": "scoped beacons",
    "F-MAG-5": "a notary source for a second custodian", "F-MAG-6": "the flashyID seam in Magician",
    "F-MESH-9": "the analyst-team template taken into the standard",
    "F-FIN-6": "one AnalystOS invoice paid through a person's decision",
    "F-FIN-8": "delegated spend grants made safe",
    "F-FIN-9": "a consent path for a person who is not a ClaimYour.Gold customer",
}
# What each of our Flashy-gated rows waits on. "C-…" entries are our own rows: a row
# that waits on another row is ready only once that row is no longer waiting.
WAITS_ON = {
    "C-ID-4": ["F-ID-7", "F-MESH-8"], "C-ID-5": ["C-ID-4"], "C-ID-9": ["C-ID-5"],
    "C-REC-5": ["F-REC-6"], "C-REC-10": ["F-REC-1"], "C-MAG-7": ["C-REC-5"],
    "C-ID-10": ["F-ID-1", "F-ID-2", "F-ID-3"], "C-REC-7": ["F-REC-7", "F-REC-3"],
    "C-PAR-6": ["F-PAR-1", "F-PAR-4"], "C-PAR-10": ["F-PAR-2", "F-PAR-5"],
    "C-RIT-4": ["F-RIT-3"], "C-RIT-5": ["C-RIT-4"], "C-RIT-8": ["F-RIT-1", "F-RIT-5"], "C-RIT-9": ["C-RIT-4", "F-RIT-8"],
    "C-GLO-2": ["F-GLO-1", "F-GLO-3"], "C-GLO-3": ["C-GLO-2"], "C-GLO-5": ["C-GLO-2"], "C-GLO-6": ["C-GLO-2"],
    "C-GLO-7": ["F-GLO-3"], "C-GLO-8": ["C-GLO-2"],
    "C-MAG-8": ["F-MAG-1"], "C-MAG-9": ["F-MAG-1", "F-MAG-6"],
    "C-MAG-10": ["F-MAG-2", "F-MAG-3", "F-MAG-4", "F-MAG-5"], "C-MESH-10": ["F-MESH-9"],
    "C-FIN-3": ["F-compute"], "C-FIN-7": ["F-FIN-6"], "C-FIN-9": ["F-FIN-6"], "C-FIN-8": ["F-FIN-5", "F-FIN-6"], "C-FIN-10": ["F-FIN-8", "F-FIN-9"],
}


def tracker_rows(text=None):
    """``{item: status}`` for every row of ROADMAP.md's flashy-plan table."""
    text = text if text is not None else (ROOT / "ROADMAP.md").read_text(encoding="utf-8")
    block = re.search(r"<!-- flashy-plan:start -->(.*?)<!-- flashy-plan:end -->", text, re.S).group(1)
    rows = {}
    for line in block.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0].startswith("C-"):
            rows[cells[0]] = cells[2]
    return rows


def check_fixes(get_=get):
    out = {}
    for fix, (check, what) in FIXES.items():
        try:
            out[fix] = {"state": LANDED if check(get_) else NOT_YET, "what": what}
        except Unread as exc:
            out[fix] = {"state": UNREAD, "what": what, "why": str(exc)}
    for fix, what in BY_HAND_FIXES.items():
        out[fix] = {"state": BY_HAND, "what": what}
    return out


def row_report(fixes, rows):
    """For each Flashy-gated row: what it still waits on, and whether it is ready."""
    gated = {item for item, status in rows.items() if status == "Flashy"}
    report = {}

    def pending(item, seen=()):
        left = []
        for dep in WAITS_ON[item]:
            if dep.startswith("F-"):
                if fixes[dep]["state"] != LANDED:
                    left.append(f"{dep} ({fixes[dep]['state']})")
            elif dep in gated and dep not in seen:
                left.extend(pending(dep, seen + (item,)) or [f"{dep} (to build)"])
        return left

    for item in sorted(gated, key=lambda i: (i.split("-")[1], int(i.split("-")[2]))):
        left = pending(item)
        report[item] = {"ready": not left, "waits_on": left}
    return report


def unmapped(rows):
    """Rows the tracker marks `Flashy` that this watcher has no mapping for."""
    return sorted(item for item, status in rows.items() if status == "Flashy" and item not in WAITS_ON)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    rows = tracker_rows()
    missing = unmapped(rows)
    fixes = check_fixes()
    report = row_report(fixes, {r: s for r, s in rows.items() if r in WAITS_ON})
    if "--json" in argv:
        print(json.dumps({"fixes": fixes, "rows": report, "unmapped": missing}, indent=2))
    else:
        for fix, info in fixes.items():
            print(f"{info['state']:<8} {fix:<9} {info['what']}")
        print()
        ready = [item for item, r in report.items() if r["ready"]]
        print("ready to build: " + (", ".join(ready) if ready else "none"))
        for item, r in report.items():
            if not r["ready"]:
                print(f"  {item:<10} waits on {', '.join(r['waits_on'])}")
        if missing:
            print("\nNOT WATCHED (add a mapping): " + ", ".join(missing))
    return 2 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
