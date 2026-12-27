"""Regresiones de la auditoría de consistencia de la 1.0."""
from datetime import date

import pytest

from mi_negocio.customer_returns import CustomerReturnsRepository
from mi_negocio.fifo_repository import reconstruct_fifo
from mi_negocio.money_repository import MoneyRepository
from mi_negocio.profitability_repository import ProfitabilityRepository
from mi_negocio.purchase_receipts_repository import PurchaseReceiptsRepository
from mi_negocio.purchases_repository import PurchasesRepository
from mi_negocio.sales import SaleLineInput
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.storage import StorageError
from test_customer_returns import put, setup
from test_fifo_repository import valued_buy
from test_inventory_repository import ctx, sell, start


@pytest.mark.parametrize('percentage', ['80', '100'])
def test_no_second_refund_with_recovery_outstanding(ctx, percentage):
    cat, p, _, inv = ctx
    start(inv)
    db = cat.connection
    today = date.today()
    valued_buy(cat, p, 1, 1_000_000, 'a')
    returns = CustomerReturnsRepository(db)
    returns.set_policy(7, percentage)
    sale = sell(cat, p, lines=[SaleLineInput(p.id, 1, 5_000_000)])
    sales = SalesRepository(db)
    sales.add_payment(sale['id'], 5_000_000, today, 1, request_id='paid')
    row = put(returns, sale)
    returns.refund(row['id'], today, 1)
    returns.cancel(row['id'], today, 'Corrección')
    assert returns.get(row['id'])['recovery_due_cents'] == row['refund_cents'] > 0
    money = MoneyRepository(db)
    before = money.summary(today, today)['net']
    assert before == 5_000_000 - row['refund_cents']
    with pytest.raises(StorageError, match='recuper'):
        put(returns, sale, key='new')
    assert len(returns.list()) == 1
    assert reconstruct_fifo(db).available(p.id) == 0
    assert money.summary(today, today)['net'] == before

    returns.recover(row['id'], today, 1)
    correction = put(returns, sale, key='new')
    returns.refund(correction['id'], today, 1)
    assert money.summary(today, today)['net'] == before


def test_outstanding_recovery_blocks_even_preexisting_refund(ctx):
    cat, p, inv, sales, sale, repo = setup(ctx)
    today = date.today()
    first = put(repo, sale)
    repo.refund(first['id'], today, 1)
    pending = put(repo, sale, key='another')
    repo.cancel(first['id'], today, 'Error')
    with pytest.raises(StorageError, match='recuper'):
        repo.refund(pending['id'], today, 1)
    assert not repo.get(pending['id'])['refunded_on']
    assert put(repo, sale, key='another')['id'] == pending['id']
    repo.recover(first['id'], today, 1)
    assert repo.refund(pending['id'], today, 1)['refunded_on'] == str(today)


def test_recovery_does_not_block_another_sale(ctx):
    cat, p, inv, sales, sale, repo = setup(ctx)
    today = date.today()
    first = put(repo, sale)
    repo.refund(first['id'], today, 1)
    repo.cancel(first['id'], today, 'Error')
    other = sell(cat, p, request='other', lines=[SaleLineInput(p.id, 1, 10000)])
    sales.add_payment(other['id'], 10000, today, 1, request_id='paid')
    refund = put(repo, other, key='other')
    assert repo.refund(refund['id'], today, 1)['refunded_on'] == str(today)
    assert sales.get(sale['id'])['recovery_pending_cents'] == 80000


def test_recovery_does_not_block_return_against_unpaid_balance(ctx):
    cat, p, inv, sales, sale, repo = setup(ctx, paid=False)
    today = date.today()
    sales.add_payment(sale['id'], 150000, today, 1, request_id='paid')
    first = put(repo, sale, qty=3)
    repo.refund(first['id'], today, 1)
    repo.cancel(first['id'], today, 'Error')
    assert put(repo, sale, qty=1, key='balance')['refund_cents'] == 0
    assert sales.get(sale['id'])['recovery_pending_cents'] == 90000


def test_recovery_visible_in_return_form_and_filtered_list(ctx, qtbot, monkeypatch):
    from mi_negocio.ui.customer_returns import ReturnDialog, ReturnsDialog
    cat, p, inv, sales, sale, repo = setup(ctx)
    first = put(repo, sale)
    repo.refund(first['id'], date.today(), 1)
    pending = put(repo, sale, key='another')
    repo.cancel(first['id'], date.today(), 'Error')
    listing = ReturnsDialog(repo)
    qtbot.addWidget(listing)
    listing.filter.setCurrentIndex(listing.filter.findData(True))
    listing.table.selectRow(0)
    assert listing.rows[0]['id'] == pending['id']
    assert not listing.refund_button.isEnabled()
    assert 'recuper' in listing.refund_button.toolTip()
    form = ReturnDialog(repo, sale['id'])
    qtbot.addWidget(form)
    form.controls[0][1].setValue(1)
    form.reason.setPlainText('Corrección')
    assert not form.review_recovery.isHidden()
    assert not form.save.isEnabled()
    assert 'recuper' in form.summary.text()

    def resolve(dialog):
        assert dialog.filter.currentData() == 'recovery'
        assert dialog.rows[0]['id'] == first['id']
        repo.recover(first['id'], date.today(), 1)
        dialog.changed.emit()

    monkeypatch.setattr(ReturnsDialog, 'exec', resolve)
    form.review_recovery.click()
    assert form.save.isEnabled()
    assert form.snapshot == repo.preview(sale['id'])
    assert form.review_recovery.isHidden()
    assert form.reason.toPlainText() == 'Corrección' and form.controls[0][1].value() == 1
    listing.refresh()
    listing.table.selectRow(0)
    assert listing.refund_button.isEnabled()


def test_cancelled_return_preserves_fifo_order(ctx):
    cat, p, _, inv = ctx
    start(inv)
    db = cat.connection
    valued_buy(cat, p, 1, 1_000_000, 'a')
    valued_buy(cat, p, 1, 3_000_000, 'b')
    sale = sell(cat, p, lines=[SaleLineInput(p.id, 2, 5_000_000)])
    returns = CustomerReturnsRepository(db)
    profit = ProfitabilityRepository(db)
    today = date.today()

    db.execute('SAVEPOINT control')
    put(returns, sale, qty=1, key='direct')
    control = profit.report(today, today)['known_cost_cents']
    assert control == 1_000_000
    db.execute('ROLLBACK TO control')
    db.execute('RELEASE control')

    row = put(returns, sale, qty=2)
    returns.cancel(row['id'], today, 'Corrección')
    put(returns, sale, qty=1, key='new')
    assert reconstruct_fifo(db).available(p.id) == 1
    assert profit.report(today, today)['known_cost_cents'] == control


def test_reversal_cannot_remove_stock_from_another_lot(ctx):
    cat, p, _, inv = ctx
    start(inv)
    db = cat.connection
    first, receipt = valued_buy(cat, p, 1, 1_000_000, 'a')
    valued_buy(cat, p, 1, 3_000_000, 'b')
    inv.set_adjustments_enabled(True)
    inv.adjust(p.id, 1, 'Conteo', expected_revision=inv.state()['revision'])
    lots = reconstruct_fifo(db).lots[p.id]
    assert not lots[0].free and lots[1].free == [(0, 1)]
    purchases = PurchasesRepository(db)
    purchases.trash.set_enabled(True)
    with pytest.raises(StorageError, match='ajustes'):
        purchases.delete(first['id'], expected_revision=first['revision'])
    before = purchases.get(first['id'])
    with pytest.raises(StorageError, match='ajustes'):
        PurchaseReceiptsRepository(db).reverse(
            receipt['id'], 'Corrección', expected_revision=first['revision'])
    assert purchases.get(first['id']) == before
    assert reconstruct_fifo(db).available(p.id) == 1
    assert reconstruct_fifo(db).lots[p.id][1].free == [(0, 1)]
