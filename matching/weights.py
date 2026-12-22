"""Scoring weights per profile. Config, not code logic."""

WEIGHTS_VERSION = "2026-11-26.1"

PROFILES = {
    "best_match":     {"capacity": 20, "satisfaction": 10, "response": 10, "retention": 5,
                       "delivery": 20, "quality": 30, "location": 5},
    "fast_delivery":  {"capacity": 30, "satisfaction": 5,  "response": 10, "retention": 5,
                       "delivery": 30, "quality": 15, "location": 5},
    "best_quality":   {"capacity": 10, "satisfaction": 10, "response": 5,  "retention": 5,
                       "delivery": 15, "quality": 50, "location": 5},
}

DEFAULT_PROFILE = "best_match"
# Value used when a criterion has no data for that manufacturer.
MISSING_BASELINE = 0.55
# Below this many scored criteria the candidate is flagged low confidence.
MIN_CRITERIA_FOR_CONFIDENCE = 4

for _name, _w in PROFILES.items():
    _sum = sum(_w.values())
    if _sum != 100:
        raise ValueError(f"weights for {_name} must sum to 100, got {_sum}")
