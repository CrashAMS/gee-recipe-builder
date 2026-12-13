"""Estimador puro de tamaño de descarga (pre-aviso 'excede -> ofrecé Drive'). Consumido por F2."""
from __future__ import annotations
import math
from dataclasses import dataclass

LIMITE_BYTES = 33554432        # 32 MiB - tope de getDownloadURL
LIMITE_LADO_PX = 10000         # tope de píxeles por lado
BYTES_POR_DTYPE = {"int8": 1, "uint8": 1, "int16": 2, "uint16": 2,
                    "int32": 4, "uint32": 4, "float32": 4, "float64": 8}


@dataclass(frozen=True)
class EstimacionDescarga:
    ancho_px: int
    alto_px: int
    n_bandas: int
    bytes_estimados: int
    excede_bytes: bool
    excede_lado: bool

    @property
    def excede(self) -> bool:
        return self.excede_bytes or self.excede_lado

    @property
    def motivo(self) -> str:
        """Causa accionable para el mensaje de aviso ('excede -> ofrecé Drive'),
        uniforme para que F2/F4 no tengan que re-derivar el porqué a mano."""
        if self.excede_bytes and self.excede_lado:
            return "excede_bytes_y_lado"
        if self.excede_bytes:
            return "excede_bytes"
        if self.excede_lado:
            return "excede_lado"
        return "ok"


def estimar_tamano_descarga(bbox_lonlat: tuple[float, float, float, float],
                             escala_m: float, n_bandas: int,
                             dtype: str = "float32") -> EstimacionDescarga:
    """bbox=(minx,miny,maxx,maxy) en lon/lat. Aproxima m/grado a la latitud media
    (conservador para el aviso; la grilla exacta de GEE depende del CRS)."""
    minx, miny, maxx, maxy = bbox_lonlat
    lat_media = (miny + maxy) / 2.0
    m_por_grado_lat = 111320.0
    m_por_grado_lon = 111320.0 * math.cos(math.radians(lat_media))
    ancho_m = abs(maxx - minx) * m_por_grado_lon
    alto_m = abs(maxy - miny) * m_por_grado_lat
    ancho_px = math.ceil(ancho_m / escala_m)
    alto_px = math.ceil(alto_m / escala_m)
    bytes_est = ancho_px * alto_px * n_bandas * BYTES_POR_DTYPE[dtype]
    return EstimacionDescarga(
        ancho_px, alto_px, n_bandas, bytes_est,
        excede_bytes=bytes_est > LIMITE_BYTES,
        excede_lado=max(ancho_px, alto_px) > LIMITE_LADO_PX)


def texto_estimacion(est: EstimacionDescarga, descarga_directa: bool) -> str:
    """Texto de la etiqueta en vivo: '≈ W×H px, N MB' (+ aviso solo con descarga directa)."""
    mb = est.bytes_estimados / (1024 * 1024)
    txt = f"≈ {est.ancho_px}×{est.alto_px} px, {mb:.1f} MB"
    if est.excede and descarga_directa:
        txt += " — excede la descarga directa, usá Drive"
    return txt


NIVEL_SIN_AREA = "sin_area"
NIVEL_OK = "ok"
NIVEL_AVISO = "aviso"      # excede la descarga directa por UNA de las dos causas
NIVEL_ALERTA = "alerta"    # excede por las dos

_MB = LIMITE_BYTES // (1024 * 1024)
_RAZON_POR_MOTIVO = {
    "excede_bytes": f"supera {_MB} MB",
    "excede_lado": f"supera {LIMITE_LADO_PX} px por lado",
    "excede_bytes_y_lado": f"supera {_MB} MB y {LIMITE_LADO_PX} px por lado",
}


@dataclass(frozen=True)
class AvisoTamano:
    """Texto listo para mostrar + nivel semántico. El nivel NO es un color: la capa
    UI decide cómo se pinta (dominio puro, sin Qt)."""
    nivel: str
    texto: str


def aviso_de_tamano(bbox_lonlat: tuple[float, float, float, float] | None,
                    escala_m: float, n_bandas: int = 1, *,
                    descarga_directa: bool = True,
                    dtype: str = "float32") -> AvisoTamano:
    """Aviso vivo de tamaño para el formulario.

    - bbox None o degenerado (punto/línea) -> '—  ·  sin área', sin estimar.
    - `n_bandas` = cantidad de índices de la receta (una banda por índice).
    - Con `descarga_directa=False` (salida a Drive) el exceso no es un problema:
      se informa la medida con nivel ok y sin recomendación."""
    if bbox_lonlat is None:
        return AvisoTamano(NIVEL_SIN_AREA, "—  ·  sin área")
    minx, miny, maxx, maxy = bbox_lonlat
    if minx == maxx or miny == maxy:
        return AvisoTamano(NIVEL_SIN_AREA, "—  ·  sin área (la zona es un punto o una línea)")
    est = estimar_tamano_descarga(bbox_lonlat, escala_m, n_bandas, dtype)
    mb = est.bytes_estimados / (1024 * 1024)
    bandas = "1 banda" if n_bandas == 1 else f"{n_bandas} bandas"
    medida = f"≈ {est.ancho_px} × {est.alto_px} px  ·  {bandas}  ·  ~{mb:.1f} MB"
    if not descarga_directa:
        return AvisoTamano(NIVEL_OK, medida)
    if not est.excede:
        return AvisoTamano(NIVEL_OK, f"{medida} — entra por descarga directa")
    nivel = NIVEL_ALERTA if est.motivo == "excede_bytes_y_lado" else NIVEL_AVISO
    return AvisoTamano(
        nivel,
        f"{medida} — excede la descarga directa ({_RAZON_POR_MOTIVO[est.motivo]}). "
        "Conviene exportar a Drive.")
