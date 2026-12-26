"""Manual, daily and pre-restore backups share one encrypted format."""
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from PySide6.QtCore import Qt, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QCheckBox,
                               QFileDialog, QMessageBox, QApplication, QDialog)

from .. import backup_keys
from ..backup_archive import BackupError, create_backup, unpack_backup
from ..backup_restore import prepare_restore
from ..backup_preferences import BackupPreferences
from .backup_password import ask_password
from .sales_widgets import note

FILTER = 'Respaldos de Nimbo (*.nimbo *.zip)'


@contextmanager
def working(parent):
    window = parent.window()
    window.setEnabled(False)
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        yield
    finally:
        QApplication.restoreOverrideCursor()
        window.setEnabled(True)


def inspect_backup(path, password=None):
    with TemporaryDirectory(prefix='nimbo-inspect-') as temp:
        return unpack_backup(path, Path(temp) / 'checked', password=password)


def review_backup(parent, path, connection, preferences, *, welcome=False, verify_only=False):
    legacy = Path(path).suffix.lower() == '.zip'
    password = None
    if not legacy:
        password = ask_password(parent, 'Abrir respaldo', 'Escribe la contraseña de esta copia.',
                                creating=False)
        if password is None:
            return False
    with working(parent):
        result = inspect_backup(path, password)
    count = sum(name.startswith('Documentos/') for name in result['files'])
    text = ('ZIP antiguo sin cifrar. Solo úsalo si confías en su procedencia.'
            if legacy else 'Se verificaron el cifrado y la integridad del respaldo.')
    text += (f"\n\nFecha: {result.get('created_at', 'desconocida')}"
             f"\nNimbo {result.get('app_version', '')} · {count} documentos"
             "\nBase de datos y archivos verificados.")
    if verify_only:
        QMessageBox.information(parent, 'Respaldo verificado', text + '\nNo se modificaron tus datos.')
        return False
    text += ('\n\nSe reemplazarán los datos actuales. Antes se guardará una copia cifrada '
             'del negocio actual en la carpeta Respaldos.')
    if not welcome:
        text += '\nNimbo se cerrará al finalizar. Vuelve a abrirlo para continuar.'
    if QMessageBox.question(parent, 'Confirmar restauración', text + '\n\n¿Restaurar este respaldo?',
                            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
        return False
    safety = ask_password(parent, 'Proteger los datos actuales',
                          'Elige una contraseña para la copia previa a la restauración. '
                          'La necesitarás si quieres volver al estado actual.')
    if safety is None:
        return False
    with working(parent):
        prepare_restore(connection, path, preferences.export(), password=password,
                        safety_password=safety, expected=result)
    return True


class BackupPage(QWidget):
    restore_requested = Signal()

    def __init__(self, connection, parent=None, preferences=None):
        super().__init__(parent)
        self.connection = connection
        self.preferences = preferences or BackupPreferences()
        self.has_unsaved_changes = lambda: False
        root = QVBoxLayout(self)
        root.addWidget(note('Respaldos cifrados', 'cardTitle'))
        root.addWidget(note('Los respaldos .nimbo cifran la base de datos, los adjuntos, el logo y las preferencias.'))
        self.create = QPushButton('Crear respaldo')
        self.create.setObjectName('primary')
        self.verify = QPushButton('Verificar copia')
        self.restore = QPushButton('Restaurar respaldo')
        self.restore.setObjectName('removeAction')
        root.addLayout(self.row(self.create, self.verify, self.restore))
        root.addWidget(note('Respaldos automáticos', 'cardTitle'))
        self.enabled = QCheckBox('Crear un respaldo al abrir Nimbo, como máximo una vez al día')
        self.enabled.setChecked(self.preferences.enabled())
        root.addWidget(self.enabled)
        self.choose = QPushButton('Elegir carpeta')
        self.open_folder = QPushButton('Abrir carpeta')
        self.folder_label = note('')
        root.addLayout(self.row(self.choose, self.open_folder, self.folder_label))
        self.remember = QPushButton()
        self.forget = QPushButton('Olvidar contraseña')
        root.addLayout(self.row(self.remember, self.forget))
        self.hint = note('')
        root.addWidget(self.hint)
        self.status = note('')
        self.message = note('')
        root.addWidget(self.status)
        root.addWidget(self.message)
        root.addStretch()
        self.refresh()
        self.create.clicked.connect(self.create_manual)
        self.verify.clicked.connect(lambda: self.review(verify_only=True))
        self.restore.clicked.connect(self.restore_manual)
        self.choose.clicked.connect(self.select_folder)
        self.open_folder.clicked.connect(self.open_selected_folder)
        self.enabled.toggled.connect(self.configure)
        self.remember.clicked.connect(self.save_password)
        self.forget.clicked.connect(self.forget_password)

    @staticmethod
    def row(*fields):
        layout = QHBoxLayout()
        for field in fields:
            layout.addWidget(field)
        layout.addStretch()
        return layout

    def refresh(self):
        folder = self.preferences.folder()
        self.folder_label.setText((Path(folder).name or folder) if folder else 'Sin carpeta')
        self.folder_label.setToolTip(folder)
        self.open_folder.setEnabled(bool(folder))
        saved = bool(backup_keys.reference(self.preferences))
        self.remember.setText('Cambiar contraseña' if saved else 'Guardar contraseña en este equipo')
        self.forget.setVisible(saved)
        self.hint.setText('La contraseña está en el almacén del sistema. Las copias anteriores conservan su contraseña.'
                          if saved else 'Si no guardas la contraseña en el sistema, Nimbo la pedirá al crear la copia diaria.')
        status = self.preferences.status()
        self.status.setText(status.splitlines()[0] + (' · Último intento fallido' if '\nÚltimo error:' in status else ''))
        self.status.setToolTip(status)

    def save_password(self):
        password = ask_password(self, 'Contraseña de las copias automáticas',
                                'Se guardará en el almacén del sistema de este equipo. '
                                'Las copias anteriores conservarán su contraseña original.')
        if password is not None:
            try:
                backup_keys.save(self.preferences, password)
                self.message.setText('Contraseña guardada para los próximos respaldos automáticos.')
            except BackupError as error:
                self.message.setText(str(error))
            self.refresh()

    def forget_password(self):
        if QMessageBox.question(self, 'Olvidar contraseña',
                                'Guarda la contraseña para poder abrir las copias anteriores. '
                                '¿Quitarla del almacén del sistema?', QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            backup_keys.forget(self.preferences)
            self.message.setText('Contraseña eliminada del almacén del sistema.')
        except BackupError as error:
            self.message.setText(str(error))
        self.refresh()

    def filename(self):
        return 'Nimbo-respaldo-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid4().hex[:8] + '.nimbo'

    def configure(self, enabled):
        try:
            self.preferences.configure(enabled, self.preferences.folder())
            self.message.clear()
        except BackupError as error:
            self.enabled.blockSignals(True)
            self.enabled.setChecked(self.preferences.enabled())
            self.enabled.blockSignals(False)
            self.message.setText(str(error))

    def select_folder(self):
        folder = QFileDialog.getExistingDirectory(self, 'Carpeta de respaldos', self.preferences.folder())
        if folder:
            try:
                self.preferences.configure(self.enabled.isChecked(), folder)
                self.message.clear()
                self.refresh()
            except BackupError as error:
                self.message.setText(str(error))

    def open_selected_folder(self):
        folder = self.preferences.folder()
        if folder:
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def make_backup(self, path, password):
        self.message.setText('Cifrando y verificando el respaldo…')
        self.message.repaint()
        try:
            with working(self):
                create_backup(self.connection, path, self.preferences.export(), password=password)
                self.preferences.success(path)
            self.message.setText('Respaldo cifrado y verificado. ' + path.name)
            return True
        except (BackupError, OSError) as error:
            self.message.setText(str(error))
            try:
                self.preferences.failure(str(error))
            except BackupError:
                pass
            return False
        finally:
            self.refresh()

    def create_manual(self):
        default = Path(self.preferences.folder() or Path.home()) / self.filename()
        path, _ = QFileDialog.getSaveFileName(self, 'Crear respaldo cifrado', str(default),
                                              'Respaldo cifrado de Nimbo (*.nimbo)')
        if path:
            if not path.lower().endswith('.nimbo'):
                path += '.nimbo'
            password = ask_password(self, 'Crear respaldo cifrado', 'Elige la contraseña para abrir esta copia.')
            if password is not None:
                self.make_backup(Path(path), password)

    def automatic_backup(self):
        if not self.preferences.due():
            return
        try:
            password = backup_keys.load(self.preferences)
            reason = 'Elige una contraseña para proteger la copia de hoy.'
        except BackupError as error:
            password = None
            reason = str(error)
        if password is None:
            password = ask_password(self.window(), 'Respaldo automático', reason +
                                    ' Si cancelas, la copia quedará pendiente.')
        if password is None:
            self.message.setText('Respaldo automático pendiente. Puedes reintentarlo con Crear respaldo.')
        elif self.make_backup(Path(self.preferences.folder()) / self.filename(), password):
            return
        QMessageBox.warning(self.window(), 'Respaldo automático pendiente', self.message.text())

    def restore_manual(self):
        if self.has_unsaved_changes():
            self.message.setText('Hay cambios sin guardar en Configuración. Guárdalos o descártalos antes de restaurar.')
            return
        if any(isinstance(w, QDialog) and w.isVisible() for w in QApplication.topLevelWidgets()):
            self.message.setText('Cierra los formularios abiertos antes de restaurar. Guarda o descarta sus cambios.')
            return
        self.review()

    def review(self, *, verify_only=False):
        title = 'Verificar copia' if verify_only else 'Restaurar respaldo completo'
        path, _ = QFileDialog.getOpenFileName(self, title, self.preferences.folder(), FILTER)
        if path:
            self.message.clear()
            try:
                if review_backup(self, path, self.connection, self.preferences, verify_only=verify_only):
                    self.restore_requested.emit()
            except (BackupError, OSError) as error:
                self.message.setText(str(error))
