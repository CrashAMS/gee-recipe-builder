"""Revisión de dominio, F2: avisos del formulario para no sacar conclusiones equivocadas."""
import pytest
from PySide6.QtCore import QDate

from app.dominio import avisos, catalogo
from app.dominio.catalogo import elevacion as elev
from app.dominio.compilador import dialecto_js, dialecto_python
from app.dominio.receta import Composicion, Producto, Receta, Salida
from app.ui import workers
from tests.test_comparacion_ui import _bbox, _comparar, _fechas, ventana  # noqa: F401


def _sensor(f, cid):
    idx = next(i for i in range(f.combo_sensor.count())
               if getattr(f.combo_sensor.itemData(i), "collection_id", None) == cid)
    f.combo_sensor.setCurrentIndex(idx)


def _vis_resto(f, w):
    return f._form_resto.isRowVisible(w)


# --- D1: épocas distintas (dominio puro) ---
def test_epocas_distintas_puro():
    verano = ("2023-12-01", "2024-03-01")
    otono = ("2024-03-01", "2024-05-30")
    assert avisos.epocas_distintas(verano, otono)
    assert not avisos.epocas_distintas(("2023-01-01", "2023-03-01"), ("2024-01-01", "2024-03-01"))
    # circular: mediados de diciembre vs mediados de enero están cerca
    assert not avisos.epocas_distintas(("2023-12-10", "2023-12-20"), ("2024-01-10", "2024-01-20"))
    assert not avisos.epocas_distintas(("x", "y"), ("2024-01-01", "2024-02-01"))


def test_aviso_epocas_en_la_ui(ventana):
    f = ventana.form
    _comparar(ventana)
    _fechas(f, "2023-12-01", "2024-03-01", "2024-03-01", "2024-05-30")
    assert _vis_resto(f, f.lbl_aviso_epocas) and "épocas distintas" in f.lbl_aviso_epocas.text()
    _fechas(f, "2023-01-01", "2023-03-01", "2024-01-01", "2024-03-01")
    assert not _vis_resto(f, f.lbl_aviso_epocas)
    _fechas(f, "2023-12-01", "2024-03-01", "2024-03-01", "2024-05-30")
    f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.IMAGEN))
    assert not _vis_resto(f, f.lbl_aviso_epocas)       # solo aplica en Comparación


def test_d1_no_mueve_las_fechas_propuestas(ventana):
    f = ventana.form
    f.fecha_inicio.setDate(QDate(2023, 12, 1))
    f.fecha_fin.setDate(QDate(2024, 3, 1))
    _comparar(ventana)
    assert f.fecha_inicio_2.date() == QDate(2024, 3, 1)      # sigue el "después" consecutivo


# --- D2: Landsat 7 SLC ---
def test_slc_descripcion_y_aviso_vivo():
    p = catalogo.PERFILES["LANDSAT/LE07/C02/T1_L2"]
    assert "falla SLC" in catalogo.descripcion_sensor(p)
    assert "SLC" not in catalogo.descripcion_sensor(catalogo.PERFILES["LANDSAT/LC08/C02/T1_L2"])
    cid = "LANDSAT/LE07/C02/T1_L2"
    assert avisos.aviso_slc(cid, [("2010-01-01", "2010-12-31")], "mosaic")
    assert not avisos.aviso_slc(cid, [("2010-01-01", "2010-12-31")], "median")
    assert not avisos.aviso_slc(cid, [("2001-01-01", "2002-12-31")], "mosaic")
    assert not avisos.aviso_slc("LANDSAT/LC08/C02/T1_L2", [("2015-01-01", "2016-01-01")], "mosaic")


def test_slc_en_la_ui(ventana):
    f = ventana.form
    _sensor(f, "LANDSAT/LE07/C02/T1_L2")
    f.fecha_inicio.setDate(QDate(2010, 1, 1))
    f.fecha_fin.setDate(QDate(2010, 12, 31))
    f.combo_comp.setCurrentIndex(f.combo_comp.findData("mosaic"))
    assert f._f_sen.isRowVisible(f.lbl_aviso_calidad) and "SLC" in f.lbl_aviso_calidad.text()
    f.combo_comp.setCurrentIndex(f.combo_comp.findData("median"))
    assert not f._f_sen.isRowVisible(f.lbl_aviso_calidad)


# --- D3: MODIS sin máscara ---
def test_modis_gq_sin_mascara_sugiere_q1(ventana):
    assert "MOD09Q1" in avisos.aviso_sin_mascara("MODIS/061/MOD09GQ")
    assert "MYD09Q1" in avisos.aviso_sin_mascara("MODIS/061/MYD09GQ")
    assert avisos.aviso_sin_mascara("MODIS/061/MOD09Q1") == ""
    assert avisos.aviso_sin_mascara("COPERNICUS/S2_SR_HARMONIZED") == ""
    from tests.helpers_indices import solo
    f = ventana.form
    solo(f, "NDVI")
    _sensor(f, "MODIS/061/MOD09GQ")
    assert f._f_sen.isRowVisible(f.lbl_aviso_calidad)
    assert "Sin máscara de nubes" in f.lbl_aviso_calidad.text()
    assert f.combo_sensor.currentData().collection_id == "MODIS/061/MOD09GQ"   # no cambia solo
    _sensor(f, "MODIS/061/MOD09Q1")
    assert not f._f_sen.isRowVisible(f.lbl_aviso_calidad)


# --- D4: escala ---
def test_aviso_escala_puro():
    assert "Más fino" in avisos.aviso_escala(10, 30) and "30 m" in avisos.aviso_escala(10, 30)
    assert avisos.aviso_escala(30, 30) == "" and avisos.aviso_escala(60, 30) == ""
    assert avisos.aviso_escala(10, None) == ""


def test_escala_fina_con_landsat_avisa(ventana):
    f = ventana.form
    _sensor(f, "LANDSAT/LC08/C02/T1_L2")
    assert not _vis_resto(f, f.lbl_aviso_escala)
    f.spin_escala.setValue(10)
    assert _vis_resto(f, f.lbl_aviso_escala) and "Más fino" in f.lbl_aviso_escala.text()
    f.spin_escala.setValue(30)
    assert not _vis_resto(f, f.lbl_aviso_escala)


def test_cambiar_de_sensor_con_escala_manual_repone_la_nativa(ventana):
    f = ventana.form
    _sensor(f, "COPERNICUS/S2_SR_HARMONIZED")
    f.spin_escala.setValue(20)
    _sensor(f, "LANDSAT/LC08/C02/T1_L2")
    assert f.spin_escala.value() == 30
    assert _vis_resto(f, f.lbl_aviso_escala) and "Escala repuesta a 30 m" in f.lbl_aviso_escala.text()
    f.spin_escala.setValue(45)                       # tocar la escala borra el mensaje
    assert not _vis_resto(f, f.lbl_aviso_escala)


def test_cambiar_de_sensor_sin_escala_manual_no_avisa(ventana):
    f = ventana.form
    _sensor(f, "COPERNICUS/S2_SR_HARMONIZED")
    _sensor(f, "LANDSAT/LC08/C02/T1_L2")
    assert f.spin_escala.value() == 30 and not _vis_resto(f, f.lbl_aviso_escala)


# --- D5: DEM es modelo de superficie ---
def test_dem_nota_de_superficie_en_ui_y_script():
    assert "árboles y edificios" in avisos.NOTA_SUPERFICIE
    r = Receta(sensor="GLO30", indices=["pendiente"], geometria={"type": "Polygon", "coordinates": [[
        [-58.5, -34.6], [-58.4, -34.6], [-58.4, -34.5], [-58.5, -34.5], [-58.5, -34.6]]]},
        fecha_inicio="2023-01-01", fecha_fin="2023-12-31", mascara_nubes=False,
        composicion=Composicion.MEDIANA, salida=Salida.DESCARGA, escala=30, fuente=elev.FUENTE_ELEVACION)
    for texto in (dialecto_js.compilar(r), dialecto_python.compilar(r)):
        assert "Modelo de superficie: incluye árboles y edificios" in texto


def test_dem_nota_en_la_descripcion_de_la_ui(ventana):
    f = ventana.form
    f.btn_fuente_elev.setChecked(True)
    assert "árboles y edificios" in f.lbl_desc.text()


# --- D6: NDWI / NDMI ---
def test_nota_ndwi_ndmi():
    assert "McFeeters" in avisos.nota_indice("NDWI") and "NDMI" in avisos.nota_indice("NDWI")
    assert "NDWI" in avisos.nota_indice("NDMI")
    assert avisos.nota_indice("NDVI") == ""


def test_descripcion_ui_de_ndwi(ventana):
    from tests.helpers_indices import solo
    f = ventana.form
    solo(f, "NDWI")
    assert "agua abierta" in f.lbl_desc.text()
    solo(f, "NDVI")
    assert "agua abierta" not in f.lbl_desc.text()


# --- D7: conteo por período en Comparación ---
def test_texto_conteo_comparacion():
    assert avisos.texto_conteo_comparacion(4, 7) == "Antes: 4 escenas · Después: 7 escenas"


def test_conteo_en_comparacion_se_lanza_y_se_muestra(ventana):
    f = ventana.form
    _bbox(f)
    _comparar(ventana)
    g = ventana._gen_conteo
    ventana._lanzar_conteo()
    assert ventana._gen_conteo == g + 1 and f.lbl_conteo.text() == "Contando escenas…"
    ventana._on_conteo_ok((ventana._gen_conteo, 4, None, 7, None))
    assert f.lbl_conteo.text() == "Antes: 4 escenas · Después: 7 escenas"
    assert f.lbl_conteo.property("nivel") == ""
    ventana._on_conteo_ok((ventana._gen_conteo, 4, None, 0, None))
    assert f.lbl_conteo.property("nivel") == "alerta"
    ventana._on_conteo_ok((ventana._gen_conteo, 0, None))      # caso simple con 0: también resalta
    assert f.lbl_conteo.property("nivel") == "alerta"


def test_worker_conteo_cuenta_los_dos_periodos(monkeypatch):
    r = Receta(sensor="COPERNICUS/S2_SR_HARMONIZED", indices=["NBR"], geometria={"type": "Polygon", "coordinates": []},
               fecha_inicio="2023-01-01", fecha_fin="2023-02-01", mascara_nubes=False,
               composicion=Composicion.MEDIANA, salida=Salida.DESCARGA, escala=30,
               producto=Producto.COMPARACION, fecha_inicio_2="2024-01-01", fecha_fin_2="2024-02-01")
    import dataclasses
    from app.gee import ejecutor
    sol = ejecutor.SolicitudEjecucion(collection_id=r.sensor, aoi=None, fecha_inicio=r.fecha_inicio,
                                      fecha_fin=r.fecha_fin, indices=["NBR"], mascara_nubes=False,
                                      reduccion="median", scale=30)
    vistos = []

    def contar(s, u):
        vistos.append((s.fecha_inicio, s.fecha_fin))
        return (3, 1) if len(vistos) == 1 else (9, 2)
    monkeypatch.setattr(workers.auth, "asegurar_sesion", lambda p=None: "proj")
    monkeypatch.setattr(workers, "solicitud_desde_receta", lambda rr: sol)
    monkeypatch.setattr(workers.ejecutor, "contar_imagenes", contar)
    w = workers.WorkerConteo(r, generacion=3, umbral=20)
    recibido = []
    w.senales.terminado.connect(recibido.append)
    w.run()
    assert recibido == [(3, 3, 1, 9, 2)]
    assert vistos == [("2023-01-01", "2023-02-01"), ("2024-01-01", "2024-02-01")]
    assert dataclasses.is_dataclass(sol)
