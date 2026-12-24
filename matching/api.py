"""FastAPI router. All endpoints are HMAC-signed; the secret is mandatory."""
import hashlib, hmac, json, os, time, uuid
from fastapi import APIRouter, HTTPException, Request, Header
from typing import Optional

from .models import MatchRequest, MatchResponse, UpsertPayload
from .engine import match, ALGORITHM_VERSION
from .pgstore import make_store
from .catalog import Catalog

BOOT_ID = uuid.uuid4().hex[:8]
_last_sync = {"ts": 0.0, "error": None, "pushed": 0, "result": None}


def maybe_sync(force: bool = False) -> None:
    """Populate the projection from the Partner Portal when a read token is configured."""
    if not os.getenv("BASE44_READ_TOKEN"):
        return
    now = time.time()
    if not force and (now - _last_sync["ts"]) < int(os.getenv("MATCH_SYNC_INTERVAL_SECONDS", "300")):
        return
    _last_sync["ts"] = now
    try:
        from .sync import run_sync
        res = run_sync(store)
        _last_sync["pushed"] = res.get("pushed", 0)
        _last_sync["result"] = res
        _last_sync["error"] = None if res.get("ok") else res.get("reason")
    except Exception as exc:
        _last_sync["error"] = str(exc)[:200]


router = APIRouter(tags=["matching"])
store = make_store()
catalog: Optional[Catalog] = None


def get_catalog() -> Catalog:
    global catalog
    if catalog is None:
        catalog = Catalog.load()
    return catalog


def _secret() -> str:
    secret = os.getenv("MATCH_SHARED_SECRET")
    if not secret:
        raise HTTPException(status_code=503, detail="MATCH_SHARED_SECRET is not configured")
    return secret


async def _verify(request: Request, signature: Optional[str]) -> bytes:
    body = await request.body()
    if not signature:
        raise HTTPException(status_code=401, detail="missing signature")
    expected = hmac.new(_secret().encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="bad signature")
    return body


@router.get("/catalog/version")
def catalog_version():
    cat = get_catalog()
    return {"catalog_version": cat.version, "checksum": cat.checksum,
            "algorithm_version": ALGORITHM_VERSION}


@router.post("/match", response_model=MatchResponse)
async def match_endpoint(request: Request, x_shapelid_signature: Optional[str] = Header(default=None)):
    body = await _verify(request, x_shapelid_signature)
    maybe_sync()
    req = MatchRequest(**json.loads(body))
    cat = get_catalog()
    if req.catalog_version and req.catalog_version != cat.version:
        raise HTTPException(status_code=409, detail={
            "error": "catalog_mismatch", "expected": cat.version, "got": req.catalog_version})
    return match(req, store, cat)


@router.post("/internal/upsert")
async def upsert(request: Request, x_shapelid_signature: Optional[str] = Header(default=None)):
    body = await _verify(request, x_shapelid_signature)
    payload = UpsertPayload(**json.loads(body))
    result = store.upsert(payload.model_dump())
    return {"result": result, "manufacturer_id": payload.manufacturer_id}


@router.delete("/internal/projection/{manufacturer_id}")
async def remove(manufacturer_id: str, request: Request,
                 x_shapelid_signature: Optional[str] = Header(default=None)):
    await _verify(request, x_shapelid_signature)
    return {"deleted": store.delete(manufacturer_id)}


@router.get("/internal/reconcile")
def reconcile(request: Request, x_shapelid_signature: Optional[str] = Header(default=None)):
    signature = x_shapelid_signature or ""
    expected = hmac.new(_secret().encode(), b"", hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="bad signature")
    return store.reconcile()


@router.post("/internal/sync")
async def sync_endpoint(request: Request, x_shapelid_signature: Optional[str] = Header(default=None)):
    await _verify(request, x_shapelid_signature)
    from .sync import run_sync
    return run_sync(store)


@router.get("/health/matching")
async def health_matching():
    """Read-only status: projection size and last sync result. Triggers one lazy sync."""
    maybe_sync()
    return {
        "projection_size": len(store.all()),
        "pushed_last_sync": _last_sync.get("pushed", 0),
        "last_sync_ts": _last_sync.get("ts", 0),
        "last_error": _last_sync.get("error"),
        "last_result": _last_sync.get("result"),
        "read_token_configured": bool(os.getenv("BASE44_READ_TOKEN")),
        "backend": getattr(store, "backend", "unknown"),
        "boot_id": BOOT_ID,
        "storage_error": getattr(store, "_storage_error", None),
        "manufacturers": [
            {
                "id": m.get("manufacturer_id"),
                "status": m.get("status"),
                "city": m.get("city"),
                "capabilities": len(m.get("capabilities") or []),
                "finishes": len(m.get("finishes") or []),
                "processes": [c.get("process_key") for c in (m.get("capabilities") or [])],
            }
            for m in store.all()[:10]
        ],
    }
