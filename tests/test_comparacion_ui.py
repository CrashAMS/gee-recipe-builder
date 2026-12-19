"""Comparación antes/después en la UI: formulario (fechas, validación, receta), guardar/abrir,
"Ver en el mapa" y paleta divergente. Headless, sin GEE."""
import sys

import pytest
from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import QFileDialog

from app.dominio.receta import Producto
from app.dominio.receta_json import a_json, desde_json
from app.mapa import preview
from app.ui import workers
from app.ui.ventana_principal import VentanaPrincipal
from tests.helpers_indices import solo
from tests.test_formulario_tabla import _bbox

BBOX = {"tipo": "bbox", "oeste": -59.0, "sur": -35.0, "este": -58.0, "norte": -34.0}


@pytest.fixture
def ventana(qtbot, mapa_stub, monkeypatch, tmp_path):
    from app.gee import config
    monkeypatch.setattr(config, "hay_project_configurado", lambda: True)
    for var in ("APPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(var, str(tmp_path / "cfg"))
    v = VentanaPrincipal()
    qtbot.addWidget(v)
    solo(v.form, "NBR")
    _bbox(v.form)
    v._debounce_conteo.timeout.disconnect()
    return v


def _comparar(v):
    f = v.form
    f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.COMPARACION))


def _fechas(f, a, b, c, d):
    for w, x in ((f.fecha_inicio, a), (f.fecha_fin, b), (f.fecha_inicio_2, c), (f.fecha_fin_2, d)):
        w.setDate(QDate.fromString(x, "yyyy-MM-dd"))


def _visible(f, w):
    return not f._form_resto.isRowVisible(w) is False


def test_producto_en_la_lista_con_tooltip(ventana):
    c = ventana.form.combo_producto
    i = c.findData(Producto.COMPARACION)
    assert c.itemText(i) == "Comparación (antes / después)"
    assert "antes y después de un incendio" in c.itemData(i, Qt.ItemDataRole.ToolTipRole)


def test_activar_y_desactivar_muestra_el_par_despues_y_rotula(ventana):
    f = ventana.form
    assert not f._form_resto.isRowVisible(f.fecha_inicio_2)
    assert f.lbl_desde.text() == "Desde"
    _comparar(ventana)
    assert f._form_resto.isRowVisible(f.fecha_inicio_2) and f._form_resto.isRowVisible(f.fecha_fin_2)
    assert (f.lbl_desde.text(), f.lbl_hasta.text()) == ("Antes: desde", "Antes: hasta")
    assert f.combo_salida.isEnabled()                      # descarga, Drive y preview aplican
    f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.IMAGEN))
    assert not f._form_resto.isRowVisible(f.fecha_inicio_2) and f.lbl_desde.text() == "Desde"


def test_defaults_sin_editar_despues_es_el_periodo_actual_y_antes_un_anio_antes(ventana):
    f = ventana.form
    ini, fin = f.fecha_inicio.date(), f.fecha_fin.date()          # los de arranque, sin tocar
    _comparar(ventana)
    assert (f.fecha_inicio_2.date(), f.fecha_fin_2.date()) == (ini, fin)
    assert (f.fecha_inicio.date(), f.fecha_fin.date()) == (ini.addYears(-1), fin.addYears(-1))
    assert f.motivo_bloqueo() is None
    r = f.receta_actual()
    assert r.producto is Producto.COMPARACION


def test_fechas_editadas_se_conservan_y_despues_arranca_donde_termina_antes(ventana):
    f = ventana.form
    _fechas(f, "2023-03-01", "2023-06-01", "2023-03-01", "2023-06-01")
    _comparar(ventana)
    assert (f.fecha_inicio.date().toString("yyyy-MM-dd"),
            f.fecha_fin.date().toString("yyyy-MM-dd")) == ("2023-03-01", "2023-06-01")
    assert f.fecha_inicio_2.date().toString("yyyy-MM-dd") == "2023-06-01"
    assert f.fecha_fin_2.date().toString("yyyy-MM-dd") == "2023-09-01"
    assert f.motivo_bloqueo() is None


def test_defaults_con_periodo_largo_no_se_superponen(ventana):
    f = ventana.form
    _fechas(f, "2020-01-01", "2021-07-01", "2020-01-01", "2021-07-01")
    _comparar(ventana)
    assert f.fecha_fin.date() <= f.fecha_inicio_2.date() and f.motivo_bloqueo() is None


def test_validacion_visible_y_boton_bloqueado(ventana):
    f = ventana.form
    _comparar(ventana)
    _fechas(f, "2022-01-01", "2022-06-01", "2022-05-01", "2022-09-01")
    assert "se superponen" in f.lbl_fechas.text() and f._form_resto.isRowVisible(f.lbl_fechas)
    assert not ventana.btn_ejecutar.isEnabled() and "se superponen" in ventana.btn_ejecutar.toolTip()
    assert f.receta_actual() is None and "se superponen" in f.ultimo_error()
    _fechas(f, "2022-01-01", "2022-06-01", "2022-09-01", "2022-08-01")
    assert f.lbl_fechas.text().startswith("Después")
    _fechas(f, "2022-06-01", "2022-01-01", "2022-09-01", "2022-10-01")
    assert f.lbl_fechas.text().startswith("Antes")
    _fechas(f, "2022-01-01", "2022-06-01", "2022-06-01", "2022-10-01")   # contiguos: válido
    assert f.motivo_bloqueo() is None and ventana.btn_ejecutar.isEnabled()
    assert not f._form_resto.isRowVisible(f.lbl_fechas)


def test_texto_del_boton(ventana):
    _comparar(ventana)
    assert "comparación a disco" in ventana.btn_ejecutar.text()
    f = ventana.form
    f.combo_salida.setCurrentIndex(f.combo_salida.findData("drive"))
    assert "comparación a Drive" in ventana.btn_ejecutar.text()


def test_estimador_cuenta_tres_bandas_por_indice(ventana):
    f = ventana.form
    f.actualizar_estimacion(f.receta_actual())
    uno = f.lbl_estimacion.text()
    _comparar(ventana)
    f.actualizar_estimacion(f.receta_actual())
    assert "3 bandas" in f.lbl_estimacion.text() and "3 bandas" not in uno


def test_elevacion_deshabilita_comparacion(ventana):
    f = ventana.form
    f.btn_fuente_elev.setChecked(True)
    i = f.combo_producto.findData(Producto.COMPARACION)
    assert not f.combo_producto.model().item(i).isEnabled()
    assert f.combo_producto.itemData(i, Qt.ItemDataRole.ToolTipRole) == "No aplica a elevación"
    f.combo_producto.setCurrentIndex(i)           # por código: vuelve a Imagen
    assert f.producto_actual() is Producto.IMAGEN
    f.btn_fuente_espectral.setChecked(True)
    assert f.combo_producto.model().item(i).isEnabled()


def test_guardar_y_abrir_restaura_periodos_y_producto(ventana, monkeypatch, tmp_path):
    f = ventana.form
    _comparar(ventana)
    _fechas(f, "2021-01-01", "2021-03-01", "2022-01-01", "2022-03-01")
    destino = tmp_path / "comp.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(destino), ""))
    ventana._guardar_receta()
    original = f.receta_actual()
    _fechas(f, "2010-01-01", "2010-02-01", "2011-01-01", "2011-02-01")
    f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.IMAGEN))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(destino), ""))
    ventana._abrir_receta()
    r = f.receta_actual()
    assert r.producto is Producto.COMPARACION
    assert (r.fecha_inicio, r.fecha_fin, r.fecha_inicio_2, r.fecha_fin_2) == (
        "2021-01-01", "2021-03-01", "2022-01-01", "2022-03-01")
    assert a_json(r, BBOX) == a_json(original, BBOX)
    assert f._form_resto.isRowVisible(f.fecha_inicio_2)


def test_combo_banda_lista_bandas_con_rotulos_y_default_la_diferencia(ventana):
    _comparar(ventana)
    c = ventana.combo_banda
    assert [c.itemText(i) for i in range(c.count())] == [
        "NBR antes", "NBR después", "dNBR (antes − después)"]
    assert [c.itemData(i) for i in range(c.count())] == ["NBR_antes", "NBR_despues", "dNBR"]
    assert c.currentData() == "dNBR" and ventana.combo_paleta.currentData() == "diferencia (quemado)"
    c.setCurrentIndex(0)
    assert ventana.combo_paleta.currentData() == "quemado"   # antes/después: paleta del índice
    ventana.form._cambiar_seleccion("NBR", False)
    ventana.form._limpiar_filtro_indices()
    solo(ventana.form, "NDVI")
    assert ventana.combo_banda.itemText(2) == "dNDVI (después − antes)"
    assert ventana.combo_banda.currentData() == "dNDVI"
    assert ventana.combo_paleta.currentData() == "diferencia"


def test_paleta_divergente_y_simetria():
    assert preview.paleta_diferencia("burn") == "diferencia (quemado)"
    assert preview.paleta_diferencia("vegetation") == "diferencia"
    p = preview.PALETAS["diferencia (quemado)"]
    assert p[1] == "F7F7F7" and p[-1] == "8C2D04"          # positivo = quemado, marrón rojizo
    assert preview.PALETAS["diferencia"][-1] == "1A9850"   # positivo = aumento, verde
    assert preview.simetrizar_vis({"min": -0.2, "max": 0.7, "palette": ["a"]}) == {
        "min": -0.7, "max": 0.7, "palette": ["a"]}
    assert preview.es_banda_diferencia("dNBR") and not preview.es_banda_diferencia("NBR_antes")
    assert preview.indice_de_banda_comparacion("dNBR") == "NBR"


def test_worker_preview_acepta_bandas_de_comparacion(ventana, monkeypatch):
    from app.gee import ejecutor
    _comparar(ventana)
    receta = ventana.form.receta_actual()
    visto = {}

    class _Img:
        def select(self, b):
            visto["banda"] = b
            return self

    monkeypatch.setattr(workers.auth, "asegurar_sesion", lambda pid=None: "p")
    monkeypatch.setattr(workers, "solicitud_desde_receta", lambda r: object())
    monkeypatch.setattr(ejecutor, "construir_imagen", lambda sol: _Img())
    monkeypatch.setattr(preview, "imagen_png_para",
                        lambda img, aoi, vis, auto_stretch=True, simetrico=False, escala=None:
                        visto.update(vis=vis, sim=simetrico, stretch=auto_stretch)
                        or preview.PreviewResultado(b"", (0, 0, 0, 0), vis, auto_stretch))
    errores, ok = [], []
    w = workers.WorkerPreview(receta, banda="dNBR", paleta=preview.PALETAS["diferencia (quemado)"])
    w.senales.error.connect(lambda *a: errores.append(a))
    w.senales.terminado.connect(ok.append)
    w.run()
    assert not errores and ok and visto["banda"] == "dNBR"
    assert visto["stretch"] is False and visto["sim"] is False     # dX: rango fijo, sin percentiles
    assert (visto["vis"]["min"], visto["vis"]["max"]) == (-0.5, 0.9)
    assert ok[0].nota.startswith("Rango fijo")
    w = workers.WorkerPreview(receta, banda="NBR")        # sin sufijo: no es banda de comparación
    w.senales.error.connect(lambda *a: errores.append(a))
    w.run()
    assert errores and "no está en la receta" in errores[0][1]


def test_nombre_de_archivo_incluye_ambos_periodos(ventana):
    from app.ui.ventana_principal import _nombre_base
    f = ventana.form
    _comparar(ventana)
    _fechas(f, "2021-01-01", "2021-03-01", "2022-01-01", "2022-03-01")
    assert _nombre_base(f.receta_actual()) == (
        "NBR_antes_2021-01-01_2021-03-01_despues_2022-01-01_2022-03-01")


def test_smoke_flujo_sin_excepciones(ventana, monkeypatch, tmp_path):
    errores = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: errores.append(a))
    f = ventana.form
    for _ in range(2):
        _comparar(ventana)
        for i in range(ventana.combo_banda.count()):
            ventana.combo_banda.setCurrentIndex(i)
        for i in range(f.combo_salida.count()):
            f.combo_salida.setCurrentIndex(i)
        _fechas(f, "2022-01-01", "2022-06-01", "2022-05-01", "2022-09-01")
        _fechas(f, "2022-01-01", "2022-06-01", "2022-06-01", "2022-09-01")
        ruta = tmp_path / "c.json"
        ruta.write_text(a_json(f.receta_actual(), BBOX), encoding="utf-8")
        ventana._cargar_desde_archivo(str(ruta))
        solo(f, "NBR")
        f.btn_fuente_elev.setChecked(True)
        f.btn_fuente_espectral.setChecked(True)
        for i in range(f.combo_producto.count()):
            f.combo_producto.setCurrentIndex(i)
        f.combo_producto.setCurrentIndex(f.combo_producto.findData(Producto.IMAGEN))
    assert errores == []
