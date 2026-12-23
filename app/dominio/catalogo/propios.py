"""Índices y parámetros que la app resuelve por su cuenta, aparte de lo que trae el catálogo ASI.

Dos casos (revisión de dominio, F1):
- Parámetro PROPIO de un índice: el catálogo tiene una sola constante `L` (default 1,0, pensada
  para EVI) compartida por todo índice que la usa. SAVI necesita 0,5 (Huete 1988) y no debe
  pisar ni ser pisado por EVI: su parámetro viaja en la receta como `"SAVI.L"` y se calcula con
  una llamada propia. Una receta vieja con `"L"` suelto sigue valiendo para SAVI (compatibilidad).
- Expresión PROPIA: kNDVI. El catálogo lo calcula con sigma fijo 0,5, que da valores ~10 veces
  menores que los publicados. Camps-Valls et al. (2021) usan sigma = 0,5·(N+R) por píxel, que es
  exactamente kNDVI = tanh(NDVI²).
- Expresión con LONGITUDES DE ONDA (FAI, FDI, CRSWIR…): eemont 2025.7.1 / ee_extra 2025.7.2 pisa las
  del sensor con valores fijos y además cruza SWIR1 con rojo, SWIR2 con verde y N2 con N; FDI ni lo
  trae. Se calculan con la fórmula del catálogo y las longitudes de onda del sensor de la receta.
Sin Qt ni GEE.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from app.dominio.catalogo.sensores import longitudes_onda

SEP = "."

# indice -> {parametro: (default, descripcion)}. Las descripciones son del proyecto.
PARAMS_PROPIOS: dict[str, dict[str, tuple[float, str]]] = {
    "SAVI": {"L": (0.5, "Factor de ajuste del suelo. 0,5 = cobertura intermedia (Huete 1988); "
                        "1 = vegetación escasa; 0,25 = densa.")},
}

# indice -> (expresion de ee.Image.expression, símbolos de banda que usa)
EXPRESIONES_PROPIAS: dict[str, tuple[str, tuple[str, ...]]] = {
    "kNDVI": ("tanh(((N - R) / (N + R)) ** 2)", ("N", "R")),
}


# indice -> (fórmula del catálogo ASI, símbolos de banda, {parámetro ajustable: default})
EXPRESIONES_ONDA: dict[str, tuple[str, tuple[str, ...], dict[str, float]]] = {
    "CRSWIR": ("S1 / (N2 + ((S2 - N2) / (lambdaS2 - lambdaN2)) * (lambdaS1 - lambdaN2))",
               ("N2", "S1", "S2"), {}),
    "DVIplus": ("((lambdaN - lambdaR)/(lambdaN - lambdaG)) * G + (1.0 - ((lambdaN - lambdaR)/"
                "(lambdaN - lambdaG))) * N - R", ("G", "N", "R"), {}),
    "FAI": ("N - (R + (S1 - R)*((lambdaN - lambdaR)/(lambdaS1 - lambdaR)))", ("N", "R", "S1"), {}),
    "FDI": ("N - (RE2 + 10 * (S1 - RE2) * (lambdaN - lambdaR)/(lambdaS1 - lambdaR))",
            ("N", "RE2", "S1"), {}),
    "NDGI": ("(((lambdaN - lambdaR)/(lambdaN - lambdaG)) * G + (1.0 - ((lambdaN - lambdaR)/"
             "(lambdaN - lambdaG))) * N - R)/(((lambdaN - lambdaR)/(lambdaN - lambdaG)) * G + "
             "(1.0 - ((lambdaN - lambdaR)/(lambdaN - lambdaG))) * N + R)", ("G", "N", "R"), {}),
    "NIRvH2": ("N - R - k * (lambdaN - lambdaR)", ("N", "R"), {"k": 0.0}),
}


def comentario_expresion(indice: str) -> str:
    """Qué se calcula y por qué, para los scripts exportados."""
    if indice in EXPRESIONES_ONDA:
        return "fórmula del catálogo con las longitudes de onda (nm) de este sensor"
    return "tanh(NDVI²), la forma cerrada de Camps-Valls et al. (2021) con sigma = 0.5*(N+R)"


def _expresion_onda(indice: str, parametros: dict, coleccion: str) -> str:
    formula, _, ajustables = EXPRESIONES_ONDA[indice]
    valores = {**longitudes_onda(coleccion), **{k: parametros.get(k, d) for k, d in ajustables.items()}}

    def valor(m):
        v = valores.get(m.group())
        return m.group() if v is None else f"({v})" if v < 0 else str(v)
    return re.sub(r"[A-Za-z]\w*", valor, formula)


def clave(indice: str, nombre: str) -> str:
    return f"{indice}{SEP}{nombre}"


# Constante del catálogo ASI -> argumento de `spectralIndices` de eemont, donde se llaman distinto
# (en eemont `G` es la ganancia; el resto de las constantes usa el mismo nombre). El módulo JS
# `spectral` sí usa los nombres del catálogo.
_NOMBRE_EEMONT = {"g": "G", "sla": "slope", "slb": "intercept"}


def kwargs_eemont(parametros) -> dict[str, float]:
    """Parámetros de una receta con los nombres que espera eemont."""
    return {_NOMBRE_EEMONT.get(k, k): v for k, v in dict(parametros).items()}


def rotulo_parametro(nombre: str) -> str:
    """'SAVI.L' -> 'L' (lo que se muestra en el formulario)."""
    return nombre.rsplit(SEP, 1)[-1]


class Descomposicion(NamedTuple):
    comunes: tuple[str, ...]                          # van juntos en una sola llamada
    params_comunes: dict[str, float]
    propios: tuple[tuple[str, dict[str, float]], ...]  # (indice, kwargs): una llamada cada uno
    expresiones: tuple[tuple[str, str, tuple[str, ...]], ...]  # (indice, expresion, simbolos)


def descomponer(indices, parametros, coleccion: str) -> Descomposicion:
    """Reparte los índices de una receta entre la llamada común, las llamadas con parámetro
    propio y las expresiones propias. `parametros`: dict (o pares) nombre -> valor;
    `coleccion`: de qué sensor salen las longitudes de onda."""
    parametros = dict(parametros)
    comunes, propios, expr = [], [], []
    for i in indices:
        if i in EXPRESIONES_PROPIAS:
            expr.append((i, *EXPRESIONES_PROPIAS[i]))
        elif i in EXPRESIONES_ONDA:
            expr.append((i, _expresion_onda(i, parametros, coleccion), EXPRESIONES_ONDA[i][1]))
        elif i in PARAMS_PROPIOS:
            kw = {n: parametros.get(clave(i, n), parametros.get(n, d))   # "L" suelto = receta vieja
                  for n, (d, _) in PARAMS_PROPIOS[i].items()}
            propios.append((i, kw))
        else:
            comunes.append(i)
    globales = {k: v for k, v in sorted(parametros.items()) if SEP not in k}
    return Descomposicion(tuple(comunes), globales, tuple(propios), tuple(expr))
