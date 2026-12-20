# -*- mode: python ; coding: utf-8 -*-
"""Spec de PyInstaller para gee-recipe-builder.

Build:  pyinstaller packaging/gee-recipe-builder.spec --noconfirm
Salida: dist/gee-recipe-builder/gee-recipe-builder.exe

Modo onedir (no onefile) a propósito: QtWebEngine — que el mapa interactivo
necesita — arranca un proceso helper (QtWebEngineProcess.exe) y en onefile eso
implica re-extraer ~400 MB en cada arranque, además de romperse seguido.
Para distribuir un solo archivo, comprimir `dist/gee-recipe-builder/` en un zip.

`GRB_CONSOLE=1` en el entorno construye la variante con consola, útil para ver
tracebacks cuando el .exe muere sin decir nada.
"""
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

RAIZ = Path(SPECPATH).parent
CON_CONSOLA = os.environ.get("GRB_CONSOLE") == "1"

# --- Datos ---------------------------------------------------------------
# El código resuelve estos assets con `Path(__file__).parent / ...`, que en el
# bundle apunta a la copia extraída; por eso el destino replica el layout del
# repo tal cual.
datas = [
    (str(RAIZ / "app" / "dominio" / "catalogo" / "vendor"), "app/dominio/catalogo/vendor"),
    (str(RAIZ / "app" / "mapa" / "assets"), "app/mapa/assets"),
    # Ícono de ventana: app/ui/tema.py lo busca junto a su propio módulo.
    (str(RAIZ / "packaging" / "icon.ico"), "app/ui"),
]

# Catálogos JSON que eemont/ee_extra leen en runtime desde su propio paquete,
# y el bundle de CAs de certifi (requests lo necesita para hablar con GEE).
for paquete in ("eemont", "ee_extra", "certifi"):
    datas += collect_data_files(paquete)

# --- Imports que el análisis estático no ve ------------------------------
# ee_extra despacha por plataforma con importlib, así que ningún import literal
# delata sus submódulos.
hiddenimports = collect_submodules("ee_extra") + [
    "eemont",
    "pyogrio._geometry",
    "pyogrio._io",
]

# Pesan cientos de MB y no se usan: matplotlib entra por geopandas.plot(),
# tkinter por la stdlib, el resto por dependencias de dependencias.
excludes = [
    "tkinter",
    "matplotlib",
    "IPython",
    "notebook",
    "jupyter",
    "pytest",
    "pytest_qt",
    "PyQt5",
    "PyQt6",
    "PySide2",
]

a = Analysis(
    [str(RAIZ / "packaging" / "launcher.py")],
    pathex=[str(RAIZ)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

# --- Poda: archivos que los hooks meten y la app nunca lee -----------------
# Cada uno verificado; el antivirus escanea cada archivo en la primera apertura,
# así que sobran ~3.250 de ~4.580. NO sacar:
#   - las DLLs Qt6Quick*/Qt6Qml* de la raíz de PySide6: QtWebEngine las carga.
#   - PySide6/translations/qtwebengine_locales/: Chromium lee su .pak de idioma.
#   - tzdata: app/gee/uso.py lo usa vía zoneinfo.
_PODAR = (
    # Módulos QML: la UI es de widgets; ningún import QML se resuelve contra esta
    # carpeta (verificado listando las DLLs cargadas con el mapa abierto).
    "PySide6/qml/",
    # Copias offline de las APIs de Google: ee construye su cliente con
    # static_discovery=False (lo baja de la red) y earthengine ni está entre ellas.
    "googleapiclient/discovery_cache/documents/",
)


def _se_poda(destino: str) -> bool:
    d = destino.replace("\\", "/")
    if d.startswith(_PODAR):
        return True
    # Traducciones de Qt (.qm): solo se cargan instalando un QTranslator y la app
    # no instala ninguno (la UI está escrita en castellano).
    return d.startswith("PySide6/translations/") and d.endswith(".qm")


_antes = len(a.binaries) + len(a.datas)
a.binaries = [e for e in a.binaries if not _se_poda(e[0])]
a.datas = [e for e in a.datas if not _se_poda(e[0])]
print(f"[poda] {_antes - len(a.binaries) - len(a.datas)} archivos fuera del bundle")

pyz = PYZ(a.pure)

# Pantalla de carga: la pinta el bootloader al instante, antes de cargar Python/Qt, y
# la cierra app/ui/ventana_principal.py cuando la ventana ya está a la vista. Sirve
# sobre todo en la primera apertura, cuando el antivirus escanea los miles de DLLs
# del bundle y sin feedback parece que la app no abrió. Imagen: packaging/generar_splash.py.
splash = Splash(
    str(RAIZ / "packaging" / "splash.png"),
    binaries=a.binaries,
    datas=a.datas,
    text_pos=None,
    always_on_top=False,
)

exe = EXE(
    pyz,
    splash,
    a.scripts,
    [],
    exclude_binaries=True,
    name="gee-recipe-builder",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=CON_CONSOLA,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(RAIZ / "packaging" / "icon.ico"),
)

coll = COLLECT(
    exe,
    splash.binaries,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="gee-recipe-builder",
)
