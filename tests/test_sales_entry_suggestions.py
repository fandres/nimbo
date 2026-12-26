from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from mi_negocio.catalog import ProductInput, validate_product
from mi_negocio.sales import money
from mi_negocio.ui.sales_page import SalesPage
from test_custom_fields import store


def open_sheet(store, qtbot):
    cat, settings, sales, _, _ = store
    page = SalesPage(cat, settings, sales)
    qtbot.addWidget(page)
    page.resize(1180, 720)
    page.show()
    page.tabs.setCurrentIndex(page.registered_tab)
    return page.registered


def transfer_sales(store, count=2):
    _, settings, sales, _, draft = store
    method = next(m for m in settings.list_methods() if m.name == 'Transferencia')
    bank = next(a for a in settings.list_accounts() if a.kind == 'bank')
    for i in range(count):
        sale = replace(draft, method_id=method.id, destination_account_id=bank.id,
                       customer_name='Ana Soto', customer_email='ana@example.test',
                       lines=(replace(draft.lines[0], unit_price_cents=8000),))
        sales.create(sale, request_id=f'bank{i}', expected_method=method)
    return bank


def test_product_suggests_catalog_price_and_habit_without_collecting(store, qtbot):
    cat, _, sales, method, draft = store
    bank = transfer_sales(store)
    sales.create(draft, request_id='cash', expected_method=method)
    cat.create(validate_product(ProductInput('P2', 'Accesorio', 'product', '12500,50')))
    sheet = open_sheet(store, qtbot)
    product = sheet.table.item(0, 2)
    product.setText('p1')
    row = sheet.payload(0)
    assert money(row['amount']) == 10000
    assert row['method'] == 'Transferencia' and row['account'] == bank.name
    assert row['paid'] == 'No' and not row['paid_on']
    product.setText('Accesorio')
    row = sheet.payload(0)
    assert money(row['amount']) == 1250050 and not row['method'] and not row['account']
    sheet.table.item(0, 4).setText('120')
    sheet.table.item(0, 5).setText(method.name)
    sheet.table.item(0, 6).setText('Manual')
    product.setText('P1 · Producto')
    row = sheet.payload(0)
    assert (row['amount'], row['method'], row['account']) == ('120', method.name, 'Manual')


def test_tie_cancelled_and_ambiguous_product_do_not_guess(store, qtbot):
    cat, _, sales, method, draft = store
    transfer_sales(store, 1)
    sales.create(draft, request_id='cash', expected_method=method)
    other = sales.create(draft, request_id='void', expected_method=method)
    sales.cancel(other['id'], 'Prueba')
    cat.create(validate_product(ProductInput('P2', 'Producto', 'product', '120')))
    sheet = open_sheet(store, qtbot)
    sheet.table.item(0, 2).setText('Producto')
    assert not sheet.payload(0)['amount']
    sheet.table.item(0, 2).setText('P1')
    assert money(sheet.payload(0)['amount']) == 10000
    assert not sheet.payload(0)['method'] and not sheet.payload(0)['account']


def test_tab_accepts_unique_customer_and_product_advances_and_price_can_change(store, qtbot):
    transfer_sales(store)
    sheet = open_sheet(store, qtbot)
    table = sheet.table
    qtbot.waitUntil(table.hasFocus)
    table.editItem(table.item(0, 1))
    qtbot.keyClicks(QApplication.focusWidget(), 'Soto')
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
    qtbot.waitUntil(lambda: table.currentColumn() == 2)
    assert sheet.payload(0)['customer'] == 'Ana Soto'
    assert sheet.payload(0)['email'] == 'ana@example.test'
    qtbot.keyClicks(QApplication.focusWidget(), 'Prod')
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
    qtbot.waitUntil(lambda: table.currentColumn() == 3)
    assert sheet.payload(0)['product'] == 'P1 · Producto'
    assert money(sheet.payload(0)['amount']) == 10000
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
    qtbot.waitUntil(lambda: table.currentColumn() == 4)
    qtbot.keyClicks(QApplication.focusWidget(), '12500')
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
    qtbot.waitUntil(lambda: table.currentColumn() == 5)
    assert money(sheet.payload(0)['amount']) == 1250000
    table.setCurrentCell(0, 1)
    table.item(0, 1).setText('Persona nueva')
    assert not sheet.payload(0)['email']


def test_paste_preserves_explicit_values_and_fills_missing_price(store, qtbot):
    transfer_sales(store)
    sheet = open_sheet(store, qtbot)
    sheet.table.setCurrentCell(0, 1)
    QApplication.clipboard().setText('Ana\tP1\t1\t90\tEfectivo\tCaja\tNo\nBob\tP1\t3')
    sheet.paste()
    first, second = sheet.payload(0), sheet.payload(1)
    assert (first['amount'], first['method'], first['account']) == ('90', 'Efectivo', 'Caja')
    assert money(second['amount']) == 10000 and second['method'] == 'Transferencia'


def test_click_product_and_tab_through_defaults_to_save(store, qtbot):
    from PySide6.QtWidgets import QComboBox
    bank = transfer_sales(store)
    sheet = open_sheet(store, qtbot)
    table = sheet.table
    qtbot.waitUntil(table.hasFocus)
    table.item(0, 1).setText('Carlos')
    table.setCurrentCell(0, 2)
    table.editItem(table.item(0, 2))
    editor = table.findChild(QComboBox)
    editor.showPopup()
    view = editor.view()
    row = view.model().index(1, 0)
    qtbot.mouseClick(view.viewport(), Qt.LeftButton, pos=view.visualRect(row).center())
    assert sheet.payload(0)['product'] == 'P1 · Producto'
    assert sheet.payload(0)['method'] == 'Transferencia'
    for col in range(3, 8):
        qtbot.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
        qtbot.waitUntil(lambda: table.currentColumn() == col, timeout=500)
    assert sheet.payload(0)['account'] == bank.name
    qtbot.mouseClick(sheet.save_button, Qt.LeftButton)
    saved = store[2].list_sales()[0]
    assert saved['customer_name'] == 'Carlos'
    assert saved['total_cents'] == 10000 and not saved['payments']
    assert saved['destination_account_id'] == bank.id


def test_ambiguous_prefix_and_typed_name_stay_free(store, qtbot):
    cat, _, _, _, _ = store
    cat.create(validate_product(ProductInput('P10', 'Producto 10', 'product', '180')))
    sheet = open_sheet(store, qtbot)
    table = sheet.table
    qtbot.waitUntil(table.hasFocus)
    table.setCurrentCell(0, 2)
    table.editItem(table.item(0, 2))
    qtbot.keyClicks(QApplication.focusWidget(), 'Pro')
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
    assert sheet.payload(0)['product'] == 'Pro' and sheet.payload(0)['amount'] == ''
    table.setCurrentCell(0, 2)
    table.editItem(table.item(0, 2))
    qtbot.keyClicks(QApplication.focusWidget(), 'P1')
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key_Tab)
    assert money(sheet.payload(0)['amount']) == 10000


def test_pending_reload_keeps_track_of_automatic_values(store, qtbot):
    transfer_sales(store)
    sheet = open_sheet(store, qtbot)
    sheet.table.item(0, 1).setText('Ana Soto')
    sheet.table.item(0, 2).setText('P1')
    sheet.table.item(0, 3).setText('0')
    sheet.persist()
    other = open_sheet(store, qtbot)
    assert other.payload(1)['email'] == 'ana@example.test'
    other.table.item(1, 1).setText('Pedro')
    other.table.item(1, 2).setText('Otro')
    assert not other.payload(1)['email']
    assert not other.payload(1)['amount']
    assert not other.payload(1)['method']


def test_learns_on_save_and_offers_custom_text(store, qtbot):
    from mi_negocio.custom_fields import Field
    cat, settings, sales, method, draft = store
    field = sales.fields.save(Field('Vendido por', 'text', quick=True))
    sales.create(draft, request_id='one', expected_method=method, custom_values={field.key: 'Luis'})
    sheet = open_sheet(store, qtbot)
    table = sheet.table
    table.item(0, 1).setText('Otra persona')
    table.item(0, 2).setText('P1')
    assert not sheet.payload(0)['method']
    table.item(0, 5).setText(method.name)
    table.item(0, 6).setText(settings.list_accounts()[0].name)
    sheet.persist()
    assert len(sales.list_sales()) == 2
    table.item(0, 2).setText('P1')
    assert sheet.payload(0)['method'] == method.name
    assert sheet.payload(0)['account'] == settings.list_accounts()[0].name
    assert not sheet.payload(0)[field.key]
    options = table.itemDelegateForColumn(sheet.suggestions.columns[field.key]).options
    assert options == ['Luis']
    assert 'Otra persona' in table.itemDelegateForColumn(1).options


def test_payment_history_counts_one_vote_per_sale_and_uses_recent_payments():
    from mi_negocio.ui.sales_entry import payment_history, majority
    sales = [dict(id=i, cancelled_at=None, method_id=1, destination_account_id=2, payments=[])
             for i in range(50)]
    payments = [dict(method_id=3, account_id=4), dict(method_id=3, account_id=4)]
    for s in sales[:13]:
        s['payments'] = payments
    sales[0]['cancelled_at'] = 'ayer'
    lines = {s['id']: [dict(product_id=1, quantity=1)] * 2 for s in sales}
    lines[1] = [dict(product_id=1, quantity=0)]
    history = payment_history(sales, lines)[1]
    assert len(history) == 20
    assert history.count((3, 4)) == 11
    assert majority(m for m, _ in history) == 3


def test_inactive_method_and_duplicate_customer_do_not_supply_hidden_data(store, qtbot):
    from mi_negocio.contacts import ContactsRepository
    cat, settings, _, _, _ = store
    transfer_sales(store)
    method = next(m for m in settings.list_methods() if m.name == 'Transferencia')
    settings.save_method(replace(method, enabled=False))
    ContactsRepository(cat.connection).save(dict(name='Ana Soto', customer=True, email='otra@example.test'))
    sheet = open_sheet(store, qtbot)
    sheet.table.item(0, 1).setText('Ana Soto')
    sheet.table.item(0, 2).setText('P1')
    assert not sheet.payload(0)['email']
    assert not sheet.payload(0)['method']
    assert not sheet.payload(0)['account']


def test_pasted_price_equal_to_suggestion_remains_manual(store, qtbot):
    cat = store[0]
    cat.create(validate_product(ProductInput('P2', 'Segundo', 'product', '150')))
    sheet = open_sheet(store, qtbot)
    sheet.table.setCurrentCell(0, 1)
    QApplication.clipboard().setText('Cliente\tP1\t1\t100,00')
    sheet.paste()
    sheet.table.item(0, 2).setText('P2')
    assert sheet.payload(0)['amount'] == '100,00'
