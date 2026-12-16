"""Onboarding OAuth + Cloud project + persistencia — F2 [decisión #2]."""
from pathlib import Path

import ee

from . import config


class ErrorAuthGEE(Exception):
    """No se pudo dejar una sesión de GEE inicializada."""


def intentar_inicializar(project_id: str) -> bool:
    """Prueba ee.Initialize con el project dado. True si quedó lista la sesión."""
    try:
        ee.Initialize(project=project_id)
        return True
    except Exception:
        return False


def reiniciar_sesion() -> None:
    """Descarta el estado de ee.Initialize de este proceso (no toca archivos ni la nube)."""
    try:
        ee.Reset()
    except Exception:
        pass


def ruta_credenciales() -> Path:
    """Archivo donde la librería earthengine guarda el inicio de sesión de esta PC."""
    return Path(ee.oauth.get_credentials_path())


def hay_credenciales(ruta: Path | None = None) -> bool:
    return Path(ruta or ruta_credenciales()).is_file()


def cerrar_sesion_local(ruta: Path | None = None) -> bool:
    """Borra el archivo de credenciales local. True si existía y se borró; nada en la nube."""
    ruta = Path(ruta or ruta_credenciales())
    if not ruta.is_file():
        return False
    ruta.unlink()
    return True


def autenticar_localhost() -> None:
    """Flujo OAuth de escritorio: abre el browser, sin copiar/pegar [HALLAZGO-1.5]."""
    ee.Authenticate(auth_mode="localhost")


def asegurar_sesion(project_id: str | None = None) -> str:
    """Deja una sesión de GEE inicializada y devuelve el project usado.

    Orden [decisión #2]: project provisto > persistido; Initialize primero;
    Authenticate(localhost) solo si Initialize falla; persiste el project al final.
    """
    project = project_id or config.leer_project()
    if project is None:
        raise ErrorAuthGEE(
            "No hay Google Cloud project configurado. Pasá --project <id> "
            "(registrá uno noncommercial en code.earthengine.google.com/register "
            "y habilitá la Earth Engine API)."
        )

    if intentar_inicializar(project):
        config.guardar_project(project)
        return project

    # Initialize falló → credenciales ausentes/vencidas: autenticar y reintentar.
    autenticar_localhost()
    if intentar_inicializar(project):
        config.guardar_project(project)
        return project

    raise ErrorAuthGEE(
        f"No se pudo inicializar GEE con el project '{project}' aún después de "
        "autenticar. Verificá que el project exista y tenga la Earth Engine API habilitada."
    )
