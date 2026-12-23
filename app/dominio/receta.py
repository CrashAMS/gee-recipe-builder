"""Modelo de receta: el input único del CompiladorReceta."""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import Enum

from app.dominio.catalogo import elevacion as _elev
from app.dominio.errores import RangoFechasInvalido
from app.dominio.resumen_zona import MEDIA, RESUMENES


class Composicion(str, Enum):
    MEDIANA = "median"
    MEDIA = "mean"
    MAXIMO = "max"
    MINIMO = "min"
    MOSAICO = "mosaic"


class Salida(str, Enum):
    DESCARGA = "descarga"      # getDownloadURL (<=32MB)
    DRIVE = "drive"            # Export.image.toDrive
    PREVIEW = "preview"        # Map.addLayer / getMapId


class Producto(str, Enum):
    IMAGEN = "imagen"                      # GeoTIFF (una banda por índice)
    SERIE_TEMPORAL = "serie_temporal"      # serie por período (F8)
    TABLA_POLIGONOS = "tabla_poligonos"    # estadística por polígono (F9)
    COMPARACION = "comparacion"            # antes / después: 3 bandas por índice (X_antes, X_despues, dX)


# Cómo se entregan las imágenes con varias bandas: un solo GeoTIFF multibanda (stack) o uno por banda.
ARCHIVOS: tuple[str, ...] = ("stack", "separados")

# Períodos de agregación de la serie temporal (solo con producto == serie_temporal).
PERIODOS: tuple[str, ...] = ("mensual", "16_dias", "anual")
MOTIVO_SOMBREADO_TABLA = ("El sombreado no se puede resumir por polígono: es una imagen de luz y sombra "
                          "con una dirección de sol fija, y su promedio no tiene interpretación. "
                          "Destildalo o descargalo como imagen.")


def bandas_comparacion(indices) -> list[str]:
    """Bandas de salida del producto comparación, por índice X y en este orden:
    `X_antes`, `X_despues`, `dX` (la regla de la resta está en
    `catalogo.indices.resta_antes_menos_despues`)."""
    return [b for i in indices for b in (f"{i}_antes", f"{i}_despues", f"d{i}")]


def nombre_bandas(indices) -> str:
    """Nombre compuesto de las bandas: `'-'.join(indices)`. Con un solo índice es
    el short_name tal cual ('-' deja '_' libre para separar fechas en el nombre)."""
    return "-".join(indices)


_FECHAS_TOLERADAS: ContextVar[bool] = ContextVar("fechas_toleradas", default=False)


@contextmanager
def tolerar_fechas_invertidas():
    """Solo para cargar una receta guardada en el formulario (que muestra el error de fechas):
    la Receta que se ejecuta sigue exigiendo Desde < Hasta."""
    token = _FECHAS_TOLERADAS.set(True)
    try:
        yield
    finally:
        _FECHAS_TOLERADAS.reset(token)


@dataclass(frozen=True)
class Receta:
    sensor: str                     # collection ID exacto
    indices: list[str]              # short_names ASI, en orden de bandas de salida
    geometria: dict                 # GeoJSON geometry dict (salida de FuenteAOI)
    fecha_inicio: str               # 'YYYY-MM-DD'
    fecha_fin: str
    mascara_nubes: bool
    composicion: Composicion
    salida: Salida
    escala: int = 10                # scale en metros
    parametros: dict[str, float] = field(default_factory=dict)  # overrides de defaults
    max_nubes_pct: int | None = None  # descarta escenas con nubes >= X %; None = sin filtro
    producto: Producto = Producto.IMAGEN
    periodo: str | None = None      # uno de PERIODOS sii producto == serie_temporal
    # FeatureCollection GeoJSON (4326) con los polígonos de la tabla; solo con tabla_poligonos.
    # `geometria` sigue siendo la unión disuelta (filterBounds/clip).
    features: dict | None = None
    # "espectral" (default, recetas viejas) | "elevacion": sensor = id de DEM, indices = derivados.
    fuente: str = _elev.FUENTE_ESPECTRAL
    # Período "después" del producto comparación (fecha_inicio/fecha_fin = período "antes").
    # Obligatorios con producto == comparacion; None en cualquier otro caso.
    fecha_inicio_2: str | None = None
    fecha_fin_2: str | None = None
    # "stack" (default; recetas viejas sin el campo) = un GeoTIFF multibanda | "separados" = uno por banda.
    archivos: str = "stack"
    # Solo con serie temporal: además de la tabla de valores, una imagen por período (una banda por
    # índice x período). Necesita salida descarga o drive.
    imagenes_serie: bool = False
    # Solo con serie temporal: cómo se resumen los píxeles de la zona en el valor de cada período
    # ("mean" | "median"). Aparte de `composicion`, que combina las fechas de cada píxel.
    resumen_zona: str = MEDIA

    def __post_init__(self):
        """Coacciona `composicion`/`salida`/`producto` a sus enums si llegan como str
        desde la UI (F3a arma la Receta con valores de widgets, no siempre con el enum
        en mano). Normaliza `indices` a list. `object.__setattr__` porque es frozen."""
        ind = self.indices
        if isinstance(ind, str):
            raise ValueError(
                f"indices debe ser una lista de short_names (ej. ['{ind}']), no un str suelto.")
        if not isinstance(ind, (list, tuple)):
            raise ValueError(f"indices debe ser una lista de short_names; recibí {ind!r}.")
        if not ind:
            raise ValueError("indices no puede estar vacía: elegí al menos un índice.")
        if not all(isinstance(i, str) for i in ind):
            raise ValueError(f"indices solo admite short_names (str); recibí {list(ind)!r}.")
        repetidos = sorted({i for i in ind if list(ind).count(i) > 1})
        if repetidos:
            raise ValueError(f"indices tiene duplicados: {', '.join(repetidos)}.")
        if not isinstance(ind, list):
            object.__setattr__(self, "indices", list(ind))
        if self.fuente not in _elev.FUENTES:
            raise ValueError(
                f"fuente debe ser una de {', '.join(_elev.FUENTES)}; recibí {self.fuente!r}.")
        elev = _elev.es_elevacion(self.fuente)
        if elev:
            _elev.validar_dem(self.sensor)
            _elev.validar_derivados(ind)
            if self.mascara_nubes:
                raise ValueError("La máscara de nubes no aplica a la elevación.")
            if self.max_nubes_pct is not None:
                raise ValueError("El filtro de nubes no aplica a la elevación.")
            if self.periodo is not None or str(getattr(self.producto, "value", self.producto)) \
                    == Producto.SERIE_TEMPORAL.value:
                raise ValueError(
                    "La elevación no admite serie temporal: elegí imagen o tabla por polígono.")
            if str(getattr(self.producto, "value", self.producto)) == Producto.COMPARACION.value:
                raise ValueError(
                    "La elevación no admite comparación antes/después: elegí imagen o tabla por polígono.")
        # Fechas ISO 'YYYY-MM-DD' de ancho fijo: la comparación de strings coincide con la
        # cronológica. La UI ya impide el estado; esto cubre recetas armadas por código o
        # cargadas desde JSON. filterDate excluye la fecha final: Hasta == Desde da 0 escenas.
        # La elevación no usa fechas: no se validan.
        if not elev and self.fecha_fin <= self.fecha_inicio and not _FECHAS_TOLERADAS.get():
            raise RangoFechasInvalido(
                f"El rango de fechas no es válido: 'Hasta' ({self.fecha_fin}) tiene que ser "
                f"al menos un día posterior a 'Desde' ({self.fecha_inicio}); la fecha "
                "final no se incluye en la búsqueda de imágenes.")
        m = self.max_nubes_pct
        if m is not None and (isinstance(m, bool) or not isinstance(m, int) or not 0 <= m <= 100):
            raise ValueError(
                f"max_nubes_pct debe ser un entero entre 0 y 100 (o None para no filtrar); recibí {m!r}.")
        if not isinstance(self.composicion, Composicion):
            object.__setattr__(self, "composicion", Composicion(self.composicion))
        if not isinstance(self.salida, Salida):
            object.__setattr__(self, "salida", Salida(self.salida))
        if not isinstance(self.producto, Producto):
            object.__setattr__(self, "producto", Producto(self.producto))
        if self.producto is Producto.SERIE_TEMPORAL:
            if self.periodo not in PERIODOS:
                raise ValueError(
                    f"La serie temporal necesita un periodo entre {', '.join(PERIODOS)}; "
                    f"recibí {self.periodo!r}.")
        elif self.periodo is not None:
            raise ValueError(
                f"periodo solo aplica a la serie temporal; con producto "
                f"'{self.producto.value}' debe ser None (recibí {self.periodo!r}).")
        if self.archivos not in ARCHIVOS:
            raise ValueError(f"archivos debe ser uno de {', '.join(ARCHIVOS)}; recibí {self.archivos!r}.")
        if self.resumen_zona not in RESUMENES:
            raise ValueError(f"resumen_zona debe ser uno de {', '.join(RESUMENES)}; recibí {self.resumen_zona!r}.")
        if self.resumen_zona != MEDIA and self.producto is not Producto.SERIE_TEMPORAL:
            raise ValueError("resumen_zona solo aplica a la serie temporal; "
                             f"con producto '{self.producto.value}' debe ser '{MEDIA}'.")
        if not isinstance(self.imagenes_serie, bool):
            raise ValueError(f"imagenes_serie debe ser true o false; recibí {self.imagenes_serie!r}.")
        if self.imagenes_serie:
            if self.producto is not Producto.SERIE_TEMPORAL:
                raise ValueError("imagenes_serie solo aplica a la serie temporal; "
                                 f"con producto '{self.producto.value}' debe ser False.")
            if self.salida is Salida.PREVIEW:
                raise ValueError("Las imágenes de la serie se descargan o van a Drive: "
                                 "elegí la salida Descarga o Drive (no Preview).")
        if elev and self.producto is Producto.TABLA_POLIGONOS and "sombreado" in ind:
            raise ValueError(MOTIVO_SOMBREADO_TABLA)
        if self.features is not None:
            fc = self.features
            if not (isinstance(fc, dict) and fc.get("type") == "FeatureCollection"
                    and isinstance(fc.get("features"), list)):
                raise ValueError("features debe ser una FeatureCollection GeoJSON.")
            if self.producto is not Producto.TABLA_POLIGONOS:
                raise ValueError(
                    f"features solo aplica a la tabla por polígono; con producto "
                    f"'{self.producto.value}' debe ser None.")
        self._validar_comparacion()

    def _validar_comparacion(self) -> None:
        """Períodos antes (fecha_inicio..fecha_fin) y después (fecha_inicio_2..fecha_fin_2): solo
        con producto comparación, ambos válidos y sin superponerse (la fecha final no se incluye,
        así que "antes" puede terminar el mismo día que empieza "después")."""
        ini2, fin2 = self.fecha_inicio_2, self.fecha_fin_2
        if self.producto is not Producto.COMPARACION:
            if ini2 is not None or fin2 is not None:
                raise ValueError(
                    "fecha_inicio_2 y fecha_fin_2 solo aplican a la comparación antes/después; "
                    f"con producto '{self.producto.value}' deben ser None.")
            return
        if not (isinstance(ini2, str) and ini2 and isinstance(fin2, str) and fin2):
            raise ValueError(
                "La comparación necesita los dos períodos: faltan las fechas del período 'después'.")
        if _FECHAS_TOLERADAS.get():
            return                       # el formulario muestra el error de fechas, no rechaza la receta
        if fin2 <= ini2:
            raise RangoFechasInvalido(
                f"El período 'después' no es válido: 'Hasta' ({fin2}) tiene que ser al menos un día "
                f"posterior a 'Desde' ({ini2}); la fecha final no se incluye en la búsqueda de imágenes.")
        if self.fecha_fin > ini2:
            raise ValueError(
                f"Los períodos antes y después se superponen: 'antes' termina el {self.fecha_fin} y "
                f"'después' empieza el {ini2}. 'Antes' tiene que terminar a más tardar cuando empieza 'después'.")
