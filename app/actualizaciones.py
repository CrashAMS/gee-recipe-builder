"""Aviso de versión nueva: compara esta versión con el último release publicado en GitHub.

Solo avisa: no descarga ni instala nada. La consulta es un GET anónimo a la API pública
de GitHub, sin ningún dato del usuario. Cualquier fallo (sin internet, límite de la API,
respuesta rara) se traga en silencio: la app nunca debe molestar por esto.
"""
from __future__ import annotations

import re

from app import __version__

REPO = "CrashAMS/gee-recipe-builder"
URL_API = f"https://api.github.com/repos/{REPO}/releases/latest"
# Página fija a la que se manda al usuario: no se usa ninguna URL que venga en la respuesta.
URL_DESCARGA = f"https://github.com/{REPO}/releases/latest"

_RE_VERSION = re.compile(r"v?(\d+(?:\.\d+){0,3})")


def parsear_version(texto: object) -> tuple[int, ...] | None:
    """'v0.1.2' / '0.1.2' → (0, 1, 2). None si no es una versión numérica simple."""
    if not isinstance(texto, str):
        return None
    m = _RE_VERSION.fullmatch(texto.strip())
    if not m:
        return None
    return tuple(int(p) for p in m.group(1).split("."))


def es_mas_nueva(candidata: object, actual: str = __version__) -> bool:
    """True si `candidata` es una versión válida y mayor que `actual` (0.2 == 0.2.0)."""
    a, b = parsear_version(candidata), parsear_version(actual)
    if a is None or b is None:
        return False
    largo = max(len(a), len(b))
    return a + (0,) * (largo - len(a)) > b + (0,) * (largo - len(b))


def buscar_version_nueva(actual: str = __version__, timeout: float = 5.0) -> str | None:
    """Versión del último release (sin la 'v') si es más nueva que `actual`; si no, None.
    Hace una llamada de red: llamar fuera del hilo de la UI."""
    try:
        import requests

        resp = requests.get(URL_API, timeout=timeout,
                            headers={"Accept": "application/vnd.github+json"})
        if resp.status_code != 200:
            return None
        tag = resp.json().get("tag_name")
    except Exception:  # noqa: BLE001 — sin red o respuesta inválida: no hay aviso
        return None
    if not es_mas_nueva(tag, actual):
        return None
    return ".".join(str(p) for p in parsear_version(tag))
