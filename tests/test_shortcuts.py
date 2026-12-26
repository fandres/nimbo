"""Los atajos de creación solo abren formularios de la ventana activa."""
import pytest
from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtWidgets import QApplication, QDialog

from mi_negocio.repository import CatalogRepository
from mi_negocio.ui.main_window import MainWindow
from mi_negocio.ui.preferences import DisplayPreferences


@pytest.fixture
def shell(qtbot, tmp_path):
    repo = CatalogRepository(tmp_path / 'test.db')
    prefs = DisplayPreferences(QSettings(str(tmp_path / 'prefs.ini'), QSettings.IniFormat))
    window = MainWindow(repo, preferences=prefs)
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    yield window
    window.close()
    repo.close()


@pytest.mark.parametrize('key,module,page', [
    (Qt.Key_F9, 'money', 'sales_page'),
    (Qt.Key_F8, 'catalog', 'expenses_page'),
    (Qt.Key_F7, 'settings', 'purchases_page'),
])
def test_opens_real_form_and_preserves_section(qtbot, shell, key, module, page):
    shell.navigate(module)
    before = shell.pages.currentWidget()
    origin = shell.nav_buttons[module]
    origin.setFocus()
    qtbot.keyClick(origin, key)
    dialog = getattr(shell, page).dialog
    assert dialog is not None and dialog.isVisible()
    qtbot.keyClick(dialog, Qt.Key_F9)
    assert shell.sales_page.dialog is (dialog if page == 'sales_page' else None)
    assert shell.pages.currentWidget() is before
    dialog.reject()


def test_new_quote_from_home(qtbot, shell):
    from mi_negocio.ui.quote_dialog import QuoteDialog
    opened = []
    def inspect():
        dialog = QApplication.activeModalWidget()
        if dialog:
            opened.append(type(dialog))
            dialog.reject()
    QTimer.singleShot(0, inspect)
    qtbot.keyClick(shell, Qt.Key_F6)
    assert opened == [QuoteDialog]
    assert shell.home_page.isVisible()


def test_sale_shortcut_in_quotes_keeps_contextual_new_action(qtbot, shell):
    shell.navigate('sales')
    shell.sales_page.tabs.setCurrentIndex(shell.sales_page.quotes_tab)
    assert shell.sales_page.quotes.isVisible()
    qtbot.keyClick(shell, Qt.Key_F9)
    assert shell.sales_page.dialog.isVisible()
    shell.sales_page.dialog.reject()
    assert shell.sales_page.quotes.isVisible()


def test_no_auto_repeat_and_invalid_preferences(tmp_path, shell):
    from PySide6.QtGui import QShortcut
    from mi_negocio.ui.keyboard_shortcuts import DEFAULTS, SETTING, read_keys
    shortcuts = [s for s in shell.findChildren(QShortcut) if s.key().toString() in DEFAULTS.values()]
    assert len(shortcuts) == 4
    assert not any(s.autoRepeat() for s in shortcuts)
    prefs = QSettings(str(tmp_path / 'invalid.ini'), QSettings.IniFormat)
    for value in ('{', '{}', '{"sale":"F9","expense":"F9","purchase":"F7","quote":"F6"}'):
        prefs.setValue(SETTING, value)
        assert read_keys(prefs) == DEFAULTS


def test_remap_disable_conflict_and_defaults(qtbot, shell):
    from mi_negocio.ui.keyboard_shortcuts import ShortcutSettings
    shell.navigate('settings')
    page = shell.settings_page
    page.search.setText('F9')
    page.result_buttons[0].click()
    editor = page.shortcuts
    assert editor.isVisible() and editor.choices['sale'].hasFocus()
    assert 'F9' in shell.home_page.new_sale_button.toolTip()
    editor.choices['sale'].setCurrentText('F8')
    assert not editor.save.isEnabled()
    assert 'F8' in editor.status.text()
    editor.choices['sale'].setCurrentText('F4')
    editor.choices['expense'].setCurrentIndex(0)
    assert editor.save.isEnabled()
    assert 'F9' in shell.sales_page.new_button.toolTip()
    editor.save.click()
    assert 'F4' in shell.sales_page.new_button.toolTip()
    assert 'F9' not in shell.home_page.new_sale_button.toolTip()
    assert 'F8' not in shell.home_page.new_expense_button.toolTip()
    reopened = ShortcutSettings(page.preferences.settings)
    qtbot.addWidget(reopened)
    assert reopened.choices['sale'].currentText() == 'F4'
    assert reopened.choices['expense'].currentIndex() == 0
    page.search.setText('F4')
    assert page.hits[0].field == editor.choices['sale']
    page.search.clear()
    qtbot.keyClick(shell, Qt.Key_F9)
    qtbot.keyClick(shell, Qt.Key_F8)
    assert shell.sales_page.dialog is None and shell.expenses_page.dialog is None
    qtbot.keyClick(shell, Qt.Key_F4)
    assert shell.sales_page.dialog.isVisible()
    shell.sales_page.dialog.reject()
    editor.restore.click()
    editor.save.click()
    assert 'F9' in shell.sales_page.new_button.toolTip()
    assert 'F8' in shell.expenses_page.new_button.toolTip()


def test_modal_blocks_actions(qtbot, shell):
    dialog = QDialog(shell)
    dialog.open()
    qtbot.waitUntil(dialog.isActiveWindow)
    qtbot.keyClick(dialog, Qt.Key_F9)
    assert shell.sales_page.dialog is None
    dialog.reject()


def test_demo_uses_its_own_shortcuts(qtbot, shell, tmp_path):
    from mi_negocio.ui.demo_window import DemoDialog
    repo = CatalogRepository(tmp_path / 'demo.db')
    prefs = DisplayPreferences(QSettings(str(tmp_path / 'demo.ini'), QSettings.IniFormat))
    demo = DemoDialog(shell, repo, prefs, tmp_path)
    qtbot.addWidget(demo)
    demo.open()
    qtbot.waitUntil(demo.isActiveWindow)
    inner = demo.window_content
    inner.navigate('settings')
    assert inner.settings_page.buttons['Atajos de teclado'].isVisible() or inner.settings_page.compact.isVisible()
    qtbot.keyClick(inner.settings_page.search, Qt.Key_F9)
    assert inner.sales_page.dialog.isVisible()
    assert shell.sales_page.dialog is None
    inner.sales_page.dialog.reject()
    demo.reject()
    repo.close()
