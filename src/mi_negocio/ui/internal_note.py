"""Nota de trabajo de una venta o compra, independiente de los documentos del cliente."""
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout

from ..storage import StorageError
from .sales_widgets import note


def note_tip(text):
    return '<b>Nota interna</b><br>' + escape(text).replace('\n', '<br>')


def show_note_status(button, text, editable=True):
    if text:
        button.setText('Editar nota interna' if editable else 'Ver nota interna')
        button.setToolTip(note_tip(text))
    else:
        button.setText('+ Nota interna')
        button.setToolTip('Solo para el negocio. Se omite en los comprobantes y en Excel.')
    button.setVisible(bool(text) or editable)


class InternalNoteDialog(QDialog):
    def __init__(self, parent, title, text, placeholder, *, readonly=False, apply_label='Guardar nota'):
        super().__init__(parent)
        self.text = text
        self.setWindowTitle(title + ' — Nimbo')
        self.resize(510, 300)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(note(title, 'cardTitle'))
        layout.addWidget(note('Solo para el negocio. Se omite en los comprobantes y en Excel.'))
        self.editor = QPlainTextEdit()
        self.editor.setAccessibleName('Nota interna')
        self.editor.setTabChangesFocus(True)
        self.editor.setPlainText(self.text)
        self.editor.setPlaceholderText(placeholder)
        self.editor.setStyleSheet('QPlainTextEdit { background:white; border:1px solid #d7dfe9; '
                                  'border-radius:7px; padding:8px; } QPlainTextEdit:focus { border-color:#345bea; }')
        layout.addWidget(self.editor, 1)
        self.error = note('', 'error')
        self.error.hide()
        layout.addWidget(self.error)
        footer = QHBoxLayout()
        layout.addLayout(footer)
        self.editor.setReadOnly(readonly)
        if readonly:
            footer.addWidget(note('Solo lectura'))
        footer.addStretch()
        cancel = QPushButton('Cerrar' if readonly else 'Cancelar')
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.save = QPushButton(apply_label)
        self.save.setObjectName('primary')
        self.save.setVisible(not readonly)
        self.save.clicked.connect(self.persist)
        footer.addWidget(self.save)
        self.editor.setFocus(Qt.OtherFocusReason)

    def persist(self):
        if self.editor.isReadOnly():
            return
        self.text = self.editor.toPlainText().strip()
        try:
            self.save_note()
        except StorageError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.accept()

    def save_note(self):
        raise NotImplementedError


class PurchaseNoteDialog(InternalNoteDialog):
    def __init__(self, parent, *, purchases=None, purchase=None, draft=''):
        title = f"Nota interna · Compra #{purchase['id']}" if purchase else 'Nota interna · Nueva compra'
        super().__init__(parent, title, purchase['internal_note'] if purchase else draft,
                         'Ej. Confirmar con el proveedor cuándo sale el segundo paquete.',
                         readonly=bool(purchase and purchase['cancelled_at']),
                         apply_label='Guardar nota' if purchase else 'Aplicar a la compra')
        self.purchases, self.purchase = purchases, purchase

    def save_note(self):
        if self.purchase:
            self.purchase = self.purchases.update_note(
                self.purchase['id'], self.text, expected_revision=self.purchase['revision'])
