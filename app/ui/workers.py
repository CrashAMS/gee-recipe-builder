"""Workers de fondo para no bloquear el hilo Qt — patrón reutilizado por F3b y F4."""
from __future__ import annotations

import dataclasses
import functools
import threading
import uuid
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from app import actualizaciones
from app.dominio import catalogo, serie_csv, tabla_poligonos
from app.dominio.errores import DominioError, FiltroNubesNoDisponible
from app.dominio.periodos import periodos
from app.dominio.serie_csv import FilaSerie
from app.dominio.receta import Producto, Receta, bandas_comparacion
from app.gee import auth, config, ejecutor, uso
from app.gee.auth import ErrorAuthGEE
from app.gee.errores import ErrorEjecucionGEE
from app.gee.exportador import ConfigExport, ConfigExportTabla, ExportadorGEE, es_error_de_cuota


def solicitud_desde_receta(receta: Receta) -> "ejecutor.SolicitudEjecucion":
    """Adapter Receta (F1) → SolicitudEjecucion (F2) — decisión #8 de F2 lo asigna a F3a.

    Único lugar donde el GeoJSON dict de F1 se convierte a ee.Geometry.
    Requiere sesión GEE ya inicializada (llamar después de auth.asegurar_sesion).
    """
    import ee  # import tardío: solo cuando ya hay sesión GEE

    elevacion = receta.fuente == "elevacion"
    prop_nubes = None if elevacion else catalogo.propiedad_nubes(receta.sensor)
    if receta.max_nubes_pct is not None and prop_nubes is None:
        raise FiltroNubesNoDisponible(
            f"El sensor {receta.sensor} no tiene propiedad de % de nubes: no se puede filtrar por escena.")

    return ejecutor.SolicitudEjecucion(
        collection_id=receta.sensor,
        aoi=ee.Geometry(receta.geometria),      # F1 entrega GeoJSON dict, nunca ee.Geometry
        fecha_inicio=receta.fecha_inicio,
        fecha_fin=receta.fecha_fin,
        indices=list(receta.indices),
        mascara_nubes=receta.mascara_nubes,
        reduccion=receta.composicion.value,     # enum de F1 → string que _REDUCTORES de F2 conoce
        scale=receta.escala,
        params_indice=dict(receta.parametros),
        propiedad_nubes=prop_nubes,
        max_nubes_pct=receta.max_nubes_pct,
        fuente=receta.fuente,
        fecha_inicio_2=receta.fecha_inicio_2,      # solo con producto comparación (None en el resto)
        fecha_fin_2=receta.fecha_fin_2,
        periodo=receta.periodo,
        imagenes_serie=receta.imagenes_serie,
        resumen_zona=receta.resumen_zona,
        archivos=receta.archivos,
    )


# Serializa Initialize/OAuth entre TODOS los workers: evita Initialize concurrentes y
# más de un flujo OAuth en el browser (B2).
_LOCK_SESION = threading.Lock()


def _medido(run):
    """Decorador de `run`: mide el cómputo EE de todo el cuerpo (contador aproximado, nunca falla)."""
    @functools.wraps(run)
    def envuelto(self):
        with uso.medir():
            return run(self)
    return envuelto


class SinSesionSilenciosa(Exception):
    """Disparo automático (no interactivo) sin sesión GEE: terminar sin OAuth ni diálogo."""


def _sesion(project_id: str | None, interactivo: bool = True) -> None:
    """Política única de sesión (B2), siempre bajo `_LOCK_SESION`.
    Interactivo (acción del usuario): `asegurar_sesion` (puede abrir OAuth).
    Automático (debounce): solo `intentar_inicializar`; sin sesión → `SinSesionSilenciosa`."""
    with _LOCK_SESION:
        if interactivo:
            auth.asegurar_sesion(project_id)
            return
        project = project_id or config.leer_project()
        if not project or not auth.intentar_inicializar(project):
            raise SinSesionSilenciosa()


class SenalesWorker(QObject):
    """Señales de un worker. QRunnable no puede tener señales propias, por eso este QObject."""
    terminado = Signal(object)   # payload de éxito (ej. ruta del .tif)
    error = Signal(str, str)     # (tipo, mensaje_accionable)
    finalizado = Signal()        # se emite SIEMPRE (éxito o error) para rehabilitar la UI


class WorkerDescarga(QRunnable):
    """Asegura sesión GEE y baja la receta a `destino`. Corre en QThreadPool."""

    def __init__(self, receta: Receta, destino: Path, project_id: str | None = None) -> None:
        super().__init__()
        self.receta = receta
        self.destino = destino
        self.project_id = project_id   # None → asegurar_sesion usa el project persistido en config
        self.senales = SenalesWorker()

    @Slot()
    @_medido
    def run(self) -> None:
        try:
            _sesion(self.project_id)   # Initialize primero; browser solo la 1ª vez
            sol = solicitud_desde_receta(self.receta)
            ruta = ejecutor.ejecutar_a_disco(sol, str(self.destino))
            self.senales.terminado.emit(ruta)
        except ErrorAuthGEE as e:
            self.senales.error.emit("auth", str(e))
        except ErrorEjecucionGEE as e:
            self.senales.error.emit(type(e).__name__, str(e))
        except Exception as e:  # noqa: BLE001 — todo fallo vuelve a la UI, el worker no muere en silencio
            self.senales.error.emit("inesperado", str(e))
        finally:
            self.senales.finalizado.emit()


class WorkerPreview(QRunnable):
    """Genera la imagen del preview en QThreadPool — mismo patrón robusto que WorkerDescarga.
    Todo el pipeline GEE (auth + imagen + stretch + computePixels) corre en este único hilo y se
    mide con `uso.medir(sincrono=True)`. `terminado` emite un `PreviewResultado` (con `eecu_s`).
    `vis_params` (min/max/palette) es el override manual de la UI: con él no se estira.
    Sin él se estira por percentiles usando `paleta`. Solo lo lanza el usuario (botón): sin disparo
    automático, así que siempre usa la sesión interactiva."""

    def __init__(self, receta: Receta, project_id: str | None = None,
                 vis_params: dict | None = None, paleta: list[str] | None = None,
                 banda: str | None = None) -> None:
        super().__init__()
        self.receta = receta
        self.banda = banda   # None = indices[0]; el preview es de UNA sola banda
        self.project_id = project_id
        self.vis_params = vis_params
        self.paleta = paleta
        self.senales = SenalesWorker()

    @Slot()
    def run(self) -> None:
        try:
            with uso.medir(sincrono=True) as medicion:
                resultado = self._calcular()
            resultado = dataclasses.replace(resultado, eecu_s=medicion.eecu_s)
            self.senales.terminado.emit(resultado)
        except ErrorAuthGEE as e:
            self.senales.error.emit("auth", str(e))
        except ErrorEjecucionGEE as e:
            self.senales.error.emit(type(e).__name__, str(e))
        except Exception as e:  # noqa: BLE001
            self.senales.error.emit("inesperado", str(e))
        finally:
            self.senales.finalizado.emit()

    def _calcular(self):
        from app.mapa.preview import VIS_PARAMS_DEFAULT, es_banda_diferencia, imagen_png_para

        _sesion(self.project_id)
        # el preview es de UNA banda de índice: nunca la imagen apilada por período de la serie
        sol = solicitud_desde_receta(self.receta)
        if getattr(sol, "imagenes_serie", False):
            sol = dataclasses.replace(sol, imagenes_serie=False)
        imagen = ejecutor.construir_imagen(sol)
        comparar = self.receta.producto is Producto.COMPARACION
        validas = bandas_comparacion(self.receta.indices) if comparar else self.receta.indices
        banda = self.banda if self.banda is not None else (validas[2] if comparar else validas[0])  # comparación: dX del primero
        if banda not in validas:
            raise ValueError(f"La banda '{banda}' no está en la receta ({validas}).")
        imagen = imagen.select(banda)    # el stretch y computePixels ven una sola banda
        aoi, escala = self.receta.geometria, self.receta.escala
        if self.vis_params is not None:
            return imagen_png_para(imagen, aoi, self.vis_params, auto_stretch=False, escala=escala)
        base = dict(VIS_PARAMS_DEFAULT)
        if self.paleta:
            base["palette"] = list(self.paleta)
        if es_banda_diferencia(banda) and comparar:
            # dX: rango fijo del dominio, SIN percentiles (el ruido sin cambio no debe verse
            # como cambio fuerte). dNBR: asimétrico, con la paleta de blanco en 0.
            from dataclasses import replace
            from app.dominio.avisos import NOTA_DNBR
            from app.dominio.compilador.comentarios import vis_diferencia
            from app.mapa.preview import PALETAS
            base["min"], base["max"], pal_dom = vis_diferencia(banda[1:])
            if banda == "dNBR" and (not self.paleta or list(self.paleta) == PALETAS["diferencia (quemado)"]):
                base["palette"] = pal_dom
            nota = NOTA_DNBR if banda == "dNBR" else (
                f"rango fijo ±{base['max']:g}: los colores no se ajustan a tu zona")
            return replace(imagen_png_para(imagen, aoi, base, auto_stretch=False, escala=escala), nota=nota)
        return imagen_png_para(imagen, aoi, base, auto_stretch=True, escala=escala)


class SenalesProject(QObject):
    validado = Signal(str, bool)   # (project_id, se pudo inicializar Earth Engine con él)


class WorkerValidarProject(QRunnable):
    """Prueba un Cloud project con `intentar_inicializar` fuera del hilo de la UI.
    No guarda nada: guardar es decisión de quien recibe `validado`."""

    def __init__(self, project_id: str) -> None:
        super().__init__()
        self.project_id = project_id
        self.senales = SenalesProject()

    @Slot()
    def run(self) -> None:
        ok = False
        try:
            with _LOCK_SESION:
                auth.reiniciar_sesion()
                if not auth.hay_credenciales():
                    auth.autenticar_localhost()   # sin inicio de sesión no se puede validar el ID
                ok = auth.intentar_inicializar(self.project_id)
        except Exception:  # noqa: BLE001 — cualquier fallo = no se pudo usar
            ok = False
        self.senales.validado.emit(self.project_id, bool(ok))


class SenalesVersion(QObject):
    hay_nueva = Signal(str)   # versión más nueva publicada (sin la 'v')


class WorkerVersionNueva(QRunnable):
    """Consulta el último release fuera del hilo de la UI. Solo emite si hay uno más nuevo;
    sin red o ante cualquier fallo termina en silencio."""

    def __init__(self) -> None:
        super().__init__()
        self.senales = SenalesVersion()

    @Slot()
    def run(self) -> None:
        version = actualizaciones.buscar_version_nueva()
        if version:
            self.senales.hay_nueva.emit(version)


class SenalesConteo(SenalesWorker):
    """Suma `error_gen(generacion, tipo, mensaje)` para conectar a un slot ligado (hilo GUI)."""
    error_gen = Signal(int, str, str)


class WorkerConteo(QRunnable):
    """Cuenta escenas de la receta (total y con < `umbral` % nubes) en QThreadPool.
    `terminado` emite `(generacion, total, con_pocas_nubes)`; la ventana descarta las
    respuestas cuyo token `generacion` ya no es el vigente."""

    def __init__(self, receta: Receta, generacion: int, umbral: int,
                 project_id: str | None = None, interactivo: bool = True) -> None:
        super().__init__()
        self.receta = receta
        self.interactivo = interactivo   # False = disparo automático (debounce): sin OAuth
        self.generacion = generacion
        self.umbral = umbral
        self.project_id = project_id
        self.senales = SenalesConteo()

    def _fallo(self, tipo: str, mensaje: str) -> None:
        self.senales.error.emit(tipo, mensaje)
        self.senales.error_gen.emit(self.generacion, tipo, mensaje)

    @Slot()
    @_medido
    def run(self) -> None:
        try:
            _sesion(self.project_id, self.interactivo)
            sol = solicitud_desde_receta(self.receta)
            total, pocas = ejecutor.contar_imagenes(sol, self.umbral)
            if getattr(self.receta, "producto", None) is Producto.COMPARACION:
                # mismo conteo para el período "después": (gen, antes, pocas_antes, después, pocas_después)
                sol2 = dataclasses.replace(sol, fecha_inicio=self.receta.fecha_inicio_2,
                                           fecha_fin=self.receta.fecha_fin_2)
                total2, pocas2 = ejecutor.contar_imagenes(sol2, self.umbral)
                self.senales.terminado.emit((self.generacion, total, pocas, total2, pocas2))
                return
            self.senales.terminado.emit((self.generacion, total, pocas))
        except SinSesionSilenciosa:   # automático sin sesión: solo el label, sin OAuth ni diálogo
            self._fallo("sin_sesion", "sin sesión GEE")
        except ErrorAuthGEE as e:
            self._fallo("auth", str(e))
        except ErrorEjecucionGEE as e:
            self._fallo(type(e).__name__, str(e))
        except Exception as e:  # noqa: BLE001
            self._fallo("inesperado", str(e))
        finally:
            self.senales.finalizado.emit()


class WorkerConstruirImagenExport(QRunnable):
    """Punto de entrada del camino Drive (F4, DEC-2 de F0): asegura sesión y
    construye la ee.Image de la receta vía `ejecutor.imagen_indice` (el alias
    estable que F2 dejó para consumidores fuera del módulo, sin recomputar
    nada aparte del pipeline puro y determinístico de la receta actual).
    Mismo patrón robusto que WorkerDescarga/WorkerPreview: `terminado` emite
    `(imagen, region)` listo para abrir `DialogoExportDrive` en el hilo Qt."""

    def __init__(self, receta: Receta, project_id: str | None = None) -> None:
        super().__init__()
        self.receta = receta
        self.project_id = project_id
        self.senales = SenalesWorker()

    @Slot()
    @_medido
    def run(self) -> None:
        try:
            _sesion(self.project_id)
            sol = solicitud_desde_receta(self.receta)
            imagen = ejecutor.imagen_indice(sol)
            self.senales.terminado.emit((imagen, sol.aoi))
        except ErrorAuthGEE as e:
            self.senales.error.emit("auth", str(e))
        except ErrorEjecucionGEE as e:
            self.senales.error.emit(type(e).__name__, str(e))
        except Exception as e:  # noqa: BLE001
            self.senales.error.emit("inesperado", str(e))
        finally:
            self.senales.finalizado.emit()


_INTERVALO_POLL_MS = 10_000  # 10 s entre consultas de status (DEC-4 de F0). Configurable.
_PASO_SLEEP_MS = 500         # granularidad del sleep interrumpible

_REINTENTOS_POLL = 3         # B3: reintentos ante error transitorio de red antes de emitir `fallo`
_ESPERA_REINTENTO_MS = 2_000  # espera base; crece x2 por intento (2 s, 4 s, 8 s)

_MSG_CUOTA = ("Cuota de tasks de GEE excedida. Esperá a que terminen tasks "
              "en curso o cancelá alguna e intentá de nuevo.\n\nDetalle: {exc}")


class SenalesExport(QObject):
    """Señales de lanzamiento/polling de export (F5: cada emisión identifica su task o worker).
    Conectarlas a métodos de un QObject del hilo Qt (GestorExports): así la conexión
    es encolada y el registro en disco solo se escribe desde el hilo Qt."""
    iniciado = Signal(str, object)   # (task_id, ConfigExport) — el task arrancó OK
    progreso = Signal(str, object)   # (task_id, ProgresoExport) en cada poll
    fallo = Signal(str, str)         # PollerTask: (task_id, msg) · WorkerLanzarExport: (clave, msg)
    finalizado = Signal(str)         # (clave del worker) — SIEMPRE, sea cual sea el desenlace
    sin_sesion = Signal(str)         # PollerTask no interactivo: (task_id) — no hay sesión GEE, sin OAuth


class WorkerLanzarExport(QRunnable):
    """Solo lanza el task (red incluida, para no congelar la UI) y emite `iniciado`
    con su id; el seguimiento lo hace `PollerTask`. Requiere sesión ya inicializada
    (la imagen viene de WorkerConstruirImagenExport). `clave` identifica al worker
    en `fallo`/`finalizado` (todavía no hay task_id cuando falla el lanzamiento)."""

    def __init__(self, image, cfg: ConfigExport, exportador: ExportadorGEE | None = None,
                 clave: str | None = None) -> None:
        super().__init__()
        self.setAutoDelete(False)   # el gestor retiene la referencia hasta `finalizado`
        self._image = image
        self._cfg = cfg
        self._exportador = exportador or ExportadorGEE()
        self.clave = clave or uuid.uuid4().hex
        self.task_id = ""           # se fija antes de emitir `iniciado`
        self.senales = SenalesExport()

    def _lanzar_task(self):
        return self._exportador.lanzar(self._image, self._cfg)

    @Slot()
    def run(self) -> None:
        try:
            try:
                task = self._lanzar_task()
            except Exception as exc:  # noqa: BLE001
                mensaje = _MSG_CUOTA.format(exc=exc) if es_error_de_cuota(exc) else str(exc)
                self.senales.fallo.emit(self.clave, mensaje)
                return
            task_id = getattr(task, "id", "") or ""
            if not task_id:
                self.senales.fallo.emit(self.clave,
                                        "GEE no devolvió el id del task: no se puede seguir.")
                return
            self.task_id = task_id
            self.senales.iniciado.emit(task_id, self._cfg)
        finally:
            self.senales.finalizado.emit(self.clave)


class WorkerLanzarExportTabla(WorkerLanzarExport):
    """Idem `WorkerLanzarExport` para la tabla por polígono (F9): lanza `Export.table.toDrive`.
    `image` es la `ee.FeatureCollection` y `cfg` un `ConfigExportTabla`."""

    def __init__(self, fc, cfg: ConfigExportTabla, exportador: ExportadorGEE | None = None,
                 clave: str | None = None) -> None:
        super().__init__(fc, cfg, exportador=exportador, clave=clave)

    def _lanzar_task(self):
        return self._exportador.lanzar_tabla(self._image, self._cfg)


class PollerTask(QRunnable):
    """Sigue un task por id hasta estado terminal (sirve tras reiniciar la app).
    Interactivo (default, export lanzado por el usuario): `auth.asegurar_sesion` antes de
    consultar (puede abrir el login OAuth). No interactivo (`recuperar()` al abrir la app):
    solo `auth.intentar_inicializar`; sin sesión emite `sin_sesion` y termina sin fallar el
    task ni abrir el browser. Dos flags distintos (decisión 6 F5):
    `detener()` solo corta el polling local (cerrar app) — el task sigue server-side;
    `solicitar_cancelacion()` cancela server-side (`cancelar_por_id`) y sigue poleando
    hasta ver el estado terminal. `finalizado(task_id)` siempre en `finally`."""

    def __init__(self, task_id: str, project_id: str | None = None,
                 exportador: ExportadorGEE | None = None,
                 intervalo_ms: int = _INTERVALO_POLL_MS, interactivo: bool = True) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.task_id = task_id
        self.clave = task_id
        self.project_id = project_id
        self.interactivo = interactivo
        self._exportador = exportador or ExportadorGEE()
        self._intervalo_ms = intervalo_ms
        self._detener = threading.Event()
        self._cancelar = threading.Event()
        self._despertar = threading.Event()
        self._terminado = threading.Event()
        self.senales = SenalesExport()

    def detener(self) -> None:
        self._detener.set()
        self._despertar.set()

    def solicitar_cancelacion(self) -> None:
        self._cancelar.set()
        self._despertar.set()

    def ha_terminado(self) -> bool:
        return self._terminado.is_set()

    def _dormir_interrumpible(self, ms: int) -> None:
        restante = ms
        while restante > 0 and not self._despertar.is_set():
            paso = min(_PASO_SLEEP_MS, restante)
            self._despertar.wait(paso / 1000)
            restante -= paso
        self._despertar.clear()

    def _estado_con_reintentos(self):
        """B3: un error transitorio de red no corta el seguimiento: reintenta
        `_REINTENTOS_POLL` veces con espera creciente; recién después propaga."""
        for intento in range(_REINTENTOS_POLL + 1):
            try:
                return self._exportador.estado_por_id(self.task_id)
            except ErrorAuthGEE:
                raise
            except Exception:  # noqa: BLE001 — red caída / status ilegible
                if intento == _REINTENTOS_POLL:
                    raise
                self._dormir_interrumpible(_ESPERA_REINTENTO_MS * (2 ** intento))
                if self._detener.is_set():
                    return None
        return None

    @Slot()
    def run(self) -> None:
        cancel_enviado = False
        try:
            with _LOCK_SESION:
                if self.interactivo:
                    auth.asegurar_sesion(self.project_id)
                else:
                    project = self.project_id or config.leer_project()
                    if not project or not auth.intentar_inicializar(project):
                        self.senales.sin_sesion.emit(self.task_id)
                        return
            while not self._detener.is_set():
                if self._cancelar.is_set() and not cancel_enviado:
                    try:
                        self._exportador.cancelar_por_id(self.task_id)
                    except Exception as exc:  # noqa: BLE001 — el task sigue vivo: seguir poleando
                        self.senales.fallo.emit(self.task_id, f"No se pudo cancelar: {exc}")
                    cancel_enviado = True
                prog = self._estado_con_reintentos()
                if prog is None:   # detenido durante la espera de un reintento
                    return
                self.senales.progreso.emit(self.task_id, prog)
                if prog.ok and prog.eecu_s:   # contador aproximado: dedupe por id de tarea
                    uso.sumar_tarea(self.project_id or config.leer_project(), self.task_id, prog.eecu_s)
                if prog.terminal:
                    return
                self._dormir_interrumpible(self._intervalo_ms)
        except ErrorAuthGEE as exc:
            self.senales.fallo.emit(self.task_id, f"Sin sesión GEE: {exc}")
        except Exception as exc:  # noqa: BLE001 — red caída / status ilegible a mitad del poll
            self.senales.fallo.emit(self.task_id, f"Se perdió el seguimiento del export: {exc}")
        finally:
            self._terminado.set()
            self.senales.finalizado.emit(self.clave)


class SenalesSerie(QObject):
    """Señales de la serie temporal (F8). Conectarlas a un QObject del hilo Qt (DialogoSerie)."""
    progreso = Signal(int, int, object)   # (i 1-based, total, FilaSerie del período i)
    terminado = Signal(object)            # list[FilaSerie] completa
    cancelado = Signal(object)            # list[FilaSerie] recibidas antes de cancelar
    error = Signal(str, str)              # (tipo, mensaje_accionable)
    finalizado = Signal()                 # SIEMPRE, sea cual sea el desenlace


class WorkerSerieTemporal(QRunnable):
    """Serie temporal de la receta (F8): un `getInfo` por período, secuencial y cancelable
    entre períodos (patrón `PollerTask`: `threading.Event`, `setAutoDelete(False)`).
    Orden: `periodos(...)` primero (`DemasiadosPeriodos` sale por `error` sin tocar GEE),
    sesión bajo `_LOCK_SESION`, `construir_coleccion` una vez y `serie_periodo` por período."""

    def __init__(self, receta: Receta, project_id: str | None = None) -> None:
        super().__init__()
        self.setAutoDelete(False)   # la ventana retiene la referencia hasta `finalizado`
        self.receta = receta
        self.project_id = project_id
        self._cancelar = threading.Event()
        self._terminado = threading.Event()
        self.senales = SenalesSerie()

    def solicitar_cancelacion(self) -> None:
        """Corta antes del próximo período (el `getInfo` en vuelo termina igual)."""
        self._cancelar.set()

    def ha_terminado(self) -> bool:
        return self._terminado.is_set()

    @Slot()
    @_medido
    def run(self) -> None:
        filas: list[FilaSerie] = []
        try:
            r = self.receta
            if r.fuente == "elevacion":     # defensa: Receta ya lo rechaza y la UI deshabilita la serie
                raise ValueError("La elevación no admite serie temporal.")
            lista = periodos(r.fecha_inicio, r.fecha_fin, r.periodo)
            with _LOCK_SESION:
                auth.asegurar_sesion(self.project_id)
            sol = solicitud_desde_receta(r)
            col = ejecutor.construir_coleccion(sol)
            total = len(lista)
            for i, (ini, fin) in enumerate(lista, start=1):
                if self._cancelar.is_set():
                    self.senales.cancelado.emit(list(filas))
                    return
                n, medias, pct = ejecutor.serie_periodo(col, sol, ini, fin)
                fila = FilaSerie(ini, fin, n, medias, pct)
                filas.append(fila)
                self.senales.progreso.emit(i, total, fila)
            self.senales.terminado.emit(list(filas))
        except ErrorAuthGEE as e:
            self.senales.error.emit("auth", str(e))
        except (DominioError, ValueError, ErrorEjecucionGEE) as e:
            self.senales.error.emit(type(e).__name__, str(e))
        except Exception as e:  # noqa: BLE001 — todo fallo vuelve a la UI
            self.senales.error.emit("inesperado", str(e))
        finally:
            self._terminado.set()
            self.senales.finalizado.emit()


class WorkerTabla(QRunnable):
    """Tabla por polígono (F9). `modo` 'local': `getInfo` + CSV en `ruta_csv`; `terminado` emite
    la ruta. `modo` 'drive': arma la `ee.FeatureCollection` y la emite (el export lo lanza el
    `GestorExports`). La rama la elige quien lanza (el nº de features se conoce en el hilo Qt).
    Auth interactiva (`asegurar_sesion`) bajo `_LOCK_SESION`."""

    def __init__(self, receta: Receta, modo: str, ruta_csv: str | Path | None = None,
                 project_id: str | None = None) -> None:
        super().__init__()
        if modo not in ("local", "drive"):
            raise ValueError(f"modo de tabla desconocido: {modo!r} (local | drive)")
        if modo == "local" and not ruta_csv:
            raise ValueError("La rama local necesita la ruta del CSV.")
        self.receta = receta
        self.modo = modo
        self.ruta_csv = ruta_csv
        self.project_id = project_id
        self.senales = SenalesWorker()

    @Slot()
    @_medido
    def run(self) -> None:
        try:
            r = self.receta
            fc = tabla_poligonos.exigir_poligonos(r.features)
            columnas = tabla_poligonos.columnas_para(fc, r.indices)   # conflicto: antes de tocar GEE
            with _LOCK_SESION:
                auth.asegurar_sesion(self.project_id)
            sol = solicitud_desde_receta(r)
            tabla = ejecutor.tabla_poligonos(sol, fc)
            if self.modo == "drive":
                self.senales.terminado.emit(tabla)
                return
            info = tabla.getInfo()
            filas = tabla_poligonos.filas_desde_info(info, columnas)
            serie_csv.escribir_csv(self.ruta_csv, tabla_poligonos.filas_a_texto(filas, columnas))
            self.senales.terminado.emit(str(self.ruta_csv))
        except ErrorAuthGEE as e:
            self.senales.error.emit("auth", str(e))
        except (DominioError, ValueError, ErrorEjecucionGEE) as e:
            self.senales.error.emit(type(e).__name__, str(e))
        except OSError as e:
            self.senales.error.emit("OSError", f"No se pudo escribir el CSV: {e}")
        except Exception as e:  # noqa: BLE001 — todo fallo vuelve a la UI
            self.senales.error.emit("inesperado", str(e))
        finally:
            self.senales.finalizado.emit()
