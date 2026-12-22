"""FastAPI router. All endpoints are HMAC-signed; the secret is mandatory."""
import hashlib, hmac, json, os
from fastapi import APIRouter, HTTPException, Request, Header
from typing import Optional

from .models import MatchRequest, MatchResponse, UpsertPayload
from .engine import match, ALGORITHM_VERSION
from .store import ProjectionStore
from .catalog import Catalog

router = APIRouter(tags=["matching"])
store = ProjectionStore()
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
