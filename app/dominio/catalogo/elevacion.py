"""Catálogo de elevación (DEM): fuentes y derivados de terreno. Sin Qt ni GEE.

Una receta con `fuente == "elevacion"` usa `sensor` = id de un DEM de `DEMS` e `indices` =
derivados de `DERIVADOS` (nombres de banda fijos). No pasa por el catálogo espectral."""
from __future__ import annotations

from dataclasses import dataclass

FUENTE_ESPECTRAL = "espectral"
FUENTE_ELEVACION = "elevacion"
FUENTES: tuple[str, ...] = (FUENTE_ESPECTRAL, FUENTE_ELEVACION)

ESCALA_DEFECTO = 30                 # m: resolución nativa de GLO-30 y SRTM


@dataclass(frozen=True)
class Dem:
    id: str                         # id corto que viaja en Receta.sensor
    rotulo: str                     # texto para la UI
    id_gee: str                     # asset en GEE
    es_coleccion: bool              # True: ImageCollection de tiles (mosaico); False: Image
    banda: str                      # banda de elevación en el asset
    escala_m: int


DEMS: dict[str, Dem] = {
    "GLO30": Dem("GLO30", "Copernicus GLO-30 (30 m)", "COPERNICUS/DEM/GLO30_2024_1", True, "DEM", 30),
    "SRTM": Dem("SRTM", "SRTM (30 m)", "USGS/SRTMGL1_003", False, "elevation", 30),
}
DEM_DEFECTO = "GLO30"

# Derivado (nombre de banda en español) -> (rótulo UI, nombre de banda de ee.Terrain.products).
DERIVADOS: dict[str, tuple[str, str]] = {
    "elevacion": ("Elevación (m)", "elevation"),
    "pendiente": ("Pendiente (°)", "slope"),
    "orientacion": ("Orientación (°)", "aspect"),
    "sombreado": ("Sombreado", "hillshade"),
}
BANDAS_TERRAIN: tuple[str, ...] = tuple(v[1] for v in DERIVADOS.values())
BANDAS_DERIVADOS: tuple[str, ...] = tuple(DERIVADOS)


# Por debajo de esta pendiente (grados) la orientación no está definida (zona plana: ee.Terrain da 0°,
# que sería "norte"): el píxel queda sin dato. Umbral de uso común; asignación del proyecto.
PENDIENTE_MIN_ORIENTACION = 2


def es_elevacion(fuente: str) -> bool:
    return fuente == FUENTE_ELEVACION


def listar_dems() -> list[Dem]:
    return list(DEMS.values())


def rotulo_derivado(nombre: str) -> str:
    return DERIVADOS[nombre][0]


def validar_dem(sensor: str) -> Dem:
    if sensor not in DEMS:
        raise ValueError(f"DEM desconocido: {sensor!r} (opciones: {', '.join(DEMS)}).")
    return DEMS[sensor]


def validar_derivados(indices) -> None:
    invalidos = [i for i in indices if i not in DERIVADOS]
    if invalidos:
        raise ValueError(
            f"Derivados de elevación desconocidos: {', '.join(map(str, invalidos))} "
            f"(opciones: {', '.join(DERIVADOS)}).")
