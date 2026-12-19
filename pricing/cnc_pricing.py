"""
CNC Pricing Module — Faz-5
CNC Turning, CNC Milling, EDM için feature-based fiyatlandırma.

cnc_analyzer'dan gelen feature verisini kullanarak:
  1. Material cost (malzeme maliyeti)
  2. Machine cost (tezgah saati × işlem süresi)
  3. Setup cost (fixture, kalibrasyon)
  4. Tooling cost (takım değiştirme, özel takımlar)
  5. Post-process (deburring, surface finish)

Giriş: CNC analyzer çıktısı (features dict) + params (material, quantity, etc.)
Çıkış: Fiyat dökümü (USD bazlı)
"""

import math
from .machine_rates import MACHINE_RATES, get_country_profile
from .material_rates import MATERIAL_RATES

PLATFORM_MARGIN = 0.28

# Adet carpani: Xometry TR LOCKING COLLAR olcumunden turetilen goreli egri
# f(q) = fiyat(q)/fiyat(1). 50 adet ustu us yasasi ile uzatilir.
QUANTITY_CURVE = [(1, 1.0000), (5, 0.5115), (10, 0.3333), (25, 0.1631), (50, 0.1145)]
QTY_TAIL_B = 0.540


def _quantity_factor(quantity: int, technology: str = "cnc_milling") -> float:
    q = max(1, int(quantity))
    pts = QUANTITY_CURVE
    if q <= pts[0][0]:
        return pts[0][1]
    if q >= pts[-1][0]:
        return pts[-1][1] * (q / pts[-1][0]) ** (-QTY_TAIL_B)
    for (q0, f0), (q1, f1) in zip(pts, pts[1:]):
        if q0 <= q <= q1:
            t = (math.log(q) - math.log(q0)) / (math.log(q1) - math.log(q0))
            f = math.exp(math.log(f0) + t * (math.log(f1) - math.log(f0)))
            # Setup payi surecin sabit maliyetine gore degisir: torna en yassi,
            # EDM en dik (tel hazirligi + is parca baglama agir).
            k = {"cnc_turning": 0.82, "edm": 1.12}.get(technology, 1.0)
            return f ** k
    return 1.0

# CNC material rates (from material_rates.py or override)
CNC_MATERIAL_RATES = {
    "aluminum": {"price_per_kg": 3.50, "density_g_cm3": 2.70, "machinability": 1.0},
    "mild_steel": {"price_per_kg": 1.20, "density_g_cm3": 7.85, "machinability": 0.7},
    "stainless_304": {"price_per_kg": 4.50, "density_g_cm3": 8.00, "machinability": 0.5},
    "stainless_316": {"price_per_kg": 5.50, "density_g_cm3": 8.00, "machinability": 0.45},
    "tool_steel": {"price_per_kg": 8.00, "density_g_cm3": 7.85, "machinability": 0.4},
    "brass": {"price_per_kg": 7.00, "density_g_cm3": 8.50, "machinability": 1.2},
    "copper": {"price_per_kg": 9.00, "density_g_cm3": 8.96, "machinability": 0.8},
    "titanium": {"price_per_kg": 45.00, "density_g_cm3": 4.50, "machinability": 0.3},
    "default": {"price_per_kg": 3.00, "density_g_cm3": 7.85, "machinability": 0.7},
}

# Tooling cost estimates (USD per tool/operation)
TOOLING_COSTS = {
    "drill_small": 2.0,    # < 3mm drill bit wear
    "drill_standard": 0.5, # 3-12mm
    "drill_large": 1.0,    # > 12mm boring bar
    "end_mill": 1.5,       # end mill wear per pocket
    "face_mill": 0.8,      # face mill insert wear
    "thread_mill": 3.0,    # thread mill (expensive)
    "edm_wire": 5.0,       # EDM wire consumption per session
}


# Wright ogrenme egrisi: her iki katlamada el emegi suresi bu orana iner.
# 0.85 CNC/imalat sektorunde standart kabul edilen deger.
LEARNING_RATE = 0.85
CAM_RATE_USD_H   = 45.0   # CAM programlama (muhendis, makine degil)
LABOR_RATE_USD_H = 25.0   # operator el isi (deburring, kontrol)


def _turning_profile_steps(geometry: dict) -> int:
    """Torna profilindeki cap basamagi sayisi (mm tabanli, tessellation'dan bagimsiz)."""
    t = geometry.get("turning") or {}
    return int(t.get("step_count", t.get("diameter_steps", 4)) or 4)


def price_cnc(geometry: dict, params: dict) -> dict:
    """
    CNC fiyatlandırma ana fonksiyonu.
    geometry: cnc_analyzer.analyze_cnc() çıktısı
    params: {technology, material, quantity, tolerance, ...}
    """
    technology = params.get("technology", "cnc_milling")
    material = params.get("material", "aluminum")
    quantity = max(1, int(params.get("quantity", 1)))
    material_price_kg = params.get("material_price_usd_per_kg")

    # Material rate
    mat = CNC_MATERIAL_RATES.get(material, CNC_MATERIAL_RATES["default"])
    if material_price_kg and material_price_kg > 0:
        mat = {**mat, "price_per_kg": material_price_kg}

    # Machine rate
    machine_key = technology if technology in MACHINE_RATES else "cnc_milling"
    machine = MACHINE_RATES.get(machine_key, MACHINE_RATES["cnc_milling"])

    # ── 1. Material Cost ──
    # Raw stock volume = bounding box + machining allowance
    bbox_vol_cm3 = geometry.get("bounding_box_volume_cm3", 0)
    # buy-to-fly: stok, parcanin doluluk oranindan turetilir (bbox x 1.1 yerine)
    _part_vol = float(geometry.get("volume_cm3", 0) or 0)
    _fill = (_part_vol / bbox_vol_cm3) if bbox_vol_cm3 > 0 else 0.5
    _raw = 1.0 / max(_fill, 0.08)
    if technology in ("cnc_turning", "swiss"):
        buy_to_fly = min(max(_raw, 1.1), 2.5)   # cubuk stok, neredeyse net
    else:
        buy_to_fly = min(max(_raw, 1.3), 8.0)   # plaka/blok
    # Stok HICBIR ZAMAN zarfin altinda olamaz: 165 mm'lik parca 1107 cm3
    # kulceden cikmaz. Onceki 4.0 tavani buyuk parcalarda malzemeyi eksik
    # alyordu (BASE 1107 vs gercek 1909 cm3).
    if _part_vol > 0:
        stock_volume_cm3 = max(_part_vol * buy_to_fly, bbox_vol_cm3 * 1.05)
    else:
        stock_volume_cm3 = bbox_vol_cm3 * 1.1
    stock_weight_kg = (stock_volume_cm3 * mat["density_g_cm3"]) / 1000
    material_cost = stock_weight_kg * mat["price_per_kg"]

    # ── 2. Machine Cost ──
    # Boyut sinifi: buyuk parca daha buyuk tezgah ister (yuksek saat ucreti)
    # ve fikstur hazirligi uzar. Eksen sayisi mesh'te guvenilmez, BOYUT guvenilir.
    _dims = geometry.get("dimensions_mm") or {}
    _dv = sorted([float(v) for v in _dims.values()], reverse=True) if _dims else []
    if technology in ("cnc_turning", "swiss"):
        # Tornada boyut CAPTIR, uzunluk degil: Ø19x203 mil kucuk tezgahta islenir.
        _size_b = _dv[1] if len(_dv) > 1 else (_dv[0] if _dv else 0.0)
    else:
        _size_b = _dv[0] if _dv else 0.0
    if _size_b <= 100:
        _rate_mult, _setup_mult = 1.0, 1.0
    elif _size_b <= 250:
        _rate_mult, _setup_mult = 1.25, 1.0 + _size_b / 250.0
    elif _size_b <= 500:
        _rate_mult, _setup_mult = 1.50, 1.0 + _size_b / 250.0
    else:
        _rate_mult, _setup_mult = 1.80, 2.0
    machine_time_min = geometry.get("estimated_machine_time_min", 30)
    # KOPYA: price_cnc girdi geometrisini MUTASYONA UGRAMAMALI. Aksi halde
    # ayni geometry ile art arda cagrildiginda setup dakikasi katlanir
    # (BASE q50 -> 1236 dk, fiyat monotonlugu bozuldu).
    time_breakdown = dict(geometry.get("machine_time_breakdown", {}) or {})

    labor_model = str(params.get("labor_model", "v2")).lower()
    _base_setup = float(time_breakdown.get("setup_min", 0) or 0)
    setup_min = _base_setup * _setup_mult
    # Cok yuzlu buyuk parca tek kurulumda islenmez: 100 mm ustu ve cepli
    # parcalarda en az 2 kurulum (cevirme/yeniden baglama) zorunlu.
    _recessed = float(geometry.get("recessed_ratio") or 0)
    _pockets = int(geometry.get("pocket_count") or 0)
    if _size_b > 100 and (_recessed > 0.10 or _pockets > 0):
        _min_setups = 2
        if _size_b > 250 or _recessed > 0.40:
            _min_setups = 3
        setup_min = max(setup_min, _min_setups * _base_setup * _setup_mult)
    if setup_min != _base_setup:
        machine_time_min += setup_min - _base_setup
        time_breakdown["setup_min"] = setup_min

    # v2: setup dakikalari makine suresinden cikarilir (asagida flat setup_cost
    # olarak ayrica faturalaniyordu -> cift sayim)
    if labor_model == "v2":
        machine_time_min = max(machine_time_min - setup_min, 0.0)

    # Adjust machine time by material machinability
    machinability = mat.get("machinability", 0.7)
    adjusted_time = machine_time_min / machinability

    _cprof = get_country_profile(str(params.get("country", "TR") or "TR"))
    _cf = float(_cprof.get("rate_factor", 1.0))
    machine_hourly = machine["hourly_rate"] * _cf * _rate_mult
    # Ogrenme egrisi: makine basi parca suresi adet arttikca duser
    # (coklu fikstur, ardisik isleme, operator aliskanligi)
    learn = 1.0  # v2: ogrenme etkisi adet carpaninin icinde
    machine_cost = (adjusted_time / 60) * machine_hourly * learn

    # ── 3. Setup Cost ──
    # Setup is basina (fikstur + sifirlama), adet basina degil
    if labor_model == "v2":
        # Sabit 17$ yerine analizorun kendi setup dakikasindan turet:
        # setup = (makine bekleme + operator) x setup_min
        # Setup dakikasi analizorden; eksen sayisi mesh'te guvenilir olmadigi icin
        # kurulum carpani uygulanmiyor (B-rep gerekli).
        _setup_min = float(time_breakdown.get("setup_min", 10) or 10)
        setup_cost = (_setup_min / 60.0) * (machine_hourly + LABOR_RATE_USD_H * _cf)
    else:
        setup_cost = machine["setup_cost"]

    # ── 3b. Isçilik: CAM programlama + deburring (v2) ──
    n_holes   = len(geometry.get("holes", []) or [])
    n_pockets = len(geometry.get("pockets", []) or [])
    n_slots   = len(geometry.get("slots", []) or [])
    cam_cost = 0.0
    deburr_cost = 0.0
    cam_min = 0.0
    deburr_min = 0.0
    if labor_model == "v2":
        if technology == "cnc_turning":
            # Torna: profil programi kisa, delik/cep yok denecek kadar az
            cam_min = 6.0 + 1.0 * n_holes + 0.5 * n_slots + _turning_profile_steps(geometry) * 0.8
        elif technology == "edm":
            # Tel erozyon: kontur + giris deligi + iplik gecirme plani
            cam_min = 20.0 + 3.0 * n_holes + 5.0 * n_pockets
        else:
            cam_min = 15.0 + 1.5 * n_holes + 4.0 * n_pockets + 0.5 * n_slots
        cam_cost = (cam_min / 60.0) * CAM_RATE_USD_H * _cf
        # Cok yuzlu parcada cap kenar uzunlugundan (mm) hesaplanir; tessellation'dan bagimsiz
        edge_mm = geometry.get("edges", {}).get("sharp_edge_length_mm", 0.0) \
                  + geometry.get("edges", {}).get("chamfer_edge_length_mm", 0.0)
        deburr_min = 2.0 + 0.6 * n_holes + 1.5 * n_pockets + min(edge_mm / 100.0, 12.0)
        deburr_cost = (deburr_min / 60.0) * LABOR_RATE_USD_H * _cf * learn

    # ── 4. Tooling Cost ──
    tooling_cost = _calculate_tooling_cost(geometry, technology)

    # ── 5. Post-Process Cost ──
    post_process_cost = _calculate_post_process(geometry, params)

    # ── 6. Risk Premium ──
    # Risk primi is basina bir belirsizlik tamponu, adet basina degil
    risk_premium = _calculate_risk_premium(geometry, params) / max(quantity, 1)

    # ── Total ──
    unit_cost_raw = (
        material_cost + machine_cost + setup_cost +
        tooling_cost + post_process_cost + risk_premium +
        cam_cost + deburr_cost
    )

    # Quantity discount
    if labor_model == "v2":
        qty_factor = _quantity_factor(quantity, technology)
        # Malzeme adetle %89 ucuzlamaz: hacim indirimi en fazla %10.
        _mat_factor = max(qty_factor, 0.90)
        unit_cost_discounted = (material_cost * _mat_factor
                                + (unit_cost_raw - material_cost) * qty_factor)
        # Maliyet tabani: malzeme + makine (en iyi ogrenme). Xometry'nin 1000 adet
        # fiyati bu tabanin altina iniyor; oraya kadar takip etmiyoruz.
        # Maliyet tabani: her parca fiziksel olarak elleclenir, muayene edilir,
        # paketlenir. Bu is adetle sifira inmez. Tabanda makine suresi de
        # en iyi ogrenme (%85^log2 q) ile korunur.
        HANDLING_MIN = 1.5
        machine_floor = machine_cost * (0.85 ** math.log(max(quantity, 1), 2))
        floor_cost = (material_cost + machine_floor
                      + (HANDLING_MIN / 60.0) * LABOR_RATE_USD_H * _cf)
        if unit_cost_discounted < floor_cost:
            unit_cost_discounted = floor_cost
            floor_applied = True
    else:
        discount = _quantity_discount(quantity)
        unit_cost_discounted = unit_cost_raw * (1 - discount)
    discount = 0.0 if labor_model == "v2" else discount
    unit_price = unit_cost_discounted / (1 - PLATFORM_MARGIN)
    total_price = unit_price * quantity

    # Confidence
    confidence = _cnc_confidence(geometry, params)

    # Routing recommendation
    routing = _cnc_routing(geometry, technology, params)

    return {
        "currency": "USD",
        "unit_price": round(unit_price, 2),
        "total_price": round(total_price, 2),
        "quantity": quantity,
        "quantity_discount_pct": round(discount * 100, 1),
        "price_source": "db_live" if material_price_kg else "static_fallback",
        "breakdown": {
            "material_cost": round(material_cost, 4),
            "machine_cost": round(machine_cost, 4),
            "setup_cost": round(setup_cost, 4),
            "cam_cost": round(cam_cost, 4),
            "deburr_cost": round(deburr_cost, 4),
            "cam_min": round(cam_min, 2),
            "deburr_min": round(deburr_min, 2),
            "tooling_cost": round(tooling_cost, 4),
            "post_process_cost": round(post_process_cost, 4),
            "risk_premium": round(risk_premium, 4),
            "stock_weight_kg": round(stock_weight_kg, 4),
            "stock_volume_cm3": round(stock_volume_cm3, 4),
            "machine_time_min": round(adjusted_time, 2),
            "raw_machine_time_min": round(machine_time_min, 2),
            "machinability_factor": machinability,
            "pricing_region": {
            "country": _cprof["code"], "country_name": _cprof["name"],
            "currency": _cprof["currency"], "rate_factor": _cf,
            "confidence": _cprof["confidence"], "basis": _cprof["basis"],
            "notice": "Bu fiyat " + _cprof["name"] + " üretim koşullarına göre hesaplanmıştır.",
        },
        "platform_margin_pct": round(PLATFORM_MARGIN * 100, 1),
        },
        "time_breakdown": time_breakdown,
        "features_summary": _features_summary(geometry),
        "confidence": confidence,
        "routing": routing,
        "phase": "faz-5",
    }


def _calculate_tooling_cost(geometry: dict, technology: str) -> float:
    """
    Takım maliyeti: delik, cep, kanal için takım aşınması.
    """
    cost = 0.0

    holes = geometry.get("holes", [])
    for hole in holes:
        if hole["diameter_mm"] < 3:
            cost += TOOLING_COSTS["drill_small"] * hole["complexity"]
        elif hole["diameter_mm"] > 12:
            cost += TOOLING_COSTS["drill_large"]
        else:
            cost += TOOLING_COSTS["drill_standard"]

    pockets = geometry.get("pockets", [])
    for pocket in pockets:
        cost += TOOLING_COSTS["end_mill"] * pocket["complexity"]

    slots = geometry.get("slots", [])
    for slot in slots:
        cost += TOOLING_COSTS["end_mill"]
        if slot["type"] == "thin_slot":
            cost += TOOLING_COSTS["edm_wire"]

    if technology == "edm":
        cost += TOOLING_COSTS["edm_wire"]

    return round(cost, 4)


def _calculate_post_process(geometry: dict, params: dict) -> float:
    """
    Post-process: deburring, surface finishing, cleaning.
    """
    # v2: capak alma artik ayri 'deburr_cost' kaleminde; burada sadece yikama/temizlik
    cost = 1.0 if params.get("labor_model", "v2") == "v2" else 2.0
    if params.get("labor_model", "v2") != "v2":
        edges = geometry.get("edges", {})
        cost += min(edges.get("sharp_edges", 0) * 0.05, 10)

    # Tolerance affects finishing time
    tolerance = params.get("tolerance", "standard")
    if tolerance == "fine":
        cost += 5.0
    elif tolerance == "ultra":
        cost += 15.0

    # Surface finish
    finish = params.get("finish", "standard")
    if finish in ("polished", "mirror"):
        cost += 10.0
    elif finish in ("anodized", "plated"):
        cost += 8.0

    return round(cost, 4)


def _calculate_risk_premium(geometry: dict, params: dict) -> float:
    """
    Risk primi: kompleks parçalar için ek güvenlik marjı.
    """
    premium = 0.0

    complexity = geometry.get("cnc_complexity_score", 0)
    if complexity > 70:
        premium += 8.0
    elif complexity > 50:
        premium += 4.0

    # Non-watertight mesh → uncertain geometry
    if not geometry.get("is_watertight", True):
        premium += 3.0

    # Tight tolerance + high complexity = high risk
    tolerance = params.get("tolerance", "standard")
    if tolerance == "ultra" and complexity > 40:
        premium += 5.0

    # Titanium is hard to machine — higher risk
    material = params.get("material", "")
    if "titanium" in material.lower():
        premium += 5.0

    return round(premium, 4)


def _learning_factor(quantity: int) -> float:
    """Wright egrisi: q adet icin el emegi suresi carpani."""
    q = max(int(quantity), 1)
    if q == 1:
        return 1.0
    return q ** (math.log(LEARNING_RATE) / math.log(2))


def _quantity_discount(quantity: int) -> float:
    if quantity >= 1000: return 0.30
    if quantity >= 500:  return 0.25
    if quantity >= 100:  return 0.20
    if quantity >= 50:   return 0.15
    if quantity >= 10:   return 0.10
    if quantity >= 5:    return 0.05
    return 0.0


def _features_summary(geometry: dict) -> dict:
    """Feature özeti — UI'da gösterilecek"""
    holes = geometry.get("holes", [])
    pockets = geometry.get("pockets", [])
    slots = geometry.get("slots", [])
    edges = geometry.get("edges", {})
    turning = geometry.get("turning_features")

    summary = {
        "hole_count": len(holes),
        "pocket_count": len(pockets),
        "slot_count": len(slots),
        "total_features": len(holes) + len(pockets) + len(slots),
        "sharp_edges": edges.get("sharp_edges", 0),
        "fillets": edges.get("fillets", 0),
        "chamfers": edges.get("chamfers", 0),
        "complexity_score": geometry.get("cnc_complexity_score", 0),
        "complexity_level": _complexity_level(geometry.get("cnc_complexity_score", 0)),
    }

    if turning:
        summary["turning"] = {
            "is_turning_candidate": turning.get("is_turning_candidate", False),
            "roundness_score": turning.get("roundness_score", 0),
            "length_mm": turning.get("length_mm", 0),
            "max_diameter_mm": turning.get("max_diameter_mm", 0),
        }

    # List notable features
    notable = []
    for h in holes[:3]:
        notable.append(f"Delik Ø{h['diameter_mm']}mm × {h['depth_mm']}mm ({h['type']})")
    for p in pockets[:3]:
        notable.append(f"Cep {p['width_mm']}×{p['height_mm']}mm ({p['type']})")
    for s in slots[:2]:
        notable.append(f"Kanal {s['width_mm']}×{s['length_mm']}mm ({s['type']})")
    summary["notable_features"] = notable

    return summary


def _complexity_level(score: int) -> str:
    if score >= 70: return "very_high"
    if score >= 50: return "high"
    if score >= 30: return "medium"
    if score >= 15: return "low"
    return "simple"


def _cnc_confidence(geometry: dict, params: dict) -> dict:
    """Fiyat güven skoru."""
    score = 100
    reasons = []

    if not geometry.get("is_watertight", True):
        score -= 25
        reasons.append("Mesh kapalı değil — feature tespiti etkilenebilir")

    complexity = geometry.get("cnc_complexity_score", 0)
    if complexity > 70:
        score -= 20
        reasons.append("Çok yüksek geometrik kompleksite")
    elif complexity > 50:
        score -= 10
        reasons.append("Yüksek geometrik kompleksite")

    holes = geometry.get("holes", [])
    deep_holes = [h for h in holes if h["type"] == "deep_hole"]
    if deep_holes:
        score -= 15
        reasons.append(f"{len(deep_holes)} derin delik — fiyat tahmini düşük güven")

    material = params.get("material", "")
    if "titanium" in material.lower():
        score -= 10
        reasons.append("Titanyum işleme parametreleri değişken")

    level = "high" if score >= 75 else "medium" if score >= 50 else "low"
    return {
        "score": max(score, 0),
        "level": level,
        "recommend_manual_quote": score < 50,
        "reasons": reasons,
    }


def _cnc_routing(geometry: dict, technology: str, params: dict) -> dict:
    """Üretim yönlendirme önerisi."""
    complexity = geometry.get("cnc_complexity_score", 0)
    dims = geometry.get("dimensions_mm", {})
    max_dim = max(dims.get("x_mm", 0), dims.get("y_mm", 0), dims.get("z_mm", 0))

    routing = {
        "preferred_technology": technology,
        "machine_class": "3_axis" if complexity < 50 else "4_axis",
        "notes": [],
    }

    # Recommend 5-axis for very complex parts
    if complexity > 80:
        routing["machine_class"] = "5_axis"
        routing["notes"].append("5-eksen tezgah önerilir — yüksek kompleksite")

    # EDM recommendation for thin slots
    slots = geometry.get("slots", [])
    thin_slots = [s for s in slots if s["type"] == "thin_slot"]
    if thin_slots:
        routing["alternative"] = "edm"
        routing["notes"].append(f"{len(thin_slots)} ince kanal — EDM alternatifi")

    # Large part
    if max_dim > 300:
        routing["notes"].append(f"Parça {max_dim}mm — büyük tezgah kapasitesi gerekli")

    # Turning recommendation
    if technology != "cnc_turning":
        turning = geometry.get("turning_features")
        if turning and turning.get("is_turning_candidate"):
            routing["alternative"] = "cnc_turning"
            routing["notes"].append("Parça silindirik — tornalama daha ekonomik olabilir")

    # Batch recommendation
    volume = geometry.get("volume_cm3", 0)
    if volume < 10:
        routing["batch_recommended"] = True
        routing["notes"].append("Küçük parça — toplu siparişte setup maliyeti düşer")

    routing["notes"] = routing["notes"] if routing["notes"] else None
    return routing
