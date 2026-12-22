"""Weighted scoring: one formula, three weight vectors."""
from typing import Dict, Any, Optional, Tuple
from .weights import PROFILES, DEFAULT_PROFILE, MISSING_BASELINE, MIN_CRITERIA_FOR_CONFIDENCE

CRITERIA = ["capacity", "satisfaction", "response", "retention", "delivery", "quality", "location"]


def _norm(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    v = float(value)
    if v > 1.0:          # allow 0-100 inputs
        v = v / 100.0
    return max(0.0, min(1.0, v))


def score_manufacturer(m: Dict[str, Any], profile: str, same_city: bool, same_country: bool) -> Tuple[float, Dict[str, Optional[float]], str]:
    weights = PROFILES.get(profile) or PROFILES[DEFAULT_PROFILE]
    metrics = dict(m.get("metrics") or {})
    if same_city:
        metrics["location"] = 1.0
    elif same_country:
        metrics["location"] = 0.75

    breakdown: Dict[str, Optional[float]] = {}
    total = 0.0
    weight_sum = 0.0
    scored = 0
    for key in CRITERIA:
        w = weights[key]
        val = _norm(metrics.get(key))
        breakdown[key] = val
        if val is None:
            val = MISSING_BASELINE
        else:
            scored += 1
        total += w * val
        weight_sum += w

    score = round(total / weight_sum, 4) if weight_sum else 0.0
    confidence = "high" if scored >= MIN_CRITERIA_FOR_CONFIDENCE else "low"
    return score, breakdown, confidence
