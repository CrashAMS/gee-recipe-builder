"""Vista previa apagada coherente: panel del mapa deshabilitado, rango inicial = el del script,
y script con Map.centerObject/addLayer comentados (JS y Python)."""
import pytest

from app.dominio.compilador import dialecto_js, dialecto_python
from app.gee import config
from tests.test_comparacion import _comp
from tests.test_compilador import _receta
from tests.test_elevacion import _elev

_TIP = "Activá la vista previa para usar esto."


def _lineas_map(txt):
    return [l for l in txt.splitlines() if "Map.centerObject" in l or "Map.addLayer" in l]


@pytest.mark.parametrize("fab", [lambda: _receta(), lambda: _comp(), lambda: _elev()])
def test_js_mapa_apagado_comenta_todas_las_lineas_map(fab):
    r = fab()
    on, off = dialecto_js.compilar(r), dialecto_js.compilar(r, mapa=False)
    assert any(not l.lstrip().startswith("//") for l in _lineas_map(on))
    lm = _lineas_map(off)
    assert lm and all(l.startswith("// Map.") for l in lm)
    assert "Mapa desactivado (vista previa apagada en la app)" in off
    assert "Sacale las // para verla." in off
    assert "Mapa desactivado" not in on and dialecto_js.compilar(r, mapa=True) == on


@pytest.mark.parametrize("fab", [lambda: _receta(), lambda: _comp(), lambda: _elev()])
def test_python_mapa_apagado_lleva_la_nota(fab):
    r = fab()
    on, off = dialecto_python.compilar(r), dialecto_python.compilar(r, mapa=False)
    assert "Mapa desactivado" not in on
    assert "# Mapa desactivado (vista previa apagada en la app)" in off
    assert "Sacale las # para verla." in off
    assert all(l.startswith("#") for l in _lineas_map(off))
    compile(off, "x", "exec")


@pytest.fixture
def ventana(qtbot, mapa_stub, monkeypatch):
    monkeypatch.setattr(config, "hay_project_configurado", lambda: True)
    from app.ui.ventana_principal import VentanaPrincipal
    from tests.helpers_indices import solo
    from tests.test_formulario_tabla import _bbox
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    solo(v.form, "NBR")
    _bbox(v.form)
    v._debounce_conteo.timeout.disconnect()
    return v


def _controles(v):
    return (v.combo_paleta, v.spin_min, v.spin_max, v.btn_auto, v.slider_opacidad, v.btn_preview)


def test_panel_se_deshabilita_y_rehabilita(ventana):
    v = ventana
    v.chk_preview.setChecked(True)
    assert all(w.isEnabled() for w in _controles(v))
    v.chk_preview.setChecked(False)
    assert not any(w.isEnabled() for w in _controles(v))
    for w in _controles(v)[:-1]:
        assert w.toolTip() == _TIP
    assert not v.combo_banda.isEnabled()
    v.chk_preview.setChecked(True)
    assert all(w.isEnabled() for w in _controles(v))


def test_rango_inicial_igual_al_del_script(ventana):
    v = ventana
    assert (v.spin_min.value(), v.spin_max.value()) == (-0.5, 1.0)     # NBR, no 0-1
    assert "{min: -0.5, max: 1" in dialecto_js.compilar(v.form.receta_actual())


def test_rango_manual_sobrevive_y_auto_vuelve_al_default(ventana):
    v = ventana
    v.spin_min.setValue(0.2)
    assert v._override_vis
    v._sincronizar_rango_inicial()
    assert v.spin_min.value() == 0.2
    v.btn_auto.click()
    assert v.spin_min.value() == -0.5


def test_tildar_regenera_el_script(ventana):
    v = ventana
    v.chk_preview.setChecked(True)
    assert "Mapa desactivado" not in v.visor.texto.toPlainText()
    v.chk_preview.setChecked(False)
    assert "Mapa desactivado" in v.visor.texto.toPlainText()
    v.chk_preview.setChecked(True)
    assert "Mapa desactivado" not in v.visor.texto.toPlainText()
