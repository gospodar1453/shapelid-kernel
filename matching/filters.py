"""13 hard filters. Three-valued: pass / fail / unknown (no data is not a fail)."""
import os
from typing import Optional, Dict, Any, List, Tuple
from .models import PartSpec, Delivery, FilterResult

# ISO 2768 / ISO 286 approximate achievable tolerance in mm, used when the
# client sends a tolerance key instead of a number.
TOLERANCE_MM = {
    "iso2768_fine": 0.05, "iso2768_medium": 0.1, "iso2768_coarse": 0.3,
    "iso286_it7": 0.025, "iso286_it8": 0.04, "iso286_it9": 0.06,
    "iso286_it10": 0.1, "iso286_it11": 0.15, "iso286_it12": 0.25,
}

UNKNOWN_POLICY = os.getenv("MATCH_UNKNOWN_POLICY", "lenient").lower()


def _unknown(name: str, reason: str) -> FilterResult:
    return FilterResult(name=name, status="unknown", reason=reason)


def _pass(name: str, reason: Optional[str] = None) -> FilterResult:
    return FilterResult(name=name, status="pass", reason=reason)


def _fail(name: str, reason: str) -> FilterResult:
    return FilterResult(name=name, status="fail", reason=reason)


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) else None


class FilterSet:
    def __init__(self, catalog):
        self.catalog = catalog

    # --- capability selection -------------------------------------------
    def capability_for(self, m: Dict[str, Any], part: PartSpec) -> Optional[Dict[str, Any]]:
        caps = m.get("capabilities") or []
        for cap in caps:
            if part.technology_key and cap.get("technology_key") == part.technology_key:
                return cap
            if not part.technology_key and part.process_key and cap.get("process_key") == part.process_key:
                return cap
        return None

    # --- individual filters ---------------------------------------------
    def f_active(self, m, part, cap):
        if m.get("deleted"):
            return _fail("active", "manufacturer removed")
        if m.get("holiday_mode"):
            return _fail("active", "holiday mode on")
        status = (m.get("status") or "").lower()
        if status and status != "active":
            return _fail("active", f"status={status}")
        return _pass("active")

    def f_technology(self, m, part, cap):
        if cap is not None:
            return _pass("technology", cap.get("technology_key") or cap.get("process_key"))
        if not (part.technology_key or part.process_key):
            return _unknown("technology", "request has no technology")
        return _fail("technology", "technology not declared")

    def f_material(self, m, part, cap):
        if not part.material_key:
            return _unknown("material", "request has no material")
        if cap is None:
            return _fail("material", "no capability")
        family = self.catalog.family_of(part.material_key)
        if not family:
            return _unknown("material", f"unknown material key {part.material_key}")
        for entry in cap.get("materials") or []:
            if entry.get("family_key") != family:
                continue
            grades = entry.get("grades") or []
            if "*" in grades or not grades:
                return _pass("material", f"{family} (all grades)")
            if part.material_key in grades:
                return _pass("material", f"{family} / {part.material_key}")
            return _fail("material", f"{family} declared without {part.material_key}")
        return _fail("material", f"{family} not declared")

    def f_dimension(self, m, part, cap):
        if cap is None:
            return _fail("dimension", "no capability")
        if not part.bbox_mm:
            return _unknown("dimension", "request has no bbox")
        size = cap.get("max_part_size_mm") or {}
        limits = [_num(size.get(k)) for k in ("x", "y", "z")]
        if not any(limits):
            return _unknown("dimension", "max part size not declared")
        req = sorted([d for d in (part.bbox_mm.l, part.bbox_mm.w, part.bbox_mm.h) if d], reverse=True)
        cap_sorted = sorted([d for d in limits if d], reverse=True)
        for req_d, cap_d in zip(req, cap_sorted):
            if req_d > cap_d:
                return _fail("dimension", f"part {req_d:.0f}mm exceeds {cap_d:.0f}mm")
        return _pass("dimension")

    def f_mass(self, m, part, cap):
        if cap is None:
            return _fail("mass", "no capability")
        if part.mass_g is None:
            return _unknown("mass", "request has no mass")
        max_kg = _num(cap.get("max_part_weight_kg"))
        if max_kg is None:
            return _unknown("mass", "max weight not declared")
        if part.mass_g / 1000.0 > max_kg:
            return _fail("mass", f"{part.mass_g/1000:.1f}kg exceeds {max_kg}kg")
        return _pass("mass")

    def f_quantity(self, m, part, cap):
        if cap is None:
            return _fail("quantity", "no capability")
        if part.quantity is None:
            return _unknown("quantity", "request has no quantity")
        lo, hi = _num(cap.get("min_quantity")), _num(cap.get("max_quantity"))
        if lo is None and hi is None:
            return _unknown("quantity", "quantity range not declared")
        if lo is not None and part.quantity < lo:
            return _fail("quantity", f"{part.quantity} below min {lo:.0f}")
        if hi is not None and part.quantity > hi:
            return _fail("quantity", f"{part.quantity} above max {hi:.0f}")
        return _pass("quantity")

    def f_finish(self, m, part, cap):
        if not part.finish_keys:
            return _pass("finish", "no finish requested")
        if cap is None:
            return _fail("finish", "no capability")
        declared = set(cap.get("finish_keys") or [])
        for f in (m.get("finishes") or []):
            if f.get("finish_key"):
                declared.add(f["finish_key"])
        if not declared:
            return _unknown("finish", "finishes not declared")
        missing = [f for f in part.finish_keys if f not in declared]
        if missing:
            return _fail("finish", f"not offered: {', '.join(missing)}")
        return _pass("finish")

    def f_drawing(self, m, part, cap):
        if not part.needs_2d_drawing:
            return _pass("drawing", "not required")
        if cap is None:
            return _fail("drawing", "no capability")
        accepted = cap.get("accepts_2d_drawing")
        if accepted is None:
            return _unknown("drawing", "2D drawing acceptance not declared")
        return _pass("drawing") if accepted else _fail("drawing", "2D drawings not accepted")

    def f_tolerance(self, m, part, cap):
        if not part.tolerance_key:
            return _unknown("tolerance", "request has no tolerance")
        if cap is None:
            return _fail("tolerance", "no capability")
        capable = _num(cap.get("min_tolerance_mm"))
        if capable is None:
            return _unknown("tolerance", "min tolerance not declared")
        required = TOLERANCE_MM.get(part.tolerance_key)
        if required is None:
            return _unknown("tolerance", f"unmapped tolerance key {part.tolerance_key}")
        if capable > required:
            return _fail("tolerance", f"can do {capable}mm, needs {required}mm")
        return _pass("tolerance")

    def f_certificates(self, m, part, cap):
        required = set(part.certifications_required or [])
        if not required:
            return _pass("certificates", "none required")
        declared = set(m.get("certifications") or [])
        if not declared:
            return _unknown("certificates", "certifications not declared")
        missing = sorted(required - declared)
        if missing:
            return _fail("certificates", f"missing: {', '.join(missing)}")
        return _pass("certificates")

    def f_custom_note(self, m, part, cap):
        if not part.custom_quality_note:
            return _pass("custom_note", "none")
        if cap is None:
            return _fail("custom_note", "no capability")
        accepted = cap.get("accepts_custom_notes")
        if accepted is None:
            return _unknown("custom_note", "not declared")
        return _pass("custom_note") if accepted else _fail("custom_note", "custom notes not accepted")

    def f_export(self, m, part, delivery: Delivery):
        country = (delivery.country or "").upper()
        if not country:
            return _unknown("export", "no delivery country")
        blocked = {c.upper() for c in (m.get("restricted_countries") or [])}
        if country in blocked:
            return _fail("export", f"{country} restricted")
        served = {c.upper() for c in (m.get("delivery_countries") or [])}
        if not served:
            return _unknown("export", "delivery countries not declared")
        return _pass("export") if country in served else _fail("export", f"{country} not served")

    def f_delivery(self, m, part, delivery: Delivery):
        if not delivery.city:
            return _unknown("delivery", "no delivery city")
        served_cities = {c.lower() for c in (m.get("delivery_cities") or [])}
        if not served_cities:
            return _unknown("delivery", "delivery cities not declared")
        return _pass("delivery") if delivery.city.lower() in served_cities else _fail("delivery", "city not served")

    # --- run all ---------------------------------------------------------
    def run(self, m: Dict[str, Any], part: PartSpec, delivery: Delivery) -> Tuple[Optional[Dict], List[FilterResult]]:
        cap = self.capability_for(m, part)
        results = [
            self.f_active(m, part, cap),
            self.f_technology(m, part, cap),
            self.f_material(m, part, cap),
            self.f_dimension(m, part, cap),
            self.f_mass(m, part, cap),
            self.f_quantity(m, part, cap),
            self.f_finish(m, part, cap),
            self.f_drawing(m, part, cap),
            self.f_tolerance(m, part, cap),
            self.f_certificates(m, part, cap),
            self.f_custom_note(m, part, cap),
            self.f_export(m, part, delivery),
            self.f_delivery(m, part, delivery),
        ]
        return cap, results


def eliminated(results: List[FilterResult]) -> bool:
    """A candidate is eliminated on a hard fail; on unknown only under strict policy."""
    for r in results:
        if r.status == "fail":
            return True
        if r.status == "unknown" and UNKNOWN_POLICY == "strict":
            return True
    return False
