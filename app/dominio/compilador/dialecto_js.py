"""Receta -> script JS (Code Editor + módulo users/dmlmont/spectral).

Paridad dura con el dialecto Python (decisión de producto, cierre de
gee-recipe-builder): el script JS tiene que ser numéricamente equivalente al
que emite `dialecto_python.compilar` (`col.maskClouds().scaleAndOffset()`).
Los snippets de `MASCARA_JS`/`ESCALA_JS` son transcripciones literales de
`ee_extra` (paquete pineado `2025.7.2`, mismo precedente que `sensores.py`):
- Máscara: `ee_extra.QA.clouds.maskClouds` (bits/bandas por plataforma).
- Escala: `ee_extra.STAC.core.scaleAndOffset` + `data/ee-catalog-scale.json` /
  `ee-catalog-offset.json` (factores multiply/add por banda y colección).
CONFIRMAR el texto exacto contra el estándar del Code Editor al integrar con
GEE en vivo — el contrato lo fija el golden test, no la fidelidad runtime.
"""
from app.dominio.receta import Receta, Salida
from app.dominio.catalogo.sensores import PERFILES
from app.dominio.catalogo.indices import cargar_catalogo
from app.dominio import resumen_zona as _rz
from app.dominio.catalogo.propios import comentario_expresion, descomponer
from app.dominio.compilador.base import geojson_js, prop_nubes_filtro, reductor
from app.dominio.catalogo import elevacion as _elev
from app.dominio.errores import MascaraNoDisponibleJS
from app.dominio.compilador import comentarios as _c
from app.dominio.compilador import mascara_extra as _mx

# --- Máscara de nubes por collection ID (ee_extra.QA.clouds.maskClouds, lookup). ---
# Cubre los 32 IDs con soporta_mascara=True de sensores.py. Defaults de
# eemont.ImageCollection.maskClouds() (maskShadows=True, maskCirrus=True) —
# mismos que usa dialecto_python vía `col.maskClouds()` sin overrides.
MASCARA_JS: dict[str, str] = {
    # S2 SR — método 'cloud_prob' (default de eemont/ee_extra para S2): join
    # con COPERNICUS/S2_CLOUD_PROBABILITY + sombras proyectadas + buffer.
    # Opera sobre la COLECCIÓN (necesita el join), no imagen a imagen — ver
    # _MASCARAS_NIVEL_COLECCION. Solo SR: los IDs TOA (COPERNICUS/S2[_HARMONIZED])
    # NO están en el lookup de ee_extra (maskClouds es no-op para ellos en
    # Python, y la lógica de sombras usa la banda SCL, exclusiva de SR).
    "COPERNICUS/S2_SR": "maskS2clouds",
    "COPERNICUS/S2_SR_HARMONIZED": "maskS2clouds",
    # Landsat C2 L2 — QA_PIXEL bits 1 (nube dilatada), 2 (cirro), 3 (nube), 4 (sombra), 5 (nieve):
    # ver mascara_extra (ee_extra solo mira 2, 3 y 4).
    "LANDSAT/LC08/C02/T1_L2": "maskLandsatC2",
    "LANDSAT/LC08/C02/T2_L2": "maskLandsatC2",
    "LANDSAT/LC09/C02/T1_L2": "maskLandsatC2",
    "LANDSAT/LC09/C02/T2_L2": "maskLandsatC2",
    "LANDSAT/LE07/C02/T1_L2": "maskLandsatC2",
    "LANDSAT/LE07/C02/T2_L2": "maskLandsatC2",
    "LANDSAT/LT05/C02/T1_L2": "maskLandsatC2",
    "LANDSAT/LT05/C02/T2_L2": "maskLandsatC2",
    "LANDSAT/LT04/C02/T1_L2": "maskLandsatC2",
    "LANDSAT/LT04/C02/T2_L2": "maskLandsatC2",
    # Landsat 8 C1 SR — pixel_qa bit 5 (nube), bit 3 (sombra). Función "L8" de
    # ee_extra/QA/clouds.py (distinta de L457: sin combinar con bit 7).
    "LANDSAT/LC08/C01/T1_SR": "maskLandsatC1SR_L8",
    "LANDSAT/LC08/C01/T2_SR": "maskLandsatC1SR_L8",
    # Landsat 4/5/7 C1 SR — pixel_qa: nube = bit5 AND bit7, sombra = bit3;
    # más `mask2 = img.mask().reduce(min)` (función "L457" de ee_extra).
    "LANDSAT/LE07/C01/T1_SR": "maskLandsatC1SR_L457",
    "LANDSAT/LE07/C01/T2_SR": "maskLandsatC1SR_L457",
    "LANDSAT/LT05/C01/T1_SR": "maskLandsatC1SR_L457",
    "LANDSAT/LT05/C01/T2_SR": "maskLandsatC1SR_L457",
    "LANDSAT/LT04/C01/T1_SR": "maskLandsatC1SR_L457",
    "LANDSAT/LT04/C01/T2_SR": "maskLandsatC1SR_L457",
    # MODIS GA (500m diario) y A1 (500m 8-day) — misma lógica de bits sobre
    # bandas QA distintas ("state_1km" vs "StateQA"): bit0 nube, bit2 sombra,
    # bit8 cirrus (función "MOD09GA"/"MOD09A1" de ee_extra). Se aparta de ee_extra a propósito:
    # nube (bits 0-1) y cirro (bits 8-9) son campos de 2 bits; ver mascara_extra.
    "MODIS/006/MOD09GA": "maskModisGA",
    "MODIS/006/MYD09GA": "maskModisGA",
    "MODIS/061/MOD09GA": "maskModisGA",
    "MODIS/061/MYD09GA": "maskModisGA",
    "MODIS/006/MOD09A1": "maskModisA1",
    "MODIS/006/MYD09A1": "maskModisA1",
    "MODIS/061/MOD09A1": "maskModisA1",
    "MODIS/061/MYD09A1": "maskModisA1",
    # MODIS Q1 (250m 8-day) — banda "State", mismos bits 0/2/8 (función
    # "MOD09Q1" de ee_extra; distinta de GQ, que NO soporta máscara).
    "MODIS/006/MOD09Q1": "maskModisQ1",
    "MODIS/006/MYD09Q1": "maskModisQ1",
    "MODIS/061/MOD09Q1": "maskModisQ1",
    "MODIS/061/MYD09Q1": "maskModisQ1",
}
# Funciones de máscara que operan sobre la ImageCollection entera (necesitan
# un join previo) — compilar() emite `col = fn(col);` en vez de `col.map(fn)`.
_MASCARAS_NIVEL_COLECCION = frozenset({"maskS2clouds"})

_DEFS_MASCARA: dict[str, str] = {
    # Transcripción del branch S2/'cloud_prob' de ee_extra.QA.clouds.maskClouds
    # con los defaults de eemont (prob=60, maskShadows=true, scaledImage=false
    # -> umbral dark*1e4 sobre B8 crudo, dark=0.15, cloudDist=1000 -> dDT 100,
    # buffer=250 -> focal_max 50 m, cdi=null -> sin CDI; maskCirrus se ignora
    # en este método — solo aplica a method='qa'). Se agrega: SCL = 11 (nieve/hielo) también
    # queda sin dato (ee_extra no lo hace; ver mascara_extra).
    "maskS2clouds": (
        "function maskS2clouds(col){\n"
        "  var s2Clouds = ee.ImageCollection('COPERNICUS/S2_CLOUD_PROBABILITY');\n"
        "  var fil = ee.Filter.equals({leftField: 'system:index', rightField: 'system:index'});\n"
        "  col = ee.ImageCollection(ee.Join.saveFirst('cloud_mask').apply(col, s2Clouds, fil));\n"
        "  return col.map(function(img){\n"
        "    var clouds = ee.Image(img.get('cloud_mask')).select('probability');\n"
        "    img = img.addBands(clouds.gte(60).rename('CLOUD_MASK'));\n"
        "    var notWater = img.select('SCL').neq(6);\n"
        "    var darkPixels = img.select('B8').lt(0.15 * 1e4).multiply(notWater);\n"
        "    var shadowAzimuth = ee.Number(90).subtract(ee.Number(img.get('MEAN_SOLAR_AZIMUTH_ANGLE')));\n"
        "    var cloudProjection = img.select('CLOUD_MASK')\n"
        "      .directionalDistanceTransform(shadowAzimuth, 100)\n"
        "      .reproject({crs: img.select(0).projection(), scale: 10})\n"
        "      .select('distance').mask();\n"
        "    img = img.addBands(cloudProjection.multiply(darkPixels).rename('SHADOW_MASK'));\n"
        "    var isCloudShadow = img.select('CLOUD_MASK').add(img.select('SHADOW_MASK')).gt(0)\n"
        "      .focalMin(20, 'circle', 'meters').focalMax(50, 'circle', 'meters')\n"
        "      .rename('CLOUD_SHADOW_MASK');\n"
        "    var nieve = img.select('SCL').eq(11);\n"
        "    return img.addBands(isCloudShadow).updateMask(isCloudShadow.not().and(nieve.not()));\n"
        "  });\n"
        "}"
    ),
    "maskLandsatC2": _mx.funcion_js("maskLandsatC2", "LANDSAT/LC08/C02/T1_L2"),
    "maskLandsatC1SR_L8": (
        "function maskLandsatC1SR_L8(img){var qa=img.select('pixel_qa');"
        "var m=qa.bitwiseAnd(1<<5).eq(0).and(qa.bitwiseAnd(1<<3).eq(0));"
        "return img.updateMask(m);}"
    ),
    "maskLandsatC1SR_L457": (
        "function maskLandsatC1SR_L457(img){var qa=img.select('pixel_qa');"
        "var cloud=qa.bitwiseAnd(1<<5).and(qa.bitwiseAnd(1<<7)).or(qa.bitwiseAnd(1<<3));"
        "var mask2=img.mask().reduce(ee.Reducer.min());"
        "return img.updateMask(cloud.not()).updateMask(mask2);}"
    ),
    "maskModisGA": _mx.funcion_js("maskModisGA", "MODIS/061/MOD09GA"),
    "maskModisA1": _mx.funcion_js("maskModisA1", "MODIS/061/MOD09A1"),
    "maskModisQ1": _mx.funcion_js("maskModisQ1", "MODIS/061/MOD09Q1"),
}

# --- Escala/offset por collection ID (ee_extra.STAC.core.scaleAndOffset). ---
# Decisión explícita para los 40 IDs de sensores.py: nombre de función JS, o
# `None` si ee_extra NO tiene entrada de escala para esa colección (Landsat
# C1 SR — `getScaleParams`/`getOffsetParams` devuelven None y
# `scaleAndOffset()` es un no-op también del lado Python: misma paridad).
ESCALA_JS: dict[str, str | None] = {
    # Sentinel-2 (las 4 variantes) — reflectancia *1e-4, offset 0.
    "COPERNICUS/S2": "escalarS2",
    "COPERNICUS/S2_HARMONIZED": "escalarS2",
    "COPERNICUS/S2_SR": "escalarS2",
    "COPERNICUS/S2_SR_HARMONIZED": "escalarS2",
    # Landsat C1 SR — sin entrada en ee-catalog-scale.json: scaleAndOffset()
    # es un no-op en Python también (ee_extra.getScaleParams devuelve None).
    "LANDSAT/LC08/C01/T1_SR": None,
    "LANDSAT/LC08/C01/T2_SR": None,
    "LANDSAT/LE07/C01/T1_SR": None,
    "LANDSAT/LE07/C01/T2_SR": None,
    "LANDSAT/LT05/C01/T1_SR": None,
    "LANDSAT/LT05/C01/T2_SR": None,
    "LANDSAT/LT04/C01/T1_SR": None,
    "LANDSAT/LT04/C01/T2_SR": None,
    # Landsat 8/9 C2 L2 — SR_B* *2.75e-05 -0.2, térmica ST_B10 *0.00341802 +149.
    "LANDSAT/LC08/C02/T1_L2": "escalarLandsatC2_T10",
    "LANDSAT/LC08/C02/T2_L2": "escalarLandsatC2_T10",
    "LANDSAT/LC09/C02/T1_L2": "escalarLandsatC2_T10",
    "LANDSAT/LC09/C02/T2_L2": "escalarLandsatC2_T10",
    # Landsat 4/5/7 C2 L2 — misma escala SR, térmica en ST_B6.
    "LANDSAT/LE07/C02/T1_L2": "escalarLandsatC2_T6",
    "LANDSAT/LE07/C02/T2_L2": "escalarLandsatC2_T6",
    "LANDSAT/LT05/C02/T1_L2": "escalarLandsatC2_T6",
    "LANDSAT/LT05/C02/T2_L2": "escalarLandsatC2_T6",
    "LANDSAT/LT04/C02/T1_L2": "escalarLandsatC2_T6",
    "LANDSAT/LT04/C02/T2_L2": "escalarLandsatC2_T6",
    # MODIS GQ/Q1 (250m) — sur_refl_b01/b02 *1e-4.
    "MODIS/006/MOD09GQ": "escalarModisGQ",
    "MODIS/006/MYD09GQ": "escalarModisGQ",
    "MODIS/006/MOD09Q1": "escalarModisGQ",
    "MODIS/006/MYD09Q1": "escalarModisGQ",
    "MODIS/061/MOD09GQ": "escalarModisGQ",
    "MODIS/061/MYD09GQ": "escalarModisGQ",
    "MODIS/061/MOD09Q1": "escalarModisGQ",
    "MODIS/061/MYD09Q1": "escalarModisGQ",
    # MODIS GA/A1 (500m) — sur_refl_b01..b07 (menos b05, no usado por el catálogo) *1e-4.
    "MODIS/006/MOD09GA": "escalarModisGA",
    "MODIS/006/MYD09GA": "escalarModisGA",
    "MODIS/006/MOD09A1": "escalarModisGA",
    "MODIS/006/MYD09A1": "escalarModisGA",
    "MODIS/061/MOD09GA": "escalarModisGA",
    "MODIS/061/MYD09GA": "escalarModisGA",
    "MODIS/061/MOD09A1": "escalarModisGA",
    "MODIS/061/MYD09A1": "escalarModisGA",
    # MODIS MCD43A4 (BRDF/Albedo) — Nadir_Reflectance_Band* *1e-4.
    "MODIS/006/MCD43A4": "escalarMcd43a4",
    "MODIS/061/MCD43A4": "escalarMcd43a4",
}
_DEFS_ESCALA: dict[str, str] = {
    "escalarS2": (
        "function escalarS2(img){"
        "var b=['B1','B2','B3','B4','B5','B6','B7','B8','B8A','B9','B11','B12'];"
        "return img.addBands(img.select(b).multiply(0.0001),null,true);}"
    ),
    "escalarLandsatC2_T10": (
        "function escalarLandsatC2_T10(img){"
        "var sr=['SR_B1','SR_B2','SR_B3','SR_B4','SR_B5','SR_B6','SR_B7'];"
        "var s=img.select(sr).multiply(2.75e-05).add(-0.2);"
        "s=s.addBands(img.select(['ST_B10']).multiply(0.00341802).add(149));"
        "return img.addBands(s,null,true);}"
    ),
    "escalarLandsatC2_T6": (
        "function escalarLandsatC2_T6(img){"
        "var sr=['SR_B1','SR_B2','SR_B3','SR_B4','SR_B5','SR_B7'];"
        "var s=img.select(sr).multiply(2.75e-05).add(-0.2);"
        "s=s.addBands(img.select(['ST_B6']).multiply(0.00341802).add(149));"
        "return img.addBands(s,null,true);}"
    ),
    "escalarModisGQ": (
        "function escalarModisGQ(img){var b=['sur_refl_b01','sur_refl_b02'];"
        "return img.addBands(img.select(b).multiply(0.0001),null,true);}"
    ),
    "escalarModisGA": (
        "function escalarModisGA(img){"
        "var b=['sur_refl_b01','sur_refl_b02','sur_refl_b03','sur_refl_b04',"
        "'sur_refl_b06','sur_refl_b07'];"
        "return img.addBands(img.select(b).multiply(0.0001),null,true);}"
    ),
    "escalarMcd43a4": (
        "function escalarMcd43a4(img){"
        "var b=['Nadir_Reflectance_Band1','Nadir_Reflectance_Band2',"
        "'Nadir_Reflectance_Band3','Nadir_Reflectance_Band4',"
        "'Nadir_Reflectance_Band6','Nadir_Reflectance_Band7'];"
        "return img.addBands(img.select(b).multiply(0.0001),null,true);}"
    ),
}

# Imports del render sobre el plan neutral (F6a): debajo de la zona congelada a propósito.
from app.dominio.compilador.plan import (  # noqa: E402
    Diferencia, PlanCompilacion, Segmento, Serie, Tabla, TipoPaso, construir_plan,
    unir, verificar_tipos)
from app.dominio.compilador.base import js_str, orientacion_js, reducer_tabla_js  # noqa: E402
from app.dominio.tabla_poligonos import es_circular  # noqa: E402


def _params_banda_js(coleccion: str, indices: tuple[str, ...],
                     parametros: tuple[tuple[str, float], ...]) -> str:
    """Mapa de bandas = unión ordenada de `bandas_requeridas` de todos los índices."""
    perfil = PERFILES[coleccion]
    catalogo = cargar_catalogo()
    simbolos = set().union(*(catalogo[i].bandas_requeridas for i in indices))
    pares = [f"{s!r}: img.select({perfil.bandas[s]!r})" for s in sorted(simbolos)]
    pares += [f"{k!r}: {v}" for k, v in parametros]
    return "{" + ", ".join(pares) + "}"


def _cuerpo_indices_js(plan: PlanCompilacion, sangria: str) -> list[str]:
    """Cuerpo de `col.map(function(img){...})` de los índices. Una llamada con los comunes, una por
    índice de parámetro propio (SAVI.L) y la expresión de los de fórmula propia (kNDVI =
    tanh(NDVI²), Camps-Valls et al. 2021, sigma = 0.5*(N+R)); ver catalogo/propios.
    Sin propios queda el `return spectral.computeIndex(...)` de siempre."""
    ind = plan.paso(TipoPaso.INDICES)
    coleccion = plan.paso(TipoPaso.FUENTE).coleccion
    d = descomponer(ind.nombres, ind.parametros, coleccion)
    llamadas = []
    if d.comunes:
        n = ", ".join(f"'{x}'" for x in d.comunes)
        llamadas.append(f"spectral.computeIndex(img, [{n}], "
                        f"{_params_banda_js(coleccion, d.comunes, tuple(d.params_comunes.items()))})")
    for i, kw in d.propios:
        llamadas.append(f"spectral.computeIndex(img, ['{i}'], "
                        f"{_params_banda_js(coleccion, (i,), tuple(kw.items()))})")
    if not d.expresiones and len(llamadas) == 1:
        return [f"{sangria}return {llamadas[0]};"]
    lineas = [f"{sangria}img = {c};" for c in llamadas]
    bandas = PERFILES[coleccion].bandas
    for i, expr, simbolos in d.expresiones:
        mapa = ", ".join(f"{s}: img.select('{bandas[s]}')" for s in simbolos)
        lineas += [f"{sangria}// {i}: {comentario_expresion(i)}.",
                   f"{sangria}img = img.addBands(img.expression('{expr}', {{{mapa}}}).rename('{i}'));"]
    return lineas + [f"{sangria}return img;"]


# Tipos que este renderer sabe emitir (lista explícita: un TipoPaso nuevo falla ruidoso).
_RENDERIZA = frozenset({
    TipoPaso.FUENTE, TipoPaso.FILTRO_FECHAS, TipoPaso.FILTRO_NUBES, TipoPaso.MASCARA,
    TipoPaso.ESCALA, TipoPaso.INDICES, TipoPaso.REDUCTOR, TipoPaso.SALIDA, TipoPaso.SERIE,
    TipoPaso.TABLA, TipoPaso.TERRENO, TipoPaso.DIFERENCIA})


def _banda(bandas: tuple[str, ...]) -> str:
    """Un índice -> select('X') (texto previo a F6b); varios -> select([...]) en orden."""
    if len(bandas) == 1:
        return f"img.select('{bandas[0]}')"
    return "img.select([" + ", ".join(f"'{b}'" for b in bandas) + "])"


def _apagar_mapa(plan: PlanCompilacion, lineas: list[str]) -> list[str]:
    """Vista previa apagada: las líneas `Map.*` salen comentadas, precedidas de una nota."""
    if plan.mapa:
        return lineas
    nota = _c.NOTA_MAPA_APAGADO.format(marca="//")
    return [f"// {nota}"] + [f"// {l}" if l.startswith("Map.") else l for l in lineas]


def _mapa(plan: PlanCompilacion, imagen: str, banda: str) -> list[str]:
    """Muestra el resultado en el mapa del Code Editor: primer índice con paleta y rango por dominio."""
    mn, mx, paleta = _c.vis_params(plan, banda)
    pal = "[" + ", ".join(f"'{h}'" for h in paleta) + "]"
    return _apagar_mapa(plan, [
        f"// {_c.texto_mapa(plan)}",
        "// min y max fijan el rango de colores (son colores, no umbrales de severidad).",
        "Map.centerObject(aoi);",
        f"Map.addLayer({imagen}, {{min: {mn}, max: {mx}, palette: {pal}}}, '{banda}');"])


def _mapa_comparacion(plan: PlanCompilacion, dif: Diferencia) -> list[str]:
    """Mapa de la comparación: diferencia del primer índice con paleta divergente centrada en 0
    (rango simétrico) y las capas antes/después apagadas (casilla de Layers) para comparar."""
    i = dif.indices[0]
    mn, mx, paleta = _c.vis_params(plan, i)
    pal = "[" + ", ".join(f"'{h}'" for h in paleta) + "]"
    dmn, dmx, dpal = _c.vis_diferencia(i)
    dpal = "[" + ", ".join(f"'{h}'" for h in dpal) + "]"
    vis = f"{{min: {mn}, max: {mx}, palette: {pal}}}"
    nota_dnbr = (["// dNBR = NBR antes - NBR después, con rango fijo -0,5 a 0,9 (no se ajusta a tu zona)."]
                 + [f"// {c}" for c in _c.comentario_dnbr()] if i == "NBR" else [])
    return _apagar_mapa(plan, ["// Muestra la diferencia del primer índice: blanco = sin cambio. Las capas de antes y después",
            "// quedan apagadas; encendelas desde Layers para compararlas. Para ver otro índice, cambiá el nombre de la banda.",
            *nota_dnbr,
            "Map.centerObject(aoi);",
            f"Map.addLayer(antes.select('{i}'), {vis}, '{i} antes', false);",
            f"Map.addLayer(despues.select('{i}'), {vis}, '{i} después', false);",
            f"Map.addLayer(img.select('d{i}'), {{min: {dmn:g}, max: {dmx:g}, palette: {dpal}}}, 'd{i}');"])


def _separados(archivos: str, bandas: tuple[str, ...]) -> bool:
    return archivos == "separados" and len(bandas) > 1


def _lista_js(bandas) -> str:
    return "[" + ", ".join(f"'{b}'" for b in bandas) + "]"


def _exportar(imagen: str, bandas: tuple[str, ...], tipo: Salida, escala: int, descripcion: str,
              archivos: str) -> list[str]:
    """Descarga directa o export a Drive de `imagen` (con `bandas`). Un archivo multibanda (stack) o,
    con `archivos="separados"`, un bucle con un link / un export por banda. Preview: sin líneas."""
    if tipo is Salida.PREVIEW:
        return []
    sep = _separados(archivos, bandas)
    if tipo is Salida.DESCARGA and not sep:
        return ["// Salida: link de descarga directa (GeoTIFF, hasta ~32 MB). Aparece en la consola; para",
                "// una zona más grande usá la salida a Drive o subí la escala (más metros por píxel).",
                f"var url = {imagen if imagen == 'stack' else _banda(bandas)}.getDownloadURL("
                f"{{scale: {escala}, region: aoi, format: 'GEO_TIFF'}});", "print(url);"]
    if tipo is Salida.DESCARGA:
        return ["// Salida: un link de descarga por banda (un GeoTIFF por banda, cada uno hasta ~32 MB).",
                "// Aparecen en la consola; para una zona más grande usá la salida a Drive o subí la escala.",
                f"var nombresBandas = {_lista_js(bandas)};",
                "nombresBandas.forEach(function(b){",
                f"  print(b, {imagen}.select(b).getDownloadURL("
                f"{{scale: {escala}, region: aoi, format: 'GEO_TIFF'}}));",
                "});"]
    if not sep:
        return ["// Salida: crea una tarea de exportación a Google Drive. Después de Run, andá a la",
                "// pestaña Tasks (arriba a la derecha) y apretá Run en la tarea.",
                f"Export.image.toDrive({{image: {imagen if imagen == 'stack' else _banda(bandas)}, region: aoi, "
                f"scale: {escala}, description: '{descripcion}'}});"]
    return ["// Salida: una tarea de exportación a Google Drive por banda (un GeoTIFF por banda). Después de Run,",
            "// andá a la pestaña Tasks (arriba a la derecha) y apretá Run en cada tarea.",
            f"var nombresBandas = {_lista_js(bandas)};",
            "nombresBandas.forEach(function(b){",
            f"  Export.image.toDrive({{image: {imagen}.select(b), region: aoi, "
            f"scale: {escala}, description: '{descripcion}_' + b}});",
            "});"]


def _cola_salida(plan: PlanCompilacion) -> list[str]:
    s = plan.paso(TipoPaso.SALIDA)
    dif = plan.paso(TipoPaso.DIFERENCIA)
    mapa = (_mapa_comparacion(plan, dif) if dif
            else _mapa(plan, _banda(s.bandas[:1]), s.bandas[0]))   # solo el primer índice
    return mapa + _exportar("img", s.bandas, s.tipo, s.escala_m, s.descripcion, s.archivos)


def _serie(s: Serie, plan: PlanCompilacion) -> list[str]:
    """Serie temporal (F8): períodos literales del generador -> FeatureCollection con las
    columnas del CSV de la app, impresa y graficada (`ui.Chart.feature.byFeature`)."""
    lineas = [f"// {_c.comentario_serie(s.resumen)}", "var periodos = ["]
    lineas += [f"  [{js_str(ini)}, {js_str(fin)}]," for ini, fin in s.periodos]
    lineas[-1] = lineas[-1].rstrip(",")
    bandas = "[" + ", ".join(js_str(i) for i in s.indices) + "]"
    lineas += [
        "];",
        "var serie = ee.FeatureCollection(periodos.map(function(p){",
        "  var sub = col.filterDate(p[0], p[1]);",
        "  var n = sub.size();",
        f"  var comp = sub.{reductor(s.reductor)}.select({bandas});",
        f"  // {_c.comentario_cobertura(s.resumen)}",
        "  var datos = ee.Dictionary(ee.Algorithms.If(n.gt(0), ee.Dictionary({",
        f"    valores: comp.reduceRegion({{reducer: {_rz.reducer_js(s.resumen)}, geometry: aoi, scale: {s.escala_m}, maxPixels: 1e9, tileScale: 4}}),",
        f"    validos: comp.select({js_str(s.indices[0])}).reduceRegion("
        f"{{reducer: ee.Reducer.count(), geometry: aoi, scale: {s.escala_m}, maxPixels: 1e9, tileScale: 4}}),",
        f"    total: ee.Image.constant(1).clip(aoi).reduceRegion("
        f"{{reducer: ee.Reducer.count(), geometry: aoi, scale: {s.escala_m}, maxPixels: 1e9, tileScale: 4}})",
        "  }), {}));",
        "  var valores = ee.Dictionary(datos.get('valores', {}));",
        f"  var validos = ee.Number(ee.Dictionary(datos.get('validos', {{}})).get({js_str(s.indices[0])}, 0));",
        "  var total = ee.Number(ee.Dictionary(datos.get('total', {})).get('constant', 0));",
        "  var props = {periodo_inicio: p[0], periodo_fin: p[1]};",
    ]
    for i in s.indices:
        lineas.append(f"  props[{js_str(f'{i}_{s.resumen}')}] = ee.Algorithms.If("
                      f"valores.contains({js_str(i)}), valores.get({js_str(i)}), null);")
    columnas = "[" + ", ".join(js_str(f"{i}_{s.resumen}") for i in s.indices) + "]"
    lineas += [
        "  props.n_escenas = n;   // escenas que tocan la zona, antes de la máscara de nubes",
        "  props.pct_zona_con_dato = ee.Algorithms.If(total.gt(0), "
        "validos.divide(total).multiply(1000).round().divide(10), null);",
        "  return ee.Feature(null, props);",
        "}));",
        "print(serie);",
        f"print(ui.Chart.feature.byFeature(serie, 'periodo_inicio', {columnas}));",
    ]
    comp = f"col.{reductor(s.reductor)}"
    if s.bandas:
        lineas += _imagenes_serie(s)
    return lineas + _mapa(plan, f"{comp}.select('{s.indices[0]}')", s.indices[0])


def _imagenes_serie(s: Serie) -> list[str]:
    """Serie con imágenes: la composición de cada período, una banda por índice y período
    (`<INDICE>_<etiqueta>`) en un solo stack, y su salida (descarga / Drive; stack o una por banda)."""
    etiquetas = "[" + ", ".join(js_str(e) for e in s.etiquetas) + "]"
    ind = "[" + ", ".join(js_str(i) for i in s.indices) + "]"
    lineas = ["// Imágenes de cada período: una banda por índice y período (nombre <INDICE>_<etiqueta>), todas en un",
              "// solo stack. Un período sin imágenes queda con la banda enmascarada.",
              f"var etiquetas = {etiquetas};",
              f"var indices = {ind};",
              f"var vacia = ee.Image.constant({[0] * len(s.indices)}).rename(indices).selfMask();",
              "var bandasPeriodo = [];",
              "indices.forEach(function(ind){",
              "  periodos.forEach(function(p, k){",
              "    var sub = col.filterDate(p[0], p[1]);",
              f"    var comp = ee.Image(ee.Algorithms.If(sub.size().gt(0), sub.{reductor(s.reductor)}.select(indices), vacia)).toFloat();  // float: la banda vacía es entera y GEE no mezcla tipos en un GeoTIFF",
              "    bandasPeriodo.push(comp.select(ind).rename(ind + '_' + etiquetas[k]));",
              "  });",
              "});",
              "var stack = ee.Image.cat(bandasPeriodo).clip(aoi);"]
    return lineas + _exportar("stack", s.bandas, s.salida, s.escala_m, s.descripcion, s.archivos)


def _tabla(t: Tabla, plan: PlanCompilacion) -> list[str]:
    """Tabla por polígono (F9): un `reduceRegions` por índice encadenado sobre la FC, `select`
    sin geometría y cierre según rama (local: print · drive: Export.table.toDrive)."""
    columnas = "[" + ", ".join(js_str(c) for c in t.columnas) + "]"
    lineas = [f"// {_c.BLOQUES['tabla']}",
              f"var poligonos = ee.FeatureCollection({geojson_js(t.poligonos)});", "var tabla = poligonos;"]
    for i in t.indices:
        if es_circular(i):
            lineas += [f"// {_c.COMENTARIO_ORIENTACION}"] + orientacion_js(t.escala_m)
            continue
        r = reducer_tabla_js(i)
        lineas += [f"tabla = img.select({js_str(i)}).reduceRegions({{",
                   "  collection: tabla,",
                   f"  reducer: {r[0]}"]
        lineas += [f"  {x}" for x in r[1:-1]]
        lineas += [f"  {r[-1]},", f"  scale: {t.escala_m}", "});"]
    lineas.append(f"tabla = tabla.select({columnas}, null, false);")
    lineas += _mapa(plan, f"img.select({js_str(t.indices[0])})", t.indices[0])
    if t.rama == "local":
        lineas += ["// Salida: la tabla se imprime en la consola del Code Editor.", "print(tabla);"]
    else:
        lineas += ["// Salida: crea una tarea de exportación (CSV a Drive). Después de Run, andá a la",
                   "// pestaña Tasks y apretá Run en la tarea.",
                   f"Export.table.toDrive({{collection: tabla, description: {js_str(t.descripcion)}, "
                   f"fileFormat: 'CSV', selectors: {columnas}}});"]
    return lineas


def _segmentos_elevacion(plan: PlanCompilacion) -> list[Segmento]:
    """Elevación: DEM -> ee.Terrain.products -> bandas en español -> clip; cola como el resto."""
    fuente = plan.paso(TipoPaso.FUENTE)
    terreno = plan.paso(TipoPaso.TERRENO)
    dem = _elev.DEMS[terreno.dem]
    lineas = [f"// {_c.comentario_aoi(fuente.geometria)}",
              f"var aoi = ee.Geometry({geojson_js(fuente.geometria)});"]
    if dem.es_coleccion:
        lineas += [f"// {dem.rotulo}: mosaico de tiles sobre la zona de estudio",
                   f"var tiles = ee.ImageCollection('{dem.id_gee}');",
                   f"var dem = tiles.filterBounds(aoi).select('{dem.banda}').mosaic()",
                   "  .setDefaultProjection(tiles.first().select('" + dem.banda + "').projection());"]
    else:
        lineas.append(f"// {dem.rotulo}")
        lineas.append(f"var dem = ee.Image('{dem.id_gee}').select('{dem.banda}');")
    lineas.append("dem = dem.rename('elevation');")
    orig = ", ".join(f"'{b}'" for b in _elev.BANDAS_TERRAIN)
    dest = ", ".join(f"'{b}'" for b in _elev.BANDAS_DERIVADOS)
    sel = ", ".join(f"'{b}'" for b in terreno.derivados)
    cuerpo = [
        "// Derivados de terreno (ee.Terrain), con nombres de banda en español. Para otro derivado,",
        "// editá la lista de bandas de select.",
        "var terreno = ee.Terrain.products(dem)",
        f"  .select([{orig}], [{dest}]);",
        f"var img = terreno.select([{sel}]).clip(aoi);"]
    if "orientacion" in terreno.derivados:
        cuerpo.insert(4, f"// {_c.COMENTARIO_ORIENTACION_PLANA}")
        cuerpo.insert(5, "terreno = terreno.addBands(terreno.select('orientacion').updateMask("
                         f"terreno.select('pendiente').gte({_elev.PENDIENTE_MIN_ORIENTACION})), null, true);")
    segs: list[Segmento] = [((), _encabezado(plan)), ((TipoPaso.FUENTE,), lineas), ((TipoPaso.TERRENO,), cuerpo)]
    tabla = plan.paso(TipoPaso.TABLA)
    segs.append(((TipoPaso.TABLA,), _tabla(tabla, plan)) if tabla
                else ((TipoPaso.SALIDA,), _cola_salida(plan)))
    return segs


def _segmentos_comparacion(plan: PlanCompilacion, preambulo: list[str], fn_mascara, fn_escala) -> list[Segmento]:
    """Comparación antes/después: una función `armarPeriodo(inicio, fin)` arma la imagen de un
    período (fechas → nubes → máscara → escala → índices → composición) y se llama dos veces;
    después se concatenan X_antes, X_despues y dX por índice."""
    fuente = plan.paso(TipoPaso.FUENTE)
    fechas = plan.paso(TipoPaso.FILTRO_FECHAS)
    nubes = plan.paso(TipoPaso.FILTRO_NUBES)
    mascara = plan.paso(TipoPaso.MASCARA)
    indices = plan.paso(TipoPaso.INDICES)
    dif = plan.paso(TipoPaso.DIFERENCIA)
    segs: list[Segmento] = [((), preambulo)]
    segs.append(((TipoPaso.FUENTE,),
                 [f"// {_c.comentario_aoi(fuente.geometria)}",
                  f"var aoi = ee.Geometry({geojson_js(fuente.geometria)});",
                  "// Colección de imágenes de la zona. Las fechas se filtran dentro de armarPeriodo, una vez por período.",
                  f"var base = ee.ImageCollection('{fuente.coleccion}')",
                  "  .filterBounds(aoi);",
                  f"// {_c.BLOQUES['periodo']}"]))
    filtro = ["function armarPeriodo(inicio, fin) {",
              "  var col = base.filterDate(inicio, fin);"
              "  // Para otro período, cambiá las fechas de las dos llamadas de más abajo."]
    if nubes:
        filtro.append(f"  col = col.filter(ee.Filter.lt('{nubes.propiedad}', {nubes.umbral}));  "
                      f"// {_c.BLOQUES['nubes']}")
    filtro += ["  var n = col.size();",
              "  print('Imágenes en', inicio, '→', fin, n);",
              "  n.evaluate(function(v){ if (v === 0) { print('ERROR: no hay imágenes entre ' + inicio + ' y ' + fin "
              "+ '. Ampliá las fechas, la zona o el umbral de nubes.'); } });"]
    segs.append(((TipoPaso.FILTRO_FECHAS,) + ((TipoPaso.FILTRO_NUBES,) if nubes else ()), filtro))
    if mascara:
        llamada = (f"col = {fn_mascara}(col);" if fn_mascara in _MASCARAS_NIVEL_COLECCION
                   else f"col = col.map({fn_mascara});")
        segs.append(((TipoPaso.MASCARA,), [f"  // {_c.BLOQUES['mascara']}", f"  // {_c.texto_mascara(plan)}",
                                           f"  {llamada}"]))
    segs.append(((TipoPaso.ESCALA,),
                 [f"  // {_c.BLOQUES['escala']}", f"  col = col.map({fn_escala});"] if fn_escala else []))
    segs.append(((TipoPaso.INDICES,),
                 [f"  // {_c.BLOQUES['indices']}", "  col = col.map(function(img){",
                  *_cuerpo_indices_js(plan, "    "), "  });"]))
    red = plan.paso(TipoPaso.REDUCTOR)
    segs.append(((TipoPaso.REDUCTOR,),
                 [f"  // {_c.texto_composicion(plan)}",
                  f"  return col.{reductor(red.composicion)}.clip(aoi);", "}",
                  f"// Período antes: {fechas.inicio} al {fechas.fin} (la fecha final no se incluye).",
                  f"var antes = armarPeriodo('{fechas.inicio}', '{fechas.fin}');",
                  f"// Período después: {fechas.inicio_2} al {fechas.fin_2}.",
                  f"var despues = armarPeriodo('{fechas.inicio_2}', '{fechas.fin_2}');"]))
    lineas = [f"// {_c.BLOQUES['diferencia']}"]
    lineas += [f"// {_c.texto_diferencia(i, a)}" for i, a in zip(dif.indices, dif.antes_menos_despues)]
    lineas.append("var img = ee.Image.cat([")
    partes = []
    for i, a in zip(dif.indices, dif.antes_menos_despues):
        resta = (f"antes.select('{i}').subtract(despues.select('{i}'))" if a
                 else f"despues.select('{i}').subtract(antes.select('{i}'))")
        partes += [f"  antes.select('{i}').rename('{i}_antes')",
                   f"  despues.select('{i}').rename('{i}_despues')",
                   f"  {resta}.rename('d{i}')"]
    lineas += [p + ("," if k < len(partes) - 1 else "") for k, p in enumerate(partes)]
    lineas.append("]);")
    segs.append(((TipoPaso.DIFERENCIA,), lineas))
    segs.append(((TipoPaso.SALIDA,), _cola_salida(plan)))
    return segs


def _encabezado(plan: PlanCompilacion) -> list[str]:
    return (["// Generado con GEE Recipe Builder. Pegalo en https://code.earthengine.google.com y apretá Run."]
            + [f"// {l}" for l in _c.resumen(plan)] + [""])


def segmentos(plan: PlanCompilacion) -> list[Segmento]:
    """Render JS por segmentos. Levanta MascaraNoDisponibleJS al resolver `Mascara`
    (después de la validación neutral de `construir_plan`)."""
    verificar_tipos(plan, _RENDERIZA)
    if plan.paso(TipoPaso.TERRENO):
        return _segmentos_elevacion(plan)
    fuente = plan.paso(TipoPaso.FUENTE)
    fechas = plan.paso(TipoPaso.FILTRO_FECHAS)
    nubes = plan.paso(TipoPaso.FILTRO_NUBES)
    mascara = plan.paso(TipoPaso.MASCARA)
    escala = plan.paso(TipoPaso.ESCALA)
    indices = plan.paso(TipoPaso.INDICES)

    # Preámbulo: lee el plan antes de renderizar pasos (require, def máscara, def escala).
    preambulo = _encabezado(plan) + [
        "// Biblioteca pública de índices espectrales (spectral); no hay que instalar nada.",
        "var spectral = require('users/dmlmont/spectral:spectral');"]
    fn_mascara = None
    if mascara:
        fn_mascara = MASCARA_JS.get(mascara.coleccion)
        if fn_mascara is None:
            raise MascaraNoDisponibleJS(mascara.coleccion)
        preambulo += ["// Función de máscara de nubes y sombras (se aplica más abajo).", _DEFS_MASCARA[fn_mascara]]
    fn_escala = ESCALA_JS.get(escala.coleccion)
    if fn_escala:
        preambulo += ["// Función que pasa los valores crudos a reflectancia/temperatura real.", _DEFS_ESCALA[fn_escala]]
    if plan.paso(TipoPaso.DIFERENCIA):
        return _segmentos_comparacion(plan, preambulo, fn_mascara, fn_escala)
    segs: list[Segmento] = [((), preambulo)]

    # Fuente + fechas + nubes son una sola cadena: el `;` va en el último filtro.
    filtro_fecha = f"  .filterDate('{fechas.inicio}', '{fechas.fin}')"
    cadena = [f"// {_c.comentario_aoi(fuente.geometria)}",
              f"var aoi = ee.Geometry({geojson_js(fuente.geometria)});",
              f"// {_c.BLOQUES['coleccion']}",
              f"var col = ee.ImageCollection('{fuente.coleccion}')",
              "  .filterBounds(aoi)"]
    if nubes:
        cadena += [filtro_fecha, f"  .filter(ee.Filter.lt('{nubes.propiedad}', {nubes.umbral}));  "
                                 f"// {_c.BLOQUES['nubes']}"]
        segs.append(((TipoPaso.FUENTE, TipoPaso.FILTRO_FECHAS, TipoPaso.FILTRO_NUBES), cadena))
    else:
        cadena.append(filtro_fecha + ";")
        segs.append(((TipoPaso.FUENTE, TipoPaso.FILTRO_FECHAS), cadena))

    if mascara:
        llamada = f"col = {fn_mascara}(col);" if fn_mascara in _MASCARAS_NIVEL_COLECCION \
            else f"col = col.map({fn_mascara});"
        segs.append(((TipoPaso.MASCARA,), [f"// {_c.BLOQUES['mascara']}", f"// {_c.texto_mascara(plan)}", llamada]))
    # Escala sin función JS (ESCALA_JS[id] is None): el paso existe, sin texto.
    segs.append(((TipoPaso.ESCALA,), [f"// {_c.BLOQUES['escala']}", f"col = col.map({fn_escala});"] if fn_escala else []))
    segs.append(((TipoPaso.INDICES,),
                 [f"// {_c.BLOQUES['indices']}", "col = col.map(function(img){",
                  *_cuerpo_indices_js(plan, "  "), "});"]))
    serie = plan.paso(TipoPaso.SERIE)
    if serie:
        segs.append(((TipoPaso.SERIE,), _serie(serie, plan)))
        return segs
    segs.append(((TipoPaso.REDUCTOR,),
                 [f"// {_c.texto_composicion(plan)}",
                  f"var img = col.{reductor(plan.paso(TipoPaso.REDUCTOR).composicion)}.clip(aoi);"]))
    tabla = plan.paso(TipoPaso.TABLA)
    if tabla:
        segs.append(((TipoPaso.TABLA,), _tabla(tabla, plan)))
        return segs
    segs.append(((TipoPaso.SALIDA,), _cola_salida(plan)))
    return segs


def compilar(r: Receta, mapa: bool = True) -> str:
    """`mapa=False` (vista previa apagada en la app): Map.centerObject/addLayer salen comentados."""
    return unir(segmentos(construir_plan(r, mapa)))
