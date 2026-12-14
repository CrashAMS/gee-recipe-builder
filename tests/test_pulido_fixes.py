"""Fixes del audit final de pulido-usuarios (fixer): estado de Ejecutar, fechas en Elevación,
receta con fechas invertidas, sinónimos, paletas, comentarios de script, chips y tooltips."""
import json

import pytest
from PySide6.QtCore import QDate

from app.dominio import catalogo
from app.dominio.aoi import desde_bbox
from app.dominio.catalogo.indices import buscar
from app.dominio.compilador import comentarios, dialecto_js
from app.dominio.receta import Receta
from app.dominio.receta_json import RecetaCargada, a_json, desde_json
from app.mapa.preview import PALETAS, paleta_por_dominio
from app.ui.ventana_principal import VentanaPrincipal
from tests.helpers_indices import tildar, solo


@pytest.fixture
def ventana(qtbot, mapa_stub, monkeypatch, tmp_path):
    from app.gee import config
    monkeypatch.setattr(config, "hay_project_configurado", lambda: True)
    for var in ("APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "cfg"))
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    from tests.helpers_indices import indice_inicial
    indice_inicial(v)
    v._debounce_preview.stop()
    v._debounce_conteo.timeout.disconnect()
    v.form.selector_aoi.tipo.setCurrentIndex(2)
    for k, val in [("oeste", -59.0), ("sur", -35.0), ("este", -58.0), ("norte", -34.0)]:
        v.form.selector_aoi._bbox[k].setValue(val)
    return v


def _receta(**kw):
    base = dict(sensor="COPERNICUS/S2_SR_HARMONIZED", indices=["NDVI"],
                geometria=desde_bbox(-59.0, -35.0, -58.0, -34.0),
                fecha_inicio="2024-01-01", fecha_fin="2024-02-01", mascara_nubes=True,
                composicion="median", salida="descarga", escala=20)
    base.update(kw)
    return Receta(**base)


def test_on_fin_no_habilita_ejecutar_con_fechas_invalidas(ventana):
    f = ventana.form
    ventana._ejecutando = True
    ventana.btn_ejecutar.setEnabled(False)
    f.fecha_inicio.setDate(QDate(2024, 6, 1))
    f.fecha_fin.setDate(QDate(2024, 1, 1))
    assert f.motivo_bloqueo() is not None
    ventana._on_fin()
    assert not ventana.btn_ejecutar.isEnabled()
    assert ventana._sin_indices
    f.fecha_fin.setDate(QDate(2024, 9, 1))
    ventana._on_fin()
    assert ventana.btn_ejecutar.isEnabled()


def test_elevacion_oculta_lbl_fechas_y_lo_restaura(ventana):
    f = ventana.form
    f.fecha_inicio.setDate(QDate(2024, 6, 1))
    f.fecha_fin.setDate(QDate(2024, 1, 1))
    f._aplicar_limites_fechas()
    assert not f.lbl_fechas.isHidden()
    f.btn_fuente_elev.setChecked(True)
    assert f.lbl_fechas.isHidden()
    f.btn_fuente_espectral.setChecked(True)
    assert not f.lbl_fechas.isHidden()


def test_receta_guardada_con_fechas_invertidas_abre_y_muestra_el_error(ventana, tmp_path):
    texto = a_json(_receta()).replace("2024-02-01", "2023-12-01")
    with pytest.raises(Exception):
        desde_json(texto)                              # la carga estricta sigue rechazando
    ruta = tmp_path / "r.json"
    ruta.write_text(texto, encoding="utf-8")
    ventana._cargar_desde_archivo(str(ruta))
    f = ventana.form
    assert f.fecha_inicio.date() == QDate(2024, 1, 1) and f.fecha_fin.date() == QDate(2023, 12, 1)
    assert "Desde" in f.lbl_fechas.text() and not f.lbl_fechas.isHidden()
    assert f.receta_actual() is None
    assert not ventana.btn_ejecutar.isEnabled()


def test_sinonimos_por_palabra_no_por_substring():
    from app.dominio.catalogo.indices import _norm, etiqueta_dominio
    for i in buscar("cion"):          # solo por nombre propio: ningún dominio entra por "vegetacion"
        txt = _norm(i.short_name) + _norm(i.long_name) + _norm(etiqueta_dominio(i.application_domain))
        assert "cion" in txt
    assert {i.application_domain for i in buscar("severidad")} == {"burn"}
    assert {i.application_domain for i in buscar("incend")} == {"burn"}      # prefijo de palabra sí


def test_paleta_quemado_alto_verde_bajo_oscuro():
    pal = PALETAS[paleta_por_dominio("burn")]
    assert pal == comentarios._PALETAS["burn"]
    bajo, alto = pal[0], pal[-1]
    r, g, b = (int(bajo[i:i + 2], 16) for i in (0, 2, 4))
    assert r > g and r > b and r < 100                 # marrón/negro rojizo
    r, g, b = (int(alto[i:i + 2], 16) for i in (0, 2, 4))
    assert g > r and g > b                            # verde


def _js(**kw):
    return dialecto_js.compilar(_receta(**kw))


def test_script_elevacion_textos_y_capa():
    r = Receta(sensor="GLO30", indices=["pendiente", "elevacion"], geometria=desde_bbox(-59, -35, -58, -34),
               fecha_inicio="", fecha_fin="", mascara_nubes=False, composicion="mosaic",
               salida="descarga", escala=30, fuente="elevacion")
    js = dialecto_js.compilar(r)
    assert "Para ver otra capa" in js and "otro índice" not in js
    assert "Map.addLayer(img.select('pendiente'), {min: 0, max: 45" in js
    assert "recuadro de coordenadas" in js and "AOI" not in js


def test_comentario_aoi_poligono_dibujado():
    poli = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1.5, 1], [0, 1], [0, 0]]]}
    assert "dibujaste o cargaste" in comentarios.comentario_aoi(poli)
    assert "recuadro" in comentarios.comentario_aoi(desde_bbox(0, 0, 1, 1))


def test_chips_elevacion_con_rotulo_legible(ventana):
    f = ventana.form
    f.btn_fuente_elev.setChecked(True)
    tildar(f, "pendiente")
    chip = f.chips_indices.chip("pendiente")
    assert chip is not None and "Pendiente (°)" in chip.text() and "pendiente  ✕" not in chip.text()


def test_tooltips_de_una_linea(ventana):
    f = ventana.form
    for w in (f.combo_comp, f.spin_escala, f.combo_producto, f.combo_salida, f.chk_nubes):
        tip = w.toolTip()
        assert tip and "\n" not in tip
    assert "metros por píxel" in f.spin_escala.toolTip().lower()


def test_visor_y_barra_dicen_que_falta_la_zona(ventana):
    f = ventana.form
    f.selector_aoi.tipo.setCurrentIndex(0)       # sin zona elegida
    ventana._on_form_cambiado()
    assert "Falta la zona de estudio" in ventana.visor.texto.toPlainText()
    assert "Falta la zona de estudio" in ventana.statusBar().currentMessage()


def test_barra_no_dice_listo_con_fechas_invalidas_y_se_restaura(ventana):
    f = ventana.form
    f.fecha_inicio.setDate(QDate(2024, 6, 1))
    f.fecha_fin.setDate(QDate(2024, 1, 1))
    assert "Desde" in ventana.statusBar().currentMessage()
    f.fecha_fin.setDate(QDate(2024, 9, 1))
    assert ventana.statusBar().currentMessage().startswith("Listo")


def test_combo_sensor_recomendado_corto(ventana):
    assert ventana.form.combo_sensor.itemText(0) == "Sentinel-2 SR · recomendado"


def test_polaridad_invertida_bai_vs_nbr():
    from app.mapa.preview import paleta_por_indice
    from app.dominio.compilador.plan import construir_plan
    assert paleta_por_indice("NBR", "burn") == "quemado"
    assert paleta_por_indice("BAI", "burn") == "quemado (invertida)"
    assert PALETAS["quemado (invertida)"] == PALETAS["quemado"][::-1]
    assert paleta_por_indice("NDWI", "water") == "agua"

    def vis(ind):
        r = _receta(indices=[ind], sensor="COPERNICUS/S2_SR_HARMONIZED")
        return comentarios.vis_params(construir_plan(r), ind)[2]
    assert vis("NBR")[-1] == "006D2C" and vis("NBR")[0] == "3B0F0A"
    assert vis("BAI")[0] == "006D2C" and vis("BAI")[-1] == "3B0F0A"
