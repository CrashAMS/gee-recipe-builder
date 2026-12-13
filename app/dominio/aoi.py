"""FuenteAOI — normaliza entradas heterogéneas a un GeoJSON geometry dict (EPSG:4326).

Nunca devuelve `ee.Geometry` (objeto de servidor) — eso rompería la pureza del
dominio. Es exactamente lo que `ee.Geometry(dict)` consume aguas abajo en F2/F3b."""
from __future__ import annotations
import datetime as dt
import json
import math
from pathlib import Path

import geopandas as gpd
from shapely.geometry import box, shape, mapping
from shapely.ops import unary_union

from app.dominio.errores import FuenteAOIError

CRS_SALIDA = "EPSG:4326"


def desde_bbox(minx: float, miny: float, maxx: float, maxy: float) -> dict:
    """bbox lon/lat -> Polygon dict (anillo cerrado, [lon,lat], lo hace shapely)."""
    return mapping(box(minx, miny, maxx, maxy))


# Fragmentos que identifican al único CRS aceptable (lon/lat WGS84) en las dos
# formas históricas de la clave `crs` de GeoJSON 2008: `EPSG::4326` y `OGC:1.3:CRS84`.
_CRS_ACEPTADOS = ("4326", "CRS84")


def _validar_crs(gj: dict) -> None:
    """GeoJSON 2008 permitía declarar `crs`; RFC 7946 la eliminó y fijó lon/lat WGS84.
    Si viene declarada y NO es 4326/CRS84, la geometría no está en lon/lat y
    reproyectarla no es responsabilidad de esta función -> error claro y temprano."""
    crs = gj.get("crs")
    if crs is None:
        return
    if not any(acep in json.dumps(crs).upper() for acep in _CRS_ACEPTADOS):
        raise FuenteAOIError(
            "La zona usa un sistema de coordenadas (CRS) que no es latitud/longitud "
            "(EPSG:4326). Convertila a EPSG:4326 (WGS84) en QGIS u otro programa de "
            "mapas y volvé a cargarla.")


def _validar_rango_lonlat(geom, nombre: str = "") -> None:
    """Un CRS proyectado NO declarado (UTM, Web Mercator) se manifiesta como
    coordenadas fuera del rango lon/lat. Se chequea sobre los `bounds`: cubre todos
    los tipos de geometría y de paso detecta la geometría vacía."""
    prefijo = f"{nombre}: " if nombre else ""
    if geom.is_empty:
        raise FuenteAOIError(f"{prefijo}no contiene ninguna zona (geometría vacía).")
    minx, miny, maxx, maxy = geom.bounds
    if not (-180 <= minx and maxx <= 180 and -90 <= miny and maxy <= 90):
        raise FuenteAOIError(
            f"{prefijo}las coordenadas de la zona no son latitud/longitud "
            f"(X entre {minx:.6g} y {maxx:.6g}, Y entre {miny:.6g} y {maxy:.6g}). "
            "Seguramente está en un sistema proyectado (por ejemplo UTM) sin declararlo. "
            "Convertila a EPSG:4326 (latitud/longitud) y volvé a cargarla.")


def desde_geojson_dict(gj: dict) -> dict:
    """Acepta Geometry, Feature o FeatureCollection -> geometry dict único (disuelto).

    Segunda capa de la validación de AOI (la primera, en el bridge del mapa, solo
    descarta lo que no tiene forma de GeoJSON): valida el CRS declarado y el rango
    lon/lat, y convierte cualquier excepción sobre un payload malformado en
    `FuenteAOIError`."""
    if not isinstance(gj, dict):
        raise FuenteAOIError(
            f"GeoJSON no interpretable: se esperaba un objeto, llegó {type(gj).__name__}.")
    _validar_crs(gj)
    tipo = gj.get("type")
    try:
        if tipo == "FeatureCollection":
            geoms = [shape(f["geometry"]) for f in gj["features"]]
        elif tipo == "Feature":
            geoms = [shape(gj["geometry"])]
        elif tipo in {"Polygon", "MultiPolygon", "GeometryCollection", "Point", "LineString"}:
            geoms = [shape(gj)]
        else:
            raise FuenteAOIError(f"GeoJSON no interpretable: type={tipo!r}")
        unida = unary_union(geoms)
    except FuenteAOIError:
        raise
    except Exception as exc:  # noqa: BLE001 — KeyError/TypeError/GEOSException sobre payload roto
        raise FuenteAOIError(f"GeoJSON malformado ({type(exc).__name__}: {exc})") from exc
    _validar_rango_lonlat(unida)
    return mapping(unida)


def desde_archivo(ruta: str | Path) -> dict:
    """Shapefile (.shp con sidecars, o .zip) -> geometry dict en 4326."""
    ruta = Path(ruta)
    try:
        if ruta.suffix == ".zip":
            gdf = gpd.read_file(f"zip://{ruta}", engine="pyogrio")
        else:
            gdf = gpd.read_file(ruta, engine="pyogrio")
    except Exception as exc:
        raise FuenteAOIError(f"{ruta.name}: no se pudo leer el archivo ({exc})") from exc
    if gdf.crs is None:
        raise FuenteAOIError(f"{ruta.name}: falta CRS (¿shapefile sin .prj?); no se puede reproyectar")
    gdf = gdf.to_crs(CRS_SALIDA)
    unida = unary_union(list(gdf.geometry))
    # Un .geojson sin `crs` en UTM: GDAL le asume 4326 y to_crs no hace nada; el rango lo delata.
    _validar_rango_lonlat(unida, ruta.name)
    return mapping(unida)


def _valor_json(v):
    """Valor de una property -> tipo JSON estándar: fechas a ISO, NaN/inf/NaT/pd.NA a
    None, escalares numpy a nativos (vía `.item()`; datetime64 vía `pd.Timestamp`)."""
    import numpy as np
    import pandas as pd
    if v is None:
        return None
    if isinstance(v, (list, tuple, dict, set)):
        return str(v)
    try:
        if pd.isna(v):                                             # NaN, NaT, pd.NA
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, np.datetime64):
        v = pd.Timestamp(v)
    elif isinstance(v, np.generic):                                # numpy scalar
        v = v.item()
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, (dt.datetime, dt.date, dt.time)):             # incluye pandas.Timestamp
        return v.isoformat()
    if isinstance(v, (str, bool, int, float)):
        return v
    return str(v)


def desde_archivo_features(ruta: str | Path) -> dict:
    """Shapefile (.shp con sidecars, o .zip) -> FeatureCollection en EPSG:4326 que
    conserva cada feature y sus properties (JSON-serializables), SIN disolver.
    Sin tope de cantidad (el umbral local/Drive es de F9). Levanta FuenteAOIError
    si el archivo no se lee, no tiene CRS, no tiene features o alguna geometría es nula."""
    ruta = Path(ruta)
    try:
        if ruta.suffix == ".zip":
            gdf = gpd.read_file(f"zip://{ruta}", engine="pyogrio")
        else:
            gdf = gpd.read_file(ruta, engine="pyogrio")
    except Exception as exc:
        raise FuenteAOIError(f"{ruta.name}: no se pudo leer el archivo ({exc})") from exc
    if gdf.crs is None:
        raise FuenteAOIError(f"{ruta.name}: falta CRS (¿shapefile sin .prj?); no se puede reproyectar")
    if len(gdf) == 0:
        raise FuenteAOIError(f"{ruta.name}: el archivo no tiene polígonos.")
    nulas = [i for i, g in enumerate(gdf.geometry) if g is None or g.is_empty]
    if nulas:
        raise FuenteAOIError(
            f"{ruta.name}: {len(nulas)} feature(s) sin geometría (filas {nulas[:5]}).")
    gdf = gdf.to_crs(CRS_SALIDA)
    _validar_rango_lonlat(unary_union(list(gdf.geometry)), ruta.name)
    # to_dict('records') conserva los nombres de columna tal cual (itertuples los renombra).
    filas = gdf.drop(columns=gdf.geometry.name).to_dict("records")
    features = [{"type": "Feature", "geometry": mapping(geom),
                 "properties": {str(k): _valor_json(v) for k, v in fila.items()}}
                for geom, fila in zip(gdf.geometry, filas)]
    return {"type": "FeatureCollection", "features": features}


def desde_descriptor(descriptor: dict) -> dict:
    """Punto de entrada único para consumidores que traen un AOI como *descriptor*
    en vez de llamar directo a una de las funciones de arriba (contrato compartido
    'FuenteAOI' entre F3a -bbox de un form- y F3b -dibujo/import del mapa-).
    Despacha por `descriptor['tipo']`:
      - 'bbox':          {'tipo':'bbox','oeste':..,'sur':..,'este':..,'norte':..}
      - 'geojson-dict':  {'tipo':'geojson-dict','geojson': {...}}
      - 'geojson' | 'shapefile': {'tipo':'geojson'|'shapefile','ruta': '...'}
    Devuelve SIEMPRE un GeoJSON geometry dict en EPSG:4326 — nunca un ee.Geometry
    (decisión 9). Levanta FuenteAOIError si el tipo no se reconoce."""
    tipo = descriptor.get("tipo")
    if tipo == "bbox":
        return desde_bbox(descriptor["oeste"], descriptor["sur"],
                           descriptor["este"], descriptor["norte"])
    if tipo == "geojson-dict":
        return desde_geojson_dict(descriptor["geojson"])
    if tipo in {"geojson", "shapefile"}:
        return desde_archivo(descriptor["ruta"])
    raise FuenteAOIError(f"descriptor de AOI no reconocido: tipo={tipo!r}")


def bbox_de(geometria: dict) -> tuple[float, float, float, float]:
    """GeoJSON geometry dict -> (minx, miny, maxx, maxy). Sin GEE (shapely .bounds)."""
    return tuple(shape(geometria).bounds)


def tiene_area(geometria: dict) -> bool:
    """True si la geometría encierra superficie (polígono no vacío). Punto, línea o
    geometría ilegible -> False. Sin GEE."""
    try:
        return shape(geometria).area > 0
    except Exception:  # noqa: BLE001 — geometría basura no debe romper el form en vivo
        return False


class FuenteAOI:
    """Fachada de conveniencia — agrupa las funciones libres bajo un único nombre
    importable. Es sólo un namespace: no hay estado ni instancias, todo son
    staticmethods que delegan en las funciones libres de este módulo."""

    desde_bbox = staticmethod(desde_bbox)
    desde_geojson_dict = staticmethod(desde_geojson_dict)
    desde_archivo = staticmethod(desde_archivo)
    desde_archivo_features = staticmethod(desde_archivo_features)
    desde_descriptor = staticmethod(desde_descriptor)
    bbox_de = staticmethod(bbox_de)
    tiene_area = staticmethod(tiene_area)
