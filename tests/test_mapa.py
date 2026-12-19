"""Tests para el mapa interactivo — F3b (piezas sin display)."""
import json

import pytest
from urllib.request import urlopen

from app.mapa.bridge import MapBridge
from app.mapa.preview import (
    PALETAS, VIS_PARAMS_DEFAULT, PreviewResultado, estirar_vis_al_rango, paleta_por_dominio,
    bbox_de_geometria, grilla_preview, imagen_png_para, vis_para_leyenda,
)
from app.mapa.servidor import ServidorMapa


class _ResultadoFake:
    def __init__(self, d):
        self._d = d

    def getInfo(self):
        return self._d


class _ImagenFake:
    """Sustituto de ee.Image para testear el auto-stretch sin tocar GEE."""

    def __init__(self, stats, rompe=False):
        self._stats = stats
        self._rompe = rompe

    def geometry(self):
        return None

    def reduceRegion(self, **kwargs):
        if self._rompe:
            raise RuntimeError("boom")
        return _ResultadoFake(self._stats)


def test_servidor_sirve_archivo(tmp_path):
    (tmp_path / "index.html").write_text("<html>ok</html>", encoding="utf-8")
    srv = ServidorMapa(tmp_path)
    srv.iniciar()
    try:
        resp = urlopen(f"http://127.0.0.1:{srv.puerto}/index.html", timeout=5)
        assert resp.status == 200
        assert b"ok" in resp.read()
    finally:
        srv.detener()


def test_servidor_es_local_y_puerto_valido(tmp_path):
    srv = ServidorMapa(tmp_path)
    srv.iniciar()
    try:
        assert srv._httpd.server_address[0] == "127.0.0.1"
        assert srv.puerto > 0
    finally:
        srv.detener()


def test_bridge_cachea_y_emite_geometria():
    bridge = MapBridge()
    geom = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}
    recibidas = []
    bridge.aoi_recibida.connect(recibidas.append)
    bridge.polygon_drawn(json.dumps(geom))
    assert bridge.ultima_geometria == geom
    assert recibidas == [geom]


def test_bridge_ignora_json_malformado():
    bridge = MapBridge()
    bridge.polygon_drawn("no es json {")
    assert bridge.ultima_geometria is None


def test_bridge_borra_aoi():
    bridge = MapBridge()
    bridge.polygon_drawn(json.dumps({"type": "Polygon", "coordinates": [[[0, 0]]]}))
    bridge.aoi_borrada()
    assert bridge.ultima_geometria is None


def test_widget_mapa_sin_webengine_da_mensaje_accionable(qtbot, monkeypatch):
    # Simula PySide6 >=6.12 (QtWebEngine fuera de Addons): el error dice qué instalar.
    import sys

    import pytest

    from app.mapa.widget_mapa import QtWebEngineNoDisponible, WidgetMapa

    monkeypatch.setitem(sys.modules, "PySide6.QtWebEngineWidgets", None)
    with pytest.raises(QtWebEngineNoDisponible, match=r"PySide6-Addons>=6\.7,<6\.12"):
        WidgetMapa()


def _mock_reducer(monkeypatch):
    # ee.Reducer.percentile() exige ee.Initialize(); en tests offline lo neutralizamos
    # (el _ImagenFake.reduceRegion ignora el reducer igual).
    import ee
    monkeypatch.setattr(ee.Reducer, "percentile", staticmethod(lambda *a, **k: None), raising=False)


def test_preview_stretch_aplica_percentiles_y_marca_estirado(monkeypatch):
    _mock_reducer(monkeypatch)
    vis, estirado = estirar_vis_al_rango(
        _ImagenFake({"NDVI_p2": 0.16, "NDVI_p98": 0.34}), VIS_PARAMS_DEFAULT)
    assert (vis["min"], vis["max"]) == (0.16, 0.34)
    assert estirado is True
    assert vis["palette"] == VIS_PARAMS_DEFAULT["palette"]  # paleta intacta


def test_preview_stretch_no_muta_el_vis_de_entrada(monkeypatch):
    _mock_reducer(monkeypatch)
    estirar_vis_al_rango(_ImagenFake({"NDVI_p2": 0.16, "NDVI_p98": 0.34}), VIS_PARAMS_DEFAULT)
    assert VIS_PARAMS_DEFAULT["min"] == 0 and VIS_PARAMS_DEFAULT["max"] == 1


def test_preview_stretch_falla_no_estirado_y_sin_mutar(monkeypatch):
    _mock_reducer(monkeypatch)
    vis, estirado = estirar_vis_al_rango(_ImagenFake(None, rompe=True), VIS_PARAMS_DEFAULT)
    assert (vis["min"], vis["max"]) == (0, 1)
    assert estirado is False
    assert VIS_PARAMS_DEFAULT["min"] == 0 and VIS_PARAMS_DEFAULT["max"] == 1


def test_preview_stretch_rango_degenerado_no_estirado(monkeypatch):
    _mock_reducer(monkeypatch)
    vis, estirado = estirar_vis_al_rango(
        _ImagenFake({"NDVI_p2": 0.5, "NDVI_p98": 0.5}), VIS_PARAMS_DEFAULT)
    assert (vis["min"], vis["max"]) == (0, 1)
    assert estirado is False


class _ImagenVisualizable(_ImagenFake):
    def __init__(self, stats):
        super().__init__(stats)
        self.vis_pedido = None
        self.clip_a = None

    def visualize(self, **vis):
        self.vis_pedido = vis
        return self

    def clip(self, geom):
        self.clip_a = geom
        return self


_GEOM = {"type": "Polygon", "coordinates": [[[-58.40, -34.60], [-58.38, -34.60], [-58.38, -34.58],
                                              [-58.40, -34.58], [-58.40, -34.60]]]}


def _fake_ee_png(monkeypatch, pedidos):
    import ee
    monkeypatch.setattr(ee, "Image", lambda x: x)
    monkeypatch.setattr(ee, "Geometry", lambda g: ("geom", g), raising=False)
    monkeypatch.setattr(ee.data, "computePixels",
                        lambda req: pedidos.append(req) or b"\x89PNG-fake")


def test_imagen_png_para_devuelve_una_imagen_con_bounds_del_aoi(monkeypatch):
    _mock_reducer(monkeypatch)
    pedidos = []
    _fake_ee_png(monkeypatch, pedidos)
    img = _ImagenVisualizable({"NDVI_p2": 0.1, "NDVI_p98": 0.9})
    res = imagen_png_para(img, _GEOM)
    assert isinstance(res, PreviewResultado)
    assert res.png == b"\x89PNG-fake" and res.bounds == (-58.40, -34.60, -58.38, -34.58)
    assert (res.vis["min"], res.vis["max"]) == (0.1, 0.9) and res.estirado is True
    assert img.vis_pedido == res.vis and img.clip_a == ("geom", _GEOM)
    assert len(pedidos) == 1 and pedidos[0]["fileFormat"] == "PNG"        # UNA sola llamada de píxeles


def test_imagen_png_para_override_respeta_min_max_y_no_estira(monkeypatch):
    pedidos = []
    _fake_ee_png(monkeypatch, pedidos)
    img = _ImagenVisualizable({"NDVI_p2": 0.1, "NDVI_p98": 0.9})   # no debe leerse
    res = imagen_png_para(img, _GEOM, {"min": -1, "max": 2, "palette": ["000000", "ffffff"]},
                          auto_stretch=False)
    assert (res.vis["min"], res.vis["max"]) == (-1, 2)
    assert res.estirado is False
    assert img.vis_pedido["min"] == -1


def test_bbox_de_geometria_polygon_y_multipolygon():
    assert bbox_de_geometria(_GEOM) == (-58.40, -34.60, -58.38, -34.58)
    multi = {"type": "MultiPolygon", "coordinates": [_GEOM["coordinates"],
                                                      [[[-57.0, -33.0], [-56.0, -33.0], [-56.0, -32.0], [-57.0, -33.0]]]]}
    assert bbox_de_geometria(multi) == (-58.40, -34.60, -56.0, -32.0)


def test_grilla_lado_mayor_1500_respeta_proporcion():
    g = grilla_preview((-60.0, -36.0, -58.0, -35.0))          # ancho ≈ 2×, alto en mercator ≈ 1.2×
    d = g["dimensions"]
    assert max(d["width"], d["height"]) == 1500 and d["width"] > d["height"]
    ancho_m = g["affineTransform"]["scaleX"] * d["width"]
    alto_m = -g["affineTransform"]["scaleY"] * d["height"]
    assert d["width"] / d["height"] == pytest.approx(ancho_m / alto_m, rel=1e-3)
    alta = grilla_preview((-59.0, -37.0, -58.9, -34.0))        # AOI alta: el lado mayor es el alto
    assert alta["dimensions"]["height"] == 1500 and alta["dimensions"]["width"] < 1500
    assert g["crsCode"] == "EPSG:3857"


def test_grilla_no_pide_mas_resolucion_que_la_escala():
    chica = grilla_preview((-58.40, -34.60, -58.38, -34.58), escala=10)   # ~2 km a 10 m ≈ 220 px
    assert max(chica["dimensions"].values()) < 400
    grande = grilla_preview((-60.0, -36.0, -58.0, -35.0), escala=10)      # 200 km a 10 m: tope 1500
    assert max(grande["dimensions"].values()) == 1500


def test_paleta_por_dominio_conocido_y_desconocido():
    assert paleta_por_dominio("vegetation") == "vegetación"
    assert paleta_por_dominio("water") == "agua"
    assert paleta_por_dominio("urban") == "genérica"
    assert paleta_por_dominio("kernel") == "genérica"
    assert paleta_por_dominio("inventado") == "genérica"
    assert paleta_por_dominio(None) == "genérica"
    assert set(PALETAS) >= {"vegetación", "agua", "quemado", "suelo", "nieve", "genérica"}


def test_vis_para_leyenda_antepone_hash_a_hex_y_deja_nombres_css():
    vis = {"min": 0, "max": 1, "palette": ["white", "CE7E45", "#112233", "abc"]}
    out = vis_para_leyenda(vis)
    assert out["palette"] == ["white", "#CE7E45", "#112233", "#abc"]
    assert vis["palette"][1] == "CE7E45"   # no muta la entrada


# --- F7: WorkerPreview selecciona UNA banda ---
def _correr_worker_preview(monkeypatch, indices, banda):
    from app.dominio.aoi import desde_bbox
    from app.dominio.receta import Receta
    from app.gee import ejecutor
    from app.mapa import preview
    from app.ui import workers

    seleccionadas = []

    class ImagenSelect:
        def select(self, b):
            seleccionadas.append(b)
            return ("img", b)

    receta = Receta(sensor="COPERNICUS/S2_SR_HARMONIZED", indices=indices,
                    geometria=desde_bbox(-59.0, -35.0, -58.0, -34.0),
                    fecha_inicio="2024-01-01", fecha_fin="2024-02-01", mascara_nubes=True,
                    composicion="median", salida="preview")
    monkeypatch.setattr(workers.auth, "asegurar_sesion", lambda pid=None: "p")
    monkeypatch.setattr(workers, "solicitud_desde_receta", lambda r: object())
    monkeypatch.setattr(ejecutor, "construir_imagen", lambda sol: ImagenSelect())
    monkeypatch.setattr(preview, "imagen_png_para", lambda img, aoi, vis, auto_stretch, escala=None:
                        PreviewResultado(b"url", (0, 0, 0, 0), {"img": img}, False))
    w = workers.WorkerPreview(receta, banda=banda)
    ok, err = [], []
    w.senales.terminado.connect(ok.append)
    w.senales.error.connect(lambda t, m: err.append((t, m)))
    w.run()
    return seleccionadas, ok, err


def test_worker_preview_selecciona_la_banda_pedida(monkeypatch):
    sel, ok, err = _correr_worker_preview(monkeypatch, ["NDVI", "EVI"], "EVI")
    assert sel == ["EVI"] and not err
    assert ok[0].png == b"url" and ok[0].vis == {"img": ("img", "EVI")}


def test_worker_preview_default_es_el_primer_indice(monkeypatch):
    sel, ok, err = _correr_worker_preview(monkeypatch, ["NDVI", "EVI"], None)
    assert sel == ["NDVI"] and not err


def test_worker_preview_banda_ajena_emite_error(monkeypatch):
    sel, ok, err = _correr_worker_preview(monkeypatch, ["NDVI", "EVI"], "NDWI")
    assert not ok and err and "NDWI" in err[0][1]


@pytest.mark.parametrize("payload", ["[1, 2]", "42", '"Polygon"', '{"coordinates": []}', '{"type": ""}'])
def test_bridge_descarta_json_sin_forma_de_geojson(payload):
    bridge = MapBridge()
    recibidas = []
    bridge.aoi_recibida.connect(recibidas.append)
    bridge.polygon_drawn(payload)
    assert bridge.ultima_geometria is None and recibidas == []
