"""Revisión de dominio, F1: cálculos que daban números mal sin avisar (sin Qt, sin GEE)."""
import math

import pytest

from app.dominio import catalogo, tabla_poligonos
from app.dominio.catalogo import elevacion as elev
from app.dominio.catalogo.propios import EXPRESIONES_PROPIAS, descomponer
from app.dominio.compilador import dialecto_js, dialecto_python, mascara_extra
from app.dominio.receta import Composicion, Producto, Receta, Salida
from app.gee import ejecutor

AOI = {"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.4, -34.6],
       [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]}
FC = {"type": "FeatureCollection", "features": [
    {"type": "Feature", "geometry": AOI, "properties": {"lote": "L1"}}]}


_S2SR = "COPERNICUS/S2_SR_HARMONIZED"


def _r(sensor="COPERNICUS/S2_SR_HARMONIZED", indices=("NDVI",), **kw):
    base = dict(sensor=sensor, indices=list(indices), geometria=AOI, fecha_inicio="2023-01-01",
                fecha_fin="2023-12-31", mascara_nubes=True, composicion=Composicion.MEDIANA,
                salida=Salida.DESCARGA, escala=30)
    base.update(kw)
    return Receta(**base)


def _ambos(r):
    return dialecto_js.compilar(r), dialecto_python.compilar(r)


# --- D1: Sentinel-2 sin harmonizar ---
def test_s2_sin_harmonizar_no_se_ofrece_y_migra():
    ids = [s.collection_id for s in catalogo.sensores_ofrecidos(["NDVI"])]
    assert "COPERNICUS/S2_SR" not in ids and "COPERNICUS/S2" not in ids
    assert "COPERNICUS/S2_SR_HARMONIZED" in ids and "COPERNICUS/S2_HARMONIZED" in ids
    assert catalogo.es_deprecada("COPERNICUS/S2_SR") and catalogo.es_deprecada("COPERNICUS/S2")
    assert catalogo.equivalente_vigente("COPERNICUS/S2_SR") == "COPERNICUS/S2_SR_HARMONIZED"
    assert catalogo.equivalente_vigente("COPERNICUS/S2") == "COPERNICUS/S2_HARMONIZED"
    assert "harmonizada" in catalogo.motivo_deprecacion("COPERNICUS/S2_SR")


def test_ningun_sensor_ofrecido_es_s2_sin_harmonizar():
    ofrecidos = {s.collection_id for i in catalogo.cargar_catalogo() for s in catalogo.sensores_ofrecidos([i])}
    assert not ofrecidos & {"COPERNICUS/S2_SR", "COPERNICUS/S2"}


# --- D3 / D4: máscaras ---
def test_landsat_c2_enmascara_bits_1_a_5():
    js, py = _ambos(_r("LANDSAT/LC08/C02/T1_L2"))
    for n in (1, 2, 3, 4, 5):
        assert f"1<<{n}" in js
    assert "1 << 1" in py and "1 << 5" in py and "col.maskClouds()" in py
    assert "nieve" in js and "QA_PIXEL" in js


def test_s2_sr_saca_nieve_scl_11_y_toa_queda_igual():
    js, py = _ambos(_r())
    assert "img.select('SCL').eq(11)" in js
    assert "qa.neq(11)" in py and "'SCL'" in py
    js_toa, py_toa = _ambos(_r("COPERNICUS/S2_HARMONIZED", mascara_nubes=False))
    assert "SCL" not in js_toa and "SCL" not in py_toa


def test_modis_lee_los_campos_de_2_bits():
    js, py = _ambos(_r("MODIS/061/MOD09GA", escala=500))
    assert "qa.bitwiseAnd(3).eq(0)" in js and "qa.rightShift(8).bitwiseAnd(3).lte(1)" in js
    assert "bitwiseAnd(3).eq(0)" in py and "rightShift(8).bitwiseAnd(3).lte(1)" in py
    assert "ee_extra" in mascara_extra.__doc__            # documenta que se aparta a propósito
    for cid, banda in (("MODIS/061/MOD09A1", "StateQA"), ("MODIS/061/MYD09Q1", "State")):
        assert mascara_extra.condiciones(cid)[0] == banda


class _Fake:
    """Registra la cadena de operaciones como texto (para comparar con el texto del script)."""
    def __init__(self, t=""): self.t = t
    def select(self, b): return _Fake(f"{b}")
    def bitwiseAnd(self, n): return _Fake(f"{self.t}.bitwiseAnd({n})")
    def rightShift(self, n): return _Fake(f"{self.t}.rightShift({n})")
    def eq(self, n): return _Fake(f"{self.t}.eq({n})")
    def neq(self, n): return _Fake(f"{self.t}.neq({n})")
    def lte(self, n): return _Fake(f"{self.t}.lte({n})")
    def And(self, o): return _Fake(f"{self.t}.And({o.t})")
    def updateMask(self, m): return m


@pytest.mark.parametrize("cid", ["LANDSAT/LC09/C02/T1_L2", "MODIS/061/MOD09GA", "MODIS/061/MOD09Q1",
                                 "COPERNICUS/S2_SR_HARMONIZED"])
def test_ejecutor_y_script_python_aplican_la_misma_mascara(cid):
    banda, _ = mascara_extra.condiciones(cid)
    esperado = mascara_extra.expresion(cid, banda, js=False).replace("1 << ", "1 << ")
    obtenido = mascara_extra.aplicar_ee(_Fake(), cid).t
    # el fake no calcula 1 << n: normaliza ambos lados a la misma forma
    import re
    norm = lambda s: re.sub(r"1 << (\d+)", lambda m: str(1 << int(m.group(1))), s)
    assert norm(obtenido) == norm(esperado)


def test_sin_mascara_extra_para_colecciones_sin_regla():
    assert mascara_extra.condiciones("COPERNICUS/S2_HARMONIZED") is None
    assert mascara_extra.condiciones("MODIS/061/MOD09GQ") is None
    assert mascara_extra.condiciones("LANDSAT/LC08/C01/T1_SR") is None
    assert mascara_extra.lineas_python("MODIS/061/MOD09GQ") == []


# --- D5: mosaico ---
def test_mosaico_ordena_por_fecha_en_los_tres_caminos():
    r = _r(composicion=Composicion.MOSAICO)
    js, py = _ambos(r)
    assert "col.sort('system:time_start').mosaic()" in js
    assert "col.sort('system:time_start').mosaic()" in py
    assert "dato válido más reciente" in js and "dato válido más reciente" in py

    class Col:
        def __init__(s): s.log = []
        def sort(s, k): s.log.append(("sort", k)); return s
        def mosaic(s): s.log.append("mosaic"); return "img"
    c = Col()
    assert ejecutor._REDUCTORES["mosaic"](c) == "img"
    assert c.log == [("sort", "system:time_start"), "mosaic"]


def test_mosaico_en_serie_y_comparacion():
    serie = _r(composicion=Composicion.MOSAICO, producto=Producto.SERIE_TEMPORAL, periodo="mensual")
    assert "sub.sort('system:time_start').mosaic()" in dialecto_js.compilar(serie)
    comp = _r(composicion=Composicion.MOSAICO, producto=Producto.COMPARACION,
              fecha_inicio_2="2024-01-01", fecha_fin_2="2024-12-31")
    assert "col.sort('system:time_start').mosaic().clip(aoi)" in dialecto_js.compilar(comp)
    assert "col.sort('system:time_start').mosaic().clip(aoi)" in dialecto_python.compilar(comp)


# --- D6: SAVI / EVI ---
def test_savi_por_defecto_0_5_y_evi_1():
    cat = catalogo.cargar_catalogo()
    savi = {p.nombre: p.default for p in cat["SAVI"].parametros_ajustables}
    evi = {p.nombre: p.default for p in cat["EVI"].parametros_ajustables}
    assert savi == {"SAVI.L": 0.5} and evi["L"] == 1.0
    assert "0,5" in cat["SAVI"].parametros_ajustables[0].descripcion


def test_savi_y_evi_se_calculan_con_su_propio_L():
    js, py = _ambos(_r(indices=("SAVI", "EVI"), parametros={"L": 1.0, "g": 2.5}))
    # receta vieja: el "L" suelto (1.0) vale para SAVI; sin él, SAVI usa 0,5 (ver el test siguiente)
    assert "spectralIndices(['EVI'], L=1.0, G=2.5)" in py and "spectralIndices(['SAVI'], L=1.0)" in py
    js, py = _ambos(_r(indices=("SAVI", "EVI"), parametros={"g": 2.5, "SAVI.L": 0.5}))
    assert "spectralIndices(['EVI'], G=2.5)" in py and "spectralIndices(['SAVI'], L=0.5)" in py
    assert "['SAVI'], {'N': img.select('B8'), 'R': img.select('B4'), 'L': 0.5}" in js
    assert "['EVI'], {" in js and "'g': 2.5" in js


def test_savi_con_L_elegido_y_receta_vieja_con_L_suelto():
    py = dialecto_python.compilar(_r(indices=("SAVI",), parametros={"SAVI.L": 0.25}))
    assert "spectralIndices(['SAVI'], L=0.25)" in py
    viejo = descomponer(["SAVI"], {"L": 1.0}, _S2SR)     # receta anterior: L compartido
    assert viejo.propios == (("SAVI", {"L": 1.0}),)
    assert descomponer(["SAVI"], {}, _S2SR).propios == (("SAVI", {"L": 0.5}),)
    sin = descomponer(["NDVI"], {}, _S2SR)
    assert sin.comunes == ("NDVI",) and not sin.propios


# --- D7: kNDVI ---
def test_kndvi_numerico_tanh_ndvi2():
    expr, simbolos = EXPRESIONES_PROPIAS["kNDVI"]
    assert simbolos == ("N", "R")
    valor = eval(expr.replace("tanh", "math.tanh"), {"math": math}, {"N": 0.30, "R": 0.05})
    assert valor == pytest.approx(0.47, abs=0.01)
    # equivale al kernel RBF con sigma = 0,5·(N+R): (1-k)/(1+k), k = exp(-(N-R)²/(2σ²))
    n, r = 0.30, 0.05
    k = math.exp(-((n - r) ** 2) / (2 * (0.5 * (n + r)) ** 2))
    assert valor == pytest.approx((1 - k) / (1 + k))


def test_kndvi_se_emite_como_expresion_en_los_dos_dialectos():
    js, py = _ambos(_r(indices=("kNDVI",)))
    assert "tanh(((N - R) / (N + R)) ** 2)" in js and "tanh(((N - R) / (N + R)) ** 2)" in py
    assert "'sigma'" not in js and "sigma=" not in py
    assert "computeIndex(img, ['kNDVI']" not in js and "spectralIndices(['kNDVI'" not in py


def test_ejecutor_reparte_los_indices_como_los_scripts():
    class Col:
        def __init__(s): s.log = []
        def spectralIndices(s, ind, **kw): s.log.append((tuple(ind), kw)); return s
        def map(s, fn): s.log.append("map"); return s
    c = Col()
    sol = ejecutor.SolicitudEjecucion(
        collection_id="COPERNICUS/S2_SR_HARMONIZED", aoi=None, fecha_inicio="2023-01-01",
        fecha_fin="2023-02-01", indices=["NDVI", "SAVI", "kNDVI", "EVI"], mascara_nubes=False,
        reduccion="median", scale=10, params_indice={"g": 2.5})
    ejecutor._calcular_indices(sol, c)
    assert c.log == [(("NDVI", "EVI"), {"G": 2.5}), (("SAVI",), {"L": 0.5}), "map"]


def test_parametros_con_los_nombres_que_acepta_eemont():
    """Contra la firma REAL de eemont: un doble con **kw acepta cualquier nombre y tapa el error."""
    import inspect

    import ee
    import eemont  # noqa: F401  (agrega spectralIndices a ee.ImageCollection)
    from app.dominio.catalogo.propios import kwargs_eemont
    acepta = set(inspect.signature(ee.ImageCollection.spectralIndices).parameters)
    # eemont no tiene argumento para estas dos (NIRvP y RWI)
    sin_soporte = {"PAR", "n"}
    nombres = {p.nombre.rsplit(".", 1)[-1] for i in catalogo.cargar_catalogo().values()
               for p in i.parametros_ajustables} - sin_soporte
    assert {"g", "sla", "slb"} <= nombres
    assert set(kwargs_eemont(dict.fromkeys(nombres, 1.0))) <= acepta
    assert kwargs_eemont({"g": 2.5, "sla": 1.0, "slb": 0.0}) == {"G": 2.5, "slope": 1.0, "intercept": 0.0}


# --- D2: orientación ---
def test_orientacion_columnas_circulares():
    assert tabla_poligonos.columnas_estadistica("orientacion") == [
        "orientacion_mean", "orientacion_R", "orientacion_n"]
    assert tabla_poligonos.columnas_estadistica("pendiente")[-1] == "pendiente_n"
    assert len(tabla_poligonos.columnas_estadistica("elevacion")) == 5


def _elev(indices, **kw):
    base = dict(sensor="SRTM", indices=list(indices), geometria=AOI, fecha_inicio="", fecha_fin="",
                mascara_nubes=False, composicion=Composicion.MOSAICO, salida=Salida.DESCARGA,
                escala=30, fuente="elevacion", producto=Producto.TABLA_POLIGONOS, features=FC)
    base.update(kw)
    return Receta(**base)


def test_orientacion_en_tabla_usa_media_circular_en_los_dos_dialectos():
    js, py = _ambos(_elev(["orientacion", "pendiente"]))
    for t in (js, py):
        assert "atan2" in t and ".sin()" in t and ".cos()" in t and "orientacion_R" in t
        assert "orientacion_std" not in t and "orientacion_min" not in t and "orientacion_max" not in t
        assert "gte(2)" in t                              # pendiente < 2° queda sin dato
        assert "pendiente_std" in t                       # el resto de los derivados no cambia
    assert "'orientacion_mean', 'orientacion_R', 'orientacion_n'" in py


def test_orientacion_en_imagen_tambien_enmascara_zonas_planas():
    js, py = _ambos(_elev(["orientacion"], producto=Producto.IMAGEN, features=None))
    assert "gte(2)" in js and "gte(2)" in py
    js2, _ = _ambos(_elev(["elevacion"], producto=Producto.IMAGEN, features=None))
    assert "gte(2)" not in js2                            # sin orientación pedida: sin máscara


def test_sombreado_no_va_en_tabla_por_polígono():
    with pytest.raises(ValueError, match="sombreado"):
        _elev(["sombreado"])
    _elev(["sombreado"], producto=Producto.IMAGEN, features=None)   # como imagen sí


def test_receta_vieja_elevacion_tabla_con_sombreado_se_abre_como_imagen():
    from app.dominio.receta_json import a_json, desde_json
    r = _elev(["elevacion"])
    import json
    raiz = json.loads(a_json(r, None))
    raiz["receta"]["indices"] = ["elevacion", "sombreado"]       # como la guardaba la versión anterior
    cargada = desde_json(json.dumps(raiz))
    assert cargada.receta.producto is Producto.IMAGEN and cargada.receta.features is None
    assert cargada.receta.indices == ["elevacion", "sombreado"]
