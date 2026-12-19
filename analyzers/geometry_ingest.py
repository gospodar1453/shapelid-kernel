"""
Cok formatli geometri alimi (Kernel v4)
=======================================
Tek giris noktasi: `ingest(filename, data)` -> engine'in bekledigi geometri dict'i.

Desteklenen formatlar
---------------------
3D kati (CAD) : .step .stp .iges .igs        -> cascadio (OpenCASCADE tessellation)
3D ag (mesh)  : .stl .obj .3mf .ply .glb .gltf -> trimesh
2D sac        : .dxf                          -> ezdxf (dxf_analyzer)
.dwg          : dogrudan okunamaz (ODA File Converter / LibreDWG gerekir) -> net hata

Neden cascadio
--------------
STEP/IGES'i OCP/CadQuery ile okumak imaja ~500 MB ekliyor. cascadio ayni isi 28 MB
wheel ile yapip glTF donduruyor, gerisini mevcut Trimesh hatti hallediyor.
16 NIST MBE PMI parcasinda olcum: hacim hatasi ortalama %0.218, en kotu %3.35,
parse 0.05-1.5 s/dosya.

Birim tuzaklari (kritik)
------------------------
- glTF metre tanimlidir: cascadio'nun STEP ciktisi mm icin x1000 gerekir.
- cascadio'nun IGES ciktisi dogrudan milimetredir: x1.
- Olcek formata baglidir, global degil. 1000^3 veya 25.4^3'luk fiyat hatasi buradan cikar.

Cok katili dosyalar
-------------------
Bir STEP birden fazla kati icerebilir. Bosluk (cavity) ya ters normal ile
(negatif imzali hacim, dogru sekilde cikarilir) ya da ayri pozitif kati olarak
gelebilir. Imzali hacimleri topluyoruz; bu NIST FTC-10'da 188.34 cm3 ile
B-rep gercegini (188.32) tutturuyor.
"""

import io
import os
import tempfile

import numpy as np
import trimesh

from analyzers.dxf_analyzer import analyze_dxf
from analyzers.stl_analyzer import analyze_mesh

MAX_BYTES = 120 * 1024 * 1024      # 120 MB sert limit
MAX_FACES = 4_000_000              # asiri tessellation korumasi

# ext -> (format adi, aile, mm'ye cevirmek icin carpan)
FORMATS = {
    ".step": ("STEP", "cad", 1000.0),
    ".stp":  ("STEP", "cad", 1000.0),
    ".iges": ("IGES", "cad", 1.0),
    ".igs":  ("IGES", "cad", 1.0),
    ".stl":  ("STL",  "mesh", 1.0),
    ".obj":  ("OBJ",  "mesh", 1.0),
    ".3mf":  ("3MF",  "mesh", 1.0),
    ".ply":  ("PLY",  "mesh", 1.0),
    # glTF teknik olarak metre tanimli ama disa aktaran araclar (trimesh dahil)
    # koordinatlari cevirmiyor. Bu yuzden 1.0 kabul edilir; yanlissa unit_scale ile ezilir.
    ".glb":  ("GLB",  "mesh", 1.0),
    ".gltf": ("GLTF", "mesh", 1.0),
    ".dxf":  ("DXF",  "sheet", 1.0),
    ".dwg":  ("DWG",  "sheet", 1.0),
}

SUPPORTED_3D = {e for e, (_, k, _) in FORMATS.items() if k in ("cad", "mesh")}
SUPPORTED_2D = {".dxf"}


class UnsupportedFormat(ValueError):
    """Kullaniciya 400 olarak donmesi gereken format hatasi."""


def detect_format(filename: str, data: bytes = b"") -> tuple:
    """(fmt, kind, scale) dondurur. Uzanti yalan soyluyorsa sihirli baytlara bakar."""
    ext = os.path.splitext(filename or "")[1].lower()

    if ext == ".dwg":
        raise UnsupportedFormat(
            "DWG dogrudan okunamiyor. Lutfen DXF olarak disa aktarip yukleyin."
        )
    if ext in FORMATS:
        return FORMATS[ext]

    head = (data or b"")[:2048]
    if head.lstrip()[:5] == b"ISO-1":
        return FORMATS[".step"]
    if head[:2] == b"PK":
        return FORMATS[".3mf"]
    if head[:15].strip().lower().startswith((b"solid", b"facet")):
        return FORMATS[".stl"]

    raise UnsupportedFormat(
        f"Desteklenmeyen format: {ext or '(uzantisiz)'}. "
        f"Kabul edilenler: {', '.join(sorted(SUPPORTED_3D | SUPPORTED_2D))}"
    )


def _scene_to_mesh(scene, scale: float):
    """cascadio/trimesh sahnesini tek mesh + imzali hacme cevirir."""
    if isinstance(scene, trimesh.Trimesh):
        parts = [scene]
    else:
        parts = [g for g in scene.geometry.values() if isinstance(g, trimesh.Trimesh)]

    if not parts:
        raise UnsupportedFormat("Dosyada ucgen ag bulunamadi.")

    for p in parts:
        if scale != 1.0:
            p.apply_scale(scale)

    signed_volume = float(sum(p.volume for p in parts))

    # Metrikler (alan, destek yuzeyi) icin ters normalleri duzelt
    fixed = []
    for p in parts:
        q = p.copy()
        if q.volume < 0:
            q.invert()
        fixed.append(q)

    mesh = trimesh.util.concatenate(fixed) if len(fixed) > 1 else fixed[0]
    return mesh, abs(signed_volume), len(parts)


def load_mesh(filename: str, data: bytes, auto_repair: bool = False, unit_scale=None):
    """3D dosyayi Trimesh'e cevirir. Donus: (mesh, fmt, info)"""
    if len(data) > MAX_BYTES:
        raise UnsupportedFormat(
            f"Dosya cok buyuk ({len(data)/1e6:.0f} MB). Ust sinir {MAX_BYTES/1e6:.0f} MB."
        )

    fmt, kind, scale = detect_format(filename, data)

    if kind == "cad":
        try:
            import cascadio
        except ImportError:
            raise UnsupportedFormat(
                "STEP/IGES destegi bu surumde yuklu degil (cascadio eksik)."
            )
        try:
            glb = cascadio.load(data, "step" if fmt == "STEP" else "iges")
        except Exception as e:
            raise UnsupportedFormat(
                f"{fmt} dosyasi okunamadi: {type(e).__name__}: {str(e)[:120]}"
            )
        scene = trimesh.load(io.BytesIO(glb), file_type="glb", process=False)
    else:
        ext = os.path.splitext(filename)[1].lower().lstrip(".")
        try:
            scene = trimesh.load(io.BytesIO(data), file_type=ext, force="mesh", process=False)
        except Exception as e:
            raise UnsupportedFormat(
                f"{fmt} dosyasi okunamadi: {type(e).__name__}: {str(e)[:120]}"
            )

    if unit_scale is not None:
        scale = float(unit_scale)

    mesh, volume_mm3, n_parts = _scene_to_mesh(scene, scale)
    warnings_extra = []

    # Birim sağlaması: STL/OBJ/3MF birim taşımaz, CAD'den metre veya inç çıkabilir.
    try:
        _mx = float(max(mesh.extents))
    except Exception:
        _mx = 0.0
    if 0 < _mx < 5.0 and 5.0 <= _mx * 1000.0 <= 6000.0:
        mesh.apply_scale(1000.0)
        volume_mm3 = volume_mm3 * 1e9
        warnings_extra.append({"severity": "WARNING", "code": "UNIT_AUTOSCALED",
                               "message": "Birim metre olarak algilandi, mm'ye cevrildi (x1000)."})

    if len(mesh.faces) == 0:
        raise UnsupportedFormat("Dosyada gecerli ucgen ag yok.")

    if len(mesh.faces) > MAX_FACES:
        mesh = mesh.simplify_quadric_decimation(MAX_FACES)

    if auto_repair and not mesh.is_watertight:
        try:
            trimesh.repair.fill_holes(mesh)
            trimesh.repair.fix_normals(mesh)
        except Exception:
            pass

    info = {
        "source_format": fmt,
        "format_family": kind,
        "unit_scale": scale,
        "solid_count": n_parts,
        "volume_mm3": volume_mm3,
        "warnings": warnings_extra,
    }
    return mesh, fmt, info


def write_temp_stl(mesh) -> str:
    """CNC ozellik analizi icin gecici dosya yazar.

    ADI ESKI KALDI, FORMAT GLB. STL/PLY gidis-donusu kose paylasimini bozuyor
    (155.844 -> 138.435 kose) ve duz yuzeyleri 'keskin kenar' gosterir
    (538 mm -> 7905 mm). GLB topolojiyi korur. glTF birimi metre oldugu icin
    mesh yazmadan once mm -> m, okurken analyze_cnc m -> mm cevirir.
    """
    fd, path = tempfile.mkstemp(suffix=".glb")
    os.close(fd)
    out = mesh.copy()
    out.apply_scale(0.001)          # mm -> m (glTF)
    out.export(path)
    return path


def ingest(filename: str, data: bytes, auto_repair: bool = False) -> dict:
    """Ana giris noktasi. engine.py'nin bekledigi geometri dict'ini dondurur."""
    if str(filename).lower().endswith(".dwg"):
        raise UnsupportedFormat(
            "DWG okunamiyor (ODA File Converter gerekir). DXF yukleyin.")
    fmt, kind, scale = detect_format(filename, data)

    # -- 2D sac --
    if kind == "sheet":
        fd, path = tempfile.mkstemp(suffix=".dxf")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            geometry = analyze_dxf(path)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        geometry["source_format"] = fmt
        geometry["format_family"] = "sheet"
        return geometry

    # -- 3D --
    mesh, fmt, info = load_mesh(filename, data, auto_repair=auto_repair)
    geometry = analyze_mesh(mesh, volume_mm3=info["volume_mm3"])
    geometry["source_format"] = fmt
    geometry["format_family"] = info["format_family"]
    geometry["solid_count"] = info["solid_count"]
    # load_mesh uyarilari (birim, cok katili) geometri bloguna tasinir
    for _w in (info.get("warnings") or []):
        geometry.setdefault("warnings", []).append(_w)

    _ext = float(max(mesh.extents)) if mesh.extents is not None else 0.0
    if _ext and (_ext < 1.0 or _ext > 6000.0):
        geometry.setdefault("warnings", []).append({
            "code": "UNIT_IMPLAUSIBLE",
            "severity": "medium",
            "message": f"En buyuk olcu {_ext:.1f} mm. Birim yanlis olabilir; unit_scale ile duzeltin.",
        })

    if not mesh.is_watertight:
        geometry.setdefault("warnings", []).append({
            "code": "MESH_NOT_WATERTIGHT",
            "severity": "medium",
            "message": "Ag kapali degil; hacim yaklasik. Fiyat guveni dusuk.",
        })

    return geometry
