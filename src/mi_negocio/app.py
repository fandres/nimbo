"""Punto de entrada y ubicación persistente de los datos."""

from pathlib import Path
import sys

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication, QMessageBox

from .repository import CatalogRepository, StorageError
from .instance_lock import DatabaseInstanceLock, InstanceAlreadyRunning, InstanceLockError
from .ui.main_window import MainWindow
from .ui.welcome import WelcomeDialog
from .ui.preferences import DisplayPreferences
from .backup_archive import BackupError
from .backup_restore import recover_restore, apply_restore
from .backup_preferences import BackupPreferences
from .branding import app_icon
from .version import APP_NAME, VERSION, DISPLAY_VERSION
from .local_access import AccessError, LocalAccess, protect_directory
from .ui.lock_screen import LockScreen


def configure_identity(application: QApplication) -> None:
    application.setOrganizationName('Fandres')
    # Keep the storage identity so existing databases remain in the same folder.
    application.setApplicationName('MiNegocio')
    application.setApplicationDisplayName(APP_NAME)
    application.setApplicationVersion(VERSION)
    application.setWindowIcon(app_icon())


def data_directory() -> Path:
    return Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))


def smoke_test() -> int:
    """Comprueba Qt, SQLite y los respaldos del paquete con datos temporales."""
    from secrets import token_urlsafe
    from tempfile import TemporaryDirectory
    from PySide6.QtCore import QSettings, QTimer
    from .backup_archive import create_backup
    from .backup_restore import prepare_restore
    from .backup_keys import _native_store
    from .ui.pdf_preview import PdfPreview
    application = QApplication.instance() or QApplication(sys.argv)
    configure_identity(application)
    assert not application.windowIcon().pixmap(32,32).isNull(), "Missing bundled Nimbo icon"
    with TemporaryDirectory(prefix='nimbo-smoke-') as temporary:
        with DatabaseInstanceLock(Path(temporary) / 'smoke.sqlite3') as guard:
            repository = CatalogRepository(guard.database_path)
            try:
                prefs = DisplayPreferences(QSettings(str(Path(temporary) / 'prefs.ini'), QSettings.IniFormat))
                window = MainWindow(repository, preferences=prefs)
                window.show()
                preview = PdfPreview(window, 'Prueba', None, '<p>Nimbo</p>')
                assert preview.viewer.pageCount() == 1 and preview.buffer.data().startsWith(b'%PDF')
                preview.close()
                QTimer.singleShot(100, application.quit)
                result = application.exec()
                assert repository.connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
                window.close()
                # Load the bundled backend without reading or writing system credentials.
                _native_store()
                password = token_urlsafe(24)
                archive = Path(temporary) / 'prueba.nimbo'
                document = Path(temporary) / 'Documentos' / 'prueba.txt'
                document.parent.mkdir(exist_ok=True)
                document.write_bytes(b'Nimbo')
                manifest = create_backup(repository.connection, archive, {}, password=password)
                document.unlink()
                prepare_restore(repository.connection, archive, {}, password=password,
                                safety_password=token_urlsafe(24), expected=manifest)
            finally:
                repository.close()
            apply_restore(guard.database_path, lambda _: None)
            assert document.read_bytes() == b'Nimbo'
            return result


def main() -> int:
    if '--version' in sys.argv:
        print(f'{APP_NAME} {DISPLAY_VERSION}')
        return 0
    if '--smoke-test' in sys.argv:
        return smoke_test()
    application = QApplication.instance() or QApplication(sys.argv)
    configure_identity(application)
    directory = data_directory()
    try:
        protect_directory(directory)
        with DatabaseInstanceLock(directory / 'catalog.sqlite3') as guard:
            preferences=BackupPreferences()
            access = LocalAccess(directory)
            if access.enabled:
                login = LockScreen(access, DisplayPreferences(preferences.settings), directory / 'logo.png')
                if not login.exec() or not login.authenticated:
                    return 0
                login.deleteLater()
            recovery=recover_restore(guard.database_path,preferences.apply)
            # Las instalaciones anteriores ya tienen base, incluso si está vacía.
            pending = directory / '.bienvenida'
            if not guard.database_path.exists():
                pending.touch()
            repository = CatalogRepository(guard.database_path)
            pending_restore=False
            try:
                if pending.is_file() and guard.database_path.is_file():
                    welcome = WelcomeDialog(repository.connection, DisplayPreferences(preferences.settings), directory)
                    try:
                        welcome.finished.connect(application.quit)
                        welcome.show()
                        application.exec()
                        if not welcome.result():
                            return 0
                        pending.unlink()
                        if welcome.restore_pending:
                            repository.close()
                            apply_restore(guard.database_path, preferences.apply)
                            repository = CatalogRepository(guard.database_path)
                    finally:
                        welcome.deleteLater()
                protect_directory(directory)
                window = MainWindow(repository, directory / 'logo.png')
                def request_restore():
                    nonlocal pending_restore
                    pending_restore=True
                    window.close()
                    application.quit()
                window.settings_page.backup_page.restore_requested.connect(request_restore)
                window.show()
                from PySide6.QtCore import QTimer
                def startup():
                    if recovery:QMessageBox.information(window,'Recuperación de datos',recovery)
                    window.settings_page.backup_page.automatic_backup()
                QTimer.singleShot(0,startup)
                result=application.exec()
            finally:
                repository.close()
            if pending_restore:
                apply_restore(guard.database_path,preferences.apply)
                protect_directory(directory)
                QMessageBox.information(None,'Respaldo restaurado','Se restauraron los datos y documentos. Vuelve a abrir Nimbo para continuar. La copia del estado anterior está en la carpeta Respaldos de tus datos.')
            return result
    except InstanceAlreadyRunning as error:
        QMessageBox.information(None, 'Nimbo ya está abierto', str(error))
        return 0
    except (InstanceLockError, StorageError, AccessError, BackupError, OSError) as error:
        QMessageBox.critical(None, 'No se pudo abrir Nimbo', f'{error}\n\nCarpeta de datos: {directory}')
        return 1
