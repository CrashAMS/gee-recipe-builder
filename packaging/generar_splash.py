"""Genera packaging/splash.png, la pantalla de carga que muestra el .exe mientras arranca.

La pinta el bootloader de PyInstaller antes de que exista Python o Qt, así que es una
imagen fija. Correr de nuevo solo si cambian los colores del tema o el ícono:

    python packaging/generar_splash.py
"""
from __future__ import annotations

import sys
from pathlib import Path

# Sin QT_QPA_PLATFORM=offscreen a propósito: esa plataforma no trae fuentes y el texto sale en cuadraditos.
from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QImage, QPainter, QPen  # noqa: E402

AQUI = Path(__file__).parent
sys.path.insert(0, str(AQUI.parent))
from app.ui import tema  # noqa: E402

ANCHO, ALTO = 460, 170


def main() -> None:
    _app = QGuiApplication(sys.argv)
    img = QImage(ANCHO, ALTO, QImage.Format.Format_RGB32)
    img.fill(QColor(tema.FONDO))

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(tema.BORDE_FUERTE), 1))
    p.drawRect(0, 0, ANCHO - 1, ALTO - 1)
    p.fillRect(0, 0, ANCHO, 3, QColor(tema.ACENTO))

    icono = QIcon(str(AQUI / "icon.ico")).pixmap(64, 64)
    p.drawPixmap(28, 40, icono)

    p.setPen(QColor(tema.TEXTO))
    p.setFont(QFont("Segoe UI", 17, QFont.Weight.DemiBold))
    p.drawText(QRect(112, 38, ANCHO - 130, 34), Qt.AlignmentFlag.AlignVCenter, "GEE Recipe Builder")

    p.setPen(QColor(tema.TEXTO_SECUNDARIO))
    p.setFont(QFont("Segoe UI", 10))
    p.drawText(QRect(112, 74, ANCHO - 130, 24), Qt.AlignmentFlag.AlignVCenter, "Abriendo…")

    p.setFont(QFont("Segoe UI", 9))
    p.drawText(QRect(28, ALTO - 42, ANCHO - 56, 24), Qt.AlignmentFlag.AlignVCenter,
               "La primera vez puede tardar un poco más.")
    p.end()

    destino = AQUI / "splash.png"
    img.save(str(destino))
    print(destino)


if __name__ == "__main__":
    main()
