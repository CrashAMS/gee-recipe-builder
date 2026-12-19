"""Tema visual global: estilo Fusion + paleta oscura + QSS único.

Todo el color de la UI vive acá (la única excepción es el CSS de la leyenda en
`app/mapa/assets/index.html`, que corre dentro del mapa web). Los widgets no llevan
`setStyleSheet` con colores sueltos: se marcan con `objectName` o con propiedades
dinámicas (`variant`, `estado`, `nivel`, `rol`) y este QSS decide cómo se pintan. Para
cambiar una propiedad dinámica en caliente usar `marcar()`, que re-pule el widget (Qt
no re-evalúa el QSS solo).

Portado de la versión local (B) y extendido a lo que solo tiene esta app: lista
"Sumar", rango manual del preview, dock de Exports, menú, barra de progreso, tablas
y el gráfico de la serie temporal (`tematizar_grafico`).
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPen
from PySide6.QtWidgets import QApplication, QWidget

# ---- Paleta ----
FONDO = "#14171c"
SUPERFICIE = "#1c2027"
SUPERFICIE_ALTA = "#232833"     # inputs y hover de controles sobre tarjeta
BORDE = "#2a2f38"
BORDE_FUERTE = "#3a414d"
BORDE_HOVER = "#4a5260"
TEXTO = "#e6e9ef"
TEXTO_SECUNDARIO = "#9aa3b2"
TEXTO_DESHABILITADO = "#5d6573"
ACENTO = "#2bb673"
ACENTO_HOVER = "#34c983"
ACENTO_PRESIONADO = "#249c62"
ACENTO_DESHABILITADO = "#2c4a3b"
TEXTO_ACENTO_DESHABILITADO = "#8fb3a0"
SELECCION = "#2f4a3d"           # fila / texto seleccionado sin gritar el acento
TEXTO_SOBRE_ACENTO = "#0d1a13"
ERROR = "#e5534b"
ADVERTENCIA = "#d4a72c"

# Resaltado de sintaxis del visor (consumido por app/ui/resaltador.py).
SINTAXIS = {
    "keyword": "#c792ea",
    "string": "#c3e88d",
    "numero": "#f78c6c",
    "comentario": "#6b7486",
    "api": "#82aaff",       # ee.*, Map.*, Export.*
}

# Una línea por índice en el gráfico de la serie temporal: el acento primero y después
# tonos de la misma familia que el resaltado, legibles sobre SUPERFICIE.
COLORES_SERIE = [ACENTO, "#82aaff", "#f78c6c", "#c792ea", ADVERTENCIA, "#4fc1d9"]

FUENTE_UI = "Segoe UI"
FUENTES_MONO = ["Cascadia Mono", "Consolas", "Courier New"]
RADIO = 6


def fuente_mono(puntos: int = 10) -> QFont:
    """Monoespaciada con fallback (Cascadia Mono -> Consolas -> Courier New)."""
    f = QFont()
    f.setFamilies(FUENTES_MONO)
    f.setPointSize(puntos)
    f.setStyleHint(QFont.StyleHint.Monospace)
    return f


def marcar(widget: QWidget, propiedad: str, valor) -> None:
    """Setea una propiedad dinámica y fuerza a Qt a re-aplicar el QSS del widget."""
    if widget.property(propiedad) == valor:
        return
    widget.setProperty(propiedad, valor)
    estilo = widget.style()
    estilo.unpolish(widget)
    estilo.polish(widget)
    widget.update()


def ruta_icono() -> Path | None:
    """`icon.ico` de la app. Congelado (PyInstaller) viaja junto a este módulo
    (`datas` del spec lo copia a app/ui/); en desarrollo vive en packaging/."""
    candidatos = [Path(__file__).parent / "icon.ico"]
    if getattr(sys, "frozen", False):
        candidatos.append(Path(getattr(sys, "_MEIPASS", "")) / "app" / "ui" / "icon.ico")
    candidatos.append(Path(__file__).resolve().parents[2] / "packaging" / "icon.ico")
    return next((p for p in candidatos if p.exists()), None)


def icono_app() -> QIcon:
    ruta = ruta_icono()
    return QIcon(str(ruta)) if ruta else QIcon()


def tematizar_grafico(chart, vista=None) -> None:
    """Pinta un QChart (y su QChartView) con la paleta oscura: fondo de superficie,
    ejes y leyenda en texto secundario, grilla en borde y una línea de 2 px por serie
    con `COLORES_SERIE`. Llamar después de agregar ejes y series. Duck typing: este
    módulo no importa QtCharts (puede faltar en un build)."""
    chart.setBackgroundBrush(QColor(SUPERFICIE))
    chart.setBackgroundPen(QPen(QColor(BORDE)))
    chart.setBackgroundRoundness(RADIO)
    chart.setPlotAreaBackgroundVisible(False)
    chart.setTitleBrush(QColor(TEXTO))
    fuente_titulo = QFont(FUENTE_UI, 11)
    fuente_titulo.setWeight(QFont.Weight.DemiBold)
    chart.setTitleFont(fuente_titulo)
    chart.legend().setLabelColor(QColor(TEXTO_SECUNDARIO))
    for eje in chart.axes():
        eje.setLabelsColor(QColor(TEXTO_SECUNDARIO))
        eje.setTitleBrush(QColor(TEXTO_SECUNDARIO))
        eje.setGridLineColor(QColor(BORDE))
        eje.setLinePenColor(QColor(BORDE_FUERTE))
    for i, serie in enumerate(chart.series()):
        color = QColor(COLORES_SERIE[i % len(COLORES_SERIE)])
        lapiz = QPen(color)
        lapiz.setWidthF(2.0)
        serie.setPen(lapiz)
        serie.setColor(color)
    if vista is not None:
        vista.setRenderHint(QPainter.RenderHint.Antialiasing)
        vista.setBackgroundBrush(QColor(SUPERFICIE))


# Glifos de los controles (check, flechas) como SVG generados desde la paleta: el QSS
# solo acepta `image: url(<archivo>)`, y generarlos acá mantiene el color en este
# módulo y evita sumar assets al bundle de PyInstaller.
_SVG = {
    "check": ('<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">'
              '<path d="M3.5 8.5l3 3 6-7" fill="none" stroke="{c}" stroke-width="2.2" '
              'stroke-linecap="round" stroke-linejoin="round"/></svg>', TEXTO_SOBRE_ACENTO),
    "abajo": ('<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
              '<path d="M2.5 4.5l3.5 3.5 3.5-3.5" fill="none" stroke="{c}" stroke-width="1.6" '
              'stroke-linecap="round" stroke-linejoin="round"/></svg>', TEXTO_SECUNDARIO),
    "arriba": ('<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12">'
               '<path d="M2.5 7.5l3.5-3.5 3.5 3.5" fill="none" stroke="{c}" stroke-width="1.6" '
               'stroke-linecap="round" stroke-linejoin="round"/></svg>', TEXTO_SECUNDARIO),
}


def _glifos() -> dict[str, str]:
    """Escribe los SVG en un dir temporal y devuelve {nombre: ruta posix} para el QSS."""
    destino = Path(tempfile.gettempdir()) / "gee-recipe-builder-tema"
    destino.mkdir(parents=True, exist_ok=True)
    rutas = {}
    for nombre, (plantilla, color) in _SVG.items():
        ruta = destino / f"{nombre}.svg"
        contenido = plantilla.replace("{c}", color)
        if not ruta.exists() or ruta.read_text(encoding="utf-8") != contenido:
            ruta.write_text(contenido, encoding="utf-8")
        rutas[nombre] = ruta.as_posix()
    return rutas


def _paleta() -> QPalette:
    p = QPalette()
    c = QColor
    p.setColor(QPalette.ColorRole.Window, c(FONDO))
    p.setColor(QPalette.ColorRole.WindowText, c(TEXTO))
    p.setColor(QPalette.ColorRole.Base, c(SUPERFICIE_ALTA))
    p.setColor(QPalette.ColorRole.AlternateBase, c(SUPERFICIE))
    p.setColor(QPalette.ColorRole.Text, c(TEXTO))
    p.setColor(QPalette.ColorRole.Button, c(SUPERFICIE_ALTA))
    p.setColor(QPalette.ColorRole.ButtonText, c(TEXTO))
    p.setColor(QPalette.ColorRole.Highlight, c(ACENTO))
    p.setColor(QPalette.ColorRole.HighlightedText, c(TEXTO_SOBRE_ACENTO))
    p.setColor(QPalette.ColorRole.ToolTipBase, c(SUPERFICIE_ALTA))
    p.setColor(QPalette.ColorRole.ToolTipText, c(TEXTO))
    p.setColor(QPalette.ColorRole.PlaceholderText, c(TEXTO_SECUNDARIO))
    p.setColor(QPalette.ColorRole.Mid, c(BORDE))
    p.setColor(QPalette.ColorRole.Link, c(ACENTO))
    p.setColor(QPalette.ColorRole.LinkVisited, c(ACENTO_PRESIONADO))
    for rol in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, rol, c(TEXTO_DESHABILITADO))
    return p


def _qss(g: dict[str, str]) -> str:
    return f"""
* {{ font-family: "{FUENTE_UI}"; font-size: 10pt; }}
QMainWindow, QWidget#raiz {{ background: {FONDO}; }}
QToolTip {{ background: {SUPERFICIE_ALTA}; color: {TEXTO}; border: 1px solid {BORDE_FUERTE};
            padding: 4px 6px; border-radius: 4px; }}

/* ---- Menú ---- */
QMenuBar {{ background: {SUPERFICIE}; color: {TEXTO_SECUNDARIO}; padding: 2px 12px; }}
QMenuBar::item {{ background: transparent; padding: 4px 10px; border-radius: 4px; }}
QMenuBar::item:selected {{ background: {SUPERFICIE_ALTA}; color: {TEXTO}; }}
QMenu {{ background: {SUPERFICIE_ALTA}; color: {TEXTO}; border: 1px solid {BORDE_FUERTE};
         padding: 4px; }}
QMenu::item {{ padding: 5px 22px 5px 14px; border-radius: 4px; }}
QMenu::item:selected {{ background: {ACENTO}; color: {TEXTO_SOBRE_ACENTO}; }}
QMenu::item:disabled {{ color: {TEXTO_DESHABILITADO}; }}
QMenu::separator {{ height: 1px; background: {BORDE}; margin: 4px 6px; }}

/* ---- Encabezado ---- */
QWidget#encabezado {{ background: {SUPERFICIE}; border-bottom: 1px solid {BORDE}; }}
QLabel#tituloApp {{ font-size: 15pt; font-weight: 600; color: {TEXTO}; }}
QLabel#subtituloApp {{ color: {TEXTO_SECUNDARIO}; }}
QLabel#marcaApp {{ background: {ACENTO}; color: {TEXTO_SOBRE_ACENTO}; border-radius: 8px;
                   font-weight: 700; font-size: 11pt; }}
QToolButton#chipEE {{ border-radius: 12px; padding: 4px 12px; font-size: 9pt;
                 border: 1px solid {BORDE_FUERTE}; color: {TEXTO_SECUNDARIO}; background: transparent; }}
QToolButton#chipEE::menu-indicator {{ image: none; width: 0px; }}
QToolButton#chipEE:hover {{ background: {SUPERFICIE_ALTA}; }}
QToolButton#chipEE[estado="ok"] {{ color: {ACENTO}; border-color: {ACENTO}; }}
QToolButton#chipEE[estado="pendiente"] {{ color: {ADVERTENCIA}; border-color: {ADVERTENCIA}; }}
QPushButton#avisoVersion {{ border-radius: 12px; padding: 4px 12px; font-size: 9pt; font-weight: 600;
                 border: 1px solid {ACENTO}; background: {ACENTO}; color: {TEXTO_SOBRE_ACENTO}; }}
QPushButton#avisoVersion:hover {{ background: {ACENTO_HOVER}; color: {TEXTO_SOBRE_ACENTO}; }}

/* ---- Columnas y tarjetas ---- */
QScrollArea#columnaForm {{ background: {FONDO}; border: none; }}
QScrollArea#columnaForm > QWidget > QWidget {{ background: {FONDO}; }}
QFrame#tarjeta {{ background: {SUPERFICIE}; border: 1px solid {BORDE}; border-radius: {RADIO + 2}px; }}
QFrame#tarjeta QLabel, QFrame#tarjeta QCheckBox {{ background: transparent; }}
QFrame#tarjeta QWidget#cuerpoTarjeta, QFrame#tarjeta QStackedWidget,
QFrame#tarjeta QStackedWidget > QWidget, QFrame#tarjeta QWidget#filaTransparente {{
    background: transparent; }}
QFrame#tarjeta QLabel#pasoNumero {{ background: {ACENTO}; color: {TEXTO_SOBRE_ACENTO}; border-radius: 11px;
                     font-weight: 700; font-size: 9pt; }}
QLabel#pasoTitulo {{ font-weight: 600; font-size: 11pt; color: {TEXTO}; }}
QLabel#tituloSeccion {{ font-weight: 600; font-size: 11pt; color: {TEXTO}; }}
QLabel[rol="secundario"] {{ color: {TEXTO_SECUNDARIO}; }}
QLabel[rol="ayuda"] {{ color: {TEXTO_SECUNDARIO}; font-size: 9pt; }}
QLabel[rol="descripcion"] {{ color: {TEXTO_SECUNDARIO}; font-size: 10pt; }}
QLabel[rol="subtitulo"] {{ color: {TEXTO}; font-weight: 600; }}
QFrame#panelVisor, QFrame#panelMapa {{ background: {SUPERFICIE}; border: 1px solid {BORDE};
                                       border-radius: {RADIO + 2}px; }}
QFrame#panelVisor QLabel, QFrame#panelMapa QLabel {{ background: transparent; }}
QSplitter::handle {{ background: {FONDO}; }}
QSplitter::handle:horizontal {{ width: 8px; }}

/* ---- Estados de mensajes (estimador, conteo, preview, diálogos) ---- */
QLabel[nivel="sin_area"], QLabel[nivel="ok"] {{ color: {TEXTO_SECUNDARIO}; }}
QLabel[nivel="aviso"] {{ color: {ADVERTENCIA}; }}
QLabel[nivel="alerta"] {{ color: {ERROR}; }}
QLabel[estado="error"] {{ color: {ERROR}; }}
QLabel[estado="ok"], QLabel[estado="trabajando"] {{ color: {TEXTO_SECUNDARIO}; }}

/* ---- Inputs ---- */
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox, QDateEdit {{
    background: {SUPERFICIE_ALTA}; color: {TEXTO}; border: 1px solid {BORDE_FUERTE};
    border-radius: {RADIO}px; padding: 4px 8px; min-height: 22px;
    selection-background-color: {ACENTO}; selection-color: {TEXTO_SOBRE_ACENTO};
}}
QComboBox:hover, QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QDateEdit:hover {{
    border-color: {BORDE_HOVER}; }}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus {{
    border-color: {ACENTO}; }}
QComboBox:disabled, QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled,
QDateEdit:disabled {{ color: {TEXTO_DESHABILITADO}; border-color: {BORDE}; }}
QComboBox::drop-down, QDateEdit::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow, QDateEdit::down-arrow {{ image: url({g["abajo"]}); width: 12px; height: 12px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button,
QDoubleSpinBox::down-button {{ border: none; background: transparent; width: 18px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({g["arriba"]}); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({g["abajo"]}); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{ background: {SUPERFICIE_ALTA}; color: {TEXTO};
    border: 1px solid {BORDE_FUERTE}; selection-background-color: {ACENTO};
    selection-color: {TEXTO_SOBRE_ACENTO}; outline: 0; }}
QCheckBox {{ spacing: 8px; color: {TEXTO}; }}
QCheckBox:disabled {{ color: {TEXTO_DESHABILITADO}; }}
QCheckBox::indicator, QListWidget::indicator {{ width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid {BORDE_HOVER}; background: {SUPERFICIE_ALTA}; }}
QCheckBox::indicator:hover, QListWidget::indicator:hover {{ border-color: {ACENTO}; }}
QCheckBox::indicator:checked, QListWidget::indicator:checked {{
    background: {ACENTO}; border-color: {ACENTO}; image: url({g["check"]}); }}
QCheckBox::indicator:disabled, QListWidget::indicator:disabled {{
    background: {SUPERFICIE}; border-color: {BORDE}; }}

/* ---- Lista "Sumar" y tablas (panel Exports, fallback de la serie) ---- */
QListWidget, QTableWidget, QTableView {{
    background: {SUPERFICIE_ALTA}; color: {TEXTO}; border: 1px solid {BORDE_FUERTE};
    border-radius: {RADIO}px; outline: 0; gridline-color: {BORDE};
    selection-background-color: {SELECCION}; selection-color: {TEXTO};
}}
QListWidget {{ padding: 4px; }}
QListWidget::item {{ padding: 5px 6px; border-radius: 4px; font-size: 10.5pt; }}
QListWidget::item:hover {{ background: {SUPERFICIE}; }}
QListWidget::item:selected {{ background: {SELECCION}; color: {TEXTO}; }}
QListWidget::item:disabled {{ color: {TEXTO_DESHABILITADO}; }}
QTableWidget::item {{ padding: 2px 6px; }}
QHeaderView::section {{ background: {SUPERFICIE}; color: {TEXTO_SECUNDARIO}; border: none;
    border-bottom: 1px solid {BORDE}; border-right: 1px solid {BORDE}; padding: 5px 8px;
    font-weight: 600; }}
QTableCornerButton::section {{ background: {SUPERFICIE}; border: none; }}

/* ---- Dock de Exports ---- */
QDockWidget {{ color: {TEXTO}; font-weight: 600; }}
QDockWidget::title {{ background: {SUPERFICIE}; padding: 6px 12px; border-top: 1px solid {BORDE};
                      text-align: left; }}
QDockWidget > QWidget {{ background: {FONDO}; }}

/* ---- Botones: secundario por default, primario por propiedad ---- */
QPushButton {{
    background: transparent; color: {TEXTO}; border: 1px solid {BORDE_FUERTE};
    border-radius: {RADIO}px; padding: 6px 14px; min-height: 20px;
}}
QPushButton:hover {{ border-color: {ACENTO}; color: {ACENTO_HOVER}; }}
QPushButton:pressed {{ background: {SUPERFICIE_ALTA}; }}
QPushButton:disabled {{ color: {TEXTO_DESHABILITADO}; border-color: {BORDE}; }}
QPushButton[variant="primario"] {{
    background: {ACENTO}; color: {TEXTO_SOBRE_ACENTO}; border: none;
    font-weight: 600; font-size: 11pt; min-height: 40px; padding: 0 18px;
}}
QPushButton[variant="primario"]:hover {{ background: {ACENTO_HOVER}; color: {TEXTO_SOBRE_ACENTO}; }}
QPushButton[variant="primario"]:pressed {{ background: {ACENTO_PRESIONADO}; }}
QPushButton[variant="primario"]:disabled {{ background: {ACENTO_DESHABILITADO};
    color: {TEXTO_ACENTO_DESHABILITADO}; }}
/* Primario chico (diálogos): mismo color, alto de botón normal */
QPushButton[variant="primario"][tamano="normal"] {{ font-size: 10pt; min-height: 20px;
    padding: 6px 18px; }}

/* Chips de los índices elegidos (ChipsIndices): el principal lleva borde de acento */
QPushButton[rol="chip"] {{
    background: {SELECCION}; color: {TEXTO}; border: 1px solid {BORDE_FUERTE};
    border-radius: 12px; padding: 4px 12px; min-height: 20px; font-size: 10pt; }}
QPushButton[rol="chip"][principal="true"] {{ border-color: {ACENTO}; }}
QPushButton[rol="chip"]:hover {{ border-color: {ERROR}; color: {TEXTO}; }}

/* Control segmentado JS | Python */
QPushButton[variant="segmento"] {{
    border-radius: 0; padding: 4px 14px; min-height: 18px; color: {TEXTO_SECUNDARIO};
    background: {SUPERFICIE_ALTA};
}}
QPushButton[variant="segmento"][posicion="izq"] {{
    border-top-left-radius: {RADIO}px; border-bottom-left-radius: {RADIO}px; border-right: none; }}
QPushButton[variant="segmento"][posicion="der"] {{
    border-top-right-radius: {RADIO}px; border-bottom-right-radius: {RADIO}px; }}
QPushButton[variant="segmento"]:checked {{
    background: {ACENTO}; color: {TEXTO_SOBRE_ACENTO}; border-color: {ACENTO}; font-weight: 600; }}

/* ---- Visor de script ---- */
QPlainTextEdit#codigo {{
    font-family: {", ".join(f'"{f}"' for f in FUENTES_MONO)};
    background: {FONDO}; color: {TEXTO}; border: 1px solid {BORDE}; border-radius: {RADIO}px;
    padding: 8px; selection-background-color: {SELECCION}; selection-color: {TEXTO};
}}

/* ---- Slider (opacidad del preview) ---- */
QSlider::groove:horizontal {{ height: 4px; background: {BORDE_FUERTE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACENTO}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {TEXTO}; width: 12px; height: 12px;
    margin: -5px 0; border-radius: 6px; }}
QSlider::handle:horizontal:hover {{ background: {ACENTO_HOVER}; }}

/* ---- Barra de progreso (serie temporal) ---- */
QProgressBar {{ background: {SUPERFICIE_ALTA}; border: 1px solid {BORDE_FUERTE};
    border-radius: {RADIO}px; color: {TEXTO}; text-align: center; min-height: 16px; }}
QProgressBar::chunk {{ background: {ACENTO}; border-radius: {RADIO - 1}px; }}

/* ---- Scrollbars finas ---- */
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle {{ background: {BORDE_FUERTE}; border-radius: 3px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: {BORDE_HOVER}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

/* ---- Barra de estado y diálogos ---- */
QStatusBar {{ background: {SUPERFICIE}; color: {TEXTO_SECUNDARIO}; border-top: 1px solid {BORDE}; }}
QStatusBar QLabel {{ color: {TEXTO_SECUNDARIO}; }}
QStatusBar::item {{ border: none; }}
QMessageBox, QDialog, QInputDialog {{ background: {SUPERFICIE}; }}
QDialog QLabel {{ background: transparent; }}
QCalendarWidget QWidget {{ alternate-background-color: {SUPERFICIE}; }}
QCalendarWidget QToolButton {{ color: {TEXTO}; background: transparent; padding: 4px 8px; }}
QCalendarWidget QToolButton:hover {{ background: {SUPERFICIE_ALTA}; border-radius: 4px; }}
QCalendarWidget QAbstractItemView:enabled {{ color: {TEXTO}; background: {SUPERFICIE_ALTA};
    selection-background-color: {ACENTO}; selection-color: {TEXTO_SOBRE_ACENTO}; }}
QCalendarWidget QAbstractItemView:disabled {{ color: {TEXTO_DESHABILITADO}; }}
"""


def aplicar_tema(app: QApplication) -> None:
    """Estilo Fusion + paleta oscura + QSS global + fuente de UI + ícono de la app."""
    app.setStyle("Fusion")
    app.setPalette(_paleta())
    app.setFont(QFont(FUENTE_UI, 10))
    app.setStyleSheet(_qss(_glifos()))
    app.setWindowIcon(icono_app())
