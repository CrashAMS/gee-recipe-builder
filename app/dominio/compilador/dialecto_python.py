"""Receta -> script Python (earthengine-api + eemont), renderizando el plan neutral."""
from app.dominio import resumen_zona as _rz
from app.dominio.catalogo import elevacion as _elev
from app.dominio.receta import Receta
from app.dominio.receta import Salida as DestinoSalida
from app.dominio.compilador.base import geojson_py, orientacion_py, reducer_tabla_py, reductor
from app.dominio.tabla_poligonos import es_circular
from app.dominio.compilador import comentarios as _c
from app.dominio.compilador import mascara_extra as _mx
from app.dominio.catalogo.sensores import PERFILES
from app.dominio.catalogo.propios import comentario_expresion, descomponer, kwargs_eemont
from app.dominio.compilador.plan import (
    PlanCompilacion, Segmento, Serie, Tabla, TipoPaso, construir_plan, unir,
    verificar_tipos)


def _params_kwargs(parametros) -> str:
    return "".join(f", {k}={v}" for k, v in kwargs_eemont(parametros).items())


def _mascara_y_escala(plan: PlanCompilacion, sangria: str) -> list[str]:
    """Máscara de nubes (eemont) + máscara de calidad adicional (nieve, nube dilatada, campos de
    2 bits de MODIS: ver mascara_extra) + escala. Sin máscara adicional, la línea encadenada de siempre."""
    mascara = plan.paso(TipoPaso.MASCARA)
    titulo = f"{sangria}# {_c.BLOQUES['mascara'] + ' ' if mascara else ''}{_c.BLOQUES['escala']}"
    extra = _mx.lineas_python(plan.paso(TipoPaso.FUENTE).coleccion, sangria) if mascara else []
    if not extra:
        return [titulo, f"{sangria}col = col." + ("maskClouds()." if mascara else "") + "scaleAndOffset()"]
    return [titulo, f"{sangria}col = col.maskClouds()",
            f"{sangria}# Qué saca esta máscara: {_c.texto_mascara(plan)}",
            *extra, f"{sangria}col = col.scaleAndOffset()"]


def _indices(plan: PlanCompilacion, sangria: str) -> list[str]:
    """Una llamada con los índices comunes, una por índice de parámetro propio (SAVI.L) y la
    expresión de los de fórmula propia (kNDVI = tanh(NDVI²)); ver catalogo/propios."""
    ind = plan.paso(TipoPaso.INDICES)
    d = descomponer(ind.nombres, ind.parametros, plan.paso(TipoPaso.FUENTE).coleccion)
    lineas = [f"{sangria}# {_c.BLOQUES['indices']}"]
    if d.comunes:
        nombres = ", ".join(repr(n) for n in d.comunes)
        lineas.append(f"{sangria}col = col.spectralIndices([{nombres}]{_params_kwargs(d.params_comunes)})")
    for i, kw in d.propios:
        lineas.append(f"{sangria}col = col.spectralIndices([{i!r}]{_params_kwargs(kw)})")
    bandas = PERFILES[plan.paso(TipoPaso.FUENTE).coleccion].bandas
    for i, expr, simbolos in d.expresiones:
        mapa = ", ".join(f"{s!r}: img.select({bandas[s]!r})" for s in simbolos)
        lineas += [f"{sangria}# {i}: {comentario_expresion(i)}",
                   f"{sangria}col = col.map(lambda img: img.addBands(",
                   f"{sangria}    img.expression({expr!r}, {{{mapa}}}).rename({i!r})))"]
    return lineas


# Tipos que este renderer sabe emitir (lista explícita: un TipoPaso nuevo falla ruidoso).
_RENDERIZA = frozenset({
    TipoPaso.FUENTE, TipoPaso.FILTRO_FECHAS, TipoPaso.FILTRO_NUBES, TipoPaso.MASCARA,
    TipoPaso.ESCALA, TipoPaso.INDICES, TipoPaso.REDUCTOR, TipoPaso.SALIDA, TipoPaso.SERIE,
    TipoPaso.TABLA, TipoPaso.TERRENO, TipoPaso.DIFERENCIA})


def _banda(bandas: tuple[str, ...]) -> str:
    """Un índice -> select('X') (texto previo a F6b); varios -> select([...]) en orden."""
    if len(bandas) == 1:
        return f"img.select({bandas[0]!r})"
    return f"img.select({list(bandas)!r})"


def _encabezado(plan: PlanCompilacion) -> list[str]:
    """Cómo instalar, autenticar e inicializar + resumen de la receta."""
    eemont = _c.usa_eemont(plan)
    lineas = ["# Generado con GEE Recipe Builder.",
              *[f"# {l}" for l in _c.resumen(plan)],
              "#",
              "# Antes de correrlo, una sola vez:",
              f"#   pip install earthengine-api{' eemont' if eemont else ''}",
              "#   descomentá ee.Authenticate() la primera vez (abre el navegador para iniciar sesión)",
              "# Necesitás un proyecto de Google Cloud con la API de Earth Engine habilitada",
              "# (https://console.cloud.google.com/earth-engine); su ID va en ee.Initialize.",
              "import ee, eemont" if eemont else "import ee",
              "",
              "# ee.Authenticate()  # descomentala solo la primera vez",
              "ee.Initialize(project=\"TU-PROYECTO-DE-CLOUD\")  # reemplazá por el ID de tu proyecto de Cloud",
              ""]
    return lineas


_VER_MAPA = ["# Para ver el resultado en un mapa (opcional): pip install geemap, y luego",
             "#   import geemap; m = geemap.Map(); m.centerObject(aoi); m.addLayer({capa}, {{}}, {nombre!r}); m"]


def _ver_mapa(banda: str, mapa: bool = True) -> list[str]:
    codigo = _VER_MAPA[1].format(capa=f"img.select({banda!r})", nombre=banda)
    if mapa:
        return [_VER_MAPA[0], codigo]
    # Apagado: nota de cuota + el mismo bloque; al sacar las `#` queda código sin sangría.
    return ["# " + _c.NOTA_MAPA_APAGADO.format(marca="#"), _VER_MAPA[0],
            "#" + codigo[1:].lstrip()]


def _exportar(imagen: str, bandas: tuple[str, ...], tipo: DestinoSalida, escala: int, descripcion: str,
              archivos: str) -> list[str]:
    """Descarga directa o export a Drive de `imagen` (con `bandas`). Un archivo multibanda (stack) o,
    con `archivos="separados"`, un bucle con un link / un export por banda. Preview: sin líneas."""
    sep = archivos == "separados" and len(bandas) > 1
    todo = imagen if imagen == "stack" else _banda(bandas)
    if tipo is DestinoSalida.DESCARGA and not sep:
        return ["# Salida: link de descarga directa (GeoTIFF, hasta ~32 MB); pegalo en el navegador.",
                f"url = {todo}.getDownloadURL("
                f"{{'scale': {escala}, 'region': aoi, 'format': 'GEO_TIFF'}})",
                "print(url)"]
    if tipo is DestinoSalida.DESCARGA:
        return ["# Salida: un link de descarga por banda (un GeoTIFF por banda, cada uno hasta ~32 MB).",
                f"for b in {list(bandas)!r}:",
                f"    print(b, {imagen}.select(b).getDownloadURL("
                f"{{'scale': {escala}, 'region': aoi, 'format': 'GEO_TIFF'}}))"]
    if tipo is DestinoSalida.DRIVE and not sep:
        return ["# Salida: exportación a Google Drive; el avance se ve en https://code.earthengine.google.com (Tasks).",
                f"task = ee.batch.Export.image.toDrive("
                f"image={todo}, region=aoi, scale={escala}, description={descripcion!r})",
                "task.start()"]
    if tipo is DestinoSalida.DRIVE:
        return ["# Salida: una exportación a Google Drive por banda (un GeoTIFF por banda); el avance se ve en",
                "# https://code.earthengine.google.com (Tasks).",
                f"for b in {list(bandas)!r}:",
                f"    task = ee.batch.Export.image.toDrive("
                f"image={imagen}.select(b), region=aoi, scale={escala}, description={descripcion!r} + '_' + b)",
                "    task.start()"]
    return []


def _cola_salida(plan: PlanCompilacion) -> list[str]:
    s = plan.paso(TipoPaso.SALIDA)
    dif = plan.paso(TipoPaso.DIFERENCIA)
    primera = f"d{dif.indices[0]}" if dif else s.bandas[0]    # comparación: se muestra la diferencia
    ver = _ver_mapa(primera, plan.mapa)
    if s.tipo is DestinoSalida.PREVIEW:
        # Preview muestra solo el primer índice (F7 decide qué banda previsualizar).
        return [f"# Salida: vista previa. {_banda((primera,))}.getMapId(vis_params) -> tile URL", ""] + ver
    return _exportar("img", s.bandas, s.tipo, s.escala_m, s.descripcion, s.archivos) + [""] + ver


def _serie(s: Serie) -> list[str]:
    """Serie temporal (F8): períodos literales del generador -> FeatureCollection con las
    columnas del CSV de la app (`periodo_inicio`, `periodo_fin`, `<indice>_<resumen>`, `n_escenas`, `pct_zona_con_dato`)."""
    lineas = [f"# {_c.comentario_serie(s.resumen)}", "periodos = ["] + [f"    ({ini!r}, {fin!r})," for ini, fin in s.periodos] + ["]", ""]
    bandas = list(s.indices)
    lineas += [
        "",
        "def fila(ini, fin):",
        "    sub = col.filterDate(ini, fin)",
        "    n = sub.size()",
        f"    comp = sub.{reductor(s.reductor)}.select({bandas!r})",
        f"    kw = dict(geometry=aoi, scale={s.escala_m}, maxPixels=1e9, tileScale=4)",
        f"    # {_c.comentario_cobertura(s.resumen)}",
        "    datos = ee.Dictionary(ee.Algorithms.If(n.gt(0), ee.Dictionary({",
        f"        'valores': comp.reduceRegion(reducer={_rz.reducer_py(s.resumen)}, **kw),",
        f"        'validos': comp.select({s.indices[0]!r}).reduceRegion(reducer=ee.Reducer.count(), **kw),",
        "        'total': ee.Image.constant(1).clip(aoi).reduceRegion(reducer=ee.Reducer.count(), **kw),",
        "    }), {}))",
        "    valores = ee.Dictionary(datos.get('valores', {}))",
        f"    validos = ee.Number(ee.Dictionary(datos.get('validos', {{}})).get({s.indices[0]!r}, 0))",
        "    total = ee.Number(ee.Dictionary(datos.get('total', {})).get('constant', 0))",
        "    props = {'periodo_inicio': ini, 'periodo_fin': fin}",
    ]
    for i in s.indices:
        lineas.append(f"    props[{f'{i}_{s.resumen}'!r}] = ee.Algorithms.If("
                      f"valores.contains({i!r}), valores.get({i!r}), None)")
    lineas += [
        "    props['n_escenas'] = n   # escenas que tocan la zona, antes de la máscara de nubes",
        "    props['pct_zona_con_dato'] = ee.Algorithms.If(total.gt(0), "
        "validos.divide(total).multiply(1000).round().divide(10), None)",
        "    return ee.Feature(None, props)",
        "",
        "",
        "serie = ee.FeatureCollection([fila(ini, fin) for ini, fin in periodos])",
        "print(serie.getInfo())",
    ]
    if s.bandas:
        lineas += _imagenes_serie(s)
    return lineas


def _imagenes_serie(s: Serie) -> list[str]:
    """Serie con imágenes: la composición de cada período, una banda por índice y período
    (`<INDICE>_<etiqueta>`) en un solo stack, y su salida (descarga / Drive; stack o una por banda)."""
    lineas = ["",
              "# Imágenes de cada período: una banda por índice y período (nombre <INDICE>_<etiqueta>), todas en un",
              "# solo stack. Un período sin imágenes queda con la banda enmascarada.",
              f"etiquetas = {list(s.etiquetas)!r}",
              f"indices = {list(s.indices)!r}",
              f"vacia = ee.Image.constant({[0] * len(s.indices)}).rename(indices).selfMask()",
              "bandas_periodo = []",
              "for ind in indices:",
              "    for (ini, fin), etiqueta in zip(periodos, etiquetas):",
              "        sub = col.filterDate(ini, fin)",
              f"        comp = ee.Image(ee.Algorithms.If(sub.size().gt(0), sub.{reductor(s.reductor)}.select(indices), vacia)).toFloat()  # float: la banda vacía es entera y GEE no mezcla tipos en un GeoTIFF",
              "        bandas_periodo.append(comp.select(ind).rename(f'{ind}_{etiqueta}'))",
              "stack = ee.Image.cat(bandas_periodo).clip(aoi)"]
    return lineas + _exportar("stack", s.bandas, s.salida, s.escala_m, s.descripcion, s.archivos)


def _tabla(t: Tabla) -> list[str]:
    """Tabla por polígono (F9): un `reduceRegions` por índice encadenado sobre la FC, `select`
    sin geometría y cierre según rama (local: print · drive: Export.table.toDrive)."""
    columnas = list(t.columnas)
    lineas = [f"# {_c.BLOQUES['tabla']}",
              f"poligonos = ee.FeatureCollection({geojson_py(t.poligonos)})", "tabla = poligonos"]
    for i in t.indices:
        if es_circular(i):
            lineas += [f"# {_c.COMENTARIO_ORIENTACION}"] + orientacion_py(t.escala_m)
            continue
        r = reducer_tabla_py(i)
        lineas += [f"tabla = img.select({i!r}).reduceRegions(",
                   "    collection=tabla,",
                   f"    reducer=({r[0]}"]
        lineas += [f"    {x}" for x in r[1:-1]]
        lineas += [f"    {r[-1]}),", f"    scale={t.escala_m})"]
    lineas.append(f"tabla = tabla.select({columnas!r}, None, False)")
    if t.rama == "local":
        lineas += ["# Salida: la tabla se imprime en pantalla.", "print(tabla.getInfo())"]
    else:
        lineas += ["# Salida: exporta un CSV a Google Drive (avance en https://code.earthengine.google.com, Tasks).",
                   f"task = ee.batch.Export.table.toDrive(collection=tabla, description={t.descripcion!r}, "
                   f"fileFormat='CSV', selectors={columnas!r})",
                   "task.start()"]
    return lineas


def _segmentos_elevacion(plan: PlanCompilacion) -> list[Segmento]:
    """Elevación: DEM -> ee.Terrain.products -> bandas en español -> clip; cola como el resto."""
    fuente = plan.paso(TipoPaso.FUENTE)
    terreno = plan.paso(TipoPaso.TERRENO)
    dem = _elev.DEMS[terreno.dem]
    lineas = [f"# {_c.comentario_aoi(fuente.geometria)}", f"aoi = ee.Geometry({geojson_py(fuente.geometria)})"]
    if dem.es_coleccion:
        lineas += [f"# {dem.rotulo}: mosaico de tiles sobre la zona de estudio",
                   f"tiles = ee.ImageCollection({dem.id_gee!r})",
                   f"dem = (tiles.filterBounds(aoi).select({dem.banda!r}).mosaic()",
                   f"       .setDefaultProjection(tiles.first().select({dem.banda!r}).projection()))"]
    else:
        lineas += [f"# {dem.rotulo}", f"dem = ee.Image({dem.id_gee!r}).select({dem.banda!r})"]
    lineas.append("dem = dem.rename('elevation')")
    cuerpo = [
        "# Derivados de terreno (ee.Terrain), con nombres de banda en español. Para otro derivado,",
        "# editá la lista de bandas de select.",
        "terreno = (ee.Terrain.products(dem)",
        f"           .select({list(_elev.BANDAS_TERRAIN)!r}, {list(_elev.BANDAS_DERIVADOS)!r}))",
        f"img = terreno.select({list(terreno.derivados)!r}).clip(aoi)"]
    if "orientacion" in terreno.derivados:
        cuerpo.insert(4, f"# {_c.COMENTARIO_ORIENTACION_PLANA}")
        cuerpo.insert(5, "terreno = terreno.addBands(terreno.select('orientacion').updateMask("
                         f"terreno.select('pendiente').gte({_elev.PENDIENTE_MIN_ORIENTACION})), None, True)")
    segs: list[Segmento] = [((), _encabezado(plan)),
                            ((TipoPaso.FUENTE,), lineas), ((TipoPaso.TERRENO,), cuerpo)]
    tabla = plan.paso(TipoPaso.TABLA)
    segs.append(((TipoPaso.TABLA,), _tabla(tabla)) if tabla
                else ((TipoPaso.SALIDA,), _cola_salida(plan)))
    return segs


def _segmentos_comparacion(plan: PlanCompilacion) -> list[Segmento]:
    """Comparación antes/después: `armar_periodo(inicio, fin)` arma la imagen de un período
    (fechas → nubes → máscara → escala → índices → composición) y se llama dos veces; después se
    concatenan X_antes, X_despues y dX por índice."""
    fuente = plan.paso(TipoPaso.FUENTE)
    fechas = plan.paso(TipoPaso.FILTRO_FECHAS)
    nubes = plan.paso(TipoPaso.FILTRO_NUBES)
    mascara = plan.paso(TipoPaso.MASCARA)
    indices = plan.paso(TipoPaso.INDICES)
    dif = plan.paso(TipoPaso.DIFERENCIA)
    segs: list[Segmento] = [((), _encabezado(plan))]
    segs.append(((TipoPaso.FUENTE,),
                 [f"# {_c.comentario_aoi(fuente.geometria)}",
                  f"aoi = ee.Geometry({geojson_py(fuente.geometria)})",
                  "# Colección de imágenes de la zona. Las fechas se filtran dentro de armar_periodo, una vez por período.",
                  f"base = (ee.ImageCollection({fuente.coleccion!r})",
                  "        .filterBounds(aoi))",
                  "",
                  f"# {_c.BLOQUES['periodo']}"]))
    filtro = ["def armar_periodo(inicio, fin):",
              "    col = base.filterDate(inicio, fin)  # para otro período, cambiá las fechas de las dos llamadas de más abajo"]
    if nubes:
        filtro.append(f"    col = col.filter(ee.Filter.lt({nubes.propiedad!r}, {nubes.umbral}))  # {_c.BLOQUES['nubes']}")
    filtro += ["    n = col.size().getInfo()",
               "    print('Imágenes entre', inicio, 'y', fin, ':', n)",
               "    if n == 0:",
               "        raise ValueError(f'No hay imágenes entre {inicio} y {fin}: ampliá las fechas, la zona "
               "o el umbral de nubes.')"]
    segs.append(((TipoPaso.FILTRO_FECHAS,) + ((TipoPaso.FILTRO_NUBES,) if nubes else ()), filtro))
    tipos_me = ((TipoPaso.MASCARA,) if mascara else ()) + (TipoPaso.ESCALA,)
    segs.append((tipos_me, _mascara_y_escala(plan, "    ")))
    segs.append(((TipoPaso.INDICES,), _indices(plan, "    ")))
    red = plan.paso(TipoPaso.REDUCTOR)
    segs.append(((TipoPaso.REDUCTOR,),
                 [f"    # {_c.texto_composicion(plan)}",
                  f"    return col.{reductor(red.composicion)}.clip(aoi)", "",
                  f"# Período antes: {fechas.inicio} al {fechas.fin} (la fecha final no se incluye).",
                  f"antes = armar_periodo({fechas.inicio!r}, {fechas.fin!r})",
                  f"# Período después: {fechas.inicio_2} al {fechas.fin_2}.",
                  f"despues = armar_periodo({fechas.inicio_2!r}, {fechas.fin_2!r})"]))
    lineas = ["", f"# {_c.BLOQUES['diferencia']}"]
    lineas += [f"# {_c.texto_diferencia(i, a)}" for i, a in zip(dif.indices, dif.antes_menos_despues)]
    lineas.append("img = ee.Image.cat([")
    for i, a in zip(dif.indices, dif.antes_menos_despues):
        resta = (f"antes.select({i!r}).subtract(despues.select({i!r}))" if a
                 else f"despues.select({i!r}).subtract(antes.select({i!r}))")
        lineas += [f"    antes.select({i!r}).rename({i + '_antes'!r}),",
                   f"    despues.select({i!r}).rename({i + '_despues'!r}),",
                   f"    {resta}.rename({'d' + i!r}),"]
    lineas.append("])")
    segs.append(((TipoPaso.DIFERENCIA,), lineas))
    segs.append(((TipoPaso.SALIDA,), _cola_salida(plan)))
    return segs


def segmentos(plan: PlanCompilacion) -> list[Segmento]:
    verificar_tipos(plan, _RENDERIZA)
    if plan.paso(TipoPaso.TERRENO):
        return _segmentos_elevacion(plan)
    if plan.paso(TipoPaso.DIFERENCIA):
        return _segmentos_comparacion(plan)
    fuente = plan.paso(TipoPaso.FUENTE)
    fechas = plan.paso(TipoPaso.FILTRO_FECHAS)
    nubes = plan.paso(TipoPaso.FILTRO_NUBES)
    mascara = plan.paso(TipoPaso.MASCARA)
    indices = plan.paso(TipoPaso.INDICES)
    segs: list[Segmento] = [((), _encabezado(plan))]

    # Fuente + fechas + nubes son una sola cadena: el cierre `)` va en el último filtro.
    filtro_fecha = f"       .filterDate({fechas.inicio!r}, {fechas.fin!r})"
    cadena = [f"# {_c.comentario_aoi(fuente.geometria)}",
              f"aoi = ee.Geometry({geojson_py(fuente.geometria)})",
              f"# {_c.BLOQUES['coleccion']}",
              f"col = (ee.ImageCollection({fuente.coleccion!r})",
              "       .filterBounds(aoi)"]
    if nubes:
        cadena += [filtro_fecha, f"       # {_c.BLOQUES['nubes']}",
                   f"       .filter(ee.Filter.lt({nubes.propiedad!r}, {nubes.umbral})))"]
        segs.append(((TipoPaso.FUENTE, TipoPaso.FILTRO_FECHAS, TipoPaso.FILTRO_NUBES), cadena))
    else:
        cadena.append(filtro_fecha + ")")
        segs.append(((TipoPaso.FUENTE, TipoPaso.FILTRO_FECHAS), cadena))

    # eemont encadena máscara y escala en una línea.
    tipos_me = ((TipoPaso.MASCARA,) if mascara else ()) + (TipoPaso.ESCALA,)
    segs.append((tipos_me, _mascara_y_escala(plan, "")))
    segs.append(((TipoPaso.INDICES,), _indices(plan, "")))
    serie = plan.paso(TipoPaso.SERIE)
    if serie:
        segs.append(((TipoPaso.SERIE,), _serie(serie)))
        return segs
    segs.append(((TipoPaso.REDUCTOR,),
                 [f"# {_c.texto_composicion(plan)}",
                  f"img = col.{reductor(plan.paso(TipoPaso.REDUCTOR).composicion)}.clip(aoi)"]))
    tabla = plan.paso(TipoPaso.TABLA)
    if tabla:
        segs.append(((TipoPaso.TABLA,), _tabla(tabla)))
        return segs
    segs.append(((TipoPaso.SALIDA,), _cola_salida(plan)))
    return segs


def compilar(r: Receta, mapa: bool = True) -> str:
    """`mapa=False` (vista previa apagada en la app): el bloque geemap lleva la nota de cuota."""
    return unir(segmentos(construir_plan(r, mapa)))
