"""Sin cuenta de Earth Engine: la receta se arma y el script se ve y se copia (JS y Python)
sin diálogos, errores ni llamadas a EE. El onboarding del proyecto aparece recién al pedir
vista previa o ejecutar.

La falta de cuenta se simula SOLO con monkeypatch (config/auth): no se toca el archivo real de
credenciales ni la config real del usuario (además conftest aísla APPDATA en un tmp)."""
import pytest
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from app.gee import auth, config
from app.ui.ventana_principal import VentanaPrincipal
from app.ui.visor_script import TEXTO_SIN_CUENTA
from tests.helpers_indices import tildar


@pytest.fixture
def sin_cuenta(monkeypatch):
    """Sin project ni credenciales; cualquier intento de hablar con EE o de abrir un diálogo
    queda registrado (y los de EE fallan)."""
    estado = {"project": False}
    monkeypatch.setattr(config, "hay_project_configurado", lambda: estado["project"])
    monkeypatch.setattr(config, "leer_project", lambda: "proyecto-x" if estado["project"] else None)
    monkeypatch.setattr(config, "olvidar_project", lambda: estado.update(project=False))
    monkeypatch.setattr(auth, "hay_credenciales", lambda *a, **k: False)
    monkeypatch.setattr(auth, "reiniciar_sesion", lambda: None)

    def prohibido(nombre):
        def f(*a, **k):
            raise AssertionError(f"llamada a Earth Engine sin cuenta: {nombre}")
        return f
    for nombre in ("asegurar_sesion", "intentar_inicializar"):
        if hasattr(auth, nombre):
            monkeypatch.setattr(auth, nombre, prohibido(nombre))
    import ee
    monkeypatch.setattr(ee, "Initialize", prohibido("ee.Initialize"))
    monkeypatch.setattr(ee, "Authenticate", prohibido("ee.Authenticate"))

    dialogos = []

    def registrar(tipo, respuesta):
        def f(*a, **k):
            dialogos.append(tipo)
            return respuesta
        return staticmethod(f)
    monkeypatch.setattr(QInputDialog, "getText", registrar("getText", ("", False)))
    for tipo in ("warning", "critical", "information", "question"):
        monkeypatch.setattr(QMessageBox, tipo, registrar(tipo, QMessageBox.StandardButton.No))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", registrar("getSaveFileName", ("", "")))
    estado["dialogos"] = dialogos
    return estado


@pytest.fixture
def ventana(qtbot, mapa_stub, sin_cuenta, monkeypatch):
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    lanzados = []
    monkeypatch.setattr(v.pool, "start", lambda w, *a, **k: lanzados.append(type(w).__name__))
    v.lanzados = lanzados
    qtbot.wait(10)      # la recuperación de exports (singleShot 0) corre acá, con los parches puestos
    yield v
    # Nada pendiente para después del test: ya sin parches, un conteo diferido usaría la config
    # real del usuario y llamaría a Earth Engine de verdad.
    v._debounce_conteo.stop()
    v._debounce_conteo.timeout.disconnect()


def _armar_receta(v):
    tildar(v.form, "NDVI")
    v.form.selector_aoi.tipo.setCurrentIndex(2)
    for k, val in (("oeste", -60.46), ("sur", -34.0), ("este", -60.36), ("norte", -33.87)):
        v.form.selector_aoi._bbox[k].setValue(val)
    v._debounce_script.stop()
    v._actualizar_script()


def test_aviso_sin_cuenta_visible_desde_el_inicio(ventana):
    ventana.show()
    assert ventana.visor.lbl_sin_cuenta.isVisible()
    assert ventana.visor.lbl_sin_cuenta.text() == TEXTO_SIN_CUENTA
    assert "sin proyecto" in ventana.encabezado.chip_ee.text()


def test_aviso_se_oculta_al_configurar_y_vuelve_al_desvincular(ventana, sin_cuenta):
    ventana.show()
    sin_cuenta["project"] = True
    ventana.encabezado.actualizar()       # lo que hacen configurar/_pedir_project al guardar
    assert not ventana.visor.lbl_sin_cuenta.isVisible()
    ventana._olvidar_project()            # camino de desvincular y cerrar sesión
    assert ventana.visor.lbl_sin_cuenta.isVisible()


def test_receta_completa_y_script_js_y_python_sin_ee_ni_dialogos(ventana, sin_cuenta, qtbot):
    _armar_receta(ventana)
    assert ventana.form.receta_actual() is not None
    js = ventana.visor.texto.toPlainText()
    assert "ee.ImageCollection" in js and "NDVI" in js and not js.startswith("// Error")

    ventana.visor.rb_py.setChecked(True)
    py = ventana.visor.texto.toPlainText()
    assert py != js and "import ee" in py and "NDVI" in py

    ventana.visor.btn_copiar.click()
    assert QGuiApplication.clipboard().text() == py

    # El conteo de escenas (debounce) se saltea en silencio: ni worker ni texto.
    qtbot.wait(50)
    ventana._debounce_conteo.stop()
    ventana._lanzar_conteo()
    assert ventana.form.lbl_conteo.text() == ""
    assert ventana.lanzados == []
    assert sin_cuenta["dialogos"] == []
    assert ventana.btn_ejecutar.isEnabled()


def test_cambiar_la_receta_no_lanza_vista_previa(ventana, sin_cuenta):
    _armar_receta(ventana)
    ventana.form.spin_escala.setValue(20)
    ventana._debounce_conteo.timeout.emit()
    assert ventana.lanzados == [] and sin_cuenta["dialogos"] == []
    assert ventana._mapa.previews_cargados == []


def test_vista_previa_pide_el_proyecto_y_cancelar_no_calcula(ventana, sin_cuenta):
    _armar_receta(ventana)
    ventana.chk_preview.setChecked(True)
    ventana._lanzar_preview()
    assert sin_cuenta["dialogos"] == ["getText"]
    assert ventana.lanzados == [] and not ventana._preview_en_curso


def test_ejecutar_pide_el_proyecto_y_cancelar_no_calcula(ventana, sin_cuenta):
    _armar_receta(ventana)
    ventana._ejecutar()
    assert sin_cuenta["dialogos"] == ["getText"]
    assert ventana.lanzados == []


# ---- Primera pantalla: combo de sensor sin índices ----

def test_sensor_sin_indices_pide_elegir_un_indice(ventana):
    f = ventana.form
    assert f.indices_seleccionados() == []
    assert f.combo_sensor.currentIndex() == -1
    assert f.combo_sensor.placeholderText() == "Elegí primero un índice"
    tildar(f, "NDVI")
    assert f.combo_sensor.placeholderText() == "Ningún sensor sirve para todos tus índices"
    f._cambiar_seleccion("NDVI", False)
    assert f.combo_sensor.placeholderText() == "Elegí primero un índice"


@pytest.mark.parametrize("ancho", [300, 400])
def test_combo_sensor_no_tapa_su_etiqueta(qtbot, ancho):
    from PySide6.QtWidgets import QScrollArea

    from app.ui.panel_formulario import PanelFormulario
    form = PanelFormulario()
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(form)
    qtbot.addWidget(scroll)
    scroll.resize(ancho, 900)
    scroll.show()
    qtbot.waitExposed(scroll)
    etiqueta = form._f_sen.labelForField(form.combo_sensor)
    assert etiqueta.text() == "Sensor"
    assert form.combo_sensor.x() >= etiqueta.geometry().right()
    # misma columna de campos que las otras filas (p. ej. "Composición")
    assert form.combo_sensor.x() == form.combo_comp.x()
