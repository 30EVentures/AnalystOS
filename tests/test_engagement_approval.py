"""Slice 151 - a person approves before an engagement runs: draft, approve, run.

No test reaches the paid model (a ReplayClient replays a worked example) or a real
database (an in-memory store with the same contract). The Postgres store runs the
same contract only when ANALYSTOS_TEST_DATABASE_URL is set."""

import hashlib
import json
import os
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from analystos.api_v2 import blueprint as v2
from analystos.api_v2 import drafts as d
from analystos.catalog import load_catalog
from analystos.packs.replay import ReplayClient
from api.analyze import app
from tests.isolation import reset_rate_limits

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "fixtures" / "consulting" / "churn-clinics"
CLIENT = json.loads((CASE / "client.json").read_text())
RESPONSE = json.loads((CASE / "response.json").read_text())
CODE = "test-access-code-that-is-long-enough-0001"
APPROVER_KEY = "approver-key-for-tests-only-0123456789abcdef"
OTHER_KEY = "someone-elses-key-for-tests-only-0123456789"
TABLE = {"person/30e-founder": hashlib.sha256(APPROVER_KEY.encode()).hexdigest()}


def body(**changes):
    out = {"role": CLIENT["roles"][0], "problem": CLIENT["problem"], "answers": dict(CLIENT["answers"]),
           "requested_by": CLIENT["requested_by"]}
    out.update(changes)
    return out


def contract(test, store):
    """The rules every drafts store keeps, whatever it is built on."""
    at = d.now()
    draft = store.create(d.new_draft({"id": "e" * 32, "roles": ["r"]}, {"max_model_calls": 1,
                                     "max_output_tokens_per_call": 10}, "r", at))
    test.assertEqual(draft["status"], "drafted")
    test.assertIsNone(store.claim(draft["id"], at), "an unapproved draft cannot run")
    test.assertIsNone(store.approve(draft["id"], "0" * 64, "person/x", at), "a stale digest cannot approve")
    later = at + d.DRAFT_TTL + timedelta(seconds=1)
    test.assertIsNone(store.approve(draft["id"], draft["draft_sha256"], "person/x", later), "an expired draft")
    approved = store.approve(draft["id"], draft["draft_sha256"], "person/x", at)
    test.assertEqual((approved["status"], approved["approver"]), ("approved", "person/x"))
    test.assertIsNone(store.approve(draft["id"], draft["draft_sha256"], "person/y", at), "approved once")
    test.assertIsNone(store.claim(draft["id"], later), "an expired approval cannot run")
    test.assertEqual(store.claim(draft["id"], at)["status"], "running")
    test.assertIsNone(store.claim(draft["id"], at), "single-use")
    test.assertEqual(store.finish(draft["id"], "delivered", at)["status"], "done")
    test.assertIsNone(store.claim(draft["id"], at))
    test.assertEqual(store.get(draft["id"])["engagement"], {"id": "e" * 32, "roles": ["r"]})


class StoreContractTest(unittest.TestCase):
    def test_the_memory_store_keeps_the_contract(self):
        contract(self, d.MemoryDrafts())

    @unittest.skipUnless(os.environ.get("ANALYSTOS_TEST_DATABASE_URL"), "no test database (set ANALYSTOS_TEST_DATABASE_URL)")
    def test_the_postgres_store_keeps_the_contract(self):
        contract(self, d.PostgresDrafts(os.environ["ANALYSTOS_TEST_DATABASE_URL"]))

    def test_every_postgres_state_change_is_guarded_by_the_status_it_leaves(self):
        seen = []

        class Conn:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, sql, params=None):
                seen.append(sql)
                return self
            def fetchone(self): return None

        store = d.PostgresDrafts("postgres://test", connect=lambda url: Conn())
        store.approve("a" * 32, "b" * 64, "person/x", d.now())
        store.claim("a" * 32, d.now())
        store.finish("a" * 32, "delivered", d.now())
        approve, claim, finish = (s for s in seen if s.startswith("UPDATE"))
        self.assertIn("status = 'drafted' AND draft_sha256 = %s AND expires_at > %s", approve)
        self.assertIn("status = 'approved' AND expires_at > %s", claim)
        self.assertIn("status = 'running'", finish)
        self.assertTrue(all("RETURNING" in s for s in (approve, claim, finish)))

    def test_no_database_means_no_store(self):
        self.assertIsNone(d.from_env({}))
        self.assertIsInstance(d.from_env({"DATABASE_URL": "postgres://x"}), d.PostgresDrafts)


class ApproverKeyTest(unittest.TestCase):
    def test_a_key_belongs_to_a_named_person(self):
        self.assertEqual(d.approver_for(APPROVER_KEY, TABLE), "person/30e-founder")
        self.assertIsNone(d.approver_for(OTHER_KEY, TABLE))
        self.assertIsNone(d.approver_for("short", TABLE))

    def test_the_access_code_is_never_an_approver_key(self):
        table = dict(TABLE, **{"person/someone": hashlib.sha256(CODE.encode()).hexdigest()})
        self.assertIsNone(d.approver_for(CODE, table, access_code=CODE))

    def test_a_malformed_table_is_an_error_not_an_open_door(self):
        for raw in ("[]", '{"30e-founder": "abc"}', '{"person/x": "not-hex"}', "{"):
            with self.assertRaises(ValueError, msg=raw):
                d.approvers({d.APPROVERS_ENV: raw})
        self.assertEqual(d.approvers({}), {})


class ApprovalFlowTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"ANALYSTOS_ACCESS_CODE": CODE, d.APPROVERS_ENV: json.dumps(TABLE)})
        env.start()
        self.addCleanup(env.stop)
        for name in d.DATABASE_ENV:
            os.environ.pop(name, None)
        reset_rate_limits(self)
        self.calls = 0

        def factory():
            self.calls += 1
            return ReplayClient([RESPONSE])

        originals = (v2.client_factory, v2.drafts_store)
        v2.client_factory, v2.drafts_store = factory, d.MemoryDrafts()
        self.addCleanup(lambda: (setattr(v2, "client_factory", originals[0]),
                                 setattr(v2, "drafts_store", originals[1])))
        self.client = app.test_client()

    def draft(self, **changes):
        response = self.client.post("/api/v2/engagements", json=body(approval="required", **changes),
                                    headers={"X-Access-Code": CODE})
        self.assertEqual(response.status_code, 202, response.get_json())
        return response.get_json()["draft"]

    def approve(self, draft, key=APPROVER_KEY, digest=None):
        return self.client.post(f"/api/v2/engagements/drafts/{draft['id']}/approve",
                                json={"draft_sha256": digest or draft["draft_sha256"]},
                                headers={"X-Approver-Key": key} if key else {})

    def run_draft(self, draft, query="?format=json"):
        return self.client.post(f"/api/v2/engagements/drafts/{draft['id']}/run{query}", headers={"X-Access-Code": CODE})

    def test_draft_review_approve_run_and_the_receipt_names_the_approver(self):
        draft = self.draft()
        self.assertEqual((draft["status"], self.calls), ("drafted", 0), "a draft makes no model call")
        review = self.client.get(f"/api/v2/engagements/drafts/{draft['id']}", headers={"X-Approver-Key": APPROVER_KEY})
        self.assertEqual(review.get_json()["draft"]["draft_sha256"], draft["draft_sha256"])
        approved = self.approve(draft)
        self.assertEqual(approved.status_code, 200, approved.get_json())
        self.assertEqual(approved.get_json()["draft"]["approver"], "person/30e-founder")
        ran = self.run_draft(draft)
        self.assertEqual(ran.status_code, 200, ran.get_json())
        receipt = ran.get_json()["receipt"]
        self.assertEqual(receipt["approval"]["approver"], "person/30e-founder")
        self.assertEqual(receipt["approval"]["draft_sha256"], draft["draft_sha256"])
        self.assertEqual(receipt["outcome"], "delivered")
        self.assertEqual(self.calls, 1)

    def test_responses_fit_the_published_schemas(self):
        from tests.test_api_v2_openapi import problems

        draft_response = self.client.post("/api/v2/engagements", json=body(approval="required"),
                                          headers={"X-Access-Code": CODE}).get_json()
        self.assertEqual(problems({"$ref": "#/components/schemas/DraftCreated"}, draft_response), [])
        draft = draft_response["draft"]
        approved = self.approve(draft).get_json()
        self.assertEqual(problems({"$ref": "#/components/schemas/DraftView"}, approved), [])
        ran = self.run_draft(draft).get_json()
        self.assertEqual(problems({"$ref": "#/components/schemas/HireResult"}, ran), [])

    def test_an_approval_is_single_use(self):
        draft = self.draft()
        self.approve(draft)
        self.assertEqual(self.run_draft(draft).status_code, 200)
        again = self.run_draft(draft)
        self.assertEqual((again.status_code, again.get_json()["error"]["code"]), (409, "already_used"))
        self.assertEqual(self.calls, 1)

    def test_nothing_runs_before_a_person_approves(self):
        draft = self.draft()
        response = self.run_draft(draft)
        self.assertEqual((response.status_code, response.get_json()["error"]["code"]), (409, "not_approved"))
        self.assertEqual(self.calls, 0)

    def test_approval_needs_a_named_persons_key_and_the_reviewed_digest(self):
        draft = self.draft()
        self.assertEqual(self.approve(draft, key=None).status_code, 403)
        self.assertEqual(self.approve(draft, key=OTHER_KEY).status_code, 403)
        self.assertEqual(self.approve(draft, key=CODE).status_code, 403, "the access code is not an approver key")
        stale = self.approve(draft, digest="0" * 64)
        self.assertEqual((stale.status_code, stale.get_json()["error"]["code"]), (409, "digest_mismatch"))
        self.assertEqual(self.approve(draft).status_code, 200)
        twice = self.approve(draft)
        self.assertEqual((twice.status_code, twice.get_json()["error"]["code"]), (409, "not_approvable"))

    def test_an_expired_draft_cannot_be_approved(self):
        draft = self.draft()
        later = d.now() + d.DRAFT_TTL + timedelta(minutes=1)
        with patch.object(d, "now", return_value=later):
            response = self.approve(draft)
        self.assertEqual((response.status_code, response.get_json()["error"]["code"]), (410, "expired"))

    def test_an_approval_gated_role_always_drafts(self):
        role = CLIENT["roles"][0]
        catalog = load_catalog()
        gated = {**catalog, "roles": [dict(r, boundary="approval-gated", wave=3,
                                           gated_actions=["send the deck to the client's board"])
                                      if r["id"] == role else r for r in catalog["roles"]]}
        with patch.object(v2, "load_catalog", return_value=gated):
            response = self.client.post("/api/v2/engagements", json=body(), headers={"X-Access-Code": CODE})
        self.assertEqual(response.status_code, 202, response.get_json())
        self.assertEqual(self.calls, 0)

    def test_without_a_database_approval_required_work_is_refused(self):
        v2.drafts_store = None
        response = self.client.post("/api/v2/engagements", json=body(approval="required"),
                                    headers={"X-Access-Code": CODE})
        self.assertEqual((response.status_code, response.get_json()["error"]["code"]), (503, "store_not_configured"))
        self.assertEqual(self.calls, 0)

    def test_review_needs_a_key_or_the_access_code(self):
        draft = self.draft()
        self.assertIn(self.client.get(f"/api/v2/engagements/drafts/{draft['id']}").status_code, (401, 403))
        self.assertEqual(self.client.get(f"/api/v2/engagements/drafts/{draft['id']}",
                                         headers={"X-Access-Code": CODE}).status_code, 200)

    def test_a_bad_approval_value_and_unknown_ids_are_refused(self):
        response = self.client.post("/api/v2/engagements", json=body(approval="yes"), headers={"X-Access-Code": CODE})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.approve({"id": "f" * 32, "draft_sha256": "0" * 64}).status_code, 404)
        self.assertEqual(self.client.post("/api/v2/engagements/drafts/../run", headers={"X-Access-Code": CODE})
                         .status_code, 404)

    def test_a_misconfigured_approver_table_is_a_server_error_not_an_open_door(self):
        draft = self.draft()
        with patch.dict(os.environ, {d.APPROVERS_ENV: "{not json"}):
            response = self.approve(draft)
        self.assertEqual(response.status_code, 500)

    def test_a_direct_hire_without_approval_still_runs(self):
        response = self.client.post("/api/v2/engagements?format=json", json=body(), headers={"X-Access-Code": CODE})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("approval", response.get_json()["receipt"])


class RoutingTest(unittest.TestCase):
    def test_the_draft_paths_reuse_the_engagements_function(self):
        vercel = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
        rewrites = {r["source"]: r["destination"] for r in vercel["rewrites"]}
        self.assertEqual(rewrites["/api/v2/engagements/drafts/:id/approve"], "/api/v2/engagements?draft=:id&action=approve")
        self.assertEqual(rewrites["/api/v2/engagements/drafts/:id/run"], "/api/v2/engagements?draft=:id&action=run")
        self.assertEqual(rewrites["/api/v2/engagements/drafts/:id"], "/api/v2/engagements?draft=:id")
        sources = [r["source"] for r in vercel["rewrites"]]
        self.assertLess(sources.index("/api/v2/engagements/drafts/:id/run"), sources.index("/api/v2/engagements/drafts/:id"))
        doors = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "api").rglob("*.py"))
        self.assertLessEqual(len(doors), 12)


if __name__ == "__main__":
    unittest.main()
