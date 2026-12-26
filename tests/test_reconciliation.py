from datetime import date, timedelta

import pytest

from mi_negocio.catalog import ValidationError
from mi_negocio.money_repository import MoneyRepository
from mi_negocio.repository import CatalogRepository
from mi_negocio.storage import StorageError

START = date(2024, 1, 1)
END = date(2024, 1, 31)


@pytest.fixture
def money(tmp_path):
    catalog = CatalogRepository(tmp_path / 'db')
    try:
        yield MoneyRepository(catalog.connection)
    finally:
        catalog.close()


def test_bank_cutoff_counts_transfers_and_excludes_earlier_and_later_money(money):
    money.set_opening(2, START, 10000)
    money.add('contribution', START - timedelta(days=1), 900, 'Anterior', None, 2, request_id='a')
    money.add('transfer', START, 1000, 'De caja', 1, 2, request_id='b')
    money.add('withdrawal', END, 200, 'Retiro', 2, request_id='c')
    money.add('withdrawal', END + timedelta(days=1), 500, 'Posterior', 2, request_id='d')
    view = money.reconciliation(2, END)
    assert view['balance'] == 10800
    assert sorted(r['delta'] for r in view['rows']) == [-200, 1000]
    money.save_reconciliation(view, 10800, {0}, 'Falta verificar un movimiento')
    resumed = money.reconciliation(2, END)
    assert resumed['checked'] == {0}
    assert resumed['history'][0]['status'] == 'Pendiente'
    assert resumed['note'] == 'Falta verificar un movimiento'
    money.save_reconciliation(resumed, 10800, {0, 1}, '')
    later = money.reconciliation(2, END + timedelta(days=1))
    assert later['actual'] is None
    assert sorted(later['rows'][i]['delta'] for i in later['checked']) == [-200, 1000]
    assert [x['status'] for x in later['history']] == ['Conciliado', 'Pendiente']


def test_cash_difference_is_not_an_adjustment_and_survives_reopening(money, tmp_path):
    money.set_opening(1, START, 5000)
    money.save_reconciliation(money.reconciliation(1, END), 4850, set(), 'Recontar')
    other = CatalogRepository(tmp_path / 'db')
    try:
        view = MoneyRepository(other.connection).reconciliation(1, END)
        assert view['actual'] == 4850
        assert view['balance'] == 5000
        assert view['history'][0]['difference'] == -150
        assert view['history'][0]['status'] == 'Pendiente'
        assert not money.movements()
    finally:
        other.close()


def test_backdated_changes_invalidate_saved_review_and_stale_form(money):
    money.set_opening(1, START, 0)
    entry = money.add('contribution', START, 100, 'Caja', None, 1, request_id='one')
    money.save_reconciliation(money.reconciliation(1, END), 100, {0}, '')
    view = money.reconciliation(1, END)
    money.cancel(entry['id'], 'Corrección')
    money.add('contribution', START, 100, 'Caja', None, 1, request_id='two')
    with pytest.raises(StorageError):
        money.save_reconciliation(view, 100, {0}, '')
    changed = money.reconciliation(1, END)
    assert changed['history'][0]['status'] == 'Revisar'
    assert not changed['checked']
    money.save_reconciliation(changed, 100, {0}, 'Corregido')
    money.set_opening(1, START, 30, expected_revision=1)
    assert money.reconciliation(1, END)['history'][0]['status'] == 'Revisar'


def test_requires_valid_account_opening_cutoff_and_explicit_amount(money):
    from mi_negocio.credit_cards import CreditCardsRepository
    cards = CreditCardsRepository(money.connection)
    cards.set_enabled(True)
    card = cards.save_card('Visa')
    money.set_opening(card['account_id'], START, -500)
    for account in (1, -1, card['account_id']):
        with pytest.raises(StorageError):
            money.reconciliation(account, END)
    money.set_opening(2, START, -500)
    with pytest.raises(StorageError):
        money.reconciliation(2, START - timedelta(days=1))
    with pytest.raises(ValidationError):
        money.reconciliation(2, date.today() + timedelta(days=1))
    view = money.reconciliation(2, END)
    for value in (None, True, 0.5):
        with pytest.raises(StorageError):
            money.save_reconciliation(view, value, set(), '')
    with pytest.raises(StorageError):
        money.save_reconciliation(view, -500, {1}, '')
    money.save_reconciliation(view, -500, set(), '')
    assert money.reconciliation(2, END)['history'][0]['status'] == 'Conciliado'
    with pytest.raises(StorageError):
        money.save_reconciliation(view, 0, set(), 'Otra ventana')


def test_money_page_reconcile_bank_and_resume(qtbot, money):
    from PySide6.QtCore import Qt
    from mi_negocio.ui.money_page import MoneyPage
    money.set_opening(2, START, 10000)
    money.add('withdrawal', END, 200, 'Caja', 2, request_id='a')
    page = MoneyPage(money)
    qtbot.addWidget(page)
    page.tabs.setCurrentIndex(2)
    page.show()
    assert not page.reconcile_button.isEnabled()
    page.accounts_table.selectRow(0)
    assert not page.reconcile_button.isEnabled()
    page.accounts_table.selectRow(1)
    page.reconcile_button.click()
    dialog = page.dialog
    qtbot.addWidget(dialog)
    assert not dialog.save_button.isEnabled()
    dialog.actual.setText('97,50')
    assert '0,50' in dialog.difference.text()
    dialog.table.item(0, 0).setCheckState(Qt.Checked)
    dialog.save_button.click()
    assert money.reconciliation(2, date.today())['history'][0]['status'] == 'Pendiente'
    page.accounts_table.selectRow(1)
    page.reconcile_button.click()
    second = page.dialog
    qtbot.addWidget(second)
    assert second.table.item(0, 0).checkState() == Qt.Checked
    second.actual.setText('98')
    second.save_button.click()
    assert money.reconciliation(2, date.today())['history'][0]['status'] == 'Conciliado'


def test_account_shows_latest_saved_cutoff_and_warns_after_cancellation(qtbot, money):
    from mi_negocio.ui.money_page import MoneyPage
    money.set_opening(1, START, 0)
    entry = money.add('contribution', START, 100, 'Caja', None, 1, request_id='one')
    money.save_reconciliation(money.reconciliation(1, END), 100, {0}, '')
    page = MoneyPage(money)
    qtbot.addWidget(page)
    page.accounts_table.selectRow(0)
    assert '31/01/2024' in page.review_status.text()
    assert 'Conciliado' in page.review_status.text()
    money.cancel(entry['id'], 'Error')
    page.refresh()
    assert 'Revisar' in page.review_status.text()
    page.accounts_table.clearSelection()
    assert '31/01/2024' not in page.review_status.text()


def test_cash_count_cannot_be_negative(money):
    money.set_opening(1, START, 0)
    with pytest.raises(StorageError):
        money.save_reconciliation(money.reconciliation(1, END), -1, set(), '')


def test_small_window_shows_complete_account_headings_and_cutoff_switch(qtbot, money):
    from PySide6.QtCore import QDate
    from mi_negocio.ui.money_page import MoneyPage
    from mi_negocio.ui.style import STYLE
    money.set_opening(2, START, 10000)
    money.add('withdrawal', END, 100, 'Salida', 2, request_id='entry')
    money.save_reconciliation(money.reconciliation(2, START), 10000, set(), 'Inicio')
    page = MoneyPage(money)
    qtbot.addWidget(page)
    page.setStyleSheet(STYLE)
    page.resize(1040, 710)
    page.tabs.setCurrentIndex(2)
    page.show()
    grid = page.accounts_table
    grid.selectRow(1)
    for column in range(grid.columnCount()):
        metrics = grid.horizontalHeader().fontMetrics()
        for line in grid.horizontalHeaderItem(column).text().splitlines():
            assert metrics.horizontalAdvance(line) + 20 <= grid.columnWidth(column)
    page.reconcile_button.click()
    dialog = page.dialog
    qtbot.addWidget(dialog)
    assert dialog.table.rowCount() == 1
    dialog.cutoff.setDate(QDate(2024, 1, 1))
    assert dialog.table.rowCount() == 0
    assert dialog.comment.text() == 'Inicio'
    assert dialog.actual.text() == '100,00'
    dialog.cutoff.setDate(QDate(2024, 1, 31))
    assert dialog.table.rowCount() == 1
    assert not dialog.actual.text()
    dialog.mark_all.click()
    dialog.pending_only.click()
    assert dialog.table.isRowHidden(0)
    dialog.actual.setText('99')
    dialog.save_button.click()
    assert money.reconciliation(2, END)['history'][0]['status'] == 'Conciliado'


def test_reconciliation_counts_each_installment_net_of_fees_and_retention(tmp_path):
    from decimal import Decimal
    from mi_negocio.catalog import ProductInput, validate_product
    from mi_negocio.sales import SaleDraft, SaleLineInput
    from mi_negocio.sales_repository import SalesRepository
    from mi_negocio.settings_repository import SettingsRepository
    catalog = CatalogRepository(tmp_path / 'db')
    try:
        money = MoneyRepository(catalog.connection)
        money.set_opening(1, START, 0)
        product = catalog.create(validate_product(ProductInput('A','Resma','product','100')))
        sales = SalesRepository(catalog.connection)
        sale = sales.create(SaleDraft(START, 'F1', (SaleLineInput(product.id, 1, 10000),), 1, 1,
                                      customer_name='Cliente', has_withholding=True, customer_email='cliente@example.test',
                                      commission_override=(Decimal('5'), 0)), request_id='sale',
                            expected_method=SettingsRepository(catalog.connection).list_methods()[0])
        for key in ('first', 'second'):
            sales.add_payment(sale['id'], 5000, END, 1, request_id=key)
        view = money.reconciliation(1, END)
        assert view['balance'] == 9250
        assert [r['delta'] for r in view['rows']] == [4625, 4625]
        assert len({r['payment_id'] for r in view['rows']}) == 2
        money.save_reconciliation(view, 9250, {1}, 'Falta el primer abono')
        assert money.reconciliation(1, END)['checked'] == {1}
    finally:
        catalog.close()


def test_portable_backup_keeps_review_and_unchecked_items(money, tmp_path):
    from mi_negocio.backup_archive import create_backup, unpack_backup
    money.set_opening(1, START, 0)
    money.add('contribution', END, 1000, 'Aporte', None, 1, request_id='one')
    money.save_reconciliation(money.reconciliation(1, END), 900, set(), 'Por revisar')
    create_backup(money.connection, tmp_path/'backup.nimbo', {}, password='prueba de respaldo')
    unpack_backup(tmp_path/'backup.nimbo', tmp_path/'out', password='prueba de respaldo')
    copy = CatalogRepository(tmp_path/'out'/'catalog.sqlite3')
    try:
        view = MoneyRepository(copy.connection).reconciliation(1, END)
        assert view['history'][0]['status'] == 'Pendiente'
        assert view['note'] == 'Por revisar'
        assert not view['checked']
        assert view['balance'] == 1000 and view['actual'] == 900
    finally:
        copy.close()
