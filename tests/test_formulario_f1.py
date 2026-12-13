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
    for i in range(form.combo_indice.count()):
        from app.dominio import catalogo
        sens = catalogo.sensores_para(form.combo_indice.itemData(i))
        if any(s.collection_id.startswith(prefijo) for s in sens):
            form.combo_indice.setCurrentIndex(i)
            return
    raise AssertionError(prefijo)


def test_cambiar_a_landsat_pone_30m(ventana):
    f = ventana.form
    _indice_con(f, "LANDSAT/LC08/C02")
    _elegir_sensor(f, "LANDSAT/LC08/C02")
    assert f.spin_escala.value() == 30


def test_escala_manual_se_conserva_al_cambiar_sensor(ventana):
    f = ventana.form
    _indice_con(f, "LANDSAT/LC08/C02")
    f.combo_sensor.setCurrentIndex(0)
    f.spin_escala.setValue(77)
    _elegir_sensor(f, "LANDSAT/LC08/C02")
    assert f.spin_escala.value() == 77


def test_min_calendarios_es_inicio_del_sensor(ventana):
    f = ventana.form
    _indice_con(f, "COPERNICUS/S2_SR")
    _elegir_sensor(f, "COPERNICUS/S2_SR_HARMONIZED")
    assert f.fecha_inicio.minimumDate() == QDate(2017, 3, 28)
    assert f.fecha_fin.minimumDate() == f.fecha_inicio.date().addDays(1)
    assert f.fecha_inicio.date() >= QDate(2017, 3, 28)


def test_fin_no_puede_quedar_antes_de_inicio(ventana):
    f = ventana.form
    f.fecha_inicio.setDate(QDate.currentDate().addMonths(-2))
    f.fecha_fin.setDate(QDate.currentDate().addYears(-1))
    assert f.fecha_fin.date() > f.fecha_inicio.date()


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
    destino = (f.combo_sensor.currentIndex() + 1) % f.combo_sensor.count()
    llamadas = []
    original = f.receta_actual
    monkeypatch.setattr(f, "receta_actual", lambda: llamadas.append(1) or original())
    f.combo_sensor.setCurrentIndex(destino)
    ventana._debounce_preview.stop()
    assert len(llamadas) == 1


def test_max_calendarios_de_sensor_deprecado(ventana):
    f = ventana.form
    _indice_con(f, "LANDSAT/LT05/C02")
    _elegir_sensor(f, "LANDSAT/LT05/C02")
    assert f.fecha_fin.maximumDate() == QDate(2012, 5, 5)


# ---------- Hasta >= Desde + 1 día, también en el borde del rango del sensor ----------

def test_desde_igual_hasta_es_imposible(ventana):
    f = ventana.form
    d = QDate.currentDate().addMonths(-3)
    f.fecha_fin.setDate(d)
    f.fecha_inicio.setDate(d)
    assert f.fecha_inicio.date() < f.fecha_fin.date()
    f.fecha_inicio.setDate(QDate.currentDate().addMonths(-6))
    f.fecha_fin.setDate(f.fecha_inicio.date())
    assert f.fecha_fin.date() == f.fecha_inicio.date().addDays(1)


@pytest.mark.parametrize("sensor", ["LANDSAT/LT05/C02", "LANDSAT/LE07/C02", "LANDSAT/LC09/C02"])
def test_cambiar_a_sensor_con_rango_acotado_deja_receta_valida(ventana, sensor):
    """Con fechas fuera del rango del sensor, el clamp nunca deja Desde == Hasta."""
    f = ventana.form
    _bbox(ventana)
    f.fecha_inicio.setDate(QDate(2015, 1, 1))
    f.fecha_fin.setDate(QDate.currentDate())
    _indice_con(f, sensor)
    _elegir_sensor(f, sensor)
    assert f.fecha_inicio.date() < f.fecha_fin.date()
    assert f.receta_actual() is not None and f.ultimo_error() is None


def test_error_de_fechas_se_explica_en_vez_de_escapar(ventana, monkeypatch):
    """Si el constraint fallara, receta_actual devuelve None con el motivo (no levanta)."""
    f = ventana.form
    _bbox(ventana)
    monkeypatch.setattr(type(f.fecha_fin), "date", lambda self: QDate(2000, 1, 1))
    assert f.receta_actual() is None
    assert "al menos un día" in f.ultimo_error()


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
