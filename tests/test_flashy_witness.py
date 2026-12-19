"""Slice 156 - AnalystOS witnesses Flashy's log head (Flashy plan F-REC-10).

Offline. The live head is never fetched here; a small log is built in memory with the
same leaf rule, and the Keychain is a fake that hands back a seed made for the test.
"""

import base64
import contextlib
import copy
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from analystos.l4.seal_verify import validate_key_file as validate_seal_key_file
from tools import flashy_witness as w
from tools.log_links import LOG, leaf_hash

ROOT = Path(__file__).resolve().parents[1]
WELL = ROOT / "site" / ".well-known"
NOW = 1797500000


def new_seed():
    return Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())


def key_file_for(*seeds, status="active"):
    return w.key_document([w.key_entry(w.public_of(s), "2026-12-17", status) for s in seeds])


def rows(n, start=0):
    return [{"hash": "0x" + hashlib.sha256(str(i).encode()).hexdigest(), "kind": "ship/1", "source": "analystos",
             "time": f"2026-12-{1 + i % 28:02d}T00:00:00.000Z", "ref": f"r{i}"} for i in range(start, start + n)]


def head_of(leaves, size=None):
    size = len(leaves) if size is None else size
    hashes = [bytes.fromhex(leaf_hash(r)[2:]) for r in leaves[:size]]
    return {"size": size, "root": "0x" + w.merkle_root(hashes).hex()}


def sign_as(seed, head, now=NOW, cosigner=w.COSIGNER):
    """A cosignature made the way an attacker would: right format, any key."""
    public = w.public_of(seed)
    body = w.checkpoint_body(w.ORIGIN, head["size"], bytes.fromhex(head["root"][2:]))
    sig = Ed25519PrivateKey.from_private_bytes(seed).sign(w.cosigned_message(now, body))
    return {"format": w.COSIGNATURE_FORMAT, "witness": w.WITNESS, "cosigner": cosigner, "key_id": w.key_id(public),
            "origin": w.ORIGIN, "log": LOG, "size": head["size"], "root": head["root"], "time": now,
            "at": w.utc(now), "head_source": w.API,
            "checkpoint": body.decode(), "cosignature": w.signature_line(
                cosigner, w.c2sp_key_id(cosigner, w.SIG_TYPE_COSIGNATURE, public), now, sig)}


class FakeKeychain:
    """Stands in for `security`: records every call, holds one item."""

    def __init__(self, seed=None):
        self.value = seed.hex() if seed else None
        self.calls = []

    def __call__(self, args, input=None, capture_output=False):
        self.calls.append((list(args), input))
        if args[:2] == ["security", "-i"]:
            self.value = input.decode().split(" -w ")[1].strip()
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        if args[:2] == ["security", "find-generic-password"]:
            if self.value is None:
                return SimpleNamespace(returncode=44, stdout=b"", stderr=b"not found")
            out = (self.value + "\n").encode() if "-w" in args else b"attributes"
            return SimpleNamespace(returncode=0, stdout=out, stderr=b"")
        raise AssertionError(f"unexpected command {args}")


class C2spTest(unittest.TestCase):
    """The encodings, against the vector C2SP's signed-note spec publishes."""

    VKEY = "example.com/foo+530d903a+AekyeRrm56hApGFkyQR4ZCbV54Id2LKaANYcrnKv3U2k"
    LINE = ("— example.com/foo "
            "Uw2QOkn8srV1yJGh2VYRlL1Tnagv1YEq6TfXppzi2ONncAlTgK7Ztg1ERYNZXsYjOBH3mFXmRKuwHjG1Yu72IneyaQM=")

    def test_key_id_and_signature_reproduce_the_spec_vector(self):
        name, sig_type, public = w.parse_vkey(self.VKEY)
        self.assertEqual((name, sig_type), ("example.com/foo", w.SIG_TYPE_ED25519))
        self.assertEqual(w.c2sp_key_id(name, sig_type, public).hex(), "530d903a")
        self.assertEqual(w.vkey(name, public, sig_type), self.VKEY)
        raw = w.b64std_decode(self.LINE.split(" ")[2])
        self.assertEqual(raw[:4].hex(), "530d903a")
        self.assertTrue(w.ed25519_verify(public, raw[4:], b"This is an example message.\n"))
        self.assertFalse(w.ed25519_verify(public, raw[4:], b"This is an example message!\n"))

    def test_merkle_root_reproduces_rfc6962_vectors(self):
        data = [b"", b"\x00", b"\x10", b"\x20\x21", b"\x30\x31", b"\x40\x41\x42\x43",
                bytes(range(0x50, 0x58)), bytes(range(0x60, 0x70))]
        leaves = [hashlib.sha256(b"\x00" + d).digest() for d in data]
        self.assertEqual(w.merkle_root(leaves).hex(),
                         "5dc9da79a70659a9ad559cb701ded9a2ab9d823aad2f4960cfe370eff4604328")
        self.assertEqual(w.merkle_root([]).hex(), hashlib.sha256(b"").hexdigest())

    def test_the_cosigned_message_is_the_c2sp_layout(self):
        body = w.checkpoint_body("example.com/behind-the-sofa", 20852163,
                                 base64.b64decode("CsUYapGGPo4dkMgIAUqom/Xajj7h2fB2MPA3j2jxq2I="))
        self.assertEqual(w.cosigned_message(1679315147, body),
                         b"cosignature/v1\ntime 1679315147\nexample.com/behind-the-sofa\n20852163\n"
                         b"CsUYapGGPo4dkMgIAUqom/Xajj7h2fB2MPA3j2jxq2I=\n")

    def test_bad_names_and_base64_are_refused(self):
        for name in ("", "a b", "a+b", "a\nb", "x" * 256):
            with self.assertRaises(w.Refused):
                w.check_name(name)
        for text in ("not base64!", "QQ", "QR=="):  # junk, unpadded, non-canonical
            with self.assertRaises(w.Refused):
                w.b64std_decode(text)


class TheServedKeyTest(unittest.TestCase):
    """The published witness key: its own document, its own purpose, in the JWKS."""

    def setUp(self):
        self.doc = json.loads((WELL / "analystos-witness-key.json").read_text())
        self.seal = json.loads((WELL / "analystos-seal-key.json").read_text())
        self.jwks = json.loads((WELL / "jwks.json").read_text())

    def test_the_published_file_checks_and_has_one_active_witness_key(self):
        self.assertEqual(w.validate_key_file(self.doc), [])
        active = [k for k in self.doc["keys"] if k["status"] == "active"]
        self.assertEqual(len(active), 1)
        self.assertEqual((active[0]["purpose"], active[0]["cosigner"]), ("log-witness", "analystos.dev/witness"))

    def test_it_is_not_the_seal_key_and_is_not_a_seal_key_file(self):
        seal_ids = {k["key_id"] for k in self.seal["keys"]}
        self.assertFalse(seal_ids & {k["key_id"] for k in self.doc["keys"]})
        self.assertTrue(validate_seal_key_file(self.doc), "the seal verifier must not accept the witness file")
        self.assertTrue(w.validate_key_file(self.seal), "the witness verifier must not accept the seal file")

    def test_both_keys_are_in_the_jwks_with_their_own_kid(self):
        kids = {k["kid"]: k["x"] for k in self.jwks["keys"]}
        for doc in (self.seal, self.doc):
            for key in doc["keys"]:
                if key["status"] == "active":
                    self.assertEqual(kids[key["key_id"]], key["public_key"])
        self.assertEqual(len(kids), len(self.jwks["keys"]))

    def test_a_tampered_key_file_is_refused(self):
        cases = {
            "private seed": lambda d: d["keys"][0].__setitem__("seed", "AAAA"),
            "nested private": lambda d: d.__setitem__("extra", {"d": "x"}),
            "wrong purpose": lambda d: d.__setitem__("purpose", "report-seal"),
            "entry purpose": lambda d: d["keys"][0].__setitem__("purpose", "report-seal"),
            "wrong key id": lambda d: d["keys"][0].__setitem__("key_id", "0" * 16),
            "wrong vkey": lambda d: d["keys"][0].__setitem__("vkey", w.vkey("evil.example/w", b"\x01" * 32)),
            "wrong c2sp id": lambda d: d["keys"][0].__setitem__("c2sp_key_id", "00000000"),
            "duplicate": lambda d: d["keys"].append(copy.deepcopy(d["keys"][0])),
            "none active": lambda d: d["keys"][0].__setitem__("status", "retired"),
            "format": lambda d: d.__setitem__("format", "analystos-seal-key/1"),
        }
        for name, edit in cases.items():
            doc = copy.deepcopy(self.doc)
            edit(doc)
            self.assertTrue(w.validate_key_file(doc), name)


class VerifyTrustsOnlyTheServedKeyTest(unittest.TestCase):
    def setUp(self):
        self.ours, self.theirs = new_seed(), new_seed()
        self.key_file = key_file_for(self.ours)
        self.leaves = rows(13)
        self.head = head_of(self.leaves)
        self.good = w.cosign(self.head, {"leaves": self.leaves}, self.ours, self.key_file, now=NOW)

    def test_a_good_cosignature_verifies(self):
        got = w.verify_cosignature(self.good, self.key_file)
        self.assertEqual((got["size"], got["root"], got["time"]), (13, self.head["root"], NOW))

    def test_a_cosignature_carrying_its_own_key_is_refused(self):
        public = w.public_of(self.theirs)
        carried = {
            "vkey": w.vkey(w.COSIGNER, public),
            "public_key": w.b64u(public),
            "jwk": {"kty": "OKP", "crv": "Ed25519", "x": w.b64u(public)},
            "key_url": "https://evil.example/witness-key.json",
            "jwks_uri": "https://evil.example/jwks.json",
        }
        for field, value in carried.items():
            doc = sign_as(self.theirs, self.head)
            doc[field] = value
            with self.assertRaisesRegex(w.Refused, "carries a key"):
                w.verify_cosignature(doc, self.key_file)
            nested = sign_as(self.theirs, self.head)
            nested["unsigned_notes"] = {"by": {field: value}}
            with self.assertRaisesRegex(w.Refused, "carries a key"):
                w.verify_cosignature(nested, self.key_file)

    def test_even_its_own_valid_signature_does_not_help_a_foreign_key(self):
        doc = sign_as(self.theirs, self.head)  # carries nothing, signed correctly by another key
        with self.assertRaisesRegex(w.Refused, "no active key published"):
            w.verify_cosignature(doc, self.key_file)
        # The same document verifies when *its* key is the one the relying party pinned:
        # the key file decides, not the document.
        self.assertEqual(w.verify_cosignature(doc, key_file_for(self.theirs))["size"], 13)

    def test_the_seal_key_file_cannot_verify_a_cosignature(self):
        seal = json.loads((WELL / "analystos-seal-key.json").read_text())
        with self.assertRaisesRegex(w.Refused, "does not check"):
            w.verify_cosignature(self.good, seal)

    def test_a_retired_key_no_longer_verifies(self):
        with self.assertRaises(w.Refused):
            w.verify_cosignature(self.good, key_file_for(self.ours, status="retired"))

    def test_only_the_pinned_url_is_fetched(self):
        fetched = []

        def get(url, **_):
            fetched.append(url)
            return self.key_file

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            doc = dict(self.good, how_to_verify="see https://evil.example/key.json")
            path.write_text(json.dumps(doc))
            real = w.get_json
            w.get_json = get
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(w.main(["verify", str(path)]), 0)
            finally:
                w.get_json = real
        self.assertEqual(fetched, ["https://analystos.dev/.well-known/analystos-witness-key.json"])

    def test_every_edit_breaks_it(self):
        edits = {
            "size": lambda d: d.__setitem__("size", 14),
            "root": lambda d: d.__setitem__("root", "0x" + "ab" * 32),
            "time": lambda d: d.__setitem__("time", NOW + 1),
            "cosigner": lambda d: d.__setitem__("cosigner", "evil.example/w"),
            "witness": lambda d: d.__setitem__("witness", "org/someone-else"),
            "origin": lambda d: d.__setitem__("origin", "evil.example/log"),
            "checkpoint": lambda d: d.__setitem__("checkpoint", d["checkpoint"].replace("\n13\n", "\n12\n")),
            "key_id": lambda d: d.__setitem__("key_id", "0" * 16),
            "format": lambda d: d.__setitem__("format", "analystos-witness/1"),
            "log": lambda d: d.__setitem__("log", "https://evil.example/log.json"),
            "head_source": lambda d: d.__setitem__("head_source", "https://evil.example/head"),
            "at": lambda d: d.__setitem__("at", "2020-01-01T00:00:00Z"),
            "float time": lambda d: d.__setitem__("time", float(d["time"])),
            "bool size": lambda d: d.__setitem__("size", True),
            "a claim nobody signed": lambda d: d.__setitem__("extends", {"size": 1, "root": d["root"]}),
            "signature": lambda d: d.__setitem__("cosignature", d["cosignature"][:-6] + (
                "AAAAA=" if not d["cosignature"].endswith("AAAAA=") else "BBBBB=")),
            "line name": lambda d: d.__setitem__("cosignature", d["cosignature"].replace(
                w.COSIGNER, "analystos.dev/other")),
        }
        for name, edit in edits.items():
            doc = copy.deepcopy(self.good)
            edit(doc)
            with self.assertRaises(w.Refused, msg=name):
                w.verify_cosignature(doc, self.key_file)

    def test_a_time_or_signature_moved_between_fields_is_refused(self):
        doc = sign_as(self.ours, self.head, now=NOW + 60)
        doc["time"] = NOW
        with self.assertRaisesRegex(w.Refused, "time"):
            w.verify_cosignature(doc, self.key_file)


class CosignChecksBeforeSigningTest(unittest.TestCase):
    def setUp(self):
        self.seed = new_seed()
        self.key_file = key_file_for(self.seed)
        self.leaves = rows(21)
        self.head = head_of(self.leaves)

    def refused(self, head, leaves, previous=None, pattern=""):
        with self.assertRaisesRegex(w.Refused, pattern):
            w.cosign(head, {"leaves": leaves}, self.seed, self.key_file, previous, NOW)

    def test_the_root_must_rebuild_from_the_leaves(self):
        self.refused(dict(self.head, root="0x" + "00" * 32), self.leaves, pattern="rebuild")
        edited = copy.deepcopy(self.leaves)
        edited[5]["ref"] = "r5-edited"
        self.refused(self.head, edited, pattern="rebuild")

    def test_a_short_or_malformed_stream_is_refused(self):
        self.refused(self.head, self.leaves[:20], pattern="fewer")
        for bad in ({"hash": "0x00"}, "row", dict(self.leaves[3], time=3), dict(self.leaves[3], ref="a|b")):
            leaves = list(self.leaves)
            leaves[3] = bad
            self.refused(self.head, leaves, pattern="leaf 3")
        with self.assertRaises(w.Refused):
            w.cosign(self.head, {"rows": self.leaves}, self.seed, self.key_file, None, NOW)

    def test_a_head_that_names_another_log_or_is_malformed_is_refused(self):
        with self.assertRaisesRegex(w.Refused, "the log moved"):
            w.check_head({"head": self.head, "log": "https://evil.example/log.json"})
        for head in ({"size": -1, "root": self.head["root"]}, {"size": True, "root": self.head["root"]},
                     {"size": 3, "root": "0xABC"}, {"size": 3, "root": self.head["root"].upper()}):
            with self.assertRaises(w.Refused):
                w.check_head({"head": head, "log": LOG})

    def test_a_smaller_head_is_a_fork_and_is_not_signed(self):
        previous = head_of(self.leaves)
        self.refused(head_of(self.leaves, 20), self.leaves, previous, pattern="FORK: the head shrank")

    def test_a_rewritten_prefix_is_a_fork_and_is_not_signed(self):
        previous = head_of(self.leaves, 10)
        rewritten = copy.deepcopy(self.leaves)
        rewritten[2]["hash"] = "0x" + "11" * 32
        self.refused(head_of(rewritten), rewritten, previous, pattern="FORK: the first 10")

    def test_a_grown_log_extends_the_last_head(self):
        previous = head_of(self.leaves, 8)
        doc = w.cosign(self.head, {"leaves": self.leaves}, self.seed, self.key_file, dict(previous, time=NOW), NOW)
        self.assertEqual(doc["unsigned_notes"]["extends"], previous)
        self.assertEqual(doc["unsigned_notes"]["leaves_read"], 21)

    def test_time_never_goes_back(self):
        previous = dict(head_of(self.leaves, 8), time=NOW)
        with self.assertRaisesRegex(w.Refused, "before the last cosignature"):
            w.cosign(self.head, {"leaves": self.leaves}, self.seed, self.key_file, previous, NOW - 1)

    def test_a_seed_that_is_not_the_published_key_signs_nothing(self):
        with self.assertRaisesRegex(w.Refused, "not the active published"):
            w.cosign(self.head, {"leaves": self.leaves}, new_seed(), self.key_file, None, NOW)
        with self.assertRaises(w.Refused):
            w.cosign(self.head, {"leaves": self.leaves}, b"short", self.key_file, None, NOW)

    def test_the_document_carries_no_key_and_names_where_to_get_one(self):
        doc = w.cosign(self.head, {"leaves": self.leaves}, self.seed, self.key_file, None, NOW)
        self.assertEqual(list(w._carried_keys(doc)), [])
        self.assertIn("/.well-known/analystos-witness-key.json", doc["how_to_verify"])
        self.assertEqual(doc["origin"], "flashynetwork.com/.well-known/notary-log.json")


class CommandsTest(unittest.TestCase):
    """keygen and cosign end to end with a fake Keychain and a fake network."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.key_path = self.dir / "analystos-witness-key.json"
        self.out = self.dir / "cosignature.json"
        self.state = self.dir / "state" / "last.json"
        self.keychain = FakeKeychain()

    def tearDown(self):
        self.tmp.cleanup()

    def network(self, leaves, size=None):
        head = head_of(leaves, size)

        def get(url, limit=None):
            if url == w.API:
                return {"head": head, "log": LOG, "size": head["size"]}
            if url == LOG:
                return {"notary": "1", "leaves": leaves}
            raise AssertionError(f"fetched {url}")

        return get

    def secret_forms(self):
        seed = bytes.fromhex(self.keychain.value)
        return {seed.hex(), seed.hex().upper(), base64.b64encode(seed).decode().rstrip("="),
                base64.urlsafe_b64encode(seed).decode().rstrip("=")}

    def test_keygen_then_cosign_twice_and_the_seed_is_never_written_or_printed(self):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            made = w.cmd_keygen(self.key_path, run=self.keychain, today="2026-12-17")
            first = w.cmd_cosign(self.out, self.key_path, get=self.network(rows(9)), run=self.keychain, now=NOW,
                                 state=self.state, first=True)
            second = w.cmd_cosign(self.dir / "elsewhere.json", self.key_path, get=self.network(rows(15)),
                                  run=self.keychain, now=NOW + 60, state=self.state)
        self.assertEqual(first["size"], 9)
        self.assertEqual(second["unsigned_notes"]["extends"], {"size": 9, "root": first["root"]})
        self.assertEqual(made["key_id"], first["key_id"])
        written = (self.key_path.read_text() + self.out.read_text() + self.state.read_text()
                   + printed.getvalue() + json.dumps(made))
        for form in self.secret_forms():
            self.assertNotIn(form, written)
        # The seed went to the Keychain on stdin, never on a command line.
        for args, _ in self.keychain.calls:
            for form in self.secret_forms():
                self.assertNotIn(form, " ".join(args))
        self.assertEqual(w.verify_cosignature(json.loads(self.state.read_text()),
                                              json.loads(self.key_path.read_text()))["size"], 15)

    def test_keygen_refuses_to_replace_a_key(self):
        w.cmd_keygen(self.key_path, run=self.keychain, today="2026-12-17")
        with self.assertRaisesRegex(w.Refused, "exists"):
            w.cmd_keygen(self.key_path, run=self.keychain)
        self.key_path.unlink()
        with self.assertRaisesRegex(w.Refused, "already holds"):
            w.cmd_keygen(self.key_path, run=self.keychain)

    def test_a_fork_writes_nothing_and_keeps_the_last_cosignature(self):
        w.cmd_keygen(self.key_path, run=self.keychain, today="2026-12-17")
        w.cmd_cosign(self.out, self.key_path, get=self.network(rows(9)), run=self.keychain, now=NOW,
                     state=self.state, first=True)
        before = (self.out.read_text(), self.state.read_text())
        forked = rows(12)
        forked[1]["ref"] = "rewritten"
        for out in (self.out, self.dir / "another-out.json"):  # a different --out does not reset it
            with self.assertRaisesRegex(w.Refused, "FORK"):
                w.cmd_cosign(out, self.key_path, get=self.network(forked), run=self.keychain, now=NOW + 60,
                             state=self.state)
        self.assertEqual((self.out.read_text(), self.state.read_text()), before)
        self.assertFalse((self.dir / "another-out.json").exists())

    def test_without_the_fork_record_nothing_is_signed_unless_first(self):
        w.cmd_keygen(self.key_path, run=self.keychain, today="2026-12-17")
        with self.assertRaisesRegex(w.Refused, "no record of the last head"):
            w.cmd_cosign(self.out, self.key_path, get=self.network(rows(4)), run=self.keychain, now=NOW,
                         state=self.state)
        self.assertFalse(self.out.exists())
        w.cmd_cosign(self.out, self.key_path, get=self.network(rows(4)), run=self.keychain, now=NOW,
                     state=self.state, first=True)
        with self.assertRaisesRegex(w.Refused, "--first, but"):
            w.cmd_cosign(self.out, self.key_path, get=self.network(rows(5)), run=self.keychain, now=NOW + 1,
                         state=self.state, first=True)

    def test_the_fork_record_survives_a_key_rotation(self):
        w.cmd_keygen(self.key_path, run=self.keychain, today="2026-12-17")
        w.cmd_cosign(self.out, self.key_path, get=self.network(rows(4)), run=self.keychain, now=NOW,
                     state=self.state, first=True)
        old = json.loads(self.key_path.read_text())["keys"][0]
        new = new_seed()
        self.keychain.value = new.hex()
        rotated = w.key_document([dict(old, status="retired"), w.key_entry(w.public_of(new), "2026-12-18")])
        self.key_path.write_text(json.dumps(rotated))
        doc = w.cmd_cosign(self.out, self.key_path, get=self.network(rows(6)), run=self.keychain, now=NOW + 5,
                           state=self.state)
        self.assertEqual(doc["unsigned_notes"]["extends"]["size"], 4)
        with self.assertRaises(w.Refused):  # a relying party still accepts only active keys
            w.verify_cosignature(json.loads(self.state.read_text()) | {"key_id": old["key_id"]}, rotated)

    def test_no_keychain_item_signs_nothing(self):
        self.key_path.write_text(json.dumps(key_file_for(new_seed())))
        with self.assertRaisesRegex(w.Refused, "no witness key in the Keychain"):
            w.cmd_cosign(self.out, self.key_path, get=self.network(rows(3)), run=self.keychain, now=NOW,
                         state=self.state, first=True)
        self.assertFalse(self.out.exists())

    def test_a_keychain_error_does_not_echo_its_output(self):
        def run(args, input=None, capture_output=False):
            return SimpleNamespace(returncode=1, stdout=b"secret-looking-echo", stderr=b"secret-looking-echo")

        with self.assertRaises(w.Refused) as caught:
            w.keychain_store_seed(b"\x07" * 32, run)
        self.assertNotIn("secret-looking-echo", str(caught.exception))
        self.assertNotIn("07" * 32, str(caught.exception))

    def test_a_keychain_read_error_prints_no_output_of_it(self):
        def run(args, input=None, capture_output=False):
            return SimpleNamespace(returncode=0, stdout=b"zz-not-hex-" + b"ab" * 40, stderr=b"")

        self.key_path.write_text(json.dumps(key_file_for(new_seed())))
        err = io.StringIO()
        real_cmd = w.cmd_cosign
        w.cmd_cosign = lambda **kw: real_cmd(key_path=self.key_path, get=self.network(rows(2)), run=run,
                                             state=self.state, **kw)
        try:
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(err):
                self.assertEqual(w.main(["cosign", "--out", str(self.out), "--first"]), 1)
        finally:
            w.cmd_cosign = real_cmd
        self.assertIn("not a hex seed", err.getvalue())
        self.assertNotIn("ab" * 40, err.getvalue())

    def test_only_https_is_fetched(self):
        with self.assertRaises(ValueError):
            w.get_json("http://flashynetwork.com/.well-known/notary-log.json")


if __name__ == "__main__":
    unittest.main()
