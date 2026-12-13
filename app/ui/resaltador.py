"""Resaltado de sintaxis liviano para el visor de script (portado de la versión local).

Un solo juego de reglas sirve para los dos dialectos (JS y Python): keywords de
ambos, strings, números, comentarios de línea (`//` y `#`) y llamadas a la API de
Earth Engine (`ee.*`, `Map.*`, `Export.*`). Sin dependencias nuevas.
"""
from __future__ import annotations

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

from app.ui import tema

_KEYWORDS = (
    # JavaScript
    "var let const function return if else for while new true false null "
    "require this typeof "
    # Python
    "import from as def None True False and or not in lambda class with try except"
).split()


def _formato(color: str, negrita: bool = False, cursiva: bool = False) -> QTextCharFormat:
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if negrita:
        f.setFontWeight(QFont.Weight.DemiBold)
    if cursiva:
        f.setFontItalic(True)
    return f


class ResaltadorScript(QSyntaxHighlighter):
    def __init__(self, documento) -> None:
        super().__init__(documento)
        s = tema.SINTAXIS
        self._reglas: list[tuple[QRegularExpression, QTextCharFormat]] = [
            (QRegularExpression(r"\b(?:ee|Map|Export|spectral)\.[A-Za-z_][\w.]*"),
             _formato(s["api"])),
            (QRegularExpression(r"\b(?:" + "|".join(_KEYWORDS) + r")\b"),
             _formato(s["keyword"], negrita=True)),
            (QRegularExpression(r"\b\d+(?:\.\d+)?(?:e[+-]?\d+)?\b"), _formato(s["numero"])),
        ]
        # Strings y comentarios se aplican al final: pisan cualquier regla previa
        # (un número o keyword dentro de un string no se colorea como tal).
        self._fmt_string = _formato(s["string"])
        self._re_string = QRegularExpression(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")
        self._fmt_comentario = _formato(s["comentario"], cursiva=True)
        self._re_comentario = QRegularExpression(r"//|#")

    def highlightBlock(self, texto: str) -> None:  # noqa: N802 — API de Qt
        for regex, fmt in self._reglas:
            it = regex.globalMatch(texto)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(), m.capturedLength(), fmt)
        rangos_string: list[tuple[int, int]] = []
        it = self._re_string.globalMatch(texto)
        while it.hasNext():
            m = it.next()
            self.setFormat(m.capturedStart(), m.capturedLength(), self._fmt_string)
            rangos_string.append((m.capturedStart(), m.capturedEnd()))
        # Comentario: el primer `//` o `#` que NO esté dentro de un string.
        it = self._re_comentario.globalMatch(texto)
        while it.hasNext():
            m = it.next()
            ini = m.capturedStart()
            if any(a <= ini < b for a, b in rangos_string):
                continue
            self.setFormat(ini, len(texto) - ini, self._fmt_comentario)
            break
