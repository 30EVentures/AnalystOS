"""Slice 140 - daily practice pages and the witness of FlashyOS's Daily Office.
No test here touches the network: fetch and run are replaced."""

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import flashy_freeze, practice

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github" / "workflows" / "practice.yml").read_text(encoding="utf-8")

# Flashy's own observance and the digest its evidence record publishes for it,
# both from https://flashyos.com (read 2026-11-30).
OBSERVANCE = {"id": "office-2026-11-28", "liturgy": "daily-office", "performer": "agent/flashyos-ci",
              "for": "org/flashyos", "at": "2026-11-28T05:23:19.691Z", "recorded": "2026-11-28T05:23:19.691Z",
              "evidence": "https://flashyos.com/ritual/office/2026-11-28.json", "state": "performed"}
FLASHY_DIGEST = "03dcddad84285f0f76bdd635cd7b68407092eed9ca522996814fae6464328b34"


class DigestTest(unittest.TestCase):
    def test_recomputes_flashys_published_digest(self):
        self.assertEqual(practice.observance_digest(OBSERVANCE), FLASHY_DIGEST)

    def test_witness_and_consecration_blocks_do_not_change_it(self):
        later = {**OBSERVANCE, "state": "witnessed", "witness": {"by": "org/x"}, "consecration": {"by": "person/y"}}
        self.assertEqual(practice.observance_digest(later), FLASHY_DIGEST)

    def test_any_other_change_does(self):
        self.assertNotEqual(practice.observance_digest({**OBSERVANCE, "at": "2026-11-28T05:23:20.000Z"}), FLASHY_DIGEST)

    def test_order_hash_is_compact_json(self):
        self.assertEqual(practice.order_hash(["a", "b"]), hashlib.sha256(b'["a","b"]').hexdigest())


class WitnessTest(unittest.TestCase):
    LEAF = {"hash": f"0x{FLASHY_DIGEST}", "kind": "ritual/1", "ref": "https://flashyos.com/.well-known/ritual.json#office-2026-11-28"}

    def statement(self, evidence=None, notary=None, conformance=(0, {"level": 2, "checks": []})):
        calendar = {"subject": "org/flashyos", "observances": [{"id": "office-2026-11-27"}, OBSERVANCE]}
        evidence = evidence if evidence is not None else {
            "url": OBSERVANCE["evidence"], "observance": {"id": OBSERVANCE["id"], "digest": FLASHY_DIGEST},
            "calendar": {"observancesBefore": 1, "orderBefore": practice.order_hash(["office-2026-11-27"])}}
        notary = notary if notary is not None else {"leaves": [self.LEAF]}
        with patch.object(practice, "fetch", return_value=json.dumps(evidence).encode()):
            return practice.witness_one(OBSERVANCE, calendar, notary, conformance)

    def test_every_check_passing_is_checked(self):
        s = self.statement()
        self.assertEqual(s["verdict"], "checked")
        self.assertEqual(s["observance"]["digest"], FLASHY_DIGEST)
        self.assertEqual([c["check"] for c in s["checks"]], ["evidence", "append-only", "notary-leaf", "conformance"])
        self.assertIn("not independent track record", s["note"])
        self.assertTrue(s["notChecked"])

    def test_a_different_evidence_digest_fails(self):
        bad = {"url": OBSERVANCE["evidence"], "observance": {"id": OBSERVANCE["id"], "digest": "0" * 64},
               "calendar": {"observancesBefore": 1, "orderBefore": practice.order_hash(["office-2026-11-27"])}}
        self.assertEqual(self.statement(evidence=bad)["verdict"], "check failed")

    def test_evidence_for_another_observance_fails(self):
        other = {"url": "https://flashyos.com/ritual/office/other.json", "observance": {"id": "office-x", "digest": FLASHY_DIGEST},
                 "calendar": {"observancesBefore": 1, "orderBefore": practice.order_hash(["office-2026-11-27"])}}
        self.assertEqual(self.statement(evidence=other)["verdict"], "check failed")

    def test_a_reordered_calendar_fails_append_only(self):
        moved = {"url": OBSERVANCE["evidence"], "observance": {"id": OBSERVANCE["id"], "digest": FLASHY_DIGEST},
                 "calendar": {"observancesBefore": 1, "orderBefore": practice.order_hash(["office-2026-11-26"])}}
        s = self.statement(evidence=moved)
        self.assertFalse(next(c for c in s["checks"] if c["check"] == "append-only")["ok"])

    def test_a_leaf_must_match_hash_kind_and_ref(self):
        self.assertEqual(self.statement(notary={"leaves": []})["verdict"], "check failed")
        wrong_kind = {**self.LEAF, "kind": "ship/1"}
        self.assertEqual(self.statement(notary={"leaves": [wrong_kind]})["verdict"], "check failed")
        # the digest appearing as text somewhere else is not a leaf
        self.assertEqual(self.statement(notary={"note": f"0x{FLASHY_DIGEST}", "leaves": []})["verdict"], "check failed")

    def test_a_failed_conformance_run_fails(self):
        self.assertEqual(self.statement(conformance=(1, {"level": 1}))["verdict"], "check failed")

    def test_only_a_bounded_conformance_summary_is_kept(self):
        big = {"level": 2, "mark": False, "handshake": {"x": "y" * 100000},
               "checks": [{"id": f"c{i}", "status": "pass", "detail": "z" * 1000} for i in range(500)]}
        summary = self.statement(conformance=(0, big))["conformance"]
        self.assertNotIn("handshake", summary)
        self.assertLessEqual(len(summary["checks"]), 50)
        self.assertNotIn("detail", summary["checks"][0])


class WitnessRunTest(unittest.TestCase):
    CALENDAR = {"subject": "org/flashyos", "observances": [
        {"id": "office-old", "evidence": "https://flashyos.com/e/old.json"},
        dict(OBSERVANCE)]}

    def run_witness(self, tmp, calendar, statement_verdict="checked"):
        def fake_fetch(url, timeout=30):
            return json.dumps(calendar if url == practice.CALENDAR else {"leaves": []}).encode()
        def fake_one(o, cal, notary, conf):
            return {"observance": {"id": o["id"]}, "at": "t", "verdict": statement_verdict}
        with patch.object(practice, "PRACTICE_DIR", Path(tmp) / "p"), \
             patch.object(practice, "WITNESS_DIR", Path(tmp) / "w"), \
             patch.object(practice, "BASELINE", Path(tmp) / "w" / "baseline.json"), \
             patch.object(practice, "fetch", side_effect=fake_fetch), \
             patch.object(practice, "witness_one", side_effect=fake_one), \
             patch.object(practice, "run", return_value=(0, {})):
            result = practice.witness("2026-11-30")
            report = json.loads((Path(tmp) / "p" / "witness-run" / "2026-11-30.json").read_text())["output"]
        return result, report

    def test_first_run_baselines_history_and_checks_only_the_newest(self):
        with tempfile.TemporaryDirectory() as tmp:
            result, report = self.run_witness(tmp, self.CALENDAR)
            baseline = json.loads((Path(tmp) / "w" / "baseline.json").read_text())
        self.assertEqual(baseline["ids"], ["office-old"])
        self.assertEqual(report["checked"], ["office-2026-11-28"])
        self.assertEqual(result, {"witness-run": True})

    def test_a_backdated_observance_after_the_baseline_is_still_due(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.run_witness(tmp, self.CALENDAR)
            later = {"subject": "org/flashyos", "observances": [*self.CALENDAR["observances"],
                     {"id": "office-2020-01-01", "evidence": "https://flashyos.com/e/back.json", "at": "2020-01-01T00:00:00Z"}]}
            (Path(tmp) / "p" / "witness-run" / "2026-11-30.json").unlink()
            _, report = self.run_witness(tmp, later)
        self.assertEqual(report["due"], ["office-2020-01-01"])

    def test_a_path_like_id_or_foreign_evidence_is_refused(self):
        bad = {"subject": "org/flashyos", "observances": [
            {"id": "a"}, {"id": "../../etc/x", "evidence": "https://flashyos.com/e.json"},
            {"id": "office-z", "evidence": "file:///etc/passwd"}]}
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "w").mkdir(parents=True)
            (Path(tmp) / "w" / "baseline.json").write_text(json.dumps({"ids": ["a"]}))
            result, report = self.run_witness(tmp, bad)
            self.assertFalse((Path(tmp).parent / "etc").exists())
        self.assertEqual([r["id"] for r in report["refused"]], ["../../etc/x", "office-z"])
        self.assertEqual(result, {"witness-run": False})

    def test_an_unreachable_calendar_is_a_recorded_failure_not_a_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(practice, "PRACTICE_DIR", Path(tmp) / "p"), \
                 patch.object(practice, "WITNESS_DIR", Path(tmp) / "w"), \
                 patch.object(practice, "BASELINE", Path(tmp) / "w" / "baseline.json"), \
                 patch.object(practice, "fetch", side_effect=OSError("flashyos.com down")):
                self.assertEqual(practice.witness("2026-11-30"), {"witness-run": False})
                report = json.loads((Path(tmp) / "p" / "witness-run" / "2026-11-30.json").read_text())["output"]
        self.assertIn("flashyos.com down", report["error"])


class PageTest(unittest.TestCase):
    def test_a_page_is_written_once_and_never_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a" / "2026-11-30.json"
            self.assertTrue(practice.write_once(path, {"ok": True}))
            self.assertFalse(practice.write_once(path, {"ok": False}))
            self.assertTrue(json.loads(path.read_text())["ok"])

    def test_an_oversized_page_keeps_a_digest_instead(self):
        doc = {"ok": True, "output": {"x": "y" * 300000}, "conformance": {"z": "w" * 300000}}
        text = practice.bounded(doc)
        self.assertLessEqual(len(text.encode()), practice.MAX_BYTES)
        slim = json.loads(text)
        self.assertTrue(slim["output"]["truncated"] and slim["conformance"]["truncated"])
        self.assertEqual(len(slim["output"]["sha256"]), 64)

    def test_an_empty_live_record_is_not_a_pass(self):
        with patch.object(practice, "fetch", return_value=b'{"entries": []}'), \
             patch.object(practice, "run", return_value=(0, {"text": "ok — 0 seals recomputed"})):
            self.assertEqual(practice.record_verify()[0], 1)
        with patch.object(practice, "fetch", return_value=b'{}'), \
             patch.object(practice, "run", return_value=(0, {"text": "ok — 51 seals recomputed"})):
            self.assertEqual(practice.record_verify()[0], 0)

    def test_only_https_is_fetched(self):
        with self.assertRaises(ValueError):
            practice.fetch("file:///etc/passwd")

    def test_a_check_that_raises_is_recorded_as_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            def boom():
                raise OSError("network down")
            with patch.object(practice, "PRACTICE_DIR", Path(tmp)), \
                 patch.dict(practice.LITURGIES, {"x": boom}, clear=True):
                self.assertEqual(practice.practice("2026-11-30"), {"x": False})
                page = json.loads((Path(tmp) / "x" / "2026-11-30.json").read_text())
            self.assertFalse(page["ok"])
            self.assertIn("network down", page["output"]["error"])


class WorkflowTest(unittest.TestCase):
    def test_daily_on_main_only(self):
        self.assertIn("schedule:", WORKFLOW)
        self.assertIn("if: github.ref == 'refs/heads/main'", WORKFLOW)

    def test_pages_are_committed_before_the_job_fails(self):
        self.assertLess(WORKFLOW.index("Commit the pages"), WORKFLOW.index("Fail the job if a check failed"))
        self.assertIn("set +e", WORKFLOW)

    def test_commits_only_the_pages_and_deploys(self):
        self.assertIn("git add site/practice site/witness", WORKFLOW)
        self.assertNotRegex(WORKFLOW, r"\[(skip ci|vercel skip|ci skip)\]")

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_practice_commits_never_enter_the_record(self):
        subject = "ritual/1: observe the office"
        self.assertIn(f'git commit -m "{subject}"', WORKFLOW)
        script = f"import {{ isOwnBookkeeping }} from './vendor-shiplog.mjs'\nconsole.log(isOwnBookkeeping('{subject}'))"
        done = subprocess.run(["node", "--input-type=module", "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.stdout.strip(), "true", done.stderr)

    def test_third_party_code_never_sees_a_push_token(self):
        self.assertIn("persist-credentials: false", WORKFLOW)
        self.assertIn("--ignore-scripts", WORKFLOW)
        self.assertIn("@flashyos/conformance@0.2.3", WORKFLOW)
        token = WORKFLOW.index("TOKEN: ${{ github.token }}")
        self.assertGreater(token, WORKFLOW.index("Practice and witness"))  # only the commit step

    def test_dated_pages_are_not_compared_by_deployed_bytes(self):
        from tools import smoke
        with tempfile.TemporaryDirectory() as tmp:
            for rel in ("practice/x/2026-11-30.json", "witness/flashyos/a.json", ".well-known/k.json"):
                (Path(tmp) / rel).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / rel).write_text("{}")
            self.assertEqual([u for u, _ in smoke.deployed_files(tmp)], ["/.well-known/k.json"])

    def test_observation_pages_are_outside_the_freezes_mention_scan(self):
        for rel in ("site/practice/index.json", "site/practice/record-verify/2026-11-30.json",
                    "site/witness/flashyos/office-2026-11-28.json", "site/witness/flashyos/baseline.json"):
            self.assertTrue(flashy_freeze.OBSERVATION_PAGE.match(rel), rel)
        for rel in ("site/practice/notes.md", "site/witness/script.js", "site/witness/other/x.json",
                    "site/practice/x/y/2026-11-30.json"):
            self.assertFalse(flashy_freeze.OBSERVATION_PAGE.match(rel), rel)
        self.assertIn("tools/practice.py", flashy_freeze.EXACT_FILES)
        self.assertIn(".github/workflows/practice.yml", flashy_freeze.EXACT_FILES)


if __name__ == "__main__":
    unittest.main()
