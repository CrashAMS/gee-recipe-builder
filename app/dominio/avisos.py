"""Avisos informativos del formulario para no sacar conclusiones equivocadas. Sin Qt ni GEE.

No bloquean nada: devuelven texto (o "") para que la UI lo muestre solo cuando aplica. Las
fuentes de cada regla están en `ai-control-center/estudios/revision-dominio-*.md`."""
from __future__ import annotations

from datetime import date

# ASIGNACIÓN DEL PROYECTO: umbral (días del año, circular) desde el que "antes" y "después" se
# consideran de épocas distintas. Sale de la revisión de dominio (tanda B1), no de una norma.
UMBRAL_EPOCAS_DIAS = 45

AVISO_EPOCAS = (
    "Antes y después caen en épocas distintas del año: parte de la diferencia puede ser "
    "estacional (fenología, sol más bajo). Para incendios, comparar inmediatamente después sirve; "
    "para desmontes o cambios entre años, usá la misma época en los dos.")

SLC_FECHA = "2003-05-31"      # falla del Scan Line Corrector de Landsat 7 (31/05/2003)
NOTA_SLC = ("Desde junio de 2003 las imágenes tienen franjas sin dato (falla SLC): usá mediana "
            "de varias fechas.")
AVISO_SLC = ("Landsat 7 después de mayo de 2003 (falla SLC): las imágenes tienen franjas sin dato "
             "y con Mosaico pueden quedar huecos. Usá mediana de varias fechas.")

NOTA_SUPERFICIE = ("Modelo de superficie: incluye árboles y edificios; en zonas con bosque la "
                   "pendiente se exagera en los bordes.")

NOTA_COLORES_RELATIVOS = "colores relativos a tu zona; no indican severidad"

# dNBR (antes − después): clases USGS/FIREMON, Key y Benson (2006), en las unidades de la app.
NOTA_DNBR_CLASES = (
    "Clases USGS/FIREMON (Key y Benson, 2006): < −0,25 rebrote alto · −0,25 a −0,10 rebrote bajo · "
    "−0,10 a 0,10 sin quemar · 0,10 a 0,27 severidad baja · 0,27 a 0,44 moderada-baja · "
    "0,44 a 0,66 moderada-alta · > 0,66 alta.")
NOTA_DNBR_ESCALA = (
    "Las tablas publicadas suelen usar dNBR×1000; calibrado en bosques de EE. UU., validá con campo.")
NOTA_DNBR = f"Rango fijo −0,5 a 0,9. {NOTA_DNBR_CLASES} {NOTA_DNBR_ESCALA}"

# ASIGNACIÓN DEL PROYECTO (no sale de una fuente): qué es cada NDWI/NDMI, para que quien busca
# humedad de la vegetación no se quede con el índice de agua abierta. No toca el catálogo externo.
NOTAS_INDICE: dict[str, str] = {
    "NDWI": "NDWI (McFeeters): agua abierta. Para humedad de la vegetación usá NDMI.",
    "NDMI": "NDMI: humedad de la vegetación. Para agua abierta usá NDWI.",
}

# GQ diario sin máscara -> equivalente de 8 días con máscara del mismo satélite.
_EQUIVALENTE_CON_MASCARA = {"MOD09GQ": "MOD09Q1", "MYD09GQ": "MYD09Q1"}


def _centro_dia_del_anio(ini: str, fin: str) -> float:
    a, b = date.fromisoformat(ini), date.fromisoformat(fin)
    medio = a + (b - a) / 2
    return float(medio.timetuple().tm_yday)


def epocas_distintas(periodo_a: tuple[str, str], periodo_b: tuple[str, str]) -> bool:
    """True si los centros de los dos períodos (ISO `(ini, fin)`) distan más de
    `UMBRAL_EPOCAS_DIAS` en el calendario (día del año, circular). Fechas inválidas -> False."""
    try:
        ca = _centro_dia_del_anio(*periodo_a)
        cb = _centro_dia_del_anio(*periodo_b)
    except (TypeError, ValueError):
        return False
    d = abs(ca - cb)
    return min(d, 365.0 - d) > UMBRAL_EPOCAS_DIAS


def aviso_slc(collection_id: str, periodos: list[tuple[str, str]], composicion: str) -> str:
    """Landsat 7 con alguna fecha posterior al 31/05/2003 y composición Mosaico."""
    if "/LE07/" not in collection_id or composicion != "mosaic":
        return ""
    if any(f > SLC_FECHA for p in periodos for f in p):
        return AVISO_SLC
    return ""


def aviso_sin_mascara(collection_id: str) -> str:
    """MODIS diario de 250 m (GQ) sin máscara de nubes: avisa y nombra el equivalente con máscara."""
    for gq, q1 in _EQUIVALENTE_CON_MASCARA.items():
        if collection_id.endswith("/" + gq):
            return (f"Sin máscara de nubes: el resultado incluye nubes. Para índices preferí "
                    f"{q1} (8 días, con máscara).")
    return ""


def aviso_escala(escala: int, nativa: int | None, que: str = "sensor") -> str:
    """Escala más fina que la resolución nativa de la fuente."""
    if nativa is None or escala >= nativa:
        return ""
    return (f"Más fino que la resolución del {que} ({nativa} m): no agrega detalle, y en tablas "
            "el n de píxeles no son observaciones independientes.")


def aviso_escala_repuesta(nativa: int) -> str:
    return f"Escala repuesta a {nativa} m, la del sensor nuevo."


def nota_indice(short_name: str) -> str:
    return NOTAS_INDICE.get(short_name, "")


def texto_conteo_comparacion(antes: int, despues: int) -> str:
    return f"Antes: {antes} escenas · Después: {despues} escenas"
