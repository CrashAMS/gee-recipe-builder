"""Tema visual: QSS central, propiedades dinámicas, resaltador, gráfico y leyenda del mapa."""
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from app.dominio.receta import Producto
from app.ui import tema
from app.ui.resaltador import ResaltadorScript
from app.ui.ventana_principal import VentanaPrincipal


@pytest.fixture
def con_tema():
    """Aplica el tema global y lo revierte al final (el resto de la suite corre sin él)."""
    app = QApplication.instance()
    estilo_previo, hoja_previa, paleta_previa = app.style().name(), app.styleSheet(), app.palette()
    fuente_previa = app.font()
    tema.aplicar_tema(app)
    yield app
    app.setStyleSheet(hoja_previa)
    app.setStyle(estilo_previo)
    app.setPalette(paleta_previa)
    app.setFont(fuente_previa)


def test_aplicar_tema_no_rompe_y_define_el_primario(qtbot, con_tema):
    assert 'variant="primario"' in con_tema.styleSheet()
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    assert v.btn_ejecutar.property("variant") == "primario"
    assert v.encabezado.chip_ee.property("estado") in {"ok", "pendiente"}


def test_qss_cubre_los_widgets_que_solo_tiene_esta_app(con_tema):
    qss = con_tema.styleSheet()
    for selector in ("QListWidget::indicator:checked", "QDockWidget::title", "QProgressBar::chunk",
                     "QHeaderView::section", "QMenu::item:selected", "QSlider::handle:horizontal",
                     'QLabel[nivel="aviso"]', 'QLabel[nivel="alerta"]', 'QLabel[estado="error"]'):
        assert selector in qss, selector


def test_marcar_actualiza_la_propiedad(qtbot):
    lbl = QLabel()
    qtbot.addWidget(lbl)
    tema.marcar(lbl, "estado", "error")
    assert lbl.property("estado") == "error"


def test_ruta_icono_existe_en_desarrollo():
    assert tema.ruta_icono() is not None


def test_resaltador_colorea_keyword_y_comentario(qtbot):
    from PySide6.QtGui import QTextDocument
    doc = QTextDocument("var x = 1; // nota")
    resaltador = ResaltadorScript(doc)
    resaltador.rehighlight()
    formatos = doc.firstBlock().layout().formats()
    assert formatos, "el resaltador no aplicó ningún formato"
    colores = {f.format.foreground().color().name() for f in formatos}
    assert tema.SINTAXIS["keyword"] in colores
    assert tema.SINTAXIS["comentario"] in colores


def test_visor_script_es_monoespaciado_con_el_tema_aplicado(qtbot, con_tema):
    from app.ui.visor_script import VisorScript
    v = VisorScript()
    qtbot.addWidget(v)
    v.show()
    assert 'font-family: "Cascadia Mono"' in con_tema.styleSheet()
    assert v.texto.font().family() in tema.FUENTES_MONO


def test_toggle_segmentado_conserva_la_api_de_dialecto(qtbot):
    from app.ui.visor_script import VisorScript
    v = VisorScript()
    qtbot.addWidget(v)
    assert v.dialecto() == "js"
    v.rb_py.setChecked(True)
    assert v.dialecto() == "python" and not v.rb_js.isChecked()


def test_boton_ejecutar_dice_lo_que_va_a_ejecutar(qtbot):
    from tests.helpers_indices import indice_inicial
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    indice_inicial(v)
    f = v.form
    f.combo_salida.setCurrentIndex(f.combo_salida.findData("drive"))
    assert "Drive" in v.btn_ejecutar.text()
    f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.SERIE_TEMPORAL))
    assert "serie temporal" in v.btn_ejecutar.text()
    v.btn_ejecutar.setEnabled(False)          # ejecución en vuelo: no se pisa el progreso
    v.btn_ejecutar.setText("Calculando…")
    f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.IMAGEN))
    assert v.btn_ejecutar.text() == "Calculando…"
    v._on_fin()
    assert "Drive" in v.btn_ejecutar.text()


def test_formulario_usa_tarjetas_numeradas(qtbot):
    from PySide6.QtWidgets import QFrame
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    tarjetas = v.form.findChildren(QFrame, "tarjeta")
    assert len(tarjetas) == 4
    numeros = sorted(lbl.text() for lbl in v.form.findChildren(QLabel, "pasoNumero"))
    assert numeros == ["1", "2", "3", "4"]
    assert v.form.lbl_estimacion.property("rol") == "ayuda"
    assert v.form.selector_aoi._lbl_dibujado.property("rol") == "ayuda"


def test_grafico_de_serie_usa_colores_del_tema(qtbot):
    from app.ui.dialogos import dialogo_serie
    if not dialogo_serie._HAY_QTCHARTS:
        pytest.skip("sin QtCharts")
    dlg = dialogo_serie.DialogoSerie(["NDVI", "NDWI"], 3)
    qtbot.addWidget(dlg)
    assert dlg.chart.backgroundBrush().color().name() == tema.SUPERFICIE
    assert dlg.series["NDVI"].pen().color().name() == tema.COLORES_SERIE[0]
    assert dlg.series["NDWI"].pen().color().name() == tema.COLORES_SERIE[1]


def test_error_de_la_serie_no_muestra_el_nombre_interno(qtbot):
    from app.ui.dialogos.dialogo_serie import DialogoSerie
    dlg = DialogoSerie(["NDVI"], 3)
    qtbot.addWidget(dlg)
    dlg.on_error("ComputoDemasiadoGrande", "Probá con una zona más chica.")
    assert "ComputoDemasiadoGrande" not in dlg.lbl_estado.text()
    assert "Probá" in dlg.lbl_estado.text() and dlg.lbl_estado.property("estado") == "error"


def test_leyenda_del_mapa_en_tonos_oscuros_con_aviso():
    html = (Path(__file__).resolve().parents[1] / "app" / "mapa" / "assets" / "index.html").read_text(
        encoding="utf-8")
    assert "rgba(28, 32, 39" in html          # SUPERFICIE del tema
    assert ".leyenda-nota.aviso" in html
    assert "rgba(255,255,255,.9)" not in html  # el fondo blanco anterior ya no está
