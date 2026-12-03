"""Slice 151 - ops/approver.py: the owner's key never leaks, and approval needs the
reviewed digest and a typed confirmation."""

import hashlib
import io
import json
import unittest
from types import SimpleNamespace

from ops import approver

DRAFT = {"id": "a" * 32, "status": "drafted", "role": "management-consulting-analyst",
         "engagement": {"problem": "Why are clinics churning?"},
         "budget": {"max_model_calls": 2, "max_output_tokens_per_call": 8000},
         "expires_at": "2026-12-04T18:00:00Z", "draft_sha256": "b" * 64}


class FakeKeychain:
    def __init__(self, has_key=False):
        self.calls, self.has_key = [], has_key

    def __call__(self, argv, input=None, capture_output=True, text=True):
        self.calls.append((argv, input))
        if argv[:2] == ["security", "find-generic-password"]:
            return SimpleNamespace(returncode=0 if self.has_key else 44, stdout="")
        return SimpleNamespace(returncode=0, stdout="")


class Response:
    def __init__(self, doc):
        self.status, self._body = 200, json.dumps(doc).encode()

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def api(log):
    def opener(req, timeout=30):
        log.append((req.get_method(), req.full_url, req.data, req.headers))
        if req.get_method() == "GET":
            return Response({"draft": DRAFT})
        return Response({"draft": dict(DRAFT, status="approved", approver="person/30e-founder",
                                       approved_at="2026-12-03T18:00:00Z")})
    return opener


class KeygenTest(unittest.TestCase):
    def test_the_key_goes_only_to_the_keychain_and_never_into_output_or_argv(self):
        chain, out = FakeKeychain(), io.StringIO()
        digest = approver.keygen(run=chain, out=out)
        argv, stdin = next((a, i) for a, i in chain.calls if a == ["security", "-i"])
        key = stdin.split('-w "')[1].split('"')[0]
        self.assertEqual(hashlib.sha256(key.encode()).hexdigest(), digest)
        self.assertNotIn(key, out.getvalue())
        self.assertNotIn(key, " ".join(" ".join(a) for a, _ in chain.calls))
        self.assertEqual(json.loads(out.getvalue().strip().splitlines()[-1]), {"person/30e-founder": digest})

    def test_an_existing_key_is_never_overwritten(self):
        with self.assertRaises(SystemExit):
            approver.keygen(run=FakeKeychain(has_key=True), out=io.StringIO())


class ApproveTest(unittest.TestCase):
    KEY = "k" * 43

    def test_approves_only_the_named_digest_after_a_typed_confirmation(self):
        log = []
        out = approver.approve(DRAFT["id"], DRAFT["draft_sha256"], key=self.KEY, opener=api(log),
                               ask=lambda prompt: "approve bbbbbbbb", out=io.StringIO())
        self.assertEqual(out["approver"], "person/30e-founder")
        post = next(r for r in log if r[0] == "POST")
        self.assertEqual(json.loads(post[2]), {"draft_sha256": DRAFT["draft_sha256"]})
        self.assertEqual(post[3]["X-approver-key"], self.KEY)

    def test_a_different_digest_or_no_confirmation_approves_nothing(self):
        for sha, answer in (("c" * 64, "approve cccccccc"), (DRAFT["draft_sha256"], "yes")):
            log = []
            with self.assertRaises(SystemExit):
                approver.approve(DRAFT["id"], sha, key=self.KEY, opener=api(log), ask=lambda p: answer,
                                 out=io.StringIO())
            self.assertFalse(any(r[0] == "POST" for r in log))


if __name__ == "__main__":
    unittest.main()
