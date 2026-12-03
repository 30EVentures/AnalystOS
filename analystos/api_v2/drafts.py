"""Drafts a person approves before an engagement runs (Slice 151).

Owner-approved design, 2026-12-03: draft, approve, run. A draft is stored with the
digest of exactly what will run; a named person approves that digest with an approver
key only they hold; the run is single-use and runs the stored engagement, never one
sent again. Every state change is atomic:

    drafted --approve(digest, approver)--> approved --claim--> running --finish--> done

Two stores with one contract: ``MemoryDrafts`` (tests; a lock makes each change
atomic) and ``PostgresDrafts`` (``DATABASE_URL``, set by Vercel's Neon integration;
each change is one ``UPDATE ... WHERE status = ... RETURNING``). With neither, an
approval-required request is refused and nothing runs.

Approver keys: ``ANALYSTOS_APPROVER_KEYS`` is a JSON object of ``person/<slug>`` to
the sha256 (hex) of that person's key. The server never holds a key.
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone

DATABASE_ENV = ("DATABASE_URL", "POSTGRES_URL")
APPROVERS_ENV = "ANALYSTOS_APPROVER_KEYS"
DRAFT_TTL = timedelta(hours=24)
DRAFT_ID = re.compile(r"^[0-9a-f]{32}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
PERSON = re.compile(r"^person/[a-z0-9][a-z0-9-]{0,62}$")
MIN_KEY_CHARS = 32


def now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def draft_digest(engagement, budget, role, expires_at):
    """sha256 of exactly what will run: the accepted engagement, the budget, the role
    and the expiry, as canonical JSON. Approving this digest approves these bytes."""
    body = {"engagement": engagement, "budget": budget, "role": role, "expires_at": expires_at}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                          .encode("utf-8")).hexdigest()


# ── approver keys ────────────────────────────────────────────────────────────

def approvers(environ=None):
    """``{person id: sha256 hex}``. A malformed value is an error, never "no approvers"
    silently turning into "anyone may approve"."""
    raw = (environ if environ is not None else os.environ).get(APPROVERS_ENV, "").strip()
    if not raw:
        return {}
    table = json.loads(raw)
    if not isinstance(table, dict):
        raise ValueError(f"{APPROVERS_ENV} must be a JSON object of person/<slug> to sha256")
    for person, digest in table.items():
        if not PERSON.match(person) or not isinstance(digest, str) or not SHA256.match(digest):
            raise ValueError(f"{APPROVERS_ENV}: {person!r} must map to the sha256 hex of a key")
    return table


def approver_for(key, table, access_code=None):
    """The person a presented key belongs to, or ``None``. A key equal to the access
    code is never an approver key: whoever can start work may not approve it."""
    if not isinstance(key, str) or len(key) < MIN_KEY_CHARS:
        return None
    if access_code and hmac.compare_digest(key.encode(), access_code.encode()):
        return None
    presented = hashlib.sha256(key.encode("utf-8")).hexdigest()
    for person, digest in table.items():
        if hmac.compare_digest(presented, digest):
            return person
    return None


def new_key():
    """``(key, sha256)``: the key goes to the approver only; the digest to the server."""
    key = secrets.token_urlsafe(32)
    return key, hashlib.sha256(key.encode("utf-8")).hexdigest()


# ── the stores ───────────────────────────────────────────────────────────────

class MemoryDrafts:
    """The contract, in memory. Each method is atomic under one lock."""

    def __init__(self):
        self._rows, self._lock = {}, threading.Lock()

    def create(self, draft):
        with self._lock:
            if draft["id"] in self._rows:
                raise ValueError("draft id exists")
            self._rows[draft["id"]] = dict(draft, status="drafted", approver=None, approved_at=None,
                                           finished_at=None, outcome=None)
            return dict(self._rows[draft["id"]])

    def get(self, draft_id):
        with self._lock:
            row = self._rows.get(draft_id)
            return dict(row) if row else None

    def approve(self, draft_id, digest, approver, at):
        with self._lock:
            row = self._rows.get(draft_id)
            if not row or row["status"] != "drafted" or row["draft_sha256"] != digest or row["expires_at"] <= iso(at):
                return None
            row.update(status="approved", approver=approver, approved_at=iso(at))
            return dict(row)

    def claim(self, draft_id, at):
        with self._lock:
            row = self._rows.get(draft_id)
            if not row or row["status"] != "approved" or row["expires_at"] <= iso(at):
                return None
            row.update(status="running")
            return dict(row)

    def finish(self, draft_id, outcome, at):
        with self._lock:
            row = self._rows.get(draft_id)
            if not row or row["status"] != "running":
                return None
            row.update(status="done", outcome=outcome, finished_at=iso(at))
            return dict(row)


SCHEMA = """
CREATE TABLE IF NOT EXISTS engagement_drafts (
    id            text PRIMARY KEY CHECK (id ~ '^[0-9a-f]{32}$'),
    draft_sha256  text NOT NULL CHECK (draft_sha256 ~ '^[0-9a-f]{64}$'),
    role          text NOT NULL,
    engagement    jsonb NOT NULL,
    budget        jsonb NOT NULL,
    created_at    text NOT NULL,
    expires_at    text NOT NULL,
    status        text NOT NULL CHECK (status IN ('drafted', 'approved', 'running', 'done')),
    approver      text,
    approved_at   text,
    finished_at   text,
    outcome       text
)
"""
COLUMNS = ("id", "draft_sha256", "role", "engagement", "budget", "created_at", "expires_at", "status",
           "approver", "approved_at", "finished_at", "outcome")
RETURNING = "RETURNING " + ", ".join(COLUMNS)


class PostgresDrafts:
    """The same contract in Postgres. Times are ISO-8601 UTC strings with a ``Z``,
    which sort as time, so ``expires_at > %s`` compares instants."""

    def __init__(self, url, connect=None):
        self._url = url
        self._connect = connect
        self._ready = False

    def _conn(self):
        if self._connect is not None:
            return self._connect(self._url)
        import psycopg

        return psycopg.connect(self._url, autocommit=True, connect_timeout=10)

    def _one(self, sql, params):
        with self._conn() as conn:
            if not self._ready:
                conn.execute(SCHEMA)
                self._ready = True
            row = conn.execute(sql, params).fetchone()
        if row is None:
            return None
        out = dict(zip(COLUMNS, row))
        for key in ("engagement", "budget"):
            if isinstance(out[key], str):
                out[key] = json.loads(out[key])
        return out

    def create(self, draft):
        return self._one(
            "INSERT INTO engagement_drafts (id, draft_sha256, role, engagement, budget, created_at, expires_at, status) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, 'drafted') " + RETURNING,
            (draft["id"], draft["draft_sha256"], draft["role"], json.dumps(draft["engagement"]),
             json.dumps(draft["budget"]), draft["created_at"], draft["expires_at"]))

    def get(self, draft_id):
        return self._one("SELECT " + ", ".join(COLUMNS) + " FROM engagement_drafts WHERE id = %s", (draft_id,))

    def approve(self, draft_id, digest, approver, at):
        return self._one(
            "UPDATE engagement_drafts SET status = 'approved', approver = %s, approved_at = %s "
            "WHERE id = %s AND status = 'drafted' AND draft_sha256 = %s AND expires_at > %s " + RETURNING,
            (approver, iso(at), draft_id, digest, iso(at)))

    def claim(self, draft_id, at):
        return self._one(
            "UPDATE engagement_drafts SET status = 'running' "
            "WHERE id = %s AND status = 'approved' AND expires_at > %s " + RETURNING,
            (draft_id, iso(at)))

    def finish(self, draft_id, outcome, at):
        return self._one(
            "UPDATE engagement_drafts SET status = 'done', outcome = %s, finished_at = %s "
            "WHERE id = %s AND status = 'running' " + RETURNING,
            (outcome, iso(at), draft_id))


def from_env(environ=None):
    """The configured store, or ``None`` (no database: approval-required work is refused)."""
    env = environ if environ is not None else os.environ
    for name in DATABASE_ENV:
        url = (env.get(name) or "").strip()
        if url:
            return PostgresDrafts(url)
    return None


def new_draft(engagement, budget, role, at=None):
    at = at or now()
    expires_at = iso(at + DRAFT_TTL)
    return {"id": secrets.token_hex(16), "draft_sha256": draft_digest(engagement, budget, role, expires_at),
            "role": role, "engagement": engagement, "budget": budget, "created_at": iso(at),
            "expires_at": expires_at}


def public(row):
    """What a reviewer sees: everything needed to judge the draft, nothing else."""
    return {key: row[key] for key in ("id", "draft_sha256", "role", "engagement", "budget", "created_at",
                                       "expires_at", "status", "approver", "approved_at", "outcome")}
