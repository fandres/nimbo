import pytest
from dataclasses import replace
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from mi_negocio.custom_fields import Field
from mi_negocio.ui.sales_page import SalesPage
from test_custom_fields import store
from test_quick_entries import sale as quick_sale


def setup_page(store, qtbot):
    cat, settings, repo, method, draft = store
    sales = [repo.create(replace(draft, customer_name=name, lines=(
        replace(draft.lines[0], quantity=n),)), request_id=str(n), expected_method=method)
        for n, name in enumerate(('Ana', 'Ángela', 'Eva'), 1)]
    page = SalesPage(cat, settings, repo)
    qtbot.addWidget(page)
    page.show()
    page.tabs.setCurrentIndex(1)
    return page, sales


def test_double_click_opens_all_and_filters_by_column(store, qtbot):
    page, sales = setup_page(store, qtbot)
    page.search.setText('Ana')
    page.table.cellDoubleClicked.emit(0, 1)
    sheet = page.registered
    assert sheet.grid.isVisible()
    assert sheet.grid.model().rowCount() == 3
    assert sheet.selected_id() == sales[0]['id']
    assert sheet.grid.currentIndex().row() == 2
    sheet.filters['total'].setText('>100')
    assert sheet.grid.model().rowCount() == 2 and sheet.selected_id() is None
    assert not sheet.actions_button.isEnabled()
    sheet.filters['customer'].setText('ang')
    assert sheet.grid.model().rowCount() == 1
    sheet.grid.selectRow(0)
    assert sheet.selected_id() == sales[1]['id']
    sheet.clear_filters()
    assert sheet.selected_id() == sales[1]['id']


def test_quick_and_registered_share_window_without_reposting(store, qtbot):
    page, sales = setup_page(store, qtbot)
    page.tabs.setCurrentIndex(page.registered_tab)
    sheet = page.registered
    assert sheet.table.isVisible()
    values = quick_sale()
    values['account'] = page.settings.list_accounts()[0].name
    for i, (key, _) in enumerate(sheet.fields):
        if key in values:
            sheet.table.item(0, i).setText(values[key])
    page.tabs.setCurrentIndex(0)
    assert sheet.grid.model().rowCount() == 3
    page.tabs.setCurrentIndex(page.registered_tab)
    assert sheet.payload(0)['customer'] == 'Cliente'
    sheet.persist()
    assert sheet.payload(0)["customer"] == ""
    sheet.persist()
    assert sheet.grid.model().rowCount() == len(page.rows) == 4


def test_actions_target_filtered_sale_and_preserve_pending_edits(store, qtbot, monkeypatch):
    page, sales = setup_page(store, qtbot)
    page.tabs.setCurrentIndex(page.registered_tab)
    sheet = page.registered
    sheet.table.item(0, 1).setText('Borrador')
    sheet.filters['customer'].setText('Ana')
    sheet.grid.selectRow(0)
    sheet.pay_button.click()
    assert sheet.dialog.sale['id'] == sales[0]['id']
    sheet.dialog.payment_amount.setText('50')
    sheet.dialog.persist()
    assert sheet.selected_id() == sales[0]['id']
    assert page.sales.get(sales[0]['id'])['pending_cents'] == 5000
    assert sheet.grid.model().rowCount() == 1
    page.tabs.setCurrentIndex(1)
    page.tabs.setCurrentIndex(page.registered_tab)
    assert page.registered.payload(0)['customer'] == 'Borrador'
    assert page.registered.dirty


def test_custom_cell_and_export_filtered_numeric_values(store, qtbot, tmp_path):
    field = store[2].fields.save(Field('Despachó'))
    page, sales = setup_page(store, qtbot)
    page.table.cellDoubleClicked.emit(1, 1)
    sheet = page.registered
    sheet.edit_cell(sheet.model.index(1, sheet.model.keys.index(field.key)))
    sheet.dialog.form.inputs[field.key].setText('=2+3')
    sheet.dialog.save.click()
    sheet.filters[field.key].setText('=2+3')
    assert sheet.selected_id() == sales[1]['id']
    assert sheet.grid.model().rowCount() == 1
    path = tmp_path/'ventas.xlsx'
    sheet.model.export(path)
    with ZipFile(path) as book:
        xml = ET.fromstring(book.read('xl/worksheets/sheet1.xml'))
        assert len(xml.findall('.//{*}row')) == 2
        assert xml.find('.//{*}f') is None and '=2+3' in list(xml.itertext())
        assert '200.00' in list(xml.itertext())


def test_all_periods_cancelled_and_permission_guards(store, qtbot):
    from datetime import date
    cat, settings, repo, method, draft = store
    older = repo.create(replace(draft, sold_on=date(2024, 1, 15)), request_id='old', expected_method=method)
    page, sales = setup_page(store, qtbot)
    repo.cancel(sales[0]['id'])
    repo.set_permission('edit', False)
    page.open_sheet(sale_id=sales[0]['id'])
    sheet = page.registered
    assert sheet.selected_id() == sales[0]['id']
    assert not sheet.pay_button.isEnabled()
    assert any(row['id'] == older['id'] for row in sheet.model.rows)
    assert sheet.model.rows[sheet.grid.currentIndex().row()]['pending'] is None
    sheet.validity_filter.setCurrentIndex(1)
    assert sheet.selected_id() is None
    sheet.grid.selectRow(0)
    assert not sheet.pay_button.isEnabled()
    sheet.filters['pending'].setText('>=100,00')
    assert sheet.model.rowCount() == 3
    sheet.filters['pending'].setText('>')
    assert sheet.error.isVisible() and not sheet.export_button.isEnabled()
    assert sheet.selected_id() is None
    sheet.clear_filters()
    assert sheet.model.rowCount() == 4 and not sheet.error.isVisible()


def test_pending_entry_shortcut_stays_on_correct_row(store, qtbot):
    from mi_negocio.quick_entries import QuickEntriesRepository
    page, sales = setup_page(store, qtbot)
    quick = QuickEntriesRepository(page.sales.connection)
    draft = quick.save('sales', {'customer':'Incompleta'})
    quick.save('sales', {'customer':'Otra'})
    page.quick_pending.open_requested.emit(draft['id'])
    sheet = page.registered
    assert sheet.table.isVisible()
    assert sheet.payload(sheet.table.currentRow())['customer'] == 'Incompleta'
    assert sheet.payload(0)["customer"] == ""
    assert sheet.model.rowCount() == 3


def test_long_list_scrolls_to_sale_and_keeps_filters_aligned(store, qtbot):
    cat, settings, repo, method, draft = store
    for i in range(40):
        repo.create(draft, request_id='row'+str(i), expected_method=method)
    page, sales = setup_page(store, qtbot)
    page.table.cellDoubleClicked.emit(37, 0)
    sheet = page.registered
    page.resize(1024, 700)
    qtbot.waitUntil(lambda: sheet.grid.viewport().rect().contains(
        sheet.grid.visualRect(sheet.grid.currentIndex()).center()))
    assert sheet.selected_id() == page.rows[37]['id']
    assert sheet.grid.horizontalScrollBar().maximum() == 0
    sheet.grid.setColumnWidth(3, 550)
    sheet.grid.horizontalScrollBar().setValue(230)
    header = sheet.grid.horizontalHeader()
    qtbot.waitUntil(lambda: sheet.filters['total'].x() == header.sectionViewportPosition(5)+4, timeout=500)


def test_left_double_click_quantity_saves_only_selected_sale(store, qtbot, monkeypatch):
    page, sales = setup_page(store, qtbot)
    page.open_sheet(sale_id=sales[0]['id'])
    sheet = page.registered
    monkeypatch.setattr(sheet, 'show_actions', lambda *_: pytest.fail('Se abrió el menú contextual'))
    sheet.filters['customer'].setText('ang')
    cell = sheet.model.index(0, sheet.model.keys.index('quantity'))
    pos = sheet.grid.visualRect(cell).center()
    qtbot.mouseClick(sheet.grid.viewport(), Qt.LeftButton, pos=pos)
    qtbot.mouseDClick(sheet.grid.viewport(), Qt.LeftButton, pos=pos)
    editor = sheet.dialog
    qty = editor.rows[0][1]
    qtbot.waitUntil(qty.hasFocus)
    qty.setValue(5)
    assert '500,00' in editor.summary.text()
    editor.apply()
    assert not editor.isVisible()
    assert sheet.selected_id() == sales[1]['id']
    assert sheet.model.data(cell) == '5'
    assert page.sales.get(sales[1]['id'])['total_cents'] == 50000
    assert page.sales.get(sales[0]['id'])['total_cents'] == 10000
    assert page.sales.history(sales[1]['id'])


def test_sheet_deadline_gray_and_payment_independent(store, qtbot, monkeypatch):
    from datetime import datetime, timedelta
    from mi_negocio import sale_editing
    field = store[2].fields.save(Field('Vendido por'))
    page, sales = setup_page(store, qtbot)
    repo = page.sales
    repo.set_edit_policy('days', 3, True)
    sale = sales[-1]
    clock = sale_editing.deadline(sale, repo.edit_policy())
    monkeypatch.setattr(sale_editing, 'now', lambda: clock-timedelta(seconds=2))
    page.open_sheet(sale_id=sale['id'])
    sheet = page.registered
    model = sheet.model
    monkeypatch.setattr(sheet, 'show_actions', lambda *_: pytest.fail('Menú en una celda bloqueada'))
    def index(key):
        return model.index(0, model.keys.index(key))
    locked = index('date').data(Qt.ForegroundRole)
    assert locked and locked != index('product').data(Qt.ForegroundRole)
    sheet.edit_cell(index('total'))
    assert sheet.dialog.rows[0][2].hasFocus() or sheet.dialog.focusWidget() is sheet.dialog.rows[0][2]
    monkeypatch.setattr(sale_editing, 'now', lambda: clock)
    sheet.dialog.rows[0][2].setText('150')
    sheet.dialog.apply()
    assert sheet.dialog.isVisible() and 'plazo' in sheet.dialog.error.text()
    sheet.dialog.reject()
    sheet.edit_cell(index('product'))
    assert 'plazo' in sheet.hint.text()
    assert index('quantity').data(Qt.ForegroundRole) == locked
    assert 'plazo' in index('total').data(Qt.ToolTipRole)
    assert index(field.key).data(Qt.ForegroundRole) != locked
    assert index('pending').data(Qt.ForegroundRole) != locked
    sheet.edit_cell(index('pending'))
    assert sheet.dialog.sale['id'] == sale['id']
    sheet.dialog.reject()
    assert repo.get(sale['id'])['total_cents'] == 30000


def test_closed_and_paid_reasons_and_right_click(store, qtbot, monkeypatch):
    from datetime import date
    page, sales = setup_page(store, qtbot)
    repo = page.sales
    repo.close_products(sales[0]['id'], expected_sale=sales[0])
    repo.add_payment(sales[1]['id'], 1000, date.today(), 1, request_id='first')
    repo.cancel(sales[2]['id'])
    page.open_sheet(sale_id=sales[0]['id'])
    sheet = page.registered
    calls = []
    monkeypatch.setattr(sheet, 'show_actions', lambda pos: calls.append(sheet.selected_id()))
    for row, reason in enumerate(('anulada', 'cobros', 'cerrada')):
        cell = sheet.model.index(row, 3)
        sheet.edit_cell(cell)
        assert reason in sheet.hint.text().lower()
        assert sheet.dialog is None and not calls
    sheet.context_menu(sheet.grid.visualRect(sheet.model.index(1, 3)).center())
    assert calls == [sales[1]['id']]


@pytest.mark.parametrize('via_tab', [True, False])
@pytest.mark.parametrize('maximized', [True, False])
def test_sheet_preserves_window_geometry_and_state(store, qtbot, via_tab, maximized):
    from mi_negocio.ui.main_window import MainWindow
    cat, _, repo, method, draft = store
    repo.create(draft, request_id='window-test', expected_method=method)
    window = MainWindow(cat)
    qtbot.addWidget(window)
    window.setGeometry(30, 45, 1100, 720)
    window.navigate('sales')
    page = window.sales_page
    page.tabs.setCurrentIndex(1)
    if maximized:
        window.showMaximized()
    else:
        window.show()
    QApplication.processEvents()
    before = window.geometry(), window.windowState()
    if via_tab:
        page.tabs.setCurrentIndex(page.registered_tab)
    else:
        page.table.cellDoubleClicked.emit(0, 1)
    QApplication.processEvents()
    sheet = page.registered
    assert (window.geometry(), window.windowState()) == before
    assert page.tabs.currentIndex() == page.registered_tab
    assert sheet.table.isVisible() and sheet.grid.isVisible()
    assert page.dialog is None


def test_registered_tab_edit_export_and_refresh(store, qtbot):
    page, sales = setup_page(store, qtbot)
    page.search.setText('Eva')
    assert [page.tabs.tabText(i) for i in range(page.tabs.count())] == [
        'Resumen', 'Movimientos', 'Ventas registradas', 'Cotizaciones']
    page.tabs.setCurrentIndex(page.registered_tab)
    sheet = page.registered
    assert page.dialog is None and sheet.grid.isVisible()
    assert sheet.export_button.isVisible() and not hasattr(page, "quick")
    assert not page.sales_filters.isVisible()
    assert sheet.model.rowCount() == 3
    sheet.filters['customer'].setText('ana')
    sheet.edit_cell(sheet.model.index(0, 4))
    sheet.dialog.rows[0][1].setValue(8)
    sheet.dialog.apply()
    assert sheet.model.rowCount() == 1
    assert sheet.selected_id() == sales[0]['id']
    assert sheet.model.index(0,4).data() == '8'
    page.tabs.setCurrentIndex(1)
    assert page.sales_filters.isVisible() and page.search.text() == 'Eva'
    page.tabs.setCurrentIndex(page.registered_tab)
    assert page.registered.filters['customer'].text() == 'ana'
    field = page.sales.fields.save(Field('Entregado por'))
    page.refresh_sales()
    assert field.key in page.registered.model.keys
    assert page.registered.selected_id() == sales[0]['id']
    page.tabs.setCurrentIndex(page.quotes_tab)
    assert page.quotes.isVisible() and not page.registered.isVisible()


def test_blank_row_paste_above_pending_and_no_duplicates(store, qtbot):
    from mi_negocio.quick_entries import QuickEntriesRepository
    page, _ = setup_page(store, qtbot)
    quick = QuickEntriesRepository(page.sales.connection)
    quick.save('sales', {'customer':'Mantener'})
    page.tabs.setCurrentIndex(page.registered_tab)
    sheet = page.registered
    assert sheet.payload(0)['customer'] == ''
    sheet.table.setCurrentCell(0, 0)
    sale = quick_sale()
    sale['account'] = page.settings.list_accounts()[0].name
    row = '\t'.join(sale[k] for k, _ in sheet.fields[:8])
    QApplication.clipboard().setText(row+'\n'+row)
    sheet.paste()
    sheet.persist()
    assert sheet.model.rowCount() == 5
    assert sheet.payload(0)['customer'] == ''
    assert sheet.payload(1)['customer'] == 'Mantener'
    assert len(quick.pending('sales')) == 1
    sheet.persist()
    assert sheet.model.rowCount() == 5


def test_tab_preserves_active_edit_and_warns_on_app_close(store, qtbot, monkeypatch):
    from mi_negocio.ui.main_window import MainWindow
    window = MainWindow(store[0])
    qtbot.addWidget(window)
    window.show()
    window.navigate('sales')
    page = window.sales_page
    page.tabs.setCurrentIndex(page.registered_tab)
    sheet = page.registered
    qtbot.waitUntil(lambda: sheet.table.hasFocus())
    qtbot.keyClicks(sheet.table, 'C')
    qtbot.keyClicks(QApplication.focusWidget(), 'amila')
    qtbot.mouseClick(page.tabs, Qt.LeftButton, pos=page.tabs.tabRect(0).center())
    page.tabs.setCurrentIndex(page.registered_tab)
    assert sheet.payload(0)['customer'] == 'Camila'
    monkeypatch.setattr(QMessageBox, 'question', lambda *_: QMessageBox.No)
    assert not window.close()
    assert window.isVisible()
    monkeypatch.setattr(QMessageBox, 'question', lambda *_: QMessageBox.Yes)
    assert window.close()


def test_sheet_pending_can_be_fixed_and_only_blank_row_remains(store, qtbot):
    page, _ = setup_page(store, qtbot)
    page.tabs.setCurrentIndex(page.registered_tab)
    sheet = page.registered
    sheet.table.item(0,1).setText('Maria')
    sheet.persist()
    assert sheet.payload(0)['customer'] == ''
    assert sheet.payload(1)['customer'] == 'Maria'
    assert sheet.records[1]['error']
    sheet.table.setCurrentCell(1,1)
    assert sheet.row_details.isVisible()
    values = quick_sale()
    values.update(customer='Maria', account=page.settings.list_accounts()[0].name)
    for i,(key,_) in enumerate(sheet.fields):
        if key in values:
            sheet.table.item(1,i).setText(values[key])
    sheet.persist()
    assert sheet.records == [None]
    assert sheet.model.rowCount() == 4
    assert not page.quick_pending.rows


def test_paste_date_and_visible_custom_field_skips_hidden_columns(store, qtbot):
    field = store[2].fields.save(Field('Vendido por'))
    page, _ = setup_page(store, qtbot)
    page.tabs.setCurrentIndex(page.registered_tab)
    sheet = page.registered
    values = quick_sale()
    values['account'] = page.settings.list_accounts()[0].name
    values[field.key] = 'Lucía'
    row = '\t'.join(values[k] for i,(k,_) in enumerate(sheet.fields) if not sheet.table.isColumnHidden(i))
    QApplication.clipboard().setText(row)
    sheet.paste()
    assert sheet.payload(0)['customer'] == 'Cliente'
    assert sheet.payload(0)['paid_on'] == ''
    assert sheet.payload(0)[field.key] == 'Lucía'
    sheet.persist()
    assert page.sales.list_sales()[0]['custom_values'][field.key] == 'Lucía'
