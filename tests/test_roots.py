"""Slice 148 (Flashy plan C-ID-2): each organisation roots its own agents' chains."""

import json
import unittest
from pathlib import Path

from analystos.identity import roots as r

ROOT = Path(__file__).resolve().parents[1]
CHARTER = json.loads((ROOT / "site" / ".well-known" / "flashyos-charter.json").read_text(encoding="utf-8"))
# The studio's charter names the same contact address; only its root differs.
STUDIO = {"slug": "30e-ventures", "accountableTo": CHARTER["accountableTo"], "x-delegationRoot": "org/30e-ventures"}


def chain(root, holder="agent:analystos/evidence"):
    return [
        {"iss": root, "sub": "agent:analystos/coordination", "scp": ["seal"], "res": ["*"], "lim": {}, "exp": 2000000000},
        {"iss": "agent:analystos/coordination", "sub": holder, "scp": ["seal"], "res": ["*"], "lim": {}, "exp": 2000000000},
    ]


class CharterRootTest(unittest.TestCase):
    def test_the_served_charter_states_its_own_root(self):
        self.assertEqual(r.delegation_root(CHARTER), "org/analystos")

    def test_the_root_never_comes_from_the_shared_contact_address(self):
        no_root = {k: v for k, v in CHARTER.items() if k != "x-delegationRoot"}
        with self.assertRaises(r.RootError):
            r.delegation_root(no_root)

    def test_a_malformed_or_foreign_root_is_refused(self):
        for bad in ("org/30e-ventures", "person/30e-founder", "30eventures@gmail.com", "org/", 7, None):
            with self.assertRaises(r.RootError, msg=repr(bad)):
                r.delegation_root(dict(CHARTER, **{"x-delegationRoot": bad}))

    def test_two_charters_may_share_a_contact_but_not_a_root(self):
        self.assertEqual(r.trusted_roots([CHARTER, STUDIO]),
                         {"analystos": "org/analystos", "30e-ventures": "org/30e-ventures"})
        twin = dict(CHARTER, slug="analystos-twin", **{"x-delegationRoot": "org/analystos"})
        with self.assertRaises(r.RootError):
            r.trusted_roots([CHARTER, twin])


class ChainTest(unittest.TestCase):
    ROOTS = r.trusted_roots([CHARTER, STUDIO])

    def test_a_chain_rooted_at_analystos_may_act_for_analystos(self):
        self.assertIsNone(r.check_chain(chain("org/analystos"), "analystos", self.ROOTS))

    def test_a_chain_rooted_at_the_studio_is_refused_for_an_analystos_agent(self):
        # The plan's done-when for C-ID-2.
        self.assertEqual(r.check_chain(chain("org/30e-ventures"), "analystos", self.ROOTS), "untrusted_root")

    def test_a_chain_rooted_at_the_shared_address_is_refused(self):
        self.assertEqual(r.check_chain(chain(CHARTER["accountableTo"]), "analystos", self.ROOTS), "untrusted_root")

    def test_broken_links_and_foreign_holders_are_refused(self):
        spliced = chain("org/analystos")
        spliced[1]["iss"] = "agent:analystos/research"
        self.assertEqual(r.check_chain(spliced, "analystos", self.ROOTS), "broken_chain")
        studio_agent = chain("org/analystos", holder="agent:30e-ventures/studio-agent")
        self.assertEqual(r.check_chain(studio_agent, "analystos", self.ROOTS), "broken_chain")
        not_an_agent = chain("org/analystos", holder="analystos/evidence")
        self.assertEqual(r.check_chain(not_an_agent, "analystos", self.ROOTS), "broken_chain")
        self.assertEqual(r.check_chain([], "analystos", self.ROOTS), "empty_chain")
        self.assertEqual(r.check_chain([{"iss": "org/analystos"}], "analystos", self.ROOTS), "broken_chain")

    def test_an_organisation_with_no_trusted_root_is_refused(self):
        self.assertEqual(r.check_chain(chain("org/analystos"), "analystos", {}), "untrusted_root")


class ServedCopiesTest(unittest.TestCase):
    def test_the_three_copies_stay_identical(self):
        served = (ROOT / "site" / ".well-known" / "flashyos-charter.json").read_bytes()
        self.assertEqual(served, (ROOT / "site" / "flashyos.roles.json").read_bytes())
        self.assertEqual(served, (ROOT / "drafts" / "flashyos-charter.team.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
