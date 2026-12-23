"""Plan de compilación neutral: Receta -> PlanCompilacion (sin dialecto).

`construir_plan` traduce la receta a una secuencia ordenada de pasos tipados
(`TipoPaso`) que `dialecto_js` y `dialecto_python` renderizan. El plan no sabe
de sintaxis: nada de nombres de funciones JS, eemont ni strings renderizados.
Los renderers devuelven segmentos `(tipos, lineas)`; `tipos_renderizados`
aplana sus tipos para verificar paridad estructural entre dialectos.

Validación neutral: `FiltroNubesNoDisponible` (sensor sin propiedad de % de
nubes con umbral seteado) sale de acá, antes de cualquier render. Consecuencia
aceptada: una receta doblemente inválida (sin máscara JS **y** sin propiedad de
nubes con umbral) levanta `FiltroNubesNoDisponible` también en JS, no
`MascaraNoDisponibleJS`.
"""
from __future__ import annotations
import copy
from dataclasses import dataclass, field
from enum import Enum
from typing import ClassVar, Iterable, Union

from app.dominio.receta import Composicion, Producto, Receta, bandas_comparacion, nombre_bandas
from app.dominio.receta import Salida as DestinoSalida
from app.dominio.compilador.base import prop_nubes_filtro
from app.dominio import tabla_poligonos
from app.dominio.catalogo import elevacion as _elev
from app.dominio.catalogo.indices import resta_antes_menos_despues
from app.dominio.periodos import periodos
from app.dominio.salida_imagenes import bandas_serie, etiqueta_periodo


class TipoPaso(str, Enum):
    FUENTE = "fuente"
    FILTRO_FECHAS = "filtro_fechas"
    FILTRO_NUBES = "filtro_nubes"
    MASCARA = "mascara"
    ESCALA = "escala"
    INDICES = "indices"
    REDUCTOR = "reductor"
    SALIDA = "salida"
    SERIE = "serie"                 # F8: reemplaza REDUCTOR + SALIDA con producto serie
    TABLA = "tabla"                 # F9: reemplaza SALIDA con producto tabla_poligonos
    DIFERENCIA = "diferencia"       # comparación: X_antes, X_despues, dX (antes de SALIDA)
    TERRENO = "terreno"             # elevación: derivados de ee.Terrain + clip (reemplaza fechas..reductor)


@dataclass(frozen=True)
class Fuente:
    tipo_paso: ClassVar[TipoPaso] = TipoPaso.FUENTE
    coleccion: str                  # collection ID GEE
    # Copia profunda del GeoJSON de la receta: fuera del hash (dict), sí en la igualdad.
    geometria: dict = field(hash=False)


@dataclass(frozen=True)
class FiltroFechas:
    tipo_paso: ClassVar[TipoPaso] = TipoPaso.FILTRO_FECHAS
    inicio: str                     # 'YYYY-MM-DD'
    fin: str
    # Comparación: período "después" (inicio/fin son el período "antes"); None en el resto.
    inicio_2: str | None = None
    fin_2: str | None = None


@dataclass(frozen=True)
class FiltroNubes:
    tipo_paso: ClassVar[TipoPaso] = TipoPaso.FILTRO_NUBES
    propiedad: str                  # propiedad de metadata con el % de nubes de la escena
    umbral: int                     # descarta escenas con propiedad >= umbral


@dataclass(frozen=True)
class Mascara:
    tipo_paso: ClassVar[TipoPaso] = TipoPaso.MASCARA
    coleccion: str                  # la máscara depende de la colección


@dataclass(frozen=True)
class Escala:
    """scaleAndOffset semántico: siempre presente (un dialecto puede no emitir texto)."""
    tipo_paso: ClassVar[TipoPaso] = TipoPaso.ESCALA
    coleccion: str


@dataclass(frozen=True)
class Indices:
    tipo_paso: ClassVar[TipoPaso] = TipoPaso.INDICES
    nombres: tuple[str, ...]        # short_names ASI, en el orden de Receta.indices
    parametros: tuple[tuple[str, float], ...] = ()  # overrides globales, ordenados por clave


@dataclass(frozen=True)
class Reductor:
    tipo_paso: ClassVar[TipoPaso] = TipoPaso.REDUCTOR
    composicion: Composicion


@dataclass(frozen=True)
class Diferencia:
    """Comparación antes/después: por índice X las bandas `X_antes`, `X_despues` y `dX`.
    `antes_menos_despues[i]` fija la resta de `dX` (regla en `resta_antes_menos_despues`)."""
    tipo_paso: ClassVar[TipoPaso] = TipoPaso.DIFERENCIA
    indices: tuple[str, ...]                    # == Indices.nombres
    antes_menos_despues: tuple[bool, ...]       # True: dX = X_antes - X_despues (dNBR); False: despues - antes

    @property
    def bandas(self) -> tuple[str, ...]:
        return tuple(bandas_comparacion(self.indices))


@dataclass(frozen=True)
class Salida:
    tipo_paso: ClassVar[TipoPaso] = TipoPaso.SALIDA
    tipo: DestinoSalida             # descarga / drive / preview
    escala_m: int                   # scale en metros
    bandas: tuple[str, ...]         # == Indices.nombres
    descripcion: str                # nombre de la tarea / capa: nombre_bandas(indices)
    archivos: str = "stack"         # "stack" (un export / una URL) | "separados" (uno por banda)


@dataclass(frozen=True)
class Serie:
    """Serie temporal: por período, composición + `resumen` (media o mediana) sobre el AOI de cada índice.
    `periodos` es la salida literal de `app.dominio.periodos.periodos` (paridad con la app)."""
    tipo_paso: ClassVar[TipoPaso] = TipoPaso.SERIE
    periodos: tuple[tuple[str, str], ...]
    reductor: Composicion
    indices: tuple[str, ...]        # == Indices.nombres; columnas `<indice>_<resumen>`
    escala_m: int                   # scale de reduceRegion
    # Imágenes de cada período (receta.imagenes_serie): una banda por índice x período, en `bandas`
    # (orden de `salida_imagenes.bandas_serie`). Vacío = la serie no baja imágenes.
    bandas: tuple[str, ...] = ()
    etiquetas: tuple[str, ...] = ()  # etiqueta de cada período, en el orden de `periodos`
    salida: DestinoSalida = DestinoSalida.DESCARGA
    archivos: str = "stack"
    descripcion: str = ""
    resumen: str = "mean"            # receta.resumen_zona


@dataclass(frozen=True)
class Tabla:
    """Tabla por polígono: un `reduceRegions` por índice sobre la imagen compuesta.
    `rama` ('local' | 'drive') sale de `tabla_poligonos.es_local`; `columnas` es el
    orden de salida (properties del shapefile + estadísticas por índice)."""
    tipo_paso: ClassVar[TipoPaso] = TipoPaso.TABLA
    poligonos: dict = field(hash=False)   # FeatureCollection GeoJSON (copia profunda)
    indices: tuple[str, ...]              # == Indices.nombres
    escala_m: int
    rama: str
    columnas: tuple[str, ...]
    descripcion: str                      # nombre de la tarea (rama drive)


@dataclass(frozen=True)
class Terreno:
    """Elevación: DEM -> bandas `derivados` (ee.Terrain) recortadas al AOI en `img`."""
    tipo_paso: ClassVar[TipoPaso] = TipoPaso.TERRENO
    dem: str                        # id corto del DEM (clave de catalogo.elevacion.DEMS)
    derivados: tuple[str, ...]      # == Receta.indices, en orden de bandas de salida


Paso = Union[Fuente, FiltroFechas, FiltroNubes, Mascara, Escala, Indices, Reductor, Diferencia, Salida,
             Serie, Tabla, Terreno]
# Segmento renderizado: tipos de paso que cubre (vacío = preámbulo) + sus líneas.
Segmento = tuple[tuple[TipoPaso, ...], list[str]]


@dataclass(frozen=True)
class PlanCompilacion:
    pasos: tuple[Paso, ...]
    mapa: bool = True   # False: el script emite Map.centerObject/addLayer comentados (vista previa apagada)

    @property
    def tipos(self) -> tuple[TipoPaso, ...]:
        return tuple(p.tipo_paso for p in self.pasos)

    def paso(self, tipo: TipoPaso) -> Paso | None:
        """El paso de ese tipo, o None si el plan no lo tiene (opcionales)."""
        return next((p for p in self.pasos if p.tipo_paso is tipo), None)


def construir_plan(r: Receta, mapa: bool = True) -> PlanCompilacion:
    """Orden fijo: Fuente → FiltroFechas → FiltroNubes? → Mascara? → Escala →
    Indices → (Reductor → Salida | Reductor → Tabla | Serie | Reductor → Diferencia → Salida,
    con FiltroFechas llevando los dos períodos). Levanta FiltroNubesNoDisponible
    (ver docstring del módulo), con serie DemasiadosPeriodos (> 60 períodos) y con tabla
    TablaSinPoligonos / ColumnaTablaEnConflicto."""
    nombres = tuple(r.indices)
    if _elev.es_elevacion(r.fuente):
        return _plan_elevacion(r, nombres, mapa)
    prop_nubes = prop_nubes_filtro(r)
    comparar = r.producto is Producto.COMPARACION
    pasos: list[Paso] = [Fuente(r.sensor, copy.deepcopy(r.geometria)),
                         FiltroFechas(r.fecha_inicio, r.fecha_fin,
                                      r.fecha_inicio_2 if comparar else None,
                                      r.fecha_fin_2 if comparar else None)]
    if prop_nubes:
        pasos.append(FiltroNubes(prop_nubes, r.max_nubes_pct))
    if r.mascara_nubes:
        pasos.append(Mascara(r.sensor))
    pasos += [Escala(r.sensor), Indices(nombres, tuple(sorted(r.parametros.items())))]
    if r.producto is Producto.SERIE_TEMPORAL:
        lista = periodos(r.fecha_inicio, r.fecha_fin, r.periodo)
        if r.imagenes_serie:
            serie = Serie(tuple(lista), r.composicion, nombres, r.escala,
                          tuple(bandas_serie(nombres, lista, r.periodo)),
                          tuple(etiqueta_periodo(ini, r.periodo) for ini, _ in lista),
                          r.salida, r.archivos, f"serie_imagenes_{nombre_bandas(nombres)}", r.resumen_zona)
        else:
            serie = Serie(tuple(lista), r.composicion, nombres, r.escala, resumen=r.resumen_zona)
        pasos.append(serie)
    elif r.producto is Producto.TABLA_POLIGONOS:
        fc = tabla_poligonos.exigir_poligonos(r.features)
        columnas = tabla_poligonos.columnas_para(fc, nombres)
        rama = "local" if tabla_poligonos.es_local(fc) else "drive"
        pasos += [Reductor(r.composicion),
                  Tabla(copy.deepcopy(fc), nombres, r.escala, rama, tuple(columnas),
                        f"tabla_{nombre_bandas(nombres)}")]
    elif comparar:
        dif = Diferencia(nombres, tuple(resta_antes_menos_despues(i) for i in nombres))
        pasos += [Reductor(r.composicion), dif,
                  Salida(r.salida, r.escala, dif.bandas, f"comparacion_{nombre_bandas(nombres)}",
                         r.archivos)]
    else:
        pasos += [Reductor(r.composicion),
                  Salida(r.salida, r.escala, nombres, nombre_bandas(nombres), r.archivos)]
    return PlanCompilacion(tuple(pasos), mapa)


def _plan_elevacion(r: Receta, nombres: tuple[str, ...], mapa: bool = True) -> PlanCompilacion:
    """Fuente(DEM) → Terreno (+clip) → Salida | Tabla. Sin fechas, nubes, máscara ni reductor."""
    dem = _elev.validar_dem(r.sensor)
    pasos: list[Paso] = [Fuente(dem.id_gee, copy.deepcopy(r.geometria)), Terreno(dem.id, nombres)]
    if r.producto is Producto.TABLA_POLIGONOS:
        fc = tabla_poligonos.exigir_poligonos(r.features)
        columnas = tabla_poligonos.columnas_para(fc, nombres)
        rama = "local" if tabla_poligonos.es_local(fc) else "drive"
        pasos.append(Tabla(copy.deepcopy(fc), nombres, r.escala, rama, tuple(columnas),
                           f"tabla_{nombre_bandas(nombres)}"))
    else:
        pasos.append(Salida(r.salida, r.escala, nombres, nombre_bandas(nombres), r.archivos))
    return PlanCompilacion(tuple(pasos), mapa)


def verificar_tipos(plan: PlanCompilacion, soportados: Iterable[TipoPaso]) -> None:
    """Un renderer falla ruidoso ante un tipo de paso que no sabe renderizar."""
    desconocidos = [t for t in plan.tipos if t not in set(soportados)]
    if desconocidos:
        raise NotImplementedError(f"Tipos de paso sin render: {[t.value for t in desconocidos]}")


def tipos_renderizados(segmentos: Iterable[Segmento]) -> tuple[TipoPaso, ...]:
    """Aplanado de los tipos que cubren los segmentos de un renderer, en orden."""
    return tuple(t for tipos, _ in segmentos for t in tipos)


def unir(segmentos: Iterable[Segmento]) -> str:
    return "\n".join(linea for _, lineas in segmentos for linea in lineas)
