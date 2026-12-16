"""Cambiar / desvincular el proyecto de Earth Engine y cerrar la sesión local (F1 proyecto-ee).
Todo con mocks y tmp_path: ni la config real ni Earth Engine se tocan."""
import json

import pytest
from PySide6.QtWidgets import QInputDialog, QMessageBox

from app.gee import auth, config
from app.ui.encabezado import Encabezado
from app.ui.ventana_principal import VentanaPrincipal


# ---- config / auth puros ----

def test_olvidar_project_conserva_otras_claves(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    config.guardar_project("mi-proyecto")
    ruta = config._ruta_config()
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    datos["otra"] = 7
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    config.olvidar_project()
    assert config.leer_project() is None
    assert json.loads(ruta.read_text(encoding="utf-8")) == {"otra": 7}


def test_olvidar_project_sin_config_no_falla(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    config.olvidar_project()
    assert config.leer_project() is None


def test_cerrar_sesion_local_borra_solo_ese_archivo(tmp_path):
    cred = tmp_path / "credentials"
    cred.write_text("{}")
    otro = tmp_path / "otro.txt"
    otro.write_text("x")
    assert auth.hay_credenciales(cred)
    assert auth.cerrar_sesion_local(cred) is True
    assert not cred.exists() and otro.exists()
    assert auth.cerrar_sesion_local(cred) is False
    assert not auth.hay_credenciales(cred)


# ---- UI ----

@pytest.fixture
def cred(tmp_path, monkeypatch):
    ruta = tmp_path / "credentials"
    ruta.write_text("{}")
    monkeypatch.setattr(auth, "ruta_credenciales", lambda: ruta)
    return ruta


@pytest.fixture(autouse=True)
def _sin_ee_real(monkeypatch):
    monkeypatch.setattr(auth, "reiniciar_sesion", lambda: None)


def test_chip_sin_y_con_proyecto(qtbot, cred):
    enc = Encabezado()
    qtbot.addWidget(enc)
    assert enc.chip_ee.text() == "●  Earth Engine · sin proyecto"
    assert enc.act_configurar.text() == "Configurar proyecto…"
    assert enc.act_desvincular.isVisible() is False
    config.guardar_project("mi-proyecto")
    enc.actualizar()
    assert enc.chip_ee.text() == "●  Earth Engine · mi-proyecto"
    assert enc.act_configurar.text() == "Cambiar proyecto…"
    assert enc.act_desvincular.isVisible() is True
    assert "mi-proyecto" in enc.chip_ee.toolTip()


def test_chip_corta_id_largo(qtbot, cred):
    largo = "un-proyecto-con-id-muy-largo-123456"
    config.guardar_project(largo)
    enc = Encabezado()
    qtbot.addWidget(enc)
    assert enc.chip_ee.text().endswith("…") and largo not in enc.chip_ee.text()
    assert largo in enc.chip_ee.toolTip()


def test_cerrar_sesion_solo_con_credenciales(qtbot, cred):
    enc = Encabezado()
    qtbot.addWidget(enc)
    assert enc.act_cerrar_sesion.isVisible() is True
    cred.unlink()
    enc.actualizar()
    assert enc.act_cerrar_sesion.isVisible() is False


@pytest.fixture
def ventana(qtbot, mapa_stub, monkeypatch, cred):
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    v._debounce_conteo.timeout.disconnect()
    return v


def _preguntar(monkeypatch, respuesta):
    llamadas = []

    def q(parent, titulo, texto, *a, **k):
        llamadas.append(texto)
        return QMessageBox.StandardButton.Yes if respuesta else QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox, "question", staticmethod(q))
    return llamadas


def test_desvincular_confirma_y_deja_sin_proyecto(ventana, monkeypatch):
    config.guardar_project("mi-proyecto")
    ventana.encabezado.actualizar()
    ventana._mapa.previews_cargados.append(("url", None))
    textos = _preguntar(monkeypatch, True)
    ventana._desvincular_project()
    assert "mi-proyecto" in textos[0] and "no se borra" in textos[0]
    assert config.leer_project() is None
    assert ventana.encabezado.chip_ee.text().endswith("sin proyecto")
    assert ventana._mapa.previews_cargados == []


def test_desvincular_cancelado_no_cambia(ventana, monkeypatch):
    config.guardar_project("mi-proyecto")
    _preguntar(monkeypatch, False)
    ventana._desvincular_project()
    assert config.leer_project() == "mi-proyecto"


def test_cambiar_valido_guarda(ventana, qtbot, monkeypatch):
    config.guardar_project("viejo")
    visto = {}

    def get_text(parent, titulo, texto, *a, text="", **k):
        visto["precargado"] = text
        return "nuevo", True
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(get_text))
    monkeypatch.setattr(auth, "intentar_inicializar", lambda pid: pid == "nuevo")
    ventana._configurar_project()
    qtbot.waitUntil(lambda: config.leer_project() == "nuevo", timeout=5000)
    assert visto["precargado"] == "viejo"
    assert "nuevo" in ventana.encabezado.chip_ee.text()


def test_cambiar_invalido_no_guarda(ventana, qtbot, monkeypatch):
    config.guardar_project("viejo")
    avisos = []
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("malo", True)))
    monkeypatch.setattr(auth, "intentar_inicializar", lambda pid: False)
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda p, t, m, *a: avisos.append(m)))
    ventana._configurar_project()
    qtbot.waitUntil(lambda: bool(avisos), timeout=5000)
    assert "No se pudo usar malo" in avisos[0]
    assert config.leer_project() == "viejo"


def test_cerrar_sesion_borra_credenciales_y_desvincula(ventana, monkeypatch, cred):
    config.guardar_project("mi-proyecto")
    textos = _preguntar(monkeypatch, True)
    ventana._cerrar_sesion_google()
    assert "geemap" in textos[0]
    assert not cred.exists()
    assert config.leer_project() is None


def test_cerrar_sesion_cancelado_conserva_todo(ventana, monkeypatch, cred):
    config.guardar_project("mi-proyecto")
    _preguntar(monkeypatch, False)
    ventana._cerrar_sesion_google()
    assert cred.exists() and config.leer_project() == "mi-proyecto"


def test_submenu_archivo_comparte_acciones(ventana):
    from PySide6.QtWidgets import QMenu
    menus = {m.title(): m for m in ventana.findChildren(QMenu)}
    m = menus["Proyecto de Earth Engine"]
    assert ventana.encabezado.act_desvincular in m.actions()
    assert ventana.encabezado.act_configurar in m.actions()


def test_validar_sin_credenciales_autentica_primero(qtbot, tmp_path, monkeypatch):
    from app.ui.workers import WorkerValidarProject
    cred = tmp_path / "sin_cred"
    monkeypatch.setattr(auth, "ruta_credenciales", lambda: cred)
    orden = []
    monkeypatch.setattr(auth, "autenticar_localhost", lambda: (orden.append("auth"), cred.write_text("{}")))
    monkeypatch.setattr(auth, "intentar_inicializar", lambda pid: orden.append("init") or True)
    w = WorkerValidarProject("p")
    res = []
    w.senales.validado.connect(lambda p, ok: res.append(ok))
    w.run()
    assert orden == ["auth", "init"] and res == [True]


def test_desvincular_durante_validacion_no_guarda(ventana):
    ventana._token_validacion = ventana._token_project
    ventana._olvidar_project()
    ventana._on_project_validado("nuevo", True)
    assert config.leer_project() is None
