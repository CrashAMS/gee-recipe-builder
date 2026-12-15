"""API pública del CatálogoÍndices — lo único que F3a debe importar."""
from app.dominio.catalogo.indices import (
    cargar_catalogo, sensores_de_indice, Indice, ParametroAjustable,
    buscar, listar_dominios, etiqueta_dominio, ETIQUETAS_DOMINIO,
    es_estandar, explicar_siglas, TIP_ESTANDAR,
)
from app.dominio.catalogo.sensores import (
    PERFILES, sensores_con_mascara, PerfilSensor, equivalente_vigente, es_deprecada, motivo_deprecacion,
    ofrecibles, elegir_default, tooltip_sensor,
    sensores_que_cubren, descripcion_sensor, nombre_corto,
    ordenar_para_ui, cubre_periodo, _es_tier2, descripcion_mascara,
)
from itertools import combinations


def listar_indices() -> list[Indice]:
    """Todos los índices del catálogo (values de cargar_catalogo(), no dict)."""
    return list(cargar_catalogo().values())


def sensores_para(indice: Indice | str) -> list[PerfilSensor]:
    """Objetos PerfilSensor compatibles con el índice (no collection IDs sueltos)."""
    short_name = indice.short_name if isinstance(indice, Indice) else indice
    return [PERFILES[cid] for cid in sensores_de_indice(short_name)]


def sensores_para_indices(indices: list[str]) -> list[PerfilSensor]:
    """Intersección de `sensores_para` de cada índice (decisión F0 6), en el orden de
    `sensores_para(indices[0])`. Lista vacía → []. Short_name inexistente → KeyError claro."""
    if not indices:
        return []
    cat = cargar_catalogo()
    for sn in indices:
        if sn not in cat:
            raise KeyError(f"Índice '{sn}' no existe en el catálogo")
    comunes = set.intersection(*(set(sensores_de_indice(sn)) for sn in indices))
    return [s for s in sensores_para(indices[0]) if s.collection_id in comunes]


def sensores_ofrecidos(indices: list[str]) -> list[PerfilSensor]:
    """Lo que ofrece la UI: `sensores_para_indices` sin colecciones deprecadas y ordenado
    (S2 SR, Landsat 9/8/7/5/4, MODIS)."""
    return ofrecibles(sensores_para_indices(indices))


def compatibilidad(indices: list[str]) -> list[tuple[PerfilSensor, list[str]]]:
    """Para cada sensor ofrecible (sin deprecadas) que calcula al menos un índice elegido:
    (perfil, índices elegidos que ese sensor NO puede calcular). Completos (lista vacía)
    primero; después, orden de presentación de la UI."""
    if not indices:
        return []
    por_indice = {sn: frozenset(sensores_de_indice(sn)) for sn in indices}
    filas = []
    for p in ofrecibles(list(PERFILES.values())):
        faltan = [sn for sn in indices if p.collection_id not in por_indice[sn]]
        if len(faltan) < len(indices):
            filas.append((p, faltan))
    orden = {p.collection_id: k for k, p in enumerate(ordenar_para_ui([f[0] for f in filas]))}
    return sorted(filas, key=lambda f: (bool(f[1]), orden[f[0].collection_id]))


def quitar_minimo(indices: list[str], periodos: list[tuple[str, str]] | None = None
                  ) -> tuple[list[str], PerfilSensor] | None:
    """Menor conjunto de índices a sacar (1, después 2; nunca todos) para que un sensor
    ofrecible no Tier 2 cubra el resto. Desempate: conservar el principal (indices[0]), luego
    un sensor que cubra `periodos`, luego orden de UI. None si ya hay sensor para todos o
    no hay forma de resolverlo."""
    if not indices:
        return None
    filas = [(p, set(f)) for p, f in compatibilidad(indices) if not _es_tier2(p)]
    if any(not f for _, f in filas):
        return None
    mejor = None
    for k in (1, 2):
        if k >= len(indices):
            break
        for sacar in combinations(indices, k):
            validos = [(i, p) for i, (p, f) in enumerate(filas) if f <= set(sacar)]
            if not validos:
                continue
            i, p = min(validos, key=lambda v: (
                bool(periodos) and not all(cubre_periodo(v[1], a, b) for a, b in periodos), v[0]))
            clave = (indices[0] in sacar,
                     bool(periodos) and not all(cubre_periodo(p, a, b) for a, b in periodos), i)
            if mejor is None or clave < mejor[0]:
                mejor = (clave, list(sacar), p)
        if mejor is not None:
            break
    return (mejor[1], mejor[2]) if mejor else None


def soporta_mascara(collection_id: str) -> bool:
    """True si ese collection ID tiene maskClouds disponible ([HALLAZGO-2.4])."""
    return collection_id in sensores_con_mascara()


def escala_nativa(collection_id: str) -> int | None:
    """Escala nativa (m) del sensor, o None si no hay dato."""
    return PERFILES[collection_id].escala_nativa_m


def rango_fechas(collection_id: str) -> tuple[str | None, str | None]:
    """(inicio, fin) ISO del sensor; fin None = activa hoy."""
    p = PERFILES[collection_id]
    return p.fecha_inicio, p.fecha_fin


def propiedad_nubes(collection_id: str) -> str | None:
    """Propiedad GEE de % nubes de la colección; None si no tiene (MODIS)."""
    return PERFILES[collection_id].prop_nubes
