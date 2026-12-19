"""Persistencia del Google Cloud project elegido — F2."""
import json
import os
import tempfile
import time
from pathlib import Path

_APP = "gee-recipe-builder"


def _dir_config() -> Path:
    if os.name == "nt":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / _APP


def escribir_json_atomico(ruta: Path, datos) -> None:
    """Escribe `datos` como JSON sin dejar el archivo a medias: tmp en el mismo directorio
    + `os.replace`. Reintenta una vez si Windows lo tiene tomado."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, prefix=ruta.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(datos, f, indent=2, ensure_ascii=False)
        try:
            os.replace(tmp, ruta)
        except PermissionError:
            time.sleep(0.1)
            os.replace(tmp, ruta)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _ruta_config() -> Path:
    return _dir_config() / "config.json"


def leer_project() -> str | None:
    ruta = _ruta_config()
    if not ruta.exists():
        return None
    try:
        return json.loads(ruta.read_text(encoding="utf-8")).get("project")
    except (json.JSONDecodeError, OSError):
        return None


def guardar_project(project_id: str) -> None:
    d = _dir_config()
    d.mkdir(parents=True, exist_ok=True)
    ruta = _ruta_config()
    datos = {}
    if ruta.exists():
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            datos = {}
    datos["project"] = project_id
    ruta.write_text(json.dumps(datos, indent=2), encoding="utf-8")


def olvidar_project() -> None:
    """Borra solo la clave `project` del json (conserva las demás). No toca nada en Google."""
    ruta = _ruta_config()
    if not ruta.exists():
        return
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return
    if isinstance(datos, dict) and "project" in datos:
        del datos["project"]
        escribir_json_atomico(ruta, datos)


def hay_project_configurado() -> bool:
    """Para que la UI (F3a) decida si mostrar el onboarding de project ANTES
    de llamar a `auth.asegurar_sesion` (que si no hay project, levanta `ErrorAuthGEE`)."""
    return leer_project() is not None


def _leer_datos() -> dict:
    try:
        datos = json.loads(_ruta_config().read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def leer_preview_activo() -> bool:
    """¿La vista previa del mapa está habilitada? Default True; solo un `false` explícito la apaga."""
    return _leer_datos().get("preview_activo") is not False


def guardar_preview_activo(activo: bool) -> None:
    """Persiste la preferencia (JSON atómico, conserva las demás claves del config)."""
    datos = _leer_datos()
    datos["preview_activo"] = bool(activo)
    escribir_json_atomico(_ruta_config(), datos)
