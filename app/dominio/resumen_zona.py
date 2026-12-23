"""Cómo se resume la zona en un solo valor por período (serie temporal). Sin Qt ni GEE.

Es una decisión aparte de la composición: la composición combina las FECHAS de cada píxel; el resumen,
los PÍXELES de la zona. La media cuenta cada superficie por lo que ocupa; la mediana da el píxel típico.
"""
from __future__ import annotations

MEDIA, MEDIANA = "mean", "median"
RESUMENES: tuple[str, ...] = (MEDIA, MEDIANA)      # el valor es también el sufijo de columna (`NDVI_mean`)
ETIQUETAS: dict[str, str] = {MEDIA: "Media", MEDIANA: "Mediana"}

# Con muchos píxeles, ee.Reducer.median sale de un histograma: con el ancho de intervalo por defecto
# es demasiado gruesa para índices de -1 a 1. Así el error es de ~0,0005 o menos en ese rango.
MEDIANA_BUCKETS = 4096
MEDIANA_ANCHO_MIN = 0.0001


def reducer_js(resumen: str) -> str:
    if resumen == MEDIANA:
        return f"ee.Reducer.median({{maxBuckets: {MEDIANA_BUCKETS}, minBucketWidth: {MEDIANA_ANCHO_MIN}}})"
    return "ee.Reducer.mean()"


def reducer_py(resumen: str) -> str:
    if resumen == MEDIANA:
        return f"ee.Reducer.median(maxBuckets={MEDIANA_BUCKETS}, minBucketWidth={MEDIANA_ANCHO_MIN})"
    return "ee.Reducer.mean()"
