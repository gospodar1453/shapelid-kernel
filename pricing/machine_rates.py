"""
Makine Saatlik Maliyet Tablosu — USD bazlı
Kaynak: Türkiye piyasa araştırması, Temmuz 2026
Kur referansı: 1 USD = 47 TRY

Maliyet kalemleri:
- Amortisman (makine ömrü 7-10 yıl)
- Enerji (kWh × Türkiye sanayi elektrik ~3.5 TL/kWh)
- Bakım/onarım (%8-12 yıllık)
- Operatör işçiliği (Türkiye OSB ortalama)
- Sarf malzeme (gaz, soğutucu, vs.)

Saatlik ücretler, Türkiye'deki fason imalatçı piyasa ortalamalarına göre kalibre edilmiştir.
"""

USD_TRY_REF = 47.0

MACHINE_RATES = {
    # ── FDM ──────────────────────────────────────────────────────────────
    # Türkiye'de FDM servisi rekabetçi — masa üstü makineler yaygın
    # Piyasa saatlik: 100–300 TL/saat → $2.13–$6.38/saat | ortalama ~150 TL/saat
    "fdm": {
        "hourly_rate": 3.20,       # ~150 TL/saat → $3.20/saat (Prusa/Bambu Lab seviyesi)
        "hourly_rate_try": 150,
        "setup_cost": 1.50,        # ~70 TL (plaka hazırlık + kalibrasyon)
        "setup_cost_try": 70,
        "name": "FDM Yazıcı",
        "note": "Masa üstü FDM (Prusa/Bambu/Creality tipi)"
    },

    # ── SLA ──────────────────────────────────────────────────────────────
    # SLA servisi az, reçine+UV işlemi ekstra — ortalama ~300 TL/saat
    "sla": {
        "hourly_rate": 6.40,       # ~300 TL/saat → $6.38/saat
        "hourly_rate_try": 300,
        "setup_cost": 2.50,        # ~117 TL (reçine hazırlık + destek yapısı)
        "setup_cost_try": 117,
        "name": "SLA Yazıcı",
        "note": "MSLA/LCD veya DLP tabanlı"
    },

    # ── SLS ──────────────────────────────────────────────────────────────
    # Endüstriyel SLS — Türkiye'de az sayıda servis merkezi
    # Avrupa fiyatı ~€80-120/saat; Türkiye'de ~€50-70/saat (~$55-75)
    "sls": {
        "hourly_rate": 55.00,      # ~2.585 TL/saat → $55/saat (EOS/Formlabs Fuse)
        "hourly_rate_try": 2585,
        "setup_cost": 35.00,       # ~1.645 TL (toz yükleme + ısınma ~45 dk)
        "setup_cost_try": 1645,
        "name": "SLS Sistemi",
        "note": "Endüstriyel SLS (EOS/3D Systems tipi)"
    },

    # ── MJF ──────────────────────────────────────────────────────────────
    # HP MJF — Türkiye'de çok az var, Avrupa fiyatlarına yakın
    "mjf": {
        "hourly_rate": 65.00,      # ~3.055 TL/saat → $65/saat (HP Jet Fusion 5200)
        "hourly_rate_try": 3055,
        "setup_cost": 40.00,       # ~1.880 TL
        "setup_cost_try": 1880,
        "name": "HP MJF Sistemi",
        "note": "HP Jet Fusion serisi"
    },

    # ── DMLS ─────────────────────────────────────────────────────────────
    # Metal 3D baskı — Türkiye'de neredeyse yok, fiyat Avrupa referanslı
    "dmls": {
        "hourly_rate": 120.00,     # ~5.640 TL/saat (EOS M290 tipi)
        "hourly_rate_try": 5640,
        "setup_cost": 80.00,       # build plate hazırlık + argon gaz
        "setup_cost_try": 3760,
        "name": "DMLS Metal 3D Baskı",
        "note": "EOS/SLM Solutions tipi — Avrupa referanslı"
    },

    # ── FİBER LAZER KESİM ────────────────────────────────────────────────
    # Türkiye piyasa: 3kW → 800-1.200 TL/saat | 6kW → 1.500-2.200 TL/saat
    # Ortalama 3-4kW makine ~1.000 TL/saat → $21.28/saat
    "laser": {
        "hourly_rate": 21.30,      # ~1.000 TL/saat → $21.28/saat (3kW fiber lazer)
        "hourly_rate_try": 1000,
        "setup_cost": 6.40,        # ~300 TL (program yükleme + malzeme yerleştirme)
        "setup_cost_try": 300,
        "name": "Fiber Lazer Kesim (3kW)",
        "note": "Bersa/Baykal/Ermaksan 3kW fiber lazer — Temmuz 2026"
    },

    # ── ABKANT PRES (BENDING) ────────────────────────────────────────────
    # Türkiye piyasa: CNC abkant ~800-2.000 TL/saat | ortalama ~1.200 TL/saat
    "bending": {
        "hourly_rate": 25.50,      # ~1.200 TL/saat → $25.53/saat
        "hourly_rate_try": 1200,
        "setup_cost": 8.50,        # ~400 TL (kalıp kurulum + program)
        "setup_cost_try": 400,
        "name": "CNC Abkant Pres",
        "note": "Baykal/Ermaksan CNC abkant — Temmuz 2026"
    },

    # ── CNC TORNA ────────────────────────────────────────────────────────
    # Türkiye piyasa: 2-3 eksen CNC torna ~500-2.000 TL/saat | ortalama ~900 TL/saat
    "cnc_turning": {
        "hourly_rate": 37.00,      # TR 2026 kaynak: $31-44/sa torna (Tornelle)
        "hourly_rate_try": 1895,
        "setup_cost": 12.75,       # ~600 TL (takım kurulum + referans alma)
        "setup_cost_try": 600,
        "name": "CNC Torna (2-3 eksen)",
        "note": "Türkmaksan/Doosan tipi — Temmuz 2026"
    },

    # ── CNC FREZE ────────────────────────────────────────────────────────
    # Türkiye piyasa: 3 eksen VMC ~700-3.000 TL/saat | ortalama ~1.400 TL/saat
    "cnc_milling": {
        "hourly_rate": 41.00,      # TR 2026 kaynak: $33-50/sa (Tornelle)
        "hourly_rate_try": 2100,
        "setup_cost": 17.00,       # ~800 TL (fixture + sıfırlama)
        "setup_cost_try": 800,
        "name": "CNC Freze (3 eksen VMC)",
        "note": "Haas/Mazak/DMG Mori tipi — Temmuz 2026"
    },

    # ── EDM ──────────────────────────────────────────────────────────────
    # Tel erozyon — özel, pahalı işlem
    "edm": {
        "hourly_rate": 45.00,      # TR 2026 kaynak: tel erozyonu ust bandi
        "hourly_rate_try": 2305,
        "setup_cost": 25.00,       # ~1.175 TL (tel germe + program)
        "setup_cost_try": 1175,
        "name": "EDM Tel Erozyon",
        "note": "Mitsubishi/Fanuc tel erozyon — Temmuz 2026"
    },
}


# ── Ülke bazlı üretim profilleri ──
# rate_factor: TR makine/emek saat ücretlerine uygulanan çarpan.
# confidence: "sourced" = yayınlanmış 2026 aralığından, "estimate" = sektör ortalaması.
COUNTRY_PROFILES = {
    "TR": {"name": "Türkiye", "currency": "TRY", "rate_factor": 1.00, "confidence": "sourced",
           "basis": "2026 TR fason: freze $33-50/sa, torna $31-44/sa (Tornelle USA-Turkey karşılaştırması)"},
    "US": {"name": "United States", "currency": "USD", "rate_factor": 2.25, "confidence": "sourced",
           "basis": "2026 US: freze $75-110/sa, torna $70-100/sa"},
    "CA": {"name": "Canada", "currency": "CAD", "rate_factor": 1.68, "confidence": "sourced",
           "basis": "cnc-estimator CALIBRATION.md: 95 CAD/sa freze"},
    "CN": {"name": "China", "currency": "CNY", "rate_factor": 0.85, "confidence": "sourced",
           "basis": "2026 CN: freze $25-50/sa, torna $20-40/sa"},
    "TW": {"name": "Taiwan", "currency": "TWD", "rate_factor": 0.95, "confidence": "estimate",
           "basis": "Asya ortalaması, doğrulanmadı"},
    "DE": {"name": "Germany", "currency": "EUR", "rate_factor": 2.10, "confidence": "estimate",
           "basis": "AB orta segment, doğrulanmadı"},
    "GB": {"name": "United Kingdom", "currency": "GBP", "rate_factor": 2.20, "confidence": "estimate",
           "basis": "UK orta segment, doğrulanmadı"},
}
DEFAULT_COUNTRY = "TR"


def get_country_profile(code: str) -> dict:
    c = (code or DEFAULT_COUNTRY).strip().upper()
    prof = COUNTRY_PROFILES.get(c) or COUNTRY_PROFILES[DEFAULT_COUNTRY]
    return {"code": c if c in COUNTRY_PROFILES else DEFAULT_COUNTRY, **prof}
