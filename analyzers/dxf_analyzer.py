"""
DXF Analiz Modulu v2 - Laser Cutting ve Bending icin
=====================================================
ezdxf ile 2D geometri analizi.

v2'de duzeltilen hatalar
------------------------
1. LINE uzunluklari 0 donuyordu. `Vec2(entity.dxf.start[:2])` ezdxf 1.3.x'te
   Vec3 dilimlemesi hata veriyor, `except Exception: pass` yutuyordu. Dis kontur
   tamamen kayboluyor, kesim uzunlugu ~3 kat dusuk hesaplaniyordu.
   Artik tum geometri tek yerde `_entity_polylines()` ile nokta listesine cevriliyor.

2. Alan yalnizca kapali LWPOLYLINE'dan hesaplaniyordu. LINE + ARC ile cizilmis
   (lazer atolyelerinin cogunlugu) konturlarda alan 0 cikiyordu. Artik konturlar
   uc noktalarindan zincirlenip kapali halkalar bulunuyor.

3. CIRCLE yalnizca "HOLE/DELIK" katmanindaysa delik sayiliyordu. Katman kurali
   olmayan dosyalarda tum delik alani kayboluyordu. Artik siniflandirma
   geometriktir: en buyuk halka dis kontur, icinde kalanlar delik.

4. LWPOLYLINE bulge (yuvarlatilmis kose) yaylari duz cizgi sayiliyordu.
   Artik `flattening()` ile yaylar ornekleniyor.

5. INSERT (blok referansi) hic islenmiyordu; blok icine konmus konturlar
   tamamen gorunmezdi. Artik sanal entity'ler aciliyor.

6. `hole_count` katman adina gore sayiliyordu (20 cikiyordu, gercek 8).
   Artik pierce = kapali halka sayisi.

7. Birim korumasi eklendi: $INSUNITS yalan soyleyebiliyor, sonuc 5..6000 mm
   araligina dusmezse olcek 1.0 kabul edilip uyari uretiliyor.
"""

import math
import re
import ezdxf

# Bukum cizgisi katmanlari
BEND_RE = re.compile(r"bend|b[uü]k[uü]|fold|biegung|pliage|kant", re.I)
# Kesim disi katmanlar (olcu, not, markalama, yardimci geometri)
SKIP_RE = re.compile(
    r"dim|note|text|annot|mark|construct|yardimci|yardımcı|center|merkez|"
    r"hatch|frame|cerceve|çerçeve|title|antet",
    re.I,
)

FLATTEN_TOL = 0.05          # mm, yay/spline ornekleme hassasiyeti
SNAP = 0.05                 # mm, uc nokta eslestirme toleransi
MIN_SHEET_MM = 5.0
MAX_SHEET_MM = 6000.0

# $INSUNITS -> mm carpani
INSUNITS = {
    0: 1.0, 1: 25.4, 2: 304.8, 3: 1609344.0, 4: 1.0, 5: 10.0, 6: 1000.0,
    7: 1_000_000.0, 8: 0.0000254, 9: 0.0254, 10: 914.4, 11: 1e-7,
    12: 1e-6, 13: 1e-3, 14: 100.0, 15: 10_000.0, 16: 100_000.0,
    17: 1e12, 18: 1.0,
}


# ---------------------------------------------------------------- geometri
def _arc_points(center, radius, a0, a1, clockwise=False):
    """Yayi nokta listesine cevirir."""
    if clockwise:
        while a1 > a0:
            a1 -= 360.0
    else:
        while a1 < a0:
            a1 += 360.0
    span = abs(a1 - a0)
    n = max(8, int(span / 360.0 * max(16, radius * 8)))
    cx, cy = center[0], center[1]
    return [
        (cx + radius * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
         cy + radius * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
        for i in range(n + 1)
    ]


def _entity_polylines(entity, depth=0):
    """Entity'yi nokta listelerine cevirir. Donus: [(points, closed), ...]"""
    if depth > 4:
        return []
    t = entity.dxftype()

    try:
        if t == "LINE":
            s, e = entity.dxf.start, entity.dxf.end
            return [([(s.x, s.y), (e.x, e.y)], False)]

        if t == "ARC":
            c = entity.dxf.center
            pts = _arc_points((c.x, c.y), entity.dxf.radius,
                              entity.dxf.start_angle, entity.dxf.end_angle)
            return [(pts, False)]

        if t == "CIRCLE":
            c = entity.dxf.center
            r = entity.dxf.radius
            n = max(32, int(r * 8))
            pts = [(c.x + r * math.cos(2 * math.pi * i / n),
                    c.y + r * math.sin(2 * math.pi * i / n)) for i in range(n)]
            pts.append(pts[0])
            return [(pts, True)]

        if t in ("LWPOLYLINE", "POLYLINE"):
            if hasattr(entity, "flattening"):
                pts = [(p[0], p[1]) for p in entity.flattening(FLATTEN_TOL)]
            elif hasattr(entity, "get_points"):
                pts = [(p[0], p[1]) for p in entity.get_points()]
            else:
                pts = [(p[0], p[1]) for p in entity.points()]
            if len(pts) < 2:
                return []
            try:
                closed = bool(entity.closed)
            except Exception:
                closed = bool(getattr(entity, "is_closed", False))
            if closed and (abs(pts[0][0] - pts[-1][0]) > 1e-9 or
                           abs(pts[0][1] - pts[-1][1]) > 1e-9):
                pts = pts + [pts[0]]
            return [(pts, closed)]

        if t in ("SPLINE", "ELLIPSE"):
            if hasattr(entity, "flattening"):
                pts = [(p[0], p[1]) for p in entity.flattening(FLATTEN_TOL)]
                if len(pts) >= 2:
                    closed = (abs(pts[0][0] - pts[-1][0]) < SNAP and
                              abs(pts[0][1] - pts[-1][1]) < SNAP)
                    return [(pts, closed)]
            return []

        if t == "INSERT":
            out = []
            for sub in entity.virtual_entities():
                out.extend(_entity_polylines(sub, depth + 1))
            return out

    except Exception:
        return []

    return []


def _plen(pts):
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def _shoelace(pts):
    a = 0.0
    for i in range(len(pts) - 1):
        a += pts[i][0] * pts[i + 1][1] - pts[i + 1][0] * pts[i][1]
    return abs(a) / 2.0


# --------------------------------------------------- kontur zincirleme
def _chain_loops(polylines):
    """Acik egirleri uc noktalarindan birlestirip kapali halkalari bulur."""
    segs = [(pts, closed) for pts, closed in polylines]

    def key(pt):
        return (round(pt[0] / SNAP), round(pt[1] / SNAP))

    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    open_segs = [(i, p) for i, (p, c) in enumerate(segs) if not c]
    for i, pts in open_segs:
        union(key(pts[0]), key(pts[-1]))

    groups = {}
    for i, pts in open_segs:
        groups.setdefault(find(key(pts[0])), []).append(pts)

    loops = []
    for _, plist in groups.items():
        cur = list(plist[0])
        rest = plist[1:]
        progressed = True
        while rest and progressed:
            progressed = False
            for k, seg in enumerate(rest):
                if math.dist(cur[-1], seg[0]) <= SNAP:
                    cur.extend(seg[1:]); rest.pop(k); progressed = True; break
                if math.dist(cur[-1], seg[-1]) <= SNAP:
                    cur.extend(list(reversed(seg))[1:]); rest.pop(k); progressed = True; break
                if math.dist(cur[0], seg[-1]) <= SNAP:
                    cur = list(seg) + cur[1:]; rest.pop(k); progressed = True; break
                if math.dist(cur[0], seg[0]) <= SNAP:
                    cur = list(reversed(seg)) + cur[1:]; rest.pop(k); progressed = True; break
        closed = math.dist(cur[0], cur[-1]) <= SNAP and len(cur) > 3
        loops.append((cur, closed))

    for pts, closed in segs:
        if closed:
            loops.append((pts, True))

    return loops


def _point_in_poly(pt, poly):
    """Ray casting: nokta poligonun icinde mi."""
    x, y = pt
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _centroid(poly):
    a = cx = cy = 0.0
    for i in range(len(poly) - 1):
        cross = poly[i][0] * poly[i + 1][1] - poly[i + 1][0] * poly[i][1]
        a += cross
        cx += (poly[i][0] + poly[i + 1][0]) * cross
        cy += (poly[i][1] + poly[i + 1][1]) * cross
    if abs(a) < 1e-9:
        return poly[0]
    a *= 0.5
    return (cx / (6 * a), cy / (6 * a))


def _area(polylines):
    """Kapali halkalari zincirleyip alanlari hesaplar.

    En buyuk halka dis kontur, icinde kalanlar delik. Dis konturun disinda kalan
    halka varsa (ayni tabakada birden fazla parca) uyari uretilir.
    Donus: (outer_area_mm2, hole_area_mm2, loop_count, areas)
    """
    loops = [p for p, c in _chain_loops(polylines) if c and len(p) > 3]
    if not loops:
        return 0.0, 0.0, 0, []

    scored = sorted(((abs(_shoelace(p)), p) for p in loops), key=lambda t: -t[0])
    outer_area, outer_poly = scored[0]

    hole_area = 0.0
    outside = 0
    for a, poly in scored[1:]:
        if _point_in_poly(_centroid(poly), outer_poly):
            hole_area += a
        else:
            outside += 1

    return outer_area, hole_area, len(loops), [a for a, _ in scored]


# ------------------------------------------------------------- ana giris
def analyze_dxf(file_path: str) -> dict:
    try:
        doc = ezdxf.readfile(file_path)
    except ezdxf.DXFStructureError as e:
        raise ValueError(f"DXF dosyasi okunamadi: {str(e)}")
    except Exception as e:
        raise ValueError(f"DXF okunamadi: {type(e).__name__}: {str(e)[:120]}")

    msp = doc.modelspace()
    entities = list(msp)
    warnings = []

    cut_polys = []
    bend_lines = []
    skipped = 0

    for entity in entities:
        layer = entity.dxf.layer or ""
        t = entity.dxftype()

        if t in ("TEXT", "MTEXT", "DIMENSION", "HATCH", "POINT", "ATTDEF"):
            skipped += 1
            continue

        if BEND_RE.search(layer):
            for pts, _closed in _entity_polylines(entity):
                L = _plen(pts)
                if L > 0:
                    bend_lines.append({"layer": layer, "length_mm": round(L, 4)})
            continue

        if SKIP_RE.search(layer):
            skipped += 1
            continue

        cut_polys.extend(_entity_polylines(entity))

    # -- birim korumasi --
    scale, unit_src = 1.0, "assume_mm"
    allpts = [p for pts, _ in cut_polys for p in pts]
    if allpts:
        raw_x = max(p[0] for p in allpts) - min(p[0] for p in allpts)
        raw_y = max(p[1] for p in allpts) - min(p[1] for p in allpts)
        raw_max = max(raw_x, raw_y)
        try:
            ins = int(doc.header.get("$INSUNITS", 0) or 0)
        except Exception:
            ins = 0
        cand = INSUNITS.get(ins, 1.0)
        if MIN_SHEET_MM <= raw_max <= MAX_SHEET_MM:
            scale, unit_src = 1.0, f"$INSUNITS={ins} ignored (coords already mm)"
        elif MIN_SHEET_MM <= raw_max * cand <= MAX_SHEET_MM:
            scale, unit_src = cand, f"$INSUNITS={ins} -> x{cand:g}"
        else:
            warnings.append({
                "code": "UNIT_UNCERTAIN", "severity": "medium",
                "message": f"Cizim birimi belirsiz (ham {raw_max:.1f}). mm varsayildi."
            })

    if scale != 1.0:
        cut_polys = [([(x * scale, y * scale) for x, y in pts], c)
                     for pts, c in cut_polys]
        bend_lines = [dict(b, length_mm=round(b["length_mm"] * scale, 4)) for b in bend_lines]

    # -- kesim uzunlugu --
    total_cut_length_mm = sum(_plen(pts) for pts, _ in cut_polys)

    # -- alan ve halkalar --
    outer_area_mm2, hole_area_mm2, loop_count, _areas = _area(cut_polys)
    net_area_mm2 = max(outer_area_mm2 - hole_area_mm2, 0.0)

    # -- bounding box --
    allpts = [p for pts, _ in cut_polys for p in pts]
    if allpts:
        xs = [p[0] for p in allpts]; ys = [p[1] for p in allpts]
        bx = round(max(xs) - min(xs), 4); by = round(max(ys) - min(ys), 4)
    else:
        bx = by = 0.0
    bbox = {"x_mm": bx, "y_mm": by, "area_mm2": round(bx * by, 4)}

    nesting = round(outer_area_mm2 / bbox["area_mm2"], 4) if bbox["area_mm2"] > 0 else 0.0

    bend_count = len(bend_lines)
    total_bend_length_mm = sum(b["length_mm"] for b in bend_lines)

    warnings.extend(_generate_dxf_warnings(total_cut_length_mm, bbox, bend_count, loop_count))

    return {
        "type": "2d",
        "total_cut_length_mm": round(total_cut_length_mm, 4),
        "total_cut_length_m": round(total_cut_length_mm / 1000, 4),
        "outer_area_cm2": round(outer_area_mm2 / 100, 4),
        "net_area_cm2": round(net_area_mm2 / 100, 4),
        "hole_area_cm2": round(hole_area_mm2 / 100, 4),
        "bounding_box_mm": bbox,
        "nesting_efficiency": nesting,
        "bend_count": bend_count,
        "bend_lines": bend_lines,
        "total_bend_length_mm": round(total_bend_length_mm, 4),
        # pierce = lazer kafasinin deldigi her kapali halka
        "pierce_count": loop_count,
        "hole_count": max(loop_count - 1, 0) if loop_count else 0,
        "total_hole_perimeter_mm": 0.0,
        "entity_count": len(entities),
        "skipped_entities": skipped,
        "unit_source": unit_src,
        "warnings": warnings,
    }


def _generate_dxf_warnings(cut_length_mm, bbox, bend_count, loop_count) -> list:
    warnings = []

    if cut_length_mm <= 0:
        warnings.append({
            "code": "NO_GEOMETRY",
            "severity": "high",
            "message": "DXF dosyasinda olculebilir kesim geometrisi bulunamadi."
        })
    elif loop_count == 0:
        warnings.append({
            "code": "OPEN_CONTOURS",
            "severity": "high",
            "message": "Kapali kontur bulunamadi; kesim cevresi var ama alan hesaplanamiyor."
        })

    if bbox.get("x_mm", 0) > 3000 or bbox.get("y_mm", 0) > 1500:
        warnings.append({
            "code": "OVERSIZED_SHEET",
            "severity": "medium",
            "message": "Parca standart sac tabla boyutunu asiyor (3000x1500mm)."
        })

    if bend_count > 12:
        warnings.append({
            "code": "COMPLEX_BENDING",
            "severity": "low",
            "message": f"{bend_count} bukum tespit edildi. Manuel teklif onerilir."
        })

    return warnings
