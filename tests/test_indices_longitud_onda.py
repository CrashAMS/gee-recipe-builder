"""FAI, FDI, CRSWIR, DVIplus, NDGI y NIRvH2: longitudes de onda del sensor, no de eemont ni del usuario."""
import re

import pytest

from app.dominio import catalogo
from app.dominio.catalogo.indices import cargar_catalogo
from app.dominio.catalogo.propios import EXPRESIONES_ONDA, descomponer
from app.dominio.catalogo.sensores import PERFILES, longitudes_onda
from app.dominio.compilador import dialecto_js, dialecto_python
from app.dominio.receta import Composicion, Receta, Salida

S2 = "COPERNICUS/S2_SR_HARMONIZED"
L8 = "LANDSAT/LC08/C02/T1_L2"
AOI = {"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.4, -34.6],
       [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]}
REFL = {"G": 0.06, "R": 0.05, "RE2": 0.2, "N": 0.3, "N2": 0.31, "S1": 0.2, "S2": 0.1}


def _valor(indice, sensor=S2, **params):
    ((_, expr, simbolos),) = descomponer([indice], params, sensor).expresiones
    return eval(expr, {"__builtins__": {}}, {s: REFL[s] for s in simbolos})


def test_tabla_cubre_todos_los_indices_con_longitudes_de_onda_y_copia_bien_la_formula():
    con_onda = {k for k, i in cargar_catalogo().items() if "lambda" in i.formula}
    assert con_onda == set(EXPRESIONES_ONDA)
    for k, (formula, simbolos, ajustables) in EXPRESIONES_ONDA.items():
        ind = cargar_catalogo()[k]
        assert formula == ind.formula and set(simbolos) == ind.bandas_requeridas
        assert ajustables == {p.nombre: p.default for p in ind.parametros_ajustables}


@pytest.mark.parametrize("cid", sorted(PERFILES))
def test_longitudes_de_onda_iguales_a_la_tabla_por_sensor_de_ee_extra(cid):
    from ee_extra.Spectral.utils import _get_expression_map

    class Img:
        def select(self, banda): return banda
    real = {k: v for k, v in _get_expression_map(Img(), {"platform": cid}).items() if k.startswith("lambda")}
    nuestras = longitudes_onda(cid)
    assert real and {k: nuestras[k] for k in real} == real


def test_valores_a_mano():
    # Sentinel-2: R 664.6, N 832.8, N2 864.7, S1 1613.7, S2 2202.4 nm
    f = (832.8 - 664.6) / (1613.7 - 664.6)
    assert _valor("FAI") == pytest.approx(0.3 - (0.05 + 0.15 * f))
    assert _valor("FDI") == pytest.approx(0.3 - (0.2 + 10 * 0.0 * f))
    base = 0.31 + (0.1 - 0.31) * (1613.7 - 864.7) / (2202.4 - 864.7)
    assert _valor("CRSWIR") == pytest.approx(0.2 / base)
    # Landsat 8: R 655, N 865, S1 1610 nm
    assert _valor("FAI", L8) == pytest.approx(0.3 - (0.05 + 0.15 * 210 / 955))


def test_nirvh2_respeta_k_incluso_negativo():
    assert _valor("NIRvH2") == pytest.approx(0.25)
    assert _valor("NIRvH2", k=0.001) == pytest.approx(0.25 - 0.001 * 168.2)
    assert _valor("NIRvH2", k=-0.001) == pytest.approx(0.25 + 0.001 * 168.2)


@pytest.mark.parametrize("indice", sorted(EXPRESIONES_ONDA))
def test_scripts_no_usan_eemont_ni_spectral_y_no_dejan_lambdas_sueltas(indice):
    for sensor in (s.collection_id for s in catalogo.sensores_ofrecidos([indice])):
        r = Receta(sensor=sensor, indices=["NDVI", indice], geometria=AOI, fecha_inicio="2023-01-01",
                   fecha_fin="2023-12-31", mascara_nubes=False, composicion=Composicion.MEDIANA,
                   salida=Salida.DESCARGA, escala=30)
        js, py = dialecto_js.compilar(r), dialecto_python.compilar(r)
        compile(py, "receta.py", "exec")
        assert "spectralIndices(['NDVI'])" in py and "computeIndex(img, ['NDVI']" in js
        assert f"rename('{indice}')" in js and f"rename('{indice}')" in py
        assert not re.search(r"lambda[A-Z]", js + py)


def test_ejecutor_los_calcula_por_expresion():
    from app.gee import ejecutor

    class Img:
        def __init__(self): self.log = []
        def select(self, b): return b
        def expression(self, e, m): self.log.append((e, m)); return self
        def rename(self, n): self.log.append(n); return self
        def addBands(self, _): return self

    class Col:
        def __init__(self): self.img = Img()
        def map(self, fn): fn(self.img); return self
    c = Col()
    ejecutor._calcular_indices(ejecutor.SolicitudEjecucion(
        collection_id=L8, aoi=None, fecha_inicio="2023-01-01", fecha_fin="2023-02-01", indices=["FAI"],
        mascara_nubes=False, reduccion="median", scale=30), c)
    (expr, mapa), nombre = c.img.log
    assert nombre == "FAI" and mapa == {"N": "SR_B5", "R": "SR_B4", "S1": "SR_B6"}
    assert "865.0 - 655.0" in expr and "1610.0 - 655.0" in expr


@pytest.mark.parametrize("indice", sorted(EXPRESIONES_ONDA))
def test_se_pueden_elegir_en_el_formulario(qtbot, indice):
    from app.ui.widget_parametros import PanelParametros
    panel = PanelParametros()
    qtbot.addWidget(panel)
    panel.cargar(cargar_catalogo()[indice].parametros_ajustables)
    assert set(panel.valores()) == ({"k"} if indice == "NIRvH2" else set())
