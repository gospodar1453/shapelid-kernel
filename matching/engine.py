"""Match orchestration: filter, score, select."""
from typing import List, Dict, Any
from .models import MatchRequest, MatchResponse, Candidate
from .filters import FilterSet, eliminated
from .scoring import score_manufacturer
from .weights import WEIGHTS_VERSION
from .catalog import Catalog
from .store import ProjectionStore

ALGORITHM_VERSION = "1.0.0"


def match(req: MatchRequest, store: ProjectionStore, catalog: Catalog) -> MatchResponse:
    fs = FilterSet(catalog)
    pool = store.all()
    filter_counts: Dict[str, int] = {}
    scored: List[Dict[str, Any]] = []

    for m in pool:
        eliminated_here = False
        matched_on: List[str] = []
        unknowns: List[str] = []
        failed: List[str] = []

        for part in req.parts:
            cap, results = fs.run(m, part, req.delivery)
            for r in results:
                if r.status == "fail":
                    filter_counts[r.name] = filter_counts.get(r.name, 0) + 1
                    failed.append(f"{r.name}: {r.reason}")
                elif r.status == "unknown":
                    unknowns.append(f"{r.name}: {r.reason}")
                elif r.reason:
                    matched_on.append(r.reason)
            if eliminated(results):
                eliminated_here = True
                break

        if eliminated_here:
            continue

        same_city = bool(req.delivery.city and (m.get("city") or "").lower() == req.delivery.city.lower())
        same_country = bool(req.delivery.country and (m.get("country") or "").upper() == req.delivery.country.upper())
        score, breakdown, confidence = score_manufacturer(m, req.priority, same_city, same_country)
        scored.append({
            "manufacturer_id": m["manufacturer_id"],
            "score": score,
            "breakdown": breakdown,
            "matched_on": sorted(set(matched_on))[:8],
            "unknown_fields": sorted(set(unknowns))[:8],
            "failed_filters": failed,
            "confidence": confidence,
        })

    scored.sort(key=lambda c: (-c["score"], c["manufacturer_id"]))
    candidates = [Candidate(rank=i + 1, **c) for i, c in enumerate(scored[: req.limit])]

    notes = []
    if not candidates:
        notes.append("no manufacturer passed the hard filters")
    if any(c.confidence == "low" for c in candidates):
        notes.append("some candidates have thin profile data; scores use the baseline for missing criteria")

    return MatchResponse(
        request_id=req.request_id,
        algorithm_version=ALGORITHM_VERSION,
        weights_version=WEIGHTS_VERSION,
        catalog_version=catalog.version,
        profile=req.priority,
        pool_size=len(pool),
        eligible=len(scored),
        candidates=candidates,
        filter_counts=filter_counts,
        notes=notes,
    )
