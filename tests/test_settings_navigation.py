from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtWidgets import QApplication, QAbstractButton, QScrollBar
import pytest

from mi_negocio.repository import CatalogRepository
from mi_negocio.ui.main_window import MainWindow
from mi_negocio.ui.preferences import DisplayPreferences
from mi_negocio.ui.settings_navigation import ListPager


@pytest.fixture
def window(qtbot, tmp_path):
    repo = CatalogRepository(tmp_path / 'test.db')
    prefs = DisplayPreferences(QSettings(str(tmp_path / 'settings.ini'), QSettings.IniFormat))
    shell = MainWindow(repo, preferences=prefs)
    qtbot.addWidget(shell)
    shell.show()
    shell.navigate('settings')
    shell.activateWindow()
    QApplication.processEvents()
    yield shell
    shell.close()
    repo.close()


def test_search_reveals_control_without_changing_value(window, qtbot):
    page = window.settings_page
    page.buttons['Formas de pago'].click()
    page.method_editor.name.setText('Sin guardar')
    assert page.backup_page.has_unsaved_changes()
    for term, section, target in (
        ('IVA', 'sales', page.vat_sales),
        ('comision', 'methods', page.method_editor.rate),
        ('cedula cliente', 'sales', page.require_identification),
        ('saldo inicial', 'accounts', page.open_accounts),
        ('porcentaje devolver', 'sales', page.return_settings.percent),
        ('plazo editar', 'permissions', page.edit_window),
        ('accesorios', 'permissions', page.allow_paid_products),
        ('arriendo', 'monthly', page.monthly_expenses.name),
        ('editar inventario', 'stock', page.inventory_settings.enabled),
        ('ajustar existencias', 'stock', page.inventory_settings.enabled),
    ):
        page.focus_search()
        page.search.setText(term)
        qtbot.keyClick(page.search, Qt.Key_Return)
        assert page.current[1] == section
        assert target.isVisible() and target.property('settingMatch')
        assert not page.search.text()
    page.navigate('Formas de pago')
    assert page.method_editor.name.text() == 'Sin guardar'
    assert page.backup_page.has_unsaved_changes()
    assert not page.vat_sales.isChecked()
    page.search.setText('sin coincidencias xyz')
    assert not page.hits
    qtbot.keyClick(page.search, Qt.Key_Escape)
    assert page.method_editor.isVisible()


def test_demo_restrictions_include_search(window):
    page = window.settings_page
    page.set_demo_mode()
    for text in ('respaldo', 'backup', 'restaurar', 'demostración', 'papelería'):
        page.search.setText(text)
        assert not page.hits
    assert page.compact.findData('Copias de seguridad') == -1
    assert page.compact.findData('Demostración') == -1


def test_section_sizes_and_navigation(window):
    page = window.settings_page
    for size in (QSize(1280, 750), QSize(800, 560), QSize(1024, 640), QSize(1440, 900)):
        window.resize(size)
        QApplication.processEvents()
        assert page.side.isVisible() == (size.width() > 800)
        assert page.compact.isVisible() != page.side.isVisible()
        for key, editor in page.editors.items():
            page.navigate(page.category_for[key], key)
            QApplication.processEvents()
            assert window.size() == size
            assert editor.isVisible()
            assert editor.width() >= editor.minimumSizeHint().width(), key
            assert editor.height() >= editor.minimumSizeHint().height(), key
            assert not any(bar.isVisible() for bar in window.findChildren(QScrollBar)), key
            for button in editor.findChildren(QAbstractButton):
                if button.isVisible() and button.text():
                    assert button.height() >= button.minimumSizeHint().height(), (key, button.text())


def test_large_lists_are_reachable_without_resizing(window, qtbot):
    page = window.settings_page
    window.resize(800, 560)
    page.navigate('Ventas', 'carriers')
    listing = page.carriers.list
    listing.addItems([f'Empresa {i}' for i in range(80)])
    pager = page.stack.currentWidget().findChild(ListPager)
    qtbot.waitUntil(pager.isVisible)
    assert not listing.verticalScrollBar().isVisible()
    for _ in range(80):
        if not pager.next.isEnabled():
            break
        pager.next.click()
    last = listing.visualItemRect(listing.item(listing.count() - 1))
    assert listing.viewport().rect().contains(last)
    assert pager.back.isEnabled()
    pager.back.click()
    assert pager.next.isEnabled()
    assert window.size() == QSize(800, 560)


def test_search_links_to_related_modules(window):
    page = window.settings_page
    page.search.setText('saldo inicial')
    page.result_buttons[0].click()
    page.open_accounts.click()
    assert window.money_page.isVisible() and window.money_page.tabs.currentIndex() == 2
    window.navigate('settings')
    page.navigate('Gastos', 'monthly')
    page.open_loans.click()
    assert window.expenses_page.loans.isVisible()
