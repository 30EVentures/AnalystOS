"""Slice 138 - one unit of work, named by an invoice id derived from the engagement. No price is
set and nothing is charged. Every model call is a ReplayClient; no test reaches the paid API."""

import base64
import hashlib
import json
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from analystos.api_v2 import blueprint as v2
from analystos.api_v2 import receipt as receipts
from analystos.packs.replay import ReplayClient
from api.analyze import app
from tests.isolation import reset_rate_limits
from tests.test_api_v2 import CODE, RESPONSE, body

ROOT = Path(__file__).resolve().parents[1]
BAD = dict(RESPONSE, answer="Churn went up to 7% so do retention.")


class UnitOfWorkTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, {"ANALYSTOS_ACCESS_CODE": CODE})
        patcher.start()
        self.addCleanup(patcher.stop)
        reset_rate_limits(self)
        self.responses = [RESPONSE]
        original = v2.client_factory
        v2.client_factory = lambda: ReplayClient(list(self.responses))
        self.addCleanup(lambda: setattr(v2, "client_factory", original))
        self.http = app.test_client()

    def hire(self, payload=None):
        return self.http.post("/api/v2/engagements?format=json", json=payload or body(), headers={"X-Access-Code": CODE})

    def test_a_delivered_receipt_names_its_unit(self):
        doc = self.hire().get_json()
        receipt = doc["receipt"]
        self.assertEqual(receipt["invoice_id"], f"engagement:{doc['engagement']['id']}:{doc['spec']['role']}")
        canonical = receipts.canonical(receipt)
        self.assertIn(f'"invoice_id":"{receipt["invoice_id"]}"'.encode(), canonical)  # the digest covers it
        self.assertEqual(doc["receipt_sha256"], hashlib.sha256(
            json.dumps(receipt, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest())

    def test_the_file_response_header_carries_the_unit(self):
        response = self.http.post("/api/v2/engagements", json=body(), headers={"X-Access-Code": CODE})
        raw = response.headers["X-AnalystOS-Receipt"]
        receipt = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        self.assertEqual(receipt["invoice_id"],
                         f"engagement:{response.headers['X-AnalystOS-Engagement']}:{receipt['roles'][0]}")
        self.assertEqual((receipt["pricing"], receipt["charged_cents"]), ("tbd", 0))

    def test_nothing_delivered_means_nothing_to_invoice(self):
        self.responses = [BAD, BAD]
        receipt = self.hire().get_json()["error"]["receipt"]
        self.assertEqual(receipt["outcome"], "not_verified")
        self.assertIsNone(receipt["invoice_id"])

    def test_two_hires_never_share_an_invoice_id_and_no_id_holds_a_time(self):
        docs = [self.hire().get_json() for _ in range(3)]
        ids = {d["receipt"]["invoice_id"] for d in docs}
        self.assertEqual(len(ids), 3)
        for d in docs:  # built from the engagement id and role alone: no clock in it
            self.assertEqual(d["receipt"]["invoice_id"], f"engagement:{d['engagement']['id']}:{d['spec']['role']}")
            self.assertRegex(d["engagement"]["id"], r"^[0-9a-f]{32}$")
            self.assertNotIn(d["engagement"]["created"][:10], d["receipt"]["invoice_id"])

    def test_the_id_is_refused_when_it_could_be_ambiguous(self):
        good = "e" * 32
        self.assertEqual(receipts.invoice_id(good, "fp-a-analyst"), f"engagement:{good}:fp-a-analyst")
        for engagement, role in (("a:b", "r"), (good, "r:x"), ("", "r"), (good, " "), (None, "r"), (good, "r s"),
                                 ("E" * 32, "r"), (good, "Role"), (good, "r\u00e9"), (good, "r\x00"), (good, "-r")):
            with self.subTest(engagement=engagement, role=role), self.assertRaises(ValueError):
                receipts.invoice_id(engagement, role)
        record = {"id": "e" * 32, "roles": ["fp-a-analyst"], "created": "t"}
        with self.assertRaises(ValueError):
            receipts.build(record, "delivered", receipts.LIMITS, [], "t", output=b"x",
                           fmt={"name": "deck", "media_type": "m"})  # delivered, but no role named
        with self.assertRaises(ValueError):
            receipts.build(record, "not_verified", receipts.LIMITS, [], "t", role="r")

    def test_the_catalog_states_the_unit_and_still_no_price(self):
        catalog = self.http.get("/api/v2/catalog").get_json()
        self.assertEqual(catalog["unit_of_work"], receipts.UNIT_OF_WORK)
        self.assertIn("engagement:<engagement id>:<role id>", catalog["unit_of_work"])
        self.assertIn("to be determined", catalog["pricing"])
        self.assertNotRegex(catalog["unit_of_work"], r"[$€£]|\bUSD\b|\bcents?\b")

    def test_the_guide_and_glossary_say_what_is_not_true_yet(self):
        guide = (ROOT / "docs" / "hiring-api.md").read_text(encoding="utf-8")
        section = " ".join(re.search(r"## Unit of work\n(.*?)\n## ", guide, re.S).group(1).split())
        self.assertIn("receipts are unsigned", section)
        self.assertIn("new invoice id", section)
        self.assertIn("No price is set", section)
        self.assertNotIn("invoiced at most once", guide)
        glossary = (ROOT / "site" / "glossary.html").read_text(encoding="utf-8")
        entry = re.search(r'<div class="g-term" id="unit-of-work">(.*?)</div>', glossary, re.S).group(1)
        self.assertIn("not signed yet", entry)
        self.assertIn("a retried request is a new engagement", entry)


if __name__ == "__main__":
    unittest.main()
