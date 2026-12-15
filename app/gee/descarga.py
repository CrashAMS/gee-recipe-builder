"""Descarga directa .tif a disco con earthengine-api puro — F2 [DEC-F2]."""
import io
import os
import zipfile

import ee
import requests

from .errores import clasificar_error


def extraer_tif_de_zip(contenido_zip: bytes, ruta_destino: str) -> str:
    """Extrae el .tif de un ZIPPED_GEO_TIFF de GEE al `ruta_destino`."""
    with zipfile.ZipFile(io.BytesIO(contenido_zip)) as zf:
        tifs = [n for n in zf.namelist() if n.lower().endswith((".tif", ".tiff"))]
        if not tifs:
            raise ValueError(
                f"El ZIP de GEE no contiene ningún .tif (contenido: {zf.namelist()})"
            )
        if len(tifs) > 1:
            raise ValueError(
                f"El ZIP de GEE trae {len(tifs)} .tif ({tifs}): se esperaba un único GeoTIFF "
                "multibanda (¿falta filePerBand=False?)"
            )
        datos = zf.read(tifs[0])
    with open(ruta_destino, "wb") as f:
        f.write(datos)
    return ruta_destino


def _banda_de_entrada(nombre: str, bandas) -> str:
    """Banda a la que corresponde una entrada del ZIP (`<id>.<banda>.tif`): la banda conocida con la que
    termina el nombre; si no hay lista, lo que va entre el último punto y la extensión."""
    base = os.path.splitext(os.path.basename(nombre))[0]
    for b in sorted(bandas or (), key=len, reverse=True):
        if base == b or base.endswith("." + b):
            return b
    return base.rsplit(".", 1)[-1]


def extraer_tifs_de_zip(contenido_zip: bytes, ruta_destino: str, bandas=None) -> list[str]:
    """Extrae TODOS los .tif de un ZIPPED_GEO_TIFF con `filePerBand=True` a una carpeta: la `ruta_destino`
    sin la extensión `.tif`. Cada archivo se llama `<nombre base>_<banda>.tif`."""
    carpeta, base = os.path.splitext(ruta_destino)[0], os.path.splitext(os.path.basename(ruta_destino))[0]
    with zipfile.ZipFile(io.BytesIO(contenido_zip)) as zf:
        tifs = [n for n in zf.namelist() if n.lower().endswith((".tif", ".tiff"))]
        if not tifs:
            raise ValueError(f"El ZIP de GEE no contiene ningún .tif (contenido: {zf.namelist()})")
        os.makedirs(carpeta, exist_ok=True)
        rutas, usados = [], set()
        for n in tifs:
            banda = _banda_de_entrada(n, bandas)
            nombre = f"{base}_{banda}"
            if nombre in usados:               # dos entradas que dan la misma banda: no pisar
                nombre = f"{nombre}_{len(usados) + 1}"
            usados.add(nombre)
            ruta = os.path.join(carpeta, nombre + ".tif")
            with open(ruta, "wb") as f:
                f.write(zf.read(n))
            rutas.append(ruta)
    return rutas


def descargar_imagen(imagen: "ee.Image", region, scale, crs, ruta_destino, timeout=300,
                     archivos: str = "stack", bandas=None) -> str:
    """Genera la URL de descarga, baja el ZIP y extrae el .tif. Los errores de
    límite (cómputo / 32MB) surgen en getDownloadURL y se clasifican [HALLAZGO-1.1].
    `archivos="separados"`: `filePerBand=True` y un .tif por banda en una carpeta (devuelve la carpeta)."""
    separados = archivos == "separados"
    # stack: N índices = UN .tif multibanda; separados: GEE arma un .tif por banda. Ojo: con
    # format="ZIPPED_GEO_TIFF" GEE ignora filePerBand=True y devuelve un solo .tif (verificado en vivo
    # 2026-12-15); por banda hay que pedir ZIPPED_GEO_TIFF_PER_BAND (entradas `<name>.<banda>.tif`).
    params = {"scale": scale, "region": region, "crs": crs,
              "format": "ZIPPED_GEO_TIFF_PER_BAND" if separados else "ZIPPED_GEO_TIFF",
              "filePerBand": separados}
    try:
        url = imagen.getDownloadURL(params)
    except ee.EEException as exc:
        raise clasificar_error(exc) from exc
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    if separados:
        extraer_tifs_de_zip(resp.content, ruta_destino, bandas)
        return os.path.splitext(ruta_destino)[0]
    return extraer_tif_de_zip(resp.content, ruta_destino)
