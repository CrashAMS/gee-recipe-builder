"""Revisión de dominio, tanda B2 (F3): serie con cobertura, colores honestos, script y CSV."""
import pytest

from app.dominio import avisos
from app.dominio.compilador import comentarios as _c
from app.dominio.compilador import dialecto_js, dialecto_python
from tests.test_compilador import SERIE_MENSUAL, _receta


# ---- D1/D5: script con cobertura y período vacío ----

@pytest.mark.parametrize("dialecto", [dialecto_js, dialecto_python], ids=["js", "py"])
def test_serie_script_calcula_pct_zona_con_dato(dialecto):
    s = dialecto.compilar(_receta(**SERIE_MENSUAL))
    assert "ee.Reducer.count()" in s and "ee.Image.constant(1).clip(aoi)" in s
    assert "pct_zona_con_dato" in s and "n_escenas" in s


def test_comparacion_js_imprime_imagenes_del_periodo_y_avisa_si_es_cero():
    s = dialecto_js.compilar(_receta(**COMPARACION))
    assert "print('Imágenes en', inicio, '→', fin, n);" in s
    assert "ERROR: no hay imágenes entre" in s


def test_comparacion_py_error_legible_si_periodo_vacio():
    s = dialecto_python.compilar(_receta(**COMPARACION))
    assert "No hay imágenes entre" in s and "if n == 0:" in s


COMPARACION = dict(SERIE_MENSUAL, producto="comparacion", fecha_inicio="2022-01-01", fecha_fin="2022-02-01",
                   fecha_inicio_2="2023-01-01", fecha_fin_2="2023-02-01", indices=["NBR"])
for _k in ("periodo",):
    COMPARACION.pop(_k, None)


# ---- D3/D4: rangos ----

@pytest.mark.parametrize("indice,rango", [("BAI", (0, 300)), ("MIRBI", (1, 4)), ("S2REP", (690, 740))])
def test_rango_propio_de_indices_no_normalizados(indice, rango):
    mn, mx, _ = _c.vis_params(_PlanSinTerreno(), indice)
    assert (mn, mx) == rango


class _PlanSinTerreno:
    def paso(self, tipo):
        return None


def test_rango_por_dominio_si_no_hay_tabla():
    assert _c.vis_params(_PlanSinTerreno(), "NDVI")[:2] == (0, 1)


def test_dnbr_rango_fijo_y_blanco_en_cero():
    mn, mx, pal = _c.vis_diferencia("NBR")
    assert (mn, mx) == (-0.5, 0.9) and len(pal) == 15
    assert pal[5] == "F7F7F7" and pal[0] == "1A9850" and pal[-1] == "8C2D04"   # índice 5 = valor 0


def test_dx_simetrico_fijo_y_dbai_escalado():
    assert _c.vis_diferencia("NDVI")[:2] == (-0.5, 0.5)
    assert _c.vis_diferencia("NBR2")[:2] == (-1.0, 1.0)
    assert _c.vis_diferencia("BAI")[:2] == (-150.0, 150.0)


def test_script_comparacion_nbr_lleva_rango_y_clases_dnbr():
    s = dialecto_js.compilar(_receta(**COMPARACION))
    assert "min: -0.5, max: 0.9" in s
    assert "Key y Benson" in s and "dNBR×1000" in s and "rebrote alto" in s


def test_nota_dnbr_cita_los_cortes_en_unidades_de_la_app():
    for corte in ("−0,25", "−0,10", "0,10", "0,27", "0,44", "0,66"):
        assert corte in avisos.NOTA_DNBR_CLASES


# ---- D3: la vista previa de dX no usa percentiles ----

def test_worker_preview_dx_no_estira(monkeypatch):
    from app.mapa import preview
    from app.ui import workers
    from app.gee import ejecutor
    from app.dominio.receta import Receta
    visto = {}

    class _Img:
        def select(self, b):
            return self

    monkeypatch.setattr(workers.auth, "asegurar_sesion", lambda pid=None: "p")
    monkeypatch.setattr(workers, "solicitud_desde_receta", lambda r: object())
    monkeypatch.setattr(ejecutor, "construir_imagen", lambda sol: _Img())
    monkeypatch.setattr(preview, "imagen_png_para",
                        lambda img, aoi, vis, auto_stretch=True, simetrico=False, escala=None:
                        visto.update(stretch=auto_stretch, vis=vis) or preview.PreviewResultado(b"", (0, 0, 0, 0), vis, False))
    r = Receta(sensor="COPERNICUS/S2_SR_HARMONIZED", indices=["NDVI"],
               geometria={"type": "Polygon", "coordinates": [[[-58.5, -34.6], [-58.4, -34.6], [-58.4, -34.5],
                                                            [-58.5, -34.5], [-58.5, -34.6]]]},
               fecha_inicio="2022-01-01", fecha_fin="2022-02-01", fecha_inicio_2="2023-01-01",
               fecha_fin_2="2023-02-01", mascara_nubes=True, composicion="median", salida="preview",
               producto="comparacion")
    ok = []
    w = workers.WorkerPreview(r, banda="dNDVI")
    w.senales.terminado.connect(ok.append)
    w.run()
    assert visto["stretch"] is False and (visto["vis"]["min"], visto["vis"]["max"]) == (-0.5, 0.5)
    assert "rango fijo" in ok[0].nota
