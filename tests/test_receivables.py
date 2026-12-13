from datetime import date, timedelta
import sqlite3

import pytest
from mi_negocio.backup_archive import check_database
from mi_negocio.catalog import ValidationError
from mi_negocio.home_dashboard import home_snapshot
from mi_negocio.repository import CatalogRepository
from mi_negocio.sales import SaleDraft, SaleLineInput, SalesFilter
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.storage import StorageError
from test_inventory_repository import ctx


def create(ctx, days, ref='F1', name='Ana & Co'):
    cat, product, *_ = ctx
    method = SettingsRepository(cat.connection).list_methods()[0]
    today = date.today()
    draft = SaleDraft(today - timedelta(days=100), ref, (SaleLineInput(product.id, 1, 100000),),
                      method.id, 1, customer_name=name,
                      due_on=None if days is None else today + timedelta(days=days))
    sales = SalesRepository(cat.connection)
    return sales.create(draft, request_id=ref, expected_method=method)


def test_schema_36_migrates_without_assigning_due_dates(ctx, tmp_path):
    cat = ctx[0]
    old = create(ctx, None)
    cat.connection.execute('ALTER TABLE sales DROP COLUMN due_on')
    cat.connection.execute('PRAGMA user_version=36')
    cat.connection.commit()
    cat.close()
    path = tmp_path / 'db'
    assert check_database(path)[0] == 36
    repo = CatalogRepository(path)
    sales = SalesRepository(repo.connection)
    assert sales.get(old['id'])['due_on'] is None
    assert sales.get(old['id'])['pending_cents'] == 100000
    repo.close()
    assert check_database(path)[0] == 37
    with sqlite3.connect(next(tmp_path.glob('db.backup-*'))) as backup:
        assert backup.execute('PRAGMA user_version').fetchone()[0] == 36


def test_due_date_change_validates_and_preserves_payments(ctx):
    sales = SalesRepository(ctx[0].connection)
    today = date.today()
    with pytest.raises(ValidationError):
        create(ctx, -101)
    sale = create(ctx, 7)
    key = sale['id']
    assert create(ctx, 7)['id'] == key
    with pytest.raises(StorageError):
        create(ctx, 8)
    sales.add_payment(key, 30000, today, 1, request_id='part')
    with pytest.raises(StorageError):
        sales.update_due_date(key, today, expected_sale=sale)
    partial = sales.get(key)
    changed = sales.update_due_date(key, today, expected_sale=partial)
    assert changed == dict(partial, due_on=today.isoformat())
    assert len(sales.history(key)) >= 1
    with pytest.raises(StorageError):
        sales.update_due_date(key, today - timedelta(days=101), expected_sale=changed)
    sales.set_permission('edit', False)
    with pytest.raises(StorageError):
        sales.update_due_date(key, None, expected_sale=changed)
    sales.set_permission('edit', True)
    assert sales.update_due_date(key, None, expected_sale=changed)['due_on'] is None
    sales.add_payment(key, 70000, today, 1, request_id='rest')
    with pytest.raises(StorageError):
        sales.update_due_date(key, today, expected_sale=sales.get(key))


def test_debt_filters_and_home_use_open_balances_only(ctx):
    cat = ctx[0]
    sales = SalesRepository(cat.connection)
    for i, days in enumerate([None, 8, 7, 0, -1, -30, -31, -60, -61, -90, -91, -12, -17]):
        sale = create(ctx, days, str(i))
        if i == 4:
            sales.add_payment(sale['id'], 30000, date.today(), 1, request_id='part')
        if i == 11:
            sales.add_payment(sale['id'], 100000, date.today(), 1, request_id='paid')
        if i == 12:
            sales.cancel(sale['id'], 'Error')
    for category, expected in [('undated', [0]), ('later', [1]), ('soon', [2, 3]),
                               ('overdue', list(range(4, 11))), ('1-30', [4, 5]),
                               ('31-60', [6, 7]), ('61-90', [8, 9]), ('91+', [10])]:
        rows = sales.list_sales(SalesFilter(aging=category, cancelled=None))
        assert sorted(int(row['invoice_ref']) for row in rows) == expected
    snapshot = home_snapshot(cat, sales)
    assert snapshot['overdue_total'] == 670000 and snapshot['soon_total'] == 200000
    assert snapshot['pending_total'] == 1070000


def test_create_partial_sale_with_term_and_custom_date(qtbot, ctx):
    from PySide6.QtCore import QDate
    from mi_negocio.ui.sale_dialog import SaleDialog
    cat = ctx[0]
    sales = SalesRepository(cat.connection)
    dialog = SaleDialog(cat, SettingsRepository(cat.connection), sales)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.customer.setText('Ana')
    dialog.product.setCurrentIndex(1)
    dialog.append_line()
    dialog.line_editors[0][1].setText('1000')
    dialog.method_buttons[1].click()
    dialog.account.setCurrentIndex(1)
    dialog.received.setChecked(True)
    assert not dialog.due.isVisible()
    dialog.receipt_mode.setCurrentIndex(1)
    dialog.initial_payment.setText('400')
    due = dialog.due
    assert due.isVisible() and due.value() is None
    for days in (7, 15, 30, 60):
        due.term.setCurrentIndex(due.term.findData(days))
        assert due.value() == date.today() + timedelta(days=days)
    dialog.sold_on.setDate(QDate.currentDate().addDays(-30))
    assert due.value() == date.today() + timedelta(days=30)
    due.term.setCurrentIndex(due.term.findData('custom'))
    due.calendar.setDate(QDate.currentDate().addDays(8))
    dialog.persist()
    assert sales.list_sales()[0]['due_on'] == str(date.today() + timedelta(days=8))


def test_home_opens_aged_sales_and_right_click_updates_date(qtbot, ctx):
    from mi_negocio.ui.main_window import MainWindow
    from PySide6.QtWidgets import QPushButton
    old = create(ctx, -3)
    create(ctx, 5, 'F2')
    window = MainWindow(ctx[0])
    qtbot.addWidget(window)
    window.show()
    home = window.home_page
    qtbot.waitExposed(window)
    qtbot.waitUntil(lambda: any(b.isVisible() and b.text() == "Ver vencidos" for b in home.findChildren(QPushButton)))
    buttons = {b.text(): b for b in home.findChildren(QPushButton) if b.isVisible()}
    buttons['Ver vencidos'].click()
    page = window.sales_page
    assert page.tabs.currentIndex() == 1 and [s['id'] for s in page.rows] == [old['id']]
    assert '3 días' in page.table.item(0, 0).toolTip()
    assert page.table.item(0, 0).background().color().name() == '#fde8e8'
    menu = page.build_sale_menu(0)
    next(a for a in menu.actions() if a.text() == 'Cambiar vencimiento').trigger()
    page.dialog.due.term.setCurrentIndex(0)
    page.dialog.save.click()
    assert not page.rows
    page.show_pending()
    assert len(page.rows) == 2
    page.aging.setCurrentIndex(page.aging.findData('undated'))
    assert page.rows[0]['id'] == old['id']
    page.show_period()
    assert len(page.rows) == 2 and page.aging.currentData() is None
    window.close()


def test_contact_statement_excludes_other_clients_and_cancelled_sales(qtbot, ctx, tmp_path, monkeypatch):
    from mi_negocio.ui.contacts_page import ContactsPage
    from PySide6.QtWidgets import QFileDialog
    sale = create(ctx, -5, 'A<1>')
    create(ctx, 7, 'Otro', name='Otra persona')
    sales = SalesRepository(ctx[0].connection)
    sales.cancel(create(ctx, -8, 'Cancelada')['id'], 'Error')
    sales.add_payment(sale['id'], 30000, date.today(), 1, request_id='part')
    page = ContactsPage(ctx[0].connection)
    qtbot.addWidget(page)
    assert not page.statement.isEnabled()
    page.table.setCurrentCell(0, 0)
    assert page.statement.isEnabled()
    html = page.statement_html()
    assert 'A&lt;1&gt;' in html and 'Ana &amp; Co' in html
    assert 'Cancelada' not in html and 'Otro' not in html
    assert '$ 700,00' in html and '$ 300,00' in html and '5 días de atraso' in html
    path = tmp_path / 'estado.pdf'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(path), ''))
    page.statement.click()
    assert path.read_bytes().startswith(b'%PDF')
    page.search.setText('Otra persona')
    assert not page.statement.isEnabled()
    page.table.setCurrentCell(0, 0)
    assert 'A&lt;1&gt;' not in page.statement_html()


def test_customer_return_reduces_amount_due_without_changing_term(ctx):
    from test_customer_returns import setup, put
    cat, _, _, sales, sale, returns = setup(ctx, paid=False)
    sales.update_due_date(sale['id'], date.today(), expected_sale=sale)
    sales.add_payment(sale['id'], 150000, date.today(), 1, request_id='part')
    put(returns, sale)
    assert home_snapshot(cat, sales)['soon_total'] == 70000
    put(returns, sale, key='r2')
    assert not sales.list_sales(SalesFilter(aging='soon'))
    assert home_snapshot(cat, sales)['soon_total'] == 0


def test_backup_preserves_dates_and_partial_balances(ctx, tmp_path):
    from mi_negocio.backup_archive import create_backup, unpack_backup
    cat = ctx[0]
    sale = create(ctx, -8)
    SalesRepository(cat.connection).add_payment(sale['id'], 40000, date.today(), 1, request_id='part')
    create_backup(cat.connection, tmp_path / 'copy.zip', {})
    unpack_backup(tmp_path / 'copy.zip', tmp_path / 'restored')
    restored = CatalogRepository(tmp_path / 'restored' / 'catalog.sqlite3')
    try:
        row, = SalesRepository(restored.connection).list_sales(SalesFilter(aging='overdue'))
        assert row['due_on'] == sale['due_on'] and row['pending_cents'] == 60000
    finally:
        restored.close()
