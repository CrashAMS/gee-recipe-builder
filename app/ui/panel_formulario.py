"""Formulario index-first: índice → sensor → zona → fechas → máscara → composición → salida."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QFormLayout, QComboBox, QCheckBox, QDateEdit, QLabel, QFrame,
    QSpinBox, QLineEdit, QHBoxLayout, QListWidget, QListWidgetItem,
)
from pathlib import Path

from PySide6.QtCore import Signal, QDate, Qt

from app.dominio import catalogo
from app.dominio.aoi import FuenteAOI, bbox_de, tiene_area
from app.dominio.estimador import aviso_de_tamano
from app.dominio.errores import FuenteAOIError, RangoFechasInvalido
from app.dominio.receta import PERIODOS, Producto, Receta, Salida
from app.ui import tema
from app.ui.widget_parametros import PanelParametros
from app.ui.widget_aoi import SelectorAOI

COMPOSICIONES = [
    ("Mediana", "median"), ("Media", "mean"), ("Mínimo", "min"),
    ("Máximo", "max"), ("Mosaico (más reciente)", "mosaic"),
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
]
_TIP_TABLA = "Media, mínimo, máximo, desvío y n de cada índice por polígono, conservando los atributos del archivo."
_TIP_TABLA_NO = "Requiere un shapefile o GeoJSON con polígonos; no disponible con rectángulo ni dibujo"
_ETIQUETAS_PERIODO = {"mensual": "Mensual", "16_dias": "16 días", "anual": "Anual"}
_ANCHO_ETIQUETAS = 88   # px; entra "Composición" con la fuente del tema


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
        self._aplicando_limites = False
        self._extras: list[str] = []         # índices tildados además del principal, en orden de tildado
        self._filtrados: list = []           # resultado vigente de catalogo.buscar (contenido de la lista)
        self._cache_sensores: dict[str, frozenset[str]] = {}
        self._features_aoi: dict | None = None   # FeatureCollection del AOI-archivo (solo se relee al cambiar el AOI)
        # PERF-2: geometría disuelta del AOI-archivo cacheada por (tipo, ruta) → (geometría | error).
        # Se invalida al cambiar el AOI; receta_actual() deja de leer disco en cada llamada.
        self._cache_geometria: tuple[tuple, dict | None, str | None] | None = None
        self._cargando = False                   # True durante cargar_receta (el AOI se evalúa al final)

        # --- Índice (primera decisión, index-first) ---
        caja_indice, cuerpo = _tarjeta(1, "Índice espectral")
        f_idx = _form_layout(cuerpo)
        self.combo_indice = QComboBox()
        # Sin esto, QComboBox mide TODOS los ítems para dimensionarse (algunos nombres
        # del catálogo ASI superan los 90 caracteres) y fuerza scroll horizontal en
        # el panel entero. Se acota el ancho; el texto elegido se elide con "…" y el
        # nombre completo queda visible en lbl_desc debajo del combo.
        self.combo_indice.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo_indice.setMinimumContentsLength(28)
        # Buscador: texto libre + dominio. Filtran el contenido de combo_indice (selección única).
        self.edit_buscar = QLineEdit()
        self.edit_buscar.setPlaceholderText("Buscar por sigla, nombre o dominio…")
        self.edit_buscar.setClearButtonEnabled(True)
        self.combo_dominio = QComboBox()
        self.combo_dominio.addItem("Todos los dominios", None)
        for dom in catalogo.listar_dominios():
            self.combo_dominio.addItem(catalogo.etiqueta_dominio(dom), dom)
        # Multi-selección (F7): el principal (combo) va tildado y fijo; los extras se tildan acá.
        self.lista_indices = QListWidget()
        self.lista_indices.setFixedHeight(110)
        # Nombres largos del catálogo: se eliden con "…" (el completo está en el tooltip del combo
        # y en la descripción) en vez de sumar una barra horizontal a una lista de 110 px.
        self.lista_indices.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lista_indices.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.lista_indices.setToolTip("Tildá índices extra: se descargan juntos en un GeoTIFF multibanda")
        self.lbl_seleccion = QLabel()
        self.lbl_seleccion.setWordWrap(True)
        self.lbl_seleccion.setProperty("rol", "subtitulo")
        self._poblar_combo_indices(catalogo.buscar())
        self.lbl_desc = QLabel()
        self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setProperty("rol", "ayuda")
        self.panel_params = PanelParametros()
        f_idx.addRow("Buscar", self.edit_buscar)
        f_idx.addRow("Dominio", self.combo_dominio)
        f_idx.addRow("Índice", self.combo_indice)
        f_idx.addRow("Sumar", self.lista_indices)
        f_idx.addRow("Elegidos", self.lbl_seleccion)
        f_idx.addRow(self.lbl_desc)
        f_idx.addRow("Parámetros", self.panel_params)
        self._f_idx = f_idx
        raiz.addWidget(caja_indice)

        # --- Sensor (filtrado por el índice) ---
        caja_sensor, cuerpo = _tarjeta(2, "Sensor")
        f_sen = _form_layout(cuerpo)
        self.combo_sensor = QComboBox()
        f_sen.addRow("Sensor", self.combo_sensor)
        raiz.addWidget(caja_sensor)

        # --- Zona (AOI) ---
        caja_aoi, cuerpo = _tarjeta(3, "Zona de estudio (AOI)")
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
            de.setDisplayFormat("yyyy-MM-dd")
        self.chk_mascara = QCheckBox("Aplicar máscara de nubes")
        self.chk_mascara.setChecked(True)
        self.chk_nubes = QCheckBox("Descartar escenas con nubes ≥")
        self.spin_nubes = QSpinBox()
        self.spin_nubes.setRange(0, 100)
        self.spin_nubes.setValue(20)
        self.spin_nubes.setSuffix(" %")
        fila_nubes = QWidget()
        fila_nubes.setObjectName("filaTransparente")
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
        self.combo_periodo = QComboBox()
        for p in PERIODOS:                     # única fuente de los valores de período
            self.combo_periodo.addItem(_ETIQUETAS_PERIODO.get(p, p), p)
        self.spin_escala = QSpinBox()
        self.spin_escala.setRange(10, 1000)
        self.spin_escala.setValue(10)
        self.spin_escala.setSuffix(" m")
        f_r.addRow("Desde", self.fecha_inicio)
        f_r.addRow("Hasta", self.fecha_fin)
        f_r.addRow(self.chk_mascara)
        f_r.addRow(fila_nubes)
        f_r.addRow(self.lbl_conteo)
        f_r.addRow("Composición", self.combo_comp)
        f_r.addRow("Escala", self.spin_escala)
        self.lbl_estimacion = QLabel()
        self.lbl_estimacion.setWordWrap(True)
        self.lbl_estimacion.setProperty("rol", "ayuda")
        f_r.addRow(self.lbl_estimacion)
        f_r.addRow("Producto", self.combo_producto)
        f_r.addRow("Período", self.combo_periodo)
        f_r.addRow("Salida", self.combo_salida)
        self._form_resto = f_r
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
                      self.combo_producto, self.combo_periodo):
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(16)

        # --- Wiring ---
        self.combo_indice.currentIndexChanged.connect(self._on_indice)
        self.edit_buscar.textChanged.connect(self._on_filtro_indices)
        self.combo_dominio.currentIndexChanged.connect(self._on_filtro_indices)
        self.combo_sensor.currentIndexChanged.connect(self._on_sensor)
        self.lista_indices.itemChanged.connect(self._on_item_lista)
        self.spin_escala.valueChanged.connect(self._on_escala_editada)
        self.fecha_inicio.dateChanged.connect(self._aplicar_limites_fechas)
        self.fecha_fin.dateChanged.connect(self._aplicar_limites_fechas)
        self.combo_producto.currentIndexChanged.connect(self._on_producto)
        # Antes del bucle de abajo: la FC cacheada debe estar al día cuando `cambiado` llega a receta_actual.
        self.selector_aoi.cambiado.connect(self._on_aoi_cambiado)
        for sig in (
            self.panel_params.cambiado, self.selector_aoi.cambiado,
            self.fecha_inicio.dateChanged, self.fecha_fin.dateChanged,
            self.chk_mascara.toggled, self.chk_nubes.toggled, self.spin_nubes.valueChanged,
            self.combo_comp.currentIndexChanged,
            self.spin_escala.valueChanged, self.combo_salida.currentIndexChanged,
            self.combo_producto.currentIndexChanged, self.combo_periodo.currentIndexChanged,
        ):
            sig.connect(self.cambiado)
        self._on_aoi_cambiado()
        self._on_producto()

        self._on_indice()  # inicializa sensor + params del primer índice

    def _indice_actual(self):
        return self.combo_indice.currentData()

    def indices_seleccionados(self) -> list[str]:
        """[principal] + extras tildados, en orden. Vacío si el combo no tiene índice."""
        ind = self._indice_actual()
        return [] if ind is None else [ind.short_name, *self._extras]

    def _ids_sensores(self, short_name: str) -> frozenset[str]:
        if short_name not in self._cache_sensores:
            self._cache_sensores[short_name] = frozenset(catalogo.sensores_de_indice(short_name))
        return self._cache_sensores[short_name]

    def _hay_sensor_comun(self, indices: list[str]) -> bool:
        return bool(frozenset.intersection(*(self._ids_sensores(i) for i in indices)))

    def _poblar_lista(self) -> None:
        """Reconstruye los ítems de `lista_indices` desde `_filtrados` (sin señales)."""
        self.lista_indices.blockSignals(True)
        try:
            self.lista_indices.clear()
            for ind in self._filtrados:
                it = QListWidgetItem(f"{ind.short_name} — {ind.long_name}")
                it.setData(Qt.ItemDataRole.UserRole, ind.short_name)
                self.lista_indices.addItem(it)
        finally:
            self.lista_indices.blockSignals(False)
        self._estados_lista()

    def _estados_lista(self) -> None:
        """Actualiza tildes y habilitación en el lugar (seguro dentro de `itemChanged`)."""
        sel = self.indices_seleccionados()
        self.lista_indices.blockSignals(True)
        try:
            for i in range(self.lista_indices.count()):
                it = self.lista_indices.item(i)
                sn = it.data(Qt.ItemDataRole.UserRole)
                marcado = sn in sel
                it.setCheckState(Qt.CheckState.Checked if marcado else Qt.CheckState.Unchecked)
                flags = Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable
                if marcado or not sel or self._hay_sensor_comun([*sel, sn]):
                    it.setFlags(flags | Qt.ItemFlag.ItemIsEnabled)
                    it.setToolTip("Índice principal (se cambia en el combo)"
                                  if sel and sn == sel[0] else "")
                else:
                    it.setFlags(flags)
                    it.setToolTip("sin sensor en común con la selección")
        finally:
            self.lista_indices.blockSignals(False)
        self.lbl_seleccion.setText(", ".join(sel))

    def _on_item_lista(self, item: QListWidgetItem) -> None:
        sn = item.data(Qt.ItemDataRole.UserRole)
        sel = self.indices_seleccionados()
        if not sel:
            return
        if sn == sel[0]:                       # el principal no se destilda
            self._estados_lista()
            return
        if item.checkState() == Qt.CheckState.Checked:
            if sn not in self._extras and self._hay_sensor_comun([*sel, sn]):
                self._extras.append(sn)
        elif sn in self._extras:
            self._extras.remove(sn)
        self._reaplicar_seleccion()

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

    def _repoblar_sensores(self, conservar: bool) -> None:
        """`combo_sensor` = intersección de sensores de la selección (sin señales)."""
        actual = self._sensor_actual()
        self.combo_sensor.blockSignals(True)
        try:
            self.combo_sensor.clear()
            for sen in catalogo.sensores_para_indices(self.indices_seleccionados()):
                self.combo_sensor.addItem(sen.display_name, sen)
            if conservar and actual is not None:
                pos = self.combo_sensor.findText(actual.display_name)
                if pos >= 0:
                    self.combo_sensor.setCurrentIndex(pos)
        finally:
            self.combo_sensor.blockSignals(False)

    def _poblar_combo_indices(self, indices) -> bool:
        """Repuebla `combo_indice` con `indices` conservando la selección si sigue presente.
        Sin señales (ni `_on_indice` ni `cambiado`). Devuelve True si cambió el índice
        seleccionado (o quedó vacío), para que el caller decida si repoblar sensor/params."""
        antes = self._indice_actual()
        self.combo_indice.blockSignals(True)
        try:
            self.combo_indice.clear()
            for ind in indices:
                self.combo_indice.addItem(f"{ind.short_name} — {ind.long_name}", ind)
            if antes is not None:
                pos = self.combo_indice.findText(f"{antes.short_name} — {antes.long_name}")
                self.combo_indice.setCurrentIndex(max(pos, 0) if indices else -1)
        finally:
            self.combo_indice.blockSignals(False)
        self._filtrados = list(indices)
        self._poblar_lista()
        despues = self._indice_actual()
        return despues is None or antes is None or despues.short_name != antes.short_name

    def _on_filtro_indices(self) -> None:
        """Texto o dominio cambiaron: repuebla el combo; un solo `_on_indice` al final."""
        indices = catalogo.buscar(self.edit_buscar.text(), self.combo_dominio.currentData())
        cambio = self._poblar_combo_indices(indices)
        if self._indice_actual() is None:
            self.lbl_desc.setText("Sin coincidencias")
            self.panel_params.cargar(())
            self._mostrar_fila_params()
            self.combo_sensor.blockSignals(True)
            self.combo_sensor.clear()
            self.combo_sensor.blockSignals(False)
            self.cambiado.emit()          # receta_actual() ahora es None
        elif cambio:
            self._on_indice()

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
        self._poblar_combo_indices(catalogo.buscar())

    def _sensor_actual(self):
        return self.combo_sensor.currentData()

    def _on_indice(self) -> None:
        ind = self._indice_actual()
        if ind is None:
            return
        # Cambió el principal: el nuevo principal ya no es "extra" y los extras sin sensor
        # en común con él se destildan (en orden, voraz).
        antes = list(self._extras)
        kept: list[str] = []
        for e in antes:
            if e != ind.short_name and self._hay_sensor_comun([ind.short_name, *kept, e]):
                kept.append(e)
        self._extras = kept
        quitados = [e for e in antes if e not in kept and e != ind.short_name]
        # `Indice` (F1) no expone `.descripcion` — mostramos long_name + fórmula ASI.
        texto = f"{ind.long_name}\nFórmula: {ind.formula}"
        if quitados:
            texto += f"  ·  se destildaron por no compartir sensor: {', '.join(quitados)}"
        self.lbl_desc.setText(texto)
        self._estados_lista()
        self._cargar_params()
        self._repoblar_sensores(conservar=False)
        self._on_sensor()
        self.cambiado.emit()

    def _on_sensor(self) -> None:
        sen = self._sensor_actual()
        if sen is None:
            return
        soporta = catalogo.soporta_mascara(sen.collection_id)  # [HALLAZGO-2.4] — recibe el ID string
        self.chk_mascara.setEnabled(soporta)
        if not soporta:
            self.chk_mascara.setChecked(False)
            self.chk_mascara.setToolTip(
                f"El sensor {sen.display_name} no tiene máscara de nubes automática."
            )
        else:
            self.chk_mascara.setToolTip("")
        hay_prop_nubes = catalogo.propiedad_nubes(sen.collection_id) is not None
        self.chk_nubes.setEnabled(hay_prop_nubes)
        self.spin_nubes.setEnabled(hay_prop_nubes)
        if not hay_prop_nubes:
            self.chk_nubes.setChecked(False)
            self.chk_nubes.setToolTip(
                f"El sensor {sen.display_name} no informa % de nubes por escena.")
        else:
            self.chk_nubes.setToolTip("")
        nativa = catalogo.escala_nativa(sen.collection_id)
        if nativa is not None and not self._escala_manual:
            self.spin_escala.blockSignals(True)   # set programático: ni cambiado extra ni flag manual
            try:
                self.spin_escala.setValue(nativa)
            finally:
                self.spin_escala.blockSignals(False)
        self._aplicar_limites_fechas()
        self.cambiado.emit()

    def producto_actual(self) -> Producto:
        return Producto(self.combo_producto.currentData())

    def _on_producto(self) -> None:
        """Período visible solo con serie; con serie o tabla la salida no aplica (se deshabilita).
        No emite `cambiado`: lo hace la conexión directa del combo."""
        prod = self.producto_actual()
        self._form_resto.setRowVisible(self.combo_periodo, prod is Producto.SERIE_TEMPORAL)
        self.combo_salida.setEnabled(prod is Producto.IMAGEN)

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

    def _aplicar_limites_fechas(self) -> None:
        """Limita los calendarios al rango del sensor y fuerza Hasta >= Desde + 1 día con
        límites cruzados (Qt clampea; no se hace setDate). filterDate excluye la fecha
        final: Desde == Hasta daría 0 imágenes. Desde llega hasta el penúltimo día del
        sensor y Hasta arranca el segundo, así el par siempre tiene al menos un día.
        No emite `cambiado`."""
        if self._aplicando_limites:
            return
        sen = self._sensor_actual()
        if sen is None:
            return
        ini_s, fin_s = catalogo.rango_fechas(sen.collection_id)
        qmin = QDate.fromString(ini_s, "yyyy-MM-dd") if ini_s else QDate(1970, 1, 1)
        qmax = QDate.fromString(fin_s, "yyyy-MM-dd") if fin_s else QDate.currentDate()
        self._aplicando_limites = True
        self.fecha_inicio.blockSignals(True)
        self.fecha_fin.blockSignals(True)
        try:
            self.fecha_inicio.setDateRange(qmin, qmax.addDays(-1))
            self.fecha_fin.setDateRange(qmin.addDays(1), qmax)
            self.fecha_inicio.setMaximumDate(self.fecha_fin.date().addDays(-1))
            self.fecha_fin.setMinimumDate(self.fecha_inicio.date().addDays(1))
        finally:
            self.fecha_inicio.blockSignals(False)
            self.fecha_fin.blockSignals(False)
            self._aplicando_limites = False

    def actualizar_estimacion(self, receta: Receta | None) -> None:
        """Aviso vivo de tamaño bajo la escala (solo producto Imagen). La propiedad
        dinámica `nivel` (sin_area | ok | aviso | alerta) queda para que el estilo la pinte."""
        if receta is None or receta.producto is not Producto.IMAGEN:
            self._mostrar_aviso("", "")         # la estimación de descarga solo aplica a imagen
            return
        try:
            bbox = bbox_de(receta.geometria) if tiene_area(receta.geometria) else None
            aviso = aviso_de_tamano(bbox, receta.escala, n_bandas=len(receta.indices),
                                    descarga_directa=receta.salida == Salida.DESCARGA)
        except Exception:  # noqa: BLE001 — geometría vacía/inválida: etiqueta vacía, nunca levanta
            self._mostrar_aviso("", "")
            return
        self._mostrar_aviso(aviso.texto, aviso.nivel)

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
        if ind is None or sen is None or descriptor is None:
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
        try:
            return self._armar_receta(sen, geometria, tabla)
        except RangoFechasInvalido as e:     # defensa: el constraint de los calendarios lo evita
            self._error_receta = str(e)
            return None

    def _armar_receta(self, sen, geometria: dict, tabla: bool) -> Receta:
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
        )

    def cargar_receta(self, cargada) -> list[str]:
        """Inverso de `receta_actual`: vuelca una `RecetaCargada` en los widgets y emite
        `cambiado` UNA vez al final. Devuelve avisos (AOI degradado, valores no aplicables).
        Levanta ValueError (form intacto) si algún índice no existe, o si el sensor no existe
        o no es común a todos los índices. Imagen, serie (con su período) y tabla por polígono se restauran; la
        tabla necesita un AOI-archivo con polígonos: si el cargado no los tiene (bbox, dibujo o
        archivo ausente) avisa y queda como imagen."""
        r = cargada.receta
        cat = catalogo.cargar_catalogo()
        desconocidos = [i for i in r.indices if i not in cat]
        if desconocidos:
            raise ValueError(f"Índice(s) que no existen en el catálogo: {', '.join(desconocidos)}.")
        primero = r.indices[0]
        ids = [s.collection_id for s in catalogo.sensores_para_indices(list(r.indices))]
        if r.sensor not in ids:
            raise ValueError(
                f"El sensor '{r.sensor}' no existe o no es compatible con {', '.join(r.indices)}.")
        self._limpiar_filtro_indices()   # un filtro activo no debe ocultar el índice a cargar
        idx_ind = next((i for i in range(self.combo_indice.count())
                        if self.combo_indice.itemData(i).short_name == primero), -1)
        if idx_ind < 0:
            raise ValueError(f"El índice '{primero}' no existe en el catálogo.")
        avisos: list[str] = []
        idx_prod = self.combo_producto.findData(r.producto)
        self.blockSignals(True)      # _on_indice/_on_sensor/params emiten adentro
        self._cargando = True        # el AOI se evalúa una vez, al final (set_descriptor limpia antes)
        try:
            self.combo_indice.blockSignals(True)
            self.combo_indice.setCurrentIndex(idx_ind)
            self.combo_indice.blockSignals(False)
            self._extras = list(r.indices[1:])        # ya validados: todos comparten sensor con r.sensor
            self._on_indice()                         # repuebla lista, sensores y params
            self.combo_sensor.blockSignals(True)
            self.combo_sensor.setCurrentIndex(
                next(i for i in range(self.combo_sensor.count())
                     if self.combo_sensor.itemData(i).collection_id == r.sensor))
            self.combo_sensor.blockSignals(False)
            self._on_sensor()                         # máscara, escala nativa y límites de F1

            ini_s, fin_s = catalogo.rango_fechas(r.sensor)
            qmin = QDate.fromString(ini_s, "yyyy-MM-dd") if ini_s else QDate(1970, 1, 1)
            qmax = QDate.fromString(fin_s, "yyyy-MM-dd") if fin_s else QDate.currentDate()
            for de in (self.fecha_inicio, self.fecha_fin):
                de.setDateRange(qmin, qmax)
            self.fecha_fin.setDate(QDate.fromString(r.fecha_fin, "yyyy-MM-dd"))
            self.fecha_inicio.setDate(QDate.fromString(r.fecha_inicio, "yyyy-MM-dd"))
            if (self.fecha_inicio.date().toString("yyyy-MM-dd") != r.fecha_inicio
                    or self.fecha_fin.date().toString("yyyy-MM-dd") != r.fecha_fin):
                avisos.append("Fechas fuera de la disponibilidad del sensor: se ajustaron.")
            self._aplicar_limites_fechas()

            if self.chk_mascara.isEnabled():
                self.chk_mascara.setChecked(r.mascara_nubes)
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
            self.combo_producto.setCurrentIndex(idx_prod)   # _on_producto: período y salida
            if r.periodo is not None:
                self.combo_periodo.setCurrentIndex(self.combo_periodo.findData(r.periodo))
            self.spin_escala.setValue(r.escala)
            if self.spin_escala.value() != r.escala:
                avisos.append(f"Escala {r.escala} m fuera de rango: se ajustó a {self.spin_escala.value()} m.")
            self._escala_manual = True    # lo cargado no lo pisa el default por sensor
            self.panel_params.set_valores(r.parametros)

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
        finally:
            self._cargando = False
            self.combo_indice.blockSignals(False)
            self.combo_sensor.blockSignals(False)
            self.blockSignals(False)
        self.cambiado.emit()
        return avisos

    def ultimo_error(self) -> str | None:
        """Motivo legible por el que la última `receta_actual` devolvió None (zona, fechas
        o tabla sin polígonos), o None si solo faltaba completar algo."""
        if self._error_aoi:
            return f"Zona inválida: {self._error_aoi}"
        return self._error_receta
