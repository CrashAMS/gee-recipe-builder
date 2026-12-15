"""F3 pulido-usuarios — satélites limpios, default, tooltips, sinónimos, siglas y ★."""
import pytest
from PySide6.QtCore import Qt

from app.dominio import catalogo
from app.dominio.receta_json import RecetaCargada
from app.ui.ventana_principal import VentanaPrincipal
from tests.helpers_indices import item_lista, solo
from tests.test_cargar_receta import BBOX, _bbox_receta


@pytest.fixture
def ventana(qtbot, mapa_stub, monkeypatch, tmp_path):
    from app.gee import config
    monkeypatch.setattr(config, "hay_project_configurado", lambda: True)
    monkeypatch.setenv("APPDATA", str(tmp_path / "cfg"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    v._debounce_preview.stop()
    v._debounce_conteo.timeout.disconnect()
    return v


def _ids(f):
    return [f.combo_sensor.itemData(i).collection_id for i in range(f.combo_sensor.count())]


def test_lista_sin_deprecadas_y_con_orden(ventana):
    f = ventana.form
    solo(f, "NDVI")
    ids = _ids(f)
    assert ids and not any("/C01/" in i or "/006/" in i for i in ids)
    assert ids[0] == "COPERNICUS/S2_SR_HARMONIZED"
    assert f.combo_sensor.itemText(0) == "Sentinel-2 SR · recomendado"
    assert ids.index("LANDSAT/LC09/C02/T1_L2") < ids.index("LANDSAT/LC08/C02/T1_L2") < ids.index("LANDSAT/LE07/C02/T1_L2")
    assert ids.index("LANDSAT/LC08/C02/T1_L2") < ids.index("LANDSAT/LC08/C02/T2_L2") < ids.index("LANDSAT/LE07/C02/T1_L2")
    assert ids.index("LANDSAT/LE07/C02/T1_L2") < ids.index("MODIS/061/MOD09GQ")
    assert "Tier 2, menor calidad geométrica" in catalogo.PERFILES["LANDSAT/LC08/C02/T2_L2"].display_name
    assert "sin corrección atmosférica" in catalogo.PERFILES["COPERNICUS/S2"].display_name
    assert "/C01/" in "".join(catalogo.PERFILES)        # el catálogo del compilador no se toca


def test_default_es_s2_sr_harmonizado(ventana):
    f = ventana.form
    solo(f, "NDVI")
    assert f.combo_sensor.currentData().collection_id == "COPERNICUS/S2_SR_HARMONIZED"
    solo(f, "AFRI1600")
    assert f.combo_sensor.currentData().collection_id == "COPERNICUS/S2_SR_HARMONIZED"
    p = catalogo.sensores_ofrecidos(["NDVI"])
    sin_s2 = [s for s in p if not s.collection_id.startswith("COPERNICUS/")]
    assert catalogo.elegir_default(sin_s2).collection_id == "LANDSAT/LC09/C02/T1_L2"
    sin_l9 = [s for s in sin_s2 if "LC09" not in s.collection_id]
    assert catalogo.elegir_default(sin_l9).collection_id == "LANDSAT/LC08/C02/T1_L2"


def test_tooltips_de_sensor(ventana):
    f = ventana.form
    solo(f, "NDVI")
    tip = f.combo_sensor.itemData(0, Qt.ItemDataRole.ToolTipRole)
    assert "10 m" in tip and "2017" in tip and "admite máscara" in tip and "SR" in tip
    k = _ids(f).index("COPERNICUS/S2_HARMONIZED")
    assert "TOA" in f.combo_sensor.itemData(k, Qt.ItemDataRole.ToolTipRole)
    k = _ids(f).index("LANDSAT/LC08/C02/T2_L2")
    assert "Tier 2" in f.combo_sensor.itemData(k, Qt.ItemDataRole.ToolTipRole)


def test_receta_vieja_c1_abre_con_equivalente_y_aviso(ventana):
    r = _bbox_receta(sensor="LANDSAT/LC08/C01/T1_SR", mascara_nubes=True)
    avisos = ventana.form.cargar_receta(RecetaCargada(r, BBOX))
    assert ventana.form.combo_sensor.currentData().collection_id == "LANDSAT/LC08/C02/T1_L2"
    assert any("discontinuada por Google" in a and "Landsat 8 C2 L2" in a for a in avisos)


def test_receta_vieja_modis_006_pasa_a_061(ventana):
    r = _bbox_receta(sensor="MODIS/006/MOD09GQ")
    avisos = ventana.form.cargar_receta(RecetaCargada(r, BBOX))
    assert ventana.form.combo_sensor.currentData().collection_id == "MODIS/061/MOD09GQ"
    assert any("discontinuada" in a for a in avisos)


def test_compilador_entiende_ids_viejos():
    assert catalogo.equivalente_vigente("LANDSAT/LT05/C01/T2_SR") == "LANDSAT/LT05/C02/T2_L2"
    assert catalogo.equivalente_vigente("COPERNICUS/S2_SR") == "COPERNICUS/S2_SR_HARMONIZED"
    assert catalogo.equivalente_vigente("COPERNICUS/S2") == "COPERNICUS/S2_HARMONIZED"
    assert catalogo.equivalente_vigente("COPERNICUS/S2_SR_HARMONIZED") is None
    assert catalogo.PERFILES["COPERNICUS/S2_SR"].deprecada
    assert catalogo.PERFILES["LANDSAT/LC08/C01/T1_SR"].deprecada


def test_sinonimos():
    assert "NBR" in [i.short_name for i in catalogo.buscar("incendio")]
    assert "NBR" in [i.short_name for i in catalogo.buscar("Fuego")]
    assert "MNDWI" in [i.short_name for i in catalogo.buscar("laguna")]
    assert "NDVI" in [i.short_name for i in catalogo.buscar("bosque")]
    assert "NDSI" in [i.short_name for i in catalogo.buscar("nieve")]
    assert catalogo.buscar("zzzzqq") == []


def test_estandar_primero_y_marcado(ventana):
    nombres = [i.short_name for i in catalogo.buscar("vegetacion")]
    assert nombres[:3] == ["NDVI", "EVI", "SAVI"]
    assert [i.short_name for i in catalogo.buscar(dominio="burn")][:2] == ["NBR", "BAI"]
    f = ventana.form
    solo(f, "NDVI")
    it = item_lista(f, "NDVI")
    assert it.text().startswith("★ NDVI")
    assert it.toolTip() and "De uso frecuente" in it.toolTip()
    assert not item_lista(f, "AFRI1600").text().startswith("★")


def test_descripcion_con_siglas_y_dominio(ventana):
    f = ventana.form
    solo(f, "NDVI")
    t = f.lbl_desc.text()
    assert "N = infrarrojo cercano" in t and "R = rojo" in t and "Vegetación" in t
