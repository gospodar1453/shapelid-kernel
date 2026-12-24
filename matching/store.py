"""Manufacturer projection store. In-memory with a revision guard.

Postgres can replace this class without touching the API: keep upsert/delete/all/reconcile.
"""
import hashlib, json
from typing import Dict, Any, List, Optional


class ProjectionStore:
    backend = "memory"

    def __init__(self):
        self._data: Dict[str, Dict[str, Any]] = {}

    def upsert(self, payload: Dict[str, Any]) -> str:
        mid = payload["manufacturer_id"]
        rev = int(payload.get("revision") or 0)
        current = self._data.get(mid)
        if current and int(current.get("revision") or 0) >= rev:
            return "stale"
        if payload.get("deleted"):
            self._data.pop(mid, None)
            return "deleted"
        self._data[mid] = payload
        return "applied"

    def delete(self, manufacturer_id: str) -> bool:
        return self._data.pop(manufacturer_id, None) is not None

    def all(self) -> List[Dict[str, Any]]:
        return list(self._data.values())

    def get(self, manufacturer_id: str) -> Optional[Dict[str, Any]]:
        return self._data.get(manufacturer_id)

    def reconcile(self) -> Dict[str, Any]:
        ids = sorted(self._data)
        blob = json.dumps([self._data[i] for i in ids], sort_keys=True, ensure_ascii=False)
        return {"count": len(ids), "checksum": hashlib.sha256(blob.encode()).hexdigest()[:16]}
