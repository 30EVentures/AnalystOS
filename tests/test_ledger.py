"""Slice 154: the usage ledger (plan items C-FIN-2 and C-FIN-9).

The rules are a port of FlashyLabs' flashy-ledger; the hash format is checked against
hashes Flashy's own code produced. The Postgres store runs the same contract only
when ANALYSTOS_TEST_DATABASE_URL is set; otherwise a fake connection checks its SQL path."""

import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from analystos.ledger import core, usage
from analystos.ledger import store as stores

ROOT = Path(__file__).resolve().parent.parent
VECTORS = json.loads((ROOT / "fixtures" / "flashy-ledger" / "hash-vectors-ed3f80c.json").read_text())
ENG = "0123456789abcdef0123456789abcdef"
T0 = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


def command(**over):
    base = {"tenant_id": "analystos", "identity_id": ENG, "asset_id": "model-call", "amount": -3, "kind": "SPEND",
            "source": {"type": "engagement", "id": ENG}, "idempotency_key": f"usage:{ENG}:model-call",
            "occurred_at": T0, "allow_negative": True}
    base.update(over)
    return base


def from_vector(case):
    entry = {
        "tenant_id": case["tenantId"], "identity_id": case["identityId"], "asset_id": case["assetId"],
        "amount": case["amount"], "balance_before": case["balanceBefore"], "balance_after": case["balanceAfter"],
        "kind": case["kind"], "source": case["source"], "idempotency_key": case["idempotencyKey"],
        "occurred_at": case["occurredAt"], "previous_hash": case["previousHash"]}
    return entry


class HashFormatTest(unittest.TestCase):
    def test_matches_hashes_flashys_own_code_produced(self):
        self.assertGreaterEqual(len(VECTORS["cases"]), 3)
        for case in VECTORS["cases"]:
            self.assertEqual(core.hash_entry(from_vector(case)), case["hash"], case["idempotencyKey"])

    def test_the_reversal_vector_chains_onto_the_first(self):
        first, _, reversal = VECTORS["cases"]
        self.assertEqual(reversal["previousHash"], first["hash"])

    def test_post_reproduces_a_vector_from_a_command(self):
        case = VECTORS["cases"][0]
        entry = core.post({"balance": 0, "head_hash": None}, command())
        self.assertEqual(entry["occurred_at"], case["occurredAt"])
        self.assertEqual(entry["hash"], case["hash"])

    def test_time_is_javascripts_iso_with_milliseconds(self):
        self.assertEqual(core.iso(datetime(2026, 12, 7, 12, 0, 0, 123456, tzinfo=timezone.utc)),
                         "2026-12-07T12:00:00.123Z")
        with self.assertRaises(core.LedgerError):
            core.iso(datetime(2026, 12, 7, 12, 0))  # naive: no zone, no instant


class PostTest(unittest.TestCase):
    def test_amounts_are_whole_numbers(self):
        for bad in (0.5, -1.5, True, "3", None, 2 ** 53):
            with self.subTest(bad=bad), self.assertRaises(core.LedgerError):
                core.post({"balance": 0, "head_hash": None}, command(amount=bad))

    def test_half_a_unit_of_a_whole_unit_asset_raises(self):
        with self.assertRaises(core.LedgerError) as caught:
            core.post({"balance": 0, "head_hash": None}, command(amount=0.5))
        self.assertEqual(caught.exception.code, "PRECISION")

    def test_zero_missing_fields_and_bad_kinds_are_refused(self):
        state = {"balance": 0, "head_hash": None}
        for over in ({"amount": 0}, {"idempotency_key": ""}, {"kind": "GIFT"}, {"source": {}}, {"tenant_id": None}):
            with self.subTest(over=over), self.assertRaises(core.LedgerError):
                core.post(state, command(**over))

    def test_the_hash_separator_cannot_appear_inside_a_field(self):
        state = {"balance": 0, "head_hash": None}
        for over in ({"idempotency_key": "a\x00b"}, {"asset_id": "model\x00call"},
                     {"source": {"type": "engagement", "id": "x\x00y"}}, {"tenant_id": 7}):
            with self.subTest(over=over), self.assertRaises(core.LedgerError):
                core.post(state, command(**over))

    def test_a_debit_below_zero_needs_allow_negative(self):
        with self.assertRaises(core.LedgerError) as caught:
            core.post({"balance": 0, "head_hash": None}, command(allow_negative=False))
        self.assertEqual(caught.exception.code, "INSUFFICIENT_BALANCE")

    def test_an_identity_that_names_a_person_is_refused_before_hashing(self):
        for bad in ("someone@example.com", "+1 (555) 123-4567", "0x" + "ab" * 20, "0x" + "cd" * 32, " ", ""):
            with self.subTest(bad=bad), self.assertRaises(core.LedgerError):
                core.post({"balance": 0, "head_hash": None}, command(identity_id=bad))
        core.post({"balance": 0, "head_hash": None}, command(identity_id="12345"))  # a bare surrogate is fine

    def test_post_is_pure(self):
        state = {"balance": 0, "head_hash": None}
        self.assertEqual(core.post(state, command()), core.post(state, command()))
        self.assertEqual(state, {"balance": 0, "head_hash": None})


def contract(test, store):
    """The rules every store must keep."""
    first, dup = core.record(store, command())
    test.assertFalse(dup)
    test.assertEqual(first["balance_after"], -3)
    again, dup = core.record(store, command(occurred_at=T0 + timedelta(hours=1)))
    test.assertTrue(dup, "a replay of the same key writes nothing")
    test.assertEqual(again, first, "and returns the same entry")
    with test.assertRaises(core.ReplayMismatch):
        core.record(store, command(amount=-4))
    test.assertEqual(len(store.entries("analystos", ENG)), 1, "a changed replay wrote nothing")
    second, _ = core.record(store, command(amount=-2, idempotency_key="usage:extra"))
    test.assertEqual((second["balance_before"], second["balance_after"]), (-3, -5))
    test.assertEqual(second["previous_hash"], first["hash"])
    stale = core.post({"balance": -3, "head_hash": first["hash"]}, command(amount=-1, idempotency_key="fork"))
    with test.assertRaises(stores.ChainMoved):
        store.append(stale)
    valid, problems = core.verify_chain(store.entries("analystos", ENG, "model-call"))
    test.assertTrue(valid, problems)
    test.assertEqual(store.read_state("analystos", ENG, "model-call"), {"balance": -5, "head_hash": second["hash"]})
    test.assertEqual(store.by_key("analystos", "usage:extra")["hash"], second["hash"])
    test.assertIsNone(store.by_key("analystos", "no-such-key"))
    test.assertIsNone(store.by_key("another-tenant", f"usage:{ENG}:model-call"), "keys are per tenant")


class MemoryStoreTest(unittest.TestCase):
    def test_contract(self):
        contract(self, stores.MemoryLedger())


class PostgresStoreTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("ANALYSTOS_TEST_DATABASE_URL"), "no test database (set ANALYSTOS_TEST_DATABASE_URL)")
    def test_contract_on_a_real_database(self):
        import psycopg

        url = os.environ["ANALYSTOS_TEST_DATABASE_URL"]
        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute("DROP TABLE IF EXISTS ledger_entries")
        contract(self, stores.PostgresLedger(url))

    def test_sql_path_with_a_fake_connection(self):
        executed = []

        class Cursor:
            def fetchone(self):
                return None

            def fetchall(self):
                return []

        class Conn:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def execute(self, sql, params=None):
                executed.append(sql)
                return Cursor()

        store = stores.PostgresLedger("postgres://test", connect=lambda url: Conn())
        self.assertEqual(store.read_state("analystos", ENG, "model-call"), {"balance": 0, "head_hash": None})
        self.assertIn("CREATE TABLE IF NOT EXISTS ledger_entries", executed[0])
        self.assertIn("ledger_entries_one_successor", executed[0])
        self.assertIn("ORDER BY seq DESC LIMIT 1", executed[1])

    def test_a_raced_replay_is_a_replay_not_a_lost_race(self):
        stored = core.post({"balance": 0, "head_hash": None}, command())
        stored["id"] = "entry_1"

        class Raced(stores.PostgresLedger):
            calls = 0

            def by_key(self, tenant, key):  # nothing at first; the other writer's entry after
                Raced.calls += 1
                return None if Raced.calls == 1 else dict(stored)

            def read_state(self, *ref):
                return {"balance": -3, "head_hash": stored["hash"]}  # the other writer moved the head

        store = Raced("postgres://test")
        entry, deduplicated = store.append(core.post({"balance": 0, "head_hash": None}, command()))
        self.assertTrue(deduplicated)
        self.assertEqual(entry["hash"], stored["hash"])

    def test_a_real_lost_race_still_raises(self):
        class Lost(stores.PostgresLedger):
            def by_key(self, tenant, key):
                return None

            def read_state(self, *ref):
                return {"balance": -1, "head_hash": "f" * 64}

        with self.assertRaises(stores.ChainMoved):
            Lost("postgres://test").append(core.post({"balance": 0, "head_hash": None}, command()))

    def test_from_env_keeps_one_store_per_url(self):
        env = {"DATABASE_URL": "postgres://same"}
        self.assertIs(stores.from_env(env), stores.from_env(env))

    def test_from_env(self):
        self.assertIsNone(stores.from_env({}))
        self.assertIsInstance(stores.from_env({"DATABASE_URL": "postgres://x"}), stores.PostgresLedger)


class VerifyChainTest(unittest.TestCase):
    def chain(self):
        store = stores.MemoryLedger()
        for i, amount in enumerate((-3, -2, 5)):
            core.record(store, command(amount=amount, idempotency_key=f"k{i}"))
        return store.entries("analystos", ENG)

    def test_every_kind_of_tamper_is_reported(self):
        self.assertEqual(core.verify_chain(self.chain()), (True, []))
        for field, value in (("amount", -4), ("kind", "EARN"), ("idempotency_key", "other"),
                             ("occurred_at", "2026-12-07T12:00:01.000Z"), ("previous_hash", None),
                             ("balance_before", 7)):
            entries = self.chain()
            entries[1] = dict(entries[1], **{field: value})
            with self.subTest(field=field):
                valid, problems = core.verify_chain(entries)
                self.assertFalse(valid)
                self.assertTrue(problems)

    def test_a_rehashed_edit_still_breaks_the_next_link(self):
        entries = self.chain()
        entries[1] = dict(entries[1], amount=-4, balance_after=-7)
        entries[1]["hash"] = core.hash_entry(entries[1])
        valid, problems = core.verify_chain(entries)
        self.assertFalse(valid)
        self.assertTrue(any("previous_hash" in p or "opens at" in p for p in problems), problems)

    def test_a_dropped_entry_is_reported(self):
        entries = self.chain()
        del entries[1]
        self.assertFalse(core.verify_chain(entries)[0])


class UsageTest(unittest.TestCase):
    USAGE = {"model_calls": 2, "input_tokens": 1500, "output_tokens": 900}

    def test_records_one_spend_per_meter_once(self):
        store = stores.MemoryLedger()
        self.assertEqual(usage.record_usage(store, ENG, self.USAGE, T0), "recorded")
        self.assertEqual(usage.record_usage(store, ENG, self.USAGE, T0 + timedelta(minutes=5)), "recorded")
        entries = store.entries("analystos", ENG)
        self.assertEqual(len(entries), 3, "recording the same engagement twice adds nothing")
        self.assertEqual({e["kind"] for e in entries}, {"SPEND"})
        self.assertEqual(usage.balances(store, ENG), {"model-call": -2, "input-token": -1500, "output-token": -900})

    def test_an_unreported_meter_is_left_out_and_zero_moves_nothing(self):
        store = stores.MemoryLedger()
        usage.record_usage(store, ENG, {"model_calls": 1, "input_tokens": None, "output_tokens": 0}, T0)
        self.assertEqual([e["asset_id"] for e in store.entries("analystos", ENG)], ["model-call"])

    def test_nothing_used_is_not_reported_as_recorded(self):
        store = stores.MemoryLedger()
        self.assertEqual(usage.record_usage(store, ENG, {"model_calls": 0, "input_tokens": None,
                                                         "output_tokens": None}, T0), "nothing_used")
        self.assertEqual(store.entries("analystos", ENG), [])

    def test_no_store_and_a_failing_store_are_reported(self):
        self.assertEqual(usage.record_usage(None, ENG, self.USAGE, T0), "no_store")

        class Broken(stores.MemoryLedger):
            def append(self, proposed):
                raise ConnectionError("database unreachable")

        self.assertEqual(usage.record_usage(Broken(), ENG, self.USAGE, T0), "not_recorded")

    def test_a_changed_replay_is_not_recorded(self):
        store = stores.MemoryLedger()
        usage.record_usage(store, ENG, self.USAGE, T0)
        self.assertEqual(usage.record_usage(store, ENG, dict(self.USAGE, model_calls=3), T0), "not_recorded")
        self.assertEqual(usage.balances(store, ENG)["model-call"], -2)

    def test_refund_reverses_each_entry_once(self):
        store = stores.MemoryLedger()
        usage.record_usage(store, ENG, self.USAGE, T0)
        written = usage.refund(store, ENG, "work not accepted", T0 + timedelta(days=1))
        self.assertEqual(len(written), 3)
        self.assertEqual({e["kind"] for e in written}, {"REVERSAL"})
        self.assertEqual(usage.balances(store, ENG), {"model-call": 0, "input-token": 0, "output-token": 0})
        self.assertEqual(usage.refund(store, ENG, "again", T0 + timedelta(days=2)), [], "a second refund adds nothing")
        self.assertEqual(len(store.entries("analystos", ENG)), 6)
        for asset, _ in usage.ASSETS:
            self.assertTrue(core.verify_chain(store.entries("analystos", ENG, asset))[0], asset)

    def test_refund_of_an_unknown_engagement_writes_nothing(self):
        self.assertEqual(usage.refund(stores.MemoryLedger(), "f" * 32, "none", T0), [])


if __name__ == "__main__":
    unittest.main()
