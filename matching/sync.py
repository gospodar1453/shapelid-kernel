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


def build_projection(rec):
    """Map a Partner Portal Manufacturer record onto the matcher projection."""
    mid = rec.get("id")
    caps = []
    structured = rec.get("process_capabilities") or rec.get("capabilities") or []
    if structured:
        for c in structured:
            env = c.get("envelope") or {}
            caps.append({
                "process_key": c.get("process_key"),
                "technology_key": c.get("technology_key") or c.get("process_key"),
                "variants": c.get("variants") or [],
                "materials": c.get("materials") or [],
                "envelope": env,
                "max_part_size_mm": {k: env.get(f"max_{k}_mm") for k in ("x", "y", "z")},
                "max_part_weight_kg": env.get("max_weight_kg"),
                "tolerance_mm": c.get("tolerance_mm"),
                "min_tolerance_mm": c.get("tolerance_mm"),
                "quantity_min": c.get("quantity_min"),
                "quantity_max": c.get("quantity_max"),
                "min_quantity": c.get("quantity_min"),
                "max_quantity": c.get("quantity_max"),
                "lead_time_days": c.get("lead_time_days"),
                "completeness": c.get("completeness"),
            })
    else:
        fams = [{"family_key": _norm(m), "grades": ["*"]} for m in (rec.get("materials") or [])]
        for p in (rec.get("processes") or []):
            key = _process_key(p)
            caps.append({"process_key": key, "technology_key": key, "variants": [], "materials": fams,
                         "envelope": {}, "max_part_size_mm": {}, "max_part_weight_kg": None,
                         "tolerance_mm": None, "min_tolerance_mm": None, "quantity_min": None,
                         "quantity_max": None, "min_quantity": None, "max_quantity": None,
                         "lead_time_days": None, "completeness": None})
    return {
        "manufacturer_id": mid,
        "revision": _epoch_ms(rec.get("updated_date")),
        "deleted": False,
        "status": "active" if rec.get("status") == "active" else "inactive",
        "country": rec.get("country"),
        "city": rec.get("city"),
        "capabilities": caps,
        "finishes": rec.get("finishes") or [],
        "certifications": rec.get("certifications") or [],
        "industry_keys": [ _norm(x) for x in (rec.get("industry_expertise") or []) ],
        "accepts_2d_drawing": rec.get("accepts_2d_drawing"),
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
