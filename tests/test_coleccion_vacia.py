"""Aborto temprano por colección vacía en `construir_imagen` (sin GEE ni red)."""
import pytest

from app.gee import ejecutor
from app.gee.errores import ColeccionVacia, ErrorEjecucionGEE
from tests.test_conteo_nubes import _sol, fake_ee  # noqa: F401  (fixture reusada)


def _con_conteos(fake, **conteos):
    """Hace que `ee.Dictionary(...).getInfo()` devuelva estos conteos."""
    class Dictionary:
        def __init__(s, d): s.d = d

        def getInfo(s):
            fake.getinfo_llamadas += 1
            return {k: conteos[k] for k in s.d}
    fake.Dictionary = Dictionary


def test_cero_imagenes_aborta_antes_de_procesar(fake_ee):
    _con_conteos(fake_ee, total=0, filtradas=0)
    with pytest.raises(ColeccionVacia, match="No hay imágenes") as exc:
        ejecutor.construir_imagen(_sol())
    assert isinstance(exc.value, ErrorEjecucionGEE)
    assert "la fecha final no se incluye" in str(exc.value)
    nombres = [n for n, _ in fake_ee.log]
    assert "maskClouds" not in nombres and "spectralIndices" not in nombres
    assert fake_ee.getinfo_llamadas == 1


def test_filtro_de_nubes_deja_cero_sugiere_subir_umbral(fake_ee):
    _con_conteos(fake_ee, total=4, filtradas=0)
    with pytest.raises(ColeccionVacia, match="ninguna con menos de 20 % de nubes") as exc:
        ejecutor.construir_imagen(_sol())
    assert "Hay 4 imágenes" in str(exc.value) and "Subir el máximo de nubes" in str(exc.value)


def test_sin_filtro_de_nubes_cuenta_solo_el_total(fake_ee):
    _con_conteos(fake_ee, total=0)
    with pytest.raises(ColeccionVacia, match="No hay imágenes"):
        ejecutor.construir_imagen(_sol(max_nubes_pct=None))


def test_con_imagenes_sigue_normal(fake_ee):
    _con_conteos(fake_ee, total=5, filtradas=2)
    ejecutor.construir_imagen(_sol())
    assert [n for n, _ in fake_ee.log][-2:] == ["select", "clip"]


def test_la_serie_no_aborta_por_coleccion_vacia(fake_ee):
    _con_conteos(fake_ee, total=0, filtradas=0)
    ejecutor.construir_coleccion(_sol())          # la serie resuelve n=0 por período
    assert fake_ee.getinfo_llamadas == 0


def test_mensaje_usa_el_nombre_legible_del_sensor(fake_ee):
    _con_conteos(fake_ee, total=0, filtradas=0)
    with pytest.raises(ColeccionVacia, match=r"Sentinel-2 · reflectancia de superficie"):
        ejecutor.construir_imagen(_sol())
