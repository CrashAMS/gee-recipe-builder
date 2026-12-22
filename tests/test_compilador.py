import pytest
from app.dominio.catalogo.sensores import PERFILES, sensores_con_mascara
from app.dominio.receta import Receta, Composicion, Salida
from app.dominio.compilador import dialecto_python, dialecto_js
from app.dominio.compilador.dialecto_js import MASCARA_JS, ESCALA_JS
from app.dominio.errores import MascaraNoDisponibleJS
from tests.conftest import check_golden

_AOI = {"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.4, -34.6],
        [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]}


def _receta(**kw):
    base = dict(sensor="COPERNICUS/S2_SR_HARMONIZED", indices=["NDVI"], geometria=_AOI,
                fecha_inicio="2023-01-01", fecha_fin="2023-12-31", mascara_nubes=True,
                composicion=Composicion.MEDIANA, salida=Salida.DESCARGA, escala=10)
    base.update(kw)
    return Receta(**base)


def test_golden_ndvi_s2_descarga():
    r = _receta()
    check_golden("ndvi_s2_descarga.py", dialecto_python.compilar(r))
    check_golden("ndvi_s2_descarga.js", dialecto_js.compilar(r))


def test_golden_evi_s2_drive_con_params():
    r = _receta(indices=["EVI"], salida=Salida.DRIVE, parametros={"g": 2.5, "L": 1.0})
    check_golden("evi_s2_drive.py", dialecto_python.compilar(r))
    check_golden("evi_s2_drive.js", dialecto_js.compilar(r))


def test_golden_kndvi_s2_preview():
    r = _receta(indices=["kNDVI"], salida=Salida.PREVIEW, mascara_nubes=False)
    check_golden("kndvi_s2_preview.py", dialecto_python.compilar(r))
    check_golden("kndvi_s2_preview.js", dialecto_js.compilar(r))


def test_golden_sin_mascara():
    r = _receta(mascara_nubes=False)
    check_golden("ndvi_s2_sinmascara.py", dialecto_python.compilar(r))


def test_js_mascara_no_disponible_levanta():
    # sensor sin snippet en MASCARA_JS + máscara pedida -> error explícito, no silencioso
    r = _receta(sensor="MODIS/061/MCD43A4", indices=["NDVI"], mascara_nubes=True)
    with pytest.raises(MascaraNoDisponibleJS):
        dialecto_js.compilar(r)


# --- FIX-1/FIX-2 (paridad dura JS): cobertura de escalado + máscara para las
# familias agregadas (Landsat C1 SR, Landsat C2 L2, MODIS GA/Q1/GQ). ---

def test_golden_ndvi_landsat_c1sr_l8():
    # LC08 C1 SR: máscara "L8" (pixel_qa bit5+bit3), sin escala (ee_extra no
    # tiene entrada de scale/offset para C1 SR -> scaleAndOffset() es no-op).
    r = _receta(sensor="LANDSAT/LC08/C01/T1_SR", indices=["NDVI"])
    check_golden("ndvi_l8c1sr_descarga.js", dialecto_js.compilar(r))


def test_golden_ndvi_landsat_c1sr_l457():
    # LE07 C1 SR: máscara "L457" (bit5 AND bit7, OR bit3, + mask() propia).
    r = _receta(sensor="LANDSAT/LE07/C01/T1_SR", indices=["NDVI"])
    check_golden("ndvi_l7c1sr_descarga.js", dialecto_js.compilar(r))


def test_golden_ndvi_landsat_c2_l2():
    # LC08 C2 L2: máscara QA_PIXEL bits 2/3/4 + escala SR_B*/ST_B10.
    r = _receta(sensor="LANDSAT/LC08/C02/T1_L2", indices=["NDVI"])
    check_golden("ndvi_l8c2l2_descarga.js", dialecto_js.compilar(r))


def test_golden_ndvi_modis_ga():
    # MOD09GA: máscara "state_1km" + escala sur_refl_b*.
    r = _receta(sensor="MODIS/061/MOD09GA", indices=["NDVI"])
    check_golden("ndvi_modisga_descarga.js", dialecto_js.compilar(r))


def test_golden_ndvi_modis_q1():
    # MOD09Q1: misma lógica de bits que GA pero banda "State".
    r = _receta(sensor="MODIS/061/MOD09Q1", indices=["NDVI"])
    check_golden("ndvi_modisq1_descarga.js", dialecto_js.compilar(r))


def test_golden_ndvi_modis_gq_sin_mascara():
    # MOD09GQ no soporta máscara (fuera de _CON_MASCARA) pero sí escala.
    r = _receta(sensor="MODIS/061/MOD09GQ", indices=["NDVI"], mascara_nubes=False)
    check_golden("ndvi_modisgq_sinmascara.js", dialecto_js.compilar(r))


def test_mascara_js_cubre_todos_los_sensores_con_mascara():
    # Todo collection ID con soporta_mascara=True (32) tiene entrada en MASCARA_JS.
    assert sensores_con_mascara() <= MASCARA_JS.keys()
    assert len(sensores_con_mascara()) == 32


def test_escala_js_tiene_decision_explicita_para_todo_el_catalogo():
    # Todo ID del catálogo (40) tiene una decisión de escala explícita: nombre
    # de función JS, o `None` transcripto a mano ("sin escala", ver docstring).
    assert set(ESCALA_JS.keys()) == set(PERFILES.keys())


# --- F4: filtro de nubes por escena (max_nubes_pct) ---

def test_golden_ndvi_s2_nubes():
    r = _receta(max_nubes_pct=20)
    check_golden("ndvi_s2_nubes.js", dialecto_js.compilar(r))
    check_golden("ndvi_s2_nubes.py", dialecto_python.compilar(r))


def test_golden_ndvi_l8c2l2_nubes():
    r = _receta(sensor="LANDSAT/LC08/C02/T1_L2", max_nubes_pct=30)
    check_golden("ndvi_l8c2l2_nubes.js", dialecto_js.compilar(r))
    check_golden("ndvi_l8c2l2_nubes.py", dialecto_python.compilar(r))


@pytest.mark.parametrize("dialecto,marca_mascara", [
    (dialecto_js, "col = maskS2clouds(col);"), (dialecto_python, "col = col.maskClouds()")])
def test_filtro_nubes_va_tras_filterdate_y_antes_de_la_mascara(dialecto, marca_mascara):
    s = dialecto.compilar(_receta(max_nubes_pct=20))
    i_fecha = s.index(".filterDate")
    i_filtro = s.index("ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', 20)")
    i_mascara = s.index(marca_mascara)
    assert i_fecha < i_filtro < i_mascara


@pytest.mark.parametrize("dialecto", [dialecto_js, dialecto_python])
def test_modis_con_umbral_levanta_filtro_nubes_no_disponible(dialecto):
    from app.dominio.errores import FiltroNubesNoDisponible
    with pytest.raises(FiltroNubesNoDisponible):
        dialecto.compilar(_receta(sensor="MODIS/061/MOD09GA", max_nubes_pct=20))


def test_sin_umbral_no_aparece_filtro_de_nubes():
    for d in (dialecto_js, dialecto_python):
        assert "ee.Filter.lt" not in d.compilar(_receta())


# --- F6b: multi-índice (un GeoTIFF multibanda) y producto ---

_MULTI = dict(indices=["NDVI", "EVI", "NDWI"], parametros={"g": 2.6})


def test_golden_multi_s2_descarga():
    r = _receta(**_MULTI)
    check_golden("multi_s2_descarga.js", dialecto_js.compilar(r))
    check_golden("multi_s2_descarga.py", dialecto_python.compilar(r))


def test_golden_multi_s2_drive():
    r = _receta(salida=Salida.DRIVE, **_MULTI)
    check_golden("multi_s2_drive.js", dialecto_js.compilar(r))
    check_golden("multi_s2_drive.py", dialecto_python.compilar(r))


def test_multi_select_lista_en_orden_y_description_compuesta():
    r = _receta(salida=Salida.DRIVE, **_MULTI)
    js, py = dialecto_js.compilar(r), dialecto_python.compilar(r)
    assert "img.select(['NDVI', 'EVI', 'NDWI'])" in js and "description: 'NDVI-EVI-NDWI'" in js
    assert "img.select(['NDVI', 'EVI', 'NDWI'])" in py and "description='NDVI-EVI-NDWI'" in py
    assert "spectralIndices(['NDVI', 'EVI', 'NDWI'], G=2.6)" in py


def test_multi_preview_muestra_solo_el_primer_indice():
    r = _receta(salida=Salida.PREVIEW, **_MULTI)
    js = dialecto_js.compilar(r)
    assert "Map.addLayer(img.select('NDVI'), {min: 0, max: 1, palette: [" in js and "'NDVI');" in js
    assert "Map.addLayer(img.select('EVI')" not in js and "Map.centerObject(aoi);" in js
    assert "img.select('NDVI').getMapId" in dialecto_python.compilar(r)


# --- F9: tabla por polígono (FC embebida; rama local/drive por el umbral) ---

def _poligono(i):
    x = -58.5 + i * 0.01
    return {"type": "Polygon", "coordinates": [[[x, -34.6], [x + 0.01, -34.6], [x + 0.01, -34.59],
                                                  [x, -34.59], [x, -34.6]]]}


def fc_lotes(n=2):
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": _poligono(i), "properties": {"lote": f"L{i + 1}", "ha": 10.5 + i}}
        for i in range(n)]}


TABLA_LOCAL = dict(producto="tabla_poligonos", features=fc_lotes(2))
TABLA_DRIVE = dict(producto="tabla_poligonos", features=fc_lotes(2), indices=["NDVI", "EVI"])


def test_golden_tabla_ndvi_s2_local():
    r = _receta(**TABLA_LOCAL)
    check_golden("tabla_ndvi_s2_local.js", dialecto_js.compilar(r))
    check_golden("tabla_ndvi_s2_local.py", dialecto_python.compilar(r))


def test_golden_tabla_ndvi_evi_s2_drive(monkeypatch):
    from app.dominio import tabla_poligonos
    monkeypatch.setattr(tabla_poligonos, "UMBRAL_TABLA_LOCAL", 1)
    r = _receta(**TABLA_DRIVE)
    check_golden("tabla_ndvi_evi_s2_drive.js", dialecto_js.compilar(r))
    check_golden("tabla_ndvi_evi_s2_drive.py", dialecto_python.compilar(r))


@pytest.mark.parametrize("dialecto", [dialecto_js, dialecto_python], ids=["js", "py"])
def test_tabla_sin_fc_levanta_error_de_dominio(dialecto):
    from app.dominio.errores import TablaSinPoligonos
    with pytest.raises(TablaSinPoligonos):
        dialecto.compilar(_receta(producto="tabla_poligonos"))


@pytest.mark.parametrize("dialecto", [dialecto_js, dialecto_python], ids=["js", "py"])
def test_tabla_colision_de_columna_levanta(dialecto):
    from app.dominio.errores import ColumnaTablaEnConflicto
    fc = fc_lotes(1)
    fc["features"][0]["properties"]["NDVI_mean"] = 1.0
    with pytest.raises(ColumnaTablaEnConflicto):
        dialecto.compilar(_receta(producto="tabla_poligonos", features=fc))


@pytest.mark.parametrize("dialecto", [dialecto_js, dialecto_python], ids=["js", "py"])
def test_tabla_un_reduce_regions_por_indice_sin_salida_de_imagen(dialecto):
    s = dialecto.compilar(_receta(**TABLA_DRIVE))
    assert s.count("reduceRegions") == 2
    assert "getDownloadURL" not in s and "Export.image" not in s
    assert "EVI_std" in s and "NDVI_n" in s


# --- F8: serie temporal (períodos literales del generador, sin reductor+clip+salida) ---

SERIE_MENSUAL = dict(producto="serie_temporal", periodo="mensual",
                     fecha_inicio="2023-01-01", fecha_fin="2023-04-01")
SERIE_ANUAL = dict(producto="serie_temporal", periodo="anual", indices=["NDVI", "EVI"],
                   composicion=Composicion.MEDIA, fecha_inicio="2021-06-01",
                   fecha_fin="2023-03-01", max_nubes_pct=30)


def test_golden_ndvi_s2_serie_mensual():
    r = _receta(**SERIE_MENSUAL)
    check_golden("ndvi_s2_serie_mensual.js", dialecto_js.compilar(r))
    check_golden("ndvi_s2_serie_mensual.py", dialecto_python.compilar(r))


def test_golden_ndvi_evi_s2_serie_anual():
    r = _receta(**SERIE_ANUAL)
    check_golden("ndvi_evi_s2_serie_anual.js", dialecto_js.compilar(r))
    check_golden("ndvi_evi_s2_serie_anual.py", dialecto_python.compilar(r))


@pytest.mark.parametrize("kw", [SERIE_MENSUAL, SERIE_ANUAL], ids=["mensual", "anual"])
def test_serie_periodos_literales_iguales_al_generador(kw):
    import ast
    import re
    from app.dominio.periodos import periodos
    r = _receta(**kw)
    esperado = periodos(r.fecha_inicio, r.fecha_fin, r.periodo)
    py = dialecto_python.compilar(r)
    bloque = py[py.index("periodos = ["):py.index("]", py.index("periodos = [")) + 1]
    assert ast.literal_eval(bloque.split("=", 1)[1].strip()) == esperado
    js = dialecto_js.compilar(r)
    assert re.findall(r"\['(\d{4}-\d\d-\d\d)', '(\d{4}-\d\d-\d\d)'\]", js) == esperado


@pytest.mark.parametrize("dialecto", [dialecto_js, dialecto_python], ids=["js", "py"])
def test_serie_reemplaza_reductor_clip_y_salida(dialecto):
    s = dialecto.compilar(_receta(**SERIE_MENSUAL))
    import re
    assert not re.search(r"\(\)\.clip\(aoi\)", s) and "getDownloadURL" not in s and "Export." not in s
    assert "NDVI_mean" in s and "n_escenas" in s and "periodo_inicio" in s
    assert "n_imagenes" not in s and "pct_zona_con_dato" in s and "ee.Reducer.count()" in s


def test_serie_prefijo_identico_al_de_imagen():
    """Colección, nubes, máscara, escala e índices: mismo texto que la receta imagen."""
    for d, corte in ((dialecto_js, "// Serie temporal"), (dialecto_python, "# Serie temporal")):
        kw = dict(SERIE_ANUAL)
        img = d.compilar(_receta(**{k: v for k, v in kw.items() if k not in ("producto", "periodo")}))
        serie = d.compilar(_receta(**kw))
        # el encabezado (resumen de la receta) difiere por la salida: se compara desde la zona de estudio
        ini = "Zona de estudio"
        prefijo = serie[serie.index(ini):serie.index(corte)]
        assert img[img.index(ini):].startswith(prefijo)


@pytest.mark.parametrize("dialecto", [dialecto_js, dialecto_python], ids=["js", "py"])
def test_serie_mas_de_60_periodos_levanta(dialecto):
    from app.dominio.errores import DemasiadosPeriodos
    with pytest.raises(DemasiadosPeriodos):
        dialecto.compilar(_receta(producto="serie_temporal", periodo="16_dias",
                                  fecha_inicio="2020-01-01", fecha_fin="2023-01-01"))


def test_js_str_escapa():
    from app.dominio.compilador.base import js_str
    assert js_str("a'b") == r"'a\'b'"
    assert js_str("c\\d") == r"'c\\d'"
    assert js_str("x\ny") == r"'x\ny'"


def test_preview_python_sin_comentario_residual_de_fase():
    """D3 (decisión 3 del PRD): el dialecto no menciona fases internas."""
    r = _receta(indices=["kNDVI"], salida=Salida.PREVIEW, mascara_nubes=False)
    assert "F3b" not in dialecto_python.compilar(r)


def test_script_se_explica_solo():
    """F2 pulido: encabezado en castellano, init de Python con proyecto, mapa en JS, coords a 6 decimales."""
    r = _receta(geometria={"type": "Polygon", "coordinates": [[[-58.06500000000006, -34.6], [-58.4, -34.6],
                                                            [-58.4, -34.5], [-58.06500000000006, -34.6]]]})
    js, py = dialecto_js.compilar(r), dialecto_python.compilar(r)
    assert js.startswith("// Generado con GEE Recipe Builder. Pegalo en https://code.earthengine.google.com")
    assert "Map.centerObject(aoi);" in js and "Map.addLayer(" in js and "cambiá las fechas de filterDate" in js
    assert "-58.065," in js and "-58.065," in py and "00000" not in js.split("var aoi")[1].split("\n")[0]
    assert "ee.Initialize(project=" in py and "ee.Initialize()" not in py and "pip install earthengine-api eemont" in py
