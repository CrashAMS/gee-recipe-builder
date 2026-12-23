"""Salida de imágenes: qué entrega cada producto, imágenes de la serie y stack vs. archivos separados.
Headless, sin GEE."""
import io
import json
import zipfile

import pytest
from PySide6.QtCore import QDate

from app.dominio import salida_imagenes as si
from app.dominio.compilador import dialecto_js, dialecto_python
from app.dominio.receta import Producto, Salida
from app.dominio.receta_json import a_json, desde_json
from app.gee import descarga
from app.gee.exportador import ConfigExport, DestinoExport, configs_por_banda
from app.ui import panel_formulario as pf
from app.ui.ventana_principal import VentanaPrincipal
from tests.helpers_indices import solo, tildar
from tests.test_compilador import SERIE_ANUAL, SERIE_MENSUAL, _receta
from tests.test_formulario_tabla import _bbox


# ---------------- dominio ----------------
def test_etiqueta_periodo_segun_tipo():
    assert si.etiqueta_periodo("2014-01-01", "anual") == "2014"
    assert si.etiqueta_periodo("2014-03-01", "mensual") == "2014-03"
    assert si.etiqueta_periodo("2014-03-17", "16_dias") == "2014-03-17"


def test_bandas_serie_indice_x_periodo():
    lista = [("2014-01-01", "2015-01-01"), ("2015-01-01", "2016-01-01")]
    assert si.bandas_serie(["NDVI", "EVI"], lista, "anual") == [
        "NDVI_2014", "NDVI_2015", "EVI_2014", "EVI_2015"]


def test_bandas_receta_por_producto():
    assert si.bandas_receta(_receta(indices=["NDVI", "EVI"])) == ["NDVI", "EVI"]
    assert si.bandas_receta(_receta(**SERIE_MENSUAL)) == []          # serie sin imágenes
    r = _receta(**SERIE_MENSUAL, imagenes_serie=True)
    assert si.bandas_receta(r) == ["NDVI_2023-01", "NDVI_2023-02", "NDVI_2023-03"]
    comp = _receta(producto="comparacion", fecha_inicio="2023-01-01", fecha_fin="2023-02-01",
                   fecha_inicio_2="2023-03-01", fecha_fin_2="2023-04-01")
    assert si.bandas_receta(comp) == ["NDVI_antes", "NDVI_despues", "dNDVI"]
    assert si.nombre_archivo_banda("serie", "NDVI_2014") == "serie_NDVI_2014"


def test_aviso_de_100_bandas():
    assert si.aviso_bandas(100) == ""
    assert si.aviso_bandas(101) == "Son 101 bandas: el archivo puede ser pesado"


def test_aviso_tamano_serie_descarga_grande_manda_a_drive():
    bbox = (-59.0, -35.0, -58.0, -34.0)          # ~1 grado: enorme a 10 m
    a = si.aviso_tamano_imagenes_serie(bbox, 10, 12, Salida.DESCARGA)
    assert "Muy grande para descarga directa: usá Google Drive" in a.texto and a.nivel != "ok"
    d = si.aviso_tamano_imagenes_serie(bbox, 10, 12, Salida.DRIVE)       # Drive no se bloquea ni se avisa
    assert "Muy grande" not in d.texto and d.nivel == "ok"
    chico = si.aviso_tamano_imagenes_serie((-58.5, -34.5, -58.499, -34.499), 10, 3, Salida.DESCARGA)
    assert chico.nivel == "ok" and "Muy grande" not in chico.texto


def test_receta_defaults_y_validaciones():
    r = _receta()
    assert r.archivos == "stack" and r.imagenes_serie is False
    with pytest.raises(ValueError, match="archivos"):
        _receta(archivos="zip")
    with pytest.raises(ValueError, match="solo aplica a la serie"):
        _receta(imagenes_serie=True)
    with pytest.raises(ValueError, match="Descarga o Drive"):
        _receta(**SERIE_MENSUAL, imagenes_serie=True, salida=Salida.PREVIEW)


def test_receta_round_trip_con_y_sin_campos_nuevos():
    r = _receta(**SERIE_ANUAL, imagenes_serie=True, archivos="separados", salida=Salida.DRIVE)
    r2 = desde_json(a_json(r)).receta
    assert (r2.archivos, r2.imagenes_serie) == ("separados", True)
    viejo = json.loads(a_json(_receta()))
    del viejo["receta"]["archivos"], viejo["receta"]["imagenes_serie"]
    r3 = desde_json(json.dumps(viejo)).receta
    assert (r3.archivos, r3.imagenes_serie) == ("stack", False)
    malo = json.loads(a_json(_receta()))
    malo["receta"]["imagenes_serie"] = "si"
    with pytest.raises(Exception, match="imagenes_serie"):
        desde_json(json.dumps(malo))


# ---------------- compilador ----------------
def test_script_serie_con_imagenes_tiene_stack_y_export():
    r = _receta(**SERIE_MENSUAL, imagenes_serie=True, salida=Salida.DRIVE)
    js, py = dialecto_js.compilar(r), dialecto_python.compilar(r)
    for txt in (js, py):
        assert "NDVI" in txt and "2023-01" in txt and "2023-03" in txt and "selfMask()" in txt
    assert "var stack = ee.Image.cat(bandasPeriodo).clip(aoi);" in js
    assert "Export.image.toDrive({image: stack, region: aoi, scale: 10, description: 'serie_imagenes_NDVI'});" in js
    assert "stack = ee.Image.cat(bandas_periodo).clip(aoi)" in py
    assert "image=stack, region=aoi" in py and "for b in" not in py.split("stack = ee.Image.cat")[1]


def test_script_serie_sin_imagenes_no_cambia():
    r = _receta(**SERIE_MENSUAL)
    assert "stack" not in dialecto_js.compilar(r) and "stack" not in dialecto_python.compilar(r)


@pytest.mark.parametrize("salida", [Salida.DRIVE, Salida.DESCARGA])
def test_script_separados_tiene_bucle_por_banda(salida):
    r = _receta(indices=["NDVI", "EVI"], archivos="separados", salida=salida)
    js, py = dialecto_js.compilar(r), dialecto_python.compilar(r)
    assert "var nombresBandas = ['NDVI', 'EVI'];" in js and "nombresBandas.forEach(function(b){" in js
    assert "for b in ['NDVI', 'EVI']:" in py
    assert ".select(b)" in js and ".select(b)" in py
    if salida is Salida.DRIVE:
        assert "description: 'NDVI-EVI_' + b" in js and "task.start()" in py
        assert js.count("Export.image.toDrive") == 1         # un export dentro del bucle
    else:
        assert "getDownloadURL" in js and "getDownloadURL" in py


def test_script_serie_separados_un_export_por_banda():
    r = _receta(**SERIE_MENSUAL, imagenes_serie=True, archivos="separados", salida=Salida.DRIVE)
    js, py = dialecto_js.compilar(r), dialecto_python.compilar(r)
    assert "var nombresBandas = ['NDVI_2023-01', 'NDVI_2023-02', 'NDVI_2023-03'];" in js
    assert "Export.image.toDrive({image: stack.select(b)" in js
    assert "image=stack.select(b)" in py


def test_script_stack_es_un_solo_export():
    r = _receta(indices=["NDVI", "EVI"], archivos="stack", salida=Salida.DRIVE)
    js = dialecto_js.compilar(r)
    assert "nombresBandas" not in js and js.count("Export.image.toDrive") == 1
    # con una sola banda 'separados' no cambia nada
    uno = _receta(archivos="separados", salida=Salida.DRIVE)
    assert dialecto_js.compilar(uno) == dialecto_js.compilar(_receta(salida=Salida.DRIVE))


# ---------------- descarga / export ----------------
def _zip(nombres):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for n in nombres:
            zf.writestr(n, b"II*\x00" + n.encode())
    return buf.getvalue()


def test_extraer_tifs_de_zip_dos_bandas_dos_archivos(tmp_path):
    rutas = descarga.extraer_tifs_de_zip(_zip(["dl.NDVI.tif", "dl.EVI.tif"]), str(tmp_path / "salida.tif"),
                                         ["NDVI", "EVI"])
    carpeta = tmp_path / "salida"
    assert sorted(p.name for p in carpeta.iterdir()) == ["salida_EVI.tif", "salida_NDVI.tif"]
    assert sorted(rutas) == sorted(str(p) for p in carpeta.iterdir())
    assert (carpeta / "salida_NDVI.tif").read_bytes().endswith(b"dl.NDVI.tif")


def test_extraer_tifs_banda_con_guion_bajo_y_sin_lista(tmp_path):
    descarga.extraer_tifs_de_zip(_zip(["dl.NDVI_2014.tif", "dl.NDVI_2015.tif"]), str(tmp_path / "s.tif"))
    assert sorted(p.name for p in (tmp_path / "s").iterdir()) == ["s_NDVI_2014.tif", "s_NDVI_2015.tif"]


def test_extraer_tifs_sin_tif_falla(tmp_path):
    with pytest.raises(ValueError, match="no contiene"):
        descarga.extraer_tifs_de_zip(_zip(["readme.txt"]), str(tmp_path / "s.tif"))


def _descargar(monkeypatch, tmp_path, **kw):
    class Img:
        def getDownloadURL(self, params):
            self.params = params
            return "http://fake/zip"

    class Resp:
        content = _zip(["dl.NDVI.tif", "dl.EVI.tif"])

        def raise_for_status(self):
            pass

    monkeypatch.setattr(descarga.requests, "get", lambda url, timeout=0: Resp())
    img = Img()
    out = descarga.descargar_imagen(img, None, 20, "EPSG:4326", str(tmp_path / "o.tif"), **kw)
    return img, out


def test_descargar_separados_pide_file_per_band_y_devuelve_carpeta(monkeypatch, tmp_path):
    img, out = _descargar(monkeypatch, tmp_path, archivos="separados", bandas=["NDVI", "EVI"])
    assert img.params["filePerBand"] is True
    # con ZIPPED_GEO_TIFF, GEE ignora filePerBand y devuelve un solo .tif (verificado en vivo)
    assert img.params["format"] == "ZIPPED_GEO_TIFF_PER_BAND"
    assert out == str(tmp_path / "o")
    assert sorted(p.name for p in (tmp_path / "o").iterdir()) == ["o_EVI.tif", "o_NDVI.tif"]


def test_descargar_stack_con_dos_tif_sigue_fallando(monkeypatch, tmp_path):
    with pytest.raises(ValueError, match="2 .tif"):
        _descargar(monkeypatch, tmp_path)          # stack = comportamiento de siempre


def test_configs_por_banda():
    cfg = ConfigExport("serie", "serie", DestinoExport.DRIVE, region="R", carpeta_drive="C")
    lista = configs_por_banda(cfg, ["A_1", "B_1"])
    assert [b for b, _ in lista] == ["A_1", "B_1"]
    assert lista[0][1].prefijo_archivo == "serie_A_1" and lista[1][1].descripcion == "serie_B_1"
    assert lista[0][1].carpeta_drive == "C"


def test_dialogo_drive_separados_lanza_una_tarea_por_banda(qtbot):
    from tests.test_dialogo_export import GestorFake
    from app.ui.dialogos.dialogo_export import DialogoExportDrive

    class Img:
        def select(self, b):
            return f"IMG[{b}]"

    g = GestorFake()
    dlg = DialogoExportDrive(image=Img(), region="R", gestor=g, sugerencia_nombre="serie",
                             archivos="separados", bandas=["A", "B", "C"])
    qtbot.addWidget(dlg)
    dlg._on_exportar()
    assert [(i, c.prefijo_archivo) for i, c, _ in g.lanzamientos] == [
        ("IMG[A]", "serie_A"), ("IMG[B]", "serie_B"), ("IMG[C]", "serie_C")]
    claves = [k for _, _, k in g.lanzamientos]
    g.lanzado.emit(claves[0], "t1")
    assert "1 de 3" in dlg._label_estado.text()
    stack = DialogoExportDrive(image="IMG", region="R", gestor=GestorFake(), sugerencia_nombre="x",
                               archivos="stack", bandas=["A", "B"])
    qtbot.addWidget(stack)
    stack._gestor.lanzar  # un solo export con la imagen entera
    stack._on_exportar()
    assert [i for i, _, _ in stack._gestor.lanzamientos] == ["IMG"]


# ---------------- ejecutor (sin Earth Engine: ee falso) ----------------
def test_solicitud_bandas_salida_serie():
    from app.gee.ejecutor import SolicitudEjecucion
    sol = SolicitudEjecucion("c", None, "2023-01-01", "2023-04-01", ["NDVI", "EVI"], False, "median", 10,
                             periodo="mensual", imagenes_serie=True)
    assert sol.bandas_salida == ["NDVI_2023-01", "NDVI_2023-02", "NDVI_2023-03",
                                 "EVI_2023-01", "EVI_2023-02", "EVI_2023-03"]
    assert SolicitudEjecucion("c", None, "a", "b", ["NDVI"], False, "median", 10).bandas_salida == ["NDVI"]


# ---------------- formulario ----------------
@pytest.fixture
def ventana(qtbot, mapa_stub, monkeypatch, tmp_path):
    from app.gee import config
    monkeypatch.setattr(config, "hay_project_configurado", lambda: True)
    for var in ("APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "cfg"))
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    solo(v.form, "NDVI")
    _bbox(v.form)
    v._debounce_conteo.timeout.disconnect()
    return v


def dos(f):
    solo(f, "NDVI")
    tildar(f, "EVI")


def _vis(f, w):
    return f._form_resto.isRowVisible(w)


def _producto(f, p):
    f.combo_producto.setCurrentIndex(f.combo_producto.findData(p))


def _salida(f, valor):
    f.combo_salida.setCurrentIndex(f.combo_salida.findData(valor))


def test_descripcion_de_cada_producto(ventana):
    f = ventana.form
    for p, texto in pf.DESCRIPCION_PRODUCTO.items():
        _producto(f, p)
        assert f.lbl_desc_producto.text() == texto
    assert "Un mapa (GeoTIFF)" in pf.DESCRIPCION_PRODUCTO[Producto.IMAGEN]
    assert "Descargar también las imágenes de cada período" in pf.DESCRIPCION_PRODUCTO[Producto.SERIE_TEMPORAL]
    assert "sin mapa" in pf.DESCRIPCION_PRODUCTO[Producto.TABLA_POLIGONOS]


def test_combo_archivos_visibilidad(ventana):
    f = ventana.form
    assert not _vis(f, f.combo_archivos)                    # imagen con un índice
    dos(f)
    assert _vis(f, f.combo_archivos)                         # varios índices, descarga
    _salida(f, "preview")
    assert not _vis(f, f.combo_archivos)                     # preview no escribe archivos
    _salida(f, "drive")
    assert _vis(f, f.combo_archivos)
    solo(f, "NDVI")
    assert not _vis(f, f.combo_archivos)
    _producto(f, Producto.COMPARACION)
    assert _vis(f, f.combo_archivos)                         # comparación: siempre hay 3 bandas


def test_serie_casilla_y_combo(ventana):
    f = ventana.form
    assert not _vis(f, f.chk_imagenes_serie)
    _producto(f, Producto.SERIE_TEMPORAL)
    assert _vis(f, f.chk_imagenes_serie) and not f.chk_imagenes_serie.isChecked()
    assert not _vis(f, f.combo_archivos) and not f.combo_salida.isEnabled()
    f.chk_imagenes_serie.setChecked(True)
    assert _vis(f, f.combo_archivos) and f.combo_salida.isEnabled()
    f.chk_imagenes_serie.setChecked(False)
    assert not _vis(f, f.combo_archivos) and not f.combo_salida.isEnabled()
    _producto(f, Producto.IMAGEN)
    assert not _vis(f, f.chk_imagenes_serie)


def test_receta_del_formulario_lleva_los_campos(ventana):
    f = ventana.form
    dos(f)
    assert f.receta_actual().archivos == "stack"
    f.combo_archivos.setCurrentIndex(f.combo_archivos.findData("separados"))
    assert f.receta_actual().archivos == "separados"
    _salida(f, "preview")
    assert f.receta_actual().archivos == "stack"             # no aplica con preview
    _salida(f, "descarga")
    _producto(f, Producto.SERIE_TEMPORAL)
    f.fecha_inicio.setDate(QDate(2023, 1, 1))
    f.fecha_fin.setDate(QDate(2023, 4, 1))
    assert f.receta_actual().imagenes_serie is False and f.receta_actual().archivos == "stack"
    f.chk_imagenes_serie.setChecked(True)
    r = f.receta_actual()
    assert r.imagenes_serie and r.archivos == "separados" and r.producto is Producto.SERIE_TEMPORAL
    f.combo_resumen.setCurrentIndex(f.combo_resumen.findData("median"))
    assert f.receta_actual().resumen_zona == "median"
    _producto(f, Producto.IMAGEN)
    assert f.receta_actual().resumen_zona == "mean"          # la mediana de la serie no se arrastra
    _producto(f, Producto.SERIE_TEMPORAL)
    _salida(f, "preview")
    assert f.receta_actual() is None and "Descarga o Drive" in f.ultimo_error()


def test_cargar_receta_restaura_los_campos(ventana):
    f = ventana.form
    r = _receta(**SERIE_MENSUAL, indices=["NDVI", "EVI"], imagenes_serie=True, archivos="separados",
                salida=Salida.DRIVE, geometria=f.receta_actual().geometria)
    f.cargar_receta(desde_json(a_json(r), tolerar_fechas=True))
    assert f.chk_imagenes_serie.isChecked()
    assert f.combo_archivos.currentData() == "separados" and _vis(f, f.combo_archivos)
    assert f.receta_actual().salida is Salida.DRIVE
    viejo = json.loads(a_json(_receta(geometria=f.receta_actual().geometria)))
    del viejo["receta"]["archivos"], viejo["receta"]["imagenes_serie"]
    f.cargar_receta(desde_json(json.dumps(viejo), tolerar_fechas=True))
    assert not f.chk_imagenes_serie.isChecked() and f.combo_archivos.currentData() == "stack"


def test_avisos_de_tamano_y_de_bandas_en_el_form(ventana):
    f = ventana.form
    _producto(f, Producto.SERIE_TEMPORAL)
    f.chk_imagenes_serie.setChecked(True)
    f.fecha_inicio.setDate(QDate(2023, 1, 1))
    f.fecha_fin.setDate(QDate(2023, 4, 1))
    f.actualizar_estimacion(f.receta_actual())
    assert "Muy grande para descarga directa: usá Google Drive" in f.lbl_estimacion.text()   # bbox de 1 grado
    _salida(f, "drive")
    f.actualizar_estimacion(f.receta_actual())
    assert "Muy grande" not in f.lbl_estimacion.text()
    assert not _vis(f, f.lbl_aviso_bandas)
    f.fecha_inicio.setDate(QDate(2019, 1, 1))
    f.fecha_fin.setDate(QDate(2024, 1, 1))
    f.combo_periodo.setCurrentIndex(f.combo_periodo.findData("mensual"))
    dos(f)
    f.actualizar_estimacion(f.receta_actual())
    assert "Son 120 bandas: el archivo puede ser pesado" == f.lbl_aviso_bandas.text()
    assert _vis(f, f.lbl_aviso_bandas)
    f.actualizar_estimacion(None)
    assert not _vis(f, f.lbl_aviso_bandas)


def test_construir_imagen_serie_una_banda_por_indice_y_periodo(monkeypatch):
    """Con un `ee` falso: el orden y los nombres de las bandas, y que un período vacío no rompe
    (rama `vacia` de ee.Algorithms.If, enmascarada)."""
    from app.gee import ejecutor

    class Img:
        def __init__(self, nombre="?"):
            self.nombre = nombre

        def select(self, i):
            return Img(i)

        def rename(self, n):
            return Img(n)

        def selfMask(self):
            return self

        def toFloat(self):
            Fake.float_ok = True
            return self

        def clip(self, aoi):
            return self

    class Col:
        def filterDate(self, ini, fin):
            return self

        def size(self):
            return self

        def gt(self, n):
            return self

        def median(self):
            return Img()

    class Fake:
        class Image:
            def __new__(cls, x):          # ee.Image(<imagen>) envuelve y devuelve lo mismo
                return x

            @staticmethod
            def constant(v):
                Fake.constante = v
                return Img("vacia")

            @staticmethod
            def cat(lista):
                Fake.bandas = [b.nombre for b in lista]
                return Img()

        class Algorithms:
            @staticmethod
            def If(c, a, b):
                return a

    monkeypatch.setattr(ejecutor, "ee", Fake)
    monkeypatch.setattr(ejecutor, "construir_coleccion", lambda sol: Col())
    sol = ejecutor.SolicitudEjecucion("c", "AOI", "2023-01-01", "2023-03-01", ["NDVI", "EVI"], False,
                                      "median", 10, periodo="mensual", imagenes_serie=True)
    ejecutor.construir_imagen(sol)
    assert Fake.bandas == ["NDVI_2023-01", "NDVI_2023-02", "EVI_2023-01", "EVI_2023-02"] == sol.bandas_salida
    assert Fake.constante == [0, 0] and Fake.float_ok


@pytest.mark.parametrize("archivos", ["separados", "stack"])
def test_descarga_serie_un_pedido_por_periodo(monkeypatch, tmp_path, archivos):
    """Las imágenes de la serie a disco: una descarga por período (no un stack con todos, que revienta
    la memoria de GEE), con las bandas `<INDICE>_<etiqueta>` y todo en la carpeta `<base>/`."""
    from app.gee import ejecutor

    class Img:
        def rename(self, bandas):
            self.bandas = bandas
            return self

        def clip(self, aoi):
            return self

    class Aoi:
        def bounds(self):
            return self

        def getInfo(self):
            return {"coordinates": [[[-58.5, -34.5], [-58.49, -34.5], [-58.49, -34.49], [-58.5, -34.49]]]}

    llamadas, apilado = [], {}

    def bajar(img, aoi, scale, crs, ruta, **kw):
        llamadas.append((img.bandas, ruta, kw))
        if "archivos" not in kw:
            open(ruta, "wb").close()

    def apilar(rutas, salida, nombres, orden):
        apilado.update(rutas=rutas, salida=salida, nombres=nombres, orden=orden)

    monkeypatch.setattr(ejecutor, "_composiciones_serie",
                        lambda sol: [("2023-01", Img()), ("2023-02", Img())])
    monkeypatch.setattr(ejecutor, "construir_imagen", lambda sol: pytest.fail("no arma el stack entero"))
    monkeypatch.setattr(ejecutor, "descargar_imagen", bajar)
    monkeypatch.setattr(ejecutor, "apilar_tifs", apilar)
    sol = ejecutor.SolicitudEjecucion("c", Aoi(), "2023-01-01", "2023-03-01", ["NDVI", "EVI"], False,
                                      "median", 10, periodo="mensual", imagenes_serie=True, archivos=archivos)
    destino = tmp_path / "serie.tif"
    devuelto = ejecutor.ejecutar_a_disco(sol, str(destino))
    assert [b for b, _, _ in llamadas] == [["NDVI_2023-01", "EVI_2023-01"], ["NDVI_2023-02", "EVI_2023-02"]]
    if archivos == "separados":
        assert devuelto == str(tmp_path / "serie")
        assert all(r == str(destino) and kw["archivos"] == "separados" for _, r, kw in llamadas)
    else:
        # stack: los parciales por período se unen en UN .tif, bandas agrupadas por índice
        parciales = [str(tmp_path / "serie" / f"serie_{e}.tif") for e in ("2023-01", "2023-02")]
        assert [r for _, r, _ in llamadas] == parciales == apilado["rutas"]
        assert devuelto == str(destino) == apilado["salida"]
        assert apilado["nombres"] == ["NDVI_2023-01", "NDVI_2023-02", "EVI_2023-01", "EVI_2023-02"]
        assert apilado["orden"] == [(0, 0), (1, 0), (0, 1), (1, 1)]
        assert not (tmp_path / "serie").exists()


def _tif_tiles(ruta, e, valores, ancho=3, alto=2, tile=2):
    """TIFF mínimo en tiles, sin compresión, uint8, una banda; cada tile lleno con un valor."""
    import struct
    n_tiles = len(valores)
    datos = [bytes([v]) * tile * tile for v in valores]
    tags = [(256, 3, 1, ancho), (257, 3, 1, alto), (258, 3, 1, 8), (259, 3, 1, 1), (262, 3, 1, 1),
            (277, 3, 1, 1), (322, 3, 1, tile), (323, 3, 1, tile)]
    ifd = 8
    fin_ifd = ifd + 2 + 12 * (len(tags) + 2) + 4
    offs = [fin_ifd + 8 * n_tiles + i * tile * tile for i in range(n_tiles)]
    cab = (b"II*\x00" if e == "<" else b"MM\x00*") + struct.pack(f"{e}I", ifd)
    cuerpo = struct.pack(f"{e}H", len(tags) + 2)
    for t, tipo, n, v in tags:
        cuerpo += struct.pack(f"{e}HHI", t, tipo, n) + struct.pack(f"{e}H", v) + b"\x00\x00"
    cuerpo += struct.pack(f"{e}HHII", 324, 4, n_tiles, fin_ifd)
    cuerpo += struct.pack(f"{e}HHII", 325, 4, n_tiles, fin_ifd + 4 * n_tiles) + struct.pack(f"{e}I", 0)
    extra = struct.pack(f"{e}{n_tiles}I", *offs) + struct.pack(f"{e}{n_tiles}I", *[tile * tile] * n_tiles)
    with open(ruta, "wb") as f:
        f.write(cab + cuerpo + extra + b"".join(datos))


@pytest.mark.parametrize("e", ["<", ">"])
def test_apilar_tifs_copia_tiles_por_banda(tmp_path, e):
    """GEE baja big-endian: se respeta el orden de bytes y cada banda de salida es un plano de tiles."""
    from app.gee import apilar_tif as at
    a, b = tmp_path / "a.tif", tmp_path / "b.tif"
    _tif_tiles(a, e, [1, 2])
    _tif_tiles(b, e, [3, 4])
    salida = tmp_path / "s.tif"
    at.apilar_tifs([str(a), str(b)], str(salida), ["X_1", "X_2"])
    t = at._leer(str(salida))
    assert t.e == e and t.entero(at.SPP) == 2 and t.entero(at.PLANAR) == 2
    offs, largos = t.enteros(at.TILE_OFF), t.enteros(at.TILE_BYTES)
    assert [t.datos[o] for o in offs] == [1, 2, 3, 4] and set(largos) == {4}
    assert b'role="description">X_2<' in t.tags[at.GDAL_METADATA][2]


def _tif_intercalado(ruta, e, bandas, tile=16, predictor=1):
    """Como los manda GEE con 2+ bandas: float32 intercalado por píxel, deflate, sin tag 284.
    `bandas`: array (banda, alto, ancho); los tiles del borde se rellenan con 0."""
    import struct
    import zlib

    import numpy as np
    spp, alto, ancho = bandas.shape
    ny, nx = -(-alto // tile), -(-ancho // tile)
    lleno = np.zeros((spp, ny * tile, nx * tile), f"{e}f4")
    lleno[:, :alto, :ancho] = bandas
    tiles = [zlib.compress(lleno[:, y * tile:(y + 1) * tile, x * tile:(x + 1) * tile]
                           .transpose(1, 2, 0).tobytes()) for y in range(ny) for x in range(nx)]
    n = len(tiles)
    assert n > 1 and spp == 2
    ifd_fin = 8 + 2 + 12 * 12 + 4
    datos = ifd_fin + 8 * n
    offs = [datos + sum(map(len, tiles[:i])) for i in range(n)]
    cortos = [(256, 1, (ancho, 0)), (257, 1, (alto, 0)), (258, 2, (32, 32)), (259, 1, (32946, 0)),
              (262, 1, (1, 0)), (277, 1, (2, 0)), (317, 1, (predictor, 0)), (322, 1, (tile, 0)),
              (323, 1, (tile, 0))]
    ent = [struct.pack(f"{e}HHIHH", tag, 3, c, *v) for tag, c, v in cortos]
    ent += [struct.pack(f"{e}HHII", 324, 4, n, ifd_fin), struct.pack(f"{e}HHII", 325, 4, n, ifd_fin + 4 * n),
            struct.pack(f"{e}HHIHH", 339, 3, 2, 3, 3)]
    with open(ruta, "wb") as f:
        f.write((b"II*\x00" if e == "<" else b"MM\x00*") + struct.pack(f"{e}IH", 8, len(ent)) + b"".join(ent)
                + struct.pack(f"{e}I", 0) + struct.pack(f"{e}{n}I", *offs)
                + struct.pack(f"{e}{n}I", *map(len, tiles)) + b"".join(tiles))


@pytest.mark.parametrize("e", ["<", ">"])
def test_apilar_tifs_separa_bandas_intercaladas_en_varios_tiles(tmp_path, e):
    """NDVI + EVI: GEE intercala las bandas por píxel. Antes no se unían y quedaban los sueltos."""
    import zlib

    import numpy as np

    from app.gee import apilar_tif as at
    alto, ancho, tile = 20, 37, 16                       # 2 x 3 tiles
    datos = np.random.default_rng(1).random((2, 2, alto, ancho)).astype("f4")
    datos[0, 1, :3, :3] = -np.inf                        # sin dato, como lo marca GEE
    rutas = []
    for p in range(2):
        rutas.append(str(tmp_path / f"{p}.tif"))
        _tif_intercalado(rutas[-1], e, datos[p])
    orden = [(0, 0), (1, 0), (0, 1), (1, 1)]
    salida = str(tmp_path / "s.tif")
    at.apilar_tifs(rutas, salida, ["NDVI_1", "NDVI_2", "EVI_1", "EVI_2"], orden)
    t = at._leer(salida)
    assert t.entero(at.SPP) == 4 and t.entero(at.PLANAR) == 2 and t.entero(at.COMPRESION) == 32946
    tiles = [np.frombuffer(zlib.decompress(t.datos[o:o + n]), f"{e}f4").reshape(tile, tile)
             for o, n in zip(t.enteros(at.TILE_OFF), t.enteros(at.TILE_BYTES))]
    assert len(tiles) == 4 * 6
    for j, (p, k) in enumerate(orden):
        banda = np.block([[tiles[j * 6 + y * 3 + x] for x in range(3)] for y in range(2)])
        assert np.array_equal(banda[:alto, :ancho], datos[p, k])


def test_apilar_tifs_intercalado_con_predictor_no_se_une(tmp_path):
    import numpy as np

    from app.gee import apilar_tif as at
    a = str(tmp_path / "a.tif")
    _tif_intercalado(a, ">", np.zeros((2, 20, 20), "f4"), predictor=3)
    with pytest.raises(at.ApilarNoPosible, match="predictor 3"):
        at.apilar_tifs([a], str(tmp_path / "s.tif"), ["X", "Y"])


def test_si_no_se_puede_unir_queda_el_motivo_y_se_avisa(monkeypatch, tmp_path, ventana):
    from app.gee import ejecutor
    from app.ui import ventana_principal as vp

    class Img:
        def rename(self, _): return self
        def clip(self, _): return self

    def no_se_puede(*a):
        raise ejecutor.ApilarNoPosible("grilla distinta")
    monkeypatch.setattr(ejecutor, "_composiciones_serie", lambda sol: [("2023", Img())])
    monkeypatch.setattr(ejecutor, "descargar_imagen", lambda i, a, s, c, ruta: open(ruta, "wb").close())
    monkeypatch.setattr(ejecutor, "apilar_tifs", no_se_puede)
    sol = ejecutor.SolicitudEjecucion("c", "AOI", "2023-01-01", "2024-01-01", ["NDVI", "EVI"], False,
                                      "median", 10, periodo="anual", imagenes_serie=True)
    carpeta = ejecutor._descargar_serie_por_periodo(sol, str(tmp_path / "s.tif"))
    assert (tmp_path / "s" / "s_2023.tif").exists()
    assert "grilla distinta" in (tmp_path / "s" / ejecutor.ARCHIVO_MOTIVO).read_text(encoding="utf-8")

    avisos = []
    monkeypatch.setattr(vp.QMessageBox, "warning", lambda *a: avisos.append(("aviso", a[2])))
    monkeypatch.setattr(vp.QMessageBox, "information", lambda *a: avisos.append(("listo", a[2])))
    for archivos in ("stack", "separados"):
        ventana._receta_en_curso = _receta(**SERIE_ANUAL, imagenes_serie=True, archivos=archivos)
        ventana._on_ok(carpeta)
    assert [t for t, _ in avisos] == ["aviso", "listo"] and ejecutor.ARCHIVO_MOTIVO in avisos[0][1]


def test_apilar_tifs_grilla_distinta_no_se_une(tmp_path):
    from app.gee import apilar_tif as at
    a, b = tmp_path / "a.tif", tmp_path / "b.tif"
    _tif_tiles(a, ">", [1, 2])
    _tif_tiles(b, ">", [3, 4], ancho=4)
    with pytest.raises(at.ApilarNoPosible):
        at.apilar_tifs([str(a), str(b)], str(tmp_path / "s.tif"), ["X_1", "X_2"])


def test_error_de_memoria_se_explica():
    from app.gee.errores import ComputoDemasiadoGrande, clasificar_error
    e = clasificar_error(Exception("User memory limit exceeded."))
    assert isinstance(e, ComputoDemasiadoGrande) and "Google Drive" in str(e)


def test_scripts_serie_castean_a_float():
    r = _receta(**SERIE_MENSUAL, imagenes_serie=True, salida=Salida.DRIVE)
    assert ".toFloat()" in dialecto_js.compilar(r) and ".toFloat()" in dialecto_python.compilar(r)


def test_configs_por_banda_nombre_largo_no_repite_descripcion():
    cfg = ConfigExport("x" * 120, "serie", DestinoExport.DRIVE, region="R", carpeta_drive="C")
    descs = [c.descripcion for _, c in configs_por_banda(cfg, ["NBR_2014", "NBR_2015"])]
    assert len(set(descs)) == 2 and all(len(d) <= 100 for d in descs)
    assert descs[0].endswith("_NBR_2014")
