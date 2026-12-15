"""Qué imágenes entrega una receta y cómo: bandas de salida, nombres de las bandas de la serie
(`<INDICE>_<etiqueta>`), nombres de archivo por banda y avisos de tamaño. Dominio puro: sin Qt ni GEE."""
from __future__ import annotations

from app.dominio.estimador import (
    NIVEL_ALERTA, NIVEL_AVISO, NIVEL_OK, NIVEL_SIN_AREA, AvisoTamano, estimar_tamano_descarga)
from app.dominio.periodos import periodos
from app.dominio.receta import ARCHIVOS, Producto, Receta, Salida, bandas_comparacion

ETIQUETAS_ARCHIVOS = (("Un solo GeoTIFF multibanda (stack)", "stack"), ("Un GeoTIFF por banda", "separados"))
TOOLTIP_ARCHIVOS = ("Stack: un solo archivo con todas las bandas; en QGIS se abre una vez y se elige la banda "
                    "en Simbología. Un GeoTIFF por banda: un archivo por cada banda.")
UMBRAL_BANDAS_PESADO = 100          # D4: por encima se avisa (no se bloquea)
TEXTO_MUY_GRANDE = "Muy grande para descarga directa: usá Google Drive"


def etiqueta_periodo(inicio: str, periodo: str) -> str:
    """Etiqueta corta del período según su tipo: anual `2014`, mensual `2014-03`, otros `2014-03-01`."""
    if periodo == "anual":
        return inicio[:4]
    if periodo == "mensual":
        return inicio[:7]
    return inicio[:10]


def bandas_serie(indices, lista_periodos, periodo: str) -> list[str]:
    """Una banda por índice x período, agrupadas por índice: `NDVI_2014`, `NDVI_2015`, `EVI_2014`..."""
    etiquetas = [etiqueta_periodo(ini, periodo) for ini, _ in lista_periodos]
    return [f"{i}_{e}" for i in indices for e in etiquetas]


def bandas_receta(r: Receta) -> list[str]:
    """Bandas de la imagen que entrega la receta (serie: solo con `imagenes_serie`)."""
    if r.producto is Producto.COMPARACION:
        return bandas_comparacion(r.indices)
    if r.producto is Producto.SERIE_TEMPORAL:
        if not r.imagenes_serie:
            return []
        return bandas_serie(r.indices, periodos(r.fecha_inicio, r.fecha_fin, r.periodo), r.periodo)
    if r.producto is Producto.TABLA_POLIGONOS:
        return []
    return list(r.indices)


def nombre_archivo_banda(base: str, banda: str) -> str:
    """`<base>_<banda>` (sin extensión): nombre de cada archivo cuando se entrega una banda por archivo."""
    return f"{base}_{banda}"


def aviso_bandas(n_bandas: int) -> str:
    """D4: aviso (no bloquea) cuando el archivo tendría más de 100 bandas; '' si no hace falta."""
    if n_bandas > UMBRAL_BANDAS_PESADO:
        return f"Son {n_bandas} bandas: el archivo puede ser pesado"
    return ""


def aviso_tamano_imagenes_serie(bbox, escala_m: float, n_bandas: int, salida: Salida) -> AvisoTamano:
    """Aviso vivo de tamaño de las imágenes de la serie. Con descarga directa que pasaría del límite
    (~32 MB o 10000 px por lado; estimación píxeles x bandas x 4 bytes) avisa que use Drive; con Drive
    solo informa la medida. No bloquea."""
    if bbox is None or bbox[0] == bbox[2] or bbox[1] == bbox[3]:
        return AvisoTamano(NIVEL_SIN_AREA, "—  ·  sin área (la zona es un punto o una línea)")
    est = estimar_tamano_descarga(bbox, escala_m, n_bandas, "float32")
    mb = est.bytes_estimados / (1024 * 1024)
    medida = f"≈ {est.ancho_px} × {est.alto_px} px  ·  {n_bandas} bandas  ·  ~{mb:.1f} MB"
    if salida is Salida.DESCARGA and est.excede:
        nivel = NIVEL_ALERTA if est.motivo == "excede_bytes_y_lado" else NIVEL_AVISO
        return AvisoTamano(nivel, f"{medida} — {TEXTO_MUY_GRANDE}")
    return AvisoTamano(NIVEL_OK, medida)


__all__ = ["ARCHIVOS", "ETIQUETAS_ARCHIVOS", "TOOLTIP_ARCHIVOS", "bandas_serie", "bandas_receta",
           "etiqueta_periodo", "nombre_archivo_banda", "aviso_bandas", "aviso_tamano_imagenes_serie"]
