"""Une los GeoTIFF que GEE baja por período en UN solo .tif multibanda, sin GDAL ni rasterio.

La serie se baja de a un período (todo junto revienta la memoria de GEE), pero el usuario pidió un
stack. Todos los .tif salen del mismo pedido (misma zona, escala, CRS): misma grilla, mismos tiles,
misma compresión. Entonces se copian los tiles comprimidos tal cual a un TIFF con
PlanarConfiguration=2 (cada banda es un plano de tiles). Con varias bandas GEE las manda intercaladas
por píxel (PlanarConfiguration=1): ahí cada tile se descomprime, se separa por banda y se vuelve a
comprimir, sin pérdida. Si algo no calza (grilla distinta, strips, orden de bytes, compresión que no
es deflate), `ApilarNoPosible` y quedan los sueltos.
"""
import math
import struct
import zlib
from dataclasses import dataclass
from xml.sax.saxutils import escape

import numpy as np

_TAM_TIPO = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 16: 8, 17: 8, 18: 8}
_DEFLATE = (8, 32946)      # las dos etiquetas de zlib
_FMT_ENTERO = {3: "H", 4: "I", 16: "Q"}

ANCHO, ALTO, BITS, COMPRESION, SPP = 256, 257, 258, 259, 277
PLANAR, PREDICTOR, TILE_W, TILE_H, TILE_OFF, TILE_BYTES = 284, 317, 322, 323, 324, 325
STRIP_OFF, EXTRA, SAMPLE_FMT, GDAL_METADATA, GDAL_NODATA = 273, 338, 339, 42112, 42113
# Tags que se reescriben; el resto (georreferencia, nodata, etc.) se copia del primer archivo.
_REESCRITOS = {BITS, SPP, PLANAR, TILE_OFF, TILE_BYTES, SAMPLE_FMT, EXTRA, GDAL_METADATA}
# Tienen que ser iguales en todos los archivos para poder mezclar sus tiles.
_GRILLA = (ANCHO, ALTO, TILE_W, TILE_H, COMPRESION, PREDICTOR, 33550, 33922, 34264, 34735, 34736,
           34737, GDAL_NODATA)


class ApilarNoPosible(ValueError):
    pass


@dataclass
class _Tif:
    datos: bytes
    e: str              # "<" (II) o ">" (MM): GEE escribe big-endian; los tiles dependen de esto
    tags: dict          # tag -> (tipo, cantidad, bytes crudos del valor)

    def enteros(self, tag, defecto=None):
        if tag not in self.tags:
            return defecto
        tipo, n, crudo = self.tags[tag]
        if tipo not in _FMT_ENTERO:
            raise ApilarNoPosible(f"tag {tag} con tipo {tipo} inesperado")
        return list(struct.unpack(f"{self.e}{n}{_FMT_ENTERO[tipo]}", crudo))

    def entero(self, tag, defecto=None):
        v = self.enteros(tag)
        return v[0] if v else defecto


def _leer(ruta: str) -> _Tif:
    with open(ruta, "rb") as f:
        datos = f.read()
    e = {b"II*\x00": "<", b"MM\x00*": ">"}.get(datos[:4])
    if e is None:
        raise ApilarNoPosible(f"{ruta}: no es un TIFF clásico")
    (ifd,) = struct.unpack_from(f"{e}I", datos, 4)
    (n,) = struct.unpack_from(f"{e}H", datos, ifd)
    tags = {}
    for k in range(n):
        tag, tipo, cant, valor = struct.unpack_from(f"{e}HHI4s", datos, ifd + 2 + 12 * k)
        largo = _TAM_TIPO.get(tipo, 1) * cant
        if largo <= 4:
            crudo = valor[:largo]
        else:
            (off,) = struct.unpack(f"{e}I", valor)
            crudo = datos[off:off + largo]
        tags[tag] = (tipo, cant, crudo)
    return _Tif(datos, e, tags)


def _bandas_de(t: _Tif) -> int:
    spp = t.entero(SPP, 1)
    if STRIP_OFF in t.tags or TILE_OFF not in t.tags:
        raise ApilarNoPosible("el TIFF no está en tiles")
    return spp


def _planos(t: _Tif, por_banda: int) -> list[list[bytes]]:
    """Tiles (comprimidos) de cada banda. Las bandas intercaladas por píxel se separan."""
    spp = _bandas_de(t)
    tiles = [t.datos[o:o + n] for o, n in zip(t.enteros(TILE_OFF), t.enteros(TILE_BYTES))]
    intercalado = spp > 1 and t.entero(PLANAR, 1) == 1
    if len(tiles) != por_banda * (1 if intercalado else spp):
        raise ApilarNoPosible(f"cantidad de tiles inesperada ({len(tiles)})")
    if not intercalado:
        return [tiles[b * por_banda:(b + 1) * por_banda] for b in range(spp)]
    compresion, bits = t.entero(COMPRESION, 1), t.entero(BITS)
    if compresion not in _DEFLATE + (1,) or t.entero(PREDICTOR, 1) != 1 or bits % 8:
        raise ApilarNoPosible("bandas intercaladas por píxel con una compresión que no se sabe separar "
                              f"(compresión {compresion}, predictor {t.entero(PREDICTOR, 1)}, {bits} bits)")
    largo = t.entero(TILE_W) * t.entero(TILE_H) * spp * bits // 8
    planos = [[] for _ in range(spp)]
    for tile in tiles:
        try:
            crudo = zlib.decompress(tile) if compresion in _DEFLATE else tile
        except zlib.error as err:
            raise ApilarNoPosible(f"tile dañado ({err})") from err
        if len(crudo) != largo:
            raise ApilarNoPosible(f"tile de {len(crudo)} bytes, se esperaban {largo}")
        pixeles = np.frombuffer(crudo, np.uint8).reshape(-1, spp, bits // 8)
        for b in range(spp):
            banda = pixeles[:, b].tobytes()
            planos[b].append(zlib.compress(banda) if compresion in _DEFLATE else banda)
    return planos


def _metadata_gdal(nombres) -> bytes:
    items = "".join(f'<Item name="DESCRIPTION" sample="{i}" role="description">{escape(n)}</Item>'
                    for i, n in enumerate(nombres))
    return f"<GDALMetadata>{items}</GDALMetadata>\x00".encode()


def apilar_tifs(rutas: list[str], ruta_salida: str, nombres: list[str],
                orden: list[tuple[int, int]] | None = None) -> str:
    """Escribe `ruta_salida` con las bandas de `rutas`. `orden` = [(archivo, banda), ...] (por defecto,
    todas en el orden en que vienen); `nombres` = descripción de cada banda de salida."""
    tifs = [_leer(r) for r in rutas]
    base = tifs[0]
    e = base.e
    for r, t in zip(rutas[1:], tifs[1:]):
        if t.e != e:
            raise ApilarNoPosible(f"{r}: orden de bytes distinto")
        for tag in _GRILLA:
            if t.tags.get(tag) != base.tags.get(tag):
                raise ApilarNoPosible(f"{r}: la grilla no coincide (tag {tag})")
    spp = [_bandas_de(t) for t in tifs]
    bits, fmt = base.entero(BITS), base.entero(SAMPLE_FMT, 1)
    for t in tifs:
        if set(t.enteros(BITS)) != {bits} or set(t.enteros(SAMPLE_FMT, [1])) != {fmt}:
            raise ApilarNoPosible("las bandas no son todas del mismo tipo de dato")
    if orden is None:
        orden = [(i, b) for i, s in enumerate(spp) for b in range(s)]
    if len(nombres) != len(orden):
        raise ApilarNoPosible(f"{len(nombres)} nombres para {len(orden)} bandas")

    por_banda = (math.ceil(base.entero(ANCHO) / base.entero(TILE_W))
                 * math.ceil(base.entero(ALTO) / base.entero(TILE_H)))
    planos = [_planos(t, por_banda) for t in tifs]
    tiles = [tile for i, b in orden for tile in planos[i][b]]   # comprimidos, banda por banda

    nb = len(orden)
    tags = {t: v for t, v in base.tags.items() if t not in _REESCRITOS}
    tags[BITS] = (3, nb, struct.pack(f"{e}{nb}H", *[bits] * nb))
    tags[SAMPLE_FMT] = (3, nb, struct.pack(f"{e}{nb}H", *[fmt] * nb))
    tags[SPP] = (3, 1, struct.pack(f"{e}H", nb))
    tags[PLANAR] = (3, 1, struct.pack(f"{e}H", 2))
    if nb > 1:   # gris + (nb-1) bandas extra "sin especificar", como lo escribe GDAL
        tags[EXTRA] = (3, nb - 1, struct.pack(f"{e}{nb - 1}H", *[0] * (nb - 1)))
    meta = _metadata_gdal(nombres)
    tags[GDAL_METADATA] = (2, len(meta), meta)
    tags[TILE_BYTES] = (4, len(tiles), struct.pack(f"{e}{len(tiles)}I", *map(len, tiles)))
    tags[TILE_OFF] = (4, len(tiles), b"\x00" * 4 * len(tiles))   # se completa abajo

    orden_tags = sorted(tags)
    ifd_off = 8
    fuera = ifd_off + 2 + 12 * len(orden_tags) + 4          # datos de tags que no entran en 4 bytes
    pos, ubic = fuera, {}
    for t in orden_tags:
        if len(tags[t][2]) > 4:
            ubic[t] = pos
            pos += len(tags[t][2]) + (len(tags[t][2]) & 1)   # alineado a palabra
    offs_tiles, p = [], pos
    for tile in tiles:
        offs_tiles.append(p)
        p += len(tile)
    tags[TILE_OFF] = (4, len(tiles), struct.pack(f"{e}{len(tiles)}I", *offs_tiles))
    if p >= 2 ** 32:
        raise ApilarNoPosible("el stack supera 4 GB")

    with open(ruta_salida, "wb") as f:
        f.write((b"II*\x00" if e == "<" else b"MM\x00*") + struct.pack(f"{e}I", ifd_off))
        f.write(struct.pack(f"{e}H", len(orden_tags)))
        for t in orden_tags:
            tipo, cant, crudo = tags[t]
            valor = struct.pack(f"{e}I", ubic[t]) if t in ubic else crudo.ljust(4, b"\x00")
            f.write(struct.pack(f"{e}HHI", t, tipo, cant) + valor)
        f.write(struct.pack(f"{e}I", 0))
        for t in orden_tags:
            if t in ubic:
                crudo = tags[t][2]
                f.write(crudo + b"\x00" * (len(crudo) & 1))
        for tile in tiles:
            f.write(tile)
    return ruta_salida
