"""EjecutorGEE síncrono: pipeline eemont → descarga .tif — F2."""
import math
import os
from dataclasses import dataclass, field, replace

import ee
import eemont  # noqa: F401  (monkeypatcha ee.ImageCollection / ee.Image)

from app.dominio import estimador  # F1 [HALLAZGO-1.4] — ver nota abajo
from app.dominio import tabla_poligonos as _tabla
from app.dominio.catalogo import elevacion as _elev
from app.dominio.catalogo import propios as _propios
from app.dominio.compilador import mascara_extra as _mx
from app.dominio.catalogo.indices import resta_antes_menos_despues
from app.dominio.catalogo.sensores import PERFILES
from app.dominio.periodos import periodos
from app.dominio import resumen_zona as _rz
from app.dominio.receta import bandas_comparacion
from app.dominio.salida_imagenes import bandas_serie, etiqueta_periodo
from .apilar_tif import ApilarNoPosible, apilar_tifs
from .descarga import descargar_imagen
from .errores import ColeccionVacia, DescargaExcedeLimite, ErrorEjecucionGEE

# Serie: reduceRegion en tiles más chicos. La mediana de un año con la máscara de nubes de S2
# (join + sombras proyectadas con reproject) revienta "User memory limit exceeded" con tileScale 1.
TILE_SCALE_SERIE = 4
ARCHIVO_MOTIVO = "no_se_pudo_unir.txt"

_REDUCTORES = {
    "median": lambda c: c.median(),
    "mean": lambda c: c.mean(),
    "min": lambda c: c.min(),
    "max": lambda c: c.max(),
    # `mosaic()` deja arriba la última imagen del orden de la colección: se ordena por fecha antes.
    "mosaic": lambda c: c.sort("system:time_start").mosaic(),
}


class BandaAusente(ErrorEjecucionGEE):
    """El índice no quedó en la imagen (fallo silencioso de eemont, [HALLAZGO-2.3])."""


@dataclass
class SolicitudEjecucion:
    collection_id: str
    aoi: "ee.Geometry"
    fecha_inicio: str
    fecha_fin: str
    indices: list[str]                   # short_names ASI = bandas de salida, en orden
    mascara_nubes: bool
    reduccion: str
    scale: float
    crs: str = "EPSG:4326"
    params_indice: dict = field(default_factory=dict)
    propiedad_nubes: str | None = None   # propiedad GEE de % nubes (viene del perfil de sensor)
    max_nubes_pct: int | None = None     # descarta escenas con nubes >= X %; None = sin filtro
    fuente: str = "espectral"            # "elevacion": collection_id = id de DEM, indices = derivados
    # Comparación antes/después: fecha_inicio/fecha_fin = "antes"; estas dos = "después".
    fecha_inicio_2: str | None = None
    fecha_fin_2: str | None = None
    # Serie temporal con imágenes: una banda por índice x período (`<INDICE>_<etiqueta>`).
    periodo: str | None = None
    imagenes_serie: bool = False
    resumen_zona: str = _rz.MEDIA        # serie: "mean" | "median" de los píxeles de la zona
    archivos: str = "stack"              # "stack" (un .tif multibanda) | "separados" (un .tif por banda)

    @property
    def es_comparacion(self) -> bool:
        return self.fecha_inicio_2 is not None

    @property
    def bandas_salida(self) -> list[str]:
        """Bandas de la imagen que devuelve `construir_imagen`: los índices, o con comparación
        `X_antes`, `X_despues`, `dX` por índice; con `imagenes_serie`, `<INDICE>_<etiqueta>`."""
        if self.imagenes_serie:
            return bandas_serie(self.indices, periodos(self.fecha_inicio, self.fecha_fin, self.periodo),
                                self.periodo)
        return bandas_comparacion(self.indices) if self.es_comparacion else list(self.indices)


def _coleccion_base(sol: SolicitudEjecucion) -> "ee.ImageCollection":
    """Colección filtrada por bounds + fechas (sin filtro de nubes, sin máscara)."""
    return (
        ee.ImageCollection(sol.collection_id)
        .filterBounds(sol.aoi)
        .filterDate(sol.fecha_inicio, sol.fecha_fin)
    )


def _filtra_nubes(sol: SolicitudEjecucion) -> bool:
    return sol.max_nubes_pct is not None and bool(sol.propiedad_nubes)


def _coleccion_filtrada(sol: SolicitudEjecucion) -> tuple["ee.ImageCollection", "ee.ImageCollection"]:
    """(base, filtrada): bounds + fechas, y encima el filtro de % de nubes si aplica
    (si no aplica, filtrada es la misma base)."""
    base = _coleccion_base(sol)
    col = base
    if _filtra_nubes(sol):
        col = col.filter(ee.Filter.lt(sol.propiedad_nubes, sol.max_nubes_pct))
    return base, col


def _procesar_coleccion(sol: SolicitudEjecucion, col: "ee.ImageCollection") -> "ee.ImageCollection":
    """mask → scale → índices (por imagen) sobre la colección ya filtrada."""
    if sol.mascara_nubes:
        col = col.maskClouds()
        # máscara de calidad adicional (nieve, nube dilatada, campos de 2 bits de MODIS):
        # la misma que emiten los scripts; ver compilador/mascara_extra.py
        col = col.map(lambda img: _mx.aplicar_ee(img, sol.collection_id))
    col = col.scaleAndOffset()
    return _calcular_indices(sol, col)


def _calcular_indices(sol: SolicitudEjecucion, col: "ee.ImageCollection") -> "ee.ImageCollection":
    """Índices comunes en una llamada; los de parámetro propio (SAVI.L) en una llamada cada uno;
    los de expresión propia (kNDVI = tanh(NDVI²)) con `expression`. Mismo reparto que los scripts."""
    d = _propios.descomponer(sol.indices, sol.params_indice, sol.collection_id)
    if d.comunes:
        col = col.spectralIndices(list(d.comunes), **_propios.kwargs_eemont(d.params_comunes))
    for indice, kw in d.propios:
        col = col.spectralIndices([indice], **_propios.kwargs_eemont(kw))
    perfil = PERFILES[sol.collection_id]
    for indice, expr, simbolos in d.expresiones:
        col = col.map(lambda img, i=indice, e=expr, ss=simbolos: img.addBands(
            img.expression(e, {s: img.select(perfil.bandas[s]) for s in ss}).rename(i)))
    return col


def construir_coleccion(sol: SolicitudEjecucion) -> "ee.ImageCollection":
    """Todo lo previo a la reducción (F8): bounds + fechas → filtro de nubes → mask →
    scale → índices (por imagen). Lo comparten `construir_imagen` y la serie temporal
    (la serie no aborta con 0 imágenes: lo resuelve por período)."""
    _, col = _coleccion_filtrada(sol)
    return _procesar_coleccion(sol, col)


def _verificar_no_vacia(sol: SolicitudEjecucion, base, filtrada, periodo: str | None = None) -> None:
    """Un solo `getInfo`: total en bounds+fechas y, si hay filtro de nubes, cuántas lo
    pasan. Con 0 levanta `ColeccionVacia` con la causa y qué probar. En la comparación
    `periodo` ('antes' / 'después') se nombra en el mensaje."""
    partes = {"total": base.size()}
    if _filtra_nubes(sol):
        partes["filtradas"] = filtrada.size()
    res = ee.Dictionary(partes).getInfo()
    total = int(res.get("total") or 0)
    perfil = PERFILES.get(sol.collection_id)
    sensor = perfil.display_name if perfil else sol.collection_id
    rango = (f"{sensor} entre {sol.fecha_inicio} y {sol.fecha_fin} sobre la "
             "zona elegida (la fecha final no se incluye en la búsqueda)")
    de = f"El período '{periodo}' quedó sin imágenes: " if periodo else ""
    if total == 0:
        raise ColeccionVacia(
            f"{de}No hay imágenes de {rango}.\n\n"
            "Probá una de estas:\n"
            "· Ampliar el rango de fechas.\n"
            "· Elegir otro sensor (varios tienen imágenes solo a partir de cierto año).\n"
            "· Mover o agrandar la zona.")
    if "filtradas" in res and int(res["filtradas"] or 0) == 0:
        raise ColeccionVacia(
            f"{de}Hay {total} {'imagen' if total == 1 else 'imágenes'} de {rango}, pero "
            f"ninguna con menos de {sol.max_nubes_pct} % de nubes.\n\n"
            "Probá una de estas:\n"
            "· Subir el máximo de nubes permitido o desactivar ese filtro.\n"
            "· Ampliar el rango de fechas.")


def _validar_reduccion(sol: SolicitudEjecucion) -> None:
    if sol.reduccion not in _REDUCTORES:
        raise ValueError(f"Reducción no soportada: {sol.reduccion!r} (opciones: {list(_REDUCTORES)})")


def _dem(sol: SolicitudEjecucion) -> "ee.Image":
    """Imagen DEM con la banda renombrada a 'elevation'. GLO30 es una colección de tiles:
    mosaico + proyección de un tile (ee.Terrain necesita la proyección para la escala real)."""
    dem = _elev.validar_dem(sol.collection_id)
    if dem.es_coleccion:
        tiles = ee.ImageCollection(dem.id_gee)
        img = (tiles.filterBounds(sol.aoi).select(dem.banda).mosaic()
               .setDefaultProjection(tiles.first().select(dem.banda).projection()))
    else:
        img = ee.Image(dem.id_gee).select(dem.banda)
    return img.rename("elevation")


def construir_imagen_elevacion(sol: SolicitudEjecucion) -> "ee.Image":
    """DEM → ee.Terrain.products → bandas en español (`elevacion`, `pendiente`, `orientacion`,
    `sombreado`) → select de los pedidos (en orden) → clip. Mismo contrato que `construir_imagen`."""
    _elev.validar_derivados(sol.indices)
    terreno = ee.Terrain.products(_dem(sol)).select(
        list(_elev.BANDAS_TERRAIN), list(_elev.BANDAS_DERIVADOS))
    if "orientacion" in sol.indices:   # sin orientación donde la zona es plana (pendiente < umbral)
        terreno = terreno.addBands(
            terreno.select("orientacion").updateMask(
                terreno.select("pendiente").gte(_elev.PENDIENTE_MIN_ORIENTACION)), None, True)
    return terreno.select(list(sol.indices)).clip(sol.aoi)


def _imagen_periodo(sol: SolicitudEjecucion, periodo: str | None = None) -> "ee.Image":
    """Un período: filtros → aborto temprano si queda vacío → mask → scale → índices → reducción → select."""
    base, filtrada = _coleccion_filtrada(sol)
    _verificar_no_vacia(sol, base, filtrada, periodo)   # mensaje claro, no BandaAusente
    col = _procesar_coleccion(sol, filtrada)
    return _REDUCTORES[sol.reduccion](col).select(list(sol.indices))


def _comparar(antes: "ee.Image", despues: "ee.Image", indices: list[str]) -> "ee.Image":
    """Concatena por índice X: `X_antes`, `X_despues`, `dX`. dX = despues - antes salvo los
    índices de quemado de polaridad normal (dNBR = antes - despues): ver `resta_antes_menos_despues`."""
    partes = []
    for i in indices:
        a, d = antes.select(i), despues.select(i)
        resta = a.subtract(d) if resta_antes_menos_despues(i) else d.subtract(a)
        partes += [a.rename(f"{i}_antes"), d.rename(f"{i}_despues"), resta.rename(f"d{i}")]
    return ee.Image.cat(partes)


def construir_imagen_serie(sol: SolicitudEjecucion) -> ee.Image:
    """Serie con imágenes: la composición de la receta de cada período, una banda por índice x período
    (`bandas_serie`, mismo orden). Un período sin escenas da bandas enmascaradas (no rompe)."""
    por_indice: dict[str, list] = {i: [] for i in sol.indices}
    for etiqueta, comp in _composiciones_serie(sol):
        for i in sol.indices:
            por_indice[i].append(comp.select(i).rename(f"{i}_{etiqueta}"))
    return ee.Image.cat([b for i in sol.indices for b in por_indice[i]]).clip(sol.aoi)


def _composiciones_serie(sol: SolicitudEjecucion) -> list[tuple[str, "ee.Image"]]:
    """(etiqueta, composición) de cada período, con una banda por índice (nombre del índice)."""
    col = construir_coleccion(sol)
    vacia = ee.Image.constant([0] * len(sol.indices)).rename(list(sol.indices)).selfMask()
    salida = []
    for ini, fin in periodos(sol.fecha_inicio, sol.fecha_fin, sol.periodo):
        sub = col.filterDate(ini, fin)
        comp = ee.Image(ee.Algorithms.If(
            sub.size().gt(0), _REDUCTORES[sol.reduccion](sub).select(list(sol.indices)), vacia)).toFloat()
        # toFloat: la banda vacía es entera y GEE no junta tipos distintos en un mismo GeoTIFF
        salida.append((etiqueta_periodo(ini, sol.periodo), comp))
    return salida


def _descargar_serie_por_periodo(sol: SolicitudEjecucion, ruta_destino: str) -> str:
    """Imágenes de la serie a disco con UNA descarga por período. Pedir las N composiciones en un solo
    `getDownloadURL` obliga a GEE a calcular todas en la misma consulta y revienta con "User memory
    limit exceeded" (10 medianas anuales de S2 con máscara de nubes); por período cada una entra sola.
    separados → `<base>_<INDICE>_<etiqueta>.tif` en la carpeta `<base>/` (devuelve la carpeta); stack →
    se bajan `<base>/<base>_<etiqueta>.tif` y se unen en `ruta_destino`, un solo .tif con las bandas en el
    orden de `bandas_serie` (NDVI_2017…, EVI_2017…), y se borran los parciales. Si no se pueden unir,
    quedan los parciales en la carpeta con el motivo en `ARCHIVO_MOTIVO` (y se devuelve la carpeta)."""
    carpeta = os.path.splitext(ruta_destino)[0]
    base = os.path.basename(carpeta)
    os.makedirs(carpeta, exist_ok=True)
    parciales, etiquetas = [], []
    for etiqueta, comp in _composiciones_serie(sol):
        bandas = [f"{i}_{etiqueta}" for i in sol.indices]
        imagen = comp.rename(bandas).clip(sol.aoi)
        if sol.archivos == "separados":
            descargar_imagen(imagen, sol.aoi, sol.scale, sol.crs, ruta_destino,
                             archivos="separados", bandas=bandas)
        else:
            ruta = os.path.join(carpeta, f"{base}_{etiqueta}.tif")
            descargar_imagen(imagen, sol.aoi, sol.scale, sol.crs, ruta)
            parciales.append(ruta)
            etiquetas.append(etiqueta)
    if sol.archivos == "separados":
        return carpeta
    orden = [(p, k) for k in range(len(sol.indices)) for p in range(len(parciales))]
    nombres = [f"{sol.indices[k]}_{etiquetas[p]}" for p, k in orden]
    try:
        apilar_tifs(parciales, ruta_destino, nombres, orden)
    except ApilarNoPosible as e:
        with open(os.path.join(carpeta, ARCHIVO_MOTIVO), "w", encoding="utf-8") as f:
            f.write(f"No se pudieron unir las imágenes en un solo GeoTIFF: {e}\n")
        return carpeta
    for ruta in parciales:
        os.remove(ruta)
    if not os.listdir(carpeta):
        os.rmdir(carpeta)
    return ruta_destino


def construir_imagen(sol: SolicitudEjecucion) -> ee.Image:
    """Pipeline [decisión #9]: mask → scale → index (por imagen) → reduce → select → clip.
    Con `sol.fuente == "elevacion"` despacha a `construir_imagen_elevacion`. Con comparación
    (`sol.es_comparacion`) arma el período antes y el después con el mismo pipeline y devuelve
    las bandas `X_antes`, `X_despues`, `dX` (`sol.bandas_salida`)."""
    if _elev.es_elevacion(sol.fuente):
        return construir_imagen_elevacion(sol)
    _validar_reduccion(sol)
    if sol.imagenes_serie:
        return construir_imagen_serie(sol)
    if sol.es_comparacion:
        antes = _imagen_periodo(replace(sol, fecha_inicio_2=None, fecha_fin_2=None), "antes")
        despues = _imagen_periodo(replace(sol, fecha_inicio=sol.fecha_inicio_2, fecha_fin=sol.fecha_fin_2,
                                          fecha_inicio_2=None, fecha_fin_2=None), "después")
        return _comparar(antes, despues, list(sol.indices)).clip(sol.aoi)
    return _imagen_periodo(sol).clip(sol.aoi)


def _reducer_tabla(indice: str) -> "ee.Reducer":
    """mean+min+max+stdDev+count sobre la misma entrada, renombrados a `<indice>_<sufijo>`."""
    r = ee.Reducer.mean()
    for nombre in _tabla.SALIDAS_REDUCER[1:]:
        r = r.combine(reducer2=getattr(ee.Reducer, nombre)(), outputPrefix="", sharedInputs=True)
    return r.setOutputs(_tabla.columnas_estadistica(indice))


def _tabla_orientacion(imagen: "ee.Image", tabla: "ee.FeatureCollection", escala: float) -> "ee.FeatureCollection":
    """Orientación por polígono: media circular (atan2 de las medias de sen y cos, grados 0-360),
    `orientacion_R` (longitud media del vector, 0-1) y `orientacion_n`. Media aritmética, desvío y
    mín/máx de un ángulo no tienen sentido (350° y 10° darían 180°). Igual que los scripts."""
    rad = imagen.select("orientacion").multiply(math.pi / 180)
    vec = ee.Image.cat([rad.sin().rename("orientacion_sen"), rad.cos().rename("orientacion_cos")])
    tabla = vec.reduceRegions(collection=tabla, reducer=ee.Reducer.mean(), scale=escala)
    tabla = imagen.select("orientacion").reduceRegions(
        collection=tabla, reducer=ee.Reducer.count().setOutputs(["orientacion_n"]), scale=escala)

    def circular(f):
        n = ee.Number(f.get("orientacion_n"))
        s = ee.Number(ee.Algorithms.If(n.gt(0), f.get("orientacion_sen"), 0))
        c = ee.Number(ee.Algorithms.If(n.gt(0), f.get("orientacion_cos"), 0))
        media = s.atan2(c).multiply(180 / math.pi).add(360).mod(360)
        return f.set({"orientacion_mean": ee.Algorithms.If(n.gt(0), media, None),
                      "orientacion_R": ee.Algorithms.If(n.gt(0), s.hypot(c), None)})

    return tabla.map(circular)


def tabla_poligonos(sol: SolicitudEjecucion, fc_geojson: dict) -> "ee.FeatureCollection":
    """Tabla por polígono (F9): un `reduceRegions` por índice encadenado sobre la FC (la salida
    de uno es la entrada del siguiente), `scale = sol.scale`, y `select` final sin geometría con
    el orden de `columnas_para`. Levanta `ColumnaTablaEnConflicto` antes de tocar GEE. No
    resuelve nada en el servidor: el llamador hace `getInfo` o exporta la colección."""
    columnas = _tabla.columnas_para(fc_geojson, sol.indices)
    imagen = construir_imagen(sol)
    tabla = ee.FeatureCollection(fc_geojson)
    for indice in sol.indices:
        if _tabla.es_circular(indice):
            tabla = _tabla_orientacion(imagen, tabla, sol.scale)
            continue
        tabla = imagen.select(indice).reduceRegions(
            collection=tabla, reducer=_reducer_tabla(indice), scale=sol.scale)
    return tabla.select(columnas, None, False)


def _reducer_zona(resumen: str) -> "ee.Reducer":
    if resumen == _rz.MEDIANA:
        return ee.Reducer.median(maxBuckets=_rz.MEDIANA_BUCKETS, minBucketWidth=_rz.MEDIANA_ANCHO_MIN)
    return ee.Reducer.mean()


def serie_periodo(col: "ee.ImageCollection", sol: SolicitudEjecucion, ini: str,
                  fin: str) -> tuple[int, dict[str, float | None], float | None]:
    """Un período de la serie temporal (F8) sobre la colección de `construir_coleccion`:
    filtra `[ini, fin)`, compone con `sol.reduccion` (fechas) y resume cada índice sobre el AOI con `sol.resumen_zona` (píxeles).
    Devuelve `(n_escenas, valores, pct_zona_con_dato)`. `n_escenas` cuenta las escenas que tocan
    la zona ANTES de la máscara de nubes; `pct_zona_con_dato` (0-100) = píxeles válidos de la
    composición (reducer `count` del primer índice) / píxeles de la zona (`count` de una imagen
    constante recortada al AOI), a la misma escala: con la máscara de nubes el valor de un mes
    nublado puede salir de un 5 % de la zona. `size`, valores y conteos se resuelven en UN solo
    `getInfo`. Sin imágenes no reduce (`ee.Algorithms.If` server-side): valores y pct son None;
    una clave ausente en `reduceRegion` (todo enmascarado) también es None."""
    _validar_reduccion(sol)
    sub = col.filterDate(ini, fin)
    n = sub.size()
    comp = _REDUCTORES[sol.reduccion](sub).select(list(sol.indices))
    kw = dict(geometry=sol.aoi, scale=sol.scale, maxPixels=1e9, tileScale=TILE_SCALE_SERIE)
    valores = comp.reduceRegion(reducer=_reducer_zona(sol.resumen_zona), **kw)
    validos = comp.select(sol.indices[0]).reduceRegion(reducer=ee.Reducer.count(), **kw)
    total = ee.Image.constant(1).clip(sol.aoi).reduceRegion(reducer=ee.Reducer.count(), **kw)
    datos = ee.Dictionary({"valores": valores, "validos": validos, "total": total})
    res = ee.Dictionary({"n": n, "datos": ee.Algorithms.If(n.gt(0), datos, ee.Dictionary({}))}
                        ).getInfo()
    n_escenas = int(res.get("n") or 0)
    datos = res.get("datos") or {}
    valores = datos.get("valores") or {}
    valores_py = {i: (valores.get(i) if n_escenas else None) for i in sol.indices}
    return n_escenas, valores_py, _pct_zona_con_dato(
        n_escenas, (datos.get("validos") or {}).get(sol.indices[0]),
        next(iter((datos.get("total") or {}).values()), None))


def _pct_zona_con_dato(n_escenas: int, validos, total) -> float | None:
    """% de la zona con dato válido, acotado a [0, 100]; None sin escenas o sin píxeles de zona."""
    if not n_escenas or not total:
        return None
    return round(max(0.0, min(100.0, 100.0 * float(validos or 0) / float(total))), 1)


def contar_imagenes(sol: SolicitudEjecucion, umbral: int) -> tuple[int, int | None]:
    """(total, con_pocas_nubes) de escenas en bounds+fechas, en UNA sola ida a GEE.
    Ignora `sol.max_nubes_pct`: `umbral` es el X de "< X % nubes". Sin propiedad de
    nubes en el sensor (MODIS) el segundo valor es None."""
    col = _coleccion_base(sol)
    partes = {"total": col.size()}
    if sol.propiedad_nubes:
        partes["pocas"] = col.filter(ee.Filter.lt(sol.propiedad_nubes, umbral)).size()
    res = ee.Dictionary(partes).getInfo()
    return int(res["total"]), (int(res["pocas"]) if "pocas" in res else None)


# Alias público: F3b (mapa interactivo, getMapId) y F4 (export a Drive) solo
# necesitan la ee.Image ya compuesta, no la descarga a disco. `construir_imagen`
# se mantiene como nombre interno; `imagen_indice` es el punto de entrada estable
# para consumidores fuera de este módulo.
imagen_indice = construir_imagen


def verificar_banda_presente(imagen: ee.Image, bandas_esperadas: list[str]) -> None:
    """Convierte el fallo silencioso de eemont [HALLAZGO-2.3] en error ruidoso.
    Un solo `getInfo` para todas las bandas; el mensaje nombra todas las faltantes."""
    bandas = imagen.bandNames().getInfo()
    faltantes = [b for b in bandas_esperadas if b not in bandas]
    if faltantes:
        nombres = ", ".join(f"'{b}'" for b in faltantes)
        raise BandaAusente(
            f"{'El índice' if len(faltantes) == 1 else 'Los índices'} {nombres} no "
            f"{'está' if len(faltantes) == 1 else 'están'} en la imagen (bandas presentes: {bandas}). "
            "Probable incompatibilidad índice+sensor que el pre-chequeo del catálogo debió filtrar."
        )


def ejecutar_a_disco(sol: SolicitudEjecucion, ruta_destino: str) -> str:
    """Corre la receta y baja el .tif (o, con `archivos="separados"`, una carpeta con un .tif por
    banda). Pre-chequea tamaño (F1) y banda presente."""
    serie = sol.imagenes_serie and not _elev.es_elevacion(sol.fuente)
    if serie:
        _validar_reduccion(sol)
        n_bandas = len(sol.indices)          # cada descarga es un período
    else:
        imagen = construir_imagen(sol)
        verificar_banda_presente(imagen, sol.bandas_salida)  # [decisión #6]
        n_bandas = len(sol.bandas_salida)

    # Pre-chequeo proactivo de tamaño [decisión #4 / HALLAZGO-1.4].
    # estimador.estimar_tamano_descarga es dominio puro (F1) y NO acepta ee.Geometry:
    # resolvemos el bbox lon/lat client-side (.bounds().getInfo()) ANTES de llamarlo.
    coords = sol.aoi.bounds().getInfo()["coordinates"][0]
    lons = [p[0] for p in coords]
    lats = [p[1] for p in coords]
    bbox_lonlat = (min(lons), min(lats), max(lons), max(lats))
    est = estimador.estimar_tamano_descarga(
        bbox_lonlat=bbox_lonlat, escala_m=sol.scale, n_bandas=n_bandas, dtype="float32"
    )
    if est.excede:
        raise DescargaExcedeLimite(
            f"La descarga estimada excede el límite (32MB/10000px): "
            f"{est.ancho_px}x{est.alto_px}px ≈ {est.bytes_estimados} bytes "
            f"(excede_bytes={est.excede_bytes}, excede_lado={est.excede_lado}). "
            "Usá el export a Google Drive (Salida: Drive / Cloud) o subí `scale` / achicá la zona de estudio."
        )

    if serie:
        return _descargar_serie_por_periodo(sol, ruta_destino)
    return descargar_imagen(imagen, sol.aoi, sol.scale, sol.crs, ruta_destino,
                            archivos=sol.archivos, bandas=sol.bandas_salida)
