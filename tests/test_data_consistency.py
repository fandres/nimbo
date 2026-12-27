"""Controles cruzados sobre el mismo negocio temporal. Importes en centavos."""
from datetime import date

import pytest

from mi_negocio.credit_cards import CreditCardsRepository
from mi_negocio.customer_returns import CustomerReturnsRepository
from mi_negocio.expenses import ExpenseDraft
from mi_negocio.expenses_repository import ExpensesRepository
from mi_negocio.fifo_repository import reconstruct_fifo
from mi_negocio.home_dashboard import home_snapshot
from mi_negocio.inventory_outflows import OutflowsRepository
from mi_negocio.loans_repository import LoansRepository
from mi_negocio.money_repository import MoneyRepository
from mi_negocio.purchases_repository import PurchasesRepository
from mi_negocio.quotes import QuoteDraft, QuotesRepository
from mi_negocio.sales import SaleLineInput, ShippingPaymentInput
from mi_negocio.sales_analytics import summarize_sales
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.storage import StorageError
from test_fifo_repository import valued_buy
from test_inventory_repository import ctx, start, sell
from test_customer_returns import put


def check(ctx, *, stock, sold, pending, flow, result, expenses=0, transit=0):
    cat, p, _, inv = ctx
    db = cat.connection
    today = date.today()
    sales = SalesRepository(db)
    rows = sales.list_sales()
    lines = sales.list_lines([row['id'] for row in rows])
    totals = summarize_sales(rows, lines, [])
    home = home_snapshot(cat, sales, today, include_profit=True)
    goods = next(r for r in inv.rows() if r['id'] == p.id)
    assert goods['available'] == reconstruct_fifo(db).available(p.id) == stock
    assert goods['in_transit'] == transit
    assert goods['sold'] == sum(r['units'] for r in totals['products'])
    assert home['sales_total'] == totals['total'] == sold
    assert home['pending_total'] == totals['pending'] == pending
    assert home['expenses_total'] == ExpensesRepository(db).summary()['total_cents'] == expenses
    assert home['money']['net'] == flow
    assert home['profit_total'] == result
    assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert db.execute('PRAGMA foreign_key_check').fetchall() == []


def test_edit_collect_ship_trash_restore_cancel(ctx):
    cat, p, _, inv = ctx
    db = cat.connection
    start(inv)
    valued_buy(cat, p, 5, 4000, 'lot')
    sales = SalesRepository(db)
    today = date.today()
    sale = sell(cat, p, 2, lines=[SaleLineInput(p.id, 2, 10000)])
    key = sale['id']
    paid = sales.add_payment(key, 10000, today, 1, request_id='half', commission_total=1000)
    check(ctx, stock=3, sold=20000, pending=10000, flow=9500, result=11000, expenses=1000)
    sales.add_products(key, [SaleLineInput(p.id, 1, 10000)], expected_sale=paid)
    sales.register_shipping(key, charged_cents=2000, cost_cents=1500)
    sales.pay_shipping(key, ShippingPaymentInput(today, 1, 'account'))
    check(ctx, stock=2, sold=32000, pending=22000, flow=8000, result=17500, expenses=2500)
    for _ in range(2):
        sales.add_payment(key, 22000, today, 2, method_id=2, request_id='rest')
    snapshot = dict(stock=2, sold=32000, pending=0, flow=29500, result=17500, expenses=2500)
    check(ctx, **snapshot)
    sales.set_permission('delete', True)
    empty = dict(stock=5, sold=0, pending=0, flow=0, result=0)
    sales.delete(key)
    check(ctx, **empty)
    sales.trash.restore(key)
    check(ctx, **snapshot)
    sales.cancel(key, 'Duplicada')
    sales.cancel(key, 'Duplicada')
    check(ctx, **empty)
    sales.delete(key)
    sales.trash.restore(key)
    check(ctx, **empty)


def test_partial_payment_return_refund_correction_and_recovery(ctx):
    cat, p, _, inv = ctx
    start(inv)
    valued_buy(cat, p, 3, 4000, 'lot')
    today = date.today()
    sales = SalesRepository(cat.connection)
    returns = CustomerReturnsRepository(cat.connection)
    sale = sell(cat, p, lines=[SaleLineInput(p.id, 3, 10000)])
    key = sale['id']
    sales.add_payment(key, 25000, today, 1, request_id='paid')
    row = put(returns, sale)
    assert row['refund_cents'] == 3000
    check(ctx, stock=1, sold=22000, pending=0, flow=25000, result=14000)
    returns.refund(row['id'], today, 1)
    check(ctx, stock=1, sold=22000, pending=0, flow=22000, result=14000)
    returns.cancel(row['id'], today, 'Corrección')
    check(ctx, stock=0, sold=30000, pending=8000, flow=22000, result=18000)
    sales.add_payment(key, 5000, today, 1, request_id='balance')
    returns.recover(row['id'], today, 2)
    check(ctx, stock=0, sold=30000, pending=0, flow=30000, result=18000)


@pytest.mark.parametrize('reason', ['personal', 'consumption', 'loss', 'damage'])
def test_purchase_payment_and_withdrawal(ctx, reason):
    cat, p, _, inv = ctx
    start(inv)
    db = cat.connection
    purchase, _ = valued_buy(cat, p, 3, 4000, 'lot')
    purchases = PurchasesRepository(db)
    purchases.trash.set_enabled(True)
    money = MoneyRepository(db)
    today = date.today()
    money.add('purchase_payment', today, 12000, 'Mercancía', 1, request_id='p',
              purchase_id=purchase['id'], purchase_category='merchandise')
    outflows = OutflowsRepository(db)
    out = outflows.create(p.id, 1, today, reason, request_id='out', expected_revision=inv.state()['revision'])
    with pytest.raises(StorageError, match='ventas'):
        purchases.delete(purchase['id'], expected_revision=purchase['revision'])
    check(ctx, stock=2, sold=0, pending=0, flow=-12000, result=0 if reason == 'personal' else -4000)
    outflows.cancel(out['id'], 'Duplicada')
    purchases.delete(purchase['id'], expected_revision=purchase['revision'])
    check(ctx, stock=0, sold=0, pending=0, flow=0, result=0)
    purchases.trash.restore(purchase['id'])
    check(ctx, stock=3, sold=0, pending=0, flow=-12000, result=0)


def test_cash_expense_and_reconciliation(ctx):
    cat, _, _, inv = ctx
    start(inv)
    money = MoneyRepository(cat.connection)
    today = date.today()
    money.set_opening(1, today, 40000)
    expenses = ExpensesRepository(cat.connection)
    expenses.trash.set_enabled(True)
    category = expenses.save_category(None, 'Local')
    row = expenses.save(ExpenseDraft('Luz', 6000, today, category), request_id='luz')
    check(ctx, stock=0, sold=0, pending=0, flow=0, result=-6000, expenses=6000)
    row = expenses.save(ExpenseDraft('Luz', 7000, today, category, today, 1),
                        expense_id=row['id'], expected_revision=row['revision'])
    money.save_reconciliation(money.reconciliation(1, today), 33000, {0}, 'Corte')
    expenses.delete(row['id'], expected_revision=row['revision'])
    assert money.reconciliation(1, today)['history'][0]['status'] == 'Revisar'
    check(ctx, stock=0, sold=0, pending=0, flow=0, result=0)
    expenses.trash.restore(row['id'])
    assert money.reconciliation(1, today)['history'][0]['status'] == 'Conciliado'
    check(ctx, stock=0, sold=0, pending=0, flow=-7000, result=-7000, expenses=7000)
    expenses.cancel(row['id'], row['revision'], 'Duplicado')
    check(ctx, stock=0, sold=0, pending=0, flow=0, result=0)


def test_transfers_debt_and_interest(ctx):
    cat, _, _, inv = ctx
    start(inv)
    db = cat.connection
    today = date.today()
    money = MoneyRepository(db)
    cards = CreditCardsRepository(db)
    cards.set_enabled(True)
    card = cards.save_card('Tarjeta')
    money.set_opening(1, today, 50000)
    money.set_opening(2, today, 50000)
    money.set_opening(card['account_id'], today, -12000)
    money.add('transfer', today, 30000, 'Banco', 1, 2, request_id='transfer')
    loans = LoansRepository(db)
    loan = loans.save_loan('Crédito', today, 20000, request_id='loan')
    payment = loans.pay(loan['id'], today, 2, 4000, 600, request_id='quota')
    cards.charge(card['id'], today, 500, 200, request_id='charges')
    money.add('card_payment', today, 12700, 'Pago', 2, card['account_id'],
              capital_cents=12000, interest_cents=500, fee_cents=200, request_id='card')
    assert cards.debt(card['id'])['total_cents'] == 0
    assert loans.list_loans()[0]['balance_cents'] == 16000
    assert money.summary(today, today)['available'] == 82700
    check(ctx, stock=0, sold=0, pending=0, flow=-17300, result=-1300, expenses=1300)
    loans.cancel_payment(payment['id'], 'Corrección')
    assert loans.list_loans()[0]['balance_cents'] == 20000
    check(ctx, stock=0, sold=0, pending=0, flow=-12700, result=-700, expenses=700)


def test_discounted_quote_vat_partial_and_damaged_returns(ctx):
    cat, p, _, inv = ctx
    db = cat.connection
    start(inv)
    valued_buy(cat, p, 2, 4000, 'lot')
    method = SettingsRepository(db).list_methods()[0]
    quotes = QuotesRepository(db)
    quote = quotes.save(QuoteDraft('Cliente', (SaleLineInput(p.id, 2, 10000),),
                                   discount_bps=1000, vat_enabled=True))
    check(ctx, stock=2, sold=0, pending=0, flow=0, result=0)
    sale = quotes.convert(quote['id'], quote['revision'], method, 1,
                          payment_mode='partial', initial_payment_cents=10000)
    with pytest.raises(StorageError, match='Ya se generó'):
        quotes.convert(quote['id'], quote['revision'], method, 1)
    assert sale['vat_cents'] == 3420
    check(ctx, stock=0, sold=21420, pending=11420, flow=10000, result=10000)
    returns = CustomerReturnsRepository(db)
    available = put(returns, sale)
    assert available['vat_cents'] == 1368 and available['refund_cents'] == 0
    check(ctx, stock=1, sold=12852, pending=2852, flow=10000, result=6800)
    damaged = put(returns, sale, disposition='damaged', key='damaged')
    assert damaged['refund_cents'] == 5716
    returns.refund(damaged['id'], date.today(), 1)
    check(ctx, stock=1, sold=4284, pending=0, flow=4284, result=-400)


def test_failed_restoration_rolls_back_money_and_inventory(ctx):
    cat, p, _, inv = ctx
    start(inv)
    valued_buy(cat, p, 1, 4000, 'lot')
    sales = SalesRepository(cat.connection)
    sales.set_permission('delete', True)
    key = sell(cat, p, lines=[SaleLineInput(p.id, 1, 10000)])['id']
    sales.add_payment(key, 10000, date.today(), 1, request_id='paid')
    sales.delete(key)
    other = sell(cat, p, request='other', lines=[SaleLineInput(p.id, 1, 20000)])
    with pytest.raises(StorageError, match='Stock insuficiente'):
        sales.trash.restore(key)
    assert sales.trash.list()[0]['sale_id'] == key
    check(ctx, stock=0, sold=20000, pending=20000, flow=0, result=16000)
    sales.cancel(other['id'])
    sales.trash.restore(key)
    check(ctx, stock=0, sold=10000, pending=0, flow=10000, result=6000)


def test_restored_sale_preserves_fifo_cost_per_sale(ctx):
    cat, p, _, inv = ctx
    start(inv)
    valued_buy(cat, p, 1, 1_000_000, 'a')
    valued_buy(cat, p, 1, 3_000_000, 'b')
    first = sell(cat, p)
    sales = SalesRepository(cat.connection)
    sales.set_permission('delete', True)
    original = reconstruct_fifo(cat.connection).value(first['id'], p.id)['cost_cents']
    assert original == 1_000_000
    sales.delete(first['id'])
    second = sell(cat, p, request='other')
    sales.trash.restore(first['id'])
    ledger = reconstruct_fifo(cat.connection)
    costs = [ledger.value(row['id'], p.id)['cost_cents'] for row in (first, second)]
    assert costs == [original, 3_000_000]
    assert ledger.available(p.id) == 0
    assert sum(costs) == 4_000_000


def test_repeated_restore_keeps_original_margin_and_return_lot(ctx):
    from mi_negocio.profitability_repository import ProfitabilityRepository
    cat, p, _, inv = ctx
    start(inv)
    db = cat.connection
    valued_buy(cat, p, 1, 4000, 'a')
    valued_buy(cat, p, 2, 7000, 'b')
    sales = SalesRepository(db)
    sales.set_permission('delete', True)
    first = sell(cat, p, lines=[SaleLineInput(p.id, 1, 10000)])
    sales.delete(first['id'])
    other = sell(cat, p, request='other', lines=[SaleLineInput(p.id, 1, 10000)])
    sales.trash.restore(first['id'])
    sales.delete(first['id'])
    sales.trash.restore(first['id'])
    report = ProfitabilityRepository(db).report(date.today(), date.today())
    assert {r['id']: r['margin_cents'] for r in report['rows']} == {first['id']: 6000, other['id']: 3000}
    put(CustomerReturnsRepository(db), sales.get(first['id']))
    next_sale = sell(cat, p, request='third')
    ledger = reconstruct_fifo(db)
    assert ledger.value(next_sale['id'], p.id)['cost_cents'] == 4000
    assert ledger.available(p.id) == 1


def test_restore_after_restock_requires_consent_for_different_cost(ctx):
    cat, p, _, inv = ctx
    start(inv)
    db = cat.connection
    valued_buy(cat, p, 1, 4000, 'a')
    sales = SalesRepository(db)
    sales.set_permission('delete', True)
    first = sell(cat, p)
    sales.delete(first['id'])
    other = sell(cat, p, request='other')
    valued_buy(cat, p, 1, 7000, 'b')
    with pytest.raises(StorageError, match='costo') as warning:
        sales.trash.restore(first['id'])
    assert sales.trash.list()[0]['sale_id'] == first['id']
    assert reconstruct_fifo(db).available(p.id) == 1
    assert warning.value.changes == ((p.name, 4000, 7000),)
    sales.trash.restore(first['id'], confirmed_costs=warning.value.confirmation)
    ledger = reconstruct_fifo(db)
    assert ledger.value(first['id'], p.id)['cost_cents'] == 7000
    assert ledger.value(other['id'], p.id)['cost_cents'] == 4000
    assert ledger.available(p.id) == 0


def test_restoring_sale_when_original_receipt_was_reversed(ctx):
    from mi_negocio.purchase_receipts_repository import PurchaseReceiptsRepository
    cat, p, _, inv = ctx
    start(inv)
    db = cat.connection
    purchase, receipt = valued_buy(cat, p, 1, 4000, 'a')
    valued_buy(cat, p, 1, 7000, 'b')
    sales = SalesRepository(db)
    sales.set_permission('delete', True)
    first = sell(cat, p)
    sales.delete(first['id'])
    PurchaseReceiptsRepository(db).reverse(receipt['id'], 'Error', expected_revision=purchase['revision'])
    with pytest.raises(StorageError, match='costo') as warning:
        sales.trash.restore(first['id'])
    sales.trash.restore(first['id'], confirmed_costs=warning.value.confirmation)
    ledger = reconstruct_fifo(db)
    assert ledger.value(first['id'], p.id)['cost_cents'] == 7000
    assert ledger.available(p.id) == 0


def test_undo_cost_warning_can_be_declined_or_confirmed(ctx, qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox, QWidget
    from mi_negocio.ui.sale_trash import UndoOperation
    cat, p, _, inv = ctx
    start(inv)
    valued_buy(cat, p, 1, 4000, 'a')
    sales = SalesRepository(cat.connection)
    sales.set_permission('delete', True)
    first = sell(cat, p)
    sales.delete(first['id'])
    sell(cat, p, request='other')
    valued_buy(cat, p, 1, 7000, 'b')
    page = QWidget()
    qtbot.addWidget(page)
    refreshed = []
    undo = UndoOperation(page, sales.trash, 'Venta', lambda: refreshed.append(True))
    answers = iter([QMessageBox.No, QMessageBox.Yes])

    def decide(parent, title, message, buttons, default):
        assert default == QMessageBox.No
        assert p.name in message and '40,00' in message and '70,00' in message
        return next(answers)

    monkeypatch.setattr(QMessageBox, 'question', decide)
    assert not undo.restore(first['id'])
    assert not refreshed and len(sales.trash.list()) == 1
    assert undo.restore(first['id'])
    assert refreshed == [True] and not sales.trash.list()


def test_restore_mixed_products_rechecks_changed_cost_before_commit(ctx):
    from mi_negocio.catalog import ProductInput, validate_product
    from mi_negocio.sale_trash import RestoreCostChange
    cat, p, _, inv = ctx
    extra = cat.create(validate_product(ProductInput('002', 'Accesorio', 'product', '80')))
    start(inv)
    db = cat.connection
    valued_buy(cat, p, 1, 4000, 'a')
    valued_buy(cat, p, 1, 7000, 'b')
    valued_buy(cat, extra, 1, 1000, 'c')
    sales = SalesRepository(db)
    sales.set_permission('delete', True)
    lines = [SaleLineInput(p.id, 1, 10000), SaleLineInput(extra.id, 1, 5000)]
    first = sell(cat, p, lines=lines)
    sales.add_payment(first['id'], 15000, date.today(), 1, request_id='payment')
    sales.delete(first['id'])
    second = sell(cat, p, request='other', lines=lines)
    valued_buy(cat, extra, 1, 2000, 'd')
    with pytest.raises(RestoreCostChange) as initial:
        sales.trash.restore(first['id'])
    assert initial.value.changes == ((extra.name, 1000, 2000),)
    sell(cat, extra, request='replacement')
    valued_buy(cat, extra, 1, 3000, 'e')
    with pytest.raises(RestoreCostChange) as revised:
        sales.trash.restore(first['id'], confirmed_costs=initial.value.confirmation)
    assert revised.value.changes == ((extra.name, 1000, 3000),)
    money = MoneyRepository(db)
    assert money.summary(date.today(), date.today())['net'] == 0
    assert len(sales.trash.list()) == 1
    sales.trash.restore(first['id'], confirmed_costs=revised.value.confirmation)
    ledger = reconstruct_fifo(db)
    for product, costs in [(p, [4000, 7000]), (extra, [3000, 1000])]:
        assert [ledger.value(row['id'], product.id)['cost_cents'] for row in (first, second)] == costs
        assert ledger.available(product.id) == 0
    assert money.summary(date.today(), date.today())['net'] == 15000
    assert not db.execute('PRAGMA foreign_key_check').fetchall()
