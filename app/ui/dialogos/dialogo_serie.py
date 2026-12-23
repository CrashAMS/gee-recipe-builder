"""DialogoSerie — vista de la serie temporal (F8), no modal y propiedad de la ventana.

Muestra el progreso por período, permite cancelar entre períodos y grafica la media
o la mediana de la zona de cada índice (una `QLineSeries` por tramo continuo de cada índice; X = período, etiquetado con
`periodo_inicio`; los períodos sin dato CORTAN la línea, no se unen con una recta). Los puntos con
menos del `UMBRAL_COBERTURA_PCT` % de la zona con dato se dibujan huecos y una nota lo explica: su
valor sale de una parte chica de la zona. El eje Y lleva el nombre del índice. Sin QtCharts (p. ej. un `.exe`
empaquetado sin el módulo) cae a una `QTableWidget` con las mismas columnas del CSV.
"Exportar CSV" se habilita al terminar, cancelar o fallar, con las filas recibidas.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPen
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.dominio.resumen_zona import ETIQUETAS, MEDIA
from app.dominio.serie_csv import FilaSerie, encabezado_serie, escribir_csv, filas_a_csv
from app.ui import tema

try:  # QtCharts viene en PySide6-Addons; un build sin el módulo usa la tabla
    from PySide6.QtCharts import (
        QBarCategoryAxis, QChart, QChartView, QLineSeries, QScatterSeries, QValueAxis)
    _HAY_QTCHARTS = True
except ImportError:  # pragma: no cover — depende del entorno
    _HAY_QTCHARTS = False


# ASIGNACIÓN DEL PROYECTO: por debajo de este % de la zona con dato, el punto se dibuja hueco.
UMBRAL_COBERTURA_PCT = 50.0
NOTA_COBERTURA_BAJA = (f"Los puntos huecos tienen menos del {UMBRAL_COBERTURA_PCT:g} % de la zona con dato "
                       "(nubes, sombras): su valor sale de una parte chica de la zona y no es comparable "
                       "con los períodos despejados.")


def cobertura_baja(fila: FilaSerie) -> bool:
    """True si la fila tiene dato pero cubre menos del umbral de la zona."""
    return fila.pct_zona_con_dato is not None and fila.pct_zona_con_dato < UMBRAL_COBERTURA_PCT


class DialogoSerie(QDialog):
    cancelacion_pedida = Signal()   # la ventana la conecta a WorkerSerieTemporal.solicitar_cancelacion

    def __init__(self, indices: list[str], total: int, sugerencia_csv: str = "serie.csv",
                 resumen: str = MEDIA, composicion: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Serie temporal")
        self.resize(760, 520)
        self.indices = list(indices)
        self.total = total
        self.resumen = resumen            # cómo se resumen los PÍXELES de la zona
        self.composicion = composicion    # cómo se combinaron las FECHAS (etiqueta, para el título)
        self.filas: list[FilaSerie] = []
        self._sugerencia_csv = sugerencia_csv
        self._en_curso = True

        self.lbl_estado = QLabel(f"Calculando {total} períodos…")
        self.lbl_estado.setWordWrap(True)
        self.barra = QProgressBar()
        self.barra.setRange(0, max(total, 1))
        self.barra.setValue(0)

        self.usa_grafico = _HAY_QTCHARTS
        self.series: dict[str, object] = {}          # índice -> primera serie (la de la leyenda)
        self.tramos: dict[str, list] = {}            # índice -> todos sus tramos continuos
        self.huecos: dict[str, object] = {}          # índice -> puntos de baja cobertura
        self.lbl_nota = QLabel(NOTA_COBERTURA_BAJA)
        self.lbl_nota.setWordWrap(True)
        self.lbl_nota.setVisible(False)
        tema.marcar(self.lbl_nota, "nivel", "aviso")
        if self.usa_grafico:
            self._armar_grafico()
            vista = self.vista_grafico
        else:
            self.tabla = QTableWidget(0, len(encabezado_serie(self.indices, self.resumen)))
            self.tabla.setHorizontalHeaderLabels(encabezado_serie(self.indices, self.resumen))
            self.tabla.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            vista = self.tabla
            self.lbl_estado.setText(self.lbl_estado.text()
                                    + " (gráfico no disponible: falta QtCharts, se muestra la tabla)")

        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_exportar = QPushButton("Exportar CSV…")
        self.btn_exportar.setProperty("variant", "primario")
        self.btn_exportar.setProperty("tamano", "normal")
        self.btn_exportar.setEnabled(False)
        self.btn_cerrar = QPushButton("Cerrar")
        self.btn_cancelar.clicked.connect(self._on_cancelar)
        self.btn_exportar.clicked.connect(lambda: self.exportar_csv())
        self.btn_cerrar.clicked.connect(self.close)
        botones = QHBoxLayout()
        botones.addWidget(self.btn_cancelar)
        botones.addStretch()
        botones.addWidget(self.btn_exportar)
        botones.addWidget(self.btn_cerrar)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        lay.addWidget(self.lbl_estado)
        lay.addWidget(self.barra)
        lay.addWidget(vista, 1)
        lay.addWidget(self.lbl_nota)
        lay.addLayout(botones)

    # ---- vista ----
    def _color(self, ind: str) -> QColor:
        return QColor(tema.COLORES_SERIE[self.indices.index(ind) % len(tema.COLORES_SERIE)])

    def _nuevo_tramo(self, ind: str, visible_en_leyenda: bool) -> "QLineSeries":
        s = QLineSeries()
        s.setName(ind)
        s.setPointsVisible(True)
        lapiz = QPen(self._color(ind))
        lapiz.setWidthF(2.0)
        s.setPen(lapiz)
        self.chart.addSeries(s)
        s.attachAxis(self.eje_x)
        s.attachAxis(self.eje_y)
        if not visible_en_leyenda:
            for m in self.chart.legend().markers(s):
                m.setVisible(False)
        self.tramos[ind].append(s)
        return s

    def _armar_grafico(self) -> None:
        self.chart = QChart()
        etiqueta = ETIQUETAS[self.resumen]
        self.chart.setTitle(f"{etiqueta} de la zona por período"
                            + (f" (composición: {self.composicion.lower()})" if self.composicion else ""))
        self.eje_x = QBarCategoryAxis()       # categorías = periodo_inicio (robusto en offscreen)
        self.eje_x.setTitleText("Inicio del período")
        self.eje_x.setLabelsAngle(-90)        # fechas completas: horizontales (o a 45°) se truncan a "2023-…"
        self.eje_y = QValueAxis()
        self.eje_y.setTitleText(f"{etiqueta} de " + ", ".join(self.indices))
        self.chart.addAxis(self.eje_x, Qt.AlignmentFlag.AlignBottom)
        self.chart.addAxis(self.eje_y, Qt.AlignmentFlag.AlignLeft)
        self._abierto: dict[str, object | None] = {}
        for ind in self.indices:
            self.tramos[ind] = []
            self.series[ind] = self._nuevo_tramo(ind, True)
            self._abierto[ind] = self.series[ind]
        self.vista_grafico = QChartView(self.chart)
        tema.tematizar_grafico(self.chart, self.vista_grafico)   # colores del tema oscuro
        self._y_min: float | None = None
        self._y_max: float | None = None

    def _hueco(self, ind: str) -> "QScatterSeries":
        sc = self.huecos.get(ind)
        if sc is None:
            sc = QScatterSeries()
            sc.setName(f"{ind} (poca cobertura)")
            sc.setMarkerSize(13.0)
            sc.setBrush(QBrush(QColor(tema.SUPERFICIE)))          # centro vacío
            lapiz = QPen(self._color(ind))
            lapiz.setWidthF(2.0)
            sc.setPen(lapiz)
            self.chart.addSeries(sc)
            sc.attachAxis(self.eje_x)
            sc.attachAxis(self.eje_y)
            for m in self.chart.legend().markers(sc):
                m.setVisible(False)
            self.huecos[ind] = sc
        return sc

    def _agregar_a_grafico(self, i: int, fila: FilaSerie) -> None:
        self.eje_x.append([fila.periodo_inicio])
        baja = cobertura_baja(fila)
        for ind in self.indices:
            v = fila.medias.get(ind)
            if v is None:
                self._abierto[ind] = None     # sin dato: se corta la línea (no se une con una recta)
                continue
            tramo = self._abierto[ind]
            if tramo is None:
                tramo = self._abierto[ind] = self._nuevo_tramo(ind, False)
            tramo.append(float(i), float(v))
            if baja:
                self._hueco(ind).append(float(i), float(v))
            self._y_min = v if self._y_min is None else min(self._y_min, v)
            self._y_max = v if self._y_max is None else max(self._y_max, v)
        if baja:
            self.lbl_nota.setVisible(True)
        if self._y_min is not None:
            margen = max((self._y_max - self._y_min) * 0.1, 0.01)
            self.eje_y.setRange(self._y_min - margen, self._y_max + margen)

    def _agregar_a_tabla(self, fila: FilaSerie) -> None:
        r = self.tabla.rowCount()
        self.tabla.insertRow(r)
        valores = [fila.periodo_inicio, fila.periodo_fin,
                   *(fila.medias.get(i) for i in self.indices), fila.n_imagenes, fila.pct_zona_con_dato]
        for c, v in enumerate(valores):
            self.tabla.setItem(r, c, QTableWidgetItem("" if v is None else str(v)))

    # ---- slots del worker ----
    def on_progreso(self, i: int, total: int, fila: FilaSerie) -> None:
        self.filas.append(fila)
        self.barra.setValue(i)
        cobertura = ("" if fila.pct_zona_con_dato is None
                     else f", {fila.pct_zona_con_dato:g} % de la zona con dato")
        self.lbl_estado.setText(f"Período {i} de {total}: {fila.periodo_inicio} → {fila.periodo_fin} "
                                f"({fila.n_imagenes} escenas en la zona, antes de nubes{cobertura})")
        if self.usa_grafico:
            self._agregar_a_grafico(i - 1, fila)
        else:
            self._agregar_a_tabla(fila)

    def on_terminado(self, filas) -> None:
        self.lbl_estado.setText(f"Serie completa: {len(filas)} períodos.")

    def on_cancelado(self, filas) -> None:
        self.lbl_estado.setText(f"Cancelada: {len(filas)} de {self.total} períodos calculados.")

    def on_error(self, tipo: str, mensaje: str) -> None:
        # `tipo` es el nombre interno del error: no se muestra (el mensaje ya lo explica).
        self.lbl_estado.setText(
            f"La serie se cortó tras {len(self.filas)} de {self.total} períodos: {mensaje}")
        tema.marcar(self.lbl_estado, "estado", "error")

    def on_finalizado(self) -> None:
        self._en_curso = False
        self.btn_cancelar.setEnabled(False)
        self.btn_exportar.setEnabled(bool(self.filas))

    def en_curso(self) -> bool:
        return self._en_curso

    # ---- acciones ----
    def _on_cancelar(self) -> None:
        if self._en_curso:
            self.btn_cancelar.setEnabled(False)
            self.lbl_estado.setText("Cancelando al terminar el período en curso…")
            self.cancelacion_pedida.emit()

    def exportar_csv(self, ruta: str | None = None) -> str | None:
        """Escribe las filas recibidas con `escribir_csv`. Sin `ruta` pregunta dónde."""
        if ruta is None:
            ruta, _ = QFileDialog.getSaveFileName(self, "Exportar serie a CSV", self._sugerencia_csv,
                                                  "CSV (*.csv)")
            if not ruta:
                return None
        try:
            escribir_csv(ruta, filas_a_csv(self.filas, self.indices, self.resumen))
        except OSError as e:
            QMessageBox.critical(self, "No se pudo escribir el CSV", str(e))
            return None
        self.lbl_estado.setText(f"CSV exportado: {ruta}")
        return ruta

    def closeEvent(self, event) -> None:
        # Cerrar con la serie en curso la cancela (no hay dónde mostrar lo que siga llegando).
        if self._en_curso:
            self.cancelacion_pedida.emit()
        super().closeEvent(event)
