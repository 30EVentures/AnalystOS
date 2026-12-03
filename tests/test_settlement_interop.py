"""Slice 149 (Flashy plan C-FIN-1): the invoice and receipt port, checked against
vectors produced by Flashy's own published code."""

import copy
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from analystos.settlement import interop as x

ROOT = Path(__file__).resolve().parents[1]
V = json.loads((ROOT / "fixtures" / "flashy-wallet" / "vectors-0.1.0.json").read_text(encoding="utf-8"))
NOW = datetime(2026, 12, 3, 0, 1, tzinfo=timezone.utc)


def private_pem(seed_hex):
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(seed_hex))
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode("ascii")


def unsigned(document):
    return {k: v for k, v in document.items() if k != "sig"}


class ByteIdentityTest(unittest.TestCase):
    def test_canonical_bytes_match_flashys(self):
        self.assertEqual(x.canonical_invoice(V["invoice"]).decode("utf-8"), V["invoice_canonical"])
        self.assertEqual(x.canonical_receipt(V["receipt"]).decode("utf-8"), V["receipt_canonical"])
        self.assertEqual(x.canonical_invoice(V["unicode_invoice"]).decode("utf-8"), V["unicode_invoice_canonical"])

    def test_invoice_hash_and_fingerprints_match(self):
        self.assertEqual(x.invoice_hash(V["invoice"]), V["invoice_hash"])
        self.assertEqual(x.key_fingerprint(V["keys"]["payee"]), V["fingerprints"]["payee"])
        self.assertEqual(x.key_fingerprint(V["keys"]["plane"]), V["fingerprints"]["plane"])

    def test_signatures_are_byte_identical_to_flashys(self):
        # Ed25519 is deterministic: same key, same bytes, same signature.
        signed = x.sign_invoice(unsigned(V["invoice"]), private_pem(V["seeds"]["payee"]))
        self.assertEqual(signed["sig"], V["invoice"]["sig"])
        receipt_sig = x._sign(x.canonical_receipt(unsigned(V["receipt"])), private_pem(V["seeds"]["plane"]))
        self.assertEqual(receipt_sig, V["receipt"]["sig"])

    def test_the_vectors_name_the_code_that_made_them(self):
        self.assertEqual(V["package"]["name"], "@flashyos/wallet-wdk")
        self.assertRegex(V["package"]["dist_index_mjs_sha256"], r"^[0-9a-f]{64}$")

    def test_null_is_kept_and_absent_is_dropped_like_json_stringify(self):
        self.assertIn(b'"memo":null', x.canonical_invoice(dict(V["invoice"], memo=None)))
        self.assertNotIn(b'"memo"', x.canonical_invoice(unsigned({k: v for k, v in V["invoice"].items() if k != "memo"})))


class InvoiceTest(unittest.TestCase):
    def test_flashys_verdicts(self):
        self.assertEqual(x.verify_invoice(V["invoice"], NOW), V["node_verdicts"]["invoice_at_now"])
        later = datetime(2026, 12, 3, 0, 20, tzinfo=timezone.utc)
        self.assertEqual(x.verify_invoice(V["invoice"], later), V["node_verdicts"]["invoice_expired"])

    def test_refusals(self):
        early = datetime(2026, 12, 2, 23, 59, tzinfo=timezone.utc)
        self.assertEqual(x.verify_invoice(V["invoice"], early)["code"], "NOT_YET_VALID")
        tampered = dict(V["invoice"], amount="2500000")
        self.assertEqual(x.verify_invoice(tampered, NOW)["code"], "BAD_SIGNATURE")
        for broken in (dict(V["invoice"], amount="12.5"), dict(V["invoice"], amount=1250000),
                       dict(V["invoice"], version=True), dict(V["invoice"], chain="evm"), {**V["invoice"], "sig": ""}):
            self.assertEqual(x.verify_invoice(broken, NOW)["code"], "MALFORMED")

    def test_a_pinned_payee_key_must_match(self):
        self.assertEqual(x.verify_invoice(V["invoice"], NOW, pinned_payee_keys=[V["keys"]["payee"]]), {"ok": True})
        self.assertEqual(x.verify_invoice(V["invoice"], NOW, pinned_payee_keys=[V["keys"]["other"]])["code"], "WRONG_KEY")

    def test_signing_refuses_a_clock_id_or_a_float_amount(self):
        key = private_pem(V["seeds"]["payee"])
        with self.assertRaises(ValueError):
            x.sign_invoice(dict(unsigned(V["invoice"]), id="inv-2026-12-03T00:00:00Z"), key)
        with self.assertRaises(ValueError):
            x.sign_invoice(dict(unsigned(V["invoice"]), amount="1.25"), key)


class ReceiptTest(unittest.TestCase):
    PLANE = V["keys"]["plane"]

    def test_flashys_verdicts_where_we_agree(self):
        self.assertEqual(x.verify_receipt(V["receipt"], [self.PLANE], V["invoice"]), V["node_verdicts"]["receipt_pinned"])
        self.assertEqual(x.verify_receipt(V["receipt"], [V["keys"]["other"]]), V["node_verdicts"]["receipt_wrong_pin"])

    def test_an_unpinned_receipt_is_refused_where_flashys_code_accepts_it(self):
        self.assertEqual(V["node_verdicts"]["receipt_unpinned"], {"ok": True})
        self.assertEqual(x.verify_receipt(V["receipt"], [])["code"], "NO_PIN")
        self.assertEqual(x.verify_receipt(V["receipt"], None)["code"], "NO_PIN")

    def test_a_receipt_signed_by_its_own_carried_key_is_refused(self):
        forged = copy.deepcopy(unsigned(V["receipt"]))
        forged["payer"]["publicKey"] = V["keys"]["other"]
        forged["sig"] = x._sign(x.canonical_receipt(forged), private_pem(V["seeds"]["other"]))
        self.assertEqual(x.verify_receipt(forged, [self.PLANE])["code"], "WRONG_KEY")

    def test_a_tampered_receipt_or_another_invoice_is_refused(self):
        tampered = dict(V["receipt"], outcome="REVERTED")
        self.assertEqual(x.verify_receipt(tampered, [self.PLANE])["code"], "BAD_SIGNATURE")
        other = dict(V["invoice"], id="engagement:eng-0002:analysis")
        self.assertEqual(x.verify_receipt(V["receipt"], [self.PLANE], other)["code"], "OTHER_INVOICE")

    def test_terms_that_differ_from_the_invoice_are_refused(self):
        receipt = copy.deepcopy(unsigned(V["receipt"]))
        receipt["amount"] = "1"
        receipt["sig"] = x._sign(x.canonical_receipt(receipt), private_pem(V["seeds"]["plane"]))
        self.assertEqual(x.verify_receipt(receipt, [self.PLANE], V["invoice"])["code"], "TERMS_DIFFER")


if __name__ == "__main__":
    unittest.main()


class CurrentReleaseTest(unittest.TestCase):
    """Slice 153: the same vectors, re-run against the current @flashyfinancial release."""

    def test_the_current_release_was_checked_and_every_output_matched(self):
        confirmed = json.loads((ROOT / "fixtures" / "flashy-wallet" / "confirmed-flashyfinancial-0.1.0.json")
                               .read_text(encoding="utf-8"))
        self.assertEqual(confirmed["package"]["name"], "@flashyfinancial/wallet-wdk")
        self.assertRegex(confirmed["package"]["dist_index_mjs_sha256"], r"^[0-9a-f]{64}$")
        self.assertNotEqual(confirmed["package"]["dist_index_mjs_sha256"], V["package"]["dist_index_mjs_sha256"],
                            "a different file from the one the vectors were made with")
        self.assertTrue(confirmed["results"])
        self.assertTrue(all(confirmed["results"].values()), confirmed["results"])
