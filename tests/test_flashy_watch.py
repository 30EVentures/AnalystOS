"""Slice 146 - the Flashy watcher, checked offline with fake answers."""

import json
import unittest
import urllib.error
from io import BytesIO
from pathlib import Path
from unittest import mock

from tools import flashy_watch as w

ROOT = Path(__file__).resolve().parents[1]


def fake(answers):
    """A get() that answers from a dict of url-substring -> (status, body); unknown -> Unread."""
    def get_(url, timeout=20):
        for key, value in answers.items():
            if key in url:
                if isinstance(value, Exception):
                    raise value
                status, body = value
                return status, body if isinstance(body, bytes) else json.dumps(body).encode()
        raise w.Unread(f"no answer for {url}")
    return get_


class SignalTest(unittest.TestCase):
    def test_registered_needs_all_three_lists(self):
        row = {"name": "analystos"}
        full = {"shiplogs": [row], "devlogs": [row], "checkpoints": [row]}
        self.assertTrue(w.registered_on_log(fake({"notary-sources": (200, full)})))
        self.assertFalse(w.registered_on_log(fake({"notary-sources": (200, {**full, "checkpoints": []})})))

    def test_flashyid_error_page_is_not_a_landing(self):
        # The bug this slice found in itself: the error arrives on a 400 with a body.
        page = b"<title>oops! something went wrong</title> invalid_client_metadata"
        self.assertFalse(w.flashyid_signs_in(fake({"flashyid": (400, page)})))
        with self.assertRaises(w.Unread):
            w.flashyid_signs_in(fake({"flashyid": (400, b"")}))
        with self.assertRaises(w.Unread):
            w.flashyid_signs_in(fake({"flashyid": (502, b"bad gateway")}))
        self.assertTrue(w.flashyid_signs_in(fake({"flashyid": (200, b"<form>sign in</form>")})))

    def test_get_keeps_the_body_of_an_error_response(self):
        error = urllib.error.HTTPError("https://x", 400, "Bad Request", {}, BytesIO(b"invalid_client_metadata"))
        with mock.patch("urllib.request.urlopen", side_effect=error):
            self.assertEqual(w.get("https://id.flashyid.com/auth"), (400, b"invalid_client_metadata"))

    def test_versions_compare_as_numbers(self):
        self.assertGreater(w.version_tuple("0.10.0"), w.version_tuple("0.9.0"))
        check = w.npm_above("@flashyos/countersign", "0.1.1")
        self.assertTrue(check(fake({"registry": (200, {"version": "0.1.10"})})))
        self.assertFalse(check(fake({"registry": (200, {"version": "0.1.1"})})))
        self.assertFalse(check(fake({"registry": (404, b"")})))
        with self.assertRaises(w.Unread):
            check(fake({"registry": (503, b"")}))

    def test_served_reads_500_as_unread_not_absent(self):
        check = w.served("https://api.flashyos.com/.well-known/flashyos-plane.json")
        self.assertTrue(check(fake({"plane": (200, b"{}")})))
        self.assertFalse(check(fake({"plane": (404, b"")})))
        with self.assertRaises(w.Unread):
            check(fake({"plane": (500, b"")}))

    def test_mesh_cleanup_needs_both_the_org_gone_and_the_row_gone(self):
        stale = {"agents": [{"orgId": w.ORG_ID, "agentName": "AnalystOS", "capability": "analytics"}]}
        clean = {"agents": [{"orgId": w.ORG_ID, "agentName": "analysis", "capability": "analytics"}]}
        self.assertTrue(w.mesh_cleaned_up(fake({"analystos-agent": (404, b""), "capabilities": (200, clean)})))
        self.assertFalse(w.mesh_cleaned_up(fake({"analystos-agent": (200, b"{}"), "capabilities": (200, clean)})))
        self.assertFalse(w.mesh_cleaned_up(fake({"analystos-agent": (404, b""), "capabilities": (200, stale)})))


class ReportTest(unittest.TestCase):
    def test_an_outage_is_unread_never_not_yet(self):
        fixes = w.check_fixes(fake({}))
        for fix in w.FIXES:
            self.assertEqual(fixes[fix]["state"], w.UNREAD, fix)
        for fix in w.BY_HAND_FIXES:
            self.assertEqual(fixes[fix]["state"], w.BY_HAND, fix)

    def test_a_row_is_ready_only_when_every_fix_and_row_it_waits_on_is_done(self):
        fixes = {f: {"state": w.NOT_YET} for f in w.FIXES} | {f: {"state": w.BY_HAND} for f in w.BY_HAND_FIXES}
        fixes["F-REC-1"] = {"state": w.LANDED}
        fixes["F-REC-6"] = {"state": w.LANDED}
        rows = {r: "Flashy" for r in w.WAITS_ON}
        report = w.row_report(fixes, rows)
        self.assertTrue(report["C-REC-10"]["ready"])
        self.assertTrue(report["C-REC-5"]["ready"])
        self.assertFalse(report["C-MAG-7"]["ready"], "waits on C-REC-5, which is still a Flashy row to build")
        self.assertFalse(report["C-ID-10"]["ready"])
        rows["C-REC-5"] = "done"
        self.assertTrue(w.row_report(fixes, rows)["C-MAG-7"]["ready"])

    def test_every_dependency_names_a_known_fix_or_row(self):
        known = set(w.FIXES) | set(w.BY_HAND_FIXES)
        for item, deps in w.WAITS_ON.items():
            for dep in deps:
                self.assertTrue(dep in known or dep in w.WAITS_ON, f"{item} waits on unknown {dep}")
        self.assertFalse(set(w.FIXES) & set(w.BY_HAND_FIXES))


class TrackerTest(unittest.TestCase):
    def test_every_flashy_row_in_the_tracker_is_watched(self):
        rows = w.tracker_rows()
        self.assertTrue(any(s == "Flashy" for s in rows.values()))
        self.assertEqual(w.unmapped(rows), [])

    def test_an_unwatched_row_is_reported_and_exits_2(self):
        rows = dict(w.tracker_rows())
        rows["C-NEW-1"] = "Flashy"
        self.assertEqual(w.unmapped(rows), ["C-NEW-1"])
        with mock.patch.object(w, "tracker_rows", return_value=rows), \
             mock.patch.object(w, "check_fixes", return_value=w.check_fixes(fake({}))), \
             mock.patch("sys.stdout"):
            self.assertEqual(w.main([]), 2)

    def test_c_rec_10_left_the_flashy_rows_once_f_rec_1_landed(self):
        rows = w.tracker_rows()
        self.assertNotEqual(rows["C-REC-10"], "Flashy")  # ours, then in review, then done


class WorkflowTest(unittest.TestCase):
    def test_the_weekly_job_only_reads(self):
        wf = (ROOT / ".github" / "workflows" / "flashy-watch.yml").read_text(encoding="utf-8")
        self.assertIn("contents: read", wf)
        self.assertIn("python3 tools/flashy_watch.py", wf)
        self.assertRegex(wf, r"cron: '[^']+ \* \* 1'")
        self.assertNotIn("git push", wf)
        self.assertNotIn("secrets.", wf)


if __name__ == "__main__":
    unittest.main()
