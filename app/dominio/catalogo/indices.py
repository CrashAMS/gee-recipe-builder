"""CatálogoÍndices — carga y modelo de los índices ASI vendorizados (tag 0.11.0)."""
from __future__ import annotations
import json
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.dominio.errores import SimboloDesconocido
from app.dominio.catalogo.kernel import resolver_kernel, es_simbolo_kernel
from app.dominio.catalogo.sensores import sensores_compatibles
from app.dominio.catalogo import propios as _propios

_VENDOR = Path(__file__).parent / "vendor"


@dataclass(frozen=True)
class ParametroAjustable:
    """Un parámetro ajustable de un índice, con lo que el form (F3a) necesita
    para renderizar nombre + default + tooltip sin ir a buscar el JSON de nuevo."""
    nombre: str
    default: float
    descripcion: str = ""


@dataclass(frozen=True)
class Indice:
    short_name: str
    long_name: str
    formula: str
    application_domain: str
    bandas_requeridas: frozenset[str]
    parametros_ajustables: tuple[ParametroAjustable, ...]
    platforms_texto: tuple[str, ...]
    es_kernel: bool


@lru_cache(maxsize=1)
def _cargar_json(nombre: str) -> dict:
    return json.loads((_VENDOR / nombre).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def simbolos_banda() -> frozenset[str]:
    return frozenset(_cargar_json("bands.json").keys())


@lru_cache(maxsize=1)
def _constantes() -> dict[str, dict]:
    return _cargar_json("constants.json")


def _clasificar(short_name: str, bands: list[str]) -> tuple[frozenset[str], dict[str, ParametroAjustable]]:
    """Devuelve (bandas_requeridas, {simbolo: ParametroAjustable}). Levanta ante símbolo desconocido."""
    bandas: set[str] = set()
    params: dict[str, ParametroAjustable] = {}
    reales = simbolos_banda()
    consts = _constantes()
    for s in bands:
        if s in reales:
            bandas.add(s)
        elif s in consts:
            params[s] = ParametroAjustable(s, consts[s]["default"], consts[s].get("description", ""))
        elif es_simbolo_kernel(s):
            b, p = resolver_kernel(s, consts)
            bandas |= b
            for k, v in p.items():
                params[k] = ParametroAjustable(k, v, consts.get(k, {}).get("description", ""))
        else:
            raise SimboloDesconocido(f"{short_name}: símbolo '{s}' no es banda, constante ni kernel")
    for nombre, (default, desc) in _propios.PARAMS_PROPIOS.get(short_name, {}).items():
        params.pop(nombre, None)                      # propio del índice: no se comparte
        k = _propios.clave(short_name, nombre)
        params[k] = ParametroAjustable(k, default, desc)
    if short_name in _propios.EXPRESIONES_PROPIAS:
        params.pop("sigma", None)                     # kNDVI = tanh(NDVI²): sin sigma que ajustar
    if short_name in _propios.EXPRESIONES_ONDA:       # longitudes de onda: del sensor, no se ajustan
        params = {k: p for k, p in params.items() if not k.startswith("lambda")}
    return frozenset(bandas), params


@lru_cache(maxsize=1)
def cargar_catalogo() -> dict[str, Indice]:
    """Carga el catálogo completo, EXCLUYENDO application_domain == 'radar' ([F0]
    decisión 2: SAR excluido — ningún sensor del catálogo lo soporta, y sus símbolos
    de banda VV/VH/HH/HV no están en bands.json/constants.json)."""
    crudo = _cargar_json("spectral-indices-dict.json")["SpectralIndices"]
    catalogo: dict[str, Indice] = {}
    for sn, e in crudo.items():
        if e["application_domain"] == "radar":
            continue
        bandas, params = _clasificar(sn, e["bands"])
        catalogo[sn] = Indice(
            short_name=sn,
            long_name=e["long_name"],
            formula=e["formula"],
            application_domain=e["application_domain"],
            bandas_requeridas=bandas,
            parametros_ajustables=tuple(sorted(params.values(), key=lambda p: p.nombre)),
            platforms_texto=tuple(e.get("platforms", [])),
            es_kernel=(e["application_domain"] == "kernel"),
        )
    return catalogo


def sensores_de_indice(short_name: str) -> list[str]:
    idx = cargar_catalogo()[short_name]
    return sensores_compatibles(idx.bandas_requeridas)


# Etiquetas en español de los dominios de aplicación del catálogo (radar excluido).
ETIQUETAS_DOMINIO: dict[str, str] = {
    "vegetation": "Vegetación", "water": "Agua", "burn": "Quemado", "soil": "Suelo",
    "snow": "Nieve", "urban": "Urbano", "clouds": "Nubes", "kernel": "Kernel",
}


def _norm(texto: str) -> str:
    """Minúsculas y sin acentos, para comparar sin sensibilidad a ninguno de los dos."""
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower())
                   if unicodedata.category(c) != "Mn")


def etiqueta_dominio(dominio: str) -> str:
    return ETIQUETAS_DOMINIO.get(dominio, dominio.capitalize())


def listar_dominios() -> list[str]:
    """Dominios presentes en el catálogo cargado (sin radar), ordenados por etiqueta ES."""
    doms = {i.application_domain for i in cargar_catalogo().values()}
    return sorted(doms, key=lambda d: _norm(etiqueta_dominio(d)))


# Sinónimos (castellano/inglés) -> dominio del catálogo. Tabla propia, sin tocar el vendor.
# ASIGNACIÓN DEL PROYECTO (no sale de una fuente): vocabulario de uso común en campo.
_SINONIMOS_DOMINIO: dict[str, str] = {
    "incendio": "burn", "severidad": "burn", "fuego": "burn", "quema": "burn", "quemado": "burn", "fire": "burn",
    "burn": "burn", "cicatriz": "burn",
    "laguna": "water", "lago": "water", "rio": "water", "humedal": "water", "agua": "water",
    "water": "water", "inundacion": "water", "embalse": "water",
    "vegetacion": "vegetation", "cultivo": "vegetation", "bosque": "vegetation",
    "monte": "vegetation", "pastizal": "vegetation", "vegetation": "vegetation", "crop": "vegetation",
    "nieve": "snow", "hielo": "snow", "snow": "snow", "ice": "snow",
    "suelo": "soil", "soil": "soil", "tierra": "soil",
    "urbano": "urban", "ciudad": "urban", "urban": "urban", "construccion": "urban",
    "nube": "clouds", "clouds": "clouds",
}

# ASIGNACIÓN DEL PROYECTO (no sale de una fuente): índices del dominio "burn" donde un valor ALTO
# significa quemado (el resto, como NBR, tiene alto = vegetación sana). Su paleta va invertida
# para que quemado siempre se vea marrón/negro-rojizo y no verde.
POLARIDAD_INVERTIDA: frozenset[str] = frozenset(
    {"BAI", "BAIM", "BAIS2", "MIRBI", "NBRSWIR", "NBRplus"})

def resta_antes_menos_despues(short_name: str) -> bool:
    """Regla de la diferencia en la comparación antes/después (producto "comparacion").

    CONVENCIÓN DOCUMENTADA: por defecto `dX = X_despues - X_antes`. Excepción: los índices de
    quemado con polaridad normal (NBR, NBR2 y el resto del dominio "burn" que NO está en
    POLARIDAD_INVERTIDA) usan `dX = X_antes - X_despues`, la convención estándar del dNBR
    (Key & Benson 2006: positivo = más quemado). Los de polaridad invertida (BAI, MIRBI...) ya
    suben con el quemado: quedan con la resta por defecto. Los índices fuera del catálogo
    (no deberían llegar) también."""
    ind = cargar_catalogo().get(short_name)
    return bool(ind) and ind.application_domain == "burn" and short_name not in POLARIDAD_INVERTIDA


def nombre_diferencia(short_name: str) -> str:
    """Banda de la diferencia en la imagen de comparación: 'NBR' -> 'dNBR'."""
    return f"d{short_name}"


# ASIGNACIÓN DEL PROYECTO (no sale de una fuente): índices de uso frecuente por dominio,
# marcados con ★ y ordenados primero cuando hay búsqueda o dominio elegido.
ESTANDAR_POR_DOMINIO: dict[str, tuple[str, ...]] = {
    "vegetation": ("NDVI", "EVI", "SAVI"), "water": ("NDWI", "MNDWI"),
    "burn": ("NBR", "BAI"), "snow": ("NDSI",), "urban": ("NDBI",),
}
_ESTANDAR = {sn: i for ds in ESTANDAR_POR_DOMINIO.values() for i, sn in enumerate(ds)}
TIP_ESTANDAR = "De uso frecuente"

# Siglas de banda en castellano (símbolos de bands.json de ASI; la traducción es del proyecto).
SIGLAS_BANDA: dict[str, str] = {
    "A": "aerosoles/costa", "B": "azul", "G": "verde", "R": "rojo", "N": "infrarrojo cercano",
    "N2": "infrarrojo cercano 2", "RE1": "borde rojo 1", "RE2": "borde rojo 2",
    "RE3": "borde rojo 3", "S1": "infrarrojo de onda corta 1", "S2": "infrarrojo de onda corta 2",
    "T": "térmico", "T1": "térmico 1", "T2": "térmico 2", "WV": "vapor de agua",
    "Y": "amarillo", "G1": "verde 1",
}


def es_estandar(short_name: str) -> bool:
    return short_name in _ESTANDAR


def explicar_siglas(ind: Indice) -> str:
    """Una línea con las siglas de banda usadas en la fórmula del índice ("" si ninguna)."""
    import re
    usadas = []
    for tok in re.findall(r"[A-Za-z][A-Za-z0-9]*", ind.formula):
        if tok in SIGLAS_BANDA and tok not in usadas:
            usadas.append(tok)
    return "; ".join(f"{t} = {SIGLAS_BANDA[t]}" for t in usadas)


def buscar(texto: str = "", dominio: str | None = None) -> list[Indice]:
    """Índices cuyo texto matchea `short_name`, `long_name`, la etiqueta ES del dominio o un
    sinónimo (castellano/inglés) de dominio, insensible a mayúsculas y acentos, opcionalmente
    restringidos a un `dominio`. Sin texto ni dominio devuelve todo el catálogo; con alguno de
    los dos, los índices de uso frecuente (★) van primero."""
    t = _norm(texto.strip())
    # Un sinónimo matchea si el texto es prefijo de alguna de sus palabras: "veg" sí,
    # "cion" (que está dentro de "vegetacion") no.
    doms_sin = {d for k, d in _SINONIMOS_DOMINIO.items()
                if len(t) >= 3 and any(w.startswith(t) for w in k.split())}
    salida = []
    for i in cargar_catalogo().values():
        if dominio and i.application_domain != dominio:
            continue
        if t and not (t in _norm(i.short_name) or t in _norm(i.long_name)
                      or t in _norm(etiqueta_dominio(i.application_domain))
                      or i.application_domain in doms_sin):
            continue
        salida.append(i)
    if t or dominio:
        salida.sort(key=lambda i: (0, _ESTANDAR[i.short_name]) if i.short_name in _ESTANDAR else (1, 0))
    return salida
