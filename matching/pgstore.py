"""Postgres-backed manufacturer projection store.

The in-memory store lost the whole projection on every Railway redeploy, so
/matching answered "no_candidates" until the next sync pushed everything again.
This class keeps the same tiny API (upsert / delete / all / get / reconcile) but
writes through to Postgres and reloads from it on startup.

Reads still come from memory so /match keeps its latency. The revision guard
runs in SQL, so two instances writing the same manufacturer cannot resurrect an
older revision.

Enabled only when DATABASE_URL is set; otherwise the caller keeps using the
in-memory store.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any, Dict, List, Optional

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

SCHEMA = """
CREATE TABLE IF NOT EXISTS match_manufacturers (
    manufacturer_id text PRIMARY KEY,
    revision bigint NOT NULL DEFAULT 0,
    payload jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
"""


def enabled() -> bool:
    return bool(DATABASE_URL)


def _connect():
    import psycopg

    return psycopg.connect(DATABASE_URL, connect_timeout=10)


def _jsonb(payload):
    from psycopg.types.json import Jsonb

    return Jsonb(payload)


class PgProjectionStore:
    """Same interface as ProjectionStore, backed by Postgres."""

    backend = "postgres"

    def __init__(self, dsn: Optional[str] = None):
        self.dsn = (dsn or DATABASE_URL).strip()
        self._data: Dict[str, Dict[str, Any]] = {}
        self._revision: Dict[str, int] = {}
        self._storage_error: Optional[str] = None
        self._ensure_schema()
        self._load()

    # ------------------------------------------------------------------ io
    def _conn(self):
        import psycopg

        return psycopg.connect(self.dsn, connect_timeout=10)

    def _ensure_schema(self) -> None:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(SCHEMA)
            conn.commit()

    def _load(self) -> None:
        try:
            with self._conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "select manufacturer_id, revision, payload from match_manufacturers"
                    )
                    rows = cur.fetchall()
                conn.commit()
            for manufacturer_id, revision, payload in rows:
                self._data[manufacturer_id] = payload
                self._revision[manufacturer_id] = int(revision or 0)
            self._storage_error = None
        except Exception as exc:  # a dead database must not stop the service
            self._storage_error = f"postgres load failed: {exc}"[:300]
            print(f"[match] {self._storage_error}")

    # -------------------------------------------------------------- writes
    def upsert(self, payload: Dict[str, Any]) -> str:
        mid = payload["manufacturer_id"]
        rev = int(payload.get("revision") or 0)

        if payload.get("deleted"):
            return "deleted" if self.delete(mid) else "stale"

        try:
            with self._conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        insert into match_manufacturers (manufacturer_id, revision, payload)
                        values (%s, %s, %s)
                        on conflict (manufacturer_id) do update
                            set revision = excluded.revision,
                                payload = excluded.payload,
                                updated_at = now()
                        where match_manufacturers.revision < excluded.revision
                        """,
                        (mid, rev, _jsonb(payload)),
                    )
                    applied = cur.rowcount > 0
                conn.commit()
            self._storage_error = None
        except Exception as exc:
            self._storage_error = f"postgres write failed: {exc}"[:300]
            print(f"[match] {self._storage_error}")
            return "error"

        if not applied:
            return "stale"

        self._data[mid] = payload
        self._revision[mid] = rev
        return "applied"

    def delete(self, manufacturer_id: str) -> bool:
        try:
            with self._conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "delete from match_manufacturers where manufacturer_id = %s",
                        (manufacturer_id,),
                    )
                    removed = cur.rowcount > 0
                conn.commit()
            self._storage_error = None
        except Exception as exc:
            self._storage_error = f"postgres delete failed: {exc}"[:300]
            print(f"[match] {self._storage_error}")
            return False

        self._data.pop(manufacturer_id, None)
        self._revision.pop(manufacturer_id, None)
        return removed

    # --------------------------------------------------------------- reads
    def all(self) -> List[Dict[str, Any]]:
        return list(self._data.values())

    def get(self, manufacturer_id: str) -> Optional[Dict[str, Any]]:
        return self._data.get(manufacturer_id)

    def reconcile(self) -> Dict[str, Any]:
        ids = sorted(self._data)
        blob = json.dumps([self._data[i] for i in ids], sort_keys=True, ensure_ascii=False)
        return {
            "count": len(ids),
            "checksum": hashlib.sha256(blob.encode()).hexdigest()[:16],
            "backend": "postgres",
            "storage_error": self._storage_error,
        }


def make_store():
    """Return the Postgres store when configured, else the in-memory one."""
    from .store import ProjectionStore

    if enabled():
        try:
            return PgProjectionStore()
        except Exception as exc:
            print(f"[match] postgres unavailable, using memory store: {exc}")
    return ProjectionStore()
