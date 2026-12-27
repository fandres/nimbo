import os
import stat
import pytest

from mi_negocio import app

FIRST = 'una frase de acceso'
SECOND = 'mi nueva contraseña segura'


def test_credentials_require_proof_and_recovery_rotates(tmp_path):
    from mi_negocio.local_access import LocalAccess, recovery_code, AccessError
    access = LocalAccess(tmp_path)
    assert not access.enabled and not access.minutes
    code = recovery_code()
    access.enable(FIRST, code)
    access.set_minutes(7)
    persisted = LocalAccess(tmp_path)
    assert persisted.enabled and persisted.minutes == 7
    assert FIRST not in persisted.path.read_text() and code not in persisted.path.read_text()
    with pytest.raises(AccessError):
        persisted.disable('incorrecta')
    with pytest.raises(AccessError):
        persisted.change('incorrecta', SECOND)
    with pytest.raises(AccessError):
        persisted.recover('falso', SECOND, recovery_code())
    persisted.authenticate(FIRST)
    replacement = recovery_code()
    persisted.recover(code.lower(), SECOND, replacement)
    fresh = LocalAccess(tmp_path)
    with pytest.raises(AccessError):
        fresh.authenticate(FIRST)
    with pytest.raises(AccessError):
        fresh.recover(code, FIRST, recovery_code())
    fresh.authenticate(SECOND)
    assert fresh.minutes == 7
    fresh.change(SECOND, FIRST)
    fresh.rotate(FIRST, recovery_code())
    with pytest.raises(AccessError):
        fresh.recover(replacement, SECOND, recovery_code())
    fresh.disable(FIRST)
    assert not LocalAccess(tmp_path).enabled and not LocalAccess(tmp_path).minutes


def test_invalid_state_and_attempts_fail_closed(tmp_path):
    from mi_negocio.local_access import LocalAccess, recovery_code, AccessError
    access = LocalAccess(tmp_path)
    with pytest.raises(AccessError):
        access.enable(' ', recovery_code())
    access.enable(FIRST, recovery_code())
    for _ in range(5):
        with pytest.raises(AccessError):
            access.authenticate('mal')
    with pytest.raises(AccessError, match='segundo'):
        access.authenticate(FIRST)
    access.path.write_text('{')
    with pytest.raises(AccessError):
        LocalAccess(tmp_path)


@pytest.mark.skipif(os.name != 'posix', reason='permisos POSIX')
def test_private_folder_and_old_copies(tmp_path):
    from mi_negocio.local_access import protect_directory
    folder = tmp_path/'Nimbo'
    folder.mkdir(mode=0o755)
    db = folder/'catalog.sqlite3'
    copies = [db, folder/'catalog.sqlite3.backup-abc', folder/'catalog.sqlite3-wal']
    for path in copies:
        path.write_bytes(b'prueba')
        path.chmod(0o644)
    other = tmp_path/'otro'
    other.touch()
    other.chmod(0o644)
    (folder/'catalog.sqlite3.backup-link').symlink_to(other)
    protect_directory(folder)
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in copies)
    assert stat.S_IMODE(other.stat().st_mode) == 0o644


def test_login_precedes_open_and_cancel_keeps_data_closed(qapp, tmp_path, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from mi_negocio.local_access import LocalAccess, recovery_code
    from mi_negocio.ui.lock_screen import LockScreen
    LocalAccess(tmp_path).enable(FIRST, recovery_code())
    monkeypatch.setattr(app, 'data_directory', lambda:tmp_path)
    def cancel():
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, LockScreen)
        dialog.reject()
    QTimer.singleShot(0, cancel)
    assert app.main() == 0
    assert not (tmp_path/'catalog.sqlite3').exists()


@pytest.fixture
def shell(qtbot, tmp_path):
    from PySide6.QtCore import QSettings
    from mi_negocio.ui.preferences import DisplayPreferences
    from mi_negocio.repository import CatalogRepository
    repo = CatalogRepository(tmp_path/'catalog.sqlite3')
    prefs = DisplayPreferences(QSettings(str(tmp_path/'prefs.ini'), QSettings.IniFormat))
    prefs.set_business_name('Papel y Punto')
    window = app.MainWindow(repo, preferences=prefs)
    qtbot.addWidget(window)
    window.show()
    window.navigate('settings')
    yield window
    if window.session.screen:
        window.session.screen.finish_login()
    window.close()
    repo.close()


def test_setup_cancel_change_disable_and_idle_settings(shell, qtbot):
    settings = shell.settings_page
    settings.navigate('Seguridad')
    page = settings.security
    assert not page.access.enabled and not page.idle.isEnabled()
    page.toggle.click()
    dialog = page.dialog
    dialog.password.setText(FIRST)
    dialog.confirm.setText(FIRST)
    dialog.submit.click()
    assert dialog.code.isVisible() and not page.access.enabled
    dialog.reject()
    assert not page.access.enabled
    page.toggle.click()
    dialog = page.dialog
    dialog.password.setText(FIRST)
    dialog.confirm.setText(FIRST)
    dialog.submit.click()
    dialog.recorded.setChecked(True)
    dialog.submit.click()
    assert page.access.enabled and not page.idle.isChecked()
    page.idle.click()
    assert page.access.minutes == 15
    page.minutes.setValue(3)
    assert page.access.minutes == 3
    page.change.click()
    dialog = page.dialog
    dialog.current.setText(FIRST)
    dialog.password.setText(SECOND)
    dialog.confirm.setText(SECOND)
    dialog.submit.click()
    page.toggle.click()
    dialog = page.dialog
    dialog.current.setText(SECOND)
    dialog.submit.click()
    assert not page.access.enabled and not page.minutes.isEnabled()


def test_manual_lock_preserves_sale_and_blocks_escape_and_shortcuts(shell, qtbot):
    from PySide6.QtCore import Qt
    from mi_negocio.local_access import recovery_code
    page = shell.settings_page.security
    page.access.enable(FIRST, recovery_code())
    page.refresh()
    shell.navigate('sales')
    shell.sales_page.new_button.click()
    sale = shell.sales_page.dialog
    sale.customer.setText('Sin guardar')
    qtbot.keyClick(sale.customer, Qt.Key_L, Qt.ControlModifier)
    lock = shell.session.screen
    assert lock.isVisible() and lock.name.text() == 'Papel y Punto'
    assert shell.session.covers[sale].isVisible() and shell.session.covers[shell].isVisible()
    qtbot.keyClicks(sale.customer, 'x')
    assert sale.customer.text() == 'Sin guardar'
    qtbot.keyClick(lock.password, Qt.Key_Escape)
    assert not lock.close() and lock.isVisible()
    qtbot.keyClick(lock.password, Qt.Key_F9)
    lock.password.setText('incorrecta')
    lock.unlock.click()
    assert lock.isVisible() and lock.error.text()
    qtbot.keyClicks(lock.password, FIRST)
    qtbot.keyClick(lock.password, Qt.Key_Return)
    assert not lock.isVisible() and sale.isVisible() and sale.customer.text() == 'Sin guardar'
    assert shell.session.screen is None
    assert not shell.session.covers
    sale.reject()


def test_inactivity_and_recovery(shell, qtbot, monkeypatch):
    from mi_negocio.local_access import recovery_code
    from mi_negocio.ui import lock_screen
    from PySide6.QtCore import Qt
    page = shell.settings_page.security
    old = recovery_code()
    page.access.enable(FIRST, old)
    page.access.set_minutes(2)
    now = [1000]
    monkeypatch.setattr(lock_screen, 'clock', lambda: now[0])
    page.refresh()
    now[0] += 110
    qtbot.keyClick(shell, Qt.Key_Shift)
    now[0] += 11
    shell.session.check_idle()
    assert shell.session.screen is None
    now[0] += 110
    shell.session.check_idle()
    lock = shell.session.screen
    assert lock.isVisible()
    lock.forgot.click()
    dialog = lock.reset_dialog
    assert dialog not in shell.session.covers
    qtbot.keyClicks(dialog.current, old)
    assert dialog.current.text() == old
    dialog.password.setText(SECOND)
    dialog.confirm.setText(SECOND)
    dialog.submit.click()
    new_code = dialog.code.text()
    assert new_code and new_code != old
    dialog.recorded.setChecked(True)
    dialog.submit.click()
    assert shell.session.screen is None
    page.access.authenticate(SECOND)


def test_business_logo_and_separate_lock_image(shell, tmp_path):
    from PySide6.QtGui import QImage, QColor
    from mi_negocio.local_access import recovery_code
    from mi_negocio.ui.lock_screen import portrait
    page = shell.settings_page.security
    page.access.enable(FIRST, recovery_code())
    page.refresh()
    logo = shell.settings_page.business.logo_path
    assert logo.parent == tmp_path
    image = QImage(60, 60, QImage.Format_RGB32)
    image.fill(QColor('red'))
    assert image.save(str(logo))
    shell.settings_page.business.changed.emit()
    assert page.picture.preview.pixmap().toImage().pixelColor(10, 10) == QColor('red')
    image.fill(QColor('blue'))
    custom = tmp_path / 'avatar.png'
    assert image.save(str(custom))
    page.picture.set_image(custom.read_bytes())
    assert portrait(page.access, logo).toImage().pixelColor(120, 120) == QColor('blue')
    page.picture.remove.click()
    assert portrait(page.access, logo).toImage().pixelColor(120, 120) == QColor('red')


def test_startup_authenticates_before_showing_business(tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    from mi_negocio.local_access import LocalAccess, recovery_code
    from mi_negocio.repository import CatalogRepository
    CatalogRepository(tmp_path / 'catalog.sqlite3').close()
    LocalAccess(tmp_path).enable(FIRST, recovery_code())
    script = """
import sys
from pathlib import Path
from PySide6.QtCore import QTimer, QSettings
from PySide6.QtWidgets import QApplication
from mi_negocio import app
from mi_negocio.ui.lock_screen import LockScreen
app.data_directory = lambda: Path(sys.argv[1])
QSettings.setDefaultFormat(QSettings.IniFormat)
QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, sys.argv[1])
qapp = QApplication([])
seen = []

def login():
    dialog = qapp.activeModalWidget()
    assert isinstance(dialog, LockScreen)
    dialog.password.setText(sys.argv[2])
    dialog.unlock.click()
    QTimer.singleShot(100, opened)

def opened():
    for window in qapp.topLevelWidgets():
        if isinstance(window, app.MainWindow) and window.isVisible():
            seen.append(window.session.access.enabled)
            window.close()
    qapp.quit()

QTimer.singleShot(0, login)
assert app.main() == 0
assert seen == [True]
"""
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', XDG_CONFIG_HOME=str(tmp_path),
               PYTHONPATH=str(Path(__file__).resolve().parents[1] / 'src'))
    subprocess.run([sys.executable, '-c', script, str(tmp_path), FIRST],
                   env=env, timeout=15, check=True)


def test_long_business_name_fits_lock_screen(shell):
    from mi_negocio.local_access import recovery_code
    name = 'Comercializadora de Productos Tecnológicos y Papelería de Colombia'
    shell.sales_page.preferences.set_business_name(name)
    page = shell.settings_page.security
    page.access.enable(FIRST, recovery_code())
    page.refresh()
    shell.session.lock()
    label = shell.session.screen.name
    assert label.text() == name
    assert label.wordWrap()
    assert label.heightForWidth(label.width()) <= label.height()


def test_short_local_pin_change_and_recovery(tmp_path):
    from mi_negocio.local_access import LocalAccess, AccessError, recovery_code, validate_password
    access = LocalAccess(tmp_path)
    for invalid in ('123', ' 123 ', 'a' * 257):
        with pytest.raises(AccessError):
            validate_password(invalid)
    code = recovery_code()
    access.enable('0123', code)
    access.change('0123', 'luna')
    access.authenticate('luna')
    access.recover(code, 'martes', recovery_code())
    LocalAccess(tmp_path).authenticate('martes')


@pytest.mark.parametrize('mode', ['enable', 'change', 'recover'])
def test_short_pin_warnings(qtbot, tmp_path, mode):
    from mi_negocio.local_access import LocalAccess
    from mi_negocio.ui.security_settings import AccessDialog
    dialog = AccessDialog(None, LocalAccess(tmp_path), mode)
    qtbot.addWidget(dialog)
    for value, color in [('0123', '#B42318'), ('cinco', '#B42318'), ('martes', '#BA5000'),
                         ('1234567', '#BA5000'), ('12345678', '#526582')]:
        dialog.password.setText(value)
        assert color in dialog.length_hint.styleSheet()
        assert dialog.submit.isEnabled()
