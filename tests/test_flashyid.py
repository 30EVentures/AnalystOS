"""Slice 137 - verifying what flashyID signs, from its discovery document and keys alone, and the
nightly canary on its signing key. No test reaches the network: fetches are replaced by a dict."""

import base64
import json
import unittest
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from analystos.identity import flashyid as f

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures" / "flashyid"
REAL_JWKS = json.loads((FIX / "jwks.json").read_text())
REAL_FEED = (FIX / "revocations.jws").read_text().strip()
REAL_DISCOVERY = json.loads((FIX / "openid-configuration.json").read_text())
ISSUER = "https://id.flashyid.com"
NOW = 1795905600  # 2026-11-28, just after the captured feed was issued


def b64(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def enc(obj):
    return b64(json.dumps(obj, separators=(",", ":")).encode())


class Signer:
    def __init__(self, kid="test-key"):
        self.key = Ed25519PrivateKey.generate()
        self.kid = kid
        raw = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.jwk = {"kty": "OKP", "crv": "Ed25519", "x": b64(raw), "kid": kid, "use": "sig", "alg": "EdDSA"}

    def sign(self, payload, header=None):
        head = enc(header if header is not None else {"alg": "EdDSA", "kid": self.kid})
        body = enc(payload)
        return f"{head}.{body}.{b64(self.key.sign(f'{head}.{body}'.encode()))}"


def claims(**over):
    out = {"iss": ISSUER, "aud": "analystos", "sub": "person-123", "iat": NOW - 10, "exp": NOW + 300}
    out.update(over)
    return {k: v for k, v in out.items() if v is not None}


class JwsTest(unittest.TestCase):
    def setUp(self):
        self.s = Signer()
        self.jwks = {"keys": [self.s.jwk]}

    def refused(self, token, reason, **kw):
        with self.assertRaisesRegex(f.Refused, reason):
            f.verify_id_token(token, kw.pop("jwks", self.jwks), issuer=ISSUER, audience="analystos", now=NOW, **kw)

    def test_a_valid_id_token_verifies_and_returns_its_claims(self):
        got = f.verify_id_token(self.s.sign(claims()), self.jwks, issuer=ISSUER, audience="analystos", now=NOW)
        self.assertEqual(got["sub"], "person-123")

    def test_every_other_algorithm_is_refused(self):
        for alg in ("none", "HS256", "RS256", "ES256", "eddsa", None):
            with self.subTest(alg=alg):
                header = {"kid": self.s.kid} if alg is None else {"alg": alg, "kid": self.s.kid}
                self.refused(self.s.sign(claims(), header=header), "is not accepted")
        unsigned = enc({"alg": "none"}) + "." + enc(claims()) + "."
        self.refused(unsigned, "not accepted")

    def test_keys_are_chosen_by_kid_and_must_be_ed25519(self):
        self.refused(self.s.sign(claims(), header={"alg": "EdDSA", "kid": "other"}), "no published key")
        self.refused(self.s.sign(claims(), header={"alg": "EdDSA"}), "names no key id")
        for bad in ({"kty": "EC", "crv": "P-256"}, {"crv": "X25519"}, {"use": "enc"}, {"alg": "ES256"}, {"d": "secret"},
                    {"x": b64(b"short")}):
            with self.subTest(bad=bad):
                self.refused(self.s.sign(claims()), "key", jwks={"keys": [dict(self.s.jwk, **bad)]})
        self.refused(self.s.sign(claims()), "more than one", jwks={"keys": [self.s.jwk, self.s.jwk]})
        other = Signer(kid=self.s.kid)  # same kid, different key: the signature must not verify
        self.refused(self.s.sign(claims()), "does not verify", jwks={"keys": [other.jwk]})

    def test_a_critical_header_is_refused(self):
        self.refused(self.s.sign(claims(), header={"alg": "EdDSA", "kid": self.s.kid, "crit": ["b64"]}), "critical")

    def test_tampering_and_malformed_tokens_are_refused(self):
        token = self.s.sign(claims())
        head, body, sig = token.split(".")
        self.refused(f"{head}.{enc(claims(sub='someone-else'))}.{sig}", "does not verify")
        flipped = sig[:20] + ("B" if sig[20] != "B" else "C") + sig[21:]
        self.refused(f"{head}.{body}.{flipped}", "does not verify")
        for spare in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_":
            twin = sig[:-1] + spare
            if twin != sig and base64.urlsafe_b64decode(twin + "==") == base64.urlsafe_b64decode(sig + "=="):
                self.refused(f"{head}.{body}.{twin}", "canonical")
                break
        else:
            self.fail("no non-canonical twin found")
        for bad in ("", "a.b", "a.b.c.d", f"{head}.{body}.{sig}=", f"{head}.@@.{sig}",
                    f"{b64(b'not json')}.{body}.{sig}", f"{enc([1])}.{body}.{sig}", 7):
            with self.subTest(bad=str(bad)[:20]):
                self.refused(bad, "")
        not_json_body = self.s.sign(claims())
        h, _, _ = not_json_body.split(".")
        raw = b64(b"[1,2]")
        sig2 = b64(self.s.key.sign(f"{h}.{raw}".encode()))
        self.refused(f"{h}.{raw}.{sig2}", "not a JSON object")

    def test_issuer_audience_and_times_are_checked(self):
        self.refused(self.s.sign(claims(iss="https://evil.example")), "issuer")
        self.refused(self.s.sign(claims(aud="someone-else")), "not for audience")
        self.refused(self.s.sign(claims(aud=None)), "no audience")
        self.refused(self.s.sign(claims(aud=["analystos", "other"], azp="analystos")), "besides this one")
        self.refused(self.s.sign(claims(aud=["analystos", ""])), "besides this one")
        self.refused(self.s.sign(claims(azp="evil-client")), "issued to")
        f.verify_id_token(self.s.sign(claims(aud=["analystos"], azp="analystos")), self.jwks,
                          issuer=ISSUER, audience="analystos", now=NOW)
        self.refused(self.s.sign(claims(sub=None)), "subject")
        self.refused(self.s.sign(claims(exp=NOW - 61)), "expired")
        self.refused(self.s.sign(claims(exp=None)), "exp")
        self.refused(self.s.sign(claims(exp=True)), "whole-number exp")
        self.refused(self.s.sign(claims(exp=str(NOW + 300))), "whole-number exp")
        self.refused(self.s.sign(claims(iat=float(NOW))), "whole-number iat")
        self.refused(self.s.sign(claims(iat=NOW + 120)), "future")
        self.refused(self.s.sign(claims(nbf=NOW + 120)), "not valid yet")
        f.verify_id_token(self.s.sign(claims(exp=NOW - 30)), self.jwks, issuer=ISSUER, audience="analystos", now=NOW)

    def test_nonce_and_max_age_are_checked_when_the_caller_asks(self):
        token = self.s.sign(claims(nonce="n-123", auth_time=NOW - 100))
        f.verify_id_token(token, self.jwks, issuer=ISSUER, audience="analystos", nonce="n-123", max_age=600, now=NOW)
        self.refused(token, "nonce", nonce="n-999")
        self.refused(self.s.sign(claims()), "nonce", nonce="n-123")
        self.refused(token, "older than max_age", max_age=10)
        self.refused(self.s.sign(claims()), "auth_time", max_age=600)

    def test_other_token_types_are_not_id_tokens(self):
        for typ in ("at+jwt", "logout+jwt", "JOSE"):
            with self.subTest(typ=typ):
                self.refused(self.s.sign(claims(), header={"alg": "EdDSA", "kid": self.s.kid, "typ": typ}), "not an ID token")
        self.refused(self.s.sign(claims(events={"http://schemas.openid.net/event/backchannel-logout": {}})), "events")
        f.verify_id_token(self.s.sign(claims(), header={"alg": "EdDSA", "kid": self.s.kid, "typ": "JWT"}),
                          self.jwks, issuer=ISSUER, audience="analystos", now=NOW)

    def test_hostile_input_is_refused_not_crashed_on(self):
        deep = b64(("[" * 100_000 + "]" * 100_000).encode())
        huge = b64(('{"alg":"EdDSA","kid":"test-key","x":' + "9" * 5000 + "}").encode())
        for token, reason in ((f"{deep}.{enc(claims())}.AA", "longer than"),
                              (f"{huge}.{enc(claims())}.AA", "not JSON"),
                              ("a" * 70_000, "longer than")):
            with self.subTest(reason=reason):
                self.refused(token, reason)
        nested = b64(("[" * 20_000 + "]" * 20_000).encode())  # under the length cap, deep enough to recurse
        self.refused(f"{nested}.{enc(claims())}.AA", "JSON")

    def test_leeway_is_bounded(self):
        for bad in (-1, 301, 1.5, True):
            with self.subTest(leeway=bad), self.assertRaises(ValueError):
                f.verify_id_token(self.s.sign(claims()), self.jwks, issuer=ISSUER, audience="analystos", now=NOW,
                                  leeway=bad)


class RealFeedTest(unittest.TestCase):
    """flashyID's own feed and keys, captured on 28 Nov 2026, as a test vector."""

    def test_the_captured_feed_verifies_offline(self):
        feed = f.verify_revocation_feed(REAL_FEED, REAL_JWKS, issuer=ISSUER, now=NOW)
        self.assertEqual((feed["typ"], feed["head"], feed["entries"]), ("revocation/1", 0, []))

    def test_an_old_copy_of_the_feed_is_refused(self):
        with self.assertRaisesRegex(f.Refused, "old copy"):
            f.verify_revocation_feed(REAL_FEED, REAL_JWKS, issuer=ISSUER, now=NOW + 365 * 86400)
        f.verify_revocation_feed(REAL_FEED, REAL_JWKS, issuer=ISSUER, max_age=None, now=NOW + 365 * 86400)

    def test_one_changed_byte_fails(self):
        head, body, sig = REAL_FEED.split(".")
        changed = body[:10] + ("A" if body[10] != "A" else "B") + body[11:]
        with self.assertRaises(f.Refused):
            f.verify_revocation_feed(f"{head}.{changed}.{sig}", REAL_JWKS, issuer=ISSUER, now=NOW)

    def test_the_feed_shape_is_checked(self):
        s = Signer()
        jwks = {"keys": [s.jwk]}
        good = {"typ": "revocation/1", "v": "revocation/1", "head": 1, "entries": ["x"], "iss": ISSUER, "iat": NOW}
        f.verify_revocation_feed(s.sign(good), jwks, issuer=ISSUER, now=NOW)
        for change, reason in (({"typ": "revocation/2"}, "revocation/1"), ({"iss": "https://x"}, "issuer"),
                               ({"head": -1}, "head"), ({"head": "1"}, "head"), ({"entries": {}}, "entries"),
                               ({"head": 0}, "more entries"), ({"iat": NOW + 600}, "future"),
                               ({"v": "revocation/0"}, "revocation/1"), ({"iat": NOW - 7200}, "old copy"),
                               ({"iat": 0}, "old copy")):
            with self.subTest(change=change), self.assertRaisesRegex(f.Refused, reason):
                f.verify_revocation_feed(s.sign(dict(good, **change)), jwks, issuer=ISSUER, now=NOW)


class CanaryTest(unittest.TestCase):
    def setUp(self):
        self.pin = f.load_pin()
        self.served = {ISSUER + "/.well-known/openid-configuration": json.dumps(REAL_DISCOVERY).encode(),
                       self.pin["jwks_uri"]: json.dumps(REAL_JWKS).encode(),
                       ISSUER + f.REVOCATION_PATH: REAL_FEED.encode()}

    def get(self, url):
        if url not in self.served:
            raise f.Refused(f"{url} answered 404")
        value = self.served[url]
        if isinstance(value, Exception):
            raise value
        return value

    def run_canary(self):
        return f.canary(self.pin, get=self.get, now=NOW)

    def feed_payload(self):
        return json.loads(base64.urlsafe_b64decode(REAL_FEED.split(".")[1] + "=="))

    def test_the_pin_is_the_key_that_signed_the_captured_feed(self):
        self.assertEqual(self.pin["issuer"], ISSUER)
        self.assertEqual(self.pin["thumbprint"], f.thumbprint(f.key_for(REAL_JWKS, self.pin["kid"])))
        self.assertIn("ok: flashyID feed verified under the pinned key", self.run_canary())

    def test_a_new_key_is_an_alarm(self):
        s = Signer(kid="new-key")
        self.served[self.pin["jwks_uri"]] = json.dumps({"keys": [s.jwk]}).encode()
        self.served[ISSUER + f.REVOCATION_PATH] = s.sign(self.feed_payload()).encode()
        with self.assertRaisesRegex(f.Refused, "key set changed"):
            self.run_canary()

    def test_a_key_added_beside_the_pinned_one_is_an_alarm(self):
        # the feed is still signed by the pinned key, but the added key could sign ID tokens
        extra = Signer(kid="added-key")
        self.served[self.pin["jwks_uri"]] = json.dumps({"keys": REAL_JWKS["keys"] + [extra.jwk]}).encode()
        with self.assertRaisesRegex(f.Refused, r"key set changed \(added or changed: \['added-key'\]"):
            self.run_canary()

    def test_the_signing_kid_must_be_the_pinned_one(self):
        s = Signer(kid="second")
        pin = dict(self.pin, keys=self.pin["keys"] + [{"kid": "second", "thumbprint": f.thumbprint(s.jwk)}])
        self.served[self.pin["jwks_uri"]] = json.dumps({"keys": REAL_JWKS["keys"] + [s.jwk]}).encode()
        self.served[ISSUER + f.REVOCATION_PATH] = s.sign(self.feed_payload()).encode()
        with self.assertRaisesRegex(f.Refused, "signing key changed"):
            f.canary(pin, get=self.get, now=NOW)

    def test_the_canary_checks_the_feed_shape(self):
        s = Signer(kid="only")
        pin = dict(self.pin, kid="only", thumbprint=f.thumbprint(s.jwk),
                   keys=[{"kid": "only", "thumbprint": f.thumbprint(s.jwk)}])
        self.served[self.pin["jwks_uri"]] = json.dumps({"keys": [s.jwk]}).encode()
        self.served[ISSUER + f.REVOCATION_PATH] = s.sign(dict(self.feed_payload(), typ="other/1")).encode()
        with self.assertRaisesRegex(f.Refused, "revocation/1"):
            f.canary(pin, get=self.get, now=NOW)

    def test_a_different_key_under_the_same_kid_is_an_alarm(self):
        s = Signer(kid=self.pin["kid"])
        self.served[self.pin["jwks_uri"]] = json.dumps({"keys": [s.jwk]}).encode()
        self.served[ISSUER + f.REVOCATION_PATH] = s.sign(self.feed_payload()).encode()
        with self.assertRaisesRegex(f.Refused, "key set changed"):
            self.run_canary()

    def test_a_missing_key_a_bad_signature_or_moved_documents_fail(self):
        cases = [
            (self.pin["jwks_uri"], json.dumps({"keys": []}).encode(), "has no keys"),
            (ISSUER + f.REVOCATION_PATH, (REAL_FEED[:-4] + "AAAA").encode(), "does not verify"),
            (ISSUER + "/.well-known/openid-configuration",
             json.dumps(dict(REAL_DISCOVERY, jwks_uri="https://id.flashyid.com/keys2")).encode(), "moved the keys"),
            (ISSUER + "/.well-known/openid-configuration",
             json.dumps(dict(REAL_DISCOVERY, issuer="https://other.example")).encode(), "discovery names issuer"),
            (ISSUER + "/.well-known/openid-configuration",
             json.dumps(dict(REAL_DISCOVERY, id_token_signing_alg_values_supported=["EdDSA", "HS256"])).encode(), "EdDSA only"),
            (ISSUER + f.REVOCATION_PATH, f.Refused("https://id.flashyid.com/x redirects to https://evil"), "redirect"),
            (self.pin["jwks_uri"], f.Refused("https://id.flashyid.com/jwks could not be reached (URLError)"), "reached"),
        ]
        for url, value, reason in cases:
            with self.subTest(reason=reason):
                original = self.served[url]
                self.served[url] = value
                try:
                    with self.assertRaisesRegex(f.Refused, reason):
                        self.run_canary()
                finally:
                    self.served[url] = original

    def test_the_command_exits_non_zero_on_failure(self):
        from unittest.mock import patch
        with patch.object(f, "canary", side_effect=f.Refused("kid changed")):
            self.assertEqual(f.main(["canary"]), 1)
        with patch.object(f, "canary", return_value="ok"):
            self.assertEqual(f.main(["canary"]), 0)
        self.assertEqual(f.main([]), 2)

    def test_a_broken_pin_is_refused(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pin.json"
            with self.assertRaisesRegex(f.Refused, "cannot be read"):
                f.load_pin(path)
            path.write_text(json.dumps({k: v for k, v in self.pin.items() if k != "keys"}))
            with self.assertRaisesRegex(f.Refused, "list of keys"):
                f.load_pin(path)
            path.write_text(json.dumps(dict(self.pin, keys=[{"kid": "x", "thumbprint": "y"}])))
            with self.assertRaisesRegex(f.Refused, "not in the pinned key set"):
                f.load_pin(path)


class FetchTest(unittest.TestCase):
    def test_only_https_and_no_redirects(self):
        with self.assertRaisesRegex(f.Refused, "not https"):
            f.fetch("http://id.flashyid.com/jwks")
        import urllib.request
        handler = f._NoRedirect()
        req = urllib.request.Request("https://id.flashyid.com/jwks")
        with self.assertRaisesRegex(f.Refused, "redirects are refused"):
            handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/jwks")

    def test_the_default_opener_refuses_redirects_and_size(self):
        import urllib.request
        from unittest.mock import patch
        seen = []

        class Body:
            def __init__(self, size):
                self.size = size
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def read(self, n):
                return b"x" * min(n, self.size)

        class Opener:
            def __init__(self, size):
                self.size = size
            def open(self, request, timeout):
                return Body(self.size)

        real = urllib.request.build_opener
        with patch.object(urllib.request, "build_opener", lambda *h: seen.append(h) or Opener(10)):
            self.assertEqual(f.fetch("https://id.flashyid.com/jwks"), b"x" * 10)
        self.assertEqual(seen, [(f._NoRedirect,)])
        with self.assertRaisesRegex(f.Refused, "more than"):
            f.fetch("https://id.flashyid.com/jwks", opener=Opener(f.MAX_BYTES + 5))
        self.assertIs(urllib.request.build_opener, real)

    def test_an_unreachable_host_says_why(self):
        import urllib.error

        class Failing:
            def open(self, request, timeout):
                raise urllib.error.URLError("certificate verify failed")
        with self.assertRaisesRegex(f.Refused, "certificate verify failed"):
            f.fetch("https://id.flashyid.com/jwks", opener=Failing())

    def test_the_workflow_only_reads(self):
        wf = (ROOT / ".github" / "workflows" / "flashyid-canary.yml").read_text()
        self.assertIn("permissions:\n  contents: read", wf)
        self.assertNotIn("secrets.", wf)
        self.assertNotIn("git push", wf)
        self.assertIn("python3 -m analystos.identity.flashyid canary", wf)
        self.assertIn("cron:", wf)
        self.assertIn("persist-credentials: false", wf)


if __name__ == "__main__":
    unittest.main()
