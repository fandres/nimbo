from datetime import date, timedelta
import pytest
from test_inventory_repository import ctx, start, sell, balance
from test_fifo_repository import valued_buy
from mi_negocio.customer_returns import CustomerReturnsRepository
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.sales import ReceiptInput, SaleDraft, SaleLineInput
from mi_negocio.money_repository import MoneyRepository
from mi_negocio.fifo_repository import reconstruct_fifo
from mi_negocio.profitability_repository import ProfitabilityRepository
from mi_negocio.storage import StorageError


def setup(ctx, paid=True):
    cat,p,s,inv=ctx;start(inv);valued_buy(cat,p,5,10000,'lot')
    sales=SalesRepository(cat.connection)
    method=SettingsRepository(cat.connection).list_methods()[0]
    sale=sales.create(SaleDraft(date.today(),'',(SaleLineInput(p.id,3,100000),),method.id,1,customer_name='Cliente'),request_id='sale',expected_method=method)
    if paid:sales.confirm_receipt(sale['id'],ReceiptInput(date.today(),1,0))
    return cat,p,inv,sales,sales.get(sale['id']),CustomerReturnsRepository(cat.connection)


def put(repo,sale,qty=1,disposition='available',key='r',day=None):
    return repo.create(sale['id'],[(sale['lines'][0]['id'],qty,disposition)],day or date.today(),'No lo necesita',request_id=key)


def test_partial_restock_refund_once_and_sale_guards(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx)
    before=MoneyRepository(cat.connection).summary(date.today(),date.today())['net']
    row=put(repo,sale)
    with pytest.raises(StorageError, match='devoluciones'):
        sales.add_products(sale['id'], (SaleLineInput(p.id, 1, 100000),), expected_sale=sales.get(sale['id']))
    assert balance(inv,p)==3
    assert row['credit_cents']==80000 and row['refund_cents']==80000
    assert row['refunded_on'] is None
    assert MoneyRepository(cat.connection).summary(date.today(),date.today())['net']==before
    assert put(repo,sale)['id']==row['id']
    repo.refund(row['id'],date.today(),1)
    repo.refund(row['id'],date.today(),1)
    assert MoneyRepository(cat.connection).summary(date.today(),date.today())['net']==before-80000
    assert reconstruct_fifo(cat.connection).value(('customer-return',row['lines'][0]['id']),p.id)['cost_cents']==10000
    for action in (lambda:sales.cancel(sale['id']),lambda:sales.delete(sale['id']),lambda:sales.save_detail(sale['id'],invoice_ref='',has_withholding=False,tracking_number='',lines=[SaleLineInput(p.id,1,100000)])):
        with pytest.raises(StorageError):action()
    assert balance(inv,p)==3


def test_policy_snapshot_dates_and_excess(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx)
    repo.set_policy(3,'50')
    assert repo.policy()['days']==3
    assert repo.preview(sale['id'])['percent']=='80'
    row=put(repo,sale,2)
    assert row['credit_cents']==160000
    for qty in (0,-1,2,True):
        with pytest.raises(StorageError):put(repo,sale,qty,key='bad')
    with pytest.raises(StorageError):put(repo,sale,key='bad',day=date.today()+timedelta(days=1))
    with cat.connection:cat.connection.execute('UPDATE sales SET sold_on=? WHERE id=?',((date.today()-timedelta(days=8)).isoformat(),sale['id']))
    with pytest.raises(StorageError,match='plazo'):put(repo,sale,key='late')
    assert len(repo.list(sale['id']))==1


def test_pending_credit_and_later_paid_return_do_not_rewrite_receipt(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx,paid=False)
    row=put(repo,sale)
    assert row['refund_cents']==0
    assert sales.get(sale['id'])['pending_cents']==220000
    sales.confirm_receipt(sale['id'],ReceiptInput(date.today(),1,0))
    money=MoneyRepository(cat.connection)
    assert money.summary(date.today(),date.today())['net']==220000
    row2=put(repo,sale,key='r2')
    assert row2['refund_cents']==80000
    repo.refund(row2['id'],date.today(),1)
    assert money.summary(date.today(),date.today())['net']==140000
    assert sales.list_sales()[0]['total_cents']==140000


def test_damaged_does_not_restock_and_profitability_uses_return_date(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx)
    put(repo,sale,1,'damaged');put(repo,sale,1,'available','r2')
    assert balance(inv,p)==3
    report=ProfitabilityRepository(cat.connection).report(date.today(),date.today())
    assert report['income_cents']==140000
    assert report['known_cost_cents']==20000
    assert report['margin_cents']==120000
    assert len(report['returns'])==2


def test_policy_validation_and_legacy_adoption(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx)
    for days,percent in [(0,'80'),(True,'80'),(7,'-1'),(7,'101'),(7,'NaN')]:
        with pytest.raises(StorageError):repo.set_policy(days,percent)
    with cat.connection:cat.connection.execute('DELETE FROM sale_return_policies WHERE sale_id=?',(sale['id'],))
    with pytest.raises(StorageError,match='política'):put(repo,sale)
    repo.adopt_policy(sale['id']);repo.set_policy(10,'50')
    assert repo.preview(sale['id'])['percent']=='80'


def test_rounding_full_return_equals_percentage_and_stale_snapshot(ctx):
    cat,p,s,inv=ctx;start(inv);valued_buy(cat,p,3,100,'lot')
    settings=SettingsRepository(cat.connection);method=settings.list_methods()[0];sales=SalesRepository(cat.connection)
    sale=sales.create(SaleDraft(date.today(),'',(SaleLineInput(p.id,3,101),),method.id,1,customer_name='C'),request_id='s',expected_method=method)
    repo=CustomerReturnsRepository(cat.connection);snapshot=repo.preview(sale['id'])
    a=put(repo,sale);b=put(repo,sale,key='b');c=put(repo,sale,key='c')
    assert sum(r['credit_cents'] for r in [a,b,c])==242
    assert balance(inv,p)==3
    with pytest.raises(StorageError):repo.create(sale['id'],[(sale['lines'][0]['id'],1,'available')],date.today(),'x',request_id='d',expected=snapshot)


def test_vat_full_refund_boundary_and_period_cost(ctx):
    from decimal import Decimal
    cat,p,s,inv=ctx;start(inv);valued_buy(cat,p,3,10000,'lot')
    repo=CustomerReturnsRepository(cat.connection);repo.set_policy(7,'100')
    settings=SettingsRepository(cat.connection);m=settings.list_methods()[0];sales=SalesRepository(cat.connection)
    sold=date.today()-timedelta(days=7)
    sale=sales.create(SaleDraft(sold,'IVA',(SaleLineInput(p.id,3,101),),m.id,1,customer_name='C',vat_enabled=True,vat_rate=Decimal('19')),request_id='vat',expected_method=m)
    a=put(repo,sale);b=put(repo,sale,key='b');c=put(repo,sale,key='c')
    assert sum(r['credit_cents'] for r in [a,b,c])==361
    assert sum(r['vat_cents'] for r in [a,b,c])==58
    assert sales.get(sale['id'])['pending_cents']==0
    old=ProfitabilityRepository(cat.connection).report(sold,sold)
    today=ProfitabilityRepository(cat.connection).report(date.today(),date.today())
    assert old['income_cents']==303 and old['known_cost_cents']==30000
    assert today['income_cents']==-303 and today['known_cost_cents']==-30000


def test_failure_rolls_back_and_refund_dates_accounts(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx)
    with cat.connection:cat.connection.execute("CREATE TRIGGER no_returns BEFORE INSERT ON inventory_movements BEGIN SELECT RAISE(ABORT,'fail'); END")
    with pytest.raises(StorageError):put(repo,sale)
    assert repo.list()==[] and balance(inv,p)==2
    with cat.connection:cat.connection.execute('DROP TRIGGER no_returns')
    row=put(repo,sale)
    for on,account in [(date.today()+timedelta(days=1),1),(date.today()-timedelta(days=1),1),(date.today(),-1),(date.today(),None)]:
        with pytest.raises(StorageError):repo.refund(row['id'],on,account)
    assert repo.get(row['id'])['refunded_on'] is None
    with pytest.raises(StorageError):put(repo,sale,2)
    assert len(repo.list())==1


def test_returns_backup_and_original_receipt_guard(ctx,tmp_path):
    from mi_negocio.backup_archive import create_backup,unpack_backup,check_database
    from mi_negocio.repository import CatalogRepository
    from mi_negocio.purchase_receipts_repository import PurchaseReceiptsRepository
    cat,p,inv,sales,sale,repo=setup(ctx);row=put(repo,sale,3)
    repo.refund(row['id'],date.today(),1)
    receipt=cat.connection.execute('SELECT * FROM purchase_receipts').fetchone()
    purchase=cat.connection.execute('SELECT * FROM purchases').fetchone()
    with pytest.raises(StorageError):PurchaseReceiptsRepository(cat.connection).reverse(receipt['id'],'error',expected_revision=purchase['revision'])
    create_backup(cat.connection,tmp_path/'b.nimbo',{}, password='prueba de respaldo')
    unpack_backup(tmp_path/'b.nimbo',tmp_path/'restored', password='prueba de respaldo')
    c=CatalogRepository(tmp_path/'restored/catalog.sqlite3')
    assert CustomerReturnsRepository(c.connection).get(row['id'])['refund_cents']==240000
    assert c.connection.execute('PRAGMA foreign_key_check').fetchall()==[]
    c.close()


def test_invoice_cannot_change_retention_after_refund(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx);put(repo,sale)
    with pytest.raises(StorageError):sales.update_invoice(sale['id'],'NEW',True)


def test_percentage_does_not_depend_on_splitting_product_lines(ctx):
    cat,p,s,inv=ctx;start(inv);valued_buy(cat,p,6,10,'lot')
    settings=SettingsRepository(cat.connection);m=settings.list_methods()[0];sales=SalesRepository(cat.connection)
    sale=sales.create(SaleDraft(date.today(),'',tuple(SaleLineInput(p.id,1,101) for _ in range(3)),m.id,1,customer_name='C'),request_id='split',expected_method=m)
    repo=CustomerReturnsRepository(cat.connection)
    ret=repo.create(sale['id'],[(l['id'],1,'available') for l in sale['lines']],date.today(),'x',request_id='r')
    assert ret['credit_cents']==242


def test_full_return_settles_without_fake_collection(ctx):
    from mi_negocio.sales import SalesFilter
    cat,p,inv,sales,sale,repo=setup(ctx,paid=False)
    with cat.connection:cat.connection.execute("UPDATE sale_return_policies SET percent='100' WHERE sale_id=?",(sale['id'],))
    put(repo,sale,3)
    assert sales.list_sales(SalesFilter(received=False))==[]
    assert sales.list_sales()[0]['settled_by_return']
    with pytest.raises(StorageError):sales.confirm_receipt(sale['id'],ReceiptInput(date.today(),1,0))
    assert not cat.connection.execute('SELECT * FROM receipts').fetchall()


def test_collection_retention_matches_reports_after_credit(ctx):
    cat,p,inv,sales,sale,repo=setup(ctx,paid=False)
    sales.update_invoice(sale['id'],'FE',True)
    put(repo,sale)
    sales.confirm_receipt(sale['id'],ReceiptInput(date.today(),1,0))
    assert sales.list_sales()[0]['withholding_cents']==5500
    assert sales.get(sale['id'])['withholding_cents']==5500


def test_inventory_sold_and_sales_ranking_discount_returned_units(ctx):
    from mi_negocio.sales_analytics import summarize_sales
    cat,p,inv,sales,sale,repo=setup(ctx)
    put(repo,sale,1,'damaged');put(repo,sale,1,'available','second')
    assert next(r for r in inv.rows() if r['id']==p.id)['sold']==1
    stats=summarize_sales(sales.list_sales(),sales.list_lines([sale['id']]),[])
    assert stats['products'][0]['units']==1
    assert stats['products'][0]['value']==140000
    assert sales.get(sale['id'])['lines'][0]['quantity']==3
