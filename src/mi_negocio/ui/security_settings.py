"""Contraseña del equipo, recuperación y aspecto de la pantalla bloqueada."""
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QSignalBlocker
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget)

from ..local_access import MIN_ACCESS_LENGTH, AccessError, LocalAccess, private_write, recovery_code, validate_password
from .document_design import ImageField
from .numeric_spinbox import NumericSpinBox
from .sales_widgets import ToggleSwitch, note
from .style import STYLE


def secret_field(label):
    field = QLineEdit()
    field.setEchoMode(QLineEdit.Password)
    field.setAccessibleName(label)
    field.setPlaceholderText(label)
    return field


class AccessDialog(QDialog):
    def __init__(self, parent, access, mode):
        super().__init__(parent)
        self.access, self.mode = access, mode
        self.setWindowTitle({'enable': 'Activar contraseña', 'change': 'Cambiar contraseña',
                             'disable': 'Desactivar protección', 'recover': 'Recuperar acceso',
                             'rotate': 'Renovar código de recuperación'}[mode])
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(480)
        self.setAttribute(Qt.WA_DeleteOnClose)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(10)
        self.title = note(self.windowTitle(), 'cardTitle')
        root.addWidget(self.title)
        self.form = QWidget()
        form = QVBoxLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        if mode == 'disable':
            form.addWidget(note('Se desactivarán la contraseña de inicio y el bloqueo por inactividad.'))
        self.current = secret_field('Código de recuperación' if mode == 'recover' else 'Contraseña actual')
        self.password = secret_field('Nueva contraseña o PIN')
        self.confirm = secret_field('Repetir nueva contraseña')
        for field in (self.current, self.password, self.confirm):
            form.addWidget(field)
        self.current.setVisible(mode != 'enable')
        self.password.setVisible(mode not in ('rotate', 'disable'))
        self.confirm.setVisible(not self.password.isHidden())
        if not self.password.isHidden():
            self.length_hint = note('')
            form.addWidget(self.length_hint)
            self.password.textChanged.connect(self.update_length_hint)
            self.update_length_hint('')
            form.addWidget(note('La contraseña de los respaldos es independiente y requiere al menos 12 caracteres.'))
        if mode in ('recover', 'rotate'):
            form.addWidget(note('Cuando confirmes el cambio, el código anterior dejará de funcionar.'))
        root.addWidget(self.form)
        self.receipt = QWidget()
        receipt = QVBoxLayout(self.receipt)
        receipt.setContentsMargins(0, 0, 0, 0)
        receipt.addWidget(note('Guárdalo fuera de este equipo. Solo se mostrará ahora. Permite cambiar la contraseña de inicio, sin abrir los respaldos.'))
        self.code = QLineEdit()
        self.code.setReadOnly(True)
        self.code.setAccessibleName('Nuevo código de recuperación')
        self.code.setAlignment(Qt.AlignCenter)
        self.code.setStyleSheet('font-family:monospace; font-weight:bold; font-size:15px; color:#2146b6')
        receipt.addWidget(self.code)
        save = QPushButton('Guardar código en un archivo…')
        save.clicked.connect(self.save_code)
        receipt.addWidget(save)
        self.recorded = QCheckBox('Guardé mi código en un lugar seguro')
        receipt.addWidget(self.recorded)
        root.addWidget(self.receipt)
        self.receipt.hide()
        self.error = note('', 'error')
        root.addWidget(self.error)
        footer = QHBoxLayout()
        cancel = QPushButton('Cancelar')
        cancel.clicked.connect(self.reject)
        self.submit = QPushButton('Continuar' if mode in ('enable','recover','rotate') else self.windowTitle())
        self.submit.setObjectName('primary')
        self.submit.clicked.connect(self.apply)
        self.recorded.toggled.connect(self.submit.setEnabled)
        footer.addWidget(cancel)
        footer.addWidget(self.submit)
        root.addLayout(footer)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.submit.setDefault(True)
        (self.password if mode == 'enable' else self.current).setFocus()
        self.finished.connect(self.clear_secrets)

    def update_length_hint(self, text):
        size = len(text.strip())
        if not text:
            color, message = '#526582', f'Usa de {MIN_ACCESS_LENGTH} a 256 caracteres. Puedes escribir números o letras.'
        elif size < MIN_ACCESS_LENGTH or len(text) > 256:
            color, message = '#B42318', f'Usa de {MIN_ACCESS_LENGTH} a 256 caracteres.'
        elif size < 6:
            color, message = '#B42318', 'Muy corta. Es fácil de adivinar. Puedes continuar o usar una frase más larga.'
        elif size < 8:
            color, message = '#BA5000', 'Corta. Puedes continuar, aunque recomendamos una frase más larga.'
        else:
            color, message = '#526582', 'Para mayor protección, usa una frase única de 12 caracteres o más.'
        self.length_hint.setStyleSheet(f'color: {color}; font-weight: 600;')
        self.length_hint.setText(message)

    def clear_secrets(self):
        for field in (self.password, self.confirm, self.current, self.code):
            field.clear()

    def save_code(self):
        path, _ = QFileDialog.getSaveFileName(self, 'Guardar en un lugar seguro',
            'Nimbo-recuperacion.txt', 'Texto (*.txt)')
        if not path:
            return
        try:
            target = Path(path)
            if target.suffix.lower() != '.txt' or target.resolve().is_relative_to(self.access.path.parent.resolve()):
                self.error.setText('Elige un archivo .txt fuera de la carpeta de datos de Nimbo.')
                return
            private_write(target, ('Nimbo · Código de recuperación de acceso local\n' +
                                   self.code.text() + '\nConsérvalo en un lugar seguro.\n').encode())
            self.error.clear()
        except OSError:
            self.error.setText('No se pudo guardar el archivo. Elige otra ubicación.')

    def apply(self):
        current, password = self.current.text(), self.password.text()
        try:
            self.error.clear()
            if self.mode in ('enable', 'change', 'recover'):
                validate_password(password)
                if password != self.confirm.text():
                    raise AccessError('Las contraseñas no coinciden.')
            if self.mode in ('enable', 'recover', 'rotate') and self.receipt.isHidden():
                if self.mode == 'recover':
                    self.access.verify_code(current)
                if self.mode == 'rotate':
                    self.access.authenticate(current)
                self.code.setText(recovery_code())
                self.form.hide()
                self.title.setText('Guarda tu código de recuperación')
                self.receipt.show()
                self.submit.setText('Confirmar y guardar')
                self.submit.setEnabled(False)
                self.adjustSize()
                return
            if self.mode == 'change':
                self.access.change(current, password)
            elif self.mode == 'disable':
                self.access.disable(current)
            elif self.recorded.isChecked():
                if self.mode == 'enable':
                    self.access.enable(password, self.code.text())
                elif self.mode == 'recover':
                    self.access.recover(current, password, self.code.text())
                else:
                    self.access.rotate(current, self.code.text())
            else:
                return
        except AccessError as error:
            self.error.setText(str(error))
            return
        self.accept()


class SecuritySettings(QWidget):
    changed = Signal()
    lock_requested = Signal()

    def __init__(self, directory):
        super().__init__()
        self.access = LocalAccess(directory)
        box = QVBoxLayout(self)
        box.addWidget(note('Acceso a Nimbo en este equipo', 'cardTitle'))
        box.addWidget(note('Protege la apertura de la aplicación. La base de datos local sigue sin cifrar.'))
        actions = QHBoxLayout()
        self.toggle = QPushButton()
        self.change = QPushButton('Cambiar contraseña')
        self.rotate = QPushButton('Renovar código')
        for button in (self.toggle, self.change, self.rotate):
            actions.addWidget(button)
        self.toggle.clicked.connect(lambda: self.edit('disable' if self.access.enabled else 'enable'))
        self.change.clicked.connect(lambda: self.edit('change'))
        self.rotate.clicked.connect(lambda: self.edit('rotate'))
        box.addLayout(actions)
        box.addSpacing(6)
        box.addWidget(note('Pantalla de bloqueo', 'cardTitle'))
        idle = QHBoxLayout()
        self.idle = ToggleSwitch('Bloquear por inactividad')
        idle.addWidget(self.idle)
        self.minutes = NumericSpinBox()
        self.minutes.setAccessibleName('Minutos de inactividad')
        self.minutes.setRange(1, 1440)
        self.minutes.setKeyboardTracking(False)
        self.minutes.setSuffix(' min')
        self.minutes.setMinimumWidth(118)
        idle.addWidget(self.minutes)
        idle.addStretch()
        self.lock = QPushButton('Bloquear ahora · Ctrl+L')
        self.lock.clicked.connect(self.lock_requested.emit)
        idle.addWidget(self.lock)
        box.addLayout(idle)
        self.idle.toggled.connect(self.save_idle)
        self.minutes.valueChanged.connect(self.save_idle)
        box.addWidget(note('Usa el logo del negocio o elige otra imagen solo para esta pantalla.'))
        self.picture = ImageField('imagen', self.read_picture(), 480, fallback=QImage())
        self.picture.remove.setText('Usar logo')
        self.picture.changed.connect(self.save_picture)
        box.addWidget(self.picture)
        self.status = note('', 'error')
        box.addWidget(self.status)
        box.addStretch()
        self.refresh()

    def read_picture(self):
        try:
            data = self.access.picture.read_bytes()
        except OSError:
            return None
        return None if QImage.fromData(data).isNull() else data

    def set_logo(self, image):
        self.picture.fallback = image
        if not self.picture.data:
            with QSignalBlocker(self.picture):
                self.picture.set_image(None)

    def edit(self, mode):
        self.dialog = AccessDialog(self, self.access, mode)
        self.dialog.accepted.connect(self.refresh)
        self.dialog.open()

    def refresh(self):
        active = self.access.enabled
        self.toggle.setText('Desactivar contraseña' if active else 'Activar contraseña')
        self.change.setVisible(active)
        self.rotate.setVisible(active)
        for widget in (self.lock, self.idle, self.picture):
            widget.setEnabled(active)
        self.minutes.setEnabled(bool(self.access.minutes))
        with QSignalBlocker(self.minutes), QSignalBlocker(self.idle):
            self.idle.setChecked(bool(self.access.minutes))
            self.minutes.setValue(self.access.minutes or 15)
        self.status.clear()
        self.changed.emit()

    def save_idle(self):
        try:
            self.access.set_minutes(self.minutes.value() if self.idle.isChecked() else 0)
            self.refresh()
        except AccessError as error:
            self.refresh()
            self.status.setText(str(error))

    def save_picture(self):
        try:
            if self.picture.data:
                private_write(self.access.picture, self.picture.data)
            else:
                self.access.picture.unlink(missing_ok=True)
            self.status.clear()
        except OSError:
            with QSignalBlocker(self.picture):
                self.picture.set_image(self.read_picture())
            self.status.setText('No se pudo guardar la imagen de bloqueo.')
