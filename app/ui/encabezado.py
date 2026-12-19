"""Encabezado fijo de la ventana (portado de la versión local): marca + subtítulo + chip de estado EE.

El chip lee SOLO la config local (`app/gee/config.py`): no dispara auth ni red, así
que dice si hay un Cloud project configurado, no si la sesión de Earth Engine es
válida. Es un botón con menú: configurar/cambiar, desvincular y cerrar la sesión de
Google. Las acciones son QAction compartidas (la ventana las reutiliza en Archivo).
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget,
)

from app import actualizaciones
from app.gee import auth, config, uso
from app.ui import tema


_MAX_ID_CHIP = 28


def _id_corto(project: str) -> str:
    return project if len(project) <= _MAX_ID_CHIP else project[:_MAX_ID_CHIP - 1] + "…"


TOOLTIP_USO = (
    "Estimación del cómputo de Earth Engine que usó ESTA app este mes en este proyecto.\n"
    "No cuenta las descargas directas ni lo que uses fuera de la app.\n"
    "150 h/mes es el límite del plan gratuito Community (se reinicia el día 1, hora del Pacífico).")


def texto_uso(eecu_s: float) -> str:
    """'Cómputo de este mes: ~X h de 150 (aprox.)'; por debajo de 0,01 h se muestra en segundos."""
    horas = eecu_s / 3600.0
    cuota = f"{uso.CUOTA_HORAS_COMMUNITY:g}"
    if horas < 0.01:
        return f"Cómputo de este mes: ~{eecu_s:.0f} s de {cuota} h (aprox.)"
    return f"Cómputo de este mes: ~{horas:.2f} h de {cuota} (aprox.)"


def url_uso_cloud(project: str) -> str:
    return f"https://console.cloud.google.com/iam-admin/quotas/list?service=earthengine.googleapis.com&project={project}"


class Encabezado(QWidget):
    # Emitida al final de cada `actualizar()`: la ventana resincroniza lo que depende de
    # tener un project configurado (p. ej. el aviso "sin cuenta" del visor).
    proyecto_actualizado = Signal()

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

        # Aviso de versión nueva: oculto hasta que la ventana confirme que hay un release más nuevo.
        self.btn_version = QPushButton()
        self.btn_version.setObjectName("avisoVersion")
        self.btn_version.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_version.setVisible(False)
        self.btn_version.clicked.connect(self._abrir_descarga)
        fila.addWidget(self.btn_version, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.act_configurar = QAction("Configurar proyecto…", self)
        self.act_desvincular = QAction("Desvincular proyecto", self)
        self.act_cerrar_sesion = QAction("Cerrar sesión de Google en esta PC…", self)
        self.act_uso = QAction("", self)    # línea informativa, no clickeable
        self.act_uso.setEnabled(False)
        self.act_uso.setToolTip(TOOLTIP_USO)
        self.act_ver_uso = QAction("Ver uso en Google Cloud…", self)
        self.act_ver_uso.triggered.connect(self._abrir_uso_cloud)
        self.menu_proyecto = QMenu(self)
        self.menu_proyecto.setToolTipsVisible(True)
        self.menu_proyecto.addAction(self.act_uso)
        self.menu_proyecto.addAction(self.act_ver_uso)
        self.menu_proyecto.addSeparator()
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
        self.act_uso.setVisible(bool(project))
        self.act_ver_uso.setVisible(bool(project))
        if project:
            self.act_uso.setText(texto_uso(uso.uso_mes(project)[0]))
        try:
            hay_cred = auth.hay_credenciales()
        except Exception:  # noqa: BLE001 — sin librería/ruta: sin esa opción
            hay_cred = False
        self.act_cerrar_sesion.setVisible(hay_cred)
        self.proyecto_actualizado.emit()

    def mostrar_version_nueva(self, version: str) -> None:
        """Muestra el botón que lleva a la descarga del release más nuevo."""
        self.btn_version.setText(f"Hay una versión nueva ({version})  ·  Descargar")
        self.btn_version.setToolTip(
            f"Estás usando la {actualizaciones.__version__}. Click para abrir la página de descarga.\n"
            "No se instala sola: bajás el zip nuevo y reemplazás la carpeta.")
        self.btn_version.setVisible(True)

    def _abrir_descarga(self) -> None:
        QDesktopServices.openUrl(QUrl(actualizaciones.URL_DESCARGA))

    def _abrir_uso_cloud(self) -> None:
        project = config.leer_project()
        if project:
            QDesktopServices.openUrl(QUrl(url_uso_cloud(project)))
