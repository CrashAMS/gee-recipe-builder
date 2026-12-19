"""Visor del script generado con toggle JS/Python, monoespaciado, resaltado y solo-lectura."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QPlainTextEdit, QPushButton, QButtonGroup, QLabel,
)
from PySide6.QtGui import QGuiApplication
from PySide6.QtCore import Signal, QTimer

from app.ui import tema
from app.ui.resaltador import ResaltadorScript


TEXTO_SIN_CUENTA = (
    "No necesitás cuenta de Earth Engine para armar y copiar el script. La cuenta solo hace "
    "falta para que la app lo corra por vos (vista previa, descarga, serie, tabla).")


class VisorScript(QFrame):
    dialecto_cambiado = Signal()  # emitida al togglear JS/Python

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("panelVisor")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)

        fila = QHBoxLayout()
        fila.setSpacing(0)
        titulo = QLabel("Script generado")
        titulo.setObjectName("tituloSeccion")
        fila.addWidget(titulo)
        fila.addSpacing(14)
        # Control segmentado (F4): dos botones checkables exclusivos. Conservan los
        # nombres `rb_js`/`rb_py` y la API de checkable (setChecked/isChecked/toggled)
        # que usaban los QRadioButton anteriores.
        self.rb_js = QPushButton("JavaScript")
        self.rb_py = QPushButton("Python")
        self._grupo = QButtonGroup(self)
        self._grupo.setExclusive(True)
        for boton, posicion in ((self.rb_js, "izq"), (self.rb_py, "der")):
            boton.setCheckable(True)
            boton.setProperty("variant", "segmento")
            boton.setProperty("posicion", posicion)
            self._grupo.addButton(boton)
            fila.addWidget(boton)
        self.rb_js.setChecked(True)
        self.rb_js.toggled.connect(lambda _=False: self.dialecto_cambiado.emit())
        fila.addStretch()
        self.btn_copiar = QPushButton("Copiar")
        self.btn_copiar.setToolTip("Copia el script al portapapeles")
        self.btn_copiar.clicked.connect(self._copiar)
        fila.addWidget(self.btn_copiar)
        layout.addLayout(fila)

        # Sin proyecto de Earth Engine: el script igual se arma y se copia (la capa de dominio no
        # toca EE). La ventana lo muestra/oculta según `config.hay_project_configurado()`.
        self.lbl_sin_cuenta = QLabel(TEXTO_SIN_CUENTA)
        self.lbl_sin_cuenta.setWordWrap(True)
        self.lbl_sin_cuenta.setProperty("rol", "ayuda")
        layout.addWidget(self.lbl_sin_cuenta)

        self.texto = QPlainTextEdit()
        self.texto.setObjectName("codigo")
        self.texto.setReadOnly(True)
        self.texto.setFont(tema.fuente_mono(10))
        self.texto.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._resaltador = ResaltadorScript(self.texto.document())
        layout.addWidget(self.texto)

    def dialecto(self) -> str:
        return "js" if self.rb_js.isChecked() else "python"

    def mostrar_aviso_sin_cuenta(self, visible: bool) -> None:
        self.lbl_sin_cuenta.setVisible(visible)

    def mostrar(self, script: str) -> None:
        self.texto.setPlainText(script)

    def _copiar(self) -> None:
        QGuiApplication.clipboard().setText(self.texto.toPlainText())
        self.btn_copiar.setText("Copiado ✓")
        QTimer.singleShot(1500, self.btn_copiar, lambda: self.btn_copiar.setText("Copiar"))
