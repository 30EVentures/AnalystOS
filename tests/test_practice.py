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
    def statement(self, evidence_digest=FLASHY_DIGEST, notary=f'{{"hash":"0x{FLASHY_DIGEST}"}}', conformance=(0, {"level": 2})):
        calendar = {"subject": "org/flashyos", "observances": [{"id": "office-2026-11-27"}, OBSERVANCE]}
        evidence = {"observance": {"digest": evidence_digest},
                    "calendar": {"observancesBefore": 1, "orderBefore": practice.order_hash(["office-2026-11-27"])}}
        with patch.object(practice, "fetch", return_value=json.dumps(evidence).encode()):
            return practice.witness_one(OBSERVANCE, calendar, notary, conformance)

    def test_every_check_passing_is_checked(self):
        s = self.statement()
        self.assertEqual(s["verdict"], "checked")
        self.assertEqual(s["observance"]["digest"], FLASHY_DIGEST)
        self.assertEqual([c["check"] for c in s["checks"]], ["digest", "evidence", "append-only", "notary-leaf", "conformance"])
        self.assertIn("not independent track record", s["note"])

    def test_a_different_evidence_digest_fails(self):
        self.assertEqual(self.statement(evidence_digest="0" * 64)["verdict"], "check failed")

    def test_a_missing_notary_leaf_fails(self):
        self.assertEqual(self.statement(notary="{}")["verdict"], "check failed")

    def test_a_failed_conformance_run_fails(self):
        self.assertEqual(self.statement(conformance=(1, {"level": 1}))["verdict"], "check failed")


class PageTest(unittest.TestCase):
    def test_a_page_is_written_once_and_never_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a" / "2026-11-30.json"
            self.assertTrue(practice.write_once(path, {"ok": True}))
            self.assertFalse(practice.write_once(path, {"ok": False}))
            self.assertTrue(json.loads(path.read_text())["ok"])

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

    def test_observation_pages_are_outside_the_freezes_mention_scan(self):
        self.assertEqual(flashy_freeze.OBSERVATION_DIRS, ("site/practice/", "site/witness/"))
        self.assertIn("tools/practice.py", flashy_freeze.EXACT_FILES)
        self.assertIn(".github/workflows/practice.yml", flashy_freeze.EXACT_FILES)


if __name__ == "__main__":
    unittest.main()
