"""Preview del índice: UNA imagen PNG del AOI (computePixels) → PreviewResultado, con auto-ajuste
de la paleta al rango real.

Antes se pedían mosaicos (getMapId): cada paneo/zoom recalculaba mosaicos en Earth Engine. Ahora
se pide una sola imagen del bbox del AOI por actualización y el mapa la dibuja como `imageOverlay`:
zoom y paneo son locales. La llamada va dentro de `uso.medir()` (el costo se cuenta).

El pedido corre en un worker de fondo (`WorkerPreview` en `app.ui.workers`, sobre
QThreadPool — el mismo patrón que la descarga de F2, robusto y ya probado). Todo el
pipeline GEE (auth + construir imagen + stretch + computePixels) corre en ese único hilo:
partirlo entre dos hilos cuelga las llamadas a EE (visto en vivo con getMapId).

Este módulo expone solo las funciones puras de armado del preview; el worker Qt vive
en `app.ui.workers` para no arrastrar dependencia de UI acá."""
from __future__ import annotations

import math
from dataclasses import dataclass

# Paleta default (decisión #13). El min/max se AUTO-AJUSTA al rango real del índice por
# defecto (ver `estirar_vis_al_rango`): una rampa fija 0→1 deja casi todos los índices
# reales (que viven en sub-rangos angostos: NDVI de invierno 0.16–0.34, AFRI1600
# 0.13–0.50, …) como un lavado pálido invisible. El criterio del workflow exige ver
# *cualquier* índice del catálogo.
VIS_PARAMS_DEFAULT = {"min": 0, "max": 1, "palette": ["white", "green"]}

# Escala (m) del reduceRegion que estima el rango para el stretch. Grosera a propósito:
# el preview solo necesita un min/max aproximado, no precisión — así es rápido.
_ESCALA_STRETCH_M = 100

# Lado mayor (px) de la imagen del preview; el menor sale de la proporción del AOI. Tope: además
# nunca se pide más resolución que la escala de la receta (más pixeles que eso es cómputo tirado).
LADO_MAYOR_PX = 1500
_LADO_MINIMO_PX = 64
_RADIO_TIERRA_M = 6378137.0   # esfera de Web Mercator (EPSG:3857), la del mapa Leaflet

# Paletas predefinidas (solo UI: no entran en Receta ni en los scripts). Hex sin '#' (formato GEE).
PALETAS: dict[str, list[str]] = {
    "vegetación": ["FFFFFF", "CE7E45", "FCD163", "66A000", "207401", "056201", "011301"],
    "agua": ["FFFFFF", "C6DBEF", "6BAED6", "2171B5", "08306B"],
    # NBR y afines: alto = vegetación sana (verde), bajo = quemado (marrón / negro-rojizo).
    "quemado": ["3B0F0A", "8C2D04", "D98C3F", "F6E7A0", "A6D96A", "41AB5D", "006D2C"],
    # Mismo "quemado" a la inversa, para índices donde alto = quemado (BAI, MIRBI...).
    "quemado (invertida)": ["006D2C", "41AB5D", "A6D96A", "F6E7A0", "D98C3F", "8C2D04", "3B0F0A"],
    "suelo": ["FFF7EC", "FDD49E", "FC8D59", "B30000", "7F2704"],
    "nieve": ["000000", "3182BD", "9ECAE1", "DEEBF7", "FFFFFF"],
    "genérica": ["440154", "3B528B", "21908C", "5DC863", "FDE725"],
    # ColorBrewer RdYlGn (7 clases, divergente): rojo = bajo, verde = alto.
    "RdYlGn": ["D73027", "FC8D59", "FEE08B", "FFFFBF", "D9EF8B", "91CF60", "1A9850"],
    # Hipsométrica (elevación): verde (bajo) → amarillo → marrón → blanco (alto).
    "terreno": ["2E7D32", "8BC34A", "F2E08A", "C8A15A", "8D6E4B", "6D4C41", "FFFFFF"],
    "grises": ["000000", "FFFFFF"],   # sombreado del relieve
    # Diferencias de la comparación antes/después: divergentes, blanco en 0 (rango simétrico).
    "diferencia": ["B2182B", "F7F7F7", "1A9850"],             # baja (rojo) / sin cambio / sube (verde)
    "diferencia (quemado)": ["1A9850", "F7F7F7", "8C2D04"],   # dX > 0 = más quemado (marrón rojizo)
}
_ETIQUETA_PALETA = {"RdYlGn": "Rojo-amarillo-verde", "diferencia": "Diferencia (rojo-verde)",
                    "diferencia (quemado)": "Diferencia (quemado)"}
PALETA_GENERICA = "genérica"
_PALETA_POR_DOMINIO = {
    "vegetation": "vegetación", "water": "agua", "burn": "quemado",
    "soil": "suelo", "snow": "nieve",
}
# Paleta default por derivado de elevación. No hay paleta circular en el selector:
# la orientación usa la genérica.
_PALETA_POR_DERIVADO = {
    "elevacion": "terreno", "pendiente": "suelo",
    "orientacion": PALETA_GENERICA, "sombreado": "grises",
}


@dataclass(frozen=True)
class PreviewResultado:
    """Lo que el worker entrega a la UI: la imagen PNG + sus límites + el vis realmente usado +
    si el rango es el estimado por percentiles (False = fallback/override, no es un rango medido)."""
    png: bytes
    bounds: tuple[float, float, float, float]   # (oeste, sur, este, norte), grados
    vis: dict
    estirado: bool
    nota: str = ""      # nota de leyenda propia (p. ej. dX con rango fijo del dominio); "" = la decide la UI
    eecu_s: float | None = None   # cómputo EE de la actualización (None = no se pudo medir)


def etiqueta_paleta(nombre: str) -> str:
    """Texto del selector de paletas (la clave de `PALETAS` sigue siendo el dato)."""
    return _ETIQUETA_PALETA.get(nombre, nombre.capitalize())


def paleta_por_dominio(dominio: str | None) -> str:
    """Nombre de la paleta default para un `application_domain`; genérica si no hay una."""
    return _PALETA_POR_DOMINIO.get(dominio or "", PALETA_GENERICA)


def paleta_por_indice(short_name: str, dominio: str | None) -> str:
    """Paleta default de un índice: la de su dominio, invertida si alto = quemado."""
    from app.dominio.catalogo.indices import POLARIDAD_INVERTIDA
    if dominio == "burn" and short_name in POLARIDAD_INVERTIDA:
        return "quemado (invertida)"
    return paleta_por_dominio(dominio)


def paleta_por_derivado(derivado: str | None) -> str:
    """Nombre de la paleta default para un derivado de elevación; genérica si no hay una."""
    return _PALETA_POR_DERIVADO.get(derivado or "", PALETA_GENERICA)


def es_banda_diferencia(banda: str | None) -> bool:
    """True si `banda` es la diferencia `dX` de una comparación (no `X_antes` / `X_despues`)."""
    return bool(banda) and banda.startswith("d") and not banda.endswith(("_antes", "_despues"))


def indice_de_banda_comparacion(banda: str) -> str:
    """Índice del que sale una banda de comparación: 'NBR_antes' / 'NBR_despues' / 'dNBR' -> 'NBR'."""
    for suf in ("_antes", "_despues"):
        if banda.endswith(suf):
            return banda[: -len(suf)]
    return banda[1:] if es_banda_diferencia(banda) else banda


def paleta_diferencia(dominio: str | None) -> str:
    """Paleta divergente de `dX`: en quemado positivo = más quemado (marrón); en el resto, positivo = aumento (verde)."""
    return "diferencia (quemado)" if dominio == "burn" else "diferencia"


def rotulo_banda_comparacion(banda: str) -> str:
    """Texto de la lista "Ver en el mapa" para una banda de comparación."""
    from app.dominio.catalogo.indices import resta_antes_menos_despues
    if banda.endswith("_antes"):
        return f"{banda[:-6]} antes"
    if banda.endswith("_despues"):
        return f"{banda[:-8]} después"
    sn = banda[1:]
    return f"{banda} (antes − después)" if resta_antes_menos_despues(sn) else f"{banda} (después − antes)"


def vis_para_leyenda(vis: dict) -> dict:
    """Copia del vis con los colores listos para CSS: hex (3/6/8 dígitos) con prefijo '#',
    nombres CSS ('white') intactos. La normalización vive acá para que el JS quede tonto."""
    salida = dict(vis)
    salida["palette"] = [_color_css(c) for c in vis.get("palette", [])]
    return salida


def _color_css(c: str) -> str:
    c = str(c).strip()
    if c.startswith("#"):
        return c
    if len(c) in (3, 6, 8) and all(ch in "0123456789abcdefABCDEF" for ch in c):
        return "#" + c
    return c


def estirar_vis_al_rango(imagen, vis: dict) -> tuple[dict, bool]:
    """Devuelve (copia de `vis` con min/max en los percentiles 2-98 del índice sobre el AOI,
    estirado). `estirado` es False si el cálculo falla o es degenerado (p2 >= p98): en ese caso
    el vis sale sin tocar (fallback best-effort: el stretch nunca debe romper el preview) y la
    UI no debe presentarlo como rango real."""
    import ee

    vis = dict(vis)
    try:
        stats = imagen.reduceRegion(
            reducer=ee.Reducer.percentile([2, 98]),
            geometry=imagen.geometry(),
            scale=_ESCALA_STRETCH_M,
            maxPixels=int(1e9),
            bestEffort=True,
        ).getInfo() or {}
        lo = [v for k, v in stats.items() if k.endswith("_p2") and v is not None]
        hi = [v for k, v in stats.items() if k.endswith("_p98") and v is not None]
        if lo and hi and hi[0] > lo[0]:
            vis["min"], vis["max"] = lo[0], hi[0]
            return vis, True
    except Exception:  # noqa: BLE001 — best-effort; nunca romper el preview por el stretch
        pass
    return vis, False


def simetrizar_vis(vis: dict) -> dict:
    """Copia de `vis` con rango simétrico alrededor de 0: ±max(|min|, |max|) (mapas de diferencia)."""
    m = max(abs(float(vis["min"])), abs(float(vis["max"])))
    return {**vis, "min": -m, "max": m}


def _puntos(coords):
    """Itera los pares [lon, lat] de un `coordinates` de GeoJSON de cualquier profundidad."""
    if coords and isinstance(coords[0], (int, float)):
        yield coords[0], coords[1]
    else:
        for c in coords:
            yield from _puntos(c)


def bbox_de_geometria(geometria: dict) -> tuple[float, float, float, float]:
    """(oeste, sur, este, norte) de un GeoJSON dict (Polygon, MultiPolygon…)."""
    pts = list(_puntos(geometria["coordinates"]))
    if not pts:
        raise ValueError("La zona no tiene coordenadas.")
    lons, lats = [p[0] for p in pts], [p[1] for p in pts]
    return min(lons), min(lats), max(lons), max(lats)


def _mercator(lon: float, lat: float) -> tuple[float, float]:
    lat = max(-85.0, min(85.0, lat))
    return (_RADIO_TIERRA_M * math.radians(lon),
            _RADIO_TIERRA_M * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))


def grilla_preview(bounds: tuple[float, float, float, float], escala: float | None = None,
                   lado_mayor: int = LADO_MAYOR_PX) -> dict:
    """Grilla (EPSG:3857, la proyección de Leaflet: la imagen cae exacta bajo el `imageOverlay`)
    para `ee.data.computePixels`. Lado mayor = `lado_mayor` px, el menor respeta la proporción;
    con `escala` (m) no se pide más resolución que esa (ver LADO_MAYOR_PX)."""
    oeste, sur, este, norte = bounds
    x0, y0 = _mercator(oeste, sur)
    x1, y1 = _mercator(este, norte)
    ancho_m, alto_m = max(x1 - x0, 1e-9), max(y1 - y0, 1e-9)
    lado = lado_mayor
    if escala and escala > 0:
        suelo_m = max(ancho_m, alto_m) * math.cos(math.radians((sur + norte) / 2))   # mercator infla con la latitud
        lado = min(lado, max(_LADO_MINIMO_PX, math.ceil(suelo_m / escala)))
    if ancho_m >= alto_m:
        w, h = lado, max(1, round(lado * alto_m / ancho_m))
    else:
        w, h = max(1, round(lado * ancho_m / alto_m)), lado
    return {"dimensions": {"width": w, "height": h},
            "affineTransform": {"scaleX": ancho_m / w, "shearX": 0, "translateX": x0,
                                "shearY": 0, "scaleY": -alto_m / h, "translateY": y1},
            "crsCode": "EPSG:3857"}


def imagen_png_para(imagen, geometria: dict, vis_params: dict | None = None, auto_stretch: bool = True,
                    simetrico: bool = False, escala: float | None = None) -> PreviewResultado:
    """Dada una ee.Image ya compuesta y el GeoJSON del AOI, devuelve `PreviewResultado` con UNA imagen
    PNG del bbox del AOI (`visualize` + `computePixels`). Con `auto_stretch` estira min/max por
    percentiles; sin él (override manual) usa `vis_params` tal cual y `estirado` queda False.
    Debe llamarse dentro del worker (hace I/O de red)."""
    import ee

    imagen = ee.Image(imagen)
    vis = dict(vis_params or VIS_PARAMS_DEFAULT)
    estirado = False
    if auto_stretch:
        vis, estirado = estirar_vis_al_rango(imagen, vis)
        if simetrico and estirado:
            vis = simetrizar_vis(vis)      # máx(|p2|, |p98|): el blanco queda en 0
    bounds = bbox_de_geometria(geometria)
    visual = imagen.visualize(**vis).clip(ee.Geometry(geometria))   # fuera de la zona: transparente
    png = ee.data.computePixels({"expression": visual, "fileFormat": "PNG",
                                 "grid": grilla_preview(bounds, escala)})
    return PreviewResultado(png=bytes(png), bounds=bounds, vis=vis, estirado=estirado)
