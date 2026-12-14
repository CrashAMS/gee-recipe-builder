"""Elevación (DEM): receta, JSON, plan, compiladores JS/Python y builder del ejecutor."""
import json

import pytest

from app.dominio.compilador import dialecto_js, dialecto_python
from app.dominio.compilador.plan import TipoPaso, construir_plan, tipos_renderizados
from app.dominio.errores import RangoFechasInvalido, RecetaJSONInvalida
from app.dominio.receta import Composicion, Receta, Salida
from app.dominio.receta_json import a_json, desde_json
from app.gee import ejecutor
from app.gee.ejecutor import SolicitudEjecucion
from tests.conftest import check_golden
from tests.test_compilador import _AOI, fc_lotes

T = TipoPaso
_TODOS = ["elevacion", "pendiente", "orientacion", "sombreado"]


def _elev(**kw):
    base = dict(sensor="GLO30", indices=list(_TODOS), geometria=_AOI, fecha_inicio="", fecha_fin="",
                mascara_nubes=False, composicion=Composicion.MOSAICO, salida=Salida.DESCARGA,
                escala=30, fuente="elevacion")
    base.update(kw)
    return Receta(**base)


# --- Receta ---

def test_receta_vieja_sin_fuente_es_espectral():
    r = Receta(sensor="COPERNICUS/S2_SR_HARMONIZED", indices=["NDVI"], geometria=_AOI,
               fecha_inicio="2023-01-01", fecha_fin="2023-12-31", mascara_nubes=True,
               composicion=Composicion.MEDIANA, salida=Salida.DESCARGA)
    assert r.fuente == "espectral"


def test_elevacion_no_valida_fechas():
    _elev(fecha_inicio="", fecha_fin="")
    _elev(fecha_inicio="2024-05-01", fecha_fin="2024-01-01")   # no se usan: no se validan


def test_espectral_sigue_validando_fechas():
    with pytest.raises(RangoFechasInvalido):
        Receta(sensor="COPERNICUS/S2_SR_HARMONIZED", indices=["NDVI"], geometria=_AOI,
               fecha_inicio="2024-05-01", fecha_fin="2024-01-01", mascara_nubes=False,
               composicion=Composicion.MEDIANA, salida=Salida.DESCARGA)


@pytest.mark.parametrize("kw,msg", [
    (dict(sensor="COPERNICUS/DEM/GLO30"), "DEM desconocido"),
    (dict(indices=["NDVI"]), "Derivados de elevación desconocidos"),
    (dict(indices=[]), "al menos un índice"),
    (dict(indices=["pendiente", "pendiente"]), "duplicados"),
    (dict(mascara_nubes=True), "máscara de nubes no aplica"),
    (dict(max_nubes_pct=20), "filtro de nubes no aplica"),
    (dict(producto="serie_temporal", periodo="mensual"), "no admite serie temporal"),
    (dict(fuente="radar"), "fuente debe ser"),
])
def test_elevacion_validaciones(kw, msg):
    with pytest.raises(ValueError, match=msg):
        _elev(**kw)


# --- JSON ---

def test_json_ida_y_vuelta():
    r = _elev(sensor="SRTM", indices=["pendiente", "elevacion"])
    assert desde_json(a_json(r)).receta == r


def test_json_elevacion_sin_fechas_ni_mascara():
    texto = json.dumps({"version": 1, "receta": {
        "fuente": "elevacion", "sensor": "GLO30", "indices": ["pendiente"], "geometria": _AOI,
        "salida": "descarga", "escala": 30}, "aoi": None})
    r = desde_json(texto).receta
    assert r.fuente == "elevacion" and r.fecha_inicio == "" and r.mascara_nubes is False


def test_json_receta_vieja_sin_fuente():
    r = desde_json(json.dumps({"version": 1, "receta": {
        "sensor": "COPERNICUS/S2_SR_HARMONIZED", "indices": ["NDVI"], "geometria": _AOI,
        "fecha_inicio": "2023-01-01", "fecha_fin": "2023-12-31", "mascara_nubes": True,
        "composicion": "median", "salida": "descarga"}})).receta
    assert r.fuente == "espectral"


def test_json_espectral_sigue_exigiendo_fechas():
    with pytest.raises(RecetaJSONInvalida, match="fecha_inicio"):
        desde_json(json.dumps({"version": 1, "receta": {
            "sensor": "COPERNICUS/S2_SR_HARMONIZED", "indices": ["NDVI"], "geometria": _AOI,
            "mascara_nubes": True, "composicion": "median", "salida": "descarga"}}))


def test_json_fuente_desconocida():
    with pytest.raises(RecetaJSONInvalida, match="fuente"):
        desde_json(json.dumps({"version": 1, "receta": {
            "fuente": "radar", "sensor": "GLO30", "indices": ["pendiente"], "geometria": _AOI,
            "salida": "descarga"}}))


# --- Plan y compiladores ---

def test_plan_elevacion_sin_pasos_espectrales():
    plan = construir_plan(_elev())
    assert plan.tipos == (T.FUENTE, T.TERRENO, T.SALIDA)
    assert plan.paso(T.FUENTE).coleccion == "COPERNICUS/DEM/GLO30_2024_1"
    assert plan.paso(T.TERRENO).derivados == tuple(_TODOS)


_CASOS = {
    "elevacion_glo30_descarga": dict(),
    "elevacion_srtm_tabla": dict(sensor="SRTM", indices=["elevacion", "pendiente"],
                                 producto="tabla_poligonos", features=fc_lotes(2)),
}


@pytest.mark.parametrize("nombre", _CASOS)
def test_golden_elevacion(nombre):
    r = _elev(**_CASOS[nombre])
    check_golden(f"{nombre}.js", dialecto_js.compilar(r))
    check_golden(f"{nombre}.py", dialecto_python.compilar(r))


@pytest.mark.parametrize("nombre", _CASOS)
def test_paridad_tipos_elevacion(nombre):
    plan = construir_plan(_elev(**_CASOS[nombre]))
    js = tipos_renderizados(dialecto_js.segmentos(plan))
    py = tipos_renderizados(dialecto_python.segmentos(plan))
    assert js == py == plan.tipos
    for d in (dialecto_js, dialecto_python):
        assert all(lineas for _, lineas in d.segmentos(plan))


def test_elevacion_drive_y_preview():
    assert "Export.image.toDrive" in dialecto_js.compilar(_elev(salida=Salida.DRIVE))
    assert "Map.addLayer(img.select('elevacion')" in dialecto_js.compilar(_elev(salida=Salida.PREVIEW))
    assert "ee.batch.Export.image.toDrive" in dialecto_python.compilar(_elev(salida=Salida.DRIVE))


# --- Ejecutor (ee mockeado) ---

class _Img:
    def __init__(self, log, nombre="img"):
        self.log = log

    def _p(self, n, *a):
        self.log.append((n, a))
        return self

    def select(self, *a): return self._p("select", *a)
    def mosaic(self): return self._p("mosaic")
    def setDefaultProjection(self, *a): return self._p("setDefaultProjection", *a)
    def projection(self): return self._p("projection")
    def rename(self, *a): return self._p("rename", *a)
    def clip(self, *a): return self._p("clip", *a)
    def filterBounds(self, *a): return self._p("filterBounds", *a)
    def first(self): return self._p("first")


class _FakeEE:
    def __init__(self):
        self.log = []
        outer = self

        class ImageCollection(_Img):
            def __init__(s, cid):
                super().__init__(outer.log)
                outer.log.append(("ImageCollection", (cid,)))

        class Image(_Img):
            def __init__(s, cid):
                super().__init__(outer.log)
                outer.log.append(("Image", (cid,)))

        class Terrain:
            @staticmethod
            def products(img):
                outer.log.append(("Terrain.products", ()))
                return _Img(outer.log)

        self.ImageCollection, self.Image, self.Terrain = ImageCollection, Image, Terrain


@pytest.fixture
def fake_ee(monkeypatch):
    f = _FakeEE()
    monkeypatch.setattr(ejecutor, "ee", f)
    return f


def _sol(**kw):
    base = dict(collection_id="GLO30", aoi="AOI", fecha_inicio="", fecha_fin="",
                indices=["pendiente", "elevacion"], mascara_nubes=False, reduccion="mosaic",
                scale=30, fuente="elevacion")
    base.update(kw)
    return SolicitudEjecucion(**base)


def test_ejecutor_glo30_mosaico_terrain_y_orden_de_bandas(fake_ee):
    ejecutor.construir_imagen(_sol())
    log = fake_ee.log
    assert log[0] == ("ImageCollection", ("COPERNICUS/DEM/GLO30_2024_1",))
    nombres = [n for n, _ in log]
    assert nombres.index("mosaic") < nombres.index("setDefaultProjection") < nombres.index("Terrain.products")
    assert ("rename", ("elevation",)) in log
    assert ("select", (["elevation", "slope", "aspect", "hillshade"],
                       ["elevacion", "pendiente", "orientacion", "sombreado"])) in log
    assert log[-2:] == [("select", (["pendiente", "elevacion"],)), ("clip", ("AOI",))]


def test_ejecutor_srtm_es_image(fake_ee):
    ejecutor.construir_imagen(_sol(collection_id="SRTM"))
    assert fake_ee.log[0] == ("Image", ("USGS/SRTMGL1_003",))
    assert ("select", ("elevation",)) in fake_ee.log


def test_ejecutor_derivado_invalido(fake_ee):
    with pytest.raises(ValueError, match="Derivados"):
        ejecutor.construir_imagen(_sol(indices=["NDVI"]))


def test_solicitud_desde_receta_elevacion(monkeypatch):
    import sys
    import types
    from app.ui import workers
    ee = types.SimpleNamespace(Geometry=lambda g: ("geom", g))
    monkeypatch.setitem(sys.modules, "ee", ee)
    sol = workers.solicitud_desde_receta(_elev())
    assert sol.fuente == "elevacion" and sol.collection_id == "GLO30"
    assert sol.propiedad_nubes is None and sol.indices == _TODOS
