"""Perfiles de sensor: collection ID exacto -> mapa símbolo ASI -> nombre de banda GEE.

Transcripto de `ee_extra.Spectral.utils._get_expression_map` (bandas/índices) y
`ee_extra.QA.clouds.maskClouds` (compatibilidad de máscara — tabla DISTINTA e
independiente, [HALLAZGO-2.4]). Paquete `ee_extra` versión pineada `2025.7.2`
(descargado del wheel de PyPI — el repo `davemlz/ee_extra` en GitHub ya no existe).

Sólo ópticos ([F0] decisión 2): S2 ×4, Landsat 4-9 C1 SR / C2 L2, MODIS GQ/GA/MCD43A4
en /006/ y /061/. SAR excluido (S1_GRD, PALSAR). Sentinel-3 no soporta índices (sólo
aparece en maskClouds del lado de ee_extra, no en lookupPlatform de índices)."""
from __future__ import annotations

from app.dominio.avisos import NOTA_SLC
from dataclasses import dataclass


# Sentinel-2 sin harmonizar: desde 2022-01-25 (baseline 04.00) trae un offset de +1000 DN que
# `escalarS2` no resta: la serie da un salto falso. Se dejan de ofrecer; las recetas viejas migran
# a su `_HARMONIZED`.
_S2_SIN_HARMONIZAR = {"COPERNICUS/S2": "COPERNICUS/S2_HARMONIZED",
                      "COPERNICUS/S2_SR": "COPERNICUS/S2_SR_HARMONIZED"}


def es_deprecada(cid: str) -> bool:
    return "/C01/" in cid or cid.startswith("MODIS/006/") or cid in _S2_SIN_HARMONIZAR


def motivo_deprecacion(cid: str) -> str:
    """Por qué ya no se ofrece una colección deprecada (para el aviso al cargar una receta vieja)."""
    if cid in _S2_SIN_HARMONIZAR:
        return "no está harmonizada (tiene un salto de +0,1 de reflectancia desde enero de 2022)"
    return "fue discontinuada por Google"


def equivalente_vigente(cid: str) -> str | None:
    """Equivalente obvio de una colección deprecada (C1 -> C2 L2 mismo satélite y tier;
    MODIS 006 -> 061 mismo producto; S2 sin harmonizar -> `_HARMONIZED`). None si no está deprecada o no hay equivalente."""
    if cid in _S2_SIN_HARMONIZAR:
        return _S2_SIN_HARMONIZAR[cid]
    if cid.startswith("MODIS/006/"):
        return cid.replace("MODIS/006/", "MODIS/061/", 1)
    if "/C01/" in cid and cid.endswith("_SR"):
        return cid.replace("/C01/", "/C02/", 1)[:-len("_SR")] + "_L2"
    return None


@dataclass(frozen=True)
class PerfilSensor:
    collection_id: str
    display_name: str
    bandas: dict[str, str]        # símbolo ASI -> nombre de banda GEE (N -> 'B8')
    soporta_mascara: bool         # de ee_extra/QA/clouds.py (tabla distinta, decisión F0)
    escala_nativa_m: int | None = None   # resolución nativa en metros
    fecha_inicio: str | None = None      # ISO yyyy-MM-dd, primer dato de la colección
    fecha_fin: str | None = None         # ISO; None = activa hoy (o fin no verificado)
    prop_nubes: str | None = None        # propiedad GEE de % nubes; None = sin propiedad (MODIS)

    @property
    def simbolos_disponibles(self) -> frozenset[str]:
        return frozenset(self.bandas.keys())

    @property
    def rotulo_ui(self) -> str:
        """Texto del combo de sensor: display_name; el recomendado (S2 SR harmonizado) usa un
        rótulo corto para que "recomendado" no quede cortado en el combo."""
        if self.collection_id == "COPERNICUS/S2_SR_HARMONIZED":
            return "Sentinel-2 SR · recomendado"
        return self.display_name

    @property
    def deprecada(self) -> bool:
        """Colección discontinuada por Google (Landsat C1, MODIS 006) o S2 sin harmonizar: el
        compilador la sigue entendiendo, pero la UI ya no la ofrece."""
        return es_deprecada(self.collection_id)


_S2 = {"A": "B1", "B": "B2", "G": "B3", "R": "B4", "RE1": "B5", "RE2": "B6",
       "RE3": "B7", "N": "B8", "N2": "B8A", "WV": "B9", "S1": "B11", "S2": "B12"}

_L8 = {"A": "B1", "B": "B2", "G": "B3", "R": "B4", "N": "B5",
       "S1": "B6", "S2": "B7", "T1": "B10", "T2": "B11"}

_L8C2 = {"A": "SR_B1", "B": "SR_B2", "G": "SR_B3", "R": "SR_B4", "N": "SR_B5",
         "S1": "SR_B6", "S2": "SR_B7", "T1": "ST_B10"}          # sin T2 ([HALLAZGO-2.5])

_L45 = {"B": "B1", "G": "B2", "R": "B3", "N": "B4",
        "S1": "B5", "T1": "B6", "S2": "B7"}

_L45C2 = {"B": "SR_B1", "G": "SR_B2", "R": "SR_B3", "N": "SR_B4",
          "S1": "SR_B5", "T1": "ST_B6", "S2": "SR_B7"}

_L7 = {"B": "B1", "G": "B2", "R": "B3", "N": "B4",
       "S1": "B5", "T1": "B6", "S2": "B7"}

_L7C2 = {"B": "SR_B1", "G": "SR_B2", "R": "SR_B3", "N": "SR_B4",
         "S1": "SR_B5", "T1": "ST_B6", "S2": "SR_B7"}

_MOD09GQ = {"R": "sur_refl_b01", "N": "sur_refl_b02"}

_MOD09GA = {"B": "sur_refl_b03", "G": "sur_refl_b04", "R": "sur_refl_b01",
            "N": "sur_refl_b02", "S1": "sur_refl_b06", "S2": "sur_refl_b07"}

_MCD43A4 = {"B": "Nadir_Reflectance_Band3", "G": "Nadir_Reflectance_Band4",
            "R": "Nadir_Reflectance_Band1", "N": "Nadir_Reflectance_Band2",
            "S1": "Nadir_Reflectance_Band6", "S2": "Nadir_Reflectance_Band7"}

# Longitud de onda central (nm) de las bandas que usan las fórmulas con `lambda*` (FAI, FDI, CRSWIR…).
# Son del sensor, no un parámetro a elegir. Transcripto de `_get_expression_map` de ee_extra.
_ONDAS = (                      # (fragmento del cid, {símbolo: nm})
    ("COPERNICUS/S2", {"G": 559.8, "R": 664.6, "N": 832.8, "N2": 864.7, "S1": 1613.7, "S2": 2202.4}),
    ("LANDSAT/LC0", {"G": 560.0, "R": 655.0, "N": 865.0, "S1": 1610.0, "S2": 2200.0}),
    ("LANDSAT/LE07", {"G": 560.0, "R": 660.0, "N": 835.0, "S1": 1650.0, "S2": 2220.0}),
    ("LANDSAT/LT0", {"G": 560.0, "R": 660.0, "N": 830.0, "S1": 1650.0, "S2": 2215.0}),
    ("MODIS/", {"G": 555.0, "R": 645.0, "N": 858.5, "S1": 1640.0, "S2": 2130.0}),
)


def longitudes_onda(cid: str) -> dict[str, float]:
    """{'lambdaR': 664.6, ...} (nm) de la colección."""
    ondas = next(v for k, v in _ONDAS if cid.startswith(k))
    return {f"lambda{s}": nm for s, nm in ondas.items()}


# collection IDs con maskClouds disponible (ee_extra/QA/clouds.py::maskClouds lookup).
# NOTA: S2 TOA (COPERNICUS/S2, COPERNICUS/S2_HARMONIZED) NO está acá — soporta índices
# pero no máscara ([HALLAZGO-2.4]). MOD09GQ/MYD09GQ tampoco (sólo Q1/A1/GA de MODIS).
_CON_MASCARA = frozenset({
    "COPERNICUS/S2_SR", "COPERNICUS/S2_SR_HARMONIZED",
    "LANDSAT/LC08/C01/T1_SR", "LANDSAT/LC08/C01/T2_SR",
    "LANDSAT/LC08/C02/T1_L2", "LANDSAT/LC08/C02/T2_L2",
    "LANDSAT/LC09/C02/T1_L2", "LANDSAT/LC09/C02/T2_L2",
    "LANDSAT/LE07/C01/T1_SR", "LANDSAT/LE07/C01/T2_SR",
    "LANDSAT/LE07/C02/T1_L2", "LANDSAT/LE07/C02/T2_L2",
    "LANDSAT/LT05/C01/T1_SR", "LANDSAT/LT05/C01/T2_SR",
    "LANDSAT/LT05/C02/T1_L2", "LANDSAT/LT05/C02/T2_L2",
    "LANDSAT/LT04/C01/T1_SR", "LANDSAT/LT04/C01/T2_SR",
    "LANDSAT/LT04/C02/T1_L2", "LANDSAT/LT04/C02/T2_L2",
    "MODIS/006/MOD09GA", "MODIS/006/MYD09GA", "MODIS/006/MOD09Q1", "MODIS/006/MYD09Q1",
    "MODIS/006/MOD09A1", "MODIS/006/MYD09A1",
    "MODIS/061/MOD09GA", "MODIS/061/MYD09GA", "MODIS/061/MOD09Q1", "MODIS/061/MYD09Q1",
    "MODIS/061/MOD09A1", "MODIS/061/MYD09A1",
})


# --- Escala nativa, rango de fechas y propiedad de nubes (tablas paralelas por familia) ---
# fecha_fin None = activa hoy. Las colecciones deprecadas (Landsat C1, MODIS 006) dejan fin
# None: un fin None nunca bloquea al usuario, uno inventado sí.   # verificar en catálogo GEE
_ESCALA_FRAGMENTOS = (          # (fragmento del cid, escala m)
    ("COPERNICUS/S2", 10), ("LANDSAT/", 30),
    ("MOD09GQ", 250), ("MYD09GQ", 250), ("MOD09Q1", 250), ("MYD09Q1", 250),
    ("MOD09GA", 500), ("MYD09GA", 500), ("MOD09A1", 500), ("MYD09A1", 500),
    ("MCD43A4", 500),
)
_PROP_NUBES = {"COPERNICUS/S2": "CLOUDY_PIXEL_PERCENTAGE", "LANDSAT/": "CLOUD_COVER"}

_INICIO_EXACTO = {              # cid exacto -> inicio ISO
    "COPERNICUS/S2": "2015-06-23", "COPERNICUS/S2_HARMONIZED": "2015-06-23",
    "COPERNICUS/S2_SR": "2017-03-28", "COPERNICUS/S2_SR_HARMONIZED": "2017-03-28",
}
_INICIO_LANDSAT = {"LC09": "2021-10-31", "LC08": "2013-03-18", "LE07": "1999-01-01",
                   "LT05": "1984-03-16", "LT04": "1982-08-22"}
_FIN_LANDSAT = {"LT05": "2012-05-05", "LT04": "1993-12-14"}   # verificar en catálogo GEE
_INICIO_MODIS = {"MOD09GQ": "2000-02-24", "MYD09GQ": "2002-07-04",
                 "MOD09Q1": "2000-02-18", "MYD09Q1": "2002-07-04",
                 "MOD09GA": "2000-02-24", "MYD09GA": "2002-07-04",
                 "MOD09A1": "2000-02-18", "MYD09A1": "2002-07-04",
                 "MCD43A4": "2000-02-16"}


def _fechas(cid: str) -> tuple[str | None, str | None]:
    if cid in _INICIO_EXACTO:
        return _INICIO_EXACTO[cid], None
    if cid.startswith("LANDSAT/"):
        sat = cid.split("/")[1]
        return _INICIO_LANDSAT.get(sat), _FIN_LANDSAT.get(sat)
    if cid.startswith("MODIS/"):
        return _INICIO_MODIS.get(cid.split("/")[2]), None
    return None, None


def _perfil(cid: str, nombre: str, bandas: dict[str, str]) -> PerfilSensor:
    ini, fin = _fechas(cid)
    escala = next((v for k, v in _ESCALA_FRAGMENTOS if k in cid), None)
    prop = next((v for k, v in _PROP_NUBES.items() if cid.startswith(k)), None)
    return PerfilSensor(cid, nombre, bandas, soporta_mascara=cid in _CON_MASCARA,
                        escala_nativa_m=escala, fecha_inicio=ini, fecha_fin=fin,
                        prop_nubes=prop)


PERFILES: dict[str, PerfilSensor] = {}


def _agregar(cid: str, nombre: str, bandas: dict[str, str]) -> None:
    PERFILES[cid] = _perfil(cid, nombre, bandas)


# --- Sentinel-2 (x4) ---
_agregar("COPERNICUS/S2", "Sentinel-2 · TOA (sin corrección atmosférica)", _S2)
_agregar("COPERNICUS/S2_HARMONIZED", "Sentinel-2 · TOA harmonizado (sin corrección atmosférica)", _S2)
_agregar("COPERNICUS/S2_SR", "Sentinel-2 · reflectancia de superficie (sin harmonizar)", _S2)
_agregar("COPERNICUS/S2_SR_HARMONIZED", "Sentinel-2 · reflectancia de superficie", _S2)

# --- Landsat 8/9 — C1 SR (T1/T2) + C2 L2 (T1/T2) ---
_agregar("LANDSAT/LC08/C01/T1_SR", "Landsat 8 C1 SR (T1)", _L8)
_agregar("LANDSAT/LC08/C01/T2_SR", "Landsat 8 C1 SR (Tier 2, menor calidad geométrica)", _L8)
_agregar("LANDSAT/LC08/C02/T1_L2", "Landsat 8 C2 L2 (T1)", _L8C2)
_agregar("LANDSAT/LC08/C02/T2_L2", "Landsat 8 C2 L2 (Tier 2, menor calidad geométrica)", _L8C2)
_agregar("LANDSAT/LC09/C02/T1_L2", "Landsat 9 C2 L2 (T1)", _L8C2)
_agregar("LANDSAT/LC09/C02/T2_L2", "Landsat 9 C2 L2 (Tier 2, menor calidad geométrica)", _L8C2)

# --- Landsat 7 — C1 SR + C2 L2 ---
_agregar("LANDSAT/LE07/C01/T1_SR", "Landsat 7 C1 SR (T1)", _L7)
_agregar("LANDSAT/LE07/C01/T2_SR", "Landsat 7 C1 SR (Tier 2, menor calidad geométrica)", _L7)
_agregar("LANDSAT/LE07/C02/T1_L2", "Landsat 7 C2 L2 (T1)", _L7C2)
_agregar("LANDSAT/LE07/C02/T2_L2", "Landsat 7 C2 L2 (Tier 2, menor calidad geométrica)", _L7C2)

# --- Landsat 5 — C1 SR + C2 L2 ---
_agregar("LANDSAT/LT05/C01/T1_SR", "Landsat 5 C1 SR (T1)", _L45)
_agregar("LANDSAT/LT05/C01/T2_SR", "Landsat 5 C1 SR (Tier 2, menor calidad geométrica)", _L45)
_agregar("LANDSAT/LT05/C02/T1_L2", "Landsat 5 C2 L2 (T1)", _L45C2)
_agregar("LANDSAT/LT05/C02/T2_L2", "Landsat 5 C2 L2 (Tier 2, menor calidad geométrica)", _L45C2)

# --- Landsat 4 — C1 SR + C2 L2 ---
_agregar("LANDSAT/LT04/C01/T1_SR", "Landsat 4 C1 SR (T1)", _L45)
_agregar("LANDSAT/LT04/C01/T2_SR", "Landsat 4 C1 SR (Tier 2, menor calidad geométrica)", _L45)
_agregar("LANDSAT/LT04/C02/T1_L2", "Landsat 4 C2 L2 (T1)", _L45C2)
_agregar("LANDSAT/LT04/C02/T2_L2", "Landsat 4 C2 L2 (Tier 2, menor calidad geométrica)", _L45C2)

# --- MODIS GQ/GA/MCD43A4 — /006/ y /061/ ---
for _coleccion in ("006", "061"):
    _agregar(f"MODIS/{_coleccion}/MOD09GQ", f"MODIS Terra 250m ({_coleccion})", _MOD09GQ)
    _agregar(f"MODIS/{_coleccion}/MYD09GQ", f"MODIS Aqua 250m ({_coleccion})", _MOD09GQ)
    _agregar(f"MODIS/{_coleccion}/MOD09Q1", f"MODIS Terra 250m 8-day ({_coleccion})", _MOD09GQ)
    _agregar(f"MODIS/{_coleccion}/MYD09Q1", f"MODIS Aqua 250m 8-day ({_coleccion})", _MOD09GQ)
    _agregar(f"MODIS/{_coleccion}/MOD09GA", f"MODIS Terra 500m ({_coleccion})", _MOD09GA)
    _agregar(f"MODIS/{_coleccion}/MYD09GA", f"MODIS Aqua 500m ({_coleccion})", _MOD09GA)
    _agregar(f"MODIS/{_coleccion}/MOD09A1", f"MODIS Terra 500m 8-day ({_coleccion})", _MOD09GA)
    _agregar(f"MODIS/{_coleccion}/MYD09A1", f"MODIS Aqua 500m 8-day ({_coleccion})", _MOD09GA)
    _agregar(f"MODIS/{_coleccion}/MCD43A4", f"MODIS Terra+Aqua BRDF/Albedo ({_coleccion})", _MCD43A4)


def sensores_compatibles(bandas_requeridas: frozenset[str]) -> list[str]:
    """Collection IDs cuyo perfil provee TODAS las bandas requeridas ([HALLAZGO-2.1/2.2])."""
    return [cid for cid, p in PERFILES.items()
            if bandas_requeridas <= p.simbolos_disponibles]


def sensores_con_mascara() -> frozenset[str]:
    """Subconjunto que soporta maskClouds (tabla propia, independiente de índices — [HALLAZGO-2.4])."""
    return frozenset(cid for cid, p in PERFILES.items() if p.soporta_mascara)


# --- Presentación para la UI (orden, deprecadas, tooltips) ---
def _clave_orden(cid: str) -> tuple:
    """Sentinel-2 SR harmonizado primero, luego Landsat 9/8 C2, 7/5/4, MODIS; T2 al final de
    cada satélite. Orden = asignación del proyecto (plan F3 decisión 2)."""
    if cid.startswith("COPERNICUS/"):
        return (0, ("S2_SR_HARMONIZED", "S2_SR", "S2_HARMONIZED", "S2").index(cid.split("/")[1]), 0, "")
    if cid.startswith("LANDSAT/"):
        _, sat, col, tier = cid.split("/")
        orden_sat = ("LC09", "LC08", "LE07", "LT05", "LT04").index(sat)
        return (1, orden_sat, 1 if "T2" in tier else 0, col)
    return (2, 0, 0, cid)


def ordenar_para_ui(perfiles: list[PerfilSensor]) -> list[PerfilSensor]:
    return sorted(perfiles, key=lambda p: _clave_orden(p.collection_id))


def ofrecibles(perfiles: list[PerfilSensor]) -> list[PerfilSensor]:
    """Sin colecciones deprecadas y en el orden de presentación."""
    return ordenar_para_ui([p for p in perfiles if not p.deprecada])


def elegir_default(perfiles: list[PerfilSensor]) -> PerfilSensor | None:
    """Default al elegir un índice: S2 SR harmonizado; si no, Landsat 9 C2 L2; luego Landsat 8 C2 L2;
    si no, el primero ofrecible."""
    por_id = {p.collection_id: p for p in perfiles}
    for cid in ("COPERNICUS/S2_SR_HARMONIZED", "LANDSAT/LC09/C02/T1_L2", "LANDSAT/LC08/C02/T1_L2"):
        if cid in por_id:
            return por_id[cid]
    oferta = ofrecibles(perfiles)
    return oferta[0] if oferta else None


def tooltip_sensor(p: PerfilSensor) -> str:
    """Resolución, desde cuándo hay datos, máscara de nubes y TOA/SR en una línea."""
    partes = []
    if p.escala_nativa_m:
        partes.append(f"Resolución {p.escala_nativa_m} m")
    if p.fecha_inicio:
        partes.append(f"datos desde {p.fecha_inicio[:4]}" + (f" hasta {p.fecha_fin[:4]}" if p.fecha_fin else ""))
    partes.append("admite máscara de nubes" if p.soporta_mascara else "sin máscara de nubes automática")
    cid = p.collection_id
    if cid in ("COPERNICUS/S2", "COPERNICUS/S2_HARMONIZED"):
        nota = "TOA = reflectancia en el techo de la atmósfera, sin corrección atmosférica."
    elif cid.startswith("COPERNICUS/") or "_L2" in cid or "/MOD09" in cid or "/MYD09" in cid or "/MCD43" in cid:
        nota = "SR = reflectancia de superficie, ya corregida por la atmósfera."
    else:
        nota = ""
    if "T2" in cid.split("/")[-1]:
        nota = (nota + " Tier 2: menor calidad geométrica.").strip()
    return "; ".join(partes).capitalize() + "." + (f" {nota}" if nota else "")


# --- Fechas: qué sensores sirven y cómo se explican ---
def _es_tier2(p: PerfilSensor) -> bool:
    return "T2" in p.collection_id.split("/")[-1]


def nombre_corto(p: PerfilSensor) -> str:
    """Nombre para frases: sin 'C2 L2 (T1)' ni aclaraciones entre paréntesis ('Landsat 8')."""
    cid = p.collection_id
    if cid.startswith("LANDSAT/"):
        return " ".join(p.display_name.split()[:2])
    if cid.startswith("COPERNICUS/"):
        return "Sentinel-2 " + ("TOA" if cid in ("COPERNICUS/S2", "COPERNICUS/S2_HARMONIZED") else "SR")
    return p.display_name


def cubre_periodo(p: PerfilSensor, ini: str, fin: str, hoy: str | None = None) -> bool:
    """True si [ini, fin] (ISO) cae dentro de lo que tiene el sensor. Sin fecha_fin = hasta hoy."""
    if p.fecha_inicio and (ini < p.fecha_inicio or fin < p.fecha_inicio):
        return False
    if p.fecha_fin and (ini > p.fecha_fin or fin > p.fecha_fin):
        return False
    if hoy is not None and not p.fecha_fin and fin > hoy:
        return False
    return True


def sensores_que_cubren(perfiles: list[PerfilSensor], periodos: list[tuple[str, str]]) -> list[PerfilSensor]:
    """Perfiles ofrecibles (sin deprecadas ni Tier 2) que cubren TODOS los períodos (ISO), en el
    orden de `ordenar_para_ui`, con los TOA (sin corrección atmosférica) al final: para índices
    conviene sugerir primero un SR."""
    cubren = [p for p in ofrecibles(perfiles) if not _es_tier2(p)
              and all(cubre_periodo(p, a, b) for a, b in periodos)]
    return sorted(cubren, key=lambda p: p.collection_id in ("COPERNICUS/S2", "COPERNICUS/S2_HARMONIZED"))


def _fecha_legible(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"


def descripcion_sensor(p: PerfilSensor) -> str:
    """Texto visible bajo el combo de sensor: resolución, desde cuándo hay datos y qué es SR/TOA."""
    cid = p.collection_id
    partes = []
    if p.escala_nativa_m:
        partes.append(f"resolución {p.escala_nativa_m} m")
    if p.fecha_inicio:
        partes.append(f"datos desde {_fecha_legible(p.fecha_inicio)}"
                      + (f" hasta {_fecha_legible(p.fecha_fin)}" if p.fecha_fin else ""))
    texto = (" · ".join(partes)).capitalize() + "." if partes else ""
    if cid in ("COPERNICUS/S2", "COPERNICUS/S2_HARMONIZED"):
        nota = ("TOA = sin corrección atmosférica: los valores incluyen la atmósfera; los índices "
                "dan algo distinto que con SR.")
    elif cid.startswith("COPERNICUS/") or "_L2" in cid or "_SR" in cid or "/MOD09" in cid \
            or "/MYD09" in cid or "/MCD43" in cid:
        nota = ("SR = reflectancia de superficie: la imagen ya viene corregida por el efecto de la "
                "atmósfera (bruma, vapor de agua). Es lo que conviene para calcular índices.")
    else:
        nota = ""
    if "HARMONIZED" in cid:
        nota += (" Harmonizado: corrige un salto en los valores que ESA introdujo en enero de 2022, "
                 "para que fechas de antes y después sean comparables.")
    if _es_tier2(p):
        nota += " Tier 2: menor calidad geométrica."
    if "/LE07/" in cid:
        nota += " " + NOTA_SLC
    return (texto + " " + nota.strip()).strip()


def descripcion_mascara(cid: str) -> str:
    """Qué saca (y qué no) la máscara de nubes de una colección. Cada afirmación sale de la
    máscara que emite el compilador (`compilador/mascara_extra.py`, `dialecto_js.MASCARA_JS`)."""
    if cid in ("COPERNICUS/S2_SR", "COPERNICUS/S2_SR_HARMONIZED"):
        return ("Saca las nubes (probabilidad de nube de 60 % o más), sus sombras y la nieve o el "
                "hielo (SCL = 11). No saca bruma ni aerosoles.")
    if cid.startswith("LANDSAT/") and "/C02/" in cid:
        return ("Saca las nubes, los bordes de nube (nube dilatada), las sombras y la nieve, y los "
                "cirros en Landsat 8 y 9 (QA_PIXEL, bits 1 a 5). No saca bruma ni aerosoles.")
    if cid.startswith("LANDSAT/"):
        return "Saca las nubes y las sombras (pixel_qa). No saca nieve, bruma ni aerosoles."
    if cid.startswith("MODIS/"):
        return ("Saca las nubes (también las mixtas), las sombras y los cirros de nivel medio o alto "
                "(estado de calidad del producto). No saca nieve.")
    return ""
