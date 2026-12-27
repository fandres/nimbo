"""Imágenes y opciones de página compartidas por los PDF comerciales."""
from PySide6.QtCore import QBuffer, QIODevice, Qt, Signal
from PySide6.QtGui import QImage, QImageReader, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QTabWidget, QVBoxLayout, QWidget)

from ..backup_archive import database_path
from ..storage import StorageError
from .numeric_spinbox import NumericSpinBox
from .sales_widgets import note


def business_logo(connection, preferences):
    path = preferences.business_logo_path or database_path(connection).parent / 'logo.png'
    return QImage(str(path)) if path.is_file() else QImage()


def read_image(path, limit):
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid() or bytes(reader.format()).lower() not in (b'png', b'jpeg', b'webp'):
        raise ValueError('Selecciona una imagen PNG, JPG o WebP válida.')
    if max(size.width(), size.height()) > limit:
        reader.setScaledSize(size.scaled(limit, limit, Qt.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise ValueError('No se pudo abrir la imagen. Prueba con otra de menor tamaño.')
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    fmt, quality = ('PNG', -1) if image.hasAlphaChannel() else ('JPEG', 92)
    if not image.save(buffer, fmt, quality):
        raise ValueError('No se pudo preparar la imagen.')
    return bytes(buffer.data())


class ImageField(QWidget):
    changed = Signal(bool)

    def __init__(self, label, data, limit, fallback=None, *, compact=False, preview_width=82):
        super().__init__()
        self.label, self.limit, self.fallback = label, limit, fallback
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setFixedSize(preview_width, 56)
        self.choose = QPushButton()
        self.choose.clicked.connect(self.pick)
        self.remove = QPushButton('Usar el del negocio' if fallback is not None else 'Quitar')
        self.remove.setAccessibleName('Quitar ' + label)
        self.remove.clicked.connect(lambda: self.set_image(None))
        row.addWidget(self.preview)
        buttons = QVBoxLayout() if compact else QHBoxLayout()
        buttons.addWidget(self.choose)
        buttons.addWidget(self.remove)
        row.addLayout(buttons)
        if not compact:
            row.addStretch()
        self.set_image(data)

    def pick(self):
        path, _ = QFileDialog.getOpenFileName(self, self.label, '', 'Imágenes (*.png *.jpg *.jpeg *.webp *.PNG *.JPG *.JPEG *.WEBP)')
        if path:
            try:
                self.set_image(read_image(path, self.limit))
            except ValueError as exc:
                QMessageBox.warning(self, 'Imagen', str(exc))

    def set_image(self, data):
        self.data = data
        image = QImage.fromData(data) if data else self.fallback
        self.preview.clear()
        if image is not None and not image.isNull():
            self.preview.setPixmap(QPixmap.fromImage(image).scaled(
                self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.preview.setText('Sin imagen')
        self.choose.setText(('Cambiar ' if data else 'Cargar ') + self.label)
        self.remove.setVisible(bool(data))
        self.changed.emit(bool(data))


class DocumentDesignDialog(QDialog):
    def __init__(self, design, name, description, first_tab, parent=None):
        super().__init__(parent)
        self.resize(650, 540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(note(name, 'cardTitle'))
        layout.addWidget(note(description))
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.details, images, paper = QWidget(), QWidget(), QWidget()
        self.tabs.addTab(self.details, first_tab)
        self.tabs.addTab(images, 'Logo y fondo')
        self.tabs.addTab(paper, 'Página y marcos')
        box = QVBoxLayout(images)
        self.logo_box = QVBoxLayout()
        box.addLayout(self.logo_box)
        box.addSpacing(10)
        box.addWidget(note('Fondo de cada página', 'fieldHeading'))
        self.mode = QComboBox()
        for label, value in [('Sin fondo', 'none'), ('Marco de página completa', 'frame'),
                             ('Marca de agua centrada · tenue', 'watermark')]:
            self.mode.addItem(label, value)
        self.mode.setCurrentIndex(self.mode.findData(design.mode))
        box.addWidget(self.mode)
        self.background = ImageField('fondo', design.background, 2400)
        self.background.changed.connect(self.background_changed)
        box.addWidget(self.background)
        box.addWidget(note('PNG, JPG o WebP. Para el marco completo, usa una imagen vertical del tamaño '
                           'de la hoja con el centro libre. Ajusta los márgenes en Página y marcos.'))
        box.addStretch()

        page = QVBoxLayout(paper)
        page.addWidget(note('Tamaño de papel', 'fieldHeading'))
        self.paper_size = QComboBox()
        self.paper_size.setAccessibleName('Tamaño de papel')
        self.paper_size.addItem('Carta · 8,5 × 11 pulgadas', 'Letter')
        self.paper_size.addItem('Legal · 8,5 × 14 pulgadas', 'Legal')
        self.paper_size.addItem('A4 · 210 × 297 mm', 'A4')
        self.paper_size.setCurrentIndex(self.paper_size.findData(design.paper_size))
        page.addWidget(self.paper_size)
        page.addWidget(note('Puedes cargar una o ambas imágenes horizontales en PNG, JPG o WebP. '
                            'Se repiten en cada página y conservan sus proporciones.'))
        self.header = ImageField('marco superior', design.header_image, 2400, preview_width=190)
        self.footer = ImageField('marco inferior', design.footer_image, 2400, preview_width=190)
        self.top, self.bottom = NumericSpinBox(), NumericSpinBox()
        for field, spin, limit, value in [(self.header, self.top, 85, design.top_mm),
                                          (self.footer, self.bottom, 55, design.bottom_mm)]:
            row = QHBoxLayout()
            row.addWidget(note(field.label.capitalize(), 'fieldHeading'))
            row.addStretch()
            row.addWidget(note('Margen'))
            spin.setAccessibleName('Margen del ' + field.label)
            spin.setRange(12, limit)
            spin.setSuffix(' mm')
            spin.setValue(value)
            row.addWidget(spin)
            page.addLayout(row)
            page.addWidget(field)
            field.changed.connect(self.update_mode)
        page.addWidget(note('Aumenta el margen para dejar más espacio al marco y separar el texto.'))
        page.addStretch()
        self.mode.currentIndexChanged.connect(self.update_mode)
        self.update_mode()
        self.error = note('', 'error')
        self.error.hide()
        self.mode.currentIndexChanged.connect(self.error.hide)
        self.background.changed.connect(self.error.hide)
        layout.addWidget(self.error)
        actions = QHBoxLayout()
        cancel = QPushButton('Cancelar')
        cancel.clicked.connect(self.reject)
        self.save = QPushButton('Guardar cambios')
        self.save.setObjectName('primary')
        self.save.clicked.connect(self.persist)
        actions.addStretch()
        actions.addWidget(cancel)
        actions.addWidget(self.save)
        layout.addLayout(actions)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)

    def background_changed(self, loaded):
        if not loaded:
            self.mode.setCurrentIndex(0)
        elif self.mode.currentData() == 'none':
            self.mode.setCurrentIndex(self.mode.findData('frame'))

    def update_mode(self):
        full_page = self.mode.currentData() == 'frame'
        self.top.setEnabled(full_page or bool(self.header.data))
        self.bottom.setEnabled(full_page or bool(self.footer.data))

    def page_values(self):
        return dict(mode=self.mode.currentData(), background=self.background.data,
                    paper_size=self.paper_size.currentData(),
                    header_image=self.header.data, footer_image=self.footer.data,
                    top_mm=self.top.value(), bottom_mm=self.bottom.value())

    def save_design(self):
        raise NotImplementedError

    def persist(self):
        try:
            self.save_design()
        except (StorageError, OSError) as exc:
            if self.mode.currentData() != 'none' and not self.background.data:
                self.tabs.setCurrentIndex(1)
                self.background.choose.setFocus()
            self.error.setText(str(exc))
            self.error.show()
            return
        self.accept()
