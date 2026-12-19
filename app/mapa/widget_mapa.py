"""Widget del mapa embebido. Import de QtWebEngine/QtWebChannel aislado acá (Addons ~169MB)."""
import base64
import json
from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from app.mapa.bridge import MapBridge
from app.mapa.servidor import ServidorMapa

_ASSETS = Path(__file__).parent / "assets"


class QtWebEngineNoDisponible(ImportError):
    """Falta QtWebEngine/QtWebChannel: el mensaje dice qué instalar."""


_MSG_FALTA_WEBENGINE = (
    "El mapa interactivo necesita QtWebEngine, que no está instalado. "
    "Desde PySide6 6.12 ya no viene en PySide6-Addons. Instalá una versión compatible con:\n"
    '    pip install "PySide6-Essentials>=6.7,<6.12" "PySide6-Addons>=6.7,<6.12"'
)


def js_cargar_preview(png: bytes, bounds: tuple[float, float, float, float],
                      vis_leyenda: dict | None = None) -> str:
    """JS que dibuja la imagen del preview como `L.imageOverlay` sobre `bounds` = (oeste, sur, este,
    norte). La imagen viaja como data URL: zoom y paneo quedan locales, sin pedidos a Earth Engine."""
    oeste, sur, este, norte = (float(v) for v in bounds)
    url = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    return (f"cargarPreview({json.dumps(url)}, [[{sur!r}, {oeste!r}], [{norte!r}, {este!r}]], "
            f"{json.dumps(vis_leyenda)});")


class WidgetMapa(QWidget):
    aoi_dibujada = Signal(dict)   # re-expone MapBridge.aoi_recibida hacia el resto de la UI
    aoi_borrada = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        # Import lazy: solo al construir el widget se toca PySide6-Addons
        try:
            from PySide6.QtWebChannel import QWebChannel
            from PySide6.QtWebEngineWidgets import QWebEngineView
        except ImportError as e:
            raise QtWebEngineNoDisponible(f"{_MSG_FALTA_WEBENGINE}\n(Detalle: {e})") from None

        self._servidor = ServidorMapa(_ASSETS)
        self._servidor.iniciar()

        self._bridge = MapBridge()
        self._bridge.aoi_recibida.connect(self.aoi_dibujada)
        self._bridge.aoi_eliminada.connect(self.aoi_borrada)

        self._view = QWebEngineView(self)
        self._canal = QWebChannel()
        self._canal.registerObject("bridge", self._bridge)
        self._view.page().setWebChannel(self._canal)          # ANTES de load() (HALLAZGO-1.4)
        self._view.load(QUrl(f"http://127.0.0.1:{self._servidor.puerto}/index.html"))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)

    # ── API para el resto de la UI ──
    @property
    def geometria_actual(self):
        """GeoJSON dict de la AOI viva (o None). Lo lee 'Aceptar AOI'."""
        return self._bridge.ultima_geometria

    def cargar_preview(self, png: bytes, bounds: tuple[float, float, float, float],
                       vis_leyenda: dict | None = None) -> None:
        """Pinta la imagen del preview sobre `bounds` (oeste, sur, este, norte); `vis_leyenda`
        (min/max/palette ya normalizados + `titulo`, `nota` y `nota_aviso` opcionales) dibuja la
        leyenda. Sin él, se quita la leyenda."""
        self._view.page().runJavaScript(js_cargar_preview(png, bounds, vis_leyenda))

    def mostrar_bbox(self, oeste: float, sur: float, este: float, norte: float) -> None:
        """Dibuja el rectángulo de coordenadas ingresadas a mano y centra el mapa en él."""
        self._view.page().runJavaScript(
            f"mostrarBBox({float(oeste)!r}, {float(sur)!r}, {float(este)!r}, {float(norte)!r});")

    def limpiar_bbox(self) -> None:
        self._view.page().runJavaScript("limpiarBBox();")

    def limpiar_preview(self) -> None:
        self._view.page().runJavaScript("limpiarPreview();")

    def set_opacidad(self, porcentaje: int) -> None:
        """Opacidad de la capa del preview, 0–100 (no relanza el preview)."""
        valor = max(0, min(100, int(porcentaje)))
        self._view.page().runJavaScript(f"setOpacidadPreview({valor});")

    def closeEvent(self, event):
        self._servidor.detener()
        super().closeEvent(event)
