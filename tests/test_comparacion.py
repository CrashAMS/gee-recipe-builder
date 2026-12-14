"""Producto comparación (antes / después): receta, JSON, plan, scripts JS/Python y ejecutor."""
import json
import shutil
import subprocess

import pytest

from app.dominio.catalogo.indices import resta_antes_menos_despues
from app.dominio.compilador import dialecto_js, dialecto_python
from app.dominio.compilador.plan import TipoPaso as T, construir_plan, tipos_renderizados
from app.dominio.errores import RangoFechasInvalido, RecetaJSONInvalida
from app.dominio.receta import Producto, Receta, Salida, bandas_comparacion, tolerar_fechas_invertidas
from app.dominio.receta_json import a_json, desde_json
from app.gee import ejecutor
from app.gee.errores import ColeccionVacia
from tests.conftest import GOLDENS, check_golden
from tests.test_compilador import _receta
from tests.test_conteo_nubes import _ColFake, _sol, fake_ee  # noqa: F401  (fixture reusada)

_PER = dict(producto="comparacion", fecha_inicio="2023-01-01", fecha_fin="2023-02-01",
            fecha_inicio_2="2023-03-01", fecha_fin_2="2023-04-01")
_CASOS = {
    "comparacion_nbr_s2_descarga": dict(indices=["NBR"], **_PER),
    "comparacion_ndvi_mndwi_s2_drive": dict(indices=["NDVI", "MNDWI"], salida=Salida.DRIVE, **_PER),
}


def _comp(**kw):
    return _receta(**{**_PER, **kw})


# --- Receta ---
def test_receta_comparacion_valida_y_campos_nuevos_por_defecto_none():
    r = _comp()
    assert r.producto is Producto.COMPARACION and r.fecha_inicio_2 == "2023-03-01"
    assert _receta().fecha_inicio_2 is None and _receta().fecha_fin_2 is None


def test_antes_puede_terminar_el_dia_que_empieza_despues():
    _comp(fecha_fin="2023-03-01")


def test_periodos_superpuestos_error_claro():
    with pytest.raises(ValueError, match="se superponen"):
        _comp(fecha_fin="2023-03-02")


@pytest.mark.parametrize("kw", [dict(fecha_inicio_2=None), dict(fecha_fin_2=None),
                                dict(fecha_inicio_2=None, fecha_fin_2=None)])
def test_comparacion_exige_los_dos_periodos(kw):
    with pytest.raises(ValueError, match="faltan las fechas"):
        _comp(**kw)


def test_periodo_despues_invertido_o_antes_invertido():
    with pytest.raises(RangoFechasInvalido, match="'después'"):
        _comp(fecha_inicio_2="2023-05-01", fecha_fin_2="2023-04-01")
    with pytest.raises(RangoFechasInvalido):
        _comp(fecha_inicio="2023-02-01", fecha_fin="2023-01-01")


def test_campos_2_sin_comparacion_error():
    with pytest.raises(ValueError, match="solo aplican a la comparación"):
        _receta(fecha_inicio_2="2023-03-01", fecha_fin_2="2023-04-01")


def test_comparacion_no_combina_con_serie_ni_tabla():
    with pytest.raises(ValueError, match="periodo solo aplica"):
        _comp(periodo="mensual")
    with pytest.raises(ValueError, match="features solo aplica"):
        _comp(features={"type": "FeatureCollection", "features": []})


def test_elevacion_no_admite_comparacion():
    with pytest.raises(ValueError, match="comparación"):
        _receta(fuente="elevacion", sensor="SRTM", indices=["pendiente"], mascara_nubes=False, **_PER)


def test_tolerar_fechas_no_rechaza_superposicion_pero_si_falta_periodo():
    with tolerar_fechas_invertidas():
        _comp(fecha_fin="2023-03-15")
        with pytest.raises(ValueError):
            _comp(fecha_fin_2=None)


# --- JSON ---
def test_json_ida_y_vuelta_comparacion():
    r = _comp(indices=["NBR", "NDVI"])
    assert desde_json(a_json(r)).receta == r
    assert json.loads(a_json(r))["receta"]["fecha_inicio_2"] == "2023-03-01"


def test_json_receta_vieja_sin_campos_abre_igual():
    datos = json.loads(a_json(_receta()))
    datos["receta"].pop("fecha_inicio_2"); datos["receta"].pop("fecha_fin_2")
    r = desde_json(json.dumps(datos)).receta
    assert r.fecha_inicio_2 is None and r.producto is Producto.IMAGEN


def test_json_fecha_2_invalida():
    datos = json.loads(a_json(_comp()))
    datos["receta"]["fecha_fin_2"] = "no-es-fecha"
    with pytest.raises(RecetaJSONInvalida, match="fecha_fin_2"):
        desde_json(json.dumps(datos))


# --- Regla de la diferencia ---
def test_regla_dnbr_vs_dx():
    assert resta_antes_menos_despues("NBR") and resta_antes_menos_despues("NBR2")
    for ind in ("NDVI", "MNDWI", "BAI", "MIRBI", "NBRplus"):   # BAI/MIRBI/NBRplus: polaridad invertida
        assert not resta_antes_menos_despues(ind), ind
    assert bandas_comparacion(["NBR", "NDVI"]) == [
        "NBR_antes", "NBR_despues", "dNBR", "NDVI_antes", "NDVI_despues", "dNDVI"]


# --- Plan y scripts ---
def test_plan_comparacion_orden_y_bandas():
    plan = construir_plan(_comp(indices=["NBR", "NDVI"]))
    assert plan.tipos == (T.FUENTE, T.FILTRO_FECHAS, T.MASCARA, T.ESCALA, T.INDICES, T.REDUCTOR,
                          T.DIFERENCIA, T.SALIDA)
    f = plan.paso(T.FILTRO_FECHAS)
    assert (f.inicio, f.fin, f.inicio_2, f.fin_2) == ("2023-01-01", "2023-02-01", "2023-03-01", "2023-04-01")
    assert plan.paso(T.DIFERENCIA).antes_menos_despues == (True, False)
    assert plan.paso(T.SALIDA).bandas == tuple(bandas_comparacion(["NBR", "NDVI"]))


@pytest.mark.parametrize("kw", _CASOS.values(), ids=_CASOS.keys())
def test_paridad_tipos_js_python(kw):
    plan = construir_plan(_receta(**kw))
    assert (tipos_renderizados(dialecto_js.segmentos(plan))
            == tipos_renderizados(dialecto_python.segmentos(plan)) == plan.tipos)


@pytest.mark.parametrize("nombre", _CASOS)
def test_golden_comparacion(nombre):
    r = _receta(**_CASOS[nombre])
    check_golden(f"{nombre}.py", dialecto_python.compilar(r))
    check_golden(f"{nombre}.js", dialecto_js.compilar(r))


@pytest.mark.skipif(shutil.which("node") is None, reason="node no disponible")
@pytest.mark.parametrize("nombre", _CASOS)
def test_golden_js_pasa_node_check(nombre):
    res = subprocess.run(["node", "--check", str(GOLDENS / f"{nombre}.js")], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr


@pytest.mark.parametrize("nombre", _CASOS)
def test_python_golden_compila(nombre):
    compile((GOLDENS / f"{nombre}.py").read_text(encoding="utf-8"), nombre, "exec")


def test_scripts_explican_periodos_y_regla_de_diferencia():
    r = _receta(**_CASOS["comparacion_ndvi_mndwi_s2_drive"])
    for txt in (dialecto_js.compilar(r), dialecto_python.compilar(r)):
        assert "comparación antes (2023-01-01 al 2023-02-01) y después (2023-03-01 al 2023-04-01)" in txt
        assert "dNDVI = NDVI_despues - NDVI_antes" in txt and "dMNDWI = MNDWI_despues - MNDWI_antes" in txt
        assert txt.count("armar") >= 3                      # definición + dos llamadas (sin duplicar el cuerpo)
    nbr = dialecto_js.compilar(_receta(**_CASOS["comparacion_nbr_s2_descarga"]))
    assert "dNBR = NBR_antes - NBR_despues" in nbr and "Key y Benson" in nbr
    assert "antes.select('NBR').subtract(despues.select('NBR')).rename('dNBR')" in nbr
    assert "false);" in nbr                                  # capas antes/después apagadas


def test_preview_y_sin_tabla_serie():
    plan = construir_plan(_comp(salida=Salida.PREVIEW, mascara_nubes=False))
    assert "Map.addLayer(img.select('dNDVI')" in dialecto_js.compilar(_comp(salida=Salida.PREVIEW))
    assert plan.paso(T.SALIDA).tipo is Salida.PREVIEW


# --- Ejecutor (ee mockeado) ---
class _ImgFake(_ColFake):
    def subtract(self, otra): return self._paso("subtract", getattr(otra, "tag", None))
    def rename(self, n): return self._paso("rename", n)


def _con_ee(fake, totales):
    fake.ImageCollection.median = lambda s: s._paso("median")
    fake.ImageCollection.subtract = lambda s, o: s._paso("subtract")
    fake.ImageCollection.rename = lambda s, n: s._paso("rename", n)

    class Image:
        @staticmethod
        def cat(partes):
            fake.log.append(("cat", len(partes)))
            return fake.ImageCollection("cat")
    fake.Image = Image
    cuentas = iter(totales)

    class Dictionary:
        def __init__(s, d): s.d = d

        def getInfo(s):
            fake.getinfo_llamadas += 1
            t = next(cuentas)
            return {k: t for k in s.d}
    fake.Dictionary = Dictionary


def _sol_comp(**kw):
    return _sol(fecha_inicio_2="2024-03-01", fecha_fin_2="2024-04-01", **kw)


def test_ejecutor_comparacion_arma_dos_periodos_y_concatena(fake_ee):
    _con_ee(fake_ee, [5, 5, 5, 5])
    sol = _sol_comp(indices=["NBR", "NDVI"], max_nubes_pct=None)
    ejecutor.construir_imagen(sol)
    fechas = [a for n, a in fake_ee.log if n == "filterDate"]
    assert fechas == [("2024-01-01", "2024-02-01"), ("2024-03-01", "2024-04-01")]
    assert fake_ee.log.count(("cat", 6)) == 1                # 3 bandas por índice
    renames = [a[0] for n, a in fake_ee.log if n == "rename"]
    assert renames == ["NBR_antes", "NBR_despues", "dNBR", "NDVI_antes", "NDVI_despues", "dNDVI"]
    assert sol.bandas_salida == bandas_comparacion(["NBR", "NDVI"])


def test_ejecutor_periodo_vacio_dice_cual(fake_ee):
    _con_ee(fake_ee, [4, 0])                                  # antes con imágenes, después vacío
    with pytest.raises(ColeccionVacia, match="El período 'después' quedó sin imágenes") as e:
        ejecutor.construir_imagen(_sol_comp(max_nubes_pct=None))
    assert "2024-03-01 y 2024-04-01" in str(e.value)
    _con_ee(fake_ee, [0])
    with pytest.raises(ColeccionVacia, match="El período 'antes' quedó sin imágenes"):
        ejecutor.construir_imagen(_sol_comp(max_nubes_pct=None))


def test_ejecutor_sin_comparacion_sigue_igual(fake_ee):
    assert _sol().bandas_salida == ["NDVI"] and not _sol().es_comparacion


def test_solicitud_desde_receta_pasa_el_periodo_despues(monkeypatch):
    import ee
    from app.ui import workers
    monkeypatch.setattr(ee, "Geometry", lambda g: g)       # sin sesión GEE
    sol = workers.solicitud_desde_receta(_comp(indices=["NBR"]))
    assert sol.es_comparacion and (sol.fecha_inicio_2, sol.fecha_fin_2) == ("2023-03-01", "2023-04-01")
    assert sol.bandas_salida == ["NBR_antes", "NBR_despues", "dNBR"]
    assert not workers.solicitud_desde_receta(_receta()).es_comparacion
