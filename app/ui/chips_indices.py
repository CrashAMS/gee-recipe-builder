"""Chips con ✕ de los índices elegidos (flujo que envuelve líneas)."""
from __future__ import annotations

from PySide6.QtCore import QMargins, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtWidgets import QLabel, QLayout, QPushButton, QSizePolicy, QWidget


class _FlowLayout(QLayout):
    """Layout que acomoda los widgets de izquierda a derecha y baja de línea al llenarse."""

    def __init__(self, parent=None, espacio: int = 6) -> None:
        super().__init__(parent)
        self._items: list = []
        self._espacio = espacio
        self.setContentsMargins(QMargins(0, 0, 0, 0))

    def addItem(self, item) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, ancho: int) -> int:
        return self._acomodar(QRect(0, 0, ancho, 0), solo_medir=True)

    def setGeometry(self, rect) -> None:
        super().setGeometry(rect)
        self._acomodar(rect, solo_medir=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        tam = QSize()
        for it in self._items:
            tam = tam.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return tam + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _acomodar(self, rect, solo_medir: bool) -> int:
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, alto_linea = area.x(), area.y(), 0
        for it in self._items:
            tam = it.sizeHint()
            if x + tam.width() > area.right() + 1 and alto_linea > 0:
                x = area.x()
                y += alto_linea + self._espacio
                alto_linea = 0
            if not solo_medir:
                it.setGeometry(QRect(QPoint(x, y), tam))
            x += tam.width() + self._espacio
            alto_linea = max(alto_linea, tam.height())
        return y + alto_linea - rect.y() + m.bottom()


class ChipsIndices(QWidget):
    """Muestra los índices elegidos como chips `NDVI ✕`. `quitar(sn)` al apretar un chip."""

    quitar = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._flujo = _FlowLayout(self)
        self._vacio = QLabel("Buscá y tildá uno o más índices (ej. NDVI)")
        self._vacio.setProperty("rol", "ayuda")
        self._vacio.setWordWrap(True)
        self._chips: list[QPushButton] = []

    def set_indices(self, indices: list[str], con_principal: bool = True,
                    rotulos: dict[str, str] | None = None) -> None:
        for c in self._chips:
            self._flujo.removeWidget(c)
            c.hide()             # deleteLater espera al event loop: sin esto se ve un frame encimado
            c.deleteLater()
        self._chips = []
        self._flujo.removeWidget(self._vacio)
        self._vacio.setParent(None)
        if not indices:
            self._vacio.setParent(self)
            self._flujo.addWidget(self._vacio)
            self._vacio.show()
        for pos, sn in enumerate(indices):
            chip = QPushButton(f"{(rotulos or {}).get(sn, sn)}  ✕", self)
            chip.setProperty("sn", sn)
            chip.setProperty("rol", "chip")
            chip.setProperty("principal", con_principal and pos == 0)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setToolTip(
                ("Principal: define sensor y parámetros. " if con_principal and pos == 0 else "") + "Clic para quitar")
            chip.clicked.connect(lambda _=False, s=sn: self.quitar.emit(s))
            # Sin pulir, sizeHint no incluye padding/fuente del QSS y los chips se pisan.
            chip.ensurePolished()
            self._flujo.addWidget(chip)
            chip.show()
            self._chips.append(chip)
        self._flujo.invalidate()
        self._ajustar_alto()
        self.updateGeometry()

    def _ajustar_alto(self) -> None:
        """Alto mínimo = lo que ocupan los chips al ancho actual (algunos QFormLayout no
        re-consultan heightForWidth al envolver líneas y recortarían la última fila)."""
        h = self._flujo.heightForWidth(max(self.width(), 1))
        if self.minimumHeight() != h:
            self.setMinimumHeight(h)

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._ajustar_alto()

    def textos(self) -> list[str]:
        """Texto de índice de cada chip, en orden (para tests y verificación)."""
        return [c.property("sn") for c in self._chips]

    def chip(self, sn: str) -> QPushButton | None:
        return next((c for c in self._chips if c.property("sn") == sn), None)
