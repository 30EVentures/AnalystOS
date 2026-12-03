#!/usr/bin/env python3
"""The owner's approver key and approvals (Slice 151). macOS Keychain only.

    python3 ops/approver.py keygen                      make the key, store it in Keychain,
                                                        print only the value Vercel needs
    python3 ops/approver.py review <draft-id>           show a draft awaiting approval
    python3 ops/approver.py approve <draft-id> --sha S  approve it, after you type a confirmation

The key lives in the Keychain as service "analystos-approver-key". It is never printed,
never passed as a command-line argument, and never sent anywhere but the approve and
review requests to the API. The server holds only its sha256 (ANALYSTOS_APPROVER_KEYS).
"""

import argparse
import hashlib
import json
import subprocess
import sys
import urllib.error
import urllib.request

SERVICE = "analystos-approver-key"
PERSON = "person/30e-founder"
BASE = "https://analystos.dev"


def keychain_read(run=subprocess.run):
    done = run(["security", "find-generic-password", "-s", SERVICE, "-w"], capture_output=True, text=True)
    if done.returncode != 0 or not done.stdout.strip():
        raise SystemExit(f"no approver key in Keychain ({SERVICE}); run: python3 ops/approver.py keygen")
    return done.stdout.strip()


def keygen(run=subprocess.run, out=sys.stdout):
    import secrets

    exists = run(["security", "find-generic-password", "-s", SERVICE], capture_output=True, text=True)
    if exists.returncode == 0:
        raise SystemExit(f"an approver key already exists in Keychain ({SERVICE}); delete it first to replace it")
    key = secrets.token_urlsafe(32)
    # security -i reads the command from stdin, so the key never appears in argv or ps.
    command = f'add-generic-password -s "{SERVICE}" -a "{PERSON}" -w "{key}"\n'
    stored = run(["security", "-i"], input=command, capture_output=True, text=True)
    if stored.returncode != 0:
        raise SystemExit("could not store the key in Keychain; nothing was printed")
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    del key
    print("The approver key is in Keychain (service analystos-approver-key). Not shown.", file=out)
    print("Set this as ANALYSTOS_APPROVER_KEYS in Vercel (it is the key's sha256, not the key):", file=out)
    print(json.dumps({PERSON: digest}), file=out)
    return digest


def request(method, url, key, body=None, opener=urllib.request.urlopen):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"X-Approver-Key": key, "User-Agent": "analystos-approver/1"}
    if data:
        headers["Content-Type"] = "application/json"
    try:
        with opener(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=30) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def summary(draft):
    engagement = draft.get("engagement") or {}
    budget = draft.get("budget") or {}
    return "\n".join([
        f"draft      {draft['id']}  ({draft['status']})",
        f"role       {draft['role']}",
        f"problem    {(engagement.get('problem') or '')[:300]}",
        f"budget     at most {budget.get('max_model_calls')} model calls, "
        f"{budget.get('max_output_tokens_per_call')} output tokens each",
        f"expires    {draft['expires_at']}",
        f"sha256     {draft['draft_sha256']}",
    ])


def review(draft_id, base=BASE, key=None, opener=urllib.request.urlopen, out=sys.stdout):
    key = key or keychain_read()
    status, doc = request("GET", f"{base}/api/v2/engagements/drafts/{draft_id}", key, opener=opener)
    if status != 200:
        raise SystemExit(f"review failed: {status} {doc.get('error')}")
    print(summary(doc["draft"]), file=out)
    return doc["draft"]


def approve(draft_id, sha, base=BASE, key=None, opener=urllib.request.urlopen, ask=input, out=sys.stdout):
    key = key or keychain_read()
    draft = review(draft_id, base, key, opener, out)
    if draft["draft_sha256"] != sha:
        raise SystemExit("the draft is not the one you named (--sha differs); nothing was approved")
    expected = f"approve {sha[:8]}"
    if ask(f'Type "{expected}" to approve this exact draft: ').strip() != expected:
        raise SystemExit("not confirmed; nothing was approved")
    status, doc = request("POST", f"{base}/api/v2/engagements/drafts/{draft_id}/approve", key,
                          {"draft_sha256": sha}, opener=opener)
    if status != 200:
        raise SystemExit(f"approval refused: {status} {doc.get('error')}")
    print(f"approved by {doc['draft']['approver']} at {doc['draft']['approved_at']}; it may run once.", file=out)
    return doc["draft"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("keygen")
    r = sub.add_parser("review")
    r.add_argument("draft_id")
    a = sub.add_parser("approve")
    a.add_argument("draft_id")
    a.add_argument("--sha", required=True, help="the draft_sha256 you reviewed")
    for p in (r, a):
        p.add_argument("--base", default=BASE)
    args = parser.parse_args(argv)
    if args.command == "keygen":
        keygen()
    elif args.command == "review":
        review(args.draft_id, args.base)
    else:
        approve(args.draft_id, args.sha, args.base)
    return 0


if __name__ == "__main__":
    sys.exit(main())
