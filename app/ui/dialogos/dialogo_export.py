"""DialogoExportDrive — punto de entrada del camino Drive (DEC-2 de F0).
Se abre (no modal) con la ee.Image ya construida: recoge destino/carpeta y delega
el lanzamiento en `GestorExports` (F5). El seguimiento vive en el panel de exports,
así que el diálogo se puede cerrar al instante: cerrarlo NO afecta al export.
"""
from __future__ import annotations

import uuid

from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from app.gee.exportador import ConfigExport, DestinoExport, configs_por_banda
from app.ui import tema


class DialogoExportDrive(QDialog):
    def __init__(self, image, region, gestor, sugerencia_nombre: str = "export_gee",
                 scale: float = 30.0, parent: QWidget | None = None,
                 archivos: str = "stack", bandas=()):
        super().__init__(parent)
        self.setWindowTitle("Exportar a Google Drive / Cloud Storage")
        self._image = image
        self._region = region
        self._scale = scale
        self._gestor = gestor
        self._clave: str | None = None   # clave del lanzamiento propio en el gestor
        # "separados" con varias bandas: un export por banda (image.select(b)); si no, un solo export.
        self._bandas = list(bandas) if archivos == "separados" and len(list(bandas)) > 1 else []
        self._claves: set[str] = set()   # claves de todos los lanzamientos propios
        self._lanzados = 0

        # --- Form ---
        self._combo_destino = QComboBox()
        self._combo_destino.addItem("Google Drive", DestinoExport.DRIVE)
        self._combo_destino.addItem("Cloud Storage (requiere bucket y facturación)",
                                    DestinoExport.CLOUD_STORAGE)
        self._input_nombre = QLineEdit(sugerencia_nombre)
        self._input_carpeta = QLineEdit("GEE_exports")  # folder plano en raíz Drive
        self._input_carpeta.setToolTip(
            "Carpeta en la raíz de TU Drive (la misma cuenta con la que te "
            "autenticaste en GEE). Si no existe, GEE la crea. Sin subcarpetas.\n"
            "Para Cloud Storage: nombre del bucket (requiere facturación habilitada).")

        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        form.addRow("Destino", self._combo_destino)
        form.addRow("Nombre del archivo", self._input_nombre)
        form.addRow("Carpeta o bucket", self._input_carpeta)

        self._label_estado = QLabel("Listo para exportar.")
        self._label_estado.setWordWrap(True)
        self._label_estado.setProperty("estado", "ok")

        # --- Botones (sin "Cancelar": cancelar server-side es solo del panel) ---
        self._btn_exportar = QPushButton("Exportar")
        self._btn_exportar.setProperty("variant", "primario")
        self._btn_exportar.setProperty("tamano", "normal")
        self._btn_cerrar = QPushButton("Cerrar")
        self._btn_exportar.clicked.connect(self._on_exportar)
        self._btn_cerrar.clicked.connect(self.close)
        fila_btns = QHBoxLayout()
        fila_btns.addWidget(self._btn_exportar)
        fila_btns.addStretch()
        fila_btns.addWidget(self._btn_cerrar)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(12)
        layout.addLayout(form)
        layout.addWidget(self._label_estado)
        layout.addLayout(fila_btns)

        gestor.lanzado.connect(self._on_lanzado)
        gestor.fallo_lanzamiento.connect(self._on_fallo)

    def _on_exportar(self) -> None:
        destino: DestinoExport = self._combo_destino.currentData()
        nombre = self._input_nombre.text().strip() or "export_gee"
        carpeta = self._input_carpeta.text().strip() or None  # "" -> None: raíz de Drive / sin bucket
        cfg = ConfigExport(
            descripcion=nombre,
            prefijo_archivo=nombre,
            destino=destino,
            region=self._region,
            scale=self._scale,
            carpeta_drive=carpeta if destino is DestinoExport.DRIVE else None,
            bucket=carpeta if destino is DestinoExport.CLOUD_STORAGE else None,
        )
        self._btn_exportar.setEnabled(False)
        self._label_estado.setText("Lanzando export… (podés cerrar este diálogo)")
        tema.marcar(self._label_estado, "estado", "trabajando")
        if self._bandas:                 # un task por banda: todas las claves se fijan antes de lanzar
            lanzamientos = [(self._image.select(b), c, uuid.uuid4().hex)
                            for b, c in configs_por_banda(cfg, self._bandas)]
        else:
            lanzamientos = [(self._image, cfg, uuid.uuid4().hex)]
        self._claves = {k for _, _, k in lanzamientos}
        self._clave = lanzamientos[0][2]
        self._lanzados = 0
        for imagen, c, clave in lanzamientos:
            self._gestor.lanzar(imagen, c, clave=clave)

    def _on_lanzado(self, clave: str, task_id: str) -> None:
        if clave not in self._claves:
            return
        self._lanzados += 1
        if len(self._claves) > 1:
            self._label_estado.setText(
                f"{self._lanzados} de {len(self._claves)} exports lanzados en Earth Engine (uno por banda). "
                "Seguilos en el panel Exports; ya podés cerrar este diálogo.")
        else:
            self._label_estado.setText(
                f"Export lanzado en Earth Engine (tarea {task_id}). Seguilo en el panel Exports; "
                "ya podés cerrar este diálogo.")
        tema.marcar(self._label_estado, "estado", "ok")

    def _on_fallo(self, clave: str, mensaje: str) -> None:
        if clave not in self._claves:
            return
        self._label_estado.setText(f"No se pudo lanzar el export: {mensaje}")
        tema.marcar(self._label_estado, "estado", "error")
        self._btn_exportar.setEnabled(True)
