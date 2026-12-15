"""Fechas que no cambian solas, validación al terminar de tipear y sensor que avisa y explica."""
import pytest
from PySide6.QtCore import QDate

from app.dominio.receta import Producto
from app.ui.ventana_principal import VentanaPrincipal


@pytest.fixture
def form(qtbot, mapa_stub, monkeypatch):
    from app.gee import config
    monkeypatch.setattr(config, "hay_project_configurado", lambda: True)
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    from tests.helpers_indices import indice_inicial
    indice_inicial(v)
    v._debounce_preview.stop()
    v._debounce_conteo.timeout.disconnect()
    return v.form


def _comparar(f):
    f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.COMPARACION))


def test_comparacion_conserva_fechas_editadas(form):
    f = form
    f.fecha_inicio.setDate(QDate(2015, 1, 1))
    f.fecha_fin.setDate(QDate(2015, 12, 31))
    _comparar(f)
    assert f.fecha_inicio.date() == QDate(2015, 1, 1) and f.fecha_fin.date() == QDate(2015, 12, 31)
    assert f.fecha_inicio_2.date() == QDate(2015, 12, 31)
    assert f.fecha_fin_2.date() == QDate(2016, 12, 29)
    assert not f.lbl_info_fechas.isHidden() and "Completé el período 'después'" in f.lbl_info_fechas.text()
    f.fecha_fin_2.setDate(QDate(2016, 6, 1))                 # el usuario toca: se borra el aviso
    assert f.lbl_info_fechas.isHidden()


def test_comparacion_editada_sin_lugar_corre_antes(form):
    f = form
    hoy = QDate.currentDate()
    f.fecha_inicio.setDate(hoy.addDays(-30))
    f.fecha_fin.setDate(hoy)
    _comparar(f)
    assert f.fecha_inicio_2.date() == hoy.addDays(-30) and f.fecha_fin_2.date() == hoy
    assert "Corrí 'antes'" in f.lbl_info_fechas.text()


def test_comparacion_sin_editar_usa_default_y_avisa(form):
    f = form
    _comparar(f)
    assert f.fecha_fin_2.date() == QDate.currentDate()
    assert f.fecha_fin.date() < f.fecha_inicio_2.date() or f.fecha_fin.date() == f.fecha_inicio_2.date()
    assert not f.lbl_info_fechas.isHidden()
    f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.IMAGEN))
    assert f.lbl_info_fechas.isHidden()


def test_fechas_validan_al_terminar_de_tipear(form):
    for de in (form.fecha_inicio, form.fecha_fin, form.fecha_inicio_2, form.fecha_fin_2):
        assert de.keyboardTracking() is False


def test_nbr_2015_con_s2_sugiere_landsat_y_el_boton_cambia_el_sensor(form):
    f = form
    from tests.helpers_indices import solo
    solo(f, "NBR")
    f.fecha_inicio.setDate(QDate(2015, 1, 1))
    f.fecha_fin.setDate(QDate(2015, 12, 31))
    txt = f.lbl_fechas.text()
    assert "Sentinel-2 SR empieza el 28/03/2017" in txt and "2015" in txt
    assert "Landsat 8 (desde 2013)" in txt and "Landsat 7 (desde 1999)" in txt and "C2 L2" not in txt
    assert f.motivo_bloqueo() is not None
    assert not f.btn_usar_sugerido.isHidden() and f.btn_usar_sugerido.text() == "Usar Landsat 8"
    f.btn_usar_sugerido.click()
    assert f.combo_sensor.currentData().collection_id.startswith("LANDSAT/LC08")
    assert "Cambié a Landsat 8 porque Sentinel-2 SR no tiene datos en esas fechas." in f.lbl_aviso_sensor.text()
    assert f.motivo_bloqueo() is None and f.btn_usar_sugerido.isHidden()


def test_descripcion_visible_del_sensor_explica_sr(form):
    f = form
    from tests.helpers_indices import solo
    solo(f, "NBR")
    assert "SR = reflectancia de superficie" in f.lbl_desc_sensor.text()
    assert not f.lbl_desc_sensor.isHidden()


def test_serie_con_demasiados_periodos_avisa_y_sugiere(form):
    f = form
    f.fecha_inicio.setDate(QDate(2013, 8, 1))
    f.fecha_fin.setDate(QDate(2020, 1, 1))
    f.combo_sensor.setCurrentIndex(f.combo_sensor.findText("Landsat 8 C2 L2 (T1)"))
    f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.SERIE_TEMPORAL))
    f.combo_periodo.setCurrentIndex(f.combo_periodo.findData("16_dias"))
    msg = f.motivo_bloqueo()
    assert msg and "147 períodos" in msg and "Anual (7)" in msg
    assert f.lbl_fechas.text() == msg
    f.combo_periodo.setCurrentIndex(f.combo_periodo.findData("anual"))
    assert f.motivo_bloqueo() is None


def test_cambiar_anio_en_calendario_cambia_la_fecha(form):
    from PySide6.QtCore import QDate
    de = form.fecha_inicio
    de.setDate(QDate(2025, 12, 15))
    de.calendarWidget().setCurrentPage(2014, 12)     # el usuario escribe 2014 en el año
    assert de.date() == QDate(2014, 12, 15)
    de.calendarWidget().setCurrentPage(2015, 2)      # febrero: el día se ajusta al mes
    assert de.date() == QDate(2015, 2, 15)
    de.setDate(QDate(2024, 1, 31))
    de.calendarWidget().setCurrentPage(2023, 2)
    assert de.date() == QDate(2023, 2, 28)
