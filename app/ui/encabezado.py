"""Encabezado fijo de la ventana (portado de la versión local): marca + subtítulo + chip de estado EE.

El chip lee SOLO la config local (`app/gee/config.py`): no dispara auth ni red, así
que dice si hay un Cloud project configurado, no si la sesión de Earth Engine es
válida. El ID del proyecto va en el tooltip y no en el texto, para que una captura
de pantalla no lo publique.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from app.gee import config
from app.ui import tema


class Encabezado(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("encabezado")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        fila = QHBoxLayout(self)
        fila.setContentsMargins(20, 12, 20, 12)
        fila.setSpacing(12)

        marca = QLabel("GEE")
        marca.setObjectName("marcaApp")
        marca.setFixedSize(44, 36)
        marca.setAlignment(Qt.AlignmentFlag.AlignCenter)
        fila.addWidget(marca)

        textos = QVBoxLayout()
        textos.setSpacing(0)
        titulo = QLabel("GEE Recipe Builder")
        titulo.setObjectName("tituloApp")
        subtitulo = QLabel("Recetas de índices espectrales y elevación para Google Earth Engine")
        subtitulo.setObjectName("subtituloApp")
        textos.addWidget(titulo)
        textos.addWidget(subtitulo)
        fila.addLayout(textos)
        fila.addStretch()

        self.chip_ee = QLabel()
        self.chip_ee.setObjectName("chipEE")
        fila.addWidget(self.chip_ee, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.actualizar()

    def actualizar(self) -> None:
        """Relee la config local y repinta el chip (llamar tras guardar un project)."""
        project = config.leer_project()
        if project:
            self.chip_ee.setText("●  Earth Engine · proyecto configurado")
            self.chip_ee.setToolTip(f"Cloud project: {project}")
            tema.marcar(self.chip_ee, "estado", "ok")
        else:
            self.chip_ee.setText("●  Earth Engine · sin proyecto")
            self.chip_ee.setToolTip(
                "Se pide el Cloud project la primera vez que ejecutás o refrescás el preview.")
            tema.marcar(self.chip_ee, "estado", "pendiente")
