"""Índices y parámetros que la app resuelve por su cuenta, aparte de lo que trae el catálogo ASI.

Dos casos (revisión de dominio, F1):
- Parámetro PROPIO de un índice: el catálogo tiene una sola constante `L` (default 1,0, pensada
  para EVI) compartida por todo índice que la usa. SAVI necesita 0,5 (Huete 1988) y no debe
  pisar ni ser pisado por EVI: su parámetro viaja en la receta como `"SAVI.L"` y se calcula con
  una llamada propia. Una receta vieja con `"L"` suelto sigue valiendo para SAVI (compatibilidad).
- Expresión PROPIA: kNDVI. El catálogo lo calcula con sigma fijo 0,5, que da valores ~10 veces
  menores que los publicados. Camps-Valls et al. (2021) usan sigma = 0,5·(N+R) por píxel, que es
  exactamente kNDVI = tanh(NDVI²).
Sin Qt ni GEE.
"""
from __future__ import annotations

from typing import NamedTuple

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


def descomponer(indices, parametros) -> Descomposicion:
    """Reparte los índices de una receta entre la llamada común, las llamadas con parámetro
    propio y las expresiones propias. `parametros`: dict (o pares) nombre -> valor."""
    parametros = dict(parametros)
    comunes, propios, expr = [], [], []
    for i in indices:
        if i in EXPRESIONES_PROPIAS:
            expr.append((i, *EXPRESIONES_PROPIAS[i]))
        elif i in PARAMS_PROPIOS:
            kw = {n: parametros.get(clave(i, n), parametros.get(n, d))   # "L" suelto = receta vieja
                  for n, (d, _) in PARAMS_PROPIOS[i].items()}
            propios.append((i, kw))
        else:
            comunes.append(i)
    globales = {k: v for k, v in sorted(parametros.items()) if SEP not in k}
    return Descomposicion(tuple(comunes), globales, tuple(propios), tuple(expr))
