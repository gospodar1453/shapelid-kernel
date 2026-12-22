"""Request/response models for /match."""
from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field

Profile = Literal["best_match", "fast_delivery", "best_quality"]
Mode = Literal["quick", "simple", "advanced"]


class BBox(BaseModel):
    l: Optional[float] = None
    w: Optional[float] = None
    h: Optional[float] = None


class PartSpec(BaseModel):
    part_id: Optional[str] = None
    quantity: Optional[int] = None
    process_key: Optional[str] = None
    technology_key: Optional[str] = None
    material_key: Optional[str] = None
    finish_keys: List[str] = Field(default_factory=list)
    tolerance_key: Optional[str] = None
    needs_2d_drawing: bool = False
    certifications_required: List[str] = Field(default_factory=list)
    custom_quality_note: Optional[str] = None
    bbox_mm: Optional[BBox] = None
    volume_cm3: Optional[float] = None
    surface_area_cm2: Optional[float] = None
    mass_g: Optional[float] = None


class Delivery(BaseModel):
    city: Optional[str] = None
    country: Optional[str] = None
    preferred_supplier_countries: List[str] = Field(default_factory=list)


class MatchRequest(BaseModel):
    request_id: Optional[str] = None
    mode: Mode = "advanced"
    priority: Profile = "best_match"
    catalog_version: Optional[str] = None
    parts: List[PartSpec]
    delivery: Delivery = Field(default_factory=Delivery)
    client_trust_score: Optional[float] = None
    limit: int = 3


class FilterResult(BaseModel):
    name: str
    status: Literal["pass", "fail", "unknown"]
    reason: Optional[str] = None


class Candidate(BaseModel):
    manufacturer_id: str
    rank: int
    score: float
    breakdown: Dict[str, Optional[float]]
    matched_on: List[str]
    unknown_fields: List[str]
    failed_filters: List[str]
    confidence: Literal["high", "low"]


class MatchResponse(BaseModel):
    request_id: Optional[str]
    algorithm_version: str
    weights_version: str
    catalog_version: str
    profile: Profile
    pool_size: int
    eligible: int
    candidates: List[Candidate]
    filter_counts: Dict[str, int]
    notes: List[str] = Field(default_factory=list)


class UpsertPayload(BaseModel):
    manufacturer_id: str
    revision: int
    deleted: bool = False
    status: Optional[str] = "active"
    country: Optional[str] = None
    city: Optional[str] = None
    capabilities: List[Dict[str, Any]] = Field(default_factory=list)
    finishes: List[Dict[str, Any]] = Field(default_factory=list)
    metrics: Dict[str, Any] = Field(default_factory=dict)
