"""F1 pulido-usuarios — nada cambia en silencio: fechas, máscara, arranque, coordenadas, sensor, grises."""
import sys

import pytest
from PySide6.QtCore import QDate, Qt

from app.ui.ventana_principal import VentanaPrincipal
from tests.helpers_indices import item_lista, solo, tildar


@pytest.fixture
def ventana(qtbot, mapa_stub, monkeypatch):
    from app.gee import config
    monkeypatch.setattr(config, "hay_project_configurado", lambda: True)
    errores = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: errores.append(a))   # slots sin excepciones
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    v._debounce_preview.stop()
    v._debounce_conteo.timeout.disconnect()
    v._errores_slots = errores
    return v


def _bbox(v, oeste=-62.1, sur=-38.2, este=-61.9, norte=-38.0):
    v.form.selector_aoi.tipo.setCurrentIndex(2)
    for k, val in [("oeste", oeste), ("sur", sur), ("este", este), ("norte", norte)]:
        v.form.selector_aoi._bbox[k].setValue(val)


def _listo(v):
    solo(v.form, "NDVI")
    _bbox(v)


def _elegir_sensor(form, collection_id):
    for i in range(form.combo_sensor.count()):
        if form.combo_sensor.itemData(i).collection_id == collection_id:
            form.combo_sensor.setCurrentIndex(i)
            return
    pytest.skip(collection_id)


def test_arranque_sin_indice_y_estado_vacio(ventana):
    f = ventana.form
    assert f.indices_seleccionados() == []
    assert "Buscá y tildá uno o más índices" in f.chips_indices._vacio.text()
    assert f.receta_actual() is None
    assert not ventana.btn_ejecutar.isEnabled()


def test_fechas_invertidas_no_se_corrigen_y_bloquean(ventana):
    f = ventana.form
    _listo(ventana)
    assert f.receta_actual() is not None
    f.fecha_inicio.setDate(QDate(2023, 6, 1))
    f.fecha_fin.setDate(QDate(2023, 1, 1))
    assert f.fecha_inicio.date() == QDate(2023, 6, 1) and f.fecha_fin.date() == QDate(2023, 1, 1)
    assert f.receta_actual() is None
    assert f.ultimo_error() == "La fecha Desde tiene que ser anterior a Hasta"
    assert not f.lbl_fechas.isHidden() and "anterior a Hasta" in f.lbl_fechas.text()
    assert not ventana.btn_ejecutar.isEnabled()
    f.fecha_fin.setDate(QDate(2023, 12, 1))
    assert f.receta_actual() is not None and f.lbl_fechas.isHidden()
    assert ventana.btn_ejecutar.isEnabled()
    assert ventana._errores_slots == []


def test_fecha_fuera_del_rango_del_sensor_se_avisa_sin_recortar(ventana):
    f = ventana.form
    _listo(ventana)
    _elegir_sensor(f, "COPERNICUS/S2_SR")
    f.fecha_inicio.setDate(QDate(2016, 1, 1))
    f.fecha_fin.setDate(QDate(2018, 1, 1))
    assert f.fecha_inicio.date() == QDate(2016, 1, 1)
    assert f.receta_actual() is None
    assert f.ultimo_error().endswith("tiene datos desde 2017-03-28")
    assert "tiene datos desde 2017-03-28" in f.lbl_fechas.text()
    assert not ventana.btn_ejecutar.isEnabled()


def test_mascara_tildada_por_defecto_y_respeta_destildado_manual(ventana):
    f = ventana.form
    _listo(ventana)
    sin = "COPERNICUS/S2"
    _elegir_sensor(f, "COPERNICUS/S2_SR")
    assert f.chk_mascara.isChecked()
    _elegir_sensor(f, sin)                      # sensor sin máscara automática
    assert not f.chk_mascara.isEnabled() and not f.chk_mascara.isChecked()
    _elegir_sensor(f, "COPERNICUS/S2_SR")       # vuelve a uno que la soporta: se tilda sola
    assert f.chk_mascara.isEnabled() and f.chk_mascara.isChecked()
    f.chk_mascara.click()                       # el usuario la destilda a mano
    assert not f.chk_mascara.isChecked()
    _elegir_sensor(f, "COPERNICUS/S2")
    _elegir_sensor(f, "COPERNICUS/S2_SR")
    assert not f.chk_mascara.isChecked()        # respeta su elección


def test_coordenadas_fuera_de_rango_y_resumen(ventana):
    f = ventana.form
    solo(f, "NDVI")
    sel = f.selector_aoi
    _bbox(ventana, oeste=-62.1, sur=-38.2, este=-61.9, norte=-38.0)
    assert f.receta_actual() is not None
    assert sel._lbl_bbox.text().startswith("Centro: 38,1° S · 62,0° O — ≈ ")
    assert sel._lbl_bbox.text().endswith("km²")
    assert ventana._mapa.bbox_mostrado == (-62.1, -38.2, -61.9, -38.0)   # rectángulo + centrado en el mapa
    sel._bbox["sur"].setValue(-138.0)           # no se recorta en silencio
    assert sel._bbox["sur"].value() == -138.0
    assert f.receta_actual() is None
    assert "Latitud fuera de rango" in f.ultimo_error()
    assert "Latitud fuera de rango" in sel._lbl_bbox.text()
    assert ventana._mapa.bbox_mostrado is None
    sel._bbox["sur"].setValue(-38.2)
    sel._bbox["oeste"].setValue(-262.0)
    assert "Longitud fuera de rango" in f.ultimo_error()
    assert ventana._errores_slots == []


def test_aviso_cuando_el_sensor_cambia_por_un_indice_nuevo(ventana):
    f = ventana.form
    solo(f, "AFRI1600")
    _elegir_sensor(f, "LANDSAT/LC08/C01/T1_SR")
    assert f.lbl_aviso_sensor.isHidden()
    tildar(f, "ARI")                            # ARI no existe en Landsat 8
    assert "ARI" in f.indices_seleccionados()
    assert f.combo_sensor.currentData().collection_id != "LANDSAT/LC08/C01/T1_SR"
    txt = f.lbl_aviso_sensor.text()
    assert not f.lbl_aviso_sensor.isHidden()
    assert txt.startswith(f"Cambié a {f.combo_sensor.currentText()} porque ARI no existe en ")
    assert txt.endswith("sacá ARI.")
    f.combo_sensor.activated.emit(0)            # el usuario elige sensor: el aviso se borra
    assert f.lbl_aviso_sensor.isHidden()


def test_indices_grises_dicen_el_motivo_en_el_texto(ventana):
    f = ventana.form
    solo(f, "AFRI1600")
    assert not item_lista(f, "CCI").flags() & Qt.ItemFlag.ItemIsEnabled
    assert item_lista(f, "CCI").text().endswith(" — no disponible con la selección")
    assert item_lista(f, "NDVI").text() == "★ NDVI — " + item_lista(f, "NDVI").text().split(" — ", 1)[1]
    assert "no disponible" not in item_lista(f, "NDVI").text()
    f._cambiar_seleccion("AFRI1600", False)     # sin selección vuelven a estar disponibles
    assert "no disponible" not in item_lista(f, "CCI").text()
