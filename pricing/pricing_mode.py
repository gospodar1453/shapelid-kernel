# -*- coding: utf-8 -*-
"""Hangi (format ailesi, teknoloji) kombinasyonunda otomatik fiyat verilecegini belirler.

Ilke: olcumle dogrulanmamis kombinasyonda otomatik fiyat GOSTERILMEZ,
manuel teklife dusulur. Xometry de ayni sekilde davraniyor (bozuk STL'de
"Manual Quote Required" donuyor).

Mod seviyeleri:
  auto     : geometri ve maliyet modeli dogrulanmis, fiyat gosterilebilir
  estimate : fiyat gosterilebilir ama bant genis, kullaniciya "tahmini" denir
  manual   : otomatik fiyat yok, muhendis teklifi gerekir
"""

AUTO = "auto"
ESTIMATE = "estimate"
MANUAL = "manual"

# Sebep kodlari (frontend'de insan diline cevrilecek)
REASONS = {
    "unit_implausible":      "Dosya birimi belirsiz (metre/inch olabilir), olcek dogrulanmali.",
    "powder_bed_nesting":    "Toz yatagi maliyeti hazne doluluk payina bagli; nesting modeli henuz yok.",
    "unit_unconfirmed":      "Dosya birimi otomatik olceklendi (x1000). Olcu onaylanmadan fiyat uretilmez.",
    "cnc_uncalibrated":      "CNC fiyati Xometry TR referanslariyla kalibre edildi (3 parca); yerel tedarikci teklifiyle henuz dogrulanmadi.",
    "mesh_cnc_unsupported":  "STL/yuzey dosyasindan CNC fiyati uretilemez: CNC maliyeti tolerans ve yuzey kalitesine baglidir, bu veriler mesh dosyasinda yok. STEP yukleyin.",
    "build_time_heuristic":  "Baski suresi modeli ince/genis parcalarda sapiyor.",
    "bend_setup":            "Bukum programi setup'i bicim bazinda modellenmiyor.",
    "no_cost_data":          "Bu teknoloji icin maliyet verisi yok.",
    "unknown_technology":    "Bilinmeyen teknoloji.",
    "unknown_format":        "Geometri bicimi taninmadi.",
}


def _has_unit_warning(geometry):
    for w in (geometry or {}).get("warnings", []) or []:
        code = (w or {}).get("code", "")
        if code in ("UNIT_IMPLAUSIBLE", "UNIT_AUTOSCALED"):
            return True
    return False


def pricing_mode(kind, technology, geometry=None, quantity=1):
    """(mode, [reason_code, ...]) dondurur.

    kind        : "3d" | "sheet"
    technology  : fdm, sla, sls, mjf, dmls, polyjet, cnc_milling, cnc_turning, edm, laser, bending
    geometry    : uyarilari okumak icin
    """
    tech = (technology or "").lower()

    # ── Kucuk parca kapisi ──
    # Fiyat bu boyutta geometriden degil sabit giderden olusur; motorun
    # soyledigi sayi parcanin maliyetini temsil etmez. Xometry de bu
    # parcalarda otomatik fiyat vermiyor.
    vol = float((geometry or {}).get("volume_cm3") or 0)
    dims = (geometry or {}).get("dimensions_mm") or {}
    bbox_max = max([float(v) for v in dims.values()] or [0])
    # Kucuk parca kapisi adet duyarli: 25+ adette seri uretim maliyeti dusuk
    # oldugu icin otomatik fiyat engellenmez.
    if int(quantity or 1) < 25:
        if vol and vol < 0.5:
            return MANUAL, ["part_too_small"]
        if bbox_max and bbox_max < 10.0:
            return MANUAL, ["part_too_small"]

    # detect_format "cad" | "mesh" | "sheet" dondurur; 3D ailesini birlestir
    if kind in ("cad", "mesh"):
        kind = "3d"

    if kind not in ("3d", "sheet"):
        return MANUAL, ["unknown_format"]

    # Birim supheliyse hicbir teknolojide otomatik fiyat verilmez
    if _has_unit_warning(geometry):
        return MANUAL, ["unit_implausible"]

    if kind == "sheet":
        if tech == "laser":
            return AUTO, []
        if tech == "bending":
            return ESTIMATE, ["bend_setup"]
        return MANUAL, ["unknown_technology"]

    # 3D
    if tech in ("sls", "mjf"):
        # Nesting doluluk verisi verildiyse toz yatagi maliyeti hesaplanabilir.
        _ne = (geometry or {}).get("nesting_efficiency")
        if not _ne:
            return MANUAL, ["powder_bed_nesting"]
        return ESTIMATE, ["build_time_heuristic"]
    if tech in ("dmls", "polyjet"):
        return MANUAL, ["no_cost_data"]
    # Mesh dosyalari (STL/OBJ/PLY/GLB/3MF) B-rep tasimaz: tolerans, yuzey
    # kalitesi, delik/cep topolojisi yok. CNC'de bunlar maliyetin parcasi.
    _fam = str((geometry or {}).get("format_family") or kind or "").lower()
    # Mesh birimi sessizce x1000 olceklendiyse kullanici onayi olmadan fiyat verilmez.
    if _fam == "mesh":
        _w = (geometry or {}).get("warnings") or []
        if any(isinstance(x, dict) and x.get("code") == "UNIT_AUTOSCALED" for x in _w):
            return MANUAL, ["unit_unconfirmed"]
    if _fam == "mesh" and tech in ("cnc_milling", "cnc_turning", "edm"):
        return MANUAL, ["mesh_cnc_unsupported"]
    if tech in ("cnc_milling", "cnc_turning", "edm"):
        # v4.3.0: CNC artik estimate. Kalibrasyon Xometry TR ile yapildi
        # (COLLAR +28%, HANDLE +14%, BASE -6%); gerekce uyari olarak kalir.
        return ESTIMATE, ["cnc_uncalibrated"]
    if tech in ("fdm", "sla"):
        return ESTIMATE, ["build_time_heuristic"]
    return MANUAL, ["unknown_technology"]


def describe(mode, codes):
    """Frontend icin okunabilir ozet."""
    return {
        "mode": mode,
        "auto_price": mode == AUTO,
        "manual_quote_required": mode == MANUAL,
        "reasons": [{"code": c, "message": REASONS.get(c, c)} for c in codes],
    }
