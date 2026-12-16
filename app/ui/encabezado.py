"""Encabezado fijo de la ventana (portado de la versión local): marca + subtítulo + chip de estado EE.

El chip lee SOLO la config local (`app/gee/config.py`): no dispara auth ni red, así
que dice si hay un Cloud project configurado, no si la sesión de Earth Engine es
válida. Es un botón con menú: configurar/cambiar, desvincular y cerrar la sesión de
Google. Las acciones son QAction compartidas (la ventana las reutiliza en Archivo).
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QToolButton, QVBoxLayout, QWidget

from app.gee import auth, config
from app.ui import tema


_MAX_ID_CHIP = 28


def _id_corto(project: str) -> str:
    return project if len(project) <= _MAX_ID_CHIP else project[:_MAX_ID_CHIP - 1] + "…"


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

        self.act_configurar = QAction("Configurar proyecto…", self)
        self.act_desvincular = QAction("Desvincular proyecto", self)
        self.act_cerrar_sesion = QAction("Cerrar sesión de Google en esta PC…", self)
        self.menu_proyecto = QMenu(self)
        self.menu_proyecto.addAction(self.act_configurar)
        self.menu_proyecto.addAction(self.act_desvincular)
        self.menu_proyecto.addSeparator()
        self.menu_proyecto.addAction(self.act_cerrar_sesion)
        self.menu_proyecto.aboutToShow.connect(self.actualizar)

        self.chip_ee = QToolButton()
        self.chip_ee.setObjectName("chipEE")
        self.chip_ee.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.chip_ee.setMenu(self.menu_proyecto)
        self.chip_ee.setCursor(Qt.CursorShape.PointingHandCursor)
        fila.addWidget(self.chip_ee, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.actualizar()

    def actualizar(self) -> None:
        """Relee la config local y repinta el chip y las acciones (llamar tras cambiar el project)."""
        project = config.leer_project()
        if project:
            self.chip_ee.setText(f"●  Earth Engine · {_id_corto(project)}")
            self.chip_ee.setToolTip(f"Cloud project: {project}\nClick para cambiarlo o desvincularlo.")
            tema.marcar(self.chip_ee, "estado", "ok")
            self.act_configurar.setText("Cambiar proyecto…")
        else:
            self.chip_ee.setText("●  Earth Engine · sin proyecto")
            self.chip_ee.setToolTip(
                "Se pide el Cloud project la primera vez que ejecutás o refrescás el preview.\n"
                "Click para configurarlo ahora.")
            tema.marcar(self.chip_ee, "estado", "pendiente")
            self.act_configurar.setText("Configurar proyecto…")
        self.act_desvincular.setVisible(bool(project))
        try:
            hay_cred = auth.hay_credenciales()
        except Exception:  # noqa: BLE001 — sin librería/ruta: sin esa opción
            hay_cred = False
        self.act_cerrar_sesion.setVisible(hay_cred)
