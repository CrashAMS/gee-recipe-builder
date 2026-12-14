"""Selector de AOI: shapefile/zip, GeoJSON, bbox o dibujado en el mapa (F3b). Produce un
descriptor para FuenteAOI (F1)."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QComboBox, QStackedWidget,
    QLineEdit, QPushButton, QDoubleSpinBox, QFileDialog, QLabel, QSizePolicy,
)
from PySide6.QtCore import Qt, Signal

_LIM_SPIN = 9999.0   # los spins no recortan: el valor fuera de rango se avisa, no se corrige en silencio


def _num(x: float, dec: int = 1) -> str:
    """Número con coma decimal y punto de miles (formato de la UI en español)."""
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def resumen_bbox(oeste: float, sur: float, este: float, norte: float) -> str:
    """"Centro: 38,1° S · 62,0° O — ≈ 150 km²" (área aproximada de un rectángulo lon/lat)."""
    import math
    lat, lon = (sur + norte) / 2, (oeste + este) / 2
    km_lat = 111.32 * abs(norte - sur)
    km_lon = 111.32 * math.cos(math.radians(lat)) * abs(este - oeste)
    area = km_lat * km_lon
    area_txt = _num(area, 1 if area < 10 else 0)
    return (f"Centro: {_num(abs(lat))}° {'S' if lat < 0 else 'N'} · "
            f"{_num(abs(lon))}° {'O' if lon < 0 else 'E'} — ≈ {area_txt} km²")


def error_bbox(oeste: float, sur: float, este: float, norte: float) -> str | None:
    if not (-90 <= sur <= 90 and -90 <= norte <= 90):
        return "Latitud fuera de rango: Sur y Norte tienen que estar entre -90 y 90."
    if not (-180 <= oeste <= 180 and -180 <= este <= 180):
        return "Longitud fuera de rango: Oeste y Este tienen que estar entre -180 y 180."
    return None


class SelectorAOI(QWidget):
    """Arma un descriptor {'tipo': ..., ...}. NO resuelve a ee.Geometry (eso es del ejecutor)."""
    cambiado = Signal()
    bbox_dibujable = Signal(object)   # (oeste, sur, este, norte) válido con modo coordenadas, o None

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._geom_dibujada: dict | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.tipo = QComboBox()
        self.tipo.addItems([
            "Shapefile (.shp/.zip)", "GeoJSON (.geojson)", "Bounding box",
            "Dibujado en el mapa",
        ])
        layout.addWidget(self.tipo)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)
        self.stack.addWidget(self._pagina_archivo("Shapefile o .zip", "Shapefiles (*.shp *.zip)"))
        self.stack.addWidget(self._pagina_archivo("Archivo GeoJSON", "GeoJSON (*.geojson *.json)"))
        self.stack.addWidget(self._pagina_bbox())
        self.stack.addWidget(self._pagina_dibujado())
        self.tipo.currentIndexChanged.connect(self.stack.setCurrentIndex)
        self.tipo.currentIndexChanged.connect(self._ajustar_alto_stack)
        self.tipo.currentIndexChanged.connect(self._actualizar_bbox)
        self.tipo.currentIndexChanged.connect(self.cambiado)
        self._ajustar_alto_stack()

    def _ajustar_alto_stack(self, *_args) -> None:
        """QStackedWidget reserva el alto de su página MÁS alta (bbox, 4 filas): con una
        página corta quedaba un hueco vacío. Las páginas ocultas pasan a Ignored para que
        el stack mida solo la visible."""
        actual = self.stack.currentIndex()
        for i in range(self.stack.count()):
            pol = QSizePolicy.Policy.Preferred if i == actual else QSizePolicy.Policy.Ignored
            self.stack.widget(i).setSizePolicy(pol, pol)
        self.stack.adjustSize()
        self.adjustSize()

    def _pagina_archivo(self, titulo: str, filtro: str) -> QWidget:
        w = QWidget()
        fila = QHBoxLayout(w)
        fila.setContentsMargins(0, 0, 0, 0)
        edit = QLineEdit()
        edit.setPlaceholderText(titulo)
        edit.setReadOnly(True)
        edit.textChanged.connect(self.cambiado)
        boton = QPushButton("Elegir…")

        def elegir():
            ruta, _ = QFileDialog.getOpenFileName(self, titulo, "", filtro)
            if ruta:
                edit.setText(ruta)

        boton.clicked.connect(elegir)
        fila.addWidget(edit)
        fila.addWidget(boton)
        w._edit = edit  # type: ignore[attr-defined]
        return w

    def _pagina_bbox(self) -> QWidget:
        w = QWidget()
        form = QFormLayout(w)
        form.setContentsMargins(0, 0, 0, 0)
        self._bbox: dict[str, QDoubleSpinBox] = {}
        for clave, etiqueta, rango in [
            ("oeste", "Oeste (lon min)", "ej. -62.10"),
            ("sur", "Sur (lat min)", "ej. -38.20"),
            ("este", "Este (lon max)", "ej. -61.90"),
            ("norte", "Norte (lat max)", "ej. -38.00"),
        ]:
            spin = QDoubleSpinBox()
            spin.setDecimals(6)
            spin.setRange(-_LIM_SPIN, _LIM_SPIN)
            spin.setToolTip(f"Grados decimales ({rango}). Al oeste del meridiano 0 y al sur del ecuador van con signo negativo.")
            spin.valueChanged.connect(self._actualizar_bbox)   # antes que `cambiado`: el resumen ya está al día
            spin.valueChanged.connect(self.cambiado)
            form.addRow(etiqueta, spin)
            self._bbox[clave] = spin
        self._lbl_bbox = QLabel()
        self._lbl_bbox.setWordWrap(True)
        self._lbl_bbox.setProperty("rol", "ayuda")
        form.addRow(self._lbl_bbox)
        return w

    def _valores_bbox(self) -> tuple[float, float, float, float]:
        b = self._bbox
        return (b["oeste"].value(), b["sur"].value(), b["este"].value(), b["norte"].value())

    def error(self) -> str | None:
        """Motivo por el que el ingreso manual de coordenadas no es válido (fuera de rango), o None."""
        if self.tipo.currentIndex() != 2:
            return None
        return error_bbox(*self._valores_bbox())

    def _actualizar_bbox(self, *_args) -> None:
        """Resumen legible / error bajo las coordenadas y rectángulo para el mapa."""
        if not hasattr(self, "_lbl_bbox"):
            return
        o, s, e, n = self._valores_bbox()
        err = error_bbox(o, s, e, n)
        if err:
            texto, dibujable = err, None
        elif o == e or s == n:
            texto, dibujable = "", None
        else:
            texto, dibujable = resumen_bbox(o, s, e, n), (o, s, e, n)
        self._lbl_bbox.setText(texto)
        self._lbl_bbox.setProperty("nivel", "alerta" if err else "")
        self._lbl_bbox.style().unpolish(self._lbl_bbox)
        self._lbl_bbox.style().polish(self._lbl_bbox)
        self.bbox_dibujable.emit(dibujable if self.tipo.currentIndex() == 2 else None)

    def _pagina_dibujado(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self._lbl_dibujado = QLabel("Ningún polígono dibujado todavía — usá el mapa.")
        self._lbl_dibujado.setWordWrap(True)
        self._lbl_dibujado.setProperty("rol", "ayuda")
        self._lbl_dibujado.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        v.addWidget(self._lbl_dibujado)
        return w

    def descriptor(self) -> dict | None:
        """Descriptor para FuenteAOI, o None si está incompleto."""
        idx = self.tipo.currentIndex()
        if idx == 0:
            ruta = self.stack.widget(0)._edit.text()  # type: ignore[attr-defined]
            return {"tipo": "shapefile", "ruta": ruta} if ruta else None
        if idx == 1:
            ruta = self.stack.widget(1)._edit.text()  # type: ignore[attr-defined]
            return {"tipo": "geojson", "ruta": ruta} if ruta else None
        if idx == 2:
            b = {k: s.value() for k, s in self._bbox.items()}
            if error_bbox(b["oeste"], b["sur"], b["este"], b["norte"]):
                return None  # fuera de rango: el motivo lo da error()
            if b["oeste"] == b["este"] or b["sur"] == b["norte"]:
                return None  # bbox degenerado
            return {"tipo": "bbox", **b}
        # idx == 3: dibujado en el mapa — reusa el contrato 'geojson-dict' de FuenteAOI
        # (el bridge ya entrega .geometry, no una Feature/FeatureCollection completa).
        if self._geom_dibujada is None:
            return None
        return {"tipo": "geojson-dict", "geojson": self._geom_dibujada}

    def set_descriptor(self, d: dict | None) -> None:
        """Inverso de `descriptor()`. Con `None` limpia todo. No valida que la ruta exista
        (eso lo decide quien carga). Emite `cambiado` por las señales de los widgets."""
        for pag in (0, 1):
            self.stack.widget(pag)._edit.clear()  # type: ignore[attr-defined]
        self.set_geometria_dibujada(None)
        if d is None:
            return
        tipo = d.get("tipo")
        if tipo in {"shapefile", "geojson"}:
            idx = 0 if tipo == "shapefile" else 1
            self.stack.widget(idx)._edit.setText(d.get("ruta", ""))  # type: ignore[attr-defined]
            self.tipo.setCurrentIndex(idx)
        elif tipo == "bbox":
            for k, spin in self._bbox.items():
                spin.setValue(float(d.get(k, 0.0)))
            self.tipo.setCurrentIndex(2)
        elif tipo == "geojson-dict":
            self.set_geometria_dibujada(d.get("geojson"))
        else:
            raise ValueError(f"descriptor de AOI no reconocido: tipo={tipo!r}")

    def set_geometria_dibujada(self, geometria: dict | None) -> None:
        """Llamado por VentanaPrincipal cuando WidgetMapa.aoi_dibujada/aoi_borrada emite.
        Cambia el combo a 'Dibujado en el mapa' automáticamente al recibir una geometría."""
        self._geom_dibujada = geometria
        if geometria is not None:
            tipo = geometria.get("type", "?")
            self._lbl_dibujado.setText(f"Zona dibujada en el mapa (tipo: {tipo}).")
            self.tipo.setCurrentIndex(3)  # dispara stack.setCurrentIndex + cambiado
        else:
            self._lbl_dibujado.setText("Ningún polígono dibujado todavía — usá el mapa.")
            if self.tipo.currentIndex() == 3:
                self.cambiado.emit()
