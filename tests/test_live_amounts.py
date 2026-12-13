import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from mi_negocio.sales import money
from mi_negocio.ui.sales_widgets import AmountEdit


def test_amount_while_typing_and_deleting(qtbot):
    field = AmountEdit()
    qtbot.addWidget(field)
    for key, expected in zip('2000000,05', ('2', '20', '200', '2.000', '20.000',
                                         '200.000', '2.000.000', '2.000.000,',
                                         '2.000.000,0', '2.000.000,05')):
        qtbot.keyClicks(field, key)
        assert field.text() == expected
        assert field.cursorPosition() == len(expected)
        money(field.text())
    assert money(field.text()) == 200000005
    for expected in ['2.000.000,0', '2.000.000,', '2.000.000', '200.000',
                     '20.000', '2.000', '200', '20', '2', '']:
        qtbot.keyClick(field, Qt.Key_Backspace)
        assert field.text() == expected


def test_middle_edit_and_separator_deletion(qtbot):
    field = AmountEdit('1234567,89')
    qtbot.addWidget(field)
    assert field.text() == '1.234.567,89'
    field.setCursorPosition(3)
    qtbot.keyClicks(field, '3')
    assert field.text() == '12.334.567,89'
    assert field.cursorPosition() == 4
    field.setCursorPosition(3)
    qtbot.keyClick(field, Qt.Key_Backspace)
    assert field.text() == '1.334.567,89'
    field.setCursorPosition(1)
    qtbot.keyClick(field, Qt.Key_Delete)
    assert field.text() == '134.567,89'


@pytest.mark.parametrize('value', ['1234567,50', '1.234.567,50', '1234567.50'])
def test_paste(qtbot, value):
    field = AmountEdit('4000')
    qtbot.addWidget(field)
    field.selectAll()
    QApplication.clipboard().setText(value)
    field.paste()
    assert field.text() == '1.234.567,50'
    assert money(field.text()) == 123456750


def test_product_price_only(qtbot):
    from mi_negocio.catalog import validate_product
    from mi_negocio.ui.product_dialog import ProductDialog
    dialog = ProductDialog()
    qtbot.addWidget(dialog)
    dialog.name.setText('Prueba')
    qtbot.keyClicks(dialog.code, '12345')
    qtbot.keyClicks(dialog.price, '12345,67')
    assert dialog.code.text() == '12345'
    assert dialog.price.text() == '12.345,67'
    assert validate_product(dialog.product_input()).price_cop_cents == 1234567


def test_replace_same_prefix_with_decimal(qtbot):
    field = AmountEdit('1234')
    qtbot.addWidget(field)
    field.selectAll()
    field.insert('1.23')
    assert money(field.text()) == 123
    field.setCursorPosition(2)
    qtbot.keyClick(field, Qt.Key_Backspace)
    assert field.text() == '123'


@pytest.mark.parametrize('typed', ['1.234.567,89', '1234567.89', '1234567,89'])
def test_keyboard_separators(qtbot, typed):
    field = AmountEdit()
    qtbot.addWidget(field)
    qtbot.keyClicks(field, typed)
    assert field.text() == '1.234.567,89'


@pytest.mark.parametrize('kind, column', [('sales', 4), ('expenses', 3)])
def test_quick_entry_amount(qtbot, tmp_path, kind, column):
    from mi_negocio.repository import CatalogRepository
    from mi_negocio.ui.quick_entry_dialog import QuickEntryDialog
    catalog = CatalogRepository(tmp_path / 'db')
    dialog = QuickEntryDialog(catalog.connection, kind)
    qtbot.addWidget(dialog)
    dialog.show()
    table = dialog.table
    table.setCurrentCell(0, column)
    table.editItem(table.currentItem())
    editor = table.findChild(AmountEdit)
    qtbot.keyClicks(editor, '2000000,50')
    assert editor.text() == '2.000.000,50'
    qtbot.keyClick(editor, Qt.Key_Tab)
    assert money(table.item(0, column).text()) == 200000050
    dialog.dirty = False
    catalog.close()
