"""Slice 154: every run that reached the model puts its usage on the ledger, and the
receipt says whether that happened. Model calls are replayed; nothing reaches the paid API."""

import base64
import json
import os
import unittest
from unittest.mock import patch

from analystos.api_v2 import blueprint as v2
from analystos.api_v2 import receipt as receipts
from analystos.ledger import core, usage
from analystos.ledger import store as stores
from analystos.packs.replay import ReplayClient
from api.analyze import app
from tests.isolation import reset_rate_limits
from tests.test_api_v2 import CODE, RESPONSE, body


def receipt_of(response):
    if response.is_json:
        doc = response.get_json()
        return doc.get("receipt") or doc["error"]["receipt"]
    raw = response.headers["X-AnalystOS-Receipt"]
    return json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))


class LedgerOnRunsTest(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if k not in stores.DATABASE_ENV}
        env["ANALYSTOS_ACCESS_CODE"] = CODE
        patcher = patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        reset_rate_limits(self)
        self.responses = [RESPONSE]
        original_factory, original_store = v2.client_factory, v2.ledger_store
        v2.client_factory = lambda: ReplayClient(list(self.responses))
        self.addCleanup(lambda: setattr(v2, "client_factory", original_factory))
        self.addCleanup(lambda: setattr(v2, "ledger_store", original_store))
        self.store = stores.MemoryLedger()
        v2.ledger_store = self.store
        self.client = app.test_client()

    def hire(self, query=""):
        return self.client.post("/api/v2/engagements" + query, json=body(), headers={"X-Access-Code": CODE})

    def test_a_delivered_run_is_recorded(self):
        response = self.hire()
        self.assertEqual(response.status_code, 200, response.get_data()[:300])
        receipt = receipt_of(response)
        self.assertEqual(receipt["ledger"], "recorded")
        self.assertEqual(response.headers["X-AnalystOS-Receipt-Sha256"], receipts.digest(receipt),
                         "the digest covers the ledger field")
        engagement = receipt["engagement_id"]
        balances = usage.balances(self.store, engagement)
        self.assertEqual(balances["model-call"], -receipt["usage"]["model_calls"])
        for asset, field in usage.ASSETS:
            if receipt["usage"][field]:
                self.assertEqual(balances[asset], -receipt["usage"][field], asset)
            self.assertTrue(core.verify_chain(self.store.entries("analystos", engagement, asset))[0])

    def test_json_answers_carry_the_same_field(self):
        response = self.hire("?format=json")
        self.assertEqual(response.get_json()["receipt"]["ledger"], "recorded")

    def test_a_failed_run_still_records_what_it_used(self):
        bad = dict(RESPONSE, answer="Churn went up to 7% so do retention.")
        self.responses = [bad, bad]
        response = self.hire()
        self.assertEqual(response.status_code, 502)
        receipt = receipt_of(response)
        self.assertEqual(receipt["ledger"], "recorded")
        self.assertEqual(usage.balances(self.store, receipt["engagement_id"])["model-call"], -2)

    def test_no_store_is_said_not_hidden(self):
        v2.ledger_store = None
        response = self.hire()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(receipt_of(response)["ledger"], "no_store")

    def test_a_broken_store_never_takes_the_delivery_away(self):
        class Broken(stores.MemoryLedger):
            def read_state(self, *ref):
                raise ConnectionError("database unreachable")

        v2.ledger_store = Broken()
        response = self.hire()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(receipt_of(response)["ledger"], "not_recorded")


if __name__ == "__main__":
    unittest.main()
