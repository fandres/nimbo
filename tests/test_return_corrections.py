from datetime import date,timedelta
import pytest
from test_inventory_repository import ctx,balance,sell
from test_fifo_repository import valued_buy
from test_customer_returns import setup,put
from mi_negocio.sales import ReceiptInput,SalesFilter
from mi_negocio.money_repository import MoneyRepository
from mi_negocio.profitability_repository import ProfitabilityRepository
from mi_negocio.storage import StorageError


def test_cancel_unpaid_restores_stock_debt_and_quantity_once(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx,paid=False);ret=put(repo,sale)
    repo.cancel(ret['id'],date.today(),'Error de producto')
    repo.cancel(ret['id'],date.today(),'Error de producto')
    assert balance(inv,p)==2
    assert sales.get(sale['id'])['pending_cents']==300000
    assert repo.preview(sale['id'])['lines'][0]['remaining']==3
    assert repo.get(ret['id'])['cancellation_reason']=='Error de producto'
    assert repo.get(ret['id'])['recovery_due_cents']==0
    assert not MoneyRepository(cat.connection).movements()
    report=ProfitabilityRepository(cat.connection).report(date.today(),date.today())
    assert report['income_cents']==300000 and report['known_cost_cents']==30000


def test_paid_refund_cancellation_requires_actual_recovery(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx);ret=put(repo,sale);repo.refund(ret['id'],date.today(),1)
    money=MoneyRepository(cat.connection)
    repo.cancel(ret['id'],date.today(),'Error')
    assert money.summary(date.today(),date.today())['net']==220000
    assert repo.get(ret['id'])['recovery_due_cents']==80000
    assert sales.get(sale['id'])['pending_cents']==80000
    assert sales.list_sales(SalesFilter(received=False))[0]['pending_cents']==80000
    repo.recover(ret['id'],date.today(),1);repo.recover(ret['id'],date.today(),1)
    assert money.summary(date.today(),date.today())['net']==300000
    assert sales.get(sale['id'])['pending_cents']==0
    assert sales.list_sales(SalesFilter(received=False))==[]


def test_cancel_refund_not_paid_does_not_create_recovery(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx);ret=put(repo,sale)
    repo.cancel(ret['id'],date.today(),'Error')
    assert repo.get(ret['id'])['recovery_due_cents']==0
    with pytest.raises(StorageError):repo.refund(ret['id'],date.today(),1)
    with pytest.raises(StorageError):repo.recover(ret['id'],date.today(),1)
    assert MoneyRepository(cat.connection).summary(date.today(),date.today())['net']==300000


def test_reduced_receipt_before_cancellation_creates_recovery(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx,paid=False);ret=put(repo,sale)
    sales.confirm_receipt(sale['id'],ReceiptInput(date.today(),1,0))
    repo.cancel(ret['id'],date.today(),'Error')
    assert sales.get(sale['id'])['pending_cents']==80000
    assert MoneyRepository(cat.connection).summary(date.today(),date.today())['net']==220000
    repo.recover(ret['id'],date.today(),2)
    assert MoneyRepository(cat.connection).summary(date.today(),date.today())['net']==300000


def test_cannot_cancel_exact_returned_lot_when_resold_even_with_other_stock(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx);ret=put(repo,sale)
    sell(cat,p,1,'resold');valued_buy(cat,p,10,20000,'other')
    with pytest.raises(StorageError,match='vendidas|utilizadas|disponibles'):repo.cancel(ret['id'],date.today(),'Error')
    assert not repo.get(ret['id'])['cancelled_at']
    assert balance(inv,p)==12


def test_damaged_return_cancellation_does_not_change_stock(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx);ret=put(repo,sale,1,'damaged')
    repo.cancel(ret['id'],date.today(),'Error')
    assert balance(inv,p)==2
    assert ProfitabilityRepository(cat.connection).report(date.today(),date.today())['known_cost_cents']==30000


def test_invalid_reason_dates_and_stale_confirmation_are_atomic(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx);ret=put(repo,sale)
    for on,reason in [(date.today(),' '),(date.today()+timedelta(days=1),'x'),(date.today()-timedelta(days=1),'x')]:
        with pytest.raises(StorageError):repo.cancel(ret['id'],on,reason)
    expected=repo.cancellation_preview(ret['id'])
    repo.refund(ret['id'],date.today(),1)
    with pytest.raises(StorageError):repo.cancel(ret['id'],date.today(),'Error',expected=expected)
    assert balance(inv,p)==3 and not repo.get(ret['id'])['cancelled_at']


def test_cancel_middle_return_then_complete_preserves_vat_cents(ctx):
    from decimal import Decimal
    from test_inventory_repository import start
    from mi_negocio.customer_returns import CustomerReturnsRepository
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.sales_repository import SalesRepository
    from mi_negocio.sales import SaleDraft,SaleLineInput
    cat,p,s,inv=ctx;start(inv);valued_buy(cat,p,3,10,'lot')
    repo=CustomerReturnsRepository(cat.connection);repo.set_policy(7,'100')
    m=SettingsRepository(cat.connection).list_methods()[0];sales=SalesRepository(cat.connection)
    sale=sales.create(SaleDraft(date.today(),'',(SaleLineInput(p.id,3,101),),m.id,1,customer_name='C',vat_enabled=True,vat_rate=Decimal('19')),request_id='s',expected_method=m)
    a=put(repo,sale);b=put(repo,sale,key='b');c=put(repo,sale,key='c')
    repo.cancel(b['id'],date.today(),'Corregir')
    d=put(repo,sale,key='d')
    assert sum(r['credit_cents'] for r in (a,c,d))==361
    assert sum(r['vat_cents'] for r in (a,c,d))==58
    assert balance(inv,p)==3 and sales.get(sale['id'])['pending_cents']==0


def test_cancellation_reverses_profitability_on_its_date(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx,paid=False)
    yesterday=date.today()-timedelta(days=1)
    with cat.connection:cat.connection.execute('UPDATE sales SET sold_on=? WHERE id=?',(str(yesterday),sale['id']))
    ret=put(repo,sale,day=yesterday)
    repo.cancel(ret['id'],date.today(),'Corregir')
    report=ProfitabilityRepository(cat.connection)
    old=report.report(yesterday,yesterday);now=report.report(date.today(),date.today())
    assert old['income_cents']==220000 and old['known_cost_cents']==20000
    assert now['income_cents']==80000 and now['known_cost_cents']==10000


def test_correction_recovery_backup_and_validation(ctx,tmp_path):
    from mi_negocio.backup_archive import create_backup,unpack_backup
    from mi_negocio.repository import CatalogRepository
    from mi_negocio.customer_returns import CustomerReturnsRepository
    cat,p,inv,sales,sale,repo=setup(ctx);ret=put(repo,sale);repo.refund(ret['id'],date.today(),1)
    repo.cancel(ret['id'],date.today(),'Corregir')
    for on,account in [(date.today()+timedelta(days=1),1),(date.today()-timedelta(days=1),1),(date.today(),-1)]:
        with pytest.raises(StorageError):repo.recover(ret['id'],on,account)
    assert repo.get(ret['id'])['recovered_on'] is None
    repo.recover(ret['id'],date.today(),1)
    create_backup(cat.connection,tmp_path/'correction.nimbo',{}, password='prueba de respaldo')
    unpack_backup(tmp_path/'correction.nimbo',tmp_path/'restored', password='prueba de respaldo')
    restored=CatalogRepository(tmp_path/'restored/catalog.sqlite3')
    try:
        row=CustomerReturnsRepository(restored.connection).get(ret['id'])
        assert row['recovered_on']==str(date.today()) and row['recovery_due_cents']==80000
        assert MoneyRepository(restored.connection).summary(date.today(),date.today())['net']==300000
        assert restored.connection.execute('PRAGMA foreign_key_check').fetchall()==[]
    finally:restored.close()


def test_schema32_upgrade_preserves_original_return(ctx,tmp_path):
    from mi_negocio.repository import CatalogRepository
    from mi_negocio.customer_returns import CustomerReturnsRepository
    cat,p,inv,sales,sale,repo=setup(ctx);ret=put(repo,sale)
    for name in ('cancelled_at','cancelled_on','cancellation_reason','recovery_due_cents','recovered_on','recovery_account_id'):
        cat.connection.execute('ALTER TABLE customer_returns DROP COLUMN '+name)
    cat.connection.execute('PRAGMA user_version=32');cat.connection.commit()
    path=cat.connection.execute('PRAGMA database_list').fetchone()[2];cat.close()
    from pathlib import Path
    upgraded=CatalogRepository(Path(path))
    try:
        row=CustomerReturnsRepository(upgraded.connection).get(ret['id'])
        assert row['credit_cents']==80000 and row['cancelled_at'] is None
        assert row['recovery_due_cents']==0
        assert upgraded.connection.execute('PRAGMA user_version').fetchone()[0] == 50
    finally:upgraded.close()


def test_small_percentage_never_creates_negative_refund_after_cancellation(ctx):
    from test_inventory_repository import start
    from mi_negocio.customer_returns import CustomerReturnsRepository
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.sales_repository import SalesRepository
    from mi_negocio.sales import SaleDraft,SaleLineInput
    cat,p,s,inv=ctx;start(inv);valued_buy(cat,p,100,1,'lot')
    repo=CustomerReturnsRepository(cat.connection);repo.set_policy(7,'1')
    m=SettingsRepository(cat.connection).list_methods()[0];sales=SalesRepository(cat.connection)
    sale=sales.create(SaleDraft(date.today(),'',(SaleLineInput(p.id,100,1),),m.id,1,customer_name='C'),request_id='s',expected_method=m)
    first=put(repo,sale,99);last=put(repo,sale,key='last')
    repo.cancel(first['id'],date.today(),'Corregir')
    new=put(repo,sale,key='new')
    assert new['credit_cents']>=0 and new['vat_cents']>=0
    final=put(repo,sale,98,key='final')
    assert last['credit_cents']+new['credit_cents']+final['credit_cents']==1
