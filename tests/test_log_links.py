"""Slice 147 - record entries linked to their proofs on Flashy's log, checked offline
against a real proof captured on 2026-12-03."""

import copy
import json
import unittest
from pathlib import Path

from tools import log_links as ll

ROOT = Path(__file__).resolve().parents[1]
CAPTURED = json.loads((ROOT / "fixtures" / "flashy-log" / "proof-2026-12-03.json").read_text(encoding="utf-8"))
ENTRY, HEAD, PROOF = CAPTURED["entry"], CAPTURED["head"], CAPTURED["proof"]


def fake_log(proofs, head=HEAD):
    """A get_json that serves the head and the given proofs; any other hash is 404."""
    def get(url, timeout=30):
        if url == ll.API:
            return 200, {"head": head}
        for content_hash, proof in proofs.items():
            if content_hash in url:
                return 200, proof
        return 404, None
    return get


class RulesTest(unittest.TestCase):
    def test_the_row_is_derived_from_our_entry_alone(self):
        r = ll.row(ENTRY)
        self.assertEqual(r["hash"], "0x" + ENTRY["digest"].removeprefix("sha256:"))
        self.assertEqual((r["kind"], r["source"], r["ref"]), ("ship/1", "analystos", ENTRY["id"]))
        self.assertRegex(r["time"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.000Z$")

    def test_the_leaf_and_node_rules_reproduce_a_real_proof(self):
        leaf = ll.leaf_hash(ll.row(ENTRY))
        self.assertEqual(leaf, PROOF["leaf"])
        self.assertEqual(ll.climb(leaf, PROOF["path"]), HEAD["root"])

    def test_times_convert_to_utc_with_milliseconds(self):
        self.assertEqual(ll.utc_millis("2026-12-03T11:34:52-05:00"), "2026-12-03T16:34:52.000Z")
        with self.assertRaises(ValueError):
            ll.utc_millis("2026-12-03T11:34:52")

    def test_a_separator_inside_a_field_is_refused(self):
        r = ll.row(ENTRY)
        r["ref"] = "ship/analystos/x|y"
        with self.assertRaises(ValueError):
            ll.leaf_hash(r)


class LinkTest(unittest.TestCase):
    def test_a_real_proof_links(self):
        out = ll.link(ENTRY, HEAD, fake_log({ll.row(ENTRY)["hash"]: PROOF}))
        self.assertEqual((out["leaf_index"], out["leaf"]), (PROOF["index"], PROOF["leaf"]))
        self.assertIn("proof=inclusion", out["proof"])

    def test_an_edited_entry_path_or_root_is_refused(self):
        edited = copy.deepcopy(ENTRY)
        edited["at"] = "2026-11-28T18:16:17-05:00"  # one second later: another leaf
        with self.assertRaises(ll.Refused):
            ll.link(edited, HEAD, fake_log({ll.row(edited)["hash"]: PROOF}))
        bent = copy.deepcopy(PROOF)
        bent["path"][3]["side"] = "left" if bent["path"][3]["side"] == "right" else "right"
        with self.assertRaises(ll.Refused):
            ll.link(ENTRY, HEAD, fake_log({ll.row(ENTRY)["hash"]: bent}))
        other_root = {"size": HEAD["size"], "root": "0x" + "ab" * 32}
        forged = dict(PROOF, root=other_root["root"])
        with self.assertRaises(ll.Refused):
            ll.link(ENTRY, other_root, fake_log({ll.row(ENTRY)["hash"]: forged}, head=other_root))

    def test_a_log_that_states_another_leaf_than_it_proves_is_refused(self):
        # Inclusion is proven by climbing from our own leaf; a log that names a
        # different leaf is inconsistent, and that is refused by name.
        stated = dict(PROOF, leaf="0x" + "cd" * 32)
        with self.assertRaisesRegex(ll.Refused, "the log's leaf"):
            ll.link(ENTRY, HEAD, fake_log({ll.row(ENTRY)["hash"]: stated}))

    def test_an_index_outside_the_log_is_refused(self):
        for index in (-1, HEAD["size"], "7", True):
            with self.assertRaises(ll.Refused, msg=repr(index)):
                ll.link(ENTRY, HEAD, fake_log({ll.row(ENTRY)["hash"]: dict(PROOF, index=index)}))

    def test_a_head_that_moved_mid_run_is_unread_not_refused(self):
        moved = dict(PROOF, size=HEAD["size"] + 1)
        with self.assertRaises(ll.Unread):
            ll.link(ENTRY, HEAD, fake_log({ll.row(ENTRY)["hash"]: moved}))

    def test_not_on_the_log_yet_is_none(self):
        self.assertIsNone(ll.link(ENTRY, HEAD, fake_log({})))


class BuildTest(unittest.TestCase):
    RECORD = {"entries": [ENTRY]}

    def test_a_new_entry_not_folded_yet_is_not_yet(self):
        doc, problems = ll.build(self.RECORD, None, fake_log({}))
        self.assertEqual((doc["entries"], doc["not_yet"], problems), ([], [ENTRY["id"]], []))

    def test_a_link_that_vanishes_from_an_append_only_log_fails(self):
        previous = {"entries": [{"id": ENTRY["id"]}]}
        _, problems = ll.build(self.RECORD, previous, fake_log({}))
        self.assertEqual(len(problems), 1)
        self.assertIn("absent from the log now", problems[0])

    def test_an_unreadable_log_concludes_nothing(self):
        def down(url, timeout=30):
            raise ll.Unread("down")
        with self.assertRaises(ll.Unread):
            ll.build(self.RECORD, None, down)

    def test_the_served_file_is_checked_and_complete(self):
        served = json.loads((ROOT / "site" / ".well-known" / "shiplog-inclusion.json").read_text(encoding="utf-8"))
        record = json.loads((ROOT / "site" / ".well-known" / "shiplog.json").read_text(encoding="utf-8"))
        by_id = {e["id"]: e for e in record["entries"]}
        self.assertGreater(len(served["entries"]), 0)
        self.assertEqual({e["id"] for e in served["entries"]} | set(served["not_yet"]) <= set(by_id), True)
        for link in served["entries"]:
            self.assertEqual(link["row"], ll.row(by_id[link["id"]]), link["id"])
            self.assertEqual(link["leaf"], ll.leaf_hash(link["row"]), link["id"])
        indexes = [e["leaf_index"] for e in served["entries"]]
        self.assertEqual(indexes, sorted(indexes))
        self.assertEqual(len(indexes), len(set(indexes)))


class WiringTest(unittest.TestCase):
    def test_served_as_json_with_cors(self):
        vercel = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))
        block = next(h for h in vercel["headers"] if h["source"] == "/.well-known/shiplog-inclusion.json")
        headers = {h["key"]: h["value"] for h in block["headers"]}
        self.assertTrue(headers["Content-Type"].startswith("application/json"))
        self.assertEqual(headers["Access-Control-Allow-Origin"], "*")

    def test_the_daily_job_refreshes_and_commits_it(self):
        wf = (ROOT / ".github" / "workflows" / "practice.yml").read_text(encoding="utf-8")
        self.assertIn("python3 tools/log_links.py", wf)
        self.assertRegex(wf, r"git add [^\n]*site/\.well-known/shiplog-inclusion\.json")


if __name__ == "__main__":
    unittest.main()
