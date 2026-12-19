"""Aviso de versión nueva: comparación de versiones, consulta (sin red real) y aviso en el encabezado."""
import tomllib
from pathlib import Path

import pytest

from app import __version__, actualizaciones
from app.actualizaciones import buscar_version_nueva, es_mas_nueva, parsear_version


class _Resp:
    def __init__(self, status=200, datos=None):
        self.status_code = status
        self._datos = datos

    def json(self):
        if isinstance(self._datos, Exception):
            raise self._datos
        return self._datos


def _fake_get(monkeypatch, resp):
    import requests
    llamadas = []

    def get(url, **kw):
        llamadas.append((url, kw))
        if isinstance(resp, Exception):
            raise resp
        return resp

    monkeypatch.setattr(requests, "get", get)
    return llamadas


def test_version_coincide_con_pyproject():
    raiz = Path(__file__).resolve().parent.parent
    datos = tomllib.loads((raiz / "pyproject.toml").read_text(encoding="utf-8"))
    assert datos["project"]["version"] == __version__


@pytest.mark.parametrize("texto, esperado", [
    ("v0.1.2", (0, 1, 2)), ("0.1.2", (0, 1, 2)), (" v1.0 ", (1, 0)), ("2", (2,)),
    ("v1.2.3-beta", None), ("nightly", None), ("", None), (None, None), (12, None),
])
def test_parsear_version(texto, esperado):
    assert parsear_version(texto) == esperado


@pytest.mark.parametrize("candidata, actual, esperado", [
    ("v0.1.2", "0.1.1", True), ("v0.2", "0.1.9", True), ("v0.10.0", "0.9.0", True),
    ("v0.1.1", "0.1.1", False), ("v0.1.0", "0.1.1", False), ("v0.2", "0.2.0", False),
    ("basura", "0.1.1", False), (None, "0.1.1", False),
])
def test_es_mas_nueva(candidata, actual, esperado):
    assert es_mas_nueva(candidata, actual) is esperado


def test_buscar_devuelve_la_version_si_es_mas_nueva(monkeypatch):
    llamadas = _fake_get(monkeypatch, _Resp(datos={"tag_name": "v9.9.9", "html_url": "https://otro.sitio/x"}))
    assert buscar_version_nueva(actual="0.1.1") == "9.9.9"
    assert llamadas[0][0] == actualizaciones.URL_API
    assert llamadas[0][1]["timeout"] > 0          # nunca sin timeout


@pytest.mark.parametrize("resp", [
    _Resp(datos={"tag_name": "v0.1.1"}),           # misma versión
    _Resp(datos={"tag_name": "v0.0.9"}),           # más vieja
    _Resp(status=403, datos={"message": "rate limit"}),
    _Resp(status=404, datos={}),
    _Resp(datos={}),                               # sin tag
    _Resp(datos=["no", "es", "dict"]),
    _Resp(datos=ValueError("no es JSON")),
    OSError("sin internet"),
])
def test_buscar_sin_aviso_y_sin_explotar(monkeypatch, resp):
    _fake_get(monkeypatch, resp)
    assert buscar_version_nueva(actual="0.1.1") is None


def test_encabezado_muestra_el_aviso_y_abre_la_pagina_fija(qtbot, monkeypatch):
    from app.ui import encabezado as mod

    enc = mod.Encabezado()
    qtbot.addWidget(enc)
    assert enc.btn_version.isHidden()             # sin aviso hasta que haya versión nueva

    enc.mostrar_version_nueva("9.9.9")
    assert not enc.btn_version.isHidden()
    assert "9.9.9" in enc.btn_version.text()

    abiertas = []
    monkeypatch.setattr(mod.QDesktopServices, "openUrl", lambda url: abiertas.append(url.toString()))
    enc.btn_version.click()
    assert abiertas == [actualizaciones.URL_DESCARGA]


def test_la_ventana_no_consulta_al_construirse_y_avisa_cuando_hay_nueva(qtbot, monkeypatch):
    from app.ui import ventana_principal as vp

    consultas = []
    monkeypatch.setattr(actualizaciones, "buscar_version_nueva",
                        lambda *a, **k: consultas.append(1) or "9.9.9")
    v = vp.VentanaPrincipal()
    qtbot.addWidget(v)
    assert consultas == []                         # el constructor no toca la red
    assert v.encabezado.btn_version.isHidden()

    v.buscar_version_nueva()
    qtbot.waitUntil(lambda: not v.encabezado.btn_version.isHidden(), timeout=5000)
    assert consultas == [1]
    assert "9.9.9" in v.encabezado.btn_version.text()
