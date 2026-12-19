"""Vista previa que gasta menos: una imagen por actualización, manual, desactivable y con el costo a la vista."""
import pytest

from app.gee import config
from app.mapa.preview import PreviewResultado
from app.mapa.widget_mapa import js_cargar_preview


@pytest.fixture
def ventana(qtbot, mapa_stub, monkeypatch):
    monkeypatch.setattr(config, "hay_project_configurado", lambda: True)
    from app.ui.ventana_principal import VentanaPrincipal
    from tests.helpers_indices import indice_inicial
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    indice_inicial(v)
    v._debounce_conteo.timeout.disconnect()
    return v


def _bbox(ventana):
    ventana.form.selector_aoi.tipo.setCurrentIndex(2)
    for k, val in [("oeste", -59.0), ("sur", -35.0), ("este", -58.0), ("norte", -34.0)]:
        ventana.form.selector_aoi._bbox[k].setValue(val)


@pytest.fixture
def lanzados(ventana, monkeypatch):
    out = []
    monkeypatch.setattr(config, "hay_project_configurado", lambda: True)
    monkeypatch.setattr(ventana.pool, "start", out.append)
    return out


def test_sin_vista_previa_previa_no_dice_que_la_receta_cambio(ventana, lanzados, qtbot):
    _bbox(ventana)
    qtbot.wait(200)
    assert ventana.btn_preview.property("variant") == "primario"
    assert ventana.lbl_desactualizada.isHidden()


def test_cambiar_la_receta_no_lanza_nada_y_marca_desactualizada(ventana, lanzados, qtbot):
    ventana._hubo_preview = True
    ventana._preview_desactualizada = False
    ventana._sincronizar_preview_activo()
    assert ventana.lbl_desactualizada.isHidden()
    _bbox(ventana)
    qtbot.wait(1000)                                   # más que cualquier debounce viejo
    assert lanzados == []
    assert ventana._preview_desactualizada
    assert not ventana.lbl_desactualizada.isHidden()
    assert ventana.lbl_desactualizada.text() == "La receta cambió: actualizá la vista previa"
    assert ventana.btn_preview.property("variant") == "primario"


def test_actualizar_limpia_el_estado_desactualizado_y_muestra_el_costo(ventana, lanzados):
    _bbox(ventana)
    ventana.btn_preview.click()
    assert len(lanzados) == 1 and not ventana.btn_preview.isEnabled()
    ventana._on_preview_ok(PreviewResultado(b"x", (-59, -35, -58, -34),
                                            {"min": 0, "max": 1, "palette": ["white"]}, True, eecu_s=1.234))
    ventana._on_preview_fin()
    assert not ventana._preview_desactualizada and ventana.lbl_desactualizada.isHidden()
    assert ventana.btn_preview.property("variant") == ""
    assert ventana.lbl_costo.text() == "Última actualización: ~1.23 s de cómputo"
    assert ventana.btn_preview.isEnabled()


def test_costo_no_medido_no_muestra_numero(ventana):
    ventana._on_preview_ok(PreviewResultado(b"x", (0, 0, 1, 1), {"min": 0, "max": 1, "palette": ["w"]}, True))
    assert ventana.lbl_costo.text() == ""


def test_explicacion_del_gasto_visible_y_tooltip_eecu(ventana):
    assert "usa cómputo de tu cuota de Earth Engine" in ventana.lbl_gasto.text()
    assert "150 h" in ventana.lbl_gasto.toolTip() and "paralelo" in ventana.lbl_gasto.toolTip()
    assert ventana.btn_preview.text() == "Actualizar vista previa"


def test_desactivada_no_lanza_ningun_worker(ventana, lanzados, monkeypatch):
    _bbox(ventana)
    ventana.chk_preview.setChecked(False)
    assert not ventana.btn_preview.isEnabled()
    assert ventana.lbl_preview.text() == "Vista previa desactivada: no usa cómputo de Earth Engine."
    ventana._lanzar_preview()
    ventana.combo_paleta.setCurrentIndex(ventana.combo_paleta.findData("agua"))
    ventana.spin_min.setValue(0.1)
    assert lanzados == [] and not ventana._preview_desactualizada
    # Ejecutar con salida "preview" tampoco llama a EE: avisa
    from PySide6.QtWidgets import QMessageBox
    avisos = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: avisos.append(a))
    ventana.form.combo_salida.setCurrentIndex(ventana.form.combo_salida.findData("preview"))
    ventana._ejecutar()
    assert lanzados == [] and len(avisos) == 1


def test_desactivar_limpia_el_mapa_y_reactivar_pide_actualizar(ventana):
    ventana._on_preview_ok(PreviewResultado(b"x", (0, 0, 1, 1), {"min": 0, "max": 1, "palette": ["w"]}, True))
    assert ventana._mapa.previews_cargados
    ventana.chk_preview.setChecked(False)
    assert ventana._mapa.previews_cargados == [] and ventana._ultimo_resultado is None
    ventana.chk_preview.setChecked(True)
    assert ventana.btn_preview.isEnabled() and ventana._preview_desactualizada


def test_preferencia_se_persiste_en_el_config_temporal(ventana, tmp_path):
    assert config.leer_preview_activo() is True            # default: activada
    config.guardar_project("proj")
    ventana.chk_preview.setChecked(False)
    assert config.leer_preview_activo() is False
    assert config.leer_project() == "proj"                 # conserva las demás claves
    assert str(config._ruta_config()).startswith(str(tmp_path))
    ventana.chk_preview.setChecked(True)
    assert config.leer_preview_activo() is True


def test_preferencia_apagada_arranca_desactivada(mapa_stub, qtbot):
    config.guardar_preview_activo(False)
    from app.ui.ventana_principal import VentanaPrincipal
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    assert not v.chk_preview.isChecked() and not v.btn_preview.isEnabled()
    assert "desactivada" in v.lbl_preview.text()


def test_image_overlay_con_los_bounds_del_aoi():
    js = js_cargar_preview(b"\x89PNG", (-59.0, -35.0, -58.0, -34.0), {"min": 0, "max": 1})
    assert js.startswith("cargarPreview(\"data:image/png;base64,")
    assert "[[-35.0, -59.0], [-34.0, -58.0]]" in js        # [[sur, oeste], [norte, este]]
    mapa_js = (__import__("pathlib").Path(__file__).parents[1] / "app/mapa/assets/mapa.js").read_text(encoding="utf-8")
    assert "L.imageOverlay(" in mapa_js and "L.tileLayer(urlFormat" not in mapa_js


def test_cambio_durante_el_calculo_sigue_desactualizada(ventana, lanzados):
    _bbox(ventana)
    ventana.btn_preview.click()
    ventana.combo_paleta.setCurrentIndex(ventana.combo_paleta.findData("agua"))   # cambia en vuelo
    ventana._on_preview_ok(PreviewResultado(b"x", (0, 0, 1, 1), {"min": 0, "max": 1, "palette": ["w"]}, True))
    ventana._on_preview_fin()
    assert ventana._preview_desactualizada and not ventana.lbl_desactualizada.isHidden()
