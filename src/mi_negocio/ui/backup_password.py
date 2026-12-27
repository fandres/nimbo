"""Password entry shared by creation, startup, verification and recovery."""
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton, QCheckBox

from ..backup_crypto import BackupError, validate_password
from .form_validation import check
from .sales_widgets import note


class BackupPasswordDialog(QDialog):
    def __init__(self, parent, title, explanation, *, creating=True):
        super().__init__(parent)
        self.setWindowTitle(title + ' — Nimbo')
        self.setMinimumWidth(430)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)
        layout.addWidget(note(title, 'cardTitle'))
        layout.addWidget(note(explanation))
        self.password = QLineEdit()
        self.confirm = QLineEdit() if creating else None
        for field, label in ((self.password, 'Contraseña'), (self.confirm, 'Repite la contraseña')):
            if field is not None:
                field.setPlaceholderText(label)
                field.setAccessibleName(label)
                field.setEchoMode(QLineEdit.Password)
                layout.addWidget(field)
        visible = QCheckBox('Mostrar contraseña')
        visible.toggled.connect(self.toggle_visibility)
        layout.addWidget(visible)
        if creating:
            layout.addWidget(note('Usa 12 caracteres o más. Guarda la contraseña en un lugar seguro. '
                                  'Si la pierdes, Nimbo no podrá recuperar este respaldo.'))
        self.error = note('', 'error')
        self.error.hide()
        layout.addWidget(self.error)
        actions = QHBoxLayout()
        cancel = QPushButton('Cancelar')
        cancel.clicked.connect(self.reject)
        submit = QPushButton('Continuar' if creating else 'Verificar respaldo')
        submit.setObjectName('primary')
        submit.setDefault(True)
        submit.clicked.connect(self.accept)
        actions.addWidget(cancel)
        actions.addWidget(submit)
        layout.addLayout(actions)
        self.password.setFocus()

    def toggle_visibility(self, visible):
        for field in (self.password, self.confirm):
            if field is not None:
                field.setEchoMode(QLineEdit.Normal if visible else QLineEdit.Password)

    def accept(self):
        field = self.password
        try:
            if self.confirm is not None:
                validate_password(field.text())
                if field.text() != self.confirm.text():
                    field = self.confirm
                    raise BackupError('Las contraseñas no coinciden.')
            elif not field.text():
                raise BackupError('Escribe la contraseña del respaldo.')
        except BackupError as error:
            check(self, [(field, str(error))], self.error, clear_message_on_edit=True)
            return
        super().accept()


def ask_password(parent, title, explanation, *, creating=True):
    dialog = BackupPasswordDialog(parent, title, explanation, creating=creating)
    try:
        if dialog.exec() == QDialog.Accepted:
            return dialog.password.text()
    finally:
        dialog.password.clear()
        if dialog.confirm is not None:
            dialog.confirm.clear()
        dialog.deleteLater()
    return None
