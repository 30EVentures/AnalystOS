#!/usr/bin/env python3
"""AnalystOS as an outside witness of Flashy Network's transparency log (Slice 156).

    python3 tools/flashy_witness.py keygen                 make the witness key (once)
    python3 tools/flashy_witness.py cosign [--out PATH] [--first]   check the live head, then cosign it
    python3 tools/flashy_witness.py verify [PATH] [--key-file PATH]

Flashy plan item F-REC-10. Flashy's log publishes a head (size, root) that anyone can
rebuild from its leaf stream, and says itself that it is not tamper-evident until
someone outside Flashy cosigns it. This is that someone, and it checks before it signs:

  root     the RFC 6962 root over the first `size` leaves of the stream the head names
           (leaf rule as in tools/log_links.py) must equal the published root
  extends  the head must extend the last head this witness cosigned: never smaller,
           the old prefix must still rebuild to the old root, and time never goes
           back. A fork is reported and never signed. The last cosignature is kept
           outside the repo (~/.analystos/witness/flashy-log-last.json, beside the
           Keychain key it belongs with), so a fresh checkout or another --out cannot
           reset it; without it the tool refuses unless told --first
  key      the Keychain seed's public key must be the active key in
           site/.well-known/analystos-witness-key.json

The cosignature is C2SP tlog-cosignature v1 (Ed25519, signature type 0x04) over the
checkpoint `origin / size / base64(root)`, so any witness tooling that reads C2SP can
check it. The origin is the log URL Flashy's API names, without the scheme; Flashy has
not named an origin, and if it does this follows.

The key is the trust anchor, and it is never taken from the thing being verified:
`verify` reads keys only from the witness key document served at the one pinned URL
(or a key file the relying party chose), and refuses a cosignature that carries a key
or a key URL of its own.

The seed lives only in the macOS Keychain (service analystos-witness-key, account
analystos), stored and read through the `security` tool on stdin and stdout pipes: it
is never on a command line, in the environment, in a file, or printed. It is used for
nothing but cosigning log heads; report seals have their own key (Slice 86).

Exit 0 on success, 1 when something checked and was refused (including a fork),
2 when an input could not be read (nothing is concluded from an outage).
"""

import base64
import binascii
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.log_links import API, LOG, leaf_hash  # noqa: E402

KEY_PATH = ROOT / "site" / ".well-known" / "analystos-witness-key.json"
KEY_URL = "https://analystos.dev/.well-known/analystos-witness-key.json"
OUT = ROOT / "site" / "witness" / "flashy-log" / "cosignature.json"
STATE = Path.home() / ".analystos" / "witness" / "flashy-log-last.json"

KEY_FORMAT = "analystos-witness-key/1"
COSIGNATURE_FORMAT = "analystos-log-cosignature/1"
PURPOSE = "log-witness"
COSIGNER = "analystos.dev/witness"
ORIGIN = LOG.removeprefix("https://")
ORG = "analystos"
WITNESS = "org/analystos"
C2SP_COSIGNATURE = "https://c2sp.org/tlog-cosignature"

KEYCHAIN_SERVICE = "analystos-witness-key"
KEYCHAIN_ACCOUNT = "analystos"

SIG_TYPE_ED25519 = 0x01      # signed-note Ed25519 (used only by the spec's test vector)
SIG_TYPE_COSIGNATURE = 0x04  # tlog-cosignature v1, Ed25519
MAX_KEYS = 8
HEAD_MAX_BYTES = 2_000_000
LOG_MAX_BYTES = 256_000_000
UA = {"User-Agent": "analystos-witness/1"}

_ROOT_HEX = re.compile(r"^0x[0-9a-f]{64}$")
_B64U_KEY = re.compile(r"^[A-Za-z0-9_-]{43}$")
_KEY_ID = re.compile(r"^[0-9a-f]{16}$")
# Fields that would carry a key. A cosignature carries none: the relying party fetches
# the key itself, from the one place AnalystOS serves it.
CARRIED_KEY_FIELDS = frozenset({
    "public_key", "publicKey", "vkey", "jwk", "jwks", "key", "keys", "x", "key_url", "keyUrl",
    "jwks_uri", "jwksUri", "key_file", "verification_key", "verificationKey",
})
# Every field a cosignature may have. Anything else is refused rather than shown
# beside a valid signature as if it were signed. Only `unsigned_notes` and
# `how_to_verify` are not checked against the signature, and say so.
COSIGNATURE_FIELDS = frozenset({
    "format", "witness", "cosigner", "key_id", "origin", "log", "head_source", "size", "root", "time",
    "at", "checkpoint", "cosignature", "unsigned_notes", "how_to_verify",
})
_PRIVATE_FIELDS = frozenset({"d", "seed", "private_key", "privateKey", "secret", "secret_key"})


class Refused(Exception):
    """Something was read and does not check. Nothing is signed."""


class Unread(Exception):
    """An input could not be read; nothing is concluded from it."""


# ── encodings ────────────────────────────────────────────────────────────────

def b64std(raw):
    return base64.b64encode(raw).decode("ascii")


def b64std_decode(text):
    """Strict standard base64: canonical, padded, nothing else."""
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError, TypeError) as exc:
        raise Refused(f"not base64: {exc}") from exc
    if b64std(raw) != text:
        raise Refused("not canonical base64")
    return raw


def b64u(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64u_key(text):
    """32 raw bytes from a canonical unpadded base64url Ed25519 public key."""
    if not isinstance(text, str) or not _B64U_KEY.match(text):
        raise Refused("a public key is 43 base64url characters")
    raw = base64.urlsafe_b64decode(text + "=")
    if len(raw) != 32 or b64u(raw) != text:
        raise Refused("a public key is the canonical base64url of 32 bytes")
    return raw


def key_id(public):
    """The key id AnalystOS uses everywhere (seal key, JWKS kid): sha256 of the raw key, 16 hex."""
    return hashlib.sha256(public).hexdigest()[:16]


# ── C2SP signed-note / tlog-cosignature ──────────────────────────────────────

def check_name(name):
    if (not isinstance(name, str) or not name or len(name.encode("utf-8")) > 255
            or any(c.isspace() or c == "+" or ord(c) < 0x20 for c in name)):
        raise Refused(f"{name!r} is not a C2SP key name")
    return name


def c2sp_key_id(name, sig_type, public):
    """SHA-256(name || 0x0A || type || public key)[:4] (C2SP signed-note, tlog-checkpoint)."""
    return hashlib.sha256(check_name(name).encode("utf-8") + b"\n" + bytes([sig_type]) + public).digest()[:4]


def vkey(name, public, sig_type=SIG_TYPE_COSIGNATURE):
    return f"{name}+{c2sp_key_id(name, sig_type, public).hex()}+{b64std(bytes([sig_type]) + public)}"


def parse_vkey(text):
    """``(name, sig_type, public)`` from a vkey, checking its key id. For test vectors and
    for the published key file's own consistency; never for a key a cosignature carries."""
    name, kid_hex, material = text.split("+")
    raw = b64std_decode(material)
    if len(raw) != 33:
        raise Refused("a vkey carries a type byte and a 32-byte key")
    if c2sp_key_id(name, raw[0], raw[1:]).hex() != kid_hex:
        raise Refused("the vkey's key id does not match its key")
    return name, raw[0], raw[1:]


def checkpoint_body(origin, size, root):
    return f"{check_name(origin)}\n{size}\n{b64std(root)}\n".encode("utf-8")


def cosigned_message(timestamp, body):
    return f"cosignature/v1\ntime {timestamp}\n".encode("ascii") + body


def signature_line(name, kid4, timestamp, signature):
    return f"— {name} {b64std(kid4 + timestamp.to_bytes(8, 'big') + signature)}"


def parse_signature_line(line, name):
    prefix = f"— {name} "
    if not isinstance(line, str) or not line.startswith(prefix):
        raise Refused(f"the cosignature line is not signed by {name}")
    raw = b64std_decode(line[len(prefix):])
    if len(raw) != 4 + 8 + 64:
        raise Refused("a cosignature is a 4-byte key id, an 8-byte time and a 64-byte signature")
    return raw[:4], int.from_bytes(raw[4:12], "big"), raw[12:]


def ed25519_verify(public, signature, message):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        Ed25519PublicKey.from_public_bytes(public).verify(signature, message)
    except (InvalidSignature, ValueError):
        return False
    return True


# ── the log ──────────────────────────────────────────────────────────────────

def merkle_root(hashes):
    """RFC 6962 Merkle Tree Hash over leaf hashes (bytes)."""
    if not hashes:
        return hashlib.sha256(b"").digest()

    def mth(lo, hi):
        if hi - lo == 1:
            return hashes[lo]
        split = 1
        while split * 2 < hi - lo:
            split *= 2
        return hashlib.sha256(b"\x01" + mth(lo, lo + split) + mth(lo + split, hi)).digest()

    return mth(0, len(hashes))


def check_head(doc):
    """``{size, root}`` from the notary API's answer, or ``Refused``."""
    if not isinstance(doc, dict) or not isinstance(doc.get("head"), dict):
        raise Refused("the notary answer has no head")
    size, root = doc["head"].get("size"), doc["head"].get("root")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise Refused(f"head size {size!r} is not a count")
    if not isinstance(root, str) or not _ROOT_HEX.match(root):
        raise Refused(f"head root {root!r} is not 0x and 64 lowercase hex")
    if doc.get("log") != LOG:
        raise Refused(f"the head names log {doc.get('log')!r}, not {LOG}: the log moved; nothing is signed")
    return {"size": size, "root": root}


def leaf_hashes(stream, size):
    """The first ``size`` leaf hashes of the notary leaf stream, or ``Refused``."""
    leaves = stream.get("leaves") if isinstance(stream, dict) else None
    if not isinstance(leaves, list):
        raise Refused("the leaf stream has no leaves")
    if len(leaves) < size:
        raise Refused(f"the leaf stream holds {len(leaves)} leaves, fewer than the head's {size}")
    out = []
    for i, row in enumerate(leaves[:size]):
        if (not isinstance(row, dict)
                or not all(isinstance(row.get(f), str) for f in ("hash", "kind", "source", "time", "ref"))):
            raise Refused(f"leaf {i} is not a row of five strings")
        try:
            out.append(bytes.fromhex(leaf_hash(row).removeprefix("0x")))
        except ValueError as exc:
            raise Refused(f"leaf {i}: {exc}") from exc
    return out


def rebuild(head, stream, previous=None):
    """Check a head against the leaf stream and against the last cosigned head."""
    hashes = leaf_hashes(stream, head["size"])
    root = "0x" + merkle_root(hashes).hex()
    if root != head["root"]:
        raise Refused(f"the leaves rebuild to {root}, not the published root {head['root']}; nothing is signed")
    extends = None
    if previous is not None:
        if head["size"] < previous["size"]:
            raise Refused(f"FORK: the head shrank from {previous['size']} to {head['size']}; nothing is signed")
        old = "0x" + merkle_root(hashes[:previous["size"]]).hex()
        if old != previous["root"]:
            raise Refused(f"FORK: the first {previous['size']} leaves now rebuild to {old}, not the "
                          f"{previous['root']} this witness cosigned; nothing is signed")
        extends = {"size": previous["size"], "root": previous["root"]}
    return {"leaves_read": len(stream["leaves"]), "root_rebuilt": True, "extends": extends}


# ── the published key ────────────────────────────────────────────────────────

def _private_fields(value, where="$"):
    if isinstance(value, dict):
        for k, v in value.items():
            if k in _PRIVATE_FIELDS:
                yield f"{where}.{k}"
            yield from _private_fields(v, f"{where}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _private_fields(v, f"{where}[{i}]")


def key_entry(public, added, status="active"):
    return {
        "added": added,
        "algorithm": "ed25519",
        "c2sp_key_id": c2sp_key_id(COSIGNER, SIG_TYPE_COSIGNATURE, public).hex(),
        "cosigner": COSIGNER,
        "key_id": key_id(public),
        "public_key": b64u(public),
        "purpose": PURPOSE,
        "status": status,
        "vkey": vkey(COSIGNER, public),
    }


def key_document(entries):
    return {
        "cosignature_format": C2SP_COSIGNATURE,
        "format": KEY_FORMAT,
        "keys": entries,
        "note": ("Used only to cosign transparency-log heads after rebuilding them from their "
                 "leaves. Report seals are signed with a different key "
                 "(/.well-known/analystos-seal-key.json). Verify a cosignature against this file, "
                 "fetched from this URL, never against a key that arrives with the cosignature."),
        "org": ORG,
        "purpose": PURPOSE,
    }


def validate_key_file(doc):
    """Problems with a witness key document (empty means valid)."""
    if not isinstance(doc, dict):
        return ["a key file must be a JSON object"]
    problems = []
    if doc.get("format") != KEY_FORMAT:
        problems.append(f"format must be {KEY_FORMAT!r}")
    if doc.get("purpose") != PURPOSE:
        problems.append(f"purpose must be {PURPOSE!r}")
    if doc.get("org") != ORG:
        problems.append(f"org must be {ORG!r}")
    problems += [f"{w}: a key file must never contain a private key" for w in _private_fields(doc)]
    keys = doc.get("keys")
    if not isinstance(keys, list) or not keys or len(keys) > MAX_KEYS:
        return problems + [f"keys must be a list of 1 to {MAX_KEYS}"]
    seen = set()
    for i, key in enumerate(keys):
        try:
            if not isinstance(key, dict):
                raise Refused("must be an object")
            public = b64u_key(key.get("public_key"))
            if key != key_entry(public, key.get("added"), key.get("status")):
                raise Refused("does not match the entry its public key derives "
                              "(key_id, c2sp_key_id, cosigner, vkey, purpose, algorithm)")
            if key["status"] not in ("active", "retired"):
                raise Refused("status must be active or retired")
            if not isinstance(key["added"], str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", key["added"]):
                raise Refused("added must be a date")
            if key["key_id"] in seen:
                raise Refused("duplicate key_id")
            seen.add(key["key_id"])
        except Refused as exc:
            problems.append(f"keys[{i}]: {exc}")
    if not problems and not any(k["status"] == "active" for k in keys):
        problems.append("no active key")
    return problems


def active_keys(key_file, include_retired=False):
    problems = validate_key_file(key_file)
    if problems:
        raise Refused("the witness key file does not check: " + "; ".join(problems))
    wanted = ("active", "retired") if include_retired else ("active",)
    return [b64u_key(k["public_key"]) for k in key_file["keys"] if k["status"] in wanted]


def utc(timestamp):
    return datetime.datetime.fromtimestamp(timestamp, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── verify ───────────────────────────────────────────────────────────────────

def _carried_keys(value, where="$"):
    if isinstance(value, dict):
        for k, v in value.items():
            if k in CARRIED_KEY_FIELDS:
                yield f"{where}.{k}"
            yield from _carried_keys(v, f"{where}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _carried_keys(v, f"{where}[{i}]")


def verify_cosignature(doc, key_file, origin=ORIGIN, include_retired=False):
    """``{size, root, time, key_id}`` when ``doc`` is a cosignature by an active key in
    ``key_file``, else ``Refused``. ``key_file`` is what the relying party fetched from
    KEY_URL (or pinned); nothing in ``doc`` chooses the key. ``include_retired`` is for
    the witness reading its own last cosignature after a rotation."""
    keys = active_keys(key_file, include_retired)
    if not isinstance(doc, dict) or doc.get("format") != COSIGNATURE_FORMAT:
        raise Refused(f"not an {COSIGNATURE_FORMAT} document")
    carried = list(_carried_keys(doc))
    if carried:
        raise Refused(f"the cosignature carries a key ({', '.join(carried)}); a key is never taken from "
                      f"the thing it verifies: fetch {KEY_URL}")
    extra = sorted(set(doc) - COSIGNATURE_FIELDS)
    if extra:
        raise Refused(f"fields no cosignature has: {', '.join(extra)}")
    if doc.get("log") != LOG or doc.get("head_source") != API:
        raise Refused(f"the cosignature names log {doc.get('log')!r} / {doc.get('head_source')!r}, "
                      f"not {LOG} / {API}")
    if doc.get("cosigner") != COSIGNER or doc.get("witness") != WITNESS:
        raise Refused(f"the cosigner is {doc.get('cosigner')!r} / {doc.get('witness')!r}, "
                      f"not {COSIGNER} / {WITNESS}")
    if doc.get("origin") != origin:
        raise Refused(f"origin {doc.get('origin')!r} is not the log {origin}")
    head = check_head({"head": {"size": doc.get("size"), "root": doc.get("root")}, "log": LOG})
    kid4, timestamp, signature = parse_signature_line(doc.get("cosignature"), COSIGNER)
    if type(doc.get("time")) is not int or doc["time"] != timestamp or doc.get("at") != utc(timestamp):
        raise Refused("the document's time is not the time that was signed")
    body = checkpoint_body(origin, head["size"], bytes.fromhex(head["root"][2:]))
    if doc.get("checkpoint") != body.decode("utf-8"):
        raise Refused("the checkpoint text is not the one size and root describe")
    message = cosigned_message(timestamp, body)
    for public in keys:
        if c2sp_key_id(COSIGNER, SIG_TYPE_COSIGNATURE, public) == kid4:
            if not ed25519_verify(public, signature, message):
                raise Refused("the signature does not verify under the published witness key")
            if doc.get("key_id") != key_id(public):
                raise Refused("key_id names a different key from the one that signed")
            return {"size": head["size"], "root": head["root"], "time": timestamp, "key_id": key_id(public)}
    raise Refused(f"signed by no {'' if include_retired else 'active '}key published at analystos.dev")


# ── sign ─────────────────────────────────────────────────────────────────────

def public_of(seed):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    return Ed25519PrivateKey.from_private_bytes(seed).public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def cosign(head, stream, seed, key_file, previous=None, now=None):
    """The cosignature document for ``head``, after every check; ``Refused`` otherwise."""
    if not isinstance(seed, bytes) or len(seed) != 32:
        raise Refused("the witness seed is not 32 bytes")
    public = public_of(seed)
    if public not in active_keys(key_file):
        raise Refused("the Keychain key is not the active published witness key; nothing is signed")
    checked = rebuild(head, stream, previous)
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    timestamp = int(time.time() if now is None else now)
    if previous is not None and timestamp < previous["time"]:
        raise Refused(f"the clock reads {timestamp}, before the last cosignature's {previous['time']}; "
                      "nothing is signed")
    body = checkpoint_body(ORIGIN, head["size"], bytes.fromhex(head["root"][2:]))
    signature = Ed25519PrivateKey.from_private_bytes(seed).sign(cosigned_message(timestamp, body))
    doc = {
        "format": COSIGNATURE_FORMAT,
        "witness": WITNESS,
        "cosigner": COSIGNER,
        "key_id": key_id(public),
        "origin": ORIGIN,
        "log": LOG,
        "head_source": API,
        "size": head["size"],
        "root": head["root"],
        "time": timestamp,
        "at": utc(timestamp),
        "checkpoint": body.decode("utf-8"),
        "cosignature": signature_line(COSIGNER, c2sp_key_id(COSIGNER, SIG_TYPE_COSIGNATURE, public),
                                      timestamp, signature),
        "unsigned_notes": checked,
        "how_to_verify": ("Rebuild the C2SP cosignature/v1 message from origin, size, root and time, and "
                          "check the signature line against the active key of the witness key document "
                          "AnalystOS serves at /.well-known/analystos-witness-key.json on analystos.dev, "
                          "fetched by you. This document carries no key on purpose. unsigned_notes "
                          "and this text are not covered by the signature."),
    }
    verify_cosignature(doc, key_file)
    return doc


# ── the Keychain (macOS `security`, through pipes only) ──────────────────────

def keychain_has_seed(run=subprocess.run):
    """True when the Keychain holds a witness item. Reads attributes, not the secret."""
    out = run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", KEYCHAIN_ACCOUNT],
              capture_output=True)
    return out.returncode == 0


def keychain_read_seed(run=subprocess.run):
    out = run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", KEYCHAIN_ACCOUNT, "-w"],
              capture_output=True)
    if out.returncode != 0:
        raise Refused(f"no witness key in the Keychain (service {KEYCHAIN_SERVICE}); run keygen")
    try:
        seed = bytes.fromhex(out.stdout.decode("ascii").strip())
    except (UnicodeDecodeError, ValueError):
        raise Refused("the Keychain item is not a hex seed") from None
    if len(seed) != 32:
        raise Refused("the Keychain item is not a 32-byte seed")
    return seed


def keychain_store_seed(seed, run=subprocess.run):
    """Store the seed through `security -i` on stdin, so it is on no command line."""
    command = (f"add-generic-password -s {KEYCHAIN_SERVICE} -a {KEYCHAIN_ACCOUNT} "
               f"-l {KEYCHAIN_SERVICE} -w {seed.hex()}\n")
    out = run(["security", "-i"], input=command.encode("ascii"), capture_output=True)
    if out.returncode != 0:
        raise Refused("the Keychain did not take the seed")  # its output is not shown: it may echo


# ── network ──────────────────────────────────────────────────────────────────

def get_json(url, limit=HEAD_MAX_BYTES, timeout=60):
    if not url.startswith("https://"):
        raise ValueError(f"refusing {url!r}: only https")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as response:
            if response.status != 200:
                raise Unread(f"{url} answered {response.status}")
            data = response.read(limit + 1)
    except urllib.error.HTTPError as exc:
        raise Unread(f"{url} answered {exc.code}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise Unread(f"{url}: {type(exc).__name__}: {exc}") from exc
    if len(data) > limit:
        raise Unread(f"{url} is larger than {limit} bytes")
    try:
        return json.loads(data)
    except ValueError as exc:
        raise Unread(f"{url} is not JSON") from exc


def served_key_file(get=get_json):
    """The witness key document from the one URL AnalystOS serves it at."""
    return get(KEY_URL)


# ── commands ─────────────────────────────────────────────────────────────────

def _write(path, doc):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def cmd_keygen(key_path=KEY_PATH, run=subprocess.run, today=None):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key_path = Path(key_path)
    if key_path.exists():
        raise Refused(f"{key_path.name} exists; rotating the witness key is its own decision")
    if keychain_has_seed(run):
        raise Refused(f"the Keychain already holds {KEYCHAIN_SERVICE}; nothing was changed")
    seed = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    keychain_store_seed(seed, run)
    if keychain_read_seed(run) != seed:
        raise Refused("the Keychain did not give back the seed it was given; no key file was written")
    public = public_of(seed)
    added = today or datetime.date.today().isoformat()
    _write(key_path, key_document([key_entry(public, added)]))
    return {"key_id": key_id(public), "vkey": vkey(COSIGNER, public)}


def cmd_cosign(out=OUT, key_path=KEY_PATH, get=get_json, run=subprocess.run, now=None, state=STATE, first=False):
    key_file = json.loads(Path(key_path).read_text(encoding="utf-8"))
    state = Path(state)
    if state.exists():
        if first:
            raise Refused(f"--first, but {state} holds an earlier cosignature; nothing is signed")
        previous = verify_cosignature(json.loads(state.read_text(encoding="utf-8")), key_file,
                                      include_retired=True)
    elif first:
        previous = None
    else:
        raise Refused(f"no record of the last head this witness cosigned ({state}); without it a fork "
                      "cannot be seen. Restore it, or pass --first for the very first cosignature")
    head = check_head(get(API))
    stream = get(LOG, limit=LOG_MAX_BYTES)
    doc = cosign(head, stream, keychain_read_seed(run), key_file, previous, now)
    _write(state, doc)  # the fork record first: a later failure must not lose it
    _write(out, doc)
    return doc


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    command = argv[0] if argv else ""

    def option(name, default=None):
        if name in argv:
            i = argv.index(name)
            if i + 1 >= len(argv):
                raise ValueError(f"{name} needs a value")
            return argv[i + 1]
        return default

    try:
        if command == "keygen":
            made = cmd_keygen()
            print(f"witness key {made['key_id']} in the Keychain ({KEYCHAIN_SERVICE}); "
                  f"public half written to {KEY_PATH.relative_to(ROOT)}\n  vkey {made['vkey']}\n"
                  "Next: python3 tools/build_jwks.py")
            return 0
        if command == "cosign":
            out = Path(option("--out", OUT))
            doc = cmd_cosign(out=out, first="--first" in argv)
            extends = doc["unsigned_notes"]["extends"]
            print(f"cosigned head {doc['size']} {doc['root']} with key {doc['key_id']}"
                  f" (rebuilt from {doc['unsigned_notes']['leaves_read']} leaves"
                  f"{'; extends ' + str(extends['size']) if extends else ''}) -> {out}")
            return 0
        if command == "verify":
            rest = [a for i, a in enumerate(argv[1:], 1) if not a.startswith("--") and argv[i - 1] != "--key-file"]
            path = Path(rest[0]) if rest else OUT
            key_file_path = option("--key-file")
            key_file = (json.loads(Path(key_file_path).read_text(encoding="utf-8")) if key_file_path
                        else served_key_file(get_json))
            found = verify_cosignature(json.loads(path.read_text(encoding="utf-8")), key_file)
            print(f"verified: head {found['size']} {found['root']} cosigned at {found['time']} "
                  f"by {found['key_id']} ({'pinned file' if key_file_path else KEY_URL})")
            return 0
    except Refused as exc:
        print(f"flashy-witness: refused: {exc}", file=sys.stderr)
        return 1
    except (Unread, OSError, ValueError) as exc:
        print(f"flashy-witness: could not read an input ({exc}); nothing concluded", file=sys.stderr)
        return 2
    print(__doc__.split("\n\n")[0], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
