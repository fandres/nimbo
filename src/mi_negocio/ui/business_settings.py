"""Identidad visual del emprendimiento, separada del icono de Nimbo."""
from pathlib import Path
from PySide6.QtCore import Qt, Signal, QSaveFile, QIODevice
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton,
                               QLabel, QFileDialog, QDialog, QFormLayout, QCheckBox, QPlainTextEdit)
from ..document_design import PageDesign, receipt_design, save_receipt_design
from ..storage import StorageError, operation
from .document_design import DocumentDesignDialog
from .sales_widgets import note
from .settings_navigation import panel


class ReceiptDesignDialog(DocumentDesignDialog):
    def __init__(self, preferences, connection, pixmap, parent=None):
        super().__init__(receipt_design(connection), 'Comprobantes y estados de cuenta',
                         'El contacto, el logo y el diseño de página se comparten. Cada mensaje se guarda por separado.',
                         'Contacto y mensajes', parent)
        self.setWindowTitle('Personalizar comprobantes y estados de cuenta')
        self.preferences = preferences
        self.connection = connection
        show_logo = QCheckBox('Mostrar el logo de mi negocio')
        show_logo.setChecked(preferences.show_receipt_logo())
        logos = QFormLayout()
        self.logo_box.addLayout(logos)
        if not pixmap.isNull():
            preview = QLabel()
            preview.setPixmap(pixmap.scaled(92, 58, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            preview.setAlignment(Qt.AlignCenter)
            preview.setEnabled(show_logo.isChecked())
            show_logo.toggled.connect(preview.setEnabled)
            logos.addRow(preview, show_logo)
        else:
            logos.addRow(show_logo)
            logos.addRow(note('Para incluir tu logo, cárgalo en Mi negocio → Cargar / cambiar logo.'))
        form = QFormLayout(self.details)
        form.setVerticalSpacing(12)
        contact, message = preferences.receipt_text()
        contact_edit = QLineEdit(contact)
        contact_edit.setPlaceholderText('Teléfono, correo o dirección del negocio')
        contact_edit.setMaxLength(160)
        form.addRow('Contacto', contact_edit)
        self.message = QPlainTextEdit()
        self.statement_message = QPlainTextEdit()
        for field, label, value, hint in [
            (self.message, 'Comprobantes de venta y pago', message,
             'Escribe un agradecimiento, tus horarios o las condiciones de la venta.'),
            (self.statement_message, 'Estado de cuenta', preferences.statement_message(),
             'Ej. Medios de pago o dónde enviar el comprobante de una transferencia.'),
        ]:
            field.setAccessibleName('Mensaje final · ' + label)
            field.setPlainText(value)
            field.setTabChangesFocus(True)
            field.setMinimumHeight(4 * field.fontMetrics().lineSpacing() + 24)
            field.setPlaceholderText(hint)
            field.setStyleSheet(
                'QPlainTextEdit { background: white; border: 1px solid #d7dfe9; border-radius: 7px; padding: 7px; }'
                'QPlainTextEdit:focus { border: 2px solid #315dde; }')
            form.addRow(label, field)
        form.addRow(note('Pulsa Enter para cambiar de línea. Deja un mensaje vacío para omitirlo.'))
        self.contact = contact_edit
        self.show_logo = show_logo

    def save_design(self):
        with operation(self.connection):
            save_receipt_design(self.connection, PageDesign(**self.page_values()))
            self.preferences.set_receipt_text(self.contact.text(), self.message.toPlainText(),
                                              show_logo=self.show_logo.isChecked(),
                                              statement_message=self.statement_message.toPlainText())


class BusinessSettings(QWidget):
    changed = Signal()

    def __init__(self, preferences, logo_path, connection):
        super().__init__()
        self.preferences = preferences
        self.connection = connection
        self.logo_path = Path(logo_path)
        self.setProperty('separatePanels', True)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        identity, box = panel()
        layout.addWidget(identity)
        box.addWidget(note('Nombre del emprendimiento', 'cardTitle'))
        self.name = QLineEdit(preferences.business_name())
        self.name.setMaxLength(120)
        self.name.setPlaceholderText('Ej. Papel y Punto')
        save = QPushButton('Guardar nombre');save.setObjectName('primary')
        save.clicked.connect(self.save_name)
        name_row = QHBoxLayout()
        name_row.addWidget(self.name, 1)
        name_row.addWidget(save)
        box.addLayout(name_row)
        brand, box = panel()
        layout.addWidget(brand)
        box.addWidget(note('Logo del emprendimiento', 'cardTitle'))
        self.preview = QLabel();self.preview.setFixedSize(180,120)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet('background:#f5f7fb; border:1px solid #e1e7f0; border-radius:9px; color:#64748b')
        preview_row = QHBoxLayout()
        preview_row.addWidget(self.preview)
        actions = QVBoxLayout()
        preview_row.addLayout(actions, 1)
        box.addLayout(preview_row)
        row = QHBoxLayout()
        self.upload = upload = QPushButton('Cargar / cambiar logo');upload.clicked.connect(self.choose_logo)
        remove = QPushButton('Quitar logo');remove.clicked.connect(self.remove_logo)
        row.addWidget(upload);row.addWidget(remove);row.addStretch();actions.addLayout(row)
        actions.addWidget(note('PNG, JPG o WebP. El logo se aplica al seleccionarlo. Se conserva el archivo original.'))
        contact, box = panel()
        layout.addWidget(contact)
        box.addWidget(note('Datos para cotizaciones', 'cardTitle'))
        self.contact = QPushButton('Editar datos de la empresa →')
        box.addWidget(self.contact)
        self.status = note('');layout.addWidget(self.status)
        self.open_demo = QPushButton('Explorar la papelería de ejemplo')
        self.open_demo.setToolTip('Prueba Nimbo con datos ficticios en una sesión independiente.')
        self.receipts = QPushButton('Personalizar comprobantes')
        self.receipts.setToolTip('Diseño de los comprobantes de venta y pago y del estado de cuenta.')
        self.receipts.clicked.connect(self.edit_receipts)
        self.quotes = QPushButton('Personalizar cotizaciones')
        self.contact.clicked.connect(self.quotes.click)
        self.document_status = note('')
        layout.addStretch()
        self.refresh_preview()

    def edit_receipts(self):
        try:
            dialog = ReceiptDesignDialog(self.preferences, self.connection, self.preview.pixmap(), self)
        except StorageError as exc:
            self.document_status.setText(str(exc))
            return
        if dialog.exec() == QDialog.Accepted:
            self.document_status.setText('Datos de los comprobantes guardados.')
        dialog.deleteLater()

    def refresh_preview(self):
        pixmap = QPixmap(str(self.logo_path)) if self.logo_path.is_file() else QPixmap()
        self.preview.clear()
        if pixmap.isNull():self.preview.setText('Sin logo propio')
        else:self.preview.setPixmap(pixmap.scaled(170,110,Qt.KeepAspectRatio,Qt.SmoothTransformation))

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
            save_logo(self.logo_path, read_logo(path))
            self.refresh_preview();self.changed.emit();self.status.setText('Logo guardado.')
        except (ValueError,OSError) as exc:self.status.setText(str(exc))

    def remove_logo(self):
        try:
            self.logo_path.unlink(missing_ok=True)
            self.refresh_preview();self.changed.emit();self.status.setText('Logo quitado. Se muestra el icono de Nimbo.')
        except OSError as exc:self.status.setText(str(exc))


def read_logo(path):
    image = QImage(str(path))
    if image.isNull():
        raise ValueError('No se pudo leer la imagen. Selecciona un PNG, JPG o WebP válido.')
    return image.scaled(1024, 1024, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def save_logo(path, image):
    path.parent.mkdir(parents=True, exist_ok=True)
    target = QSaveFile(str(path))
    if not target.open(QIODevice.WriteOnly):
        raise OSError('No se pudo guardar el logo.')
    if not image.save(target, 'PNG'):
        target.cancelWriting()
        raise OSError('No se pudo convertir la imagen.')
    if not target.commit():
        raise OSError('No se pudo guardar el logo.')
