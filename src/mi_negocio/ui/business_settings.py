"""Identidad visual del emprendimiento, separada del icono de Nimbo."""
from pathlib import Path
from PySide6.QtCore import Qt, Signal, QSaveFile, QIODevice
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton, QLabel, QFileDialog
from .sales_widgets import note


class BusinessSettings(QWidget):
    changed = Signal()

    def __init__(self, preferences, logo_path):
        super().__init__()
        self.preferences = preferences
        self.logo_path = Path(logo_path)
        box = QVBoxLayout(self)
        box.addWidget(note('Nombre del emprendimiento', 'cardTitle'))
        self.name = QLineEdit(preferences.business_name())
        self.name.setMaxLength(120)
        self.name.setPlaceholderText('Ej. Papel y Punto')
        box.addWidget(self.name)
        save = QPushButton('Guardar nombre');save.setObjectName('primary')
        save.clicked.connect(self.save_name);box.addWidget(save)
        box.addWidget(note('Logo del emprendimiento', 'cardTitle'))
        self.preview = QLabel();self.preview.setFixedSize(180,120)
        self.preview.setAlignment(Qt.AlignCenter);box.addWidget(self.preview)
        row = QHBoxLayout()
        upload = QPushButton('Cargar / cambiar logo');upload.clicked.connect(self.choose_logo)
        remove = QPushButton('Quitar logo');remove.clicked.connect(self.remove_logo)
        row.addWidget(upload);row.addWidget(remove);row.addStretch();box.addLayout(row)
        box.addWidget(note('PNG, JPG o WebP. Se guarda una copia; el archivo original se conserva. El logo se aplica al seleccionarlo.'))
        self.status = note('');box.addWidget(self.status);box.addStretch()
        self.refresh_preview()

    def refresh_preview(self):
        pixmap = QPixmap(str(self.logo_path)) if self.logo_path.is_file() else QPixmap()
        self.preview.clear()
        if pixmap.isNull():self.preview.setText('Sin logo propio')
        else:self.preview.setPixmap(pixmap.scaled(180,120,Qt.KeepAspectRatio,Qt.SmoothTransformation))

    def save_name(self):
        try:
            self.preferences.set_business_name(self.name.text())
            self.name.setText(self.preferences.business_name())
            self.changed.emit();self.status.setText('Nombre guardado.')
        except (ValueError,OSError) as exc:self.status.setText(str(exc))

    def choose_logo(self):
        path,_ = QFileDialog.getOpenFileName(self,'Logo del emprendimiento','','Imágenes (*.png *.jpg *.jpeg *.webp)')
        if path:self.load_logo(path)

    def load_logo(self, path):
        try:
            image = QImage(str(path))
            if image.isNull():raise ValueError('No se pudo leer la imagen. Selecciona un PNG, JPG o WebP válido.')
            image = image.scaled(1024,1024,Qt.KeepAspectRatio,Qt.SmoothTransformation)
            self.logo_path.parent.mkdir(parents=True,exist_ok=True)
            target = QSaveFile(str(self.logo_path))
            if not target.open(QIODevice.WriteOnly):raise OSError('No se pudo guardar el logo.')
            if not image.save(target,'PNG'):
                target.cancelWriting();raise OSError('No se pudo convertir la imagen.')
            if not target.commit():raise OSError('No se pudo guardar el logo.')
            self.refresh_preview();self.changed.emit();self.status.setText('Logo guardado.')
        except (ValueError,OSError) as exc:self.status.setText(str(exc))

    def remove_logo(self):
        try:
            self.logo_path.unlink(missing_ok=True)
            self.refresh_preview();self.changed.emit();self.status.setText('Logo quitado. Se muestra el icono de Nimbo.')
        except OSError as exc:self.status.setText(str(exc))
