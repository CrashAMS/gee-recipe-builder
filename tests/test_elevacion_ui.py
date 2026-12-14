"""F2 elevación: modo Elevación del formulario, preview/paletas y flujo completo sin excepciones."""
import json
import sys

import pytest
from PySide6.QtCore import Qt

from app.dominio.catalogo import elevacion as elev
from app.dominio.receta import Composicion, Producto
from app.dominio.receta_json import a_json, desde_json
from app.mapa.preview import PALETAS, paleta_por_derivado
from app.ui.ventana_principal import VentanaPrincipal
from tests.helpers_indices import item_lista, tildar, solo


@pytest.fixture
def ventana(qtbot, mapa_stub, monkeypatch):
    from app.gee import config
    monkeypatch.setattr(config, "hay_project_configurado", lambda: True)
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    from tests.helpers_indices import indice_inicial
    indice_inicial(v)
    v._debounce_conteo.timeout.disconnect()
    v.form.selector_aoi.tipo.setCurrentIndex(2)
    for k, val in [("oeste", -59.0), ("sur", -35.0), ("este", -58.0), ("norte", -34.0)]:
        v.form.selector_aoi._bbox[k].setValue(val)
    return v


def _a_elev(v):
    v.form.btn_fuente_elev.setChecked(True)


def _a_espectral(v):
    v.form.btn_fuente_espectral.setChecked(True)


def test_cambiar_a_elevacion_y_volver_conserva_seleccion(ventana):
    f = ventana.form
    solo(f, "NDVI")
    tildar(f, "EVI")
    sensor = f._sensor_actual().collection_id
    _a_elev(ventana)
    assert f.fuente_actual() == elev.FUENTE_ELEVACION
    assert f.indices_seleccionados() == ["elevacion"]
    assert f.lista_indices.count() == 4
    assert [f.combo_sensor.itemData(i).id for i in range(f.combo_sensor.count())] == ["GLO30", "SRTM"]
    _a_espectral(ventana)
    assert f.fuente_actual() == elev.FUENTE_ESPECTRAL
    assert f.indices_seleccionados() == ["NDVI", "EVI"]
    assert f._sensor_actual().collection_id == sensor


def test_receta_elevacion(ventana):
    f = ventana.form
    _a_elev(ventana)
    tildar(f, "pendiente")
    r = f.receta_actual()
    assert r is not None
    assert r.fuente == "elevacion" and r.sensor == "GLO30"
    assert r.indices == ["elevacion", "pendiente"]
    assert r.escala == elev.ESCALA_DEFECTO
    assert r.mascara_nubes is False and r.max_nubes_pct is None
    assert r.composicion is Composicion.MOSAICO and r.fecha_inicio == ""
    f.combo_sensor.setCurrentIndex(1)
    assert f.receta_actual().sensor == "SRTM"


def test_filas_y_serie_deshabilitadas(ventana):
    f = ventana.form
    _a_elev(ventana)
    for w in (f.fecha_inicio, f.chk_mascara, f.combo_comp, f.chk_nubes):
        assert not w.isVisibleTo(f)
    idx = f.combo_producto.findData(Producto.SERIE_TEMPORAL)
    assert not f.combo_producto.model().item(idx).isEnabled()
    _a_espectral(ventana)
    assert f.combo_comp.isVisibleTo(f)
    assert f.combo_producto.model().item(idx).isEnabled()


def test_serie_elegida_vuelve_a_imagen_en_elevacion(ventana):
    f = ventana.form
    f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.SERIE_TEMPORAL))
    _a_elev(ventana)
    assert f.producto_actual() is Producto.IMAGEN


def test_vaciar_derivados_sin_receta(ventana):
    f = ventana.form
    _a_elev(ventana)
    tildar(f, "elevacion", False)
    assert f.receta_actual() is None
    assert "derivado" in f.ultimo_error()
    assert not ventana.btn_ejecutar.isEnabled()


def test_guardar_y_cargar_receta_elevacion(ventana):
    f = ventana.form
    _a_elev(ventana)
    tildar(f, "sombreado")
    f.combo_sensor.setCurrentIndex(1)
    r = f.receta_actual()
    cargada = desde_json(a_json(r, f.selector_aoi.descriptor()))
    _a_espectral(ventana)
    assert f.fuente_actual() == elev.FUENTE_ESPECTRAL
    f.cargar_receta(cargada)
    assert f.fuente_actual() == elev.FUENTE_ELEVACION
    assert f.btn_fuente_elev.isChecked()
    assert f.indices_seleccionados() == ["elevacion", "sombreado"]
    assert f._sensor_actual().id == "SRTM"
    assert f.receta_actual() == r


def test_cargar_receta_espectral_desde_elevacion(ventana):
    f = ventana.form
    solo(f, "NDWI")
    r_esp = f.receta_actual()
    cargada = desde_json(a_json(r_esp, f.selector_aoi.descriptor()))
    _a_elev(ventana)
    f.cargar_receta(cargada)
    assert f.fuente_actual() == elev.FUENTE_ESPECTRAL
    assert f.btn_fuente_espectral.isChecked()
    assert f.receta_actual() == r_esp


def test_paletas_elevacion():
    assert "terreno" in PALETAS and "grises" in PALETAS
    assert paleta_por_derivado("elevacion") == "terreno"
    assert paleta_por_derivado("sombreado") == "grises"
    assert paleta_por_derivado("pendiente") in PALETAS
    assert paleta_por_derivado("orientacion") in PALETAS


def test_combo_banda_y_paleta_en_elevacion(ventana):
    f = ventana.form
    _a_elev(ventana)
    tildar(f, "sombreado")
    assert [ventana.combo_banda.itemData(i) for i in range(ventana.combo_banda.count())] == \
        ["elevacion", "sombreado"]
    assert ventana.combo_banda.itemText(0) == elev.rotulo_derivado("elevacion")
    assert ventana.combo_paleta.currentData() == "terreno"
    ventana.combo_banda.setCurrentIndex(1)
    assert ventana.combo_paleta.currentData() == "grises"
    _a_espectral(ventana)
    assert ventana.combo_banda.itemData(0) == f.indices_seleccionados()[0]


def test_conteo_no_corre_en_elevacion(ventana):
    _a_elev(ventana)
    ventana.form.lbl_conteo.setText("x")
    ventana._lanzar_conteo()
    assert ventana.form.lbl_conteo.text() == ""


def test_estimacion_en_elevacion(ventana):
    _a_elev(ventana)
    assert ventana.form.lbl_estimacion.text()   # tamaño por área/escala/bandas, sin errores


def test_smoke_flujo_completo_sin_excepciones(ventana, monkeypatch, tmp_path):
    errores = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: errores.append(a))
    f = ventana.form
    for _ in range(2):
        _a_elev(ventana)
        for i in range(f.combo_sensor.count()):
            f.combo_sensor.setCurrentIndex(i)
        for sn in elev.BANDAS_DERIVADOS:
            tildar(f, sn)
        for i in range(ventana.combo_banda.count()):
            ventana.combo_banda.setCurrentIndex(i)
        for i in range(f.combo_producto.count()):
            f.combo_producto.setCurrentIndex(i)
        f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.IMAGEN))
        for i in range(f.combo_salida.count()):
            f.combo_salida.setCurrentIndex(i)
        f.spin_escala.setValue(60)
        ruta = tmp_path / "e.json"
        ruta.write_text(a_json(f.receta_actual(), f.selector_aoi.descriptor()), encoding="utf-8")
        ventana._cargar_desde_archivo(str(ruta))
        for sn in elev.BANDAS_DERIVADOS:
            tildar(f, sn, False)
        _a_espectral(ventana)
        solo(f, "NDVI")
    assert errores == []
