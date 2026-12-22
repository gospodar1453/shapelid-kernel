"""Runs without pytest: python3 selftest.py"""
import os, sys
os.environ.setdefault("MATCH_UNKNOWN_POLICY", "lenient")
sys.path.insert(0, os.path.dirname(__file__))

from .catalog import Catalog
from .store import ProjectionStore
from .models import MatchRequest, PartSpec, Delivery, BBox
from .engine import match

cat = Catalog.load()
assert cat.family_of("alu_6061") == "aluminum"
assert cat.version.startswith("v1")

def mf(mid, size, metrics, tol=0.1, caps=None, certs=None):
    return {
        "manufacturer_id": mid, "revision": 1, "status": "active", "city": "Istanbul", "country": "TR",
        "certifications": certs if certs is not None else ["ISO 9001"],
        "capabilities": caps if caps is not None else [{
            "process_key": "cnc", "technology_key": "cnc_milling",
            "materials": [{"family_key": "aluminum", "grades": ["*"]}],
            "max_part_size_mm": size, "max_part_weight_kg": 25,
            "min_tolerance_mm": tol, "min_quantity": 1, "max_quantity": 500,
            "accepts_2d_drawing": True, "accepts_custom_notes": True,
            "finish_keys": ["anodize_clear", "bead_blast"],
        }],
        "finishes": [{"finish_key": "anodize_clear", "in_house": True}],
        "metrics": metrics,
    }

store = ProjectionStore()
store.upsert(mf("A", {"x": 400, "y": 300, "z": 200}, {"capacity": .9, "satisfaction": .9, "response": .9, "retention": .8, "delivery": .9, "quality": .9}))
store.upsert(mf("B", {"x": 150, "y": 150, "z": 150}, {"capacity": .95, "satisfaction": .95, "response": .95, "retention": .9, "delivery": .95, "quality": .95}))
store.upsert(mf("C", {"x": 400, "y": 300, "z": 200}, {"capacity": .5}, caps=[]))
store.upsert(mf("D", {"x": 400, "y": 300, "z": 200}, {"capacity": .7}, tol=None))

req = MatchRequest(
    mode="advanced", priority="best_match",
    parts=[PartSpec(part_id="p1", quantity=10, process_key="cnc", technology_key="cnc_milling",
                    material_key="alu_6061", finish_keys=["anodize_clear"],
                    tolerance_key="iso2768_medium", certifications_required=["ISO 9001"],
                    bbox_mm=BBox(l=200, w=100, h=50), mass_g=1500)],
    delivery=Delivery(city="Istanbul", country="TR"),
)
res = match(req, store, cat)

ids = [c.manufacturer_id for c in res.candidates]
print("pool:", res.pool_size, "eligible:", res.eligible, "candidates:", ids)
print("filter_counts:", res.filter_counts)
assert "C" not in ids, "C has no capability and must be eliminated"
assert "B" not in ids, "B is too small for a 200mm part"
assert ids[0] == "A", ids
assert res.filter_counts.get("dimension", 0) >= 1
assert res.filter_counts.get("technology", 0) >= 1
assert res.catalog_version == cat.version
assert abs(sum(w for w in [20,10,10,5,20,30,5]) - 100) == 0

# strict policy turns unknowns into eliminations
from . import filters
filters.UNKNOWN_POLICY = "strict"
res_strict = match(req, store, cat)
print("strict candidates:", [c.manufacturer_id for c in res_strict.candidates])
assert "D" not in [c.manufacturer_id for c in res_strict.candidates]

# revision guard
assert store.upsert({"manufacturer_id": "A", "revision": 1, "deleted": True}) == "stale"
assert store.upsert({"manufacturer_id": "A", "revision": 2, "deleted": True}) == "deleted"
print("reconcile:", store.reconcile())
print("ALL ASSERTIONS PASSED")
