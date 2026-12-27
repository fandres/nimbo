from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest
from test_inventory_repository import ctx, start, sell, balance
from test_fifo_repository import valued_buy
from mi_negocio.inventory_outflows import OutflowsRepository
from mi_negocio.inventory_repository import InventoryRepository
from mi_negocio.fifo_repository import reconstruct_fifo
from mi_negocio.purchase_receipts_repository import PurchaseReceiptsRepository
from mi_negocio.repository import CatalogRepository
from mi_negocio.storage import StorageError
from mi_negocio.attachments import AttachmentsRepository
from mi_negocio.backup_archive import create_backup, unpack_backup, check_database


def take(cat, p, qty=1, reason='consumption', key='out', day=None):
    repo = OutflowsRepository(cat.connection)
    return repo.create(p.id, qty, day or date.today(), reason,
                       request_id=key, expected_revision=InventoryRepository(cat.connection).state()['revision'])


def test_exit_no_money_or_sale_retry_and_cancel_once(ctx):
    cat,p,s,inv=ctx; start(inv,{p.id:5})
    repo=OutflowsRepository(cat.connection); preview=repo.preview(p.id,2)
    assert preview['available']==5 and preview['remaining']==3
    assert preview['valuation']['cost_cents'] is None
    row=repo.create(p.id,2,date.today(),'consumption','Oficina',request_id='one',expected_revision=preview['revision'])
    retry=repo.create(p.id,2,date.today(),'consumption','Oficina',request_id='one',expected_revision=preview['revision'])
    assert retry['id']==row['id'] and balance(inv,p)==3
    assert inv.rows()[0]['sold']==0
    for table in ('sales','expenses','money_entries'):
        assert cat.connection.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]==0
    with pytest.raises(StorageError):
        repo.create(p.id,1,date.today(),'consumption','Oficina',request_id='one',expected_revision=inv.state()['revision'])
    repo.cancel(row['id'],'Error de cantidad'); repo.cancel(row['id'],'Error de cantidad')
    assert balance(inv,p)==5 and len(inv.history(p.id))==3
    assert repo.get(row['id'])['cancellation_reason']=='Error de cantidad'
    assert repo.list()==[] and len(repo.list(state='cancelled'))==1


@pytest.mark.parametrize('field,value',[
    ('quantity',0),('quantity',-1),('quantity',6),('quantity',True),
    ('reason',''),('reason','return'),('occurred_on',date.today()+timedelta(days=1)),
    ('occurred_on',date.today()-timedelta(days=1)),('occurred_on','invalid'),
    ('notes','x'*2001),('request_id','')])
def test_invalid_outflow_is_atomic(ctx,field,value):
    cat,p,s,inv=ctx;start(inv,{p.id:5})
    args=dict(product_id=p.id,quantity=2,occurred_on=date.today(),reason='damage',notes='',request_id='x',expected_revision=inv.state()['revision'])
    args[field]=value
    with pytest.raises(StorageError):OutflowsRepository(cat.connection).create(**args)
    assert balance(inv,p)==5 and len(inv.history(p.id))==1
    assert OutflowsRepository(cat.connection).list()==[]


def test_setup_service_and_stale_preview_guards(ctx):
    cat,p,s,inv=ctx;repo=OutflowsRepository(cat.connection)
    with pytest.raises(StorageError):repo.preview(p.id)
    start(inv,{p.id:5})
    with pytest.raises(StorageError):take(cat,s)
    old=repo.preview(p.id);sell(cat,p)
    with pytest.raises(StorageError,match='cambió'):
        repo.create(p.id,1,date.today(),'loss',request_id='x',expected_revision=old['revision'])
    assert balance(inv,p)==4
    row=take(cat,p)
    with pytest.raises(StorageError):repo.cancel(row['id'],' ')
    assert balance(inv,p)==3


def test_fifo_exit_cancel_preserves_interleaved_sale_and_protects_receipt(ctx):
    cat,p,s,inv=ctx;start(inv)
    buy,a=valued_buy(cat,p,2,101,'a');valued_buy(cat,p,3,202,'b')
    row=take(cat,p,3);repo=OutflowsRepository(cat.connection)
    assert row['valuation']['cost_cents']==404
    sale=sell(cat,p)
    with pytest.raises(StorageError,match='salidas'):
        PurchaseReceiptsRepository(cat.connection).reverse(a['id'],'Error',expected_revision=buy['revision'])
    repo.cancel(row['id'],'No se utilizó')
    ledger=reconstruct_fifo(cat.connection)
    assert ledger.value(sale['id'],p.id)['cost_cents']==202
    assert ledger.available(p.id)==4
    assert repo.get(row['id'])['valuation']['cost_cents']==404
    PurchaseReceiptsRepository(cat.connection).reverse(a['id'],'Error',expected_revision=buy['revision'])
    assert balance(inv,p)==2


def test_last_unit_concurrency_and_failed_move_rollback(ctx,tmp_path):
    cat,p,s,inv=ctx;start(inv,{p.id:1});barrier=Barrier(2)
    def run(key):
        other=CatalogRepository(tmp_path/'db')
        try:
            revision=InventoryRepository(other.connection).state()['revision'];barrier.wait(timeout=5)
            try:
                OutflowsRepository(other.connection).create(p.id,1,date.today(),'personal',request_id=key,expected_revision=revision)
                return True
            except StorageError:return False
        finally:other.close()
    with ThreadPoolExecutor(max_workers=2) as pool:assert sum(pool.map(run,['a','b']))==1
    row=OutflowsRepository(cat.connection).list()[0]
    with cat.connection:
        cat.connection.execute("CREATE TRIGGER reject_movement BEFORE INSERT ON inventory_movements BEGIN SELECT RAISE(ABORT,'test'); END")
    with pytest.raises(StorageError):OutflowsRepository(cat.connection).cancel(row['id'],'Error')
    assert balance(inv,p)==0 and OutflowsRepository(cat.connection).get(row['id'])['cancelled_at'] is None


def test_outflow_backup_documents_and_schema30_migration(ctx,tmp_path):
    cat,p,s,inv=ctx;start(inv,{p.id:5});row=take(cat,p,2)
    source=tmp_path/'proof.pdf';source.write_bytes(b'%PDF-demo')
    doc=AttachmentsRepository(cat.connection).add('inventory_outflow',row['id'],source)
    assert '/Inventario/' in doc['relative_path']
    create_backup(cat.connection,tmp_path/'backup.nimbo',{}, password='prueba de respaldo')
    dest=tmp_path/'restored';unpack_backup(tmp_path/'backup.nimbo',dest, password='prueba de respaldo')
    copy=CatalogRepository(dest/'catalog.sqlite3')
    try:
        assert OutflowsRepository(copy.connection).get(row['id'])['quantity']==2
        assert (dest/'Documentos'/doc['relative_path']).read_bytes()==b'%PDF-demo'
        OutflowsRepository(copy.connection).cancel(row['id'],'Error')
        assert InventoryRepository(copy.connection).rows()[0]['available']==5
    finally:copy.close()
    old=CatalogRepository(tmp_path/'old.sqlite3')
    old.connection.execute('DROP TABLE inventory_outflows');old.connection.execute('PRAGMA user_version=30');old.connection.commit();old.close()
    assert check_database(tmp_path/'old.sqlite3')[0]==30
    old=CatalogRepository(tmp_path/'old.sqlite3')
    assert OutflowsRepository(old.connection).list()==[]
    assert old.connection.execute('PRAGMA foreign_key_check').fetchall()==[]
    old.close()


def test_rounding_cancel_restores_original_cent_ranges(ctx):
    from mi_negocio.purchases import PurchaseDraft, PurchaseLineInput
    from mi_negocio.purchases_repository import PurchasesRepository
    cat,p,s,inv=ctx;start(inv)
    buy=PurchasesRepository(cat.connection).create(PurchaseDraft(date.today(),'Origen','',
        (PurchaseLineInput(p.id,3,100,total_cost_cents=301),),costs_complete=True),request_id='cents')
    PurchaseReceiptsRepository(cat.connection).receive(buy['id'],date.today(),expected_revision=buy['revision'])
    row=take(cat,p,2); sale=sell(cat,p)
    assert row['valuation']['cost_cents']==200
    assert reconstruct_fifo(cat.connection).value(sale['id'],p.id)['cost_cents']==101
    OutflowsRepository(cat.connection).cancel(row['id'],'Error')
    again=take(cat,p,2,key='again')
    assert again['valuation']['cost_cents']==200
    assert reconstruct_fifo(cat.connection).value(sale['id'],p.id)['cost_cents']==101


def test_backdated_outflow_consumes_current_stock_and_inactive_product(ctx):
    cat,p,s,inv=ctx;start(inv,{p.id:5})
    earlier=date.today()-timedelta(days=2)
    with cat.connection:
        cat.connection.execute('UPDATE inventory_state SET initialized_at=?', (str(earlier)+'T12:00:00+00:00',))
        cat.connection.execute('UPDATE products SET active=0 WHERE id=?',(p.id,))
    row=take(cat,p,2,day=date.today()-timedelta(days=1))
    repo=OutflowsRepository(cat.connection)
    assert balance(inv,p)==3
    assert repo.list(start=date.today(),end=date.today())==[]
    assert repo.list(query='máq')[0]['id']==row['id']
    assert repo.list(query='unknown')==[]
