"""Papelería local. Cada reinicio prepara una sesión antes de cambiar la activa."""
from pathlib import Path

from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QVBoxLayout,
)

from ..demo import seed, session
from ..instance_lock import DatabaseInstanceLock, InstanceLockError
from ..repository import CatalogRepository
from ..storage import StorageError
from .preferences import DisplayPreferences
from .style import STYLE


class DemoDialog(QDialog):
    RESET = 2

    def __init__(self, parent, repository, preferences, folder):
        from .main_window import MainWindow

        super().__init__(parent)
        self.setWindowTitle('Papel y Punto · Demostración de Nimbo')
        self.setWindowFlags(self.windowFlags() | Qt.WindowMaximizeButtonHint)
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        banner = QFrame()
        banner.setStyleSheet('QFrame#demoBanner {background:#fff1ce; border-bottom:1px solid #f2cf80;}')
        banner.setObjectName('demoBanner')
        row = QHBoxLayout(banner)
        row.setContentsMargins(16, 5, 16, 5)
        caption = QLabel('Modo demostración  ·  Papel y Punto  ·  Datos ficticios')
        caption.setStyleSheet('color:#874800; font-weight:600;')
        row.addWidget(caption, 1)
        self.reset = QPushButton('Reiniciar demo')
        self.leave = QPushButton('Salir de la demo')
        for button in (self.reset, self.leave):
            button.setAutoDefault(False)
            row.addWidget(button)
        self.reset.clicked.connect(self.confirm_reset)
        self.leave.clicked.connect(self.accept)
        layout.addWidget(banner)
        self.window_content = MainWindow(repository, folder / 'logo.png', preferences)
        settings = self.window_content.settings_page
        settings.business.open_demo.hide()
        # Una demo no debe generar respaldos que puedan confundirse con los reales.
        general = settings.sections['General']
        general.setTabVisible(general.indexOf(settings.backup_page), False)
        layout.addWidget(self.window_content)
        self.resize(self.window_content.size())

    def confirm_reset(self):
        answer = QMessageBox.question(
            self, 'Reiniciar demostración',
            '¿Volver a los datos de ejemplo? La nueva sesión empezará sin tus cambios de prueba.',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            self.done(self.RESET)


def open_demo(parent, directory):
    root = Path(directory) / 'Demostracion'
    reset = False
    try:
        while True:
            folder = session(root, reset)
            database = folder / 'catalog.sqlite3'
            with DatabaseInstanceLock(database):
                QApplication.setOverrideCursor(Qt.WaitCursor)
                try:
                    if not database.exists():
                        seed(database)
                    preferences = DisplayPreferences(QSettings(str(folder / 'settings.ini'), QSettings.IniFormat))
                    if not preferences.settings.contains('business/name'):
                        preferences.set_business_name('Papel y Punto')
                finally:
                    QApplication.restoreOverrideCursor()
                repo = CatalogRepository(database)
                try:
                    dialog = DemoDialog(parent, repo, preferences, folder)
                    try:
                        pointer = root / 'current.tmp'
                        pointer.write_text(folder.name, encoding='utf-8')
                        pointer.replace(root / 'current.txt')
                        reset = dialog.exec() == DemoDialog.RESET
                    finally:
                        dialog.deleteLater()
                finally:
                    repo.close()
            if not reset:
                break
    except (InstanceLockError, StorageError, OSError, ValueError) as error:
        QMessageBox.warning(parent, 'No se pudo abrir la demostración', str(error))
