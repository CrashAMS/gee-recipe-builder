import pytest
from app.dominio.estimador import estimar_tamano_descarga, LIMITE_BYTES


def test_aoi_chica_no_excede():
    e = estimar_tamano_descarga((-58.5, -34.6, -58.4, -34.5), escala_m=10, n_bandas=1)
    assert not e.excede


def test_aoi_grande_excede_bytes():
    e = estimar_tamano_descarga((-60.0, -35.0, -58.0, -33.0), escala_m=10, n_bandas=3)
    assert e.excede_bytes and e.excede


def test_excede_lado_px():
    e = estimar_tamano_descarga((-60.0, -35.0, -58.0, -33.0), escala_m=1, n_bandas=1)
    assert e.excede_lado


def test_math_dtype():
    e = estimar_tamano_descarga((0.0, 0.0, 0.001, 0.001), escala_m=10, n_bandas=2, dtype="float32")
    assert e.bytes_estimados == e.ancho_px * e.alto_px * 2 * 4


def test_motivo_ok_cuando_no_excede():
    e = estimar_tamano_descarga((-58.5, -34.6, -58.4, -34.5), escala_m=10, n_bandas=1)
    assert e.motivo == "ok"


def test_motivo_excede_bytes_y_lado():
    e = estimar_tamano_descarga((-60.0, -35.0, -58.0, -33.0), escala_m=1, n_bandas=3)
    assert e.motivo == "excede_bytes_y_lado"


def test_texto_estimacion_ok_y_excede():
    from app.dominio.estimador import texto_estimacion
    ok = estimar_tamano_descarga((-58.5, -34.6, -58.4, -34.5), escala_m=10, n_bandas=1)
    t = texto_estimacion(ok, descarga_directa=True)
    assert t.startswith("≈ ") and "MB" in t and "Drive" not in t
    grande = estimar_tamano_descarga((-60.0, -35.0, -58.0, -33.0), escala_m=10, n_bandas=1)
    assert "usá Drive" in texto_estimacion(grande, descarga_directa=True)
    assert "usá Drive" not in texto_estimacion(grande, descarga_directa=False)


# ---------- aviso vivo (nivel + texto) ----------
from app.dominio.estimador import (  # noqa: E402
    NIVEL_ALERTA, NIVEL_AVISO, NIVEL_OK, NIVEL_SIN_AREA, aviso_de_tamano)

_CHICA = (-58.5, -34.6, -58.4, -34.5)
_GRANDE = (-60.0, -35.0, -58.0, -33.0)


def test_aviso_sin_area():
    assert aviso_de_tamano(None, 10).nivel == NIVEL_SIN_AREA
    a = aviso_de_tamano((-58.5, -34.6, -58.5, -34.5), 10)          # línea
    assert a.nivel == NIVEL_SIN_AREA and "sin área" in a.texto and "px" not in a.texto


def test_aviso_ok_entra_por_descarga_directa():
    a = aviso_de_tamano(_CHICA, 10, n_bandas=1)
    assert a.nivel == NIVEL_OK and "entra por descarga directa" in a.texto and "1 banda" in a.texto


def test_aviso_cuenta_las_bandas_de_todos_los_indices():
    uno, tres = aviso_de_tamano(_CHICA, 10, 1), aviso_de_tamano(_CHICA, 10, 3)
    assert "3 bandas" in tres.texto
    mb = lambda t: float(t.split("~")[1].split(" MB")[0])  # noqa: E731
    assert mb(tres.texto) == pytest.approx(3 * mb(uno.texto), rel=0.05)


def test_aviso_motivo_y_nivel():
    solo_bytes = aviso_de_tamano(_GRANDE, 30, 1)
    assert solo_bytes.nivel == NIVEL_AVISO and "supera 32 MB" in solo_bytes.texto
    ambos = aviso_de_tamano(_GRANDE, 10, 1)
    assert ambos.nivel == NIVEL_ALERTA and "32 MB y 10000 px" in ambos.texto
    assert "Drive" in ambos.texto


def test_aviso_con_salida_drive_no_alerta():
    a = aviso_de_tamano(_GRANDE, 10, 1, descarga_directa=False)
    assert a.nivel == NIVEL_OK and "Drive" not in a.texto and "excede" not in a.texto
