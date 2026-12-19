"""Contador aproximado de cómputo de Earth Engine (EECU-segundos) por proyecto y mes.

Mide solo lo que esta app dispara con `ee.data.profiling`: los `getInfo` de los workers, el
`computePixels` de la vista previa y los `batchEecuUsageSeconds` de los exports batch terminados.
NO cuenta las descargas directas por URL ni lo hecho fuera de la app. Es una estimación, no la
cuota oficial.

Formato real de `ee.ApiFunction.call_('Profile.getProfiles', ids).getInfo()` (visto en vivo):
un texto tabular, la primera columna es EECU·s ("-" si la fila no tiene cómputo propio):

    ' EECU\\xb7s PeakMem Count  Description\\n  0.022     12k    95  (plumbing)\\n'
    '  0.001    6.8k    16  Algorithm Image.addBands\\n   -       141k     2  Algorithm Collection.reduceColumns\\n'

El perfil tarda ~1 s en estar disponible: la primera consulta responde "Profile not found";
por eso se reintenta y se hace en un hilo aparte (no frena al worker).
"""
from __future__ import annotations

import contextlib
import json
import threading
import time
from datetime import datetime, timedelta, timezone

from app.gee import config

CUOTA_HORAS_COMMUNITY = 150.0  # plan noncommercial Community, por mes
_LOCK = threading.Lock()


_SUFIJOS = {"k": 1e3, "M": 1e6, "G": 1e9}


def _valor_eecu(celda: str) -> float:
    """'0.013' -> 0.013; '1.2k' -> 1200 (la tabla abrevia como en PeakMem); '-' u otra cosa -> 0."""
    mult = _SUFIJOS.get(celda[-1:], 1.0)
    num = celda[:-1] if mult != 1.0 else celda
    try:
        v = float(num) * mult
    except ValueError:
        return 0.0
    return v if v == v and v >= 0 else 0.0


def sumar_eecu(texto_perfil) -> float:
    """Suma la columna EECU·s de la tabla de `Profile.getProfiles`. Robusta: cualquier cosa
    que no parezca la tabla (None, sin encabezado EECU, filas raras) suma 0.0."""
    if not isinstance(texto_perfil, str):
        return 0.0
    lineas = texto_perfil.splitlines()
    if not lineas or "EECU" not in lineas[0]:
        return 0.0
    total = 0.0
    for linea in lineas[1:]:
        partes = linea.split()
        if partes:
            total += _valor_eecu(partes[0])
    return total


def _zona_pacifico():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("America/Los_Angeles")
    except Exception:  # sin tzdata (Windows sin el paquete): UTC-8 fijo
        return timezone(timedelta(hours=-8))


def mes_actual(ahora: datetime | None = None) -> str:
    """'YYYY-MM' según la hora del Pacífico (la cuota se reinicia el día 1 a medianoche allá)."""
    ahora = ahora or datetime.now(timezone.utc)
    if ahora.tzinfo is None:
        ahora = ahora.replace(tzinfo=timezone.utc)
    return ahora.astimezone(_zona_pacifico()).strftime("%Y-%m")


def _ruta():
    return config._dir_config() / "uso_ee.json"


def _leer() -> dict:
    try:
        datos = json.loads(_ruta().read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def _entrada(datos: dict, project: str) -> dict:
    e = datos.get(project)
    if not isinstance(e, dict):
        e = {}
        datos[project] = e
    return e


def _acumular(project: str, eecu_s: float, consultas: int, task_id: str | None = None) -> bool:
    """Suma al mes actual. Con `task_id`, ignora uno ya sumado. Devuelve si sumó."""
    if not project or eecu_s < 0:
        return False
    with _LOCK:
        datos = _leer()
        e = _entrada(datos, project)
        if task_id is not None:
            tareas = e.get("tareas")
            if not isinstance(tareas, list):
                tareas = []
            if task_id in tareas:
                return False
            tareas.append(task_id)
            e["tareas"] = tareas
        m = e.get(mes_actual())
        if not isinstance(m, dict):
            m = {}
        m["eecu_s"] = float(m.get("eecu_s", 0.0) or 0.0) + eecu_s
        m["consultas"] = int(m.get("consultas", 0) or 0) + consultas
        e[mes_actual()] = m
        config.escribir_json_atomico(_ruta(), datos)
        return True


def uso_mes(project: str | None) -> tuple[float, int]:
    """(eecu_s, consultas) acumulados del mes actual para el proyecto. Archivo ausente/corrupto → (0, 0)."""
    if not project:
        return (0.0, 0)
    try:
        with _LOCK:
            m = _leer().get(project, {}).get(mes_actual(), {})
        return (float(m.get("eecu_s", 0.0)), int(m.get("consultas", 0)))
    except (AttributeError, TypeError, ValueError):
        return (0.0, 0)


def sumar_tarea(project: str | None, task_id: str, eecu_s) -> bool:
    """Suma el cómputo de un export batch terminado (dedupe por id de tarea). Nunca propaga."""
    try:
        if not project or not task_id or eecu_s is None:
            return False
        return _acumular(project, float(eecu_s), 0, task_id=str(task_id))
    except Exception:
        return False


def _pedir_perfiles(ids: list[str]) -> str:
    import ee
    ultimo = None
    time.sleep(0.5)   # el primer intento casi siempre responde 'Profile not found'
    for espera in (0.5, 1.0, 1.5, 2.0, None):
        try:
            return ee.ApiFunction.call_("Profile.getProfiles", ids).getInfo()
        except Exception as exc:  # el perfil tarda en estar disponible
            ultimo = exc
            if espera is None:
                break
            time.sleep(espera)
    raise ultimo  # type: ignore[misc]


def _procesar(project: str, ids: list[str]) -> None:
    try:
        eecu = sumar_eecu(_pedir_perfiles(ids))
        _acumular(project, eecu, len(ids))
    except Exception:
        pass  # el contador jamás rompe nada


def _lanzar(project: str, ids: list[str]) -> None:
    threading.Thread(target=_procesar, args=(project, ids), daemon=True, name="uso-eecu").start()


class Medicion:
    """Resultado de `medir(sincrono=True)`: `eecu_s` queda lleno al salir del bloque (None = sin medir)."""
    eecu_s: float | None = None


@contextlib.contextmanager
def medir(sincrono: bool = False):
    """Envuelve llamadas ee con `ee.data.profiling` y acumula el EECU-s del proyecto vinculado.
    Nunca propaga errores propios; las excepciones del cuerpo pasan intactas.
    Con `sincrono=True` espera el perfil al salir (~1-2 s) y deja el total en `Medicion.eecu_s`
    (para mostrárselo al usuario); sin él, el perfil se procesa en un hilo aparte."""
    med = Medicion()
    try:
        import ee
        project = config.leer_project()
        ids: list[str] = []
        cm = ee.data.profiling(ids.append) if project else None
    except Exception:
        project, ids, cm = None, [], None
    if cm is None:
        yield med
        return
    try:
        cm.__enter__()
    except Exception:
        yield med
        return
    try:
        yield med
    finally:
        try:
            cm.__exit__(None, None, None)
            if ids and sincrono:
                try:
                    med.eecu_s = sumar_eecu(_pedir_perfiles(list(ids)))
                    _acumular(project, med.eecu_s, len(ids))
                except Exception:
                    med.eecu_s = None   # el contador jamás rompe nada
            elif ids:
                _lanzar(project, list(ids))
        except Exception:
            pass
