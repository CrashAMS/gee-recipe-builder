"""Helpers comunes a ambos dialectos."""
import json
from app.dominio.catalogo import propiedad_nubes
from app.dominio.tabla_poligonos import SALIDAS_REDUCER, columnas_estadistica
from app.dominio.errores import FiltroNubesNoDisponible
from app.dominio.receta import Composicion, Receta


def prop_nubes_filtro(r: Receta) -> str | None:
    """Propiedad GEE de % nubes si la receta pide filtrar; None si no hay filtro.
    Sensor sin propiedad (MODIS) con umbral seteado -> FiltroNubesNoDisponible."""
    if r.max_nubes_pct is None:
        return None
    prop = propiedad_nubes(r.sensor)
    if prop is None:
        raise FiltroNubesNoDisponible(
            f"El sensor {r.sensor} no tiene propiedad de % de nubes: no se puede filtrar por escena.")
    return prop


def redondear(valor, decimales: int = 6):
    """Copia del GeoJSON con las coordenadas a 6 decimales (~0,1 m): sin ruido de punto flotante
    tipo -58.06500000000006 en el script. No toca la geometría de la receta."""
    if isinstance(valor, float):
        return round(valor, decimales)
    if isinstance(valor, dict):
        return {k: redondear(v, decimales) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [redondear(v, decimales) for v in valor]
    return valor


def geojson_py(geom: dict) -> str:
    return repr(redondear(geom))    # dict literal válido en Python


def js_str(s: str) -> str:
    """Literal JS entre comillas simples con escapes (strings libres en scripts JS)."""
    esc = (s.replace("\\", "\\\\").replace("'", "\\'")
           .replace("\n", "\\n").replace("\r", "\\r"))
    return f"'{esc}'"


def geojson_js(geom: dict) -> str:
    return json.dumps(redondear(geom))  # JSON ⊂ JS: objeto literal válido


def reductor(comp: Composicion) -> str:
    """Método de composición. El mosaico ordena por fecha antes: `mosaic()` deja arriba la
    ÚLTIMA imagen del orden de la colección (en Landsat, por path/row), no la más reciente."""
    return {Composicion.MEDIANA: "median()", Composicion.MEDIA: "mean()",
            Composicion.MAXIMO: "max()", Composicion.MINIMO: "min()",
            Composicion.MOSAICO: "sort('system:time_start').mosaic()"}[comp]


def reducer_tabla_js(indice: str, sangria: str = "    ") -> list[str]:
    """Reducer combinado de la tabla (mean+min+max+stdDev+count sobre la misma entrada) con
    sus salidas renombradas a `<indice>_mean/_min/_max/_std/_n`. Líneas JS, la 1ª sin sangría."""
    lineas = ["ee.Reducer.mean()"]
    for nombre in SALIDAS_REDUCER[1:]:
        lineas.append(f"{sangria}.combine({{reducer2: ee.Reducer.{nombre}(), sharedInputs: true}})")
    salidas = ", ".join(js_str(c) for c in columnas_estadistica(indice))
    lineas.append(f"{sangria}.setOutputs([{salidas}])")
    return lineas


def reducer_tabla_py(indice: str, sangria: str = "         ") -> list[str]:
    """Idem `reducer_tabla_js` en Python (earthengine-api)."""
    lineas = ["ee.Reducer.mean()"]
    for nombre in SALIDAS_REDUCER[1:]:
        lineas.append(f"{sangria}.combine(ee.Reducer.{nombre}(), sharedInputs=True)")
    lineas.append(f"{sangria}.setOutputs({columnas_estadistica(indice)!r})")
    return lineas


def orientacion_js(escala: int) -> list[str]:
    """Orientación en la tabla por polígono (JS): media circular (atan2 de las medias de sen y cos, en
    grados 0-360), R (longitud media del vector, 0-1) y n. Mismo cálculo que el ejecutor y Python."""
    return [
        "var rad = img.select('orientacion').multiply(Math.PI / 180);",
        "var vec = ee.Image.cat([rad.sin().rename('orientacion_sen'), rad.cos().rename('orientacion_cos')]);",
        f"tabla = vec.reduceRegions({{collection: tabla, reducer: ee.Reducer.mean(), scale: {escala}}});",
        "tabla = img.select('orientacion').reduceRegions({",
        "  collection: tabla,",
        "  reducer: ee.Reducer.count().setOutputs(['orientacion_n']),",
        f"  scale: {escala}",
        "});",
        "tabla = tabla.map(function(f){",
        "  var n = ee.Number(f.get('orientacion_n'));",
        "  var s = ee.Number(ee.Algorithms.If(n.gt(0), f.get('orientacion_sen'), 0));",
        "  var c = ee.Number(ee.Algorithms.If(n.gt(0), f.get('orientacion_cos'), 0));",
        "  var media = s.atan2(c).multiply(180 / Math.PI).add(360).mod(360);",
        "  return f.set({orientacion_mean: ee.Algorithms.If(n.gt(0), media, null),",
        "                orientacion_R: ee.Algorithms.If(n.gt(0), s.hypot(c), null)});",
        "});",
    ]


def orientacion_py(escala: int) -> list[str]:
    """Idem `orientacion_js` en Python (earthengine-api)."""
    return [
        "rad = img.select('orientacion').multiply(0.017453292519943295)  # grados a radianes",
        "vec = ee.Image.cat([rad.sin().rename('orientacion_sen'), rad.cos().rename('orientacion_cos')])",
        f"tabla = vec.reduceRegions(collection=tabla, reducer=ee.Reducer.mean(), scale={escala})",
        "tabla = img.select('orientacion').reduceRegions(",
        "    collection=tabla,",
        "    reducer=ee.Reducer.count().setOutputs(['orientacion_n']),",
        f"    scale={escala})",
        "",
        "",
        "def media_circular(f):",
        "    n = ee.Number(f.get('orientacion_n'))",
        "    s = ee.Number(ee.Algorithms.If(n.gt(0), f.get('orientacion_sen'), 0))",
        "    c = ee.Number(ee.Algorithms.If(n.gt(0), f.get('orientacion_cos'), 0))",
        "    media = s.atan2(c).multiply(57.29577951308232).add(360).mod(360)  # radianes a grados, 0-360",
        "    return f.set({'orientacion_mean': ee.Algorithms.If(n.gt(0), media, None),",
        "                  'orientacion_R': ee.Algorithms.If(n.gt(0), s.hypot(c), None)})",
        "",
        "",
        "tabla = tabla.map(media_circular)",
    ]
