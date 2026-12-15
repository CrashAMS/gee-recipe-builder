"""F1 — escala nativa por sensor, calendarios limitados y estimación en vivo."""
import pytest
from PySide6.QtCore import QDate

from app.ui.ventana_principal import VentanaPrincipal


@pytest.fixture
def ventana(qtbot, mapa_stub, monkeypatch):
    from app.gee import config
    monkeypatch.setattr(config, "hay_project_configurado", lambda: True)
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    from tests.helpers_indices import indice_inicial
    indice_inicial(v)
    v._debounce_preview.stop()
    v._debounce_conteo.timeout.disconnect()   # el conteo nunca dispara en tests (no toca GEE)
    return v


def _bbox(v, oeste=-59.0, sur=-35.0, este=-58.0, norte=-34.0):
    v.form.selector_aoi.tipo.setCurrentIndex(2)
    for k, val in [("oeste", oeste), ("sur", sur), ("este", este), ("norte", norte)]:
        v.form.selector_aoi._bbox[k].setValue(val)


def _elegir_sensor(form, prefijo):
    for i in range(form.combo_sensor.count()):
        if form.combo_sensor.itemData(i).collection_id.startswith(prefijo):
            form.combo_sensor.setCurrentIndex(i)
            return
    pytest.skip(f"ningún sensor {prefijo} para el índice por defecto")


def _indice_con(form, prefijo):
    from app.dominio import catalogo
    from tests.helpers_indices import solo
    for sn, ind in catalogo.cargar_catalogo().items():
        if any(s.collection_id.startswith(prefijo) for s in catalogo.sensores_para(ind)):
            solo(form, sn)
            return
    raise AssertionError(prefijo)


def test_cambiar_a_landsat_pone_30m(ventana):
    f = ventana.form
    _indice_con(f, "LANDSAT/LC08/C02")
    _elegir_sensor(f, "LANDSAT/LC08/C02")
    assert f.spin_escala.value() == 30


def test_escala_manual_se_conserva_entre_sensores_de_la_misma_resolucion(ventana):
    f = ventana.form
    _indice_con(f, "LANDSAT/LC08/C02")
    _elegir_sensor(f, "LANDSAT/LC09/C02")
    f.spin_escala.setValue(77)
    _elegir_sensor(f, "LANDSAT/LC08/C02")
    assert f.spin_escala.value() == 77


def test_escala_manual_se_repone_al_cambiar_a_otra_resolucion(ventana):
    """Revisión de dominio F2 (D4): la escala manual del sensor anterior no sobrevive a otra resolución."""
    f = ventana.form
    _indice_con(f, "LANDSAT/LC08/C02")
    _elegir_sensor(f, "COPERNICUS/S2_SR_HARMONIZED")
    f.spin_escala.setValue(77)
    _elegir_sensor(f, "LANDSAT/LC08/C02")
    assert f.spin_escala.value() == 30


def test_fechas_antes_del_inicio_del_sensor_se_avisan_sin_recortar(ventana):
    f = ventana.form
    _indice_con(f, "COPERNICUS/S2_SR")
    _elegir_sensor(f, "COPERNICUS/S2_SR_HARMONIZED")
    f.fecha_inicio.setDate(QDate(2016, 1, 1))
    assert f.fecha_inicio.date() == QDate(2016, 1, 1)
    assert "empieza el 28/03/2017" in f.lbl_fechas.text()


def test_fin_antes_de_inicio_no_se_corrige(ventana):
    f = ventana.form
    f.fecha_inicio.setDate(QDate.currentDate().addMonths(-2))
    f.fecha_fin.setDate(QDate.currentDate().addYears(-1))
    assert f.fecha_fin.date() == QDate.currentDate().addYears(-1)
    assert f.motivo_bloqueo() == "La fecha Desde tiene que ser anterior a Hasta"


def test_cambiar_bbox_actualiza_etiqueta(ventana):
    assert ventana.form.lbl_estimacion.text() == ""
    _bbox(ventana)
    assert "px" in ventana.form.lbl_estimacion.text()
    assert "MB" in ventana.form.lbl_estimacion.text()


def test_un_cambio_de_bbox_arma_la_receta_una_vez(ventana, monkeypatch):
    _bbox(ventana)
    llamadas = []
    original = ventana.form.receta_actual
    monkeypatch.setattr(ventana.form, "receta_actual",
                        lambda: llamadas.append(1) or original())
    ventana.form.selector_aoi._bbox["este"].setValue(-57.5)
    ventana._debounce_preview.stop()
    assert len(llamadas) == 1


def test_cambio_de_sensor_arma_la_receta_una_vez(ventana, monkeypatch):
    f = ventana.form
    _bbox(ventana)
    _indice_con(f, "LANDSAT/LC08/C02")
    # un sensor que también soporta máscara: el TOA la destilda y emite un `cambiado` más
    destino = next(i for i in range(f.combo_sensor.count())
                   if f.combo_sensor.itemData(i).collection_id.startswith("LANDSAT/LC08/C02"))
    llamadas = []
    original = f.receta_actual
    monkeypatch.setattr(f, "receta_actual", lambda: llamadas.append(1) or original())
    f.combo_sensor.setCurrentIndex(destino)
    ventana._debounce_preview.stop()
    assert len(llamadas) == 1


def test_fecha_posterior_al_fin_de_sensor_deprecado_se_avisa(ventana):
    f = ventana.form
    _indice_con(f, "LANDSAT/LT05/C02")
    _elegir_sensor(f, "LANDSAT/LT05/C02")
    f.fecha_inicio.setDate(QDate(2010, 1, 1))
    f.fecha_fin.setDate(QDate(2013, 1, 1))
    assert f.fecha_fin.date() == QDate(2013, 1, 1)
    assert "tiene datos hasta 2012-05-05" in f.lbl_fechas.text()


def test_desde_igual_hasta_es_invalido_y_no_se_toca(ventana):
    f = ventana.form
    _bbox(ventana)
    d = QDate.currentDate().addMonths(-3)
    f.fecha_fin.setDate(d)
    f.fecha_inicio.setDate(d)
    assert f.fecha_inicio.date() == f.fecha_fin.date() == d
    assert f.receta_actual() is None
    assert "anterior a Hasta" in f.ultimo_error()


@pytest.mark.parametrize("sensor", ["LANDSAT/LT05/C02", "LANDSAT/LE07/C02", "LANDSAT/LC09/C02"])
def test_cambiar_a_sensor_con_rango_acotado_no_recorta_fechas(ventana, sensor):
    f = ventana.form
    _bbox(ventana)
    f.fecha_inicio.setDate(QDate(2015, 1, 1))
    f.fecha_fin.setDate(QDate.currentDate())
    _indice_con(f, sensor)
    _elegir_sensor(f, sensor)
    assert f.fecha_inicio.date() == QDate(2015, 1, 1) and f.fecha_fin.date() == QDate.currentDate()
    assert f.receta_actual() is not None or f.ultimo_error()   # válida o con motivo visible


# ---------- aviso de tamaño con nivel ----------

def test_aviso_marca_nivel_y_sin_area(ventana):
    f = ventana.form
    _bbox(ventana, oeste=-58.5, sur=-34.6, este=-58.4, norte=-34.5)
    assert f.lbl_estimacion.property("nivel") == "ok"
    assert "entra por descarga directa" in f.lbl_estimacion.text()
    _bbox(ventana, oeste=-70.0, sur=-40.0, este=-55.0, norte=-25.0)
    assert f.lbl_estimacion.property("nivel") in {"aviso", "alerta"}
    assert "Drive" in f.lbl_estimacion.text()
    f.selector_aoi.set_geometria_dibujada({"type": "Point", "coordinates": [-58.0, -34.0]})
    assert f.lbl_estimacion.property("nivel") == "sin_area"
    assert "sin área" in f.lbl_estimacion.text()


# ---------- alto del selector de zona ----------

def test_stack_de_zona_mide_solo_la_pagina_visible(ventana):
    sel = ventana.form.selector_aoi
    sel.tipo.setCurrentIndex(2)                 # bbox: 4 filas
    alto_bbox = sel.stack.sizeHint().height()
    sel.tipo.setCurrentIndex(0)                 # archivo: 1 fila
    assert sel.stack.sizeHint().height() < alto_bbox


def test_tabla_sin_poligonos_explica_motivo_sin_prefijo_de_zona(ventana):
    from app.dominio.receta import Producto
    f = ventana.form
    _bbox(ventana)
    f._features_aoi = None
    idx = f.combo_producto.findData(Producto.TABLA_POLIGONOS)
    f.combo_producto.model().item(idx).setEnabled(True)
    f.combo_producto.setCurrentIndex(idx)
    assert f.receta_actual() is None
    assert f.ultimo_error().startswith("La tabla por polígono requiere")
