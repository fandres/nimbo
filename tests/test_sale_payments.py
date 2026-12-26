from datetime import date, timedelta
import pytest
from test_inventory_repository import ctx, balance
from test_customer_returns import setup, put
from mi_negocio.sales import ReceiptInput, SalesFilter
from mi_negocio.money_repository import MoneyRepository
from mi_negocio.storage import StorageError


def pay(sales, sale, amount, key='p', account=1, on=None):
    return sales.add_payment(sale['id'], amount, on or date.today(), account, request_id=key)


def test_abonos_preserve_inventory_and_close_only_remaining_balance(ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    stock=balance(inv,p)
    first=pay(sales,sale,120000)
    assert first['partial'] and not first['received']
    assert first['collected_cents']==120000 and first['pending_cents']==180000
    assert sales.list_sales(SalesFilter(received=False))[0]['received_cents']==120000
    final=sales.confirm_receipt(sale['id'],ReceiptInput(date.today(),2,0))
    assert final['received'] and final['pending_cents']==0
    assert len(sales.payment_history(sale['id']))==2
    assert balance(inv,p)==stock
    moves=MoneyRepository(cat.connection).movements()
    assert sorted((r['account_id'],r['delta']) for r in moves)==[(1,120000),(2,180000)]


def test_commission_and_retention_are_allocated_once_with_exact_rounding(ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    with cat.connection:
        cat.connection.execute('UPDATE sales SET commission_cents=10001, has_withholding=1 WHERE id=?',(sale['id'],))
    for i,value in enumerate((100001,100001,99998)):
        pay(sales,sale,value,str(i))
    history=sales.payment_history(sale['id'])
    assert sum(r['commission_cents'] for r in history)==10001
    assert sum(r['withholding_cents'] for r in history)==7500
    assert all(r['amount_cents']>=r['commission_cents']+r['withholding_cents'] for r in history)
    assert sales.get(sale['id'])['pending_cents']==0


def test_duplicate_stale_and_invalid_abonos_are_atomic(ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    pay(sales,sale,100000)
    pay(sales,sale,100000)
    assert len(sales.payment_history(sale['id']))==1
    with pytest.raises(StorageError):pay(sales,sale,100001)
    with pytest.raises(StorageError):sales.add_payment(sale['id'],10,date.today(),1,request_id='stale',expected_sale=sale)
    for value in (0,-1,200001,True,1.5):
        with pytest.raises((StorageError,ValueError)):pay(sales,sale,value,'bad')
    with pytest.raises(StorageError):pay(sales,sale,10,'future',on=date.today()+timedelta(days=1))
    assert sales.get(sale['id'])['collected_cents']==100000


def test_return_reduces_debt_before_refunding_paid_part(ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    pay(sales,sale,250000)
    ret=put(returns,sale)
    assert ret['credit_cents']==80000 and ret['refund_cents']==30000
    assert sales.get(sale['id'])['pending_cents']==0
    returns.refund(ret['id'],date.today(),1)
    assert MoneyRepository(cat.connection).summary(date.today(),date.today())['net']==220000
    returns.cancel(ret['id'],date.today(),'Corregir')
    state=sales.get(sale['id'])
    assert state['collection_pending_cents']==50000
    assert state['recovery_pending_cents']==30000
    assert state['pending_cents']==80000
    pay(sales,sale,50000,'balance')
    returns.recover(ret['id'],date.today(),1)
    assert sales.get(sale['id'])['pending_cents']==0
    assert MoneyRepository(cat.connection).summary(date.today(),date.today())['net']==300000


def test_cash_and_commission_use_each_payment_date_and_account(ctx):
    from mi_negocio.expenses_repository import ExpensesRepository
    from mi_negocio.expenses import ExpenseFilter
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    first=date.today().replace(day=1)-timedelta(days=1)
    with cat.connection:cat.connection.execute('UPDATE sales SET sold_on=?, commission_cents=15000 WHERE id=?',(str(first),sale['id']))
    pay(sales,sale,100000,'one',1,first)
    pay(sales,sale,200000,'two',2,date.today())
    cash=MoneyRepository(cat.connection)
    assert sum(r['delta'] for r in cash.movements(first,first))==95000
    assert sum(r['delta'] for r in cash.movements(date.today(),date.today()))==190000
    expenses=ExpensesRepository(cat.connection)
    early=expenses.list_movements(ExpenseFilter(start=first,end=first,date_basis='paid',category_key='commission'))
    assert sum(r['amount_cents'] for r in early)==5000 and early[0]['account_id']==1
    now=expenses.list_movements(ExpenseFilter(start=date.today(),end=date.today(),date_basis='paid',category_key='commission'))
    assert sum(r['amount_cents'] for r in now)==10000 and now[0]['account_id']==2


def test_migration_preserves_historical_amounts_and_backup(ctx,tmp_path):
    from pathlib import Path
    from mi_negocio.repository import CatalogRepository
    from mi_negocio.backup_archive import create_backup,unpack_backup
    cat,p,inv,sales,sale,returns=setup(ctx)
    expected=MoneyRepository(cat.connection).movements()
    with cat.connection:
        cat.connection.execute('DROP TABLE sale_payments')
        cat.connection.execute('DROP TABLE sale_payment_terms')
        cat.connection.execute('ALTER TABLE customer_returns DROP COLUMN recovery_debt_cents')
        cat.connection.execute('PRAGMA user_version=34')
    path=Path(cat.connection.execute('PRAGMA database_list').fetchone()[2]);cat.close()
    upgraded=CatalogRepository(path)
    try:
        sr=__import__('mi_negocio.sales_repository',fromlist=['SalesRepository']).SalesRepository(upgraded.connection)
        assert sr.get(sale['id'])['collected_cents']==300000
        assert [(r['delta'],r['date'],r['account_id']) for r in MoneyRepository(upgraded.connection).movements()]==[(r['delta'],r['date'],r['account_id']) for r in expected]
        create_backup(upgraded.connection,tmp_path/'backup.nimbo',{}, password='prueba de respaldo')
        unpack_backup(tmp_path/'backup.nimbo',tmp_path/'restored', password='prueba de respaldo')
    finally:upgraded.close()


def test_payment_correction_preserves_history_and_restores_balance(ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    pay(sales,sale,100000,'one');pay(sales,sale,50000,'two')
    rows=sales.payment_history(sale['id'])
    with pytest.raises(StorageError):sales.cancel_payment(rows[0]['id'],'Error')
    sales.cancel_payment(rows[1]['id'],'Cuenta equivocada')
    assert sales.get(sale['id'])['pending_cents']==200000
    assert sales.payment_history(sale['id'])[1]['cancelled_at']
    assert sum(r['delta'] for r in MoneyRepository(cat.connection).movements())==100000
    sales.cancel_payment(rows[0]['id'],'Corregir venta')
    assert not sales.get(sale['id'])['receipt']
    from mi_negocio.sales import SaleLineInput
    changed=sales.save_detail(sale['id'],invoice_ref='',has_withholding=False,tracking_number='',lines=(SaleLineInput(p.id,1,100000),))
    assert changed['pending_cents']==100000


def test_commission_edit_is_audited_and_locked_after_first_payment(ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    changed=sales.update_commission(sale['id'],15000,expected_sale=sale)
    assert changed['commission_cents']==15000
    assert sales.history(sale['id'])
    with pytest.raises(StorageError):sales.update_commission(sale['id'],10000,expected_sale=sale)
    pay(sales,sale,100000)
    assert sales.payment_history(sale['id'])[0]['commission_cents']==5000
    with pytest.raises(StorageError):sales.update_commission(sale['id'],0)
    with pytest.raises(StorageError):sales.add_payment(sale['id'],100,date.today(),1,request_id='override',commission_total=0)
    assert sales.get(sale['id'])['commission_cents']==15000


def test_partial_sale_analytics_keep_whole_fee_and_report_balance(ctx):
    from mi_negocio.sales_analytics import summarize_sales
    from mi_negocio.ui.sales_report import build_sales_report
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    sales.update_commission(sale['id'],15000)
    pay(sales,sale,100000)
    rows=sales.list_sales(SalesFilter())
    assert summarize_sales(rows,[],[])['commissions']==15000
    html=build_sales_report(rows,[])
    assert 'Recibido parcialmente' in html and 'Abonado:' in html and 'Pendiente:' in html


def test_tiny_installments_do_not_strand_commission_and_retention(ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    with cat.connection:cat.connection.execute('UPDATE sales SET total_cents=40,subtotal_cents=40,commission_cents=39,has_withholding=1 WHERE id=?',(sale['id'],))
    for i in range(40):pay(sales,sale,1,'tiny-'+str(i))
    rows=sales.payment_history(sale['id'])
    assert sum(r['commission_cents'] for r in rows)==39
    assert sum(r['withholding_cents'] for r in rows)==1
    assert sales.get(sale['id'])['pending_cents']==0


def test_return_does_not_prevent_collecting_small_remaining_balance(ctx):
    from mi_negocio.expenses_repository import ExpensesRepository
    from mi_negocio.expenses import ExpenseFilter
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    sales.update_commission(sale['id'],60000)
    pay(sales,sale,210000)
    put(returns,sale)
    assert sales.get(sale['id'])['pending_cents']==10000
    assert sales.payment_quote(sale['id'],10000)['undeducted_commission_cents']==8000
    pay(sales,sale,10000,'balance-after-return')
    final=sales.get(sale['id'])
    assert final['pending_cents']==0 and final['deposit_cents']>=0
    # A fee that could not be deducted remains an expense obligation, never disappears.
    rows=ExpensesRepository(cat.connection).list_movements(ExpenseFilter(category_key='commission'))
    assert sum(r['amount_cents'] for r in rows)==60000


def test_zero_total_legacy_receipt_migrates_without_blocking_database(ctx):
    from pathlib import Path
    from mi_negocio.repository import CatalogRepository
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    with cat.connection:
        cat.connection.execute('UPDATE sales SET total_cents=0,subtotal_cents=0 WHERE id=?',(sale['id'],))
        cat.connection.execute('INSERT INTO receipts VALUES(?,?,?,?)',(sale['id'],str(date.today()),1,0))
        cat.connection.execute('DROP TABLE sale_payments');cat.connection.execute('DROP TABLE sale_payment_terms')
        cat.connection.execute('PRAGMA user_version=34')
    path=Path(cat.connection.execute('PRAGMA database_list').fetchone()[2]);cat.close()
    upgraded=CatalogRepository(path)
    from mi_negocio.sales_repository import SalesRepository
    try:
        row=SalesRepository(upgraded.connection).get(sale['id'])
        assert row['received'] and row['pending_cents']==0
    finally:upgraded.close()


def test_migration_keeps_same_day_return_before_collection_recovery(ctx):
    from pathlib import Path
    from mi_negocio.repository import CatalogRepository
    from mi_negocio.customer_returns import CustomerReturnsRepository
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    ret=put(returns,sale)
    sales.confirm_receipt(sale['id'],ReceiptInput(date.today(),1,0))
    before=returns.cancellation_preview(ret['id'])['recovery_due_cents']
    assert before==80000
    with cat.connection:
        cat.connection.execute('DROP TABLE sale_payments');cat.connection.execute('DROP TABLE sale_payment_terms')
        cat.connection.execute('PRAGMA user_version=34')
    path=Path(cat.connection.execute('PRAGMA database_list').fetchone()[2]);cat.close()
    upgraded=CatalogRepository(path)
    try:assert CustomerReturnsRepository(upgraded.connection).cancellation_preview(ret['id'])['recovery_due_cents']==before
    finally:upgraded.close()


def test_retention_certificate_attributes_each_installment_to_its_year(ctx):
    from mi_negocio.retention_certificates import RetentionCertificatesRepository
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    with cat.connection:cat.connection.execute('UPDATE sales SET sold_on=?,has_withholding=1 WHERE id=?',('2025-12-01',sale['id']))
    pay(sales,sale,100000,'dec',1,date(2025,12,15))
    pay(sales,sale,200000,'jan',2,date(2026,1,15))
    repo=RetentionCertificatesRepository(cat.connection)
    old=repo.list(date(2025,1,1),date(2025,12,31))
    new=repo.list(date(2026,1,1),date(2026,12,31))
    assert sum(g['booked_cents'] for g in old)==2500
    assert sum(g['booked_cents'] for g in new)==5000


def test_sale_period_balances_are_lifetime_but_cash_periods_use_payment_dates(ctx):
    from mi_negocio.ui.sales_report import build_sales_report
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    with cat.connection:cat.connection.execute('UPDATE sales SET sold_on=? WHERE id=?',('2026-01-01',sale['id']))
    pay(sales,sale,100000,'jan',1,date(2026,1,10));pay(sales,sale,200000,'feb',2,date(2026,2,10))
    january=sales.list_sales(SalesFilter(start=date(2026,1,1),end=date(2026,1,31)))
    assert january[0]['received_cents']==300000
    assert sum(r['delta'] for r in MoneyRepository(cat.connection).movements(date(2026,1,1),date(2026,1,31)))==100000
    assert sum(r['delta'] for r in MoneyRepository(cat.connection).movements(date(2026,2,1),date(2026,2,28)))==200000
    assert 'acumulados de estas ventas' in build_sales_report(january,[])


def test_commission_keeps_original_platform_and_explains_payment_method(ctx):
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.expenses_repository import ExpensesRepository
    from mi_negocio.expenses import ExpenseFilter
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    sales.update_commission(sale['id'],10000)
    other=SettingsRepository(cat.connection).list_methods()[1]
    sales.add_payment(sale['id'],100000,date.today(),2,request_id='other-method',method_id=other.id)
    rows=ExpensesRepository(cat.connection).list_movements(ExpenseFilter(category_key='commission',paid=True))
    assert rows[0]['method_id']==sale['method_id']
    assert rows[0]['collection_method_name']==other.name
    assert 'Cobrado mediante: '+other.name in rows[0]['detail']


def test_disabling_sale_edits_does_not_block_payment_during_creation(ctx):
    from mi_negocio.sales import SaleDraft,SaleLineInput
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.sales_repository import SalesRepository
    cat,p,s,inv=ctx
    sales=SalesRepository(cat.connection);sales.set_permission('edit',False)
    method=SettingsRepository(cat.connection).list_methods()[0]
    created=sales.create(SaleDraft(date.today(),'',(SaleLineInput(p.id,1,100000),),method.id,1,customer_name='Nueva'),
        request_id='new-paid-disabled-edit',expected_method=method,receipt=ReceiptInput(date.today(),1,0))
    assert created['received']
    with pytest.raises(StorageError):sales.cancel_payment(sales.payment_history(created['id'])[0]['id'],'No permitido')
