from datetime import date

import pytest
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from mi_negocio import app
from mi_negocio.backup_archive import create_backup
from mi_negocio.backup_preferences import BackupPreferences
from mi_negocio.inventory_repository import InventoryRepository
from mi_negocio.monthly_expenses import MonthlyExpenses
from mi_negocio.repository import CatalogRepository
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.ui.preferences import DisplayPreferences


@pytest.fixture
def fresh(tmp_path, qtbot):
    from mi_negocio.ui.welcome import WelcomeDialog
    repo = CatalogRepository(tmp_path / 'catalog.sqlite3')
    prefs = DisplayPreferences(QSettings(str(tmp_path / 'local.ini'), QSettings.IniFormat))
    dialog = WelcomeDialog(repo.connection, prefs, tmp_path)
    qtbot.addWidget(dialog)
    dialog.show()
    yield dialog, repo, prefs
    repo.close()


def test_setup_keeps_zero_distinct_from_missing_and_adds_account(fresh, tmp_path, monkeypatch):
    dialog, repo, prefs = fresh
    dialog.start.click()
    dialog.name.setText('  Mi   tienda  ')
    logo = tmp_path / 'original.png'
    image = QImage(48, 30, QImage.Format_RGB32)
    image.fill(0)
    assert image.save(str(logo))
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *args: (str(logo), ''))
    dialog.logo_button.click()
    dialog.balances[0].setText('0')
    dialog.add_account.click()
    dialog.extra_accounts[0][0].setText('Billetera')
    dialog.balances[-1].setText('2.000.000,50')
    for toggle in (dialog.inventory, dialog.monthly, dialog.purchases):
        assert not toggle.isChecked()
        toggle.click()
    dialog.save.click()
    assert dialog.result() == dialog.DialogCode.Accepted
    assert prefs.business_name() == 'Mi tienda' and prefs.show_monthly_purchases()
    assert not QImage(str(tmp_path / 'logo.png')).isNull()
    c = repo.connection
    assert InventoryRepository(c).state()['initialized']
    assert MonthlyExpenses(c).enabled() and MonthlyExpenses(c).templates()
    assert [tuple(row) for row in c.execute(
        'SELECT name,amount_cents,opened_on FROM accounts LEFT JOIN account_openings ON accounts.id=account_id ORDER BY accounts.id'
    )] == [('Efectivo', 0, str(date.today())), ('Cuenta principal', None, None),
           ('Billetera', 200000050, str(date.today()))]


def test_duplicate_account_and_skip_do_not_save_partial_changes(fresh):
    dialog, repo, prefs = fresh
    dialog.start.click()
    dialog.name.setText('Descartar')
    dialog.inventory.click()
    dialog.balances[0].setText('5000')
    dialog.add_account.click()
    field = dialog.extra_accounts[0][0]
    field.setText('efectivo')
    dialog.save.click()
    assert field.property('invalid') and dialog.isVisible()
    dialog.skip.click()
    assert dialog.result() == dialog.DialogCode.Accepted
    assert prefs.business_name() == 'Mi negocio'
    assert not InventoryRepository(repo.connection).state()['initialized']
    assert not repo.connection.execute('SELECT * FROM account_openings').fetchall()


def test_demo_saves_separately_and_reset_preserves_real_business(fresh, tmp_path, qtbot, monkeypatch):
    from mi_negocio.ui.demo_window import DemoDialog
    dialog, repo, prefs = fresh
    prefs.set_business_name('Tienda real')
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.Yes)
    visits = []

    def visit():
        demo = QApplication.activeModalWidget()
        if not isinstance(demo, DemoDialog):
            return
        business = demo.window_content.settings_page.business
        visits.append(business.name.text())
        if len(visits) == 1:
            business.name.setText('Mi prueba')
            business.save_name()
            demo.leave.click()
        elif len(visits) == 2:
            QTimer.singleShot(0, visit)
            demo.reset.click()
        else:
            demo.leave.click()

    for _ in range(2):
        QTimer.singleShot(0, visit)
        dialog.demo.click()
    assert visits == ['Papel y Punto', 'Mi prueba', 'Papel y Punto']
    assert prefs.business_name() == 'Tienda real'
    assert not SalesRepository(repo.connection).list_sales()
    assert dialog.isVisible()


def test_demo_includes_payment_dates_and_restock(tmp_path):
    from mi_negocio.demo import seed
    path = tmp_path / 'demo.sqlite3'
    seed(path)
    repo = CatalogRepository(path)
    try:
        sales = SalesRepository(repo.connection).list_sales()
        assert any(r['partial'] and r['due_on'] for r in sales)
        assert any(r['pending_cents'] and r['due_on'] >= str(date.today()) for r in sales)
        assert any(r['needs_restock'] for r in InventoryRepository(repo.connection).rows())
    finally:
        repo.close()


def test_welcome_restore_uses_validated_archive_and_rejects_invalid(fresh, tmp_path, monkeypatch):
    dialog, repo, prefs = fresh
    archive = tmp_path / 'copy.nimbo'
    monkeypatch.setattr('mi_negocio.ui.backup_page.ask_password', lambda *a, **kw: 'prueba de respaldo')
    archive.write_bytes(b'broken')
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *a: (str(archive), ''))
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.Yes)
    dialog.restore.click()
    assert dialog.isVisible() and dialog.error.text()
    archive.unlink()
    other = CatalogRepository(tmp_path / 'original' / 'catalog.sqlite3')
    create_backup(other.connection, archive, {'business/name': 'Restaurado'}, password='prueba de respaldo')
    other.close()
    dialog.restore.click()
    assert dialog.restore_pending and dialog.result() == dialog.DialogCode.Accepted
    repo.close()
    app.apply_restore(tmp_path / 'catalog.sqlite3', BackupPreferences(prefs.settings).apply)
    assert prefs.business_name() == 'Restaurado'


def test_welcome_returns_until_completed_then_starts_at_home(qapp, tmp_path, monkeypatch):
    from mi_negocio.ui.welcome import WelcomeDialog
    monkeypatch.setattr(app, 'data_directory', lambda: tmp_path)
    seen = []

    def act():
        visible = [w for w in qapp.topLevelWidgets() if w.isVisible()]
        for w in visible:
            if isinstance(w, WelcomeDialog):
                seen.append('welcome')
                if len(seen) == 1:
                    w.reject()
                else:
                    QTimer.singleShot(80, act)
                    w.start.click()
                    w.skip.click()
                return
            if isinstance(w, app.MainWindow):
                seen.append('home' if w.pages.currentWidget() is w.home_page else 'other')
                w.close()
                return
        qapp.quit()

    for _ in range(3):
        QTimer.singleShot(100, act)
        assert app.main() == 0
    assert seen == ['welcome', 'welcome', 'home', 'home']


def test_existing_business_opens_example_from_settings_without_sharing_files(qtbot, tmp_path):
    from mi_negocio.ui.demo_window import DemoDialog
    repo = CatalogRepository(tmp_path / 'catalog.sqlite3')
    prefs = DisplayPreferences(QSettings(str(tmp_path / 'prefs.ini'), QSettings.IniFormat))
    prefs.set_business_name('Negocio existente')
    prefs.set_show_monthly_purchases(True)
    window = app.MainWindow(repo, tmp_path / 'logo.png', prefs)
    qtbot.addWidget(window)
    window.show()
    window.navigate('settings')
    observations = []

    def inspect():
        demo = QApplication.activeModalWidget()
        if isinstance(demo, DemoDialog):
            settings = demo.window_content.settings_page
            observations.append((settings.business.name.text(),
                                 settings.monthly_purchases.isChecked(),
                                 not settings.buttons['Copias de seguridad'].isHidden(),
                                 settings.business.logo_path.is_relative_to(tmp_path / 'Demostracion')))
            demo.leave.click()

    QTimer.singleShot(0, inspect)
    window.settings_page.business.open_demo.click()
    assert observations == [('Papel y Punto', False, False, True)]
    assert window.isVisible() and window.business_name.text() == 'Negocio existente'
    assert window.settings_page.monthly_purchases.isChecked()
    window.close()
    repo.close()


def test_welcome_centered_text_has_room_for_its_full_line(fresh, qtbot):
    from PySide6.QtWidgets import QLabel
    dialog, _, _ = fresh
    dialog.resize(630, 545)
    QApplication.processEvents()
    for label in dialog.pages.currentWidget().findChildren(QLabel):
        if label.text() and label.isVisible():
            assert label.height() >= label.heightForWidth(label.width()), label.text()
