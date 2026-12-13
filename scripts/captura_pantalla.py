"""Capturas para README / difusión -> docs/screenshot.png y docs/screenshot-serie.png.

Abre la ventana REAL (no offscreen: el mapa necesita render) a 1440x900 con un estado
de demo: NDVI · Sentinel-2 SR · rectángulo dibujado sobre campos agrícolas al este de
Pergamino (Buenos Aires). Requiere credenciales de Earth Engine y un Cloud project
configurado en la máquina; sin ellos captura sin preview (modo imagen) o aborta (serie).

Modos:
  imagen (default)  diciembre 2023 a mediados de enero 2024 (maíz temprano ya verde,
                    soja recién sembrada todavía baja: contraste entre lotes). Espera a
                    que el preview y la leyenda terminen de pintar.
  serie             producto "Serie temporal" mensual, julio 2023 a junio 2024; lanza la
                    serie, espera a que termine y captura la ventana con el gráfico encima.

Uso:  python scripts/captura_pantalla.py [--modo imagen|serie] [--salida RUTA] [--sin-preview]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

# Consolas Windows con codepage no-UTF8 (cp1252) rompen al imprimir "✓" o "—".
if sys.stdout.encoding is None or "utf" not in sys.stdout.encoding.lower():
    sys.stdout.reconfigure(encoding="utf-8")

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from PySide6.QtCore import QDate, QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.dominio.receta import Producto  # noqa: E402
from app.gee import config  # noqa: E402
from app.ui import tema  # noqa: E402
from app.ui.ventana_principal import VentanaPrincipal  # noqa: E402

# Campos agrícolas al este de Pergamino: ~9 x 14 km, vertical para llenar la columna
# del mapa (más alta que ancha); entra en descarga directa.
BBOX_DEMO = {"oeste": -60.46, "sur": -34.00, "este": -60.36, "norte": -33.87}
FECHAS = {
    "imagen": (QDate(2023, 12, 1), QDate(2024, 1, 15)),
    "serie": (QDate(2023, 7, 1), QDate(2024, 6, 30)),
}
ANCHO, ALTO = 1440, 900


def _esperar(app: QApplication, condicion, timeout_s: float) -> bool:
    fin = time.monotonic() + timeout_s
    while time.monotonic() < fin:
        app.processEvents()
        if condicion():
            return True
        time.sleep(0.05)
    return False


def _pausa(app: QApplication, segundos: float) -> None:
    _esperar(app, lambda: False, segundos)


def _js(ventana: VentanaPrincipal, app: QApplication, codigo: str, timeout_s: float = 5):
    resultado: list = []
    ventana._mapa._view.page().runJavaScript(codigo, 0, lambda r: resultado.append(r))
    _esperar(app, lambda: bool(resultado), timeout_s)
    return resultado[0] if resultado else None


def _hay_credenciales_ee() -> bool:
    cred = Path.home() / ".config" / "earthengine" / "credentials"
    return cred.exists() and config.hay_project_configurado()


def _armar_receta_demo(ventana: VentanaPrincipal, app: QApplication, modo: str) -> bool:
    form = ventana.form
    # Dos índices tildados en la lista (NDVI principal + NDWI): se ven como chips y en "Ver en el mapa".
    for sn in list(form.indices_seleccionados()):
        form._cambiar_seleccion(sn, False)
    for sn in ("NDVI", "NDWI"):
        form._cambiar_seleccion(sn, True)
    s = form.combo_sensor
    s.setCurrentIndex(next((i for i in range(s.count())
                            if s.itemData(i).collection_id == "COPERNICUS/S2_SR_HARMONIZED"), 0))
    desde, hasta = FECHAS[modo]
    # Primero Desde (su máximo es Hasta - 1 día, que hoy queda lejos) y después Hasta:
    # al revés, el mínimo de Hasta (Desde + 1 día) clampearía la fecha pedida.
    form.fecha_inicio.setDate(desde)
    form.fecha_fin.setDate(hasta)
    form.chk_mascara.setChecked(True)
    # Paleta elegible por el usuario; rojo-amarillo-verde marca mejor el contraste entre lotes.
    ventana.combo_paleta.setCurrentIndex(ventana.combo_paleta.findData("RdYlGn"))
    if modo == "serie":
        form.combo_producto.setCurrentIndex(form.combo_producto.findData(Producto.SERIE_TEMPORAL))
        form.combo_periodo.setCurrentIndex(form.combo_periodo.findData("mensual"))
        form.spin_escala.setValue(30)    # la media por período no necesita 10 m: más rápido

    # AOI "dibujada" en el mapa por el mismo camino que un dibujo del usuario
    # (capaAOI + emitirAOI -> bridge -> SelectorAOI en modo "Dibujado en el mapa").
    b = BBOX_DEMO
    _js(ventana, app, f"""
        (function() {{
          const r = L.rectangle([[{b['sur']}, {b['oeste']}], [{b['norte']}, {b['este']}]]);
          r.addTo(map); capaAOI = r; emitirAOI(r);
          map.options.zoomSnap = 0.25;   // encuadre ajustado (solo la captura)
          // abajo deja lugar a la leyenda del preview para que no tape lotes
          map.fitBounds(r.getBounds(), {{paddingTopLeft: [16, 16], paddingBottomRight: [16, 110]}});
          return true;
        }})()""")
    return _esperar(app, lambda: form.receta_actual() is not None, 10)


def _preview(ventana: VentanaPrincipal, app: QApplication) -> None:
    ventana._debounce_preview.stop()     # un solo lanzamiento, controlado desde acá
    ventana._lanzar_preview(interactivo=False)
    ok = _esperar(app, lambda: ventana._preview_resuelto and not ventana._preview_en_curso
                  and not ventana._debounce_preview.isActive(), 90)
    print(f"[captura] preview: {'listo' if ok else 'timeout'} — {ventana.lbl_preview.text()}")
    # Los tiles de GEE se calculan bajo demanda: esperar a que la capa del preview
    # termine de cargar TODOS los tiles visibles (GridLayer.isLoading()).
    _pausa(app, 2)
    cargo = _esperar(app, lambda: _js(ventana, app,
                     "!!(capaPreview && !capaPreview.isLoading())", 2) is True, 120)
    print(f"[captura] tiles del preview: {'completos' if cargo else 'timeout'}")
    _pausa(app, 2)


def _serie(ventana: VentanaPrincipal, app: QApplication, timeout_s: float) -> bool:
    receta = ventana.form.receta_actual()
    inicio = time.monotonic()
    ventana._lanzar_serie(receta)
    dlg = ventana._dialogo_serie
    if dlg is None:
        return False
    ok = _esperar(app, lambda: not dlg.en_curso(), timeout_s)
    print(f"[captura] serie: {'lista' if ok else 'timeout'} en {time.monotonic() - inicio:.0f} s "
          f"— {dlg.lbl_estado.text()}")
    if not ok:
        dlg.close()
        return False
    # Diálogo sobre el formulario y el visor: el mapa con el preview queda a la vista.
    dlg.resize(780, 500)
    geo = ventana.geometry()
    dlg.move(geo.topLeft() + QPoint(40, 190))
    dlg.raise_()
    dlg.activateWindow()
    _pausa(app, 1.5)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--modo", choices=("imagen", "serie"), default="imagen")
    ap.add_argument("--salida")
    ap.add_argument("--sin-preview", action="store_true")
    ap.add_argument("--timeout-serie", type=float, default=120)
    args = ap.parse_args()
    nombre = "screenshot.png" if args.modo == "imagen" else "screenshot-serie.png"
    salida = Path(args.salida or RAIZ / "docs" / nombre)

    app = QApplication(sys.argv)
    tema.aplicar_tema(app)
    ventana = VentanaPrincipal()
    ventana.resize(ANCHO, ALTO)
    ventana.show()
    ventana.raise_()
    ventana.activateWindow()

    # 1) Mapa listo (Leaflet inicializado + canal Qt establecido).
    if not _esperar(app, lambda: _js(ventana, app, "!!(map && bridge)", 1) is True, 30):
        print("[captura] el mapa no terminó de cargar en 30 s", file=sys.stderr)
        return 1
    # 2) Receta de demo + AOI dibujada.
    if not _armar_receta_demo(ventana, app, args.modo):
        print("[captura] la AOI dibujada no llegó al formulario", file=sys.stderr)
        return 1

    # 3) Preview real (y serie) si hay credenciales.
    hay_ee = _hay_credenciales_ee()
    if args.modo == "serie":
        if not hay_ee:
            print("[captura] la serie necesita credenciales de Earth Engine", file=sys.stderr)
            return 1
        _preview(ventana, app)           # el mapa queda pintado detrás del diálogo
        if not _serie(ventana, app, args.timeout_serie):
            return 2
    elif not args.sin_preview and hay_ee:
        _preview(ventana, app)
    else:
        print("[captura] sin preview (sin credenciales o --sin-preview)")
        ventana._debounce_preview.stop()
        _pausa(app, 4)

    ventana.visor.texto.verticalScrollBar().setValue(0)
    _pausa(app, 0.5)
    if args.modo == "serie":
        # La serie vive en un diálogo aparte: se captura la región de pantalla de la ventana.
        geo = ventana.geometry()        # área cliente (sin la barra de título del sistema)
        imagen = ventana.screen().grabWindow(0, geo.x(), geo.y(), geo.width(), geo.height())
    else:
        imagen = ventana.screen().grabWindow(ventana.winId())
    salida.parent.mkdir(parents=True, exist_ok=True)
    imagen.save(str(salida))
    print(f"[captura] guardada: {salida} ({imagen.width()}x{imagen.height()})")
    ventana.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
