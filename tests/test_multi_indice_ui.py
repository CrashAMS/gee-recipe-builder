"""F7 - formulario multi-indice: lista checkable, interseccion de sensores, params agrupados,
combo de banda del preview. Headless, sin GEE."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from app.dominio import catalogo
from app.dominio.aoi import desde_bbox
from app.dominio.receta import Receta
from app.dominio.receta_json import RecetaCargada
from app.ui.ventana_principal import VentanaPrincipal
from tests.helpers_indices import item_lista, solo, tildar

BBOX = {"tipo": "bbox", "oeste": -59.0, "sur": -35.0, "este": -58.0, "norte": -34.0}


@pytest.fixture
def ventana(qtbot, mapa_stub, monkeypatch):
    from app.gee import config
    monkeypatch.setattr(config, "hay_project_configurado", lambda: True)
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    v._debounce_conteo.timeout.disconnect()   # el conteo nunca dispara en tests (no toca GEE)
    # AOI valida para que receta_actual() no sea None
    v.form.selector_aoi.tipo.setCurrentIndex(2)
    for k, val in [("oeste", -59.0), ("sur", -35.0), ("este", -58.0), ("norte", -34.0)]:
        v.form.selector_aoi._bbox[k].setValue(val)
    return v


def _item(form, sn):
    return item_lista(form, sn)


def _principal(form, sn):
    solo(form, sn)


def _tildar(form, sn, marcar=True):
    tildar(form, sn, marcar)


def _receta(**kw):
    base = dict(sensor="COPERNICUS/S2_SR_HARMONIZED", indices=["NDVI"],
                geometria=desde_bbox(-59.0, -35.0, -58.0, -34.0),
                fecha_inicio="2024-01-01", fecha_fin="2024-02-01", mascara_nubes=True,
                composicion="mean", salida="preview", escala=20)
    base.update(kw)
    return Receta(**base)


def test_tildar_extra_arma_receta_con_dos_indices(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "EVI")
    assert f.indices_seleccionados() == ["NDVI", "EVI"]
    r = f.receta_actual()
    assert r.indices == ["NDVI", "EVI"] and r.indices[0] == "NDVI"
    assert f.chips_indices.textos() == ["NDVI", "EVI"]


def test_extras_en_orden_de_tildado(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "NDWI")
    _tildar(f, "EVI")
    assert f.indices_seleccionados() == ["NDVI", "NDWI", "EVI"]


def test_elegir_otro_no_reemplaza_el_primero(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "NDWI")
    assert f.indices_seleccionados() == ["NDVI", "NDWI"]
    assert f.receta_actual().indices == ["NDVI", "NDWI"]


def test_destildar_principal_promueve_al_siguiente(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "NDWI")
    _tildar(f, "EVI")
    _tildar(f, "NDVI", marcar=False)
    assert f.indices_seleccionados() == ["NDWI", "EVI"]
    assert f._indice_actual().short_name == "NDWI"
    assert f.chips_indices.chip("NDWI").property("principal") is True
    assert f.chips_indices.chip("EVI").property("principal") is False


def test_x_del_chip_destilda(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "NDWI")
    f.chips_indices.chip("NDWI").click()
    assert f.indices_seleccionados() == ["NDVI"]
    assert _item(f, "NDWI").checkState() == Qt.CheckState.Unchecked
    assert f.chips_indices.textos() == ["NDVI"]


def test_chips_siguen_aunque_el_filtro_oculte_la_seleccion(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "EVI")
    f.edit_buscar.setText("zzzzqqqq")
    assert f.lista_indices.count() == 0
    assert f.chips_indices.textos() == ["NDVI", "EVI"]
    assert f.indices_seleccionados() == ["NDVI", "EVI"]
    f.chips_indices.chip("EVI").click()                  # se puede quitar aunque la lista no lo muestre
    assert f.indices_seleccionados() == ["NDVI"]


def test_destildar_todo_deja_receta_invalida_y_boton_deshabilitado(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "NDVI", marcar=False)
    assert f.indices_seleccionados() == []
    assert f.receta_actual() is None
    assert f.ultimo_error() == "Elegí al menos un índice."
    assert not ventana.btn_ejecutar.isEnabled()
    assert "al menos un índice" in f.lbl_desc.text()
    _tildar(f, "NDWI")                                   # al volver a elegir, se rehabilita
    assert ventana.btn_ejecutar.isEnabled()
    assert f.receta_actual() is not None


def test_filtrar_buscador_no_pierde_la_seleccion(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "EVI")
    f.edit_buscar.setText("ndvi")
    assert _item(f, "EVI") is None                      # EVI ya no esta en la lista filtrada
    assert f.indices_seleccionados() == ["NDVI", "EVI"]
    f.edit_buscar.setText("")
    assert _item(f, "EVI").checkState() == Qt.CheckState.Checked


def test_item_sin_sensor_en_comun_sigue_habilitado(ventana):
    f = ventana.form
    _principal(f, "ARI")                                 # ARI y DBI no comparten sensor
    it = _item(f, "DBI")
    assert it.flags() & Qt.ItemFlag.ItemIsEnabled
    assert "sin sensor en común" not in it.toolTip()
    _tildar(f, "DBI")                                    # se puede tildar: el sensor avisa
    assert f.indices_seleccionados() == ["ARI", "DBI"]


def test_sensores_son_la_interseccion(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "EVI")
    ids = [f.combo_sensor.itemData(i).collection_id for i in range(f.combo_sensor.count())
           if f.combo_sensor.model().item(i).isEnabled()]
    assert ids == [s.collection_id for s in catalogo.sensores_ofrecidos(["NDVI", "EVI"])]
    assert "MODIS/006/MOD09GQ" in [s.collection_id for s in catalogo.sensores_para("NDVI")]
    assert "MODIS/006/MOD09GQ" not in ids


def test_parametro_compartido_tiene_un_solo_spinbox_y_valores_planos(ventana):
    f = ventana.form
    _principal(f, "EVI")                                 # EVI: C1 C2 L g
    _tildar(f, "SARVI")                                  # SARVI: L (compartido con EVI)
    assert list(f.panel_params._spins) == ["C1", "C2", "L", "g"]
    assert set(f.panel_params.valores()) == {"C1", "C2", "L", "g"}
    textos = [lbl.text() for lbl in f.panel_params.findChildren(QLabel)]
    assert any("L (compartido con EVI)" in t for t in textos)
    assert set(f.receta_actual().parametros) == {"C1", "C2", "L", "g"}


def test_savi_tiene_su_propio_L_distinto_del_de_evi(ventana):
    """Revisión de dominio #14: SAVI = 0,5 (Huete 1988) y EVI = 1; ya no comparten el parámetro."""
    f = ventana.form
    _principal(f, "EVI")
    _tildar(f, "SAVI")
    assert set(f.panel_params._spins) == {"C1", "C2", "L", "g", "SAVI.L"}
    v = f.panel_params.valores()
    assert v["L"] == pytest.approx(1.0) and v["SAVI.L"] == pytest.approx(0.5)
    f.panel_params._spins["L"].setValue(0.7)             # tocar el de EVI no mueve el de SAVI
    assert f.panel_params.valores()["SAVI.L"] == pytest.approx(0.5)
    assert f.receta_actual().parametros["SAVI.L"] == pytest.approx(0.5)


def test_tildar_conserva_parametros_editados(ventana):
    f = ventana.form
    _principal(f, "EVI")
    f.panel_params._spins["L"].setValue(0.7)
    _tildar(f, "SAVI")
    assert f.panel_params.valores()["L"] == pytest.approx(0.7)


def test_cargar_receta_con_tres_indices_restaura_todo(ventana):
    r = _receta(indices=["NDVI", "EVI", "NDWI"], parametros={"L": 0.9, "g": 2.0})
    avisos = ventana.form.cargar_receta(RecetaCargada(r, BBOX))
    f = ventana.form
    assert f.indices_seleccionados() == ["NDVI", "EVI", "NDWI"]
    assert f.combo_sensor.currentData().collection_id == "COPERNICUS/S2_SR_HARMONIZED"
    assert f.panel_params.valores()["L"] == pytest.approx(0.9)
    assert f.panel_params.valores()["g"] == pytest.approx(2.0)
    assert not any("índices" in a for a in avisos)
    assert f.receta_actual().indices == ["NDVI", "EVI", "NDWI"]
    assert f.chips_indices.textos() == ["NDVI", "EVI", "NDWI"]
    for sn in ("NDVI", "EVI", "NDWI"):
        assert _item(f, sn).checkState() == Qt.CheckState.Checked


def test_rotulo_ver_en_el_mapa(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    assert ventana.lbl_banda.text() == "Ver en el mapa:"
    assert not ventana.lbl_banda.isHidden() and not ventana.combo_banda.isHidden()
    assert not ventana.combo_banda.isEnabled()           # un solo índice: nada que elegir
    _tildar(f, "NDWI")
    assert ventana.combo_banda.isEnabled()


def test_cargar_receta_indice_extra_inexistente_deja_form_intacto(ventana):
    f = ventana.form
    _principal(f, "SAVI")
    with pytest.raises(ValueError, match="NO_EXISTE"):
        f.cargar_receta(RecetaCargada(_receta(indices=["NDVI", "NO_EXISTE"]), BBOX))
    assert f.indices_seleccionados() == ["SAVI"]


def test_cargar_receta_sensor_no_comun_a_todos_los_indices_levanta(ventana):
    f = ventana.form
    _principal(f, "SAVI")
    r = _receta(sensor="MODIS/006/MOD09GQ", indices=["NDVI", "EVI"],   # EVI no existe en MOD09GQ
                mascara_nubes=False, escala=250)
    with pytest.raises(ValueError, match="compatible"):
        f.cargar_receta(RecetaCargada(r, BBOX))
    assert f.indices_seleccionados() == ["SAVI"]


def test_combo_banda_lista_indices_y_default_es_el_primero(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "EVI")
    cb = ventana.combo_banda
    assert [cb.itemText(i) for i in range(cb.count())] == ["NDVI", "EVI"]
    assert cb.currentData() == "NDVI"


def test_combo_banda_conserva_la_elegida_si_sigue_en_la_receta(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "EVI")
    ventana.combo_banda.setCurrentIndex(1)
    _tildar(f, "NDWI")
    assert ventana.combo_banda.currentData() == "EVI"
    _tildar(f, "EVI", marcar=False)                      # la banda elegida desaparece
    assert ventana.combo_banda.currentData() == "NDVI"


def test_paleta_sigue_la_banda_previsualizada(ventana):
    from app.mapa.preview import paleta_por_dominio
    f = ventana.form
    _principal(f, "NDVI")                                # vegetation
    _tildar(f, "NDWI")                                   # water
    ventana.combo_banda.setCurrentIndex(1)
    dom = catalogo.cargar_catalogo()["NDWI"].application_domain
    assert ventana.combo_paleta.currentData() == paleta_por_dominio(dom)


def test_destildar_principal_conserva_el_sensor(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "NDWI")
    pos = next(i for i in range(f.combo_sensor.count())
               if f.combo_sensor.itemData(i).collection_id == "LANDSAT/LC08/C02/T1_L2")
    f.combo_sensor.setCurrentIndex(pos)
    _tildar(f, "NDVI", marcar=False)
    assert f._indice_actual().short_name == "NDWI"
    assert f.combo_sensor.currentData().collection_id == "LANDSAT/LC08/C02/T1_L2"


def test_cambio_de_indice_durante_ejecucion_no_habilita_el_boton(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    ventana.btn_ejecutar.setEnabled(False)
    ventana.btn_ejecutar.setText("Descargando…")
    ventana._ejecutando = True
    _tildar(f, "NDVI", marcar=False)                     # selección vacía en vuelo
    _tildar(f, "NDWI")                                   # vuelve a tildar en vuelo
    assert not ventana.btn_ejecutar.isEnabled()
    assert ventana.btn_ejecutar.text() == "Descargando…"
    ventana._on_fin()
    assert ventana.btn_ejecutar.isEnabled()


def test_fin_con_seleccion_vacia_y_retildar_restaura_texto(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    ventana.btn_ejecutar.setEnabled(False)
    ventana.btn_ejecutar.setText("Descargando…")
    ventana._ejecutando = True
    _tildar(f, "NDVI", marcar=False)
    ventana._on_fin()                                    # termina con selección vacía
    assert not ventana.btn_ejecutar.isEnabled()
    _tildar(f, "NDWI")
    assert ventana.btn_ejecutar.isEnabled()
    assert ventana.btn_ejecutar.text() == ventana._texto_ejecutar()


# ---- compatibilidad de sensores (sensor-compatibilidad F1) ----
def _items_combo(f):
    return [(f.combo_sensor.itemText(i), f.combo_sensor.model().item(i).isEnabled())
            for i in range(f.combo_sensor.count())]


def test_sin_sensor_comun_muestra_mensaje_y_boton(ventana):
    f = ventana.form
    _principal(f, "NDREI")                               # solo Sentinel-2 (red edge)
    _tildar(f, "DBI")                                    # térmico: solo Landsat
    assert f.indices_seleccionados() == ["NDREI", "DBI"]
    assert f._sensor_actual() is None
    assert f.motivo_bloqueo() == "Ningún sensor tiene todos los índices elegidos"
    assert f.receta_actual() is None
    assert not f.lbl_sin_sensor.isHidden()
    assert "Ningún sensor tiene todos tus índices" in f.lbl_sin_sensor.text()
    assert "Sacando DBI" in f.lbl_sin_sensor.text()
    assert f.btn_sacar_indices.text() == "Sacar DBI"
    assert not f.btn_sacar_indices.isHidden()
    items = _items_combo(f)
    assert items and not any(hab for _, hab in items)
    assert any("· sin DBI" in t for t, _ in items)
    assert any("· sin NDREI" in t for t, _ in items)


def test_boton_sacar_deja_un_sensor_valido(ventana):
    f = ventana.form
    _principal(f, "NDREI")
    _tildar(f, "DBI")
    f.btn_sacar_indices.click()
    assert f.indices_seleccionados() == ["NDREI"]
    assert f._sensor_actual() is not None
    assert f.motivo_bloqueo() is None
    assert f.lbl_sin_sensor.isHidden() and f.btn_sacar_indices.isHidden()
    assert f.receta_actual() is not None


def test_sensor_incompleto_deshabilitado_y_completo_habilitado(ventana):
    f = ventana.form
    _principal(f, "NDVI")
    _tildar(f, "NDREI")                                  # NDVI va en muchos, NDREI solo en S2
    habilitados = [t for t, hab in _items_combo(f) if hab]
    assert habilitados and all(" · sin " not in t for t in habilitados)
    assert any(not hab and "· sin NDREI" in t for t, hab in _items_combo(f))
    assert f._sensor_actual() is not None and f.motivo_bloqueo() is None


def test_lista_de_indices_no_se_grisa(ventana):
    f = ventana.form
    _principal(f, "NDREI")
    assert all(f.lista_indices.item(i).flags() & Qt.ItemFlag.ItemIsEnabled
               for i in range(f.lista_indices.count()))
