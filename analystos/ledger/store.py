"""Where ledger entries live (Slice 154). Two stores with one contract:

- ``read_state(tenant, identity, asset)`` -> ``{"balance", "head_hash"}``
- ``append(proposed)`` -> ``(entry, deduplicated)``: the same (tenant, idempotency key)
  returns the stored entry and writes nothing; an entry whose ``previous_hash`` is not
  the chain's current head is refused (``ChainMoved``), so two writers that read the
  same head cannot both land.
- ``entries(tenant, identity, asset=None)`` -> oldest first.
- ``by_key(tenant, key)`` -> the entry or ``None``.

``MemoryLedger`` is for tests. ``PostgresLedger`` uses the database Vercel's Neon
integration sets (``DATABASE_URL``), the same one as the drafts (Slice 151).
"""

import json
import os
import threading

from analystos.ledger.core import LedgerError

DATABASE_ENV = ("DATABASE_URL", "POSTGRES_URL")


class ChainMoved(LedgerError):
    def __init__(self, ref):
        super().__init__("CHAIN_MOVED", f"the chain head of {'/'.join(ref[1:])} moved; re-read and retry")


class MemoryLedger:
    def __init__(self):
        self._rows, self._lock = [], threading.Lock()

    def _chain(self, tenant, identity, asset):
        return [e for e in self._rows if (e["tenant_id"], e["identity_id"], e["asset_id"]) == (tenant, identity, asset)]

    def read_state(self, tenant, identity, asset):
        with self._lock:
            chain = self._chain(tenant, identity, asset)
            return {"balance": chain[-1]["balance_after"] if chain else 0,
                    "head_hash": chain[-1]["hash"] if chain else None}

    def append(self, proposed):
        with self._lock:
            for entry in self._rows:
                if (entry["tenant_id"], entry["idempotency_key"]) == (proposed["tenant_id"], proposed["idempotency_key"]):
                    return dict(entry), True
            ref = (proposed["tenant_id"], proposed["identity_id"], proposed["asset_id"])
            chain = self._chain(*ref)
            if proposed["previous_hash"] != (chain[-1]["hash"] if chain else None):
                raise ChainMoved(ref)
            entry = dict(proposed, id=f"entry_{len(self._rows) + 1}")
            self._rows.append(entry)
            return dict(entry), False

    def entries(self, tenant, identity, asset=None):
        with self._lock:
            return [dict(e) for e in self._rows if e["tenant_id"] == tenant and e["identity_id"] == identity
                    and (asset is None or e["asset_id"] == asset)]

    def by_key(self, tenant, key):
        with self._lock:
            return next((dict(e) for e in self._rows if (e["tenant_id"], e["idempotency_key"]) == (tenant, key)), None)


SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger_entries (
    seq             bigserial PRIMARY KEY,
    tenant_id       text NOT NULL,
    identity_id     text NOT NULL,
    asset_id        text NOT NULL,
    amount          bigint NOT NULL CHECK (amount <> 0),
    balance_before  bigint NOT NULL,
    balance_after   bigint NOT NULL CHECK (balance_after = balance_before + amount),
    kind            text NOT NULL,
    source          jsonb NOT NULL,
    idempotency_key text NOT NULL,
    occurred_at     text NOT NULL,
    previous_hash   text,
    hash            text NOT NULL CHECK (hash ~ '^[0-9a-f]{64}$'),
    UNIQUE (tenant_id, idempotency_key)
);
CREATE UNIQUE INDEX IF NOT EXISTS ledger_entries_one_successor
    ON ledger_entries (tenant_id, identity_id, asset_id, COALESCE(previous_hash, ''));
"""
FIELDS = ("tenant_id", "identity_id", "asset_id", "amount", "balance_before", "balance_after", "kind", "source",
          "idempotency_key", "occurred_at", "previous_hash", "hash")
SELECT = "SELECT seq, " + ", ".join(FIELDS) + " FROM ledger_entries "


class PostgresLedger:
    """The same contract in Postgres. The two unique constraints do the work: one entry
    per (tenant, key), and one successor per chain head, so a lost race is refused by the
    database rather than by a read the other writer could interleave with."""

    def __init__(self, url, connect=None):
        self._url, self._connect, self._ready = url, connect, False

    def _conn(self):
        if self._connect is not None:
            return self._connect(self._url)
        import psycopg

        return psycopg.connect(self._url, autocommit=True, connect_timeout=10)

    def _run(self, sql, params, many=False):
        with self._conn() as conn:
            if not self._ready:
                conn.execute(SCHEMA)
                self._ready = True
            cursor = conn.execute(sql, params)
            rows = cursor.fetchall() if many else [cursor.fetchone()]
        return [self._entry(r) for r in rows if r is not None]

    @staticmethod
    def _entry(row):
        out = dict(zip(("seq",) + FIELDS, row))
        if isinstance(out["source"], str):
            out["source"] = json.loads(out["source"])
        out["id"] = f"entry_{out.pop('seq')}"
        return out

    def read_state(self, tenant, identity, asset):
        rows = self._run(SELECT + "WHERE tenant_id = %s AND identity_id = %s AND asset_id = %s "
                         "ORDER BY seq DESC LIMIT 1", (tenant, identity, asset))
        return {"balance": rows[0]["balance_after"] if rows else 0, "head_hash": rows[0]["hash"] if rows else None}

    def append(self, proposed):
        try:
            return self._append(proposed)
        except ChainMoved:
            # A writer racing us on the same key moves the head too. If that writer
            # recorded this key, this is a replay, not a lost race.
            existing = self.by_key(proposed["tenant_id"], proposed["idempotency_key"])
            if existing:
                return existing, True
            raise

    def _append(self, proposed):
        existing = self.by_key(proposed["tenant_id"], proposed["idempotency_key"])
        if existing:
            return existing, True
        state = self.read_state(proposed["tenant_id"], proposed["identity_id"], proposed["asset_id"])
        if proposed["previous_hash"] != state["head_hash"]:
            raise ChainMoved((proposed["tenant_id"], proposed["identity_id"], proposed["asset_id"]))
        params = tuple(json.dumps(proposed[f], sort_keys=True) if f == "source" else proposed[f] for f in FIELDS)
        try:
            rows = self._run("INSERT INTO ledger_entries (" + ", ".join(FIELDS) + ") VALUES ("
                             + ", ".join(["%s"] * len(FIELDS)) + ") ON CONFLICT (tenant_id, idempotency_key) "
                             "DO NOTHING RETURNING seq, " + ", ".join(FIELDS), params)
        except Exception as exc:  # the one-successor index: another writer took this head first
            if "ledger_entries_one_successor" in str(exc):
                raise ChainMoved((proposed["tenant_id"], proposed["identity_id"], proposed["asset_id"])) from exc
            raise
        if rows:
            return rows[0], False
        return self.by_key(proposed["tenant_id"], proposed["idempotency_key"]), True  # lost a race on the key

    def entries(self, tenant, identity, asset=None):
        if asset is None:
            return self._run(SELECT + "WHERE tenant_id = %s AND identity_id = %s ORDER BY seq", (tenant, identity),
                             many=True)
        return self._run(SELECT + "WHERE tenant_id = %s AND identity_id = %s AND asset_id = %s ORDER BY seq",
                         (tenant, identity, asset), many=True)

    def by_key(self, tenant, key):
        rows = self._run(SELECT + "WHERE tenant_id = %s AND idempotency_key = %s", (tenant, key))
        return rows[0] if rows else None


_BY_URL = {}


def from_env(environ=None):
    """The configured store, or ``None`` (no database: usage is not recorded). One store
    per URL for the life of the process, so the schema is set up once, not per request."""
    env = environ if environ is not None else os.environ
    for name in DATABASE_ENV:
        url = (env.get(name) or "").strip()
        if url:
            if url not in _BY_URL:
                _BY_URL[url] = PostgresLedger(url)
            return _BY_URL[url]
    return None
