"""Formulario index-first: índice → sensor → zona → fechas → máscara → composición → salida."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QFormLayout, QComboBox, QCheckBox, QDateEdit, QLabel, QFrame,
    QSpinBox, QLineEdit, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QButtonGroup,
    QSizePolicy,
)
from pathlib import Path

from PySide6.QtCore import Signal, QDate, Qt

from app.dominio import avisos, catalogo
from app.dominio.catalogo import elevacion as elev
from app.dominio.aoi import FuenteAOI, bbox_de, tiene_area
from app.dominio.estimador import aviso_de_tamano
from app.dominio.errores import DemasiadosPeriodos, FuenteAOIError
from app.dominio.periodos import TOPE_PERIODOS, periodos
from app.dominio import salida_imagenes as _img
from app.dominio.resumen_zona import ETIQUETAS as ETIQUETAS_RESUMEN, MEDIA, RESUMENES
from app.dominio.receta import (
    MOTIVO_SOMBREADO_TABLA, PERIODOS, Composicion, Producto, Receta, Salida)
from app.ui import tema
from app.ui.chips_indices import ChipsIndices
from app.ui.widget_parametros import PanelParametros
from app.ui.widget_aoi import SelectorAOI

COMPOSICIONES = [
    ("Mediana", "median"), ("Media", "mean"), ("Mínimo", "min"),
    ("Máximo", "max"), ("Mosaico (dato más reciente)", "mosaic"),
]
SALIDAS = [  # (etiqueta, valor, habilitada) — valores = Salida.*.value de F1 ("descarga", no "disco")
    ("Descarga a disco", "descarga", True),
    ("Drive / Cloud", "drive", True),
    ("Preview en mapa", "preview", True),
]
PRODUCTOS = [  # (etiqueta, Producto)
    ("Imagen (GeoTIFF)", Producto.IMAGEN),
    ("Serie temporal", Producto.SERIE_TEMPORAL),
    ("Tabla por polígono", Producto.TABLA_POLIGONOS),
    ("Comparación (antes / después)", Producto.COMPARACION),
]
# Qué entrega cada producto (bajo el combo Producto). Serie: el diálogo muestra el gráfico y exporta el CSV
# (dialogo_serie.py); Tabla: una fila por polígono con las estadísticas de tabla_poligonos.SALIDAS_REDUCER.
DESCRIPCION_PRODUCTO = {
    Producto.IMAGEN: "Un mapa (GeoTIFF) del período: una composición por píxel.",
    Producto.COMPARACION: "Dos mapas (antes y después) y su diferencia (dX), en GeoTIFF.",
    Producto.SERIE_TEMPORAL: ("Un valor de la zona por período (media o mediana de sus píxeles): gráfico y CSV. Tildá "
                              "'Descargar también las imágenes de cada período' para bajar el mapa de cada uno."),
    Producto.TABLA_POLIGONOS: "Una fila por polígono con estadísticas del índice (CSV), sin mapa.",
}
_TXT_CHK_IMAGENES = "Descargar también las imágenes de cada período"
_TIP_COMPARACION = ("Compara dos períodos y calcula la diferencia de cada índice, "
                    "por ejemplo antes y después de un incendio")
_TIP_TABLA = "Media, mínimo, máximo, desvío y n de cada índice por polígono, conservando los atributos del archivo."
_TIP_TABLA_NO = "Requiere un shapefile o GeoJSON con polígonos; no disponible con rectángulo ni dibujo"
_ETIQUETAS_PERIODO = {"mensual": "Mensual", "16_dias": "16 días", "anual": "Anual"}
_TIP_NO_ELEVACION = "No aplica a elevación"
_TIP_NUBES = "Ignora las escenas con tanta nubosidad o más; así el resultado sale más limpio."
_DESC_ELEVACION = ("Pendiente, orientación y sombreado se calculan en Earth Engine a partir del "
                   "modelo de elevación elegido. Fechas, máscara de nubes y composición no aplican.\n"
                   + avisos.NOTA_SUPERFICIE)
_ROL_TEXTO_BASE = Qt.ItemDataRole.UserRole + 1   # texto del ítem sin el sufijo de "no disponible"
_ROL_TIP_ESTANDAR = Qt.ItemDataRole.UserRole + 2    # "De uso frecuente" si el índice va con ★
_ROL_FALTAN = Qt.ItemDataRole.UserRole + 3          # índices elegidos que el sensor del combo no calcula
_ANCHO_ETIQUETAS = 104   # px; entra "Después: hasta" (Comparación) con la fuente del tema
# Texto del combo de sensor vacío: sin índices todavía no hay nada que cubrir.
_SENSOR_SIN_INDICES = "Elegí primero un índice"
_SENSOR_SIN_COMUN = "Ningún sensor sirve para todos tus índices"


def _tarjeta(numero: int, titulo: str) -> tuple[QFrame, QWidget]:
    """Paso-tarjeta del formulario: encabezado con número en círculo de acento + título,
    y un cuerpo vacío sobre el que el llamador monta su layout. El color lo pone el QSS
    de app/ui/tema.py (objectName `tarjeta`, `pasoNumero`, `pasoTitulo`)."""
    marco = QFrame()
    marco.setObjectName("tarjeta")
    v = QVBoxLayout(marco)
    v.setContentsMargins(16, 14, 16, 16)
    v.setSpacing(12)
    cabecera = QHBoxLayout()
    cabecera.setSpacing(10)
    num = QLabel(str(numero))
    num.setObjectName("pasoNumero")
    num.setFixedSize(22, 22)
    num.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl = QLabel(titulo)
    lbl.setObjectName("pasoTitulo")
    cabecera.addWidget(num)
    cabecera.addWidget(lbl)
    cabecera.addStretch()
    v.addLayout(cabecera)
    cuerpo = QWidget()
    cuerpo.setObjectName("cuerpoTarjeta")
    v.addWidget(cuerpo)
    return marco, cuerpo


def _form_layout(cuerpo: QWidget) -> QFormLayout:
    f = QFormLayout(cuerpo)
    f.setContentsMargins(0, 0, 0, 0)
    f.setHorizontalSpacing(14)
    f.setVerticalSpacing(10)
    f.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return f



def _seguir_pagina_calendario(de: QDateEdit) -> None:
    """Al cambiar año o mes en el calendario desplegable, la fecha los sigue (mismo día).

    Sin esto Qt solo cambia la página mostrada: el usuario escribe 2014 en el año, cierra,
    y la fecha sigue en el año anterior.
    """
    def _pagina(anio: int, mes: int) -> None:
        dia = min(de.date().day(), QDate(anio, mes, 1).daysInMonth())
        nueva = QDate(anio, mes, dia)
        if nueva != de.date():
            de.setDate(nueva)
    de.calendarWidget().currentPageChanged.connect(_pagina)

class PanelFormulario(QWidget):
    cambiado = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(0, 0, 6, 0)
        raiz.setSpacing(12)
        self.setMinimumWidth(380)
        self._error_aoi: str | None = None
        self._error_receta: str | None = None   # motivo no-zona (fechas, tabla sin polígonos)
        self._escala_manual = False          # True solo si el usuario editó la escala
        self._cid_previo: str | None = None     # sensor espectral anterior (para reponer la escala nativa)
        self._nativa_previa: int | None = None  # su resolución nativa
        self._msg_escala_repuesta = ""          # "Escala repuesta a X m…" hasta que el usuario la toque
        self._aplicando_limites = False
        self._mascara_destildada = False     # el usuario destildó la máscara a mano en esta sesión
        self._indice_recien_tildado: str | None = None   # contexto del aviso de cambio de sensor
        self._sel: list[str] = []            # índices elegidos en orden de tildado; [0] = principal
        self._filtrados: list = []           # resultado vigente de catalogo.buscar (contenido de la lista)
        self._features_aoi: dict | None = None   # FeatureCollection del AOI-archivo (solo se relee al cambiar el AOI)
        # PERF-2: geometría disuelta del AOI-archivo cacheada por (tipo, ruta) → (geometría | error).
        # Se invalida al cambiar el AOI; receta_actual() deja de leer disco en cada llamada.
        self._cache_geometria: tuple[tuple, dict | None, str | None] | None = None
        self._cargando = False                   # True durante cargar_receta (el AOI se evalúa al final)
        self._fechas_editadas = False            # True si el usuario tocó alguna fecha (o cargó una receta; no cuenta código)
        self._sugeridos: list = []               # sensores que sí cubren las fechas (para el botón "Usar ...")
        # Fuente de datos: espectral (índices + sensor) o elevación (derivados + DEM). Al cambiar de
        # modo se guarda/restaura lo del modo que se deja, para no perder la selección.
        self._fuente = elev.FUENTE_ESPECTRAL
        self._sel_espectral: list[str] = []
        self._sel_elev: list[str] = ["elevacion"]   # la elevación viene tildada por default
        self._sensor_espectral = None
        self._dem_id = elev.DEM_DEFECTO
        self._escala_espectral = 10
        self._escala_manual_espectral = False

        # --- Fuente: Índices espectrales | Elevación (control segmentado, mismo estilo que JS | Python) ---
        fila_fuente = QHBoxLayout()
        fila_fuente.setSpacing(0)
        self.btn_fuente_espectral = QPushButton("Índices espectrales")
        self.btn_fuente_elev = QPushButton("Elevación")
        self._grupo_fuente = QButtonGroup(self)
        self._grupo_fuente.setExclusive(True)
        for boton, posicion in ((self.btn_fuente_espectral, "izq"), (self.btn_fuente_elev, "der")):
            boton.setCheckable(True)
            boton.setProperty("variant", "segmento")
            boton.setProperty("posicion", posicion)
            self._grupo_fuente.addButton(boton)
            fila_fuente.addWidget(boton)
        fila_fuente.addStretch()
        self.btn_fuente_espectral.setChecked(True)
        raiz.addLayout(fila_fuente)

        # --- Índice (primera decisión, index-first) ---
        caja_indice, cuerpo = _tarjeta(1, "Índice espectral")
        self._lbl_titulo_indice = caja_indice.findChild(QLabel, "pasoTitulo")
        f_idx = _form_layout(cuerpo)
        # Buscador: texto libre + dominio. Filtran lo que muestra la lista (la selección no se toca).
        self.edit_buscar = QLineEdit()
        self.edit_buscar.setPlaceholderText("Buscar por sigla, nombre o dominio…")
        self.edit_buscar.setClearButtonEnabled(True)
        self.combo_dominio = QComboBox()
        self.combo_dominio.addItem("Todos los dominios", None)
        for dom in catalogo.listar_dominios():
            self.combo_dominio.addItem(catalogo.etiqueta_dominio(dom), dom)
        # Única forma de elegir índices: tildar en la lista. El primero tildado es el principal.
        self.lista_indices = QListWidget()
        self.lista_indices.setFixedHeight(260)  # ~10 filas: es el control principal del paso 1
        # Nombres largos del catálogo: se eliden con "…" (el completo está en la descripción)
        # en vez de sumar una barra horizontal a una lista de 110 px.
        self.lista_indices.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lista_indices.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.lista_indices.setToolTip(
            "Tildá los índices: se descargan juntos en un GeoTIFF multibanda. "
            "El primero que tildes es el principal")
        # Lo elegido, como chips con ✕ (se ven aunque el filtro los oculte de la lista).
        self.chips_indices = ChipsIndices()
        self.chips_indices.quitar.connect(lambda sn: self._cambiar_seleccion(sn, False))
        self._sel = []                   # arranca sin índice elegido: el usuario decide
        self._aplicar_filtro(catalogo.buscar())
        self.lbl_desc = QLabel()
        self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setProperty("rol", "descripcion")
        self.panel_params = PanelParametros()
        f_idx.addRow("Buscar", self.edit_buscar)
        f_idx.addRow("Dominio", self.combo_dominio)
        f_idx.addRow("Elegidos", self.chips_indices)
        f_idx.addRow("Índices", self.lista_indices)
        f_idx.addRow(self.lbl_desc)
        f_idx.addRow("Parámetros", self.panel_params)
        self._f_idx = f_idx
        raiz.addWidget(caja_indice)

        # --- Sensor (filtrado por el índice) ---
        caja_sensor, cuerpo = _tarjeta(2, "Sensor")
        self._lbl_titulo_sensor = caja_sensor.findChild(QLabel, "pasoTitulo")
        f_sen = _form_layout(cuerpo)
        self.combo_sensor = QComboBox()
        self.combo_sensor.setPlaceholderText(_SENSOR_SIN_INDICES)
        f_sen.addRow("Sensor", self.combo_sensor)
        self.lbl_desc_sensor = QLabel()
        self.lbl_desc_sensor.setWordWrap(True)
        self.lbl_desc_sensor.setProperty("rol", "descripcion")
        f_sen.addRow(self.lbl_desc_sensor)
        self.lbl_aviso_sensor = QLabel()
        self.lbl_aviso_sensor.setWordWrap(True)
        self.lbl_aviso_sensor.setProperty("rol", "ayuda")
        self.lbl_aviso_sensor.setProperty("nivel", "aviso")
        f_sen.addRow(self.lbl_aviso_sensor)
        f_sen.setRowVisible(self.lbl_aviso_sensor, False)
        self.lbl_aviso_calidad = self._label_aviso()      # SLC de Landsat 7, MODIS sin máscara
        f_sen.addRow(self.lbl_aviso_calidad)
        f_sen.setRowVisible(self.lbl_aviso_calidad, False)
        self.lbl_sin_sensor = QLabel()
        self.lbl_sin_sensor.setWordWrap(True)
        self.lbl_sin_sensor.setProperty("rol", "ayuda")
        self.lbl_sin_sensor.setProperty("nivel", "alerta")
        f_sen.addRow(self.lbl_sin_sensor)
        f_sen.setRowVisible(self.lbl_sin_sensor, False)
        self.btn_sacar_indices = QPushButton()
        self.btn_sacar_indices.clicked.connect(self._sacar_indices_sugeridos)
        f_sen.addRow(self.btn_sacar_indices)
        f_sen.setRowVisible(self.btn_sacar_indices, False)
        self._sacar = []
        self._sin_sensor_comun = False
        self._f_sen = f_sen
        raiz.addWidget(caja_sensor)

        # --- Zona de estudio ---
        caja_aoi, cuerpo = _tarjeta(3, "Zona de estudio")
        v_aoi = QVBoxLayout(cuerpo)
        v_aoi.setContentsMargins(0, 0, 0, 0)
        self.selector_aoi = SelectorAOI()
        v_aoi.addWidget(self.selector_aoi)
        raiz.addWidget(caja_aoi)

        # --- Fechas + máscara + composición + salida ---
        caja_resto, cuerpo = _tarjeta(4, "Fechas, composición y salida")
        f_r = _form_layout(cuerpo)
        self.fecha_inicio = QDateEdit(QDate.currentDate().addYears(-1))
        self.fecha_fin = QDateEdit(QDate.currentDate())
        for de in (self.fecha_inicio, self.fecha_fin):
            de.setCalendarPopup(True)
            de.setKeyboardTracking(False)     # valida al terminar de escribir, no en cada tecla
            de.setDisplayFormat("yyyy-MM-dd")
            _seguir_pagina_calendario(de)
        self.chk_mascara = QCheckBox("Aplicar máscara de nubes")
        self.chk_mascara.setChecked(True)
        self.chk_nubes = QCheckBox("Descartar escenas con nubes ≥")
        self.spin_nubes = QSpinBox()
        self.spin_nubes.setRange(0, 100)
        self.spin_nubes.setValue(20)
        self.spin_nubes.setSuffix(" %")
        fila_nubes = QWidget()
        fila_nubes.setObjectName("filaTransparente")
        self._fila_nubes = fila_nubes
        h_nubes = QHBoxLayout(fila_nubes)
        h_nubes.setContentsMargins(0, 0, 0, 0)
        h_nubes.addWidget(self.chk_nubes)
        h_nubes.addWidget(self.spin_nubes)
        h_nubes.addStretch()
        self.lbl_conteo = QLabel()
        self.lbl_conteo.setWordWrap(True)
        self.lbl_conteo.setProperty("rol", "ayuda")
        self.combo_comp = QComboBox()
        for etiqueta, valor in COMPOSICIONES:
            self.combo_comp.addItem(etiqueta, valor)
        self.combo_salida = QComboBox()
        for etiqueta, valor, habilitada in SALIDAS:
            self.combo_salida.addItem(etiqueta, valor)
            if not habilitada:
                idx = self.combo_salida.count() - 1
                self.combo_salida.model().item(idx).setEnabled(False)
                self.combo_salida.setItemData(idx, "Disponible en una fase futura", 3)  # Qt.ToolTipRole
        self.combo_producto = QComboBox()
        for etiqueta, producto in PRODUCTOS:
            self.combo_producto.addItem(etiqueta, producto)
        self.combo_producto.setItemData(
            self.combo_producto.findData(Producto.COMPARACION), _TIP_COMPARACION, Qt.ItemDataRole.ToolTipRole)
        self.lbl_desc_producto = QLabel()
        self.lbl_desc_producto.setWordWrap(True)
        self.lbl_desc_producto.setProperty("rol", "descripcion")
        self.chk_imagenes_serie = QCheckBox(_TXT_CHK_IMAGENES)
        self.chk_imagenes_serie.setToolTip(
            "Además del gráfico y el CSV, entrega una imagen con una banda por índice y período "
            "(nombre INDICE_período). Necesita la salida Descarga o Drive.")
        self.combo_archivos = QComboBox()
        for etiqueta, valor in _img.ETIQUETAS_ARCHIVOS:
            self.combo_archivos.addItem(etiqueta, valor)
        self.combo_archivos.setToolTip(_img.TOOLTIP_ARCHIVOS)
        self.lbl_aviso_bandas = QLabel()
        self.lbl_aviso_bandas.setWordWrap(True)
        self.lbl_aviso_bandas.setProperty("rol", "ayuda")
        self.combo_periodo = QComboBox()
        for p in PERIODOS:                     # única fuente de los valores de período
            self.combo_periodo.addItem(_ETIQUETAS_PERIODO.get(p, p), p)
        self.combo_resumen = QComboBox()
        for valor in RESUMENES:
            self.combo_resumen.addItem(ETIQUETAS_RESUMEN[valor], valor)
        self.combo_resumen.setToolTip(
            "Cómo se resumen los píxeles de la zona en el valor de cada período. Media: cuenta cada "
            "superficie por lo que ocupa. Mediana: el píxel típico, un lote muy distinto casi no la mueve. "
            "Es aparte de Composición, que combina las fechas de cada píxel.")
        self.spin_escala = QSpinBox()
        self.spin_escala.setRange(10, 1000)
        self.spin_escala.setValue(10)
        self.spin_escala.setSuffix(" m")
        self.chk_nubes.setToolTip(_TIP_NUBES)
        self.combo_comp.setToolTip(
            "Cómo se combinan las imágenes del período en una sola: mediana (típico), media, "
            "máximo, mínimo o mosaico. Mosaico: para cada píxel, el dato válido más reciente; "
            "distintos píxeles pueden ser de distintas fechas.")
        self.spin_escala.setToolTip("Metros por píxel: más grande = menos detalle y archivo más chico.")
        self.combo_producto.setToolTip(
            "Qué se obtiene: una imagen, una serie en el tiempo o una tabla con una fila por polígono.")
        self.combo_salida.setToolTip(
            "Dónde va el resultado: descarga directa, Google Drive o vista previa en el mapa.")
        # Período "después" (solo con Comparación); fecha_inicio/fecha_fin pasan a ser el "antes".
        self.fecha_inicio_2 = QDateEdit(QDate.currentDate().addYears(-1))
        self.fecha_fin_2 = QDateEdit(QDate.currentDate())
        for de in (self.fecha_inicio_2, self.fecha_fin_2):
            de.setCalendarPopup(True)
            de.setKeyboardTracking(False)
            de.setDisplayFormat("yyyy-MM-dd")
            _seguir_pagina_calendario(de)
        self.lbl_desde = QLabel("Desde")
        self.lbl_hasta = QLabel("Hasta")
        self.lbl_desde_2 = QLabel("Después: desde")
        self.lbl_hasta_2 = QLabel("Después: hasta")
        f_r.addRow(self.lbl_desde, self.fecha_inicio)
        f_r.addRow(self.lbl_hasta, self.fecha_fin)
        f_r.addRow(self.lbl_desde_2, self.fecha_inicio_2)
        f_r.addRow(self.lbl_hasta_2, self.fecha_fin_2)
        self.lbl_fechas = QLabel()
        self.lbl_fechas.setWordWrap(True)
        self.lbl_fechas.setProperty("rol", "ayuda")
        self.lbl_fechas.setProperty("nivel", "alerta")
        f_r.addRow(self.lbl_fechas)
        f_r.setRowVisible(self.lbl_fechas, False)
        self.btn_usar_sugerido = QPushButton()
        self.btn_usar_sugerido.clicked.connect(self._usar_sensor_sugerido)
        f_r.addRow(self.btn_usar_sugerido)
        f_r.setRowVisible(self.btn_usar_sugerido, False)
        self.lbl_info_fechas = QLabel()
        self.lbl_info_fechas.setWordWrap(True)
        self.lbl_info_fechas.setProperty("rol", "ayuda")
        f_r.addRow(self.lbl_info_fechas)
        f_r.setRowVisible(self.lbl_info_fechas, False)
        self.lbl_aviso_epocas = self._label_aviso()
        f_r.addRow(self.lbl_aviso_epocas)
        f_r.setRowVisible(self.lbl_aviso_epocas, False)
        f_r.addRow(self.chk_mascara)
        f_r.addRow(fila_nubes)
        f_r.addRow(self.lbl_conteo)
        f_r.addRow("Composición", self.combo_comp)
        f_r.addRow("Escala", self.spin_escala)
        self.lbl_aviso_escala = self._label_aviso()
        f_r.addRow(self.lbl_aviso_escala)
        f_r.setRowVisible(self.lbl_aviso_escala, False)
        self.lbl_estimacion = QLabel()
        self.lbl_estimacion.setWordWrap(True)
        self.lbl_estimacion.setProperty("rol", "ayuda")
        f_r.addRow(self.lbl_estimacion)
        f_r.addRow("Producto", self.combo_producto)
        f_r.addRow(self.lbl_desc_producto)
        f_r.addRow("Período", self.combo_periodo)
        f_r.addRow("Resumen zona", self.combo_resumen)
        f_r.addRow(self.chk_imagenes_serie)
        f_r.addRow("Salida", self.combo_salida)
        f_r.addRow("Archivos", self.combo_archivos)
        f_r.addRow(self.lbl_aviso_bandas)
        f_r.setRowVisible(self.lbl_aviso_bandas, False)
        self._form_resto = f_r
        self._prod_previo = self.producto_actual()
        raiz.addWidget(caja_resto)
        raiz.addStretch()
        # Columna de etiquetas con el mismo ancho en todas las tarjetas: si no, cada
        # QFormLayout alinea los campos a su etiqueta más larga y quedan escalonados.
        for form in (f_idx, f_sen, f_r):
            for fila in range(form.rowCount()):
                item = form.itemAt(fila, QFormLayout.ItemRole.LabelRole)
                if item is not None and item.widget() is not None:
                    item.widget().setMinimumWidth(_ANCHO_ETIQUETAS)
        # Combos que se dimensionan por su ítem más largo (nombres de sensor) empujaban
        # la columna de etiquetas: se dimensionan por un largo mínimo y crecen con la tarjeta.
        for combo in (self.combo_dominio, self.combo_sensor, self.combo_comp, self.combo_salida,
                      self.combo_producto, self.combo_periodo, self.combo_resumen,
                      self.combo_archivos):
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(16)
        # QComboBox suma el placeholder a su tamaño mínimo y la tarjeta del sensor tiene una sola
        # fila con etiqueta: con la columna angosta el combo se montaba sobre "Sensor" ("Se").
        # El ancho lo da la tarjeta (como en las otras filas), no el texto del combo.
        self.combo_sensor.setSizePolicy(QSizePolicy.Policy.Ignored,
                                        self.combo_sensor.sizePolicy().verticalPolicy())

        # --- Wiring ---
        self.edit_buscar.textChanged.connect(self._on_filtro_indices)
        self.combo_dominio.currentIndexChanged.connect(self._on_filtro_indices)
        self.combo_sensor.currentIndexChanged.connect(self._on_sensor)
        self.combo_sensor.activated.connect(self._on_sensor_elegido_por_usuario)
        self.chk_mascara.clicked.connect(self._on_mascara_clic)
        self.lista_indices.itemChanged.connect(self._on_item_lista)
        self.spin_escala.valueChanged.connect(self._on_escala_editada)
        self.combo_comp.currentIndexChanged.connect(self._actualizar_avisos_fechas)
        for de in (self.fecha_inicio, self.fecha_fin, self.fecha_inicio_2, self.fecha_fin_2):
            de.dateChanged.connect(self._on_fecha_usuario)
        self.fecha_inicio.dateChanged.connect(self._aplicar_limites_fechas)
        self.fecha_fin.dateChanged.connect(self._aplicar_limites_fechas)
        self.fecha_inicio_2.dateChanged.connect(self._aplicar_limites_fechas)
        self.fecha_fin_2.dateChanged.connect(self._aplicar_limites_fechas)
        self.combo_periodo.currentIndexChanged.connect(self._aplicar_limites_fechas)
        self.combo_producto.currentIndexChanged.connect(self._on_producto)
        self.cambiado.connect(self._actualizar_archivos)   # indices, salida, producto o casilla: visibilidad del combo
        self.btn_fuente_elev.toggled.connect(self._on_boton_fuente)
        # Antes del bucle de abajo: la FC cacheada debe estar al día cuando `cambiado` llega a receta_actual.
        self.selector_aoi.cambiado.connect(self._on_aoi_cambiado)
        for sig in (
            self.panel_params.cambiado, self.selector_aoi.cambiado,
            self.fecha_inicio.dateChanged, self.fecha_fin.dateChanged,
            self.fecha_inicio_2.dateChanged, self.fecha_fin_2.dateChanged,
            self.chk_mascara.toggled, self.chk_nubes.toggled, self.spin_nubes.valueChanged,
            self.combo_comp.currentIndexChanged,
            self.spin_escala.valueChanged, self.combo_salida.currentIndexChanged,
            self.combo_producto.currentIndexChanged, self.combo_periodo.currentIndexChanged,
            self.combo_resumen.currentIndexChanged, self.chk_imagenes_serie.toggled,
            self.combo_archivos.currentIndexChanged,
        ):
            sig.connect(self.cambiado)
        self._on_aoi_cambiado()
        self._on_producto()

        self._on_principal()  # inicializa sensor + params del índice inicial

    @staticmethod
    def _label_aviso() -> QLabel:
        """Aviso informativo corto (mismo estilo que `lbl_aviso_sensor`): visible solo cuando aplica."""
        lbl = QLabel()
        lbl.setWordWrap(True)
        lbl.setProperty("rol", "ayuda")
        lbl.setProperty("nivel", "aviso")
        return lbl

    def _indice_actual(self):
        """`Indice` principal (el primero elegido) o None si no hay selección."""
        if self._es_elev():
            return None
        return catalogo.cargar_catalogo().get(self._sel[0]) if self._sel else None

    def fuente_actual(self) -> str:
        """`elev.FUENTE_ESPECTRAL` o `elev.FUENTE_ELEVACION`."""
        return self._fuente

    def _es_elev(self) -> bool:
        return elev.es_elevacion(self._fuente)

    def indices_seleccionados(self) -> list[str]:
        """Índices elegidos en orden de tildado; [0] = principal. Vacío si no hay ninguno."""
        return list(self._sel)

    def _poblar_lista(self) -> None:
        """Reconstruye los ítems de `lista_indices` desde `_filtrados` (sin señales)."""
        self.lista_indices.blockSignals(True)
        try:
            self.lista_indices.clear()
            for ind in self._filtrados:
                if self._es_elev():     # en modo elevación `_filtrados` son nombres de derivado
                    it = QListWidgetItem(elev.rotulo_derivado(ind))
                    it.setData(Qt.ItemDataRole.UserRole, ind)
                else:
                    marca = "★ " if catalogo.es_estandar(ind.short_name) else ""
                    it = QListWidgetItem(f"{marca}{ind.short_name} — {ind.long_name}")
                    it.setData(Qt.ItemDataRole.UserRole, ind.short_name)
                    it.setData(_ROL_TEXTO_BASE, it.text())
                    it.setData(_ROL_TIP_ESTANDAR, catalogo.TIP_ESTANDAR if marca else "")
                self.lista_indices.addItem(it)
        finally:
            self.lista_indices.blockSignals(False)
        self._estados_lista()

    def _estados_lista(self) -> None:
        """Actualiza tildes, habilitación y chips en el lugar (seguro dentro de `itemChanged`)."""
        sel = self._sel
        self.lista_indices.blockSignals(True)
        try:
            for i in range(self.lista_indices.count()):
                it = self.lista_indices.item(i)
                sn = it.data(Qt.ItemDataRole.UserRole)
                marcado = sn in sel
                it.setCheckState(Qt.CheckState.Checked if marcado else Qt.CheckState.Unchecked)
                flags = Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable
                it.setFlags(flags | Qt.ItemFlag.ItemIsEnabled)     # todo se puede tildar; el sensor avisa
                base = it.data(_ROL_TEXTO_BASE)
                if base:
                    it.setText(base)
                tip = "Principal: define sensor y parámetros" \
                    if sel and sn == sel[0] and not self._es_elev() else ""
                extra = it.data(_ROL_TIP_ESTANDAR) or ""
                it.setToolTip(" · ".join(x for x in (tip, extra) if x))
        finally:
            self.lista_indices.blockSignals(False)
        rotulos = {sn: elev.rotulo_derivado(sn) for sn in sel} if self._es_elev() else None
        self.chips_indices.set_indices(list(sel), con_principal=not self._es_elev(), rotulos=rotulos)

    def _on_item_lista(self, item: QListWidgetItem) -> None:
        self._cambiar_seleccion(item.data(Qt.ItemDataRole.UserRole),
                                item.checkState() == Qt.CheckState.Checked)

    def _cambiar_seleccion(self, sn: str, marcar: bool) -> None:
        """Tilda/destilda `sn` (lista o ✕ de un chip). Si cambia el principal se repuebla
        sensor y parámetros; si no, se conservan."""
        if self._es_elev():             # los derivados son independientes: sin principal ni sensor común
            if marcar and sn not in self._sel:
                self._sel.append(sn)
            elif not marcar and sn in self._sel:
                self._sel.remove(sn)
            self._estados_lista()
            self.cambiado.emit()
            return
        antes = self._sel[0] if self._sel else None
        if marcar:
            if sn in self._sel:
                self._estados_lista()
                return
            self._sel.append(sn)
            self._indice_recien_tildado = sn
        elif sn in self._sel:
            self._sel.remove(sn)
        else:
            return
        try:
            if (self._sel[0] if self._sel else None) != antes:
                self._on_principal(conservar_params=True)
            else:
                self._reaplicar_seleccion()
        finally:
            self._indice_recien_tildado = None

    def _reaplicar_seleccion(self) -> None:
        """Cambió la selección (no el principal): tildes, sensores y params; un solo `cambiado`."""
        previos = self.panel_params.valores()
        self.blockSignals(True)
        try:
            self._estados_lista()
            self._cargar_params()
            self.panel_params.set_valores(previos)      # lo editado por el usuario no se pierde
            self._repoblar_sensores(conservar=True)
            self._on_sensor()
        finally:
            self.blockSignals(False)
        self.cambiado.emit()

    def _cargar_params(self) -> None:
        cat = catalogo.cargar_catalogo()
        self.panel_params.cargar_grupos(
            [(sn, cat[sn].parametros_ajustables) for sn in self.indices_seleccionados()])
        self._mostrar_fila_params()

    def _mostrar_fila_params(self) -> None:
        """La fila "Parámetros" solo se ve si algún índice elegido tiene parámetros ajustables."""
        self._f_idx.setRowVisible(self.panel_params, bool(self.panel_params.valores()))

    def _periodos_iso(self) -> list[tuple[str, str]]:
        f = "yyyy-MM-dd"
        pares = [(self.fecha_inicio.date().toString(f), self.fecha_fin.date().toString(f))]
        if self.producto_actual() is Producto.COMPARACION:
            pares.append((self.fecha_inicio_2.date().toString(f), self.fecha_fin_2.date().toString(f)))
        return pares

    @staticmethod
    def _faltantes_texto(faltan: list[str]) -> str:
        resto = f" y {len(faltan) - 3} más" if len(faltan) > 3 else ""
        return "sin " + ", ".join(faltan[:3]) + resto

    def _rotular_sensores(self) -> None:
        """Texto de cada ítem del combo: sufijo de lo que le falta o de fechas sin datos."""
        periodos = self._periodos_iso()
        self.combo_sensor.blockSignals(True)
        try:
            for k in range(self.combo_sensor.count()):
                sen, faltan = self.combo_sensor.itemData(k), self.combo_sensor.itemData(k, _ROL_FALTAN)
                if not hasattr(sen, "collection_id"):       # ítems de DEM: sin sufijos
                    continue
                texto = sen.rotulo_ui
                if faltan:
                    texto += " · " + self._faltantes_texto(faltan)
                elif not all(catalogo.cubre_periodo(sen, a, b) for a, b in periodos):
                    texto += " · sin datos en tus fechas"
                self.combo_sensor.setItemText(k, texto)
        finally:
            self.combo_sensor.blockSignals(False)

    def _repoblar_sensores(self, conservar: bool) -> None:
        """`combo_sensor` = sensores que calculan algún índice elegido; los que no calculan
        todos quedan deshabilitados con el motivo (sin señales)."""
        actual = self._sensor_actual()
        if not hasattr(actual, "collection_id"):    # el combo traía DEMs: se vuelve al sensor previo
            actual = self._sensor_espectral
        sel = self.indices_seleccionados()
        self.combo_sensor.setPlaceholderText(_SENSOR_SIN_COMUN if sel else _SENSOR_SIN_INDICES)
        self.combo_sensor.blockSignals(True)
        try:
            self.combo_sensor.clear()
            filas = catalogo.compatibilidad(sel)
            completos = [p for p, f in filas if not f]
            for k, (sen, faltan) in enumerate(filas):
                self.combo_sensor.addItem(sen.rotulo_ui, sen)
                self.combo_sensor.setItemData(k, faltan, _ROL_FALTAN)
                tip = catalogo.tooltip_sensor(sen)
                if faltan:
                    tip += f" No calcula {', '.join(faltan)}."
                    self.combo_sensor.model().item(k).setEnabled(False)
                self.combo_sensor.setItemData(k, tip, Qt.ItemDataRole.ToolTipRole)
            pos = -1
            if conservar and actual is not None:
                pos = next((k for k, (p, f) in enumerate(filas)
                            if not f and p.collection_id == actual.collection_id), -1)
            if pos >= 0:
                self.combo_sensor.setCurrentIndex(pos)
            else:
                defecto = catalogo.elegir_default(completos)
                self.combo_sensor.setCurrentIndex(
                    next(k for k, (p, _) in enumerate(filas) if p is defecto) if defecto is not None else -1)
            if conservar and actual is not None and pos < 0:
                if self._indice_recien_tildado and self.combo_sensor.currentIndex() >= 0:
                    nuevo = self.combo_sensor.currentData().rotulo_ui
                    ind = self._indice_recien_tildado
                    self._mostrar_aviso_sensor(
                        f"Cambié a {nuevo} porque {ind} no existe en {actual.rotulo_ui}. "
                        f"Si querés seguir con {actual.rotulo_ui}, sacá {ind}.")
        finally:
            self.combo_sensor.blockSignals(False)
        self._rotular_sensores()
        self._actualizar_sin_sensor(bool(sel) and not completos)

    def _actualizar_sin_sensor(self, sin_sensor: bool) -> None:
        """Ningún sensor tiene todos los índices: dice cuáles sacar para que el resto entre."""
        self._sin_sensor_comun = sin_sensor
        self._sacar = []
        texto = ""
        if sin_sensor:
            self._mostrar_aviso_sensor("")
            self._f_sen.setRowVisible(self.lbl_desc_sensor, False)
            res = catalogo.quitar_minimo(self.indices_seleccionados(), self._periodos_iso())
            if res is not None:
                self._sacar, sen = list(res[0]), res[1]
                lista = " y ".join(self._sacar) if len(self._sacar) < 3 else ", ".join(self._sacar)
                texto = (f"Ningún sensor tiene todos tus índices. Sacando {lista}, "
                         f"el resto entra en {catalogo.nombre_corto(sen)}.")
                self.btn_sacar_indices.setText(f"Sacar {lista}")
            else:
                texto = "Ningún sensor tiene todos tus índices."
        self.lbl_sin_sensor.setText(texto)
        self._f_sen.setRowVisible(self.lbl_sin_sensor, bool(texto))
        self._f_sen.setRowVisible(self.btn_sacar_indices, bool(self._sacar))

    def _sacar_indices_sugeridos(self) -> None:
        for sn in list(self._sacar):
            self._cambiar_seleccion(sn, False)

    def _mostrar_aviso_sensor(self, texto: str) -> None:
        self.lbl_aviso_sensor.setText(texto)
        self._f_sen.setRowVisible(self.lbl_aviso_sensor, bool(texto))

    def _on_sensor_elegido_por_usuario(self, _idx: int = 0) -> None:
        """El usuario eligió un sensor en el combo: el aviso de cambio automático ya no aplica."""
        self._mostrar_aviso_sensor("")

    def _on_mascara_clic(self, marcado: bool) -> None:
        self._mascara_destildada = not marcado

    def _aplicar_filtro(self, indices) -> None:
        """Muestra `indices` en la lista. No toca la selección ni emite señales."""
        self._filtrados = list(indices)
        self._poblar_lista()

    def _on_filtro_indices(self) -> None:
        """Texto o dominio cambiaron: solo cambia lo visible en la lista; lo elegido queda."""
        self._aplicar_filtro(catalogo.buscar(self.edit_buscar.text(), self.combo_dominio.currentData()))

    def _limpiar_filtro_indices(self) -> None:
        """Quita texto y dominio y repuebla el catálogo completo, sin emitir nada."""
        for w in (self.edit_buscar, self.combo_dominio):
            w.blockSignals(True)
        try:
            self.edit_buscar.clear()
            self.combo_dominio.setCurrentIndex(0)
        finally:
            self.edit_buscar.blockSignals(False)
            self.combo_dominio.blockSignals(False)
        self._aplicar_filtro(catalogo.buscar())

    def _sensor_actual(self):
        """`Sensor` (espectral) o `Dem` (elevación) del combo; None si está vacío."""
        return self.combo_sensor.currentData()

    # ---- fuente: índices espectrales | elevación ----
    def _on_boton_fuente(self, _marcado: bool = False) -> None:
        nueva = elev.FUENTE_ELEVACION if self.btn_fuente_elev.isChecked() else elev.FUENTE_ESPECTRAL
        self.blockSignals(True)
        try:
            self._aplicar_fuente(nueva)
        finally:
            self.blockSignals(False)
        self.cambiado.emit()

    def _marcar_boton_fuente(self, fuente: str) -> None:
        """Sincroniza el control segmentado sin disparar `_on_boton_fuente`."""
        for b in (self.btn_fuente_espectral, self.btn_fuente_elev):
            b.blockSignals(True)
        try:
            (self.btn_fuente_elev if elev.es_elevacion(fuente) else self.btn_fuente_espectral).setChecked(True)
        finally:
            for b in (self.btn_fuente_espectral, self.btn_fuente_elev):
                b.blockSignals(False)

    def _aplicar_fuente(self, fuente: str) -> None:
        """Cambia el modo del formulario conservando lo del modo que se deja. No emite
        `cambiado` por su cuenta (lo hace el llamador, que bloquea las señales del form)."""
        if fuente == self._fuente:
            return
        a_elev = elev.es_elevacion(fuente)
        if a_elev:
            self._sel_espectral = list(self._sel)
            self._sensor_espectral = self._sensor_actual()
            self._escala_espectral = self.spin_escala.value()
            self._escala_manual_espectral = self._escala_manual
            self._escala_manual = False       # la escala del DEM se decide aparte
            self._sel = list(self._sel_elev)
        else:
            self._sel_elev = list(self._sel)
            self._sel = list(self._sel_espectral)
            self._escala_manual = self._escala_manual_espectral
            if self._escala_manual:
                self._set_escala_silencioso(self._escala_espectral)
        self._fuente = fuente
        self._msg_escala_repuesta = ""
        self._mostrar_aviso_sensor("")
        self._marcar_boton_fuente(fuente)
        self._lbl_titulo_indice.setText("Elevación" if a_elev else "Índice espectral")
        self._lbl_titulo_sensor.setText("Modelo de elevación" if a_elev else "Sensor")
        etiqueta = self._f_sen.labelForField(self.combo_sensor)
        if etiqueta is not None:
            etiqueta.setText("Modelo" if a_elev else "Sensor")
        for w in (self.edit_buscar, self.combo_dominio):
            self._f_idx.setRowVisible(w, not a_elev)
        self.lista_indices.setToolTip(
            "Tildá los derivados: se descargan juntos en un GeoTIFF multibanda" if a_elev else
            "Tildá los índices: se descargan juntos en un GeoTIFF multibanda. "
            "El primero que tildes es el principal")
        self._aplicar_restricciones_elev()
        if a_elev:
            self._aplicar_filtro(list(elev.BANDAS_DERIVADOS))
            self._f_idx.setRowVisible(self.panel_params, False)
            self.lbl_desc.setText(_DESC_ELEVACION)
            self._poblar_combo_dem()
            self._on_sensor()
        else:
            self._aplicar_filtro(catalogo.buscar(self.edit_buscar.text(), self.combo_dominio.currentData()))
            self._on_principal(conservar_params=True)    # repuebla params, sensores (el previo) y fechas
            self._sensor_espectral = None

    def _set_escala_silencioso(self, valor: int) -> None:
        self.spin_escala.blockSignals(True)
        try:
            self.spin_escala.setValue(valor)
        finally:
            self.spin_escala.blockSignals(False)

    def _poblar_combo_dem(self) -> None:
        self.combo_sensor.blockSignals(True)
        try:
            self.combo_sensor.clear()
            for dem in elev.listar_dems():
                self.combo_sensor.addItem(dem.rotulo, dem)
            pos = self.combo_sensor.findText(elev.DEMS.get(self._dem_id, elev.DEMS[elev.DEM_DEFECTO]).rotulo)
            self.combo_sensor.setCurrentIndex(max(0, pos))
        finally:
            self.combo_sensor.blockSignals(False)

    def _aplicar_restricciones_elev(self) -> None:
        """Oculta lo que no aplica a un DEM (fechas, máscara, nubes, composición) y deshabilita
        la serie temporal. No toca el estado de esos widgets: al volver al modo espectral siguen igual."""
        a_elev = self._es_elev()
        for w in (self.fecha_inicio, self.fecha_fin, self.chk_mascara, self._fila_nubes,
                  self.lbl_conteo, self.combo_comp):
            self._form_resto.setRowVisible(w, not a_elev)
        self._aplicar_limites_fechas()      # en elevación no hay mensaje: oculta `lbl_fechas`
        idx = self.combo_producto.findData(Producto.SERIE_TEMPORAL)
        self.combo_producto.model().item(idx).setEnabled(not a_elev)
        self.combo_producto.setItemData(
            idx, _TIP_NO_ELEVACION if a_elev else "", Qt.ItemDataRole.ToolTipRole)
        idx_c = self.combo_producto.findData(Producto.COMPARACION)
        self.combo_producto.model().item(idx_c).setEnabled(not a_elev)
        self.combo_producto.setItemData(
            idx_c, _TIP_NO_ELEVACION if a_elev else _TIP_COMPARACION, Qt.ItemDataRole.ToolTipRole)
        self._on_producto()

    def _on_principal(self, conservar_params: bool = False) -> None:
        """Cambió el principal (o la selección quedó vacía): descripción, params y sensores."""
        ind = self._indice_actual()
        previos = self.panel_params.valores() if conservar_params else {}
        if ind is None:
            self.lbl_desc.setText("Elegí al menos un índice.")
            self._estados_lista()
            self.panel_params.cargar(())
            self._mostrar_fila_params()
            self.combo_sensor.setPlaceholderText(_SENSOR_SIN_INDICES)
            self.combo_sensor.blockSignals(True)
            self.combo_sensor.clear()
            self.combo_sensor.blockSignals(False)
            self.cambiado.emit()          # receta_actual() ahora es None
            return
        # `Indice` (F1) no expone `.descripcion` — mostramos long_name + fórmula ASI.
        siglas = catalogo.explicar_siglas(ind)
        self.lbl_desc.setText(
            f"{ind.long_name} — {catalogo.etiqueta_dominio(ind.application_domain)}\n"
            f"Fórmula: {ind.formula}" + (f"\nSiglas: {siglas}" if siglas else "")
            + (f"\n{avisos.nota_indice(ind.short_name)}" if avisos.nota_indice(ind.short_name) else ""))
        self._estados_lista()
        self._cargar_params()
        if previos:
            self.panel_params.set_valores(previos)
        self._repoblar_sensores(conservar=conservar_params)
        self._on_sensor()
        self.cambiado.emit()

    def _on_sensor(self) -> None:
        sen = self._sensor_actual()
        if sen is None:
            return
        if self._es_elev():             # `sen` es un Dem: sin máscara, nubes ni fechas
            self._f_sen.setRowVisible(self.lbl_desc_sensor, False)
            self._dem_id = sen.id
            self._escala_por_defecto(sen.escala_m)
            self._actualizar_avisos_fechas()
            self._actualizar_aviso_escala()
            self.cambiado.emit()
            return
        soporta = catalogo.soporta_mascara(sen.collection_id)  # [HALLAZGO-2.4] — recibe el ID string
        self.chk_mascara.setEnabled(soporta)
        if not soporta:
            self.chk_mascara.setChecked(False)
            self.chk_mascara.setToolTip(
                f"El sensor {sen.display_name} no tiene máscara de nubes automática."
            )
        else:
            self.chk_mascara.setToolTip(catalogo.descripcion_mascara(sen.collection_id))
            if not self._mascara_destildada:     # tildada por defecto salvo elección manual del usuario
                self.chk_mascara.setChecked(True)
        hay_prop_nubes = catalogo.propiedad_nubes(sen.collection_id) is not None
        self.chk_nubes.setEnabled(hay_prop_nubes)
        self.spin_nubes.setEnabled(hay_prop_nubes)
        if not hay_prop_nubes:
            self.chk_nubes.setChecked(False)
            self.chk_nubes.setToolTip(
                f"El sensor {sen.display_name} no informa % de nubes por escena.")
        else:
            self.chk_nubes.setToolTip(_TIP_NUBES)
        self.lbl_desc_sensor.setText(catalogo.descripcion_sensor(sen))
        self._f_sen.setRowVisible(self.lbl_desc_sensor, True)
        nativa = catalogo.escala_nativa(sen.collection_id)
        cambio_sensor = self._cid_previo is not None and sen.collection_id != self._cid_previo
        if cambio_sensor:
            self._msg_escala_repuesta = ""
        if nativa is not None:
            # Solo si cambia la resolución nativa (S2 -> Landsat -> MODIS): entre sensores de la misma
            # resolución (Landsat 8 -> 9) la escala que eligió el usuario sigue valiendo.
            if (cambio_sensor and self._escala_manual and not self._cargando
                    and nativa != self._nativa_previa and self.spin_escala.value() != nativa):
                self._escala_manual = False       # la escala manual era del sensor anterior
                self._msg_escala_repuesta = avisos.aviso_escala_repuesta(nativa)
            self._escala_por_defecto(nativa)
        self._cid_previo = sen.collection_id
        self._nativa_previa = nativa
        self._actualizar_aviso_escala()
        self._aplicar_limites_fechas()
        self.cambiado.emit()

    def _actualizar_aviso_escala(self) -> None:
        """Línea bajo la escala: 'repuesta a X m' (tras cambiar de sensor) o 'más fino que el sensor'."""
        sen = self._sensor_actual()
        texto = ""
        if sen is not None:
            if self._es_elev():
                texto = avisos.aviso_escala(self.spin_escala.value(), sen.escala_m, "modelo")
            elif hasattr(sen, "collection_id"):
                texto = avisos.aviso_escala(self.spin_escala.value(),
                                            catalogo.escala_nativa(sen.collection_id))
        texto = self._msg_escala_repuesta or texto
        self.lbl_aviso_escala.setText(texto)
        self._form_resto.setRowVisible(self.lbl_aviso_escala, bool(texto))

    def _actualizar_avisos_fechas(self, *_args) -> None:
        """Avisos vivos que dependen de fechas y composición: épocas distintas (Comparación),
        falla SLC de Landsat 7 y MODIS sin máscara. Informativos: no bloquean nada."""
        elev_ = self._es_elev()
        epocas = ""
        if not elev_ and self.producto_actual() is Producto.COMPARACION:
            (a_i, a_f), (b_i, b_f) = self._periodos_iso()
            if a_i < a_f and b_i < b_f and avisos.epocas_distintas((a_i, a_f), (b_i, b_f)):
                epocas = avisos.AVISO_EPOCAS
        self.lbl_aviso_epocas.setText(epocas)
        self._form_resto.setRowVisible(self.lbl_aviso_epocas, bool(epocas))
        sen = self._sensor_actual()
        calidad = []
        if not elev_ and sen is not None and hasattr(sen, "collection_id"):
            for t in (avisos.aviso_slc(sen.collection_id, self._periodos_iso(),
                                       self.combo_comp.currentData()),
                      avisos.aviso_sin_mascara(sen.collection_id)):
                if t:
                    calidad.append(t)
        self.lbl_aviso_calidad.setText("\n".join(calidad))
        self._f_sen.setRowVisible(self.lbl_aviso_calidad, bool(calidad))

    def _escala_por_defecto(self, valor: int) -> None:
        """Pone la escala nativa de la fuente salvo que el usuario la haya editado."""
        if self._escala_manual:
            return
        self.spin_escala.blockSignals(True)   # set programático: ni cambiado extra ni flag manual
        try:
            self.spin_escala.setValue(valor)
        finally:
            self.spin_escala.blockSignals(False)

    def producto_actual(self) -> Producto:
        return Producto(self.combo_producto.currentData())

    def _on_producto(self) -> None:
        """Período visible solo con serie; con serie o tabla la salida no aplica (se deshabilita).
        No emite `cambiado`: lo hace la conexión directa del combo."""
        if self._es_elev() and self.producto_actual() in (Producto.SERIE_TEMPORAL, Producto.COMPARACION):
            # serie y comparación no aplican a un DEM (aunque lleguen por código: el ítem está deshabilitado)
            self.combo_producto.setCurrentIndex(self.combo_producto.findData(Producto.IMAGEN))
            return
        prod = self.producto_actual()
        self._form_resto.setRowVisible(self.combo_periodo, prod is Producto.SERIE_TEMPORAL)
        self._form_resto.setRowVisible(self.combo_resumen, prod is Producto.SERIE_TEMPORAL)
        self.lbl_desc_producto.setText(DESCRIPCION_PRODUCTO[prod])
        self._actualizar_archivos()
        comparar = prod is Producto.COMPARACION
        if comparar and self._prod_previo is not Producto.COMPARACION and not self._cargando:
            self._fechas_por_defecto_comparacion()
        self._prod_previo = prod
        if not comparar:
            self._mostrar_info_fechas("")
        self.lbl_desde.setText("Antes: desde" if comparar else "Desde")
        self.lbl_hasta.setText("Antes: hasta" if comparar else "Hasta")
        for w in (self.fecha_inicio_2, self.fecha_fin_2):
            self._form_resto.setRowVisible(w, comparar)
        self._aplicar_limites_fechas()

    def _archivos_aplica(self) -> bool:
        """El combo Archivos (stack / separados) tiene sentido solo si la receta entrega imágenes con más de
        una banda posible y la salida las escribe (descarga o Drive): varios índices, Comparación, o la
        serie con imágenes. Se decide por el estado del formulario, no por la visibilidad del widget."""
        prod = self.producto_actual()
        if self.combo_salida.currentData() not in (Salida.DESCARGA.value, Salida.DRIVE.value):
            return False
        if prod is Producto.SERIE_TEMPORAL:
            return self.chk_imagenes_serie.isChecked()
        if prod is Producto.COMPARACION:
            return True
        return prod is Producto.IMAGEN and len(self.indices_seleccionados()) > 1

    def _actualizar_archivos(self) -> None:
        """Visibilidad de la casilla de imágenes de la serie y del combo Archivos, y habilitación de la
        Salida (la serie la usa solo con imágenes). No emite `cambiado`."""
        prod = self.producto_actual()
        serie = prod is Producto.SERIE_TEMPORAL
        self._form_resto.setRowVisible(self.chk_imagenes_serie, serie)
        self.combo_salida.setEnabled(prod in (Producto.IMAGEN, Producto.COMPARACION)
                                     or (serie and self.chk_imagenes_serie.isChecked()))
        self._form_resto.setRowVisible(self.combo_archivos, self._archivos_aplica())

    def _poner_fechas(self, pares) -> None:
        """Set programático de fechas (sin señales: ni `cambiado` ni marca de "editada")."""
        for de, d in pares:
            de.blockSignals(True)
            de.setDate(d)
            de.blockSignals(False)

    def _fechas_por_defecto_comparacion(self) -> None:
        """Al activar Comparación. Sin fechas editadas: después = el período actual; antes = mismo
        largo, un año antes. Con fechas editadas: 'antes' queda como lo puso el usuario y 'después'
        arranca donde termina 'antes' (mismo largo, hasta hoy como máximo); solo si no hay lugar se
        corre 'antes'. Siempre avisa qué completó (línea informativa)."""
        ini, fin = self.fecha_inicio.date(), self.fecha_fin.date()
        largo = ini.daysTo(fin)
        if self._fechas_editadas:
            d_fin = min(fin.addDays(largo), QDate.currentDate())
            if d_fin > fin:
                self._poner_fechas(((self.fecha_inicio_2, fin), (self.fecha_fin_2, d_fin)))
                self._mostrar_info_fechas(
                    f"Completé el período 'después' con {fin.toString('yyyy-MM-dd')} → "
                    f"{d_fin.toString('yyyy-MM-dd')}. Revisalo.")
                return
        ant_fin = fin.addYears(-1)
        if ant_fin > ini:
            ant_fin = ini
        ant_ini = ant_fin.addDays(-largo)
        self._poner_fechas(((self.fecha_inicio_2, ini), (self.fecha_fin_2, fin),
                            (self.fecha_inicio, ant_ini), (self.fecha_fin, ant_fin)))
        f = "yyyy-MM-dd"
        if self._fechas_editadas:
            self._mostrar_info_fechas(
                f"Corrí 'antes' a {ant_ini.toString(f)} → {ant_fin.toString(f)} para dejar lugar a "
                f"'después' ({ini.toString(f)} → {fin.toString(f)}). Revisalo.")
        else:
            self._mostrar_info_fechas(
                f"Completé el período 'después' con {ini.toString(f)} → {fin.toString(f)}. Revisalo.")

    def _mostrar_info_fechas(self, texto: str) -> None:
        self.lbl_info_fechas.setText(texto)
        self._form_resto.setRowVisible(self.lbl_info_fechas, bool(texto))

    def _on_fecha_usuario(self) -> None:
        """El usuario cambió una fecha (los set programáticos van con señales bloqueadas o con
        `_cargando`): deja de ser "por defecto" y se borra el aviso de fechas completadas."""
        if self._cargando:
            return
        self._fechas_editadas = True
        self._mostrar_info_fechas("")

    def _leer_features(self) -> dict | None:
        """FeatureCollection del AOI si es un archivo (shapefile/GeoJSON) con ≥1 feature; si no, None."""
        d = self.selector_aoi.descriptor()
        if not d or d.get("tipo") not in {"shapefile", "geojson"} or not d.get("ruta"):
            return None
        try:
            return FuenteAOI.desde_archivo_features(d["ruta"])
        except FuenteAOIError:
            return None     # el error al usuario lo da receta_actual vía desde_descriptor

    def _geometria_aoi(self, descriptor: dict) -> dict:
        """`FuenteAOI.desde_descriptor` con cache para AOI-archivo (leer + disolver es caro).
        Levanta FuenteAOIError (también cacheado) como el original."""
        if descriptor.get("tipo") not in {"shapefile", "geojson"}:
            return FuenteAOI.desde_descriptor(descriptor)
        clave = (descriptor.get("tipo"), descriptor.get("ruta"))
        if self._cache_geometria is None or self._cache_geometria[0] != clave:
            try:
                self._cache_geometria = (clave, FuenteAOI.desde_descriptor(descriptor), None)
            except FuenteAOIError as e:
                self._cache_geometria = (clave, None, str(e))
        _, geometria, error = self._cache_geometria
        if error is not None:
            raise FuenteAOIError(error)
        return geometria

    def _on_aoi_cambiado(self) -> None:
        """Cambió el AOI: relee las features (única lectura, no por tecla) y habilita/deshabilita la tabla."""
        self._cache_geometria = None     # mismo archivo re-elegido (pudo cambiar en disco): releer
        if self._cargando:
            return
        self._features_aoi = self._leer_features()
        self._actualizar_habilitacion_tabla()

    def _actualizar_habilitacion_tabla(self) -> bool:
        """Habilita 'Tabla por polígono' solo con features. Devuelve False si estaba elegida y volvió
        a Imagen por falta de features."""
        habilitada = self._features_aoi is not None
        idx = self.combo_producto.findData(Producto.TABLA_POLIGONOS)
        self.combo_producto.model().item(idx).setEnabled(habilitada)
        self.combo_producto.setItemData(
            idx, _TIP_TABLA if habilitada else _TIP_TABLA_NO, Qt.ItemDataRole.ToolTipRole)
        if not habilitada and self.producto_actual() is Producto.TABLA_POLIGONOS:
            self.combo_producto.setCurrentIndex(self.combo_producto.findData(Producto.IMAGEN))
            return False
        return True

    def _on_escala_editada(self) -> None:
        self._escala_manual = True
        self._msg_escala_repuesta = ""
        self._actualizar_aviso_escala()

    def _mensaje_fechas(self) -> str | None:
        return self._diagnostico_fechas()[0] or self._mensaje_periodos()

    def _mensaje_periodos(self) -> str | None:
        """Serie temporal: si el rango da más períodos que el tope, dice cuántos y qué período sí entra."""
        if self._es_elev() or self.producto_actual() is not Producto.SERIE_TEMPORAL:
            return None
        ini = self.fecha_inicio.date().toString("yyyy-MM-dd")
        fin = self.fecha_fin.date().toString("yyyy-MM-dd")
        try:
            periodos(ini, fin, self.combo_periodo.currentData())
            return None
        except DemasiadosPeriodos as e:
            entran = []
            for p in PERIODOS:
                try:
                    entran.append(f"{_ETIQUETAS_PERIODO.get(p, p)} ({len(periodos(ini, fin, p))})")
                except (DemasiadosPeriodos, ValueError):
                    pass
            sug = (f" Con estas fechas entra: {', '.join(entran)}." if entran else "")
            return (f"La serie daría {e.n} períodos y el máximo es "
                    f"{TOPE_PERIODOS}.{sug} O acortá las fechas.")
        except ValueError:
            return None

    def _diagnostico_fechas(self) -> tuple[str | None, list]:
        """(motivo, sensores sugeridos). Motivo por el que las fechas no sirven (Desde ≥ Hasta, o fuera de lo que tiene el
        sensor), o None. La app NO corrige las fechas: el usuario ve el problema y lo arregla.
        filterDate excluye la fecha final: Desde == Hasta daría 0 imágenes."""
        if self._es_elev():
            return None, []
        comparar = self.producto_actual() is Producto.COMPARACION
        ini, fin = self.fecha_inicio.date(), self.fecha_fin.date()
        if ini >= fin:
            return ("Antes: la fecha Desde tiene que ser anterior a Hasta" if comparar
                    else "La fecha Desde tiene que ser anterior a Hasta"), []
        if comparar:
            ini2, fin2 = self.fecha_inicio_2.date(), self.fecha_fin_2.date()
            if ini2 >= fin2:
                return "Después: la fecha Desde tiene que ser anterior a Hasta", []
            if fin > ini2:
                f = "yyyy-MM-dd"
                return (f"Los períodos antes y después se superponen: 'antes' termina el {fin.toString(f)} "
                        f"y 'después' empieza el {ini2.toString(f)}. 'Antes' tiene que terminar a más "
                        "tardar cuando empieza 'después'."), []
        sen = self._sensor_actual()
        if sen is None or not hasattr(sen, "collection_id"):
            return None, []
        ini_s, fin_s = catalogo.rango_fechas(sen.collection_id)
        qmin = QDate.fromString(ini_s, "yyyy-MM-dd") if ini_s else None
        qmax = QDate.fromString(fin_s, "yyyy-MM-dd") if fin_s else QDate.currentDate()
        pares = [(ini, fin)] + ([(ini2, fin2)] if comparar else [])
        for a, b in pares:
            if qmin is not None and (a < qmin or b < qmin):
                return self._texto_antes_del_sensor(sen, ini_s, pares)
            if b > qmax:
                hasta = fin_s or qmax.toString("yyyy-MM-dd")
                return f"{sen.display_name} tiene datos hasta {hasta}", []
        return None, []

    def _texto_antes_del_sensor(self, sen, ini_s: str, pares) -> tuple[str, list]:
        """Fechas anteriores al primer dato del sensor: dice desde cuándo hay datos y qué otros
        sensores (con las bandas de los índices elegidos) sí cubren esas fechas."""
        f = "yyyy-MM-dd"
        periodos = [(a.toString(f), b.toString(f)) for a, b in pares]
        anios = sorted({int(x[:4]) for p in periodos for x in p})
        de_anios = str(anios[0]) if len(anios) == 1 else f"{anios[0]} a {anios[-1]}"
        indices = ", ".join(self.indices_seleccionados())
        base = (f"{catalogo.nombre_corto(sen)} empieza el {ini_s[8:10]}/{ini_s[5:7]}/{ini_s[:4]} "
                f"y tus fechas son de {de_anios}.")
        sugeridos, vistos = [], set()
        for p in catalogo.sensores_que_cubren(catalogo.sensores_ofrecidos(self.indices_seleccionados()),
                                              periodos):
            n = catalogo.nombre_corto(p)
            if p.collection_id != sen.collection_id and n not in vistos:
                vistos.add(n)
                sugeridos.append(p)
        if not sugeridos:
            return f"{base} Ningún sensor con las bandas de {indices} tiene datos para esas fechas.", []
        lista = ", ".join(f"{catalogo.nombre_corto(p)} (desde {p.fecha_inicio[:4]})" for p in sugeridos[:3])
        return f"{base} Para esas fechas, con {indices}, sirven: {lista}.", sugeridos

    def motivo_bloqueo(self) -> str | None:
        """Por qué no se puede ejecutar aunque falte o no la zona: sin índice o fechas inválidas."""
        if not self._sel:
            return "Elegí al menos un derivado de elevación" if self._es_elev() else "Elegí al menos un índice"
        if not self._es_elev() and self._sin_sensor_comun:
            return "Ningún sensor tiene todos los índices elegidos"
        return self._mensaje_fechas()

    def _aplicar_limites_fechas(self) -> None:
        """Muestra junto a las fechas el motivo de invalidez (ver `_mensaje_fechas`); no corrige
        ni recorta nada. No emite `cambiado`."""
        msg, self._sugeridos = self._diagnostico_fechas()
        msg = msg or self._mensaje_periodos()
        self.lbl_fechas.setText(msg or "")
        self._form_resto.setRowVisible(self.lbl_fechas, bool(msg))
        self._actualizar_avisos_fechas()
        if not self._es_elev():
            self._rotular_sensores()
        if self._sugeridos:
            self.btn_usar_sugerido.setText(f"Usar {catalogo.nombre_corto(self._sugeridos[0])}")
        self._form_resto.setRowVisible(self.btn_usar_sugerido, bool(self._sugeridos))

    def _usar_sensor_sugerido(self) -> None:
        """Cambia el combo al primer sensor que cubre las fechas y avisa por qué."""
        if not self._sugeridos:
            return
        previo = self._sensor_actual()
        destino = self._sugeridos[0]
        idx = next((i for i in range(self.combo_sensor.count())
                    if getattr(self.combo_sensor.itemData(i), "collection_id", None) == destino.collection_id), -1)
        if idx < 0:
            return
        self.combo_sensor.setCurrentIndex(idx)      # dispara _on_sensor
        self._mostrar_aviso_sensor(
            f"Cambié a {catalogo.nombre_corto(destino)} porque {catalogo.nombre_corto(previo)} "
            "no tiene datos en esas fechas.")

    def actualizar_estimacion(self, receta: Receta | None) -> None:
        """Aviso vivo de tamaño bajo la escala (solo producto Imagen). La propiedad
        dinámica `nivel` (sin_area | ok | aviso | alerta) queda para que el estilo la pinte."""
        self._mostrar_aviso_bandas("")
        imagenes_serie = receta is not None and receta.producto is Producto.SERIE_TEMPORAL and receta.imagenes_serie
        if receta is None or not (receta.producto in (Producto.IMAGEN, Producto.COMPARACION) or imagenes_serie):
            self._mostrar_aviso("", "")         # la estimación de descarga solo aplica a las imágenes
            return
        try:
            bbox = bbox_de(receta.geometria) if tiene_area(receta.geometria) else None
            n_bandas = len(_img.bandas_receta(receta))      # comparación: 3 por índice; serie: índices x períodos
            if imagenes_serie:
                aviso = _img.aviso_tamano_imagenes_serie(bbox, receta.escala, n_bandas, receta.salida)
            else:
                aviso = aviso_de_tamano(bbox, receta.escala, n_bandas=n_bandas,
                                        descarga_directa=receta.salida == Salida.DESCARGA)
        except Exception:  # noqa: BLE001 — geometría vacía/inválida / demasiados períodos: etiqueta vacía, nunca levanta
            self._mostrar_aviso("", "")
            return
        self._mostrar_aviso(aviso.texto, aviso.nivel)
        if receta.salida is not Salida.PREVIEW:
            self._mostrar_aviso_bandas(_img.aviso_bandas(n_bandas))

    def _mostrar_aviso_bandas(self, texto: str) -> None:
        self.lbl_aviso_bandas.setText(texto)
        self._form_resto.setRowVisible(self.lbl_aviso_bandas, bool(texto))
        tema.marcar(self.lbl_aviso_bandas, "nivel", "aviso" if texto else "")

    def _mostrar_aviso(self, texto: str, nivel: str) -> None:
        self.lbl_estimacion.setText(texto)
        self._form_resto.setRowVisible(self.lbl_estimacion, bool(texto))   # sin hueco si no aplica
        tema.marcar(self.lbl_estimacion, "nivel", nivel)   # el color lo decide el QSS del tema

    def umbral_nubes(self) -> int:
        """Valor del spin de nubes (X de "< X %"), aunque el checkbox esté destildado."""
        return self.spin_nubes.value()

    def receta_actual(self) -> Receta | None:
        """Arma la Receta desde el estado del form, o None si falta algo obligatorio
        o si no se pudo armar (motivo en `ultimo_error`)."""
        self._error_aoi = None
        self._error_receta = None
        ind = self._indice_actual()
        sen = self._sensor_actual()
        descriptor = self.selector_aoi.descriptor()
        if not self._sel:
            self._error_receta = ("Elegí al menos un derivado de elevación." if self._es_elev()
                                  else "Elegí al menos un índice.")
            return None
        err_coord = self.selector_aoi.error()
        if err_coord:
            self._error_aoi = err_coord
            return None
        if sen is None or descriptor is None:
            return None
        try:
            geometria = self._geometria_aoi(descriptor)
        except FuenteAOIError as e:
            self._error_aoi = str(e)
            return None
        tabla = self.producto_actual() is Producto.TABLA_POLIGONOS
        if tabla and self._features_aoi is None:
            self._error_receta = ("La tabla por polígono requiere un shapefile o GeoJSON con "
                                  "polígonos; no está disponible con rectángulo ni dibujo.")
            return None
        if tabla and self._es_elev() and "sombreado" in self.indices_seleccionados():
            self._error_receta = MOTIVO_SOMBREADO_TABLA
            return None
        msg_fechas = self._mensaje_fechas()
        if msg_fechas:
            self._error_receta = msg_fechas
            return None
        if (self.producto_actual() is Producto.SERIE_TEMPORAL and self.chk_imagenes_serie.isChecked()
                and self.combo_salida.currentData() == Salida.PREVIEW.value):
            self._error_receta = ("Las imágenes de la serie se descargan o van a Drive: "
                                  "elegí la salida Descarga o Drive (no Preview).")
            return None
        return self._armar_receta(sen, geometria, tabla)

    def _armar_receta(self, sen, geometria: dict, tabla: bool) -> Receta:
        comparar = self.producto_actual() is Producto.COMPARACION and not self._es_elev()
        if self._es_elev():
            return Receta(
                indices=self.indices_seleccionados(),             # derivados, en orden de tildado
                sensor=sen.id,                                    # id del DEM ("GLO30" | "SRTM")
                geometria=geometria,
                fecha_inicio="", fecha_fin="",                    # el DEM no usa fechas
                mascara_nubes=False, composicion=Composicion.MOSAICO,
                salida=self.combo_salida.currentData(),
                escala=self.spin_escala.value(),
                max_nubes_pct=None,
                producto=self.producto_actual(),
                features=self._features_aoi if tabla else None,
                fuente=elev.FUENTE_ELEVACION,
                archivos=self._archivos_actual(),
            )
        return Receta(
            indices=self.indices_seleccionados(),                 # strings, no objetos Indice; [0] = principal
            sensor=sen.collection_id,                             # string, no el objeto Sensor
            geometria=geometria,                                   # GeoJSON dict (F1) — campo `geometria`, no `aoi`
            fecha_inicio=self.fecha_inicio.date().toString("yyyy-MM-dd"),
            fecha_fin=self.fecha_fin.date().toString("yyyy-MM-dd"),
            mascara_nubes=self.chk_mascara.isChecked(),
            composicion=self.combo_comp.currentData(),            # string .value — __post_init__ coacciona a enum
            salida=self.combo_salida.currentData(),               # "descarga" — matchea Salida.DESCARGA
            escala=self.spin_escala.value(),
            parametros=self.panel_params.valores(),
            max_nubes_pct=(self.spin_nubes.value()
                           if self.chk_nubes.isChecked() and self.chk_nubes.isEnabled() else None),
            producto=self.producto_actual(),
            periodo=(self.combo_periodo.currentData()
                     if self.producto_actual() is Producto.SERIE_TEMPORAL else None),
            features=self._features_aoi if tabla else None,
            fecha_inicio_2=(self.fecha_inicio_2.date().toString("yyyy-MM-dd") if comparar else None),
            fecha_fin_2=(self.fecha_fin_2.date().toString("yyyy-MM-dd") if comparar else None),
            archivos=self._archivos_actual(),
            imagenes_serie=(self.producto_actual() is Producto.SERIE_TEMPORAL
                            and self.chk_imagenes_serie.isChecked()),
            resumen_zona=(self.combo_resumen.currentData()
                          if self.producto_actual() is Producto.SERIE_TEMPORAL else MEDIA),
        )

    def _archivos_actual(self) -> str:
        """'separados' solo si el combo aplica a la receta actual; si no, 'stack' (el default)."""
        return self.combo_archivos.currentData() if self._archivos_aplica() else "stack"

    def cargar_receta(self, cargada) -> list[str]:
        """Inverso de `receta_actual`: vuelca una `RecetaCargada` en los widgets y emite
        `cambiado` UNA vez al final. Devuelve avisos (AOI degradado, valores no aplicables).
        Levanta ValueError (form intacto) si algún índice no existe, o si el sensor no existe
        o no es común a todos los índices. Imagen, serie (con su período) y tabla por polígono se restauran; la
        tabla necesita un AOI-archivo con polígonos: si el cargado no los tiene (bbox, dibujo o
        archivo ausente) avisa y queda como imagen."""
        r = cargada.receta
        if elev.es_elevacion(r.fuente):
            return self._cargar_receta_elevacion(cargada)
        cat = catalogo.cargar_catalogo()
        desconocidos = [i for i in r.indices if i not in cat]
        if desconocidos:
            raise ValueError(f"Índice(s) que no existen en el catálogo: {', '.join(desconocidos)}.")
        ids = [s.collection_id for s in catalogo.sensores_ofrecidos(list(r.indices))]
        sensor_id = r.sensor
        aviso_sensor = ""
        if sensor_id not in ids and catalogo.es_deprecada(sensor_id) and sensor_id in catalogo.PERFILES:
            viejo = catalogo.PERFILES[sensor_id].display_name
            equiv = catalogo.equivalente_vigente(sensor_id)
            if equiv in ids:
                nuevo = catalogo.PERFILES[equiv].display_name
                sensor_id_viejo, sensor_id = sensor_id, equiv
                aviso_sensor = (f"{viejo} {catalogo.motivo_deprecacion(sensor_id_viejo)}: se seleccionó {nuevo}. "
                                f"Revisá que sea lo que querés antes de ejecutar.")
            else:
                raise ValueError(
                    f"{viejo} {catalogo.motivo_deprecacion(sensor_id)} y no hay un equivalente compatible con "
                    f"{', '.join(r.indices)}: elegí otro sensor.")
        if sensor_id not in ids:
            raise ValueError(
                f"El sensor '{r.sensor}' no existe o no es compatible con {', '.join(r.indices)}.")
        if self._es_elev():              # receta espectral sobre el modo elevación: volver al espectral
            self.blockSignals(True)
            try:
                self._aplicar_fuente(elev.FUENTE_ESPECTRAL)
            finally:
                self.blockSignals(False)
        self._limpiar_filtro_indices()   # un filtro activo no debe ocultar el índice a cargar
        avisos: list[str] = [aviso_sensor] if aviso_sensor else []
        idx_prod = self.combo_producto.findData(r.producto)
        self.blockSignals(True)      # _on_principal/_on_sensor/params emiten adentro
        self._cargando = True        # el AOI se evalúa una vez, al final (set_descriptor limpia antes)
        self._fechas_editadas = True     # las fechas de una receta guardada también las eligió el usuario
        self._mostrar_info_fechas("")
        try:
            self._sel = list(r.indices)               # ya validados: todos comparten sensor con r.sensor
            self._on_principal()                      # repuebla lista, chips, sensores y params
            self.combo_sensor.blockSignals(True)
            self.combo_sensor.setCurrentIndex(
                next(i for i in range(self.combo_sensor.count())
                     if self.combo_sensor.itemData(i).collection_id == sensor_id))
            self.combo_sensor.blockSignals(False)
            self._on_sensor()                         # máscara, escala nativa y límites de F1

            self.fecha_fin.setDate(QDate.fromString(r.fecha_fin, "yyyy-MM-dd"))
            self.fecha_inicio.setDate(QDate.fromString(r.fecha_inicio, "yyyy-MM-dd"))
            if r.producto is Producto.COMPARACION:
                self.fecha_fin_2.setDate(QDate.fromString(r.fecha_fin_2, "yyyy-MM-dd"))
                self.fecha_inicio_2.setDate(QDate.fromString(r.fecha_inicio_2, "yyyy-MM-dd"))

            if self.chk_mascara.isEnabled():
                self.chk_mascara.setChecked(r.mascara_nubes)
                self._mascara_destildada = not r.mascara_nubes
            elif r.mascara_nubes:
                avisos.append("El sensor no tiene máscara de nubes: se dejó desactivada.")
            if r.max_nubes_pct is not None:
                self.spin_nubes.setValue(r.max_nubes_pct)
            if self.chk_nubes.isEnabled():
                self.chk_nubes.setChecked(r.max_nubes_pct is not None)
            elif r.max_nubes_pct is not None:
                avisos.append("El sensor no informa % de nubes: se quitó el filtro por escena.")
            self.combo_comp.setCurrentIndex(max(0, self.combo_comp.findData(r.composicion.value)))
            idx_sal = self.combo_salida.findData(r.salida.value)
            if idx_sal >= 0 and self.combo_salida.model().item(idx_sal).isEnabled():
                self.combo_salida.setCurrentIndex(idx_sal)
            else:
                avisos.append(f"La salida '{r.salida.value}' no está disponible: se dejó la actual.")
            self.combo_producto.setCurrentIndex(idx_prod)   # _on_producto: período, salida y fechas "después"
            self.combo_resumen.setCurrentIndex(self.combo_resumen.findData(r.resumen_zona))
            self.chk_imagenes_serie.setChecked(r.imagenes_serie)
            self.combo_archivos.setCurrentIndex(max(0, self.combo_archivos.findData(r.archivos)))
            self._actualizar_archivos()
            self._aplicar_limites_fechas()
            if r.periodo is not None:
                self.combo_periodo.setCurrentIndex(self.combo_periodo.findData(r.periodo))
            self.spin_escala.setValue(r.escala)
            if self.spin_escala.value() != r.escala:
                avisos.append(f"Escala {r.escala} m fuera de rango: se ajustó a {self.spin_escala.value()} m.")
            self._escala_manual = True    # lo cargado no lo pisa el default por sensor
            self.panel_params.set_valores(r.parametros)

            self._aplicar_aoi_cargado(cargada, avisos)
        finally:
            self._cargando = False
            self.combo_sensor.blockSignals(False)
            self.blockSignals(False)
        self.cambiado.emit()
        return avisos

    def _aplicar_aoi_cargado(self, cargada, avisos: list[str]) -> None:
        """Vuelca el AOI de una receta cargada (o su geometría embebida si el archivo no está)
        y recalcula features y habilitación de la tabla. Llamar con `_cargando` en True."""
        r = cargada.receta
        d = cargada.descriptor_aoi
        tipo = d.get("tipo") if d else None
        features_embebidas = None
        if tipo in {"bbox", "geojson-dict"} or (
                tipo in {"shapefile", "geojson"} and d.get("ruta") and Path(d["ruta"]).exists()):
            self.selector_aoi.set_descriptor(d)
        else:
            motivo = (f"No se encontró {d['ruta']}" if d and d.get("ruta")
                      else "La receta no traía descriptor de zona")
            avisos.append(f"{motivo}: se cargó la geometría embebida como zona dibujada.")
            self.selector_aoi.set_descriptor({"tipo": "geojson-dict", "geojson": r.geometria})
            features_embebidas = r.features   # D1: la tabla sobrevive sin el archivo original
        self._cargando = False
        self._features_aoi = (features_embebidas if features_embebidas is not None
                              else self._leer_features())
        if not self._actualizar_habilitacion_tabla():
            avisos.append(
                "La tabla por polígono necesita un shapefile o GeoJSON con polígonos: "
                "se cargó como imagen.")

    def _cargar_receta_elevacion(self, cargada) -> list[str]:
        """`cargar_receta` para `fuente == "elevacion"`: pasa al modo elevación (si no estaba) y vuelca
        DEM, derivados, producto, salida, escala y AOI. Un `cambiado` al final."""
        r = cargada.receta
        avisos: list[str] = []
        self.blockSignals(True)
        self._cargando = True
        try:
            self._aplicar_fuente(elev.FUENTE_ELEVACION)
            self._sel = list(r.indices)
            self._dem_id = r.sensor
            self._poblar_combo_dem()
            self._estados_lista()
            self._on_sensor()
            idx_sal = self.combo_salida.findData(r.salida.value)
            if idx_sal >= 0 and self.combo_salida.model().item(idx_sal).isEnabled():
                self.combo_salida.setCurrentIndex(idx_sal)
            else:
                avisos.append(f"La salida '{r.salida.value}' no está disponible: se dejó la actual.")
            self.combo_producto.setCurrentIndex(self.combo_producto.findData(r.producto))
            self.combo_archivos.setCurrentIndex(max(0, self.combo_archivos.findData(r.archivos)))
            self._actualizar_archivos()
            self.spin_escala.setValue(r.escala)
            if self.spin_escala.value() != r.escala:
                avisos.append(f"Escala {r.escala} m fuera de rango: se ajustó a {self.spin_escala.value()} m.")
            self._escala_manual = True
            self._aplicar_aoi_cargado(cargada, avisos)
        finally:
            self._cargando = False
            self.blockSignals(False)
        self.cambiado.emit()
        return avisos

    def motivo_receta_incompleta(self) -> str:
        """Texto para el visor/barra de estado cuando `receta_actual()` es None."""
        err = self.ultimo_error()
        if err:
            return err
        if self.selector_aoi.descriptor() is None:
            return ("Falta la zona de estudio: dibujala en el mapa, cargá un archivo "
                    "o ingresá coordenadas")
        return self.motivo_bloqueo() or "Completá el formulario (índice, sensor y zona) para ver el script."

    def ultimo_error(self) -> str | None:
        """Motivo legible por el que la última `receta_actual` devolvió None (zona, fechas
        o tabla sin polígonos), o None si solo faltaba completar algo."""
        if self._error_aoi:
            return f"Zona inválida: {self._error_aoi}"
        return self._error_receta
