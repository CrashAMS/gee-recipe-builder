"""Ventana principal: [ formulario | visor de script | mapa interactivo (F3b) ]."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QScrollArea, QSplitter,
    QPushButton, QLabel, QFileDialog, QInputDialog, QMessageBox,
    QCheckBox, QComboBox, QDoubleSpinBox, QHBoxLayout, QSlider, QFrame, QSizePolicy,
)
from PySide6.QtCore import Qt, QThreadPool, QTimer

from app.dominio.compilador import comentarios, dialecto_js, dialecto_python
from app import recientes
from app.dominio.errores import ColumnaTablaEnConflicto, DemasiadosPeriodos, RecetaJSONInvalida
from app.dominio.periodos import periodos
from app.dominio import avisos, catalogo, salida_imagenes, tabla_poligonos
from app.dominio.catalogo import elevacion
from app.dominio.receta import Producto, Salida, bandas_comparacion, nombre_bandas
from app.dominio.receta_json import a_json, desde_json
from app.gee import auth, config
from app.gee.exportador import ConfigExportTabla
from app.mapa.preview import (
    PALETAS, es_banda_diferencia, etiqueta_paleta, indice_de_banda_comparacion, paleta_diferencia,
    paleta_por_derivado, paleta_por_dominio, paleta_por_indice, rotulo_banda_comparacion, vis_para_leyenda,
)
from app.mapa.widget_mapa import QtWebEngineNoDisponible, WidgetMapa
from app.ui import tema
from app.ui.dialogos.dialogo_export import DialogoExportDrive
from app.ui.dialogos.dialogo_serie import DialogoSerie
from app.ui.encabezado import Encabezado
from app.ui.gestor_exports import GestorExports
from app.ui.panel_exports import PanelExports
from app.ui.panel_formulario import PanelFormulario
from app.ui.visor_script import VisorScript
from app.ui.workers import (
    WorkerConstruirImagenExport, WorkerConteo, WorkerDescarga, WorkerPreview, WorkerSerieTemporal,
    WorkerTabla, WorkerValidarProject, WorkerVersionNueva,
)

# Debounce del conteo de escenas al cambiar la receta (el preview ya no se auto-refresca: es manual).
_DEBOUNCE_CONTEO_MS = 800
# Opacidad inicial de la capa del preview (%). Duplicada a propósito en mapa.js (`opacidadPreview`).
_OPACIDAD_PREVIEW_DEFAULT = 85
# PERF-3: con una FeatureCollection grande embebida (tabla por polígono) compilar y pintar
# el script en cada tecla bloquea el hilo GUI: se debouncea el visor.
_DEBOUNCE_SCRIPT_MS = 300
_FEATURES_DEBOUNCE_SCRIPT = 50
_TIP_PREVIEW_OFF = "Activá la vista previa para usar esto."
_TIP_BANDA = ("Índice (banda) que se previsualiza en el mapa; "
              "se pueden descargar varios, el mapa muestra uno por vez")
_SIN_ARMAR = object()  # centinela: _actualizar_script() sin argumento arma su propia receta
# Títulos legibles para los errores que emiten los workers (el tipo es el nombre de la
# excepción o una etiqueta: no se muestra). Sin entrada: el título base de cada camino.
_TITULO_ERROR = {
    "ColeccionVacia": "No hay imágenes para esta búsqueda",
    "ComputoDemasiadoGrande": "El cálculo es demasiado grande para Earth Engine",
    "DescargaExcedeLimite": "La imagen supera el límite de descarga directa",
    "BandaAusente": "El índice no se pudo calcular con este sensor",
    "auth": "No se pudo conectar con Earth Engine",
}


def _titulo_error(base: str, tipo: str) -> str:
    return _TITULO_ERROR.get(tipo, base)


# Texto del botón principal según lo que va a ejecutar (portado de la versión local y
# extendido a los productos): serie y tabla no usan la Salida (ver `_ejecutar`).
_TEXTO_EJECUTAR = {
    Salida.DESCARGA: "Ejecutalo por mí  ·  descarga a disco",
    Salida.DRIVE: "Ejecutalo por mí  ·  exportar a Drive / Cloud",
    Salida.PREVIEW: "Ejecutalo por mí  ·  preview en el mapa",
    Producto.SERIE_TEMPORAL: "Ejecutalo por mí  ·  serie temporal",
    Producto.TABLA_POLIGONOS: "Ejecutalo por mí  ·  tabla por polígono",
}
# Comparación antes/después: sí usa la Salida (descarga, Drive o preview).
_TEXTO_COMPARACION = {
    Salida.DESCARGA: "Ejecutalo por mí  ·  comparación a disco",
    Salida.DRIVE: "Ejecutalo por mí  ·  comparación a Drive / Cloud",
    Salida.PREVIEW: "Ejecutalo por mí  ·  comparación en el mapa",
}
_TEXTO_PREVIEW_INICIAL = "Completá la receta y actualizá la vista previa para ver el índice sobre el mapa."
_TEXTO_PREVIEW_DESACTIVADA = "Vista previa desactivada: no usa cómputo de Earth Engine."
_TEXTO_PREVIEW_DESACTUALIZADA = "La receta cambió: actualizá la vista previa"
_TEXTO_PREVIEW_GASTO = ("Cada actualización usa cómputo de tu cuota de Earth Engine "
                        "(más con períodos largos o áreas grandes).")
_TOOLTIP_EECU = ("Segundos de cómputo (EECU): suman todas las máquinas de Earth Engine que trabajan en "
                 "paralelo, no es tiempo de reloj.\nEl plan gratuito (Community) trae 150 h por mes.")
_TEXTO_BTN_PREVIEW = "Actualizar vista previa"
_TEXTO_PROJECT = ("GEE requiere un Cloud project (gratis para uso no comercial).\n"
                  "Registrate en code.earthengine.google.com/register y pegá acá el project ID:")
_MENSAJE_LISTO = "Listo. Armá la receta: el script se actualiza en vivo."


def _nombre_base(receta) -> str:
    """Nombre sugerido de archivo: bandas + fechas; en elevación (sin fechas) bandas + DEM."""
    if receta.fuente == elevacion.FUENTE_ELEVACION:
        return f"{nombre_bandas(receta.indices)}_{receta.sensor}"
    if receta.producto is Producto.SERIE_TEMPORAL:     # imágenes de la serie (el CSV lleva su propio nombre)
        return (f"serie_imagenes_{nombre_bandas(receta.indices)}_{receta.periodo}_"
                f"{receta.fecha_inicio}_{receta.fecha_fin}")
    if receta.producto is Producto.COMPARACION:
        return (f"{nombre_bandas(receta.indices)}_antes_{receta.fecha_inicio}_{receta.fecha_fin}"
                f"_despues_{receta.fecha_inicio_2}_{receta.fecha_fin_2}")
    return f"{nombre_bandas(receta.indices)}_{receta.fecha_inicio}_{receta.fecha_fin}"


def _etiqueta(texto: str) -> QLabel:
    lbl = QLabel(texto)
    lbl.setProperty("rol", "secundario")
    return lbl


class VentanaPrincipal(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("GEE Recipe Builder")
        self.setWindowIcon(tema.icono_app())
        self.resize(1440, 900)
        self.pool = QThreadPool.globalInstance()
        # Recetas en vuelo, para reusar sin recomputar si el camino Drive se
        # ofrece desde el aviso de límite (DEC-2 de F0) o se elige del combo.
        self._receta_en_curso: object | None = None
        self._receta_export_en_curso: object | None = None
        # Serie temporal (F8): un worker cancelable a la vez + su diálogo no modal.
        self._worker_serie: WorkerSerieTemporal | None = None
        self._dialogo_serie: DialogoSerie | None = None
        # Tabla por polígono (F9): receta y carpeta del export a Drive en vuelo.
        self._tabla_en_curso: tuple | None = None

        # --- Zona formulario (con scroll) ---
        self.form = PanelFormulario()
        scroll = QScrollArea()
        scroll.setObjectName("columnaForm")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.form)

        # --- Zona visor + botón ejecutar (primario, ancho completo de la columna) ---
        col_visor = QWidget()
        v = QVBoxLayout(col_visor)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        self.visor = VisorScript()
        v.addWidget(self.visor)
        self.btn_ejecutar = QPushButton(_TEXTO_EJECUTAR[Salida.DESCARGA])
        self.btn_ejecutar.setProperty("variant", "primario")
        self.btn_ejecutar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_ejecutar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ejecutar.clicked.connect(self._ejecutar)
        v.addWidget(self.btn_ejecutar)

        # --- Mapa interactivo (F3b): ocupa todo el alto; abajo, controles del preview ---
        self._mapa = WidgetMapa()
        self.btn_preview = QPushButton(_TEXTO_BTN_PREVIEW)
        self.btn_preview.clicked.connect(lambda: self._lanzar_preview())
        # Vista previa activable: desactivada no hace ninguna llamada a Earth Engine (preferencia persistida).
        self.chk_preview = QCheckBox("Vista previa")
        self.chk_preview.setToolTip("Mostrar el índice sobre el mapa. Cada actualización usa cómputo de "
                                    "Earth Engine; desactivala para no gastar nada.\n" + _TOOLTIP_EECU)
        self.chk_preview.setChecked(config.leer_preview_activo())
        # Explicación del gasto, siempre visible (no solo tooltip).
        self.lbl_gasto = QLabel(_TEXTO_PREVIEW_GASTO)
        self.lbl_gasto.setWordWrap(True)
        self.lbl_gasto.setProperty("rol", "ayuda")
        self.lbl_gasto.setToolTip(_TOOLTIP_EECU)
        self.lbl_desactualizada = QLabel(_TEXTO_PREVIEW_DESACTUALIZADA)
        self.lbl_desactualizada.setProperty("nivel", "aviso")
        self.lbl_desactualizada.setVisible(False)
        self.lbl_costo = QLabel("")
        self.lbl_costo.setProperty("rol", "secundario")
        self.lbl_costo.setToolTip(_TOOLTIP_EECU)
        # Feedback del preview: sin esto, éxito/error del worker solo van a stdout y el
        # usuario no tiene forma de saber si el tile se cargó o falló.
        self.lbl_preview = QLabel(_TEXTO_PREVIEW_INICIAL)
        self.lbl_preview.setWordWrap(True)
        self.lbl_preview.setProperty("estado", "ok")
        # Paleta y rango manual del preview: solo UI, no entran en la Receta ni en los scripts.
        self.combo_paleta = QComboBox()
        for nombre in PALETAS:
            self.combo_paleta.addItem(etiqueta_paleta(nombre), nombre)
        self.spin_min = QDoubleSpinBox()
        self.spin_max = QDoubleSpinBox()
        for sp, tip in ((self.spin_min, "Mínimo del preview"), (self.spin_max, "Máximo del preview")):
            sp.setDecimals(4)
            sp.setRange(-1_000_000.0, 1_000_000.0)
            sp.setToolTip(tip)
            sp.setFixedWidth(96)   # el rango ±1e6 inflaría el ancho sugerido
        self.spin_max.setValue(1.0)
        self.btn_auto = QPushButton("Auto")
        self.btn_auto.setToolTip("Volver al rango automático (percentiles 2-98)")
        # Banda a previsualizar (F7): el preview es de UNA banda; por default indices[0].
        self.combo_banda = QComboBox()
        self.combo_banda.setToolTip(_TIP_BANDA)
        self.combo_banda.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_banda.setMinimumContentsLength(6)
        # Opacidad de la capa del preview: solo cambia cómo se ve, no relanza el cálculo.
        self.slider_opacidad = QSlider(Qt.Orientation.Horizontal)
        self.slider_opacidad.setRange(0, 100)
        self.slider_opacidad.setValue(_OPACIDAD_PREVIEW_DEFAULT)
        self.slider_opacidad.setToolTip("Transparencia del índice sobre el mapa base")
        self.slider_opacidad.setMinimumWidth(90)
        self.lbl_opacidad = QLabel(f"Opacidad {_OPACIDAD_PREVIEW_DEFAULT} %")
        self.lbl_opacidad.setProperty("rol", "secundario")

        cab_mapa = QHBoxLayout()
        titulo_mapa = QLabel("Mapa")
        titulo_mapa.setObjectName("tituloSeccion")
        ayuda_mapa = QLabel("Dibujá un rectángulo o polígono para usarlo como zona")
        ayuda_mapa.setProperty("rol", "ayuda")
        cab_mapa.addWidget(titulo_mapa)
        cab_mapa.addSpacing(10)
        cab_mapa.addWidget(ayuda_mapa)
        cab_mapa.addStretch()
        fila_vis = QHBoxLayout()
        fila_vis.setSpacing(8)
        self.lbl_banda = _etiqueta("Ver en el mapa:")
        fila_vis.addWidget(self.lbl_banda)
        fila_vis.addWidget(self.combo_banda)
        fila_vis.addSpacing(6)
        fila_vis.addWidget(_etiqueta("Paleta"))
        fila_vis.addWidget(self.combo_paleta, 1)
        fila_preview = QHBoxLayout()
        fila_preview.setSpacing(8)
        fila_preview.addWidget(self.chk_preview)
        fila_preview.addWidget(self.btn_preview)
        fila_preview.addWidget(self.lbl_costo)
        fila_preview.addStretch()
        fila_rango = QHBoxLayout()
        fila_rango.setSpacing(8)
        fila_rango.addWidget(_etiqueta("Rango"))
        fila_rango.addWidget(self.spin_min)
        fila_rango.addWidget(_etiqueta("a"))
        fila_rango.addWidget(self.spin_max)
        fila_rango.addWidget(self.btn_auto)
        fila_rango.addSpacing(10)
        fila_rango.addWidget(self.lbl_opacidad)
        fila_rango.addWidget(self.slider_opacidad, 1)
        panel_mapa = QFrame()
        panel_mapa.setObjectName("panelMapa")
        lay_mapa = QVBoxLayout(panel_mapa)
        lay_mapa.setContentsMargins(14, 12, 14, 12)
        lay_mapa.setSpacing(10)
        lay_mapa.addLayout(cab_mapa)
        lay_mapa.addWidget(self._mapa, 1)
        lay_mapa.addLayout(fila_vis)
        lay_mapa.addLayout(fila_rango)
        lay_mapa.addLayout(fila_preview)
        lay_mapa.addWidget(self.lbl_gasto)
        lay_mapa.addWidget(self.lbl_desactualizada)
        lay_mapa.addWidget(self.lbl_preview)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(scroll)
        splitter.addWidget(col_visor)
        splitter.addWidget(panel_mapa)
        # Proporciones ~28/33/39: el mapa lleva más controles de preview que en la versión
        # local. Los stretch factors reparten el espacio extra en la misma proporción.
        splitter.setSizes([400, 460, 560])
        splitter.setStretchFactor(0, 28)
        splitter.setStretchFactor(1, 33)
        splitter.setStretchFactor(2, 39)

        self.encabezado = Encabezado()
        # Aviso "sin cuenta" del visor: se resincroniza cada vez que el encabezado relee el project.
        self.encabezado.proyecto_actualizado.connect(self._sincronizar_aviso_cuenta)
        self._sincronizar_aviso_cuenta()
        raiz = QWidget()
        raiz.setObjectName("raiz")
        lay_raiz = QVBoxLayout(raiz)
        lay_raiz.setContentsMargins(0, 0, 0, 0)
        lay_raiz.setSpacing(0)
        lay_raiz.addWidget(self.encabezado)
        contenido = QVBoxLayout()
        contenido.setContentsMargins(16, 16, 16, 12)
        contenido.addWidget(splitter)
        lay_raiz.addLayout(contenido, 1)
        self.setCentralWidget(raiz)
        self.statusBar().showMessage(_MENSAJE_LISTO)
        # Exports (F5): el gestor es dueño del ciclo de vida (sobrevive al diálogo);
        # el panel es un dock no modal oculto por defecto (Ver → Exports).
        self.gestor_exports = GestorExports(parent=self)
        self.gestor_exports.lanzado.connect(self._on_export_lanzado)
        self.gestor_exports.fallo_lanzamiento.connect(self._on_export_fallo_lanzamiento)
        self.panel_exports = PanelExports(self.gestor_exports, self)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.panel_exports)
        self.panel_exports.hide()
        self._armar_menu()

        self._ejecutando = False        # True entre el texto de progreso y `_on_fin`
        self._sin_indices = False       # True: el botón principal está deshabilitado por falta de índices
        self._override_vis = False      # True: el preview usa min/max de los spinbox (sin stretch)
        self._dominio_paleta: str | None = None
        self._ultimo_resultado = None
        # --- Wiring de actualización en vivo ---
        self._receta_script_pendiente = None
        self._debounce_script = QTimer(self)
        self._debounce_script.setSingleShot(True)
        self._debounce_script.setInterval(_DEBOUNCE_SCRIPT_MS)
        self._debounce_script.timeout.connect(self._on_debounce_script)
        self.form.cambiado.connect(self._on_form_cambiado)
        self.visor.dialecto_cambiado.connect(self._actualizar_script)
        self.form.combo_salida.currentIndexChanged.connect(self._sincronizar_texto_ejecutar)
        self.form.combo_producto.currentIndexChanged.connect(self._sincronizar_texto_ejecutar)
        self._on_form_cambiado()
        self._sincronizar_texto_ejecutar()

        # --- Wiring AOI dibujada en el mapa → SelectorAOI (F3b) ---
        self._mapa.aoi_dibujada.connect(self.form.selector_aoi.set_geometria_dibujada)
        self._mapa.aoi_borrada.connect(lambda: self.form.selector_aoi.set_geometria_dibujada(None))
        self.form.selector_aoi.bbox_dibujable.connect(self._mostrar_bbox_en_mapa)

        # --- Wiring preview: SOLO manual (botón). Un cambio de receta o de los controles del preview
        # no llama a Earth Engine: marca la vista previa como desactualizada y resalta el botón.
        # `_preview_en_curso` evita lanzar previews solapados: `finalizado` lo baja siempre.
        self._preview_en_curso = False
        self._preview_descartar = False  # el resultado en vuelo es de otro proyecto/estado: se tira
        self._banda_en_vuelo: str | None = None
        self._preview_resuelto = False
        self._preview_desactualizada = False
        self._hubo_preview = False   # hasta la 1ª vista previa no se avisa que "la receta cambió"
        self.form.cambiado.connect(self._marcar_desactualizada)
        self.chk_preview.toggled.connect(self._on_preview_toggled)
        self._sincronizar_preview_activo()
        # Conteo de escenas (F4): debounce propio + token de generación (sin flag anti-solape):
        # cada lanzamiento incrementa `_gen_conteo` y se descarta toda respuesta con token viejo.
        self._gen_conteo = 0
        self._validando_project = False
        self._token_validacion = 0
        self._token_project = 0   # invalida una validación de proyecto en vuelo
        self._umbral_conteo = 0
        self._debounce_conteo = QTimer(self)
        self._debounce_conteo.setSingleShot(True)
        self._debounce_conteo.setInterval(_DEBOUNCE_CONTEO_MS)
        self._debounce_conteo.timeout.connect(self._lanzar_conteo)
        self.form.cambiado.connect(self._debounce_conteo.start)
        self.combo_paleta.currentIndexChanged.connect(self._on_paleta_cambiada)
        self.combo_banda.currentIndexChanged.connect(self._on_banda_cambiada)
        self.spin_min.valueChanged.connect(self._on_rango_manual)
        self.spin_max.valueChanged.connect(self._on_rango_manual)
        self.btn_auto.clicked.connect(self._on_auto)
        self.slider_opacidad.valueChanged.connect(self._on_opacidad)
        self._sincronizar_rango_inicial()
        self._sincronizar_paleta_dominio()
        # Recuperación de exports pendientes, diferida para no demorar la apertura.
        QTimer.singleShot(0, self, self._recuperar_exports)

        print("VentanaPrincipal lista — form poblado, visor inicializado, mapa embebido")

    def _texto_ejecutar(self) -> str:
        producto = self.form.producto_actual()
        if producto not in (Producto.IMAGEN, Producto.COMPARACION):
            return _TEXTO_EJECUTAR[producto]
        try:
            salida = Salida(self.form.combo_salida.currentData())
        except ValueError:
            salida = Salida.DESCARGA
        return (_TEXTO_COMPARACION if producto is Producto.COMPARACION else _TEXTO_EJECUTAR)[salida]

    def _sincronizar_texto_ejecutar(self, *_args) -> None:
        """Etiqueta del botón principal = lo que va a ejecutar. Con una ejecución en vuelo
        (botón deshabilitado, texto de progreso) no se pisa: `_on_fin` la restaura."""
        if not self.btn_ejecutar.isEnabled():
            return
        self.btn_ejecutar.setText(self._texto_ejecutar())

    def buscar_version_nueva(self) -> None:
        """Consulta en segundo plano si hay un release más nuevo y, si lo hay, lo avisa en el
        encabezado. La llama `main()` al arrancar (no el constructor: los tests no tocan la red)."""
        worker = WorkerVersionNueva()
        worker.senales.hay_nueva.connect(self.encabezado.mostrar_version_nueva)
        self.pool.start(worker)

    def _sincronizar_aviso_cuenta(self) -> None:
        """Sin project configurado el visor aclara que el script se arma y copia igual."""
        self.visor.mostrar_aviso_sin_cuenta(not config.hay_project_configurado())

    def _pedir_project(self) -> bool:
        """Onboarding del Cloud project (decisión #11). Devuelve True si quedó uno guardado."""
        pid, ok = QInputDialog.getText(
            self, "Google Cloud project",
            _TEXTO_PROJECT)
        if not ok or not pid.strip():
            return False
        config.guardar_project(pid.strip())
        self.encabezado.actualizar()
        return True

    # ---- Proyecto de Earth Engine: cambiar / desvincular / cerrar sesión ----

    def _conectar_acciones_project(self) -> None:
        enc = self.encabezado
        enc.act_configurar.triggered.connect(self._configurar_project)
        enc.act_desvincular.triggered.connect(self._desvincular_project)
        enc.act_cerrar_sesion.triggered.connect(self._cerrar_sesion_google)

    def _limpiar_estado_proyecto(self) -> None:
        """Lo que dependía del proyecto anterior: preview del mapa, conteo y preview en vuelo."""
        self._mapa.limpiar_preview()
        self._ultimo_resultado = None
        self._gen_conteo += 1
        self.form.lbl_conteo.setText("")
        tema.marcar(self.form.lbl_conteo, "nivel", "")
        if self._preview_en_curso:      # su resultado es del proyecto viejo: se descarta
            self._preview_descartar = True
        self.lbl_costo.setText("")
        self._preview_desactualizada = False
        if self.chk_preview.isChecked():
            self.lbl_preview.setText(_TEXTO_PREVIEW_INICIAL)
            self.lbl_preview.setToolTip("")
            tema.marcar(self.lbl_preview, "estado", "")
        self._sincronizar_rango_inicial()
        self._sincronizar_preview_activo()

    def _configurar_project(self) -> None:
        if self._validando_project:
            return
        actual = config.leer_project() or ""
        pid, ok = QInputDialog.getText(
            self, "Proyecto de Earth Engine", _TEXTO_PROJECT, text=actual)
        pid = pid.strip()
        if not ok or not pid or pid == actual:
            return
        self._validando_project = True
        self._token_validacion = self._token_project
        self.encabezado.act_configurar.setEnabled(False)
        self.statusBar().showMessage(f"Verificando el proyecto {pid}…")
        worker = WorkerValidarProject(pid)
        worker.senales.validado.connect(self._on_project_validado)
        self.pool.start(worker)

    def _on_project_validado(self, pid: str, ok: bool) -> None:
        self._validando_project = False
        self.encabezado.act_configurar.setEnabled(True)
        if self._token_validacion != self._token_project:
            return      # desvinculó o cerró sesión mientras se validaba: no se guarda
        if not ok:
            self.statusBar().showMessage("No se cambió el proyecto.", 8000)
            QMessageBox.warning(
                self, "Proyecto de Earth Engine",
                f"No se pudo usar {pid}: revisá el ID y que tenga Earth Engine habilitado.")
            return
        config.guardar_project(pid)
        self._limpiar_estado_proyecto()
        self.encabezado.actualizar()
        self.statusBar().showMessage(f"Proyecto de Earth Engine: {pid}.", 8000)

    def _confirmar(self, titulo: str, texto: str) -> bool:
        r = QMessageBox.question(self, titulo, texto,
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                 QMessageBox.StandardButton.No)
        return r == QMessageBox.StandardButton.Yes

    def _olvidar_project(self) -> None:
        self._token_project += 1
        config.olvidar_project()
        auth.reiniciar_sesion()
        self._limpiar_estado_proyecto()
        self.encabezado.actualizar()

    def _desvincular_project(self) -> None:
        actual = config.leer_project()
        if not actual:
            return
        if not self._confirmar(
                "Desvincular proyecto",
                f"La app va a olvidar el proyecto {actual}. Tu proyecto en Google no se borra "
                "ni cambia; la próxima vez que calcules te lo pide de nuevo."):
            return
        self._olvidar_project()
        self.statusBar().showMessage("Proyecto desvinculado.", 8000)

    def _cerrar_sesion_google(self) -> None:
        if not auth.hay_credenciales():
            self.encabezado.actualizar()
            return
        if not self._confirmar(
                "Cerrar sesión de Google",
                "Borra el inicio de sesión de Earth Engine guardado en esta PC. Otras "
                "herramientas que usen Earth Engine en esta PC (Python, geemap, la línea de "
                "comandos) también van a pedir iniciar sesión de nuevo.\n\n"
                "También se desvincula el proyecto. Nada cambia en la nube. ¿Continuar?"):
            return
        try:
            auth.cerrar_sesion_local()
        except OSError as e:
            QMessageBox.warning(self, "Cerrar sesión de Google",
                                f"No se pudo borrar el archivo de credenciales: {e}")
            self.encabezado.actualizar()
            return
        self._olvidar_project()
        self.statusBar().showMessage("Sesión de Google cerrada en esta PC.", 8000)

    def _armar_menu(self) -> None:
        menu = self.menuBar().addMenu("&Archivo")
        act_guardar = menu.addAction("Guardar receta…")
        act_guardar.setShortcut("Ctrl+S")
        act_guardar.triggered.connect(self._guardar_receta)
        act_abrir = menu.addAction("Abrir receta…")
        act_abrir.setShortcut("Ctrl+O")
        act_abrir.triggered.connect(self._abrir_receta)
        self._menu_recientes = menu.addMenu("Recientes")
        self._menu_recientes.aboutToShow.connect(self._rebuild_recientes)
        menu_ee = menu.addMenu("Proyecto de Earth Engine")
        menu_ee.addAction(self.encabezado.act_configurar)
        menu_ee.addAction(self.encabezado.act_desvincular)
        menu_ee.addSeparator()
        menu_ee.addAction(self.encabezado.act_cerrar_sesion)
        menu_ee.aboutToShow.connect(self.encabezado.actualizar)
        self._conectar_acciones_project()
        menu_ver = self.menuBar().addMenu("&Ver")
        menu_ver.addAction(self.panel_exports.toggleViewAction())

    def _rebuild_recientes(self) -> None:
        self._menu_recientes.clear()
        rutas = recientes.listar()
        if not rutas:
            self._menu_recientes.addAction("(vacío)").setEnabled(False)
        for ruta in rutas:
            act = self._menu_recientes.addAction(Path(ruta).name)
            act.setToolTip(ruta)
            act.triggered.connect(lambda _=False, r=ruta: self._cargar_desde_archivo(r))

    def _guardar_receta(self) -> None:
        receta = self.form.receta_actual()
        if receta is None:
            QMessageBox.warning(self, "Receta incompleta",
                                self.form.ultimo_error()
                                or "Completá índice, sensor y zona antes de guardar.")
            return
        ruta, _ = QFileDialog.getSaveFileName(self, "Guardar receta", "", "Receta (*.json)")
        if not ruta:
            return
        if not ruta.lower().endswith(".json"):
            ruta += ".json"
        try:
            Path(ruta).write_text(a_json(receta, self.form.selector_aoi.descriptor()),
                                  encoding="utf-8")
            recientes.agregar(ruta)
        except OSError as e:
            QMessageBox.critical(self, "No se pudo guardar", str(e))
            return
        self.statusBar().showMessage(f"Receta guardada en {ruta}", 5000)

    def _abrir_receta(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(self, "Abrir receta", "", "Receta (*.json)")
        if ruta:
            self._cargar_desde_archivo(ruta)

    def _cargar_desde_archivo(self, ruta: str) -> None:
        try:
            cargada = desde_json(Path(ruta).read_text(encoding="utf-8"), tolerar_fechas=True)
            avisos = self.form.cargar_receta(cargada)
            recientes.agregar(ruta)
        except (RecetaJSONInvalida, ValueError, OSError) as e:
            QMessageBox.critical(self, "No se pudo abrir la receta", str(e))
            return
        self.statusBar().showMessage(" · ".join(avisos) or f"Receta abierta: {Path(ruta).name}", 8000)

    def _mostrar_bbox_en_mapa(self, caja) -> None:
        """Coordenadas ingresadas a mano: rectángulo en el mapa y mapa centrado (None = quitarlo)."""
        if caja is None:
            if hasattr(self._mapa, "limpiar_bbox"):
                self._mapa.limpiar_bbox()
        elif hasattr(self._mapa, "mostrar_bbox"):
            self._mapa.mostrar_bbox(*caja)

    def _on_form_cambiado(self) -> None:
        """Slot central: arma la receta una sola vez y la reparte a script y estimación."""
        receta = self.form.receta_actual()
        feats = getattr(receta, "features", None) if receta is not None else None
        if feats is not None and len(feats.get("features", ())) > _FEATURES_DEBOUNCE_SCRIPT:
            self._receta_script_pendiente = receta
            self._debounce_script.start()
        else:
            self._debounce_script.stop()
            self._receta_script_pendiente = None
            self._actualizar_script(receta)
        self.form.actualizar_estimacion(receta)
        self._sincronizar_barra_estado(receta)
        self._override_vis = False        # cambio de receta: el rango vuelve a automático
        self._ultimo_resultado = None
        self._repoblar_combo_banda()
        self._sincronizar_rango_inicial()
        self._sincronizar_paleta_dominio()
        self._sincronizar_habilitacion_ejecutar()

    def _sincronizar_barra_estado(self, receta) -> None:
        """Receta inválida: la barra muestra el motivo en vez de "Listo". Al volver a ser válida
        se restaura "Listo" solo si el mensaje actual es uno de estos (no pisa avisos de ejecución)."""
        if self._ejecutando:
            return
        actual = self.statusBar().currentMessage()
        if receta is None:
            motivo = self.form.motivo_receta_incompleta()
            self.statusBar().showMessage(motivo)
            self._motivo_estado = motivo
        elif actual in (_MENSAJE_LISTO, getattr(self, "_motivo_estado", None)):
            self.statusBar().showMessage(_MENSAJE_LISTO)
            self._motivo_estado = None

    def _sincronizar_habilitacion_ejecutar(self) -> None:
        """Sin ningún índice elegido el botón principal queda deshabilitado (el motivo va en el
        tooltip y en el visor). Con una ejecución en vuelo (texto de progreso) no se toca."""
        motivo = self.form.motivo_bloqueo()
        sin_indices = motivo is not None
        if sin_indices:
            self.btn_ejecutar.setEnabled(False)
            self.btn_ejecutar.setToolTip(motivo)
        elif self._sin_indices and not self._ejecutando:
            self.btn_ejecutar.setEnabled(True)
            self.btn_ejecutar.setToolTip("")
            self._sincronizar_texto_ejecutar()
        self._sin_indices = sin_indices

    def _repoblar_combo_banda(self) -> None:
        """`combo_banda` = índices de la selección; conserva la banda elegida si sigue, si no
        queda en `indices[0]`. Sin señales (el cambio ya viaja por `form.cambiado`)."""
        indices = self.form.indices_seleccionados()
        actual = self.combo_banda.currentData()
        comparar = self.form.producto_actual() is Producto.COMPARACION and not self.form._es_elev()
        # comparación: las bandas de salida (X_antes, X_despues, dX) con rótulo legible;
        # por default la diferencia del primer índice.
        bandas = ([b for i in indices for b in bandas_comparacion([i])] if comparar else list(indices))
        self.combo_banda.blockSignals(True)
        try:
            self.combo_banda.clear()
            for sn in bandas:
                # elevación: el dato es el nombre de la banda; el texto, su rótulo de UI
                if comparar:
                    rotulo = rotulo_banda_comparacion(sn)
                else:
                    rotulo = elevacion.rotulo_derivado(sn) if self.form._es_elev() else sn
                self.combo_banda.addItem(rotulo, sn)
            if actual in bandas:
                self.combo_banda.setCurrentIndex(bandas.index(actual))
            elif comparar and bandas:
                self.combo_banda.setCurrentIndex(2)       # dX del primer índice
        finally:
            self.combo_banda.blockSignals(False)
        # Con un solo índice no hay nada que elegir: queda el rótulo + el nombre, sin desplegable activo.
        self.lbl_banda.setVisible(bool(indices))
        self.combo_banda.setVisible(bool(indices))
        self.combo_banda.setEnabled(len(bandas) > 1 and self.chk_preview.isChecked())

    def _banda_preview(self) -> str | None:
        return self.combo_banda.currentData()

    def _rango_inicial_banda(self) -> tuple[float, float] | None:
        """Rango por defecto de la banda a ver: el mismo que usa el script (comentarios.vis_params_banda)."""
        banda = self._banda_preview()
        if not banda:
            return None
        if self.form._es_elev():
            mn, mx, _ = comentarios.vis_params_banda(banda, terreno=True)
        elif self.form.producto_actual() is Producto.COMPARACION:
            base = indice_de_banda_comparacion(banda)
            mn, mx, _ = (comentarios.vis_diferencia(base) if es_banda_diferencia(banda)
                         else comentarios.vis_params_banda(base))
        else:
            mn, mx, _ = comentarios.vis_params_banda(banda)
        return float(mn), float(mx)

    def _sincronizar_rango_inicial(self) -> None:
        """Sin vista previa calculada ni rango manual, los spin muestran el rango que pinta el script."""
        if self._override_vis or self._ultimo_resultado is not None:
            return
        rango = self._rango_inicial_banda()
        if rango is None:
            return
        for sp, v in ((self.spin_min, rango[0]), (self.spin_max, rango[1])):
            sp.blockSignals(True)
            sp.setValue(v)
            sp.blockSignals(False)

    def _on_banda_cambiada(self) -> None:
        # Otra banda: el min/max anterior no vale; paleta al default de su dominio y re-preview.
        self._override_vis = False
        self._ultimo_resultado = None
        self._sincronizar_rango_inicial()
        self._sincronizar_paleta_dominio()
        self._marcar_desactualizada()

    def _sincronizar_paleta_dominio(self) -> None:
        """La paleta vuelve al default del dominio solo si el dominio de la banda previsualizada cambió."""
        banda = self._banda_preview()
        if self.form._es_elev():
            if banda is None:
                return
            clave, nombre = f"elevacion:{banda}", paleta_por_derivado(banda)
        else:
            comparar = self.form.producto_actual() is Producto.COMPARACION
            base = indice_de_banda_comparacion(banda) if (comparar and banda) else banda
            ind = catalogo.cargar_catalogo().get(base) if base else self.form._indice_actual()
            if ind is None:
                return
            nombre = paleta_por_indice(ind.short_name, ind.application_domain)
            if comparar and es_banda_diferencia(banda):
                nombre = paleta_diferencia(ind.application_domain)    # divergente centrada en 0
            clave = f"{ind.application_domain}:{nombre}"
        if clave == self._dominio_paleta:
            return
        self._dominio_paleta = clave
        pos = self.combo_paleta.findData(nombre)
        self.combo_paleta.blockSignals(True)
        self.combo_paleta.setCurrentIndex(pos)
        self.combo_paleta.blockSignals(False)

    def _on_paleta_cambiada(self) -> None:
        # Con un preview ya calculado se conserva su min/max vigente (override); sin él, solo
        # cambia la paleta del próximo stretch automático.
        if self._ultimo_resultado is not None:
            self._override_vis = True
        self._marcar_desactualizada()

    def _on_rango_manual(self) -> None:
        self._override_vis = True
        self._marcar_desactualizada()

    def _on_auto(self) -> None:
        self._override_vis = False
        self._sincronizar_rango_inicial()
        self._marcar_desactualizada()

    def _marcar_desactualizada(self, *_args) -> None:
        """La receta o un control del preview cambió desde la última actualización: no se calcula nada,
        solo se resalta el botón y se avisa (con la vista previa desactivada no hay nada que avisar)."""
        if self._preview_desactualizada or not self.chk_preview.isChecked():
            return
        self._preview_desactualizada = True
        self._sincronizar_preview_activo()

    def _on_preview_toggled(self, activa: bool) -> None:
        try:
            config.guardar_preview_activo(activa)
        except OSError as e:     # la preferencia no se pudo guardar: sigue valiendo en esta sesión
            self.statusBar().showMessage(f"No se pudo guardar la preferencia de vista previa: {e}", 8000)
        if not activa:
            self._mapa.limpiar_preview()
            self._ultimo_resultado = None
            self.lbl_costo.setText("")
            self._preview_desactualizada = False
            if self._preview_en_curso:
                self._preview_descartar = True
        else:
            self._preview_desactualizada = True    # lo que había en el mapa ya no se ve: hay que pedirla
            self.lbl_preview.setText(_TEXTO_PREVIEW_INICIAL)
            self.lbl_preview.setToolTip("")
            tema.marcar(self.lbl_preview, "estado", "")
        self._sincronizar_rango_inicial()
        self._sincronizar_preview_activo()
        self._actualizar_script()    # con la vista previa apagada el script comenta el mapa

    def _sincronizar_preview_activo(self) -> None:
        """Estado visible del panel según activada / desactualizada / en vuelo."""
        activa = self.chk_preview.isChecked()
        self.btn_preview.setEnabled(activa and not self._preview_en_curso)
        for w in (self.combo_paleta, self.spin_min, self.spin_max, self.btn_auto, self.slider_opacidad):
            w.setEnabled(activa)
        self.combo_banda.setEnabled(activa and self.combo_banda.count() > 1)
        for w, tip in ((self.combo_paleta, "Paleta de colores del índice sobre el mapa"),
                       (self.spin_min, "Mínimo del preview"), (self.spin_max, "Máximo del preview"),
                       (self.btn_auto, "Volver al rango automático (percentiles 2-98)"),
                       (self.slider_opacidad, "Transparencia del índice sobre el mapa base"),
                       (self.combo_banda, _TIP_BANDA)):
            w.setToolTip(tip if activa else _TIP_PREVIEW_OFF)
        resaltar = activa and self._preview_desactualizada
        tema.marcar(self.btn_preview, "variant", "primario" if resaltar else "")
        self.lbl_desactualizada.setVisible(resaltar and self._hubo_preview)
        if not activa:
            self.lbl_preview.setText(_TEXTO_PREVIEW_DESACTIVADA)
            self.lbl_preview.setToolTip("")
            tema.marcar(self.lbl_preview, "estado", "ok")

    def _on_debounce_script(self) -> None:
        receta, self._receta_script_pendiente = self._receta_script_pendiente, None
        self._actualizar_script(receta)

    def _actualizar_script(self, receta=_SIN_ARMAR) -> None:
        if receta is _SIN_ARMAR:
            receta = self.form.receta_actual()
        if receta is None:
            self.visor.mostrar(f"// {self.form.motivo_receta_incompleta()}")
            return
        try:
            if self.visor.dialecto() == "js":
                script = dialecto_js.compilar(receta, mapa=self.chk_preview.isChecked())
            else:
                script = dialecto_python.compilar(receta, mapa=self.chk_preview.isChecked())
        except Exception as e:  # noqa: BLE001 — un error de compilación se muestra, no crashea la UI
            script = f"// Error al compilar la receta: {e}"
        self.visor.mostrar(script)

    def _ejecutar(self) -> None:
        receta = self.form.receta_actual()
        if receta is None:
            QMessageBox.warning(self, "Receta incompleta",
                                self.form.ultimo_error()
                                or "Completá índice, sensor y zona antes de ejecutar.")
            return
        # Onboarding del Cloud project (decisión #11, PRD user story 10):
        # sin project configurado, asegurar_sesion levantaría ErrorAuthGEE en el worker.
        if not config.hay_project_configurado() and not self._pedir_project():
            return

        # Ruteo por producto: la tabla no usa `salida`; la serie solo con imágenes por período.
        if receta.producto is Producto.SERIE_TEMPORAL:
            self._ejecutar_serie(receta)
            return
        if receta.producto is Producto.TABLA_POLIGONOS:
            self._lanzar_tabla(receta)
            return

        if receta.salida is Salida.DRIVE:
            # Camino directo (F4): el usuario eligió "Drive / Cloud" en el combo.
            self._lanzar_construccion_export(receta)
            return

        if receta.salida is Salida.PREVIEW:
            # FIX-5 (mini-roadmap post-audit de cierre): el combo "Salida" ya
            # ofrecía "Preview en mapa" pero el botón Ejecutar seguía yendo
            # por el flujo de descarga a disco. Reusa el mismo camino que el
            # botón "Actualizar vista previa" del panel de mapa — misma receta,
            # mismo WorkerPreview, mismo feedback en `lbl_preview`.
            if not self.chk_preview.isChecked():
                QMessageBox.information(self, "Vista previa desactivada",
                                        "La vista previa está desactivada para no gastar cómputo de Earth "
                                        "Engine. Activala con la casilla «Vista previa» del panel del mapa.")
                return
            self._lanzar_preview()
            return

        destino = self._pedir_destino_tif(receta)
        if not destino:
            return
        self._descargar_imagenes(receta, destino)

    def _pedir_destino_tif(self, receta) -> str:
        """Diálogo de guardado. Con un GeoTIFF por banda el nombre elegido da también el de la carpeta
        donde se escriben los archivos."""
        if self._es_separados(receta):
            destino, _ = QFileDialog.getSaveFileName(
                self, "Guardar los GeoTIFF (se crea una carpeta con este nombre)",
                f"{_nombre_base(receta)}.tif", "GeoTIFF (*.tif)")
        else:
            destino, _ = QFileDialog.getSaveFileName(self, "Guardar GeoTIFF", "salida.tif",
                                                     "GeoTIFF (*.tif)")
        return destino

    @staticmethod
    def _es_separados(receta) -> bool:
        return receta.archivos == "separados" and len(salida_imagenes.bandas_receta(receta)) > 1

    def _descargar_imagenes(self, receta, destino: str) -> None:
        self._receta_en_curso = receta   # DEC-2 F0: si excede el límite, F4 reusa esta receta
        self.btn_ejecutar.setEnabled(False)
        self.btn_ejecutar.setText("Descargando…")
        self._ejecutando = True
        self.statusBar().showMessage("Descargando el GeoTIFF desde Earth Engine…")
        worker = WorkerDescarga(receta, Path(destino))
        worker.senales.terminado.connect(self._on_ok)
        worker.senales.error.connect(self._on_error)
        worker.senales.finalizado.connect(self._on_fin)
        self.pool.start(worker)

    def _on_ok(self, ruta) -> None:
        self.statusBar().showMessage(f"Descarga lista: {ruta}")
        r = self._receta_en_curso
        if Path(ruta).is_dir() and r is not None and r.archivos == "stack":
            QMessageBox.warning(
                self, "Imágenes sin unir",
                "Las imágenes se descargaron bien, pero no se pudieron unir en un solo GeoTIFF: quedó "
                f"uno por período en la carpeta:\n{ruta}\n\nEl motivo está en no_se_pudo_unir.txt.")
        elif Path(ruta).is_dir():
            QMessageBox.information(self, "Listo", f"Imágenes descargadas (un GeoTIFF por banda) en la carpeta:\n{ruta}")
        else:
            QMessageBox.information(self, "Listo", f"Imagen descargada en:\n{ruta}")

    def _on_error(self, tipo: str, mensaje: str) -> None:
        self.statusBar().showMessage(_titulo_error("La ejecución no terminó", tipo), 10000)
        if tipo == "DescargaExcedeLimite":
            # DEC-2 de F0: en vez de un error crudo, ofrecer el camino Drive de
            # F4 con la MISMA receta (F2 clasificó el límite de 32MB/10000px).
            respuesta = QMessageBox.question(
                self, "Descarga excede el límite",
                f"{mensaje}\n\n¿Exportar a Google Drive en su lugar?",
            )
            if respuesta == QMessageBox.StandardButton.Yes and self._receta_en_curso is not None:
                self._lanzar_construccion_export(self._receta_en_curso)
            return
        QMessageBox.critical(self, _titulo_error("Error", tipo), mensaje)

    def _on_fin(self) -> None:
        self._ejecutando = False
        motivo = self.form.motivo_bloqueo()
        self._sin_indices = motivo is not None
        self.btn_ejecutar.setEnabled(motivo is None)
        self.btn_ejecutar.setToolTip(motivo or "")
        self._sincronizar_texto_ejecutar()

    # ---- serie temporal (F8) ----
    def _serie_en_curso(self) -> bool:
        return self._worker_serie is not None and not self._worker_serie.ha_terminado()

    def _ejecutar_serie(self, receta) -> None:
        """Serie: los valores (gráfico y CSV) de siempre y, con `imagenes_serie`, también las imágenes de
        cada período por la salida elegida (descarga a disco o Drive). El destino se pide antes de lanzar
        nada; si la serie no arranca (en curso, demasiados períodos) tampoco se piden las imágenes."""
        if not receta.imagenes_serie:
            self._lanzar_serie(receta)
            return
        destino = ""
        if receta.salida is Salida.DESCARGA:
            destino = self._pedir_destino_tif(receta)
            if not destino:
                return
        if not self._lanzar_serie(receta):
            return
        if receta.salida is Salida.DRIVE:
            self._lanzar_construccion_export(receta)
        else:
            self._descargar_imagenes(receta, destino)

    def _lanzar_serie(self, receta) -> bool:
        """Valida los períodos en el hilo GUI (sin tocar GEE), abre el diálogo y lanza el worker.
        Devuelve False si no arrancó."""
        if self._serie_en_curso():
            QMessageBox.information(self, "Serie en curso",
                                    "Ya hay una serie calculándose: cancelala o esperá a que termine.")
            if self._dialogo_serie is not None:
                self._dialogo_serie.show()
                self._dialogo_serie.raise_()
            return False
        try:
            lista = periodos(receta.fecha_inicio, receta.fecha_fin, receta.periodo)
        except DemasiadosPeriodos as e:
            QMessageBox.warning(self, "Demasiados períodos", str(e))
            return False
        except ValueError as e:
            QMessageBox.warning(self, "Rango de fechas inválido", str(e))
            return False
        if self._dialogo_serie is not None:
            self._dialogo_serie.close()
            self._dialogo_serie.deleteLater()
        nombre = (f"serie_{nombre_bandas(receta.indices)}_{receta.periodo}_"
                  f"{receta.fecha_inicio}_{receta.fecha_fin}.csv")
        dlg = DialogoSerie(receta.indices, len(lista), sugerencia_csv=nombre, resumen=receta.resumen_zona,
                           composicion=self.form.combo_comp.itemText(
                               self.form.combo_comp.findData(receta.composicion.value)), parent=self)
        worker = WorkerSerieTemporal(receta)
        s = worker.senales
        s.progreso.connect(dlg.on_progreso)
        s.terminado.connect(dlg.on_terminado)
        s.cancelado.connect(dlg.on_cancelado)
        s.error.connect(dlg.on_error)
        s.finalizado.connect(dlg.on_finalizado)
        dlg.cancelacion_pedida.connect(worker.solicitar_cancelacion)
        s.finalizado.connect(lambda: self.statusBar().showMessage("Serie temporal: cálculo finalizado (ver la ventana de la serie).", 8000))
        self._dialogo_serie, self._worker_serie = dlg, worker
        dlg.show()
        self.statusBar().showMessage(f"Calculando la serie temporal: {len(lista)} períodos…")
        self.pool.start(worker)
        return True

    # ---- tabla por polígono (F9) ----
    def _lanzar_tabla(self, receta) -> None:
        """Elige la rama en el hilo Qt (el nº de features se conoce local): ≤ umbral → CSV local;
        más → `Export.table.toDrive` vía el gestor de exports."""
        try:     # colisión de columnas: avisar antes de pedir archivo/carpeta
            tabla_poligonos.columnas_para(receta.features, receta.indices)
        except ColumnaTablaEnConflicto as e:
            QMessageBox.warning(self, "Columna en conflicto", str(e))
            return
        nombre = f"tabla_{_nombre_base(receta)}"
        if tabla_poligonos.es_local(receta.features):
            destino, _ = QFileDialog.getSaveFileName(self, "Guardar tabla CSV", f"{nombre}.csv",
                                                     "CSV (*.csv)")
            if not destino:
                return
            worker = WorkerTabla(receta, "local", destino)
            self._tabla_en_curso = None
        else:
            n = len(receta.features["features"])
            carpeta, ok = QInputDialog.getText(
                self, "Exportar tabla a Drive",
                f"La tabla tiene {n} polígonos (más de {tabla_poligonos.UMBRAL_TABLA_LOCAL}): "
                "se exporta como CSV a Google Drive.\nCarpeta de Drive:", text="GEE_exports")
            if not ok or not carpeta.strip():
                return
            worker = WorkerTabla(receta, "drive")
            self._tabla_en_curso = (receta, nombre, carpeta.strip())
        self.btn_ejecutar.setEnabled(False)
        self.btn_ejecutar.setText("Calculando tabla…")
        self._ejecutando = True
        self.statusBar().showMessage("Calculando la tabla por polígono en Earth Engine…")
        worker.senales.terminado.connect(self._on_tabla_ok)
        worker.senales.error.connect(self._on_tabla_error)
        worker.senales.finalizado.connect(self._on_fin)
        self.pool.start(worker)

    def _on_tabla_ok(self, payload) -> None:
        if self._tabla_en_curso is None:     # rama local: payload = ruta del CSV
            self.statusBar().showMessage(f"Tabla guardada: {payload}")
            QMessageBox.information(self, "Listo", f"Tabla guardada en:\n{payload}")
            return
        receta, nombre, carpeta = self._tabla_en_curso
        self._tabla_en_curso = None
        cfg = ConfigExportTabla(
            descripcion=nombre, prefijo_archivo=nombre, carpeta_drive=carpeta,
            selectors=tuple(tabla_poligonos.columnas_para(receta.features, receta.indices)))
        self.gestor_exports.lanzar_tabla(payload, cfg)

    def _on_tabla_error(self, tipo: str, mensaje: str) -> None:
        self._tabla_en_curso = None
        titulo = _titulo_error("Error en la tabla", tipo)
        self.statusBar().showMessage(titulo, 10000)
        QMessageBox.critical(self, titulo, mensaje)

    # ---- camino Drive/Cloud (F4) ----
    def _lanzar_construccion_export(self, receta) -> None:
        """Construye la ee.Image de `receta` (sin descargarla) y abre el diálogo
        de export a Drive/Cloud Storage con esa imagen (DEC-2 de F0)."""
        self.btn_ejecutar.setEnabled(False)
        self.btn_ejecutar.setText("Preparando export…")
        self._ejecutando = True
        self.statusBar().showMessage("Preparando la imagen para exportar…")
        self._receta_export_en_curso = receta
        worker = WorkerConstruirImagenExport(receta)
        worker.senales.terminado.connect(self._on_imagen_export_lista)
        worker.senales.error.connect(self._on_error_export)
        worker.senales.finalizado.connect(self._on_fin)
        self.pool.start(worker)

    def _on_imagen_export_lista(self, payload) -> None:
        imagen, region = payload
        self.statusBar().showMessage("Imagen lista: completá el diálogo de export.")
        receta = self._receta_export_en_curso
        nombre = _nombre_base(receta)
        dlg = DialogoExportDrive(imagen, region, self.gestor_exports, sugerencia_nombre=nombre,
                                 scale=receta.escala, parent=self, archivos=receta.archivos,
                                 bandas=salida_imagenes.bandas_receta(receta))
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.show()   # no modal (F5): cerrarlo no afecta al export

    def _recuperar_exports(self) -> None:
        """Retoma el seguimiento de exports no terminales del registro (F5). Sin project
        no hay sesión posible: se saltea en silencio."""
        if not config.hay_project_configurado() or not self.gestor_exports.registro.pendientes():
            return
        n = self.gestor_exports.recuperar()
        self.panel_exports.show()
        self.statusBar().showMessage(f"Retomando el seguimiento de {n} export(s) pendiente(s)", 8000)

    def _on_export_lanzado(self, _clave: str, task_id: str) -> None:
        self.panel_exports.show()
        self.statusBar().showMessage(f"Export lanzado (task {task_id}) — ver panel Exports", 8000)

    def _on_export_fallo_lanzamiento(self, _clave: str, mensaje: str) -> None:
        self.statusBar().showMessage(f"No se pudo lanzar el export: {mensaje.splitlines()[0]}", 10000)

    def _on_error_export(self, tipo: str, mensaje: str) -> None:
        titulo = _titulo_error("Error al preparar el export", tipo)
        self.statusBar().showMessage(titulo, 10000)
        QMessageBox.critical(self, titulo, mensaje)

    def _lanzar_preview(self) -> None:
        """Pide UNA imagen de la receta actual y la pinta en el mapa. Solo lo dispara el usuario
        (botón "Actualizar vista previa" o Ejecutar con salida "Preview en mapa"): nada se calcula
        solo. Con la vista previa desactivada no hace ninguna llamada a Earth Engine.

        El pipeline corre en `WorkerPreview` (QThreadPool + señales, mismo patrón robusto que la
        descarga): `finalizado` se emite SIEMPRE (éxito o error), así el botón nunca queda colgado
        en "Generando…". Todo el pipeline GEE va en ese único hilo."""
        if not self.chk_preview.isChecked():
            self._sincronizar_preview_activo()
            return
        if self._preview_en_curso:
            return
        receta = self.form.receta_actual()
        if receta is None:
            QMessageBox.warning(self, "Receta incompleta",
                                self.form.ultimo_error()
                                or "Completá índice, sensor y zona antes de actualizar la vista previa.")
            return
        if not config.hay_project_configurado() and not self._pedir_project():
            return

        paleta = PALETAS[self.combo_paleta.currentData()]
        vis_params = None
        if self._override_vis:
            if self.spin_min.value() >= self.spin_max.value():
                self.lbl_preview.setText("Rango manual inválido: el mínimo debe ser menor que el máximo.")
                tema.marcar(self.lbl_preview, "estado", "error")
                return
            vis_params = {"min": self.spin_min.value(), "max": self.spin_max.value(),
                          "palette": paleta}
        self._preview_en_curso = True
        self._preview_resuelto = False
        self._preview_descartar = False
        self._preview_desactualizada = False   # lo que cambie mientras calcula vuelve a marcarla
        self._banda_en_vuelo = self._banda_preview()   # la leyenda titula la banda calculada
        self.btn_preview.setEnabled(False)
        self.btn_preview.setText("Generando…")
        self.lbl_preview.setText("Generando vista previa… (calculando en GEE, puede tardar unos segundos)")
        tema.marcar(self.lbl_preview, "estado", "trabajando")
        self.statusBar().showMessage("Generando vista previa en Earth Engine…")
        worker = WorkerPreview(receta, vis_params=vis_params, paleta=paleta,
                               banda=self._banda_preview())
        worker.senales.terminado.connect(self._on_preview_ok)
        worker.senales.error.connect(self._on_preview_error)
        worker.senales.finalizado.connect(self._on_preview_fin)
        self.pool.start(worker)

    def _lanzar_conteo(self) -> None:
        """Cuenta escenas (total y con < X % nubes) de la receta actual. Se salta en silencio
        sin receta o sin Cloud project. Los errores van
        a `lbl_conteo`, nunca a un diálogo."""
        receta = self.form.receta_actual()
        if (receta is None or not config.hay_project_configurado()
                or receta.fuente == elevacion.FUENTE_ELEVACION):     # un DEM no tiene escenas que contar
            self._gen_conteo += 1       # invalida cualquier conteo en vuelo
            self.form.lbl_conteo.setText("")
            tema.marcar(self.form.lbl_conteo, "nivel", "")
            return
        self._gen_conteo += 1
        gen = self._gen_conteo
        self.form.lbl_conteo.setText("Contando escenas…")
        tema.marcar(self.form.lbl_conteo, "nivel", "")
        self._umbral_conteo = self.form.umbral_nubes()
        worker = WorkerConteo(receta, gen, self._umbral_conteo, interactivo=False)
        worker.senales.terminado.connect(self._on_conteo_ok)
        worker.senales.error_gen.connect(self._on_conteo_error)
        self.pool.start(worker)

    def _on_conteo_ok(self, payload) -> None:
        gen, total, pocas, *despues = payload
        if gen != self._gen_conteo:
            return                      # respuesta vieja: ya hay un conteo más reciente
        if despues:                     # Comparación: un conteo por período; con 0 se resalta (alerta)
            total2, _pocas2 = despues
            self.form.lbl_conteo.setText(avisos.texto_conteo_comparacion(total, total2))
            tema.marcar(self.form.lbl_conteo, "nivel", "alerta" if 0 in (total, total2) else "")
            return
        tema.marcar(self.form.lbl_conteo, "nivel", "alerta" if total == 0 else "")
        texto = f"{total} escenas"
        if pocas is not None:
            texto += f", {pocas} con < {self._umbral_conteo} % nubes"
        self.form.lbl_conteo.setText(texto)

    def _on_conteo_error(self, gen: int, tipo: str, mensaje: str) -> None:
        if gen != self._gen_conteo:
            return
        self.form.lbl_conteo.setText(f"conteo no disponible: {mensaje}")

    def _on_preview_ok(self, resultado) -> None:
        """`resultado`: PreviewResultado. Pinta la imagen + leyenda, vuelca min/max a los
        spinbox (sin marcar la vista previa como desactualizada) y muestra el costo medido.
        Si el resultado es de otro proyecto o de la vista previa ya desactivada, se descarta."""
        self._preview_resuelto = True
        if self._preview_descartar:
            return
        self._ultimo_resultado = resultado
        self._hubo_preview = True
        if getattr(resultado, "nota", ""):
            nota, aviso = resultado.nota, False       # dX: rango fijo del dominio (sin percentiles)
        elif resultado.estirado:
            nota, aviso = ("colores ajustados a los percentiles 2–98 de la zona; "
                           + avisos.NOTA_COLORES_RELATIVOS), False
        elif self._override_vis:
            nota, aviso = "rango manual", False
        else:
            nota, aviso = "rango fijo: no se pudo ajustar a la zona", True
        leyenda = {**vis_para_leyenda(resultado.vis), "titulo": self._banda_en_vuelo or "",
                   "nota": nota, "nota_aviso": aviso}
        self._mapa.cargar_preview(resultado.png, resultado.bounds, leyenda)
        for sp, clave in ((self.spin_min, "min"), (self.spin_max, "max")):
            sp.blockSignals(True)
            sp.setValue(float(resultado.vis[clave]))
            sp.blockSignals(False)
        eecu = getattr(resultado, "eecu_s", None)
        self.lbl_costo.setText(f"Última actualización: ~{eecu:.2f} s de cómputo" if eecu is not None else "")
        if self.form.producto_actual() is Producto.SERIE_TEMPORAL:
            # el mapa no es la serie: sin esta aclaración parece que la serie "no hizo nada"
            self.lbl_preview.setText("Vista previa actualizada ✓ — el mapa muestra una sola imagen de todo el "
                                     "rango. La serie (un valor por período) se calcula con el botón verde.")
        else:
            self.lbl_preview.setText("Vista previa actualizada ✓ — el índice se pintó sobre el mapa.")
        self.lbl_preview.setToolTip("")
        tema.marcar(self.lbl_preview, "estado", "ok")
        self.statusBar().showMessage("Vista previa actualizada.")

    def _on_preview_error(self, tipo: str, mensaje: str) -> None:
        """Fallo del botón: diálogo con el detalle, resumen en el label y en la barra de estado."""
        self._preview_resuelto = True
        if self._preview_descartar:
            return
        titulo = _titulo_error("Error al generar la vista previa", tipo)
        tema.marcar(self.lbl_preview, "estado", "error")
        self.lbl_preview.setText(f"{titulo} — ver detalle.")
        self.lbl_preview.setToolTip("")
        self.statusBar().showMessage(titulo, 10000)
        QMessageBox.critical(self, titulo, mensaje)

    def _on_opacidad(self, valor: int) -> None:
        self.lbl_opacidad.setText(f"Opacidad {valor} %")
        self._mapa.set_opacidad(valor)

    def _on_preview_fin(self) -> None:
        self._preview_en_curso = False
        self._preview_descartar = False
        self.btn_preview.setText(_TEXTO_BTN_PREVIEW)
        self._sincronizar_preview_activo()

    def closeEvent(self, event) -> None:
        # Solo corta el polling local: los tasks siguen en GEE y se retoman al reabrir.
        self.gestor_exports.detener_todo()
        if self._serie_en_curso():
            self._worker_serie.solicitar_cancelacion()   # corta antes del próximo período
        self._mapa.close()  # detiene el ServidorMapa (widget no top-level: close() igual dispara closeEvent)
        super().closeEvent(event)


def _cerrar_splash() -> None:
    """Cierra la pantalla de carga del .exe (packaging/gee-recipe-builder.spec). `pyi_splash`
    solo existe dentro del binario congelado: corriendo desde el código fuente no hay nada que cerrar."""
    try:
        import pyi_splash
    except ImportError:
        return
    try:
        pyi_splash.close()
    except Exception:  # noqa: BLE001 — un splash que no cierra no debe tumbar la app
        pass


def main() -> None:
    app = QApplication(sys.argv)
    tema.aplicar_tema(app)
    try:
        ventana = VentanaPrincipal()
    except QtWebEngineNoDisponible as e:
        # Sin QtWebEngine no hay mapa: mensaje accionable en vez de un traceback crudo.
        print(e, file=sys.stderr)
        _cerrar_splash()
        QMessageBox.critical(None, "Falta QtWebEngine", str(e))
        sys.exit(1)
    ventana.show()
    _cerrar_splash()
    QTimer.singleShot(1500, ventana.buscar_version_nueva)   # después de pintar la ventana
    sys.exit(app.exec())
