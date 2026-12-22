"""Pull manufacturers from the Partner Portal into the matcher projection."""
import json, os, re, urllib.request
from datetime import datetime, timezone
from typing import Any, Dict, List

BASE_URL = os.getenv("BASE44_API_URL", "https://base44.app")
PARTNER_APP_ID = os.getenv("PARTNER_APP_ID", "6a6e0ff6d6f73c86c80473eb")
TOKEN_ENV = "BASE44_READ_TOKEN"

PROCESS_ALIASES = {
    "metal_3d_printing": "metal_3d",
    "plastic_3d_printing": "plastic_3d",
    "cnc_machining": "cnc",
    "injection_moulding": "injection_molding",
    "urethane_and_silicone_casting": "urethane_casting",
    "sheet_metal_cutting": "sheet_cutting",
}


def _norm(v: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(v or "").lower()).strip("_")


def _process_key(label: str) -> str:
    k = _norm(label)
    return PROCESS_ALIASES.get(k, k)


def _epoch_ms(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value).replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return 0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def fetch_manufacturers(token: str, limit: int = 500) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    skip = 0
    while True:
        url = f"{BASE_URL}/api/apps/{PARTNER_APP_ID}/entities/Manufacturer?limit={limit}&skip={skip}"
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        data = json.loads(urllib.request.urlopen(req, timeout=30).read().decode())
        items = data if isinstance(data, list) else (data.get("data") or data.get("items") or [])
        if not items:
            break
        rows += items
        skip += len(items)
        if len(items) < limit:
            break
    return rows


def build_projection(rec: Dict[str, Any]) -> Dict[str, Any]:
    structured = rec.get("capabilities") or []
    capabilities: List[Dict[str, Any]] = []

    if structured:
        capabilities = structured
    else:
        families = [{"family_key": _norm(m), "grades": ["*"]} for m in (rec.get("materials") or []) if _norm(m)]
        for p in (rec.get("processes") or []):
            key = _process_key(p)
            if not key:
                continue
            capabilities.append({
                "process_key": key,
                "technology_key": key,
                "variants": [],
                "materials": families,
                "finish_keys": [],
                "max_part_size": rec.get("max_part_size"),
                "min_part_size": rec.get("min_part_size"),
                "max_part_weight_kg": None,
                "min_tolerance_mm": rec.get("min_tolerance_mm"),
                "min_quantity": rec.get("min_quantity"),
                "max_quantity": rec.get("max_quantity"),
                "accepts_2d_drawing": None,
                "accepts_custom_notes": None,
            })

    return {
        "manufacturer_id": rec.get("id"),
        "revision": _epoch_ms(rec.get("updated_date")),
        "deleted": False,
        "status": "active" if rec.get("status") == "active" else "inactive",
        "country": rec.get("country"),
        "city": rec.get("city"),
        "capabilities": capabilities,
        "finishes": rec.get("finishes") or [],
        "certifications": rec.get("certifications") or [],
        "metrics": {},
    }


def run_sync(store) -> Dict[str, Any]:
    token = os.getenv(TOKEN_ENV)
    if not token:
        return {"ok": False, "reason": f"{TOKEN_ENV} is not configured"}
    rows = fetch_manufacturers(token)
    pushed = skipped = 0
    errors: List[str] = []
    for rec in rows:
        try:
            payload = build_projection(rec)
            if not payload["capabilities"]:
                skipped += 1
                continue
            store.upsert(payload)
            pushed += 1
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{rec.get('id')}: {str(exc)[:120]}")
    return {
        "ok": True,
        "fetched": len(rows),
        "pushed": pushed,
        "skipped_no_capabilities": skipped,
        "projection_size": len(store.all()),
        "errors": errors[:5],
    }
