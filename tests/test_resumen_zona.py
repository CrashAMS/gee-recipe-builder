"""Serie temporal: resumen de la zona (media / mediana de los píxeles), aparte de la composición."""
import json

import pytest

from app.dominio.compilador import dialecto_js, dialecto_python
from app.dominio.receta import Receta
from app.dominio.receta_json import a_json, desde_json
from app.dominio.resumen_zona import MEDIANA_ANCHO_MIN, MEDIANA_BUCKETS
from app.dominio.serie_csv import FilaSerie, filas_a_csv
from app.gee import ejecutor
from tests.test_conteo_nubes import _sol
from tests.test_serie_temporal import _Col, _EESerie, _receta_serie


def test_por_defecto_media_y_viaja_en_el_json():
    assert _receta_serie().resumen_zona == "mean"
    r = _receta_serie(resumen_zona="median")
    assert desde_json(a_json(r)).receta.resumen_zona == "median"
    vieja = json.loads(a_json(r))
    del vieja["receta"]["resumen_zona"]
    assert desde_json(json.dumps(vieja)).receta.resumen_zona == "mean"


@pytest.mark.parametrize("valor", ["max", 3])
def test_valor_invalido(valor):
    datos = json.loads(a_json(_receta_serie()))
    datos["receta"]["resumen_zona"] = valor
    with pytest.raises(Exception, match="resumen_zona"):
        desde_json(json.dumps(datos))


def test_solo_con_serie():
    with pytest.raises(ValueError, match="resumen_zona"):
        _receta_serie(producto="imagen", periodo=None, resumen_zona="median")


@pytest.mark.parametrize("comp", ["median", "mean", "max"])
@pytest.mark.parametrize("resumen, otro", [("mean", "median"), ("median", "mean")])
def test_scripts_resumen_y_composicion_independientes(comp, resumen, otro):
    r = _receta_serie(composicion=comp, resumen_zona=resumen)
    for s in (dialecto_js.compilar(r), dialecto_python.compilar(r)):
        assert f"sub.{comp}()" in s
        assert f"NDVI_{resumen}" in s and f"EVI_{resumen}" in s and f"NDVI_{otro}" not in s
        assert f"ee.Reducer.{resumen}(" in s and f"ee.Reducer.{otro}(" not in s
        assert ("la mediana de los píxeles" in s) == (resumen == "median")
    compile(dialecto_python.compilar(r), "receta.py", "exec")


@pytest.mark.parametrize("resumen", ["mean", "median"])
def test_ejecutor_usa_el_reductor_elegido_solo_para_la_zona(monkeypatch, resumen):
    fake = _EESerie({"NDVI": 0.6})
    fake.Reducer.median = staticmethod(lambda **k: ("median", k))
    monkeypatch.setattr(ejecutor, "ee", fake)
    log = []
    ejecutor.serie_periodo(_Col(log, 3), _sol(resumen_zona=resumen), "2024-01-01", "2024-02-01")
    reductor = next(k["reducer"] for n, k in log if n == "reduceRegion")
    fina = ("median", {"maxBuckets": MEDIANA_BUCKETS, "minBucketWidth": MEDIANA_ANCHO_MIN})
    assert reductor == ("mean" if resumen == "mean" else fina)
    assert ("median", None) in log          # la composición por fechas no cambia


def test_csv_dice_que_resumen_es():
    texto = filas_a_csv([FilaSerie("a", "b", 1, {"NDVI": 0.5}, 90.0)], ["NDVI"], "median")
    assert texto.splitlines() == ["periodo_inicio;periodo_fin;NDVI_median;n_escenas;pct_zona_con_dato",
                                  "a;b;0,5;1;90,0"]


def test_dialogo_nombra_los_dos_pasos(qtbot):
    from app.ui.dialogos.dialogo_serie import DialogoSerie
    dlg = DialogoSerie(["NDVI"], 3, resumen="median", composicion="Mediana")
    qtbot.addWidget(dlg)
    assert dlg.chart.title() == "Mediana de la zona por período (composición: mediana)"
    assert dlg.eje_y.titleText() == "Mediana de NDVI"
    otro = DialogoSerie(["NDVI"], 3, composicion="Máximo")
    qtbot.addWidget(otro)
    assert otro.chart.title() == "Media de la zona por período (composición: máximo)"


def test_solicitud_lleva_el_resumen(monkeypatch):
    import ee

    from app.ui.workers import solicitud_desde_receta
    monkeypatch.setattr(ee, "Geometry", lambda g: g)
    assert solicitud_desde_receta(_receta_serie(resumen_zona="median")).resumen_zona == "median"


def test_formulario_selector(qtbot):
    from app.dominio.receta import Producto
    from app.ui.panel_formulario import PanelFormulario
    f = PanelFormulario()
    qtbot.addWidget(f)
    fila = lambda: f._form_resto.isRowVisible(f.combo_resumen)
    assert not fila()
    f.cargar_receta(desde_json(a_json(_receta_serie(resumen_zona="median"))))
    assert fila() and f.combo_resumen.currentData() == "median"
    f.cargar_receta(desde_json(a_json(_receta_serie())))
    assert f.combo_resumen.currentData() == "mean"
    f.combo_resumen.setCurrentIndex(f.combo_resumen.findData("median"))
    with qtbot.waitSignal(f.cambiado):
        f.combo_resumen.setCurrentIndex(f.combo_resumen.findData("mean"))
    f.combo_resumen.setCurrentIndex(f.combo_resumen.findData("median"))
    f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.IMAGEN))
    assert not fila()
