"""CSV de la serie temporal (F8) y escritor único de CSV del producto (F9 lo reusa).

`filas_a_texto(encabezado, filas)` es el formateador genérico (por defecto coma y punto
decimal, `None` -> celda vacía); `filas_a_csv(filas, indices)` arma el de la serie para el Excel
en castellano (separador `;` y coma decimal) con columnas `periodo_inicio, periodo_fin,
<indice>_mean... (o `_median`, según el resumen de la zona), n_escenas, pct_zona_con_dato`: `n_escenas` = escenas que tocan la zona ANTES
de la máscara de nubes; `pct_zona_con_dato` = % de píxeles de la zona con dato válido tras la
máscara (un mes con 5 % no representa a toda la zona).
`escribir_csv(ruta, texto)` escribe con BOM (`utf-8-sig`, Excel lo abre bien con los acentos).
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence

from app.dominio.resumen_zona import MEDIA


@dataclass(frozen=True)
class FilaSerie:
    """Un período de la serie: valor de la zona (media o mediana) por índice (`None` = sin imágenes / sin dato)."""
    periodo_inicio: str
    periodo_fin: str
    n_imagenes: int                       # escenas en la zona, antes de la máscara de nubes
    medias: dict = field(default_factory=dict)   # {indice: float | None}
    pct_zona_con_dato: float | None = None       # 0-100; None = no calculado / sin escenas


def columna_valor(indice: str, resumen: str = MEDIA) -> str:
    return f"{indice}_{resumen}"


def encabezado_serie(indices: Sequence[str], resumen: str = MEDIA) -> list[str]:
    return ["periodo_inicio", "periodo_fin", *(columna_valor(i, resumen) for i in indices), "n_escenas", "pct_zona_con_dato"]


def _celda(v, decimal: str = ".") -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return repr(v).replace(".", decimal)   # separador fijo (independiente del locale)
    return str(v)


def filas_a_texto(encabezado: Sequence[str], filas: Iterable[Sequence],
                  delimitador: str = ",", decimal: str = ".") -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delimitador, lineterminator="\r\n")
    w.writerow(list(encabezado))
    for fila in filas:
        w.writerow([_celda(v, decimal) for v in fila])
    return buf.getvalue()


def filas_a_csv(filas: Iterable[FilaSerie], indices: Sequence[str], resumen: str = MEDIA) -> str:
    """CSV para Excel en castellano: `;` como separador y coma decimal."""
    return filas_a_texto(
        encabezado_serie(indices, resumen),
        ([f.periodo_inicio, f.periodo_fin, *(f.medias.get(i) for i in indices), f.n_imagenes,
          f.pct_zona_con_dato] for f in filas),
        delimitador=";", decimal=",")


def escribir_csv(ruta: str | Path, texto: str) -> None:
    """Único escritor de CSV del producto: utf-8 con BOM, sin traducir saltos."""
    with open(ruta, "w", encoding="utf-8-sig", newline="") as fh:
        fh.write(texto)
