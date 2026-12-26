import pytest
from test_inventory_repository import ctx,start,sell,balance
from test_fifo_repository import valued_buy
from mi_negocio.storage import StorageError


def test_minimum_boundary_zero_disable_and_no_stock_changes(ctx):
    cat,p,s,inv=ctx
    inv.set_minimum(p.id,2)
    assert inv.low_stock()==[]
    start(inv,{p.id:3});assert inv.low_stock()==[]
    sell(cat,p);assert inv.low_stock()[0]['available']==2
    inv.set_minimum(p.id,0);assert inv.low_stock()==[]
    sell(cat,p,2,'rest');assert inv.low_stock()[0]['available']==0
    history=inv.history(p.id)
    inv.set_minimum(p.id,None)
    assert inv.low_stock()==[] and inv.history(p.id)==history and balance(inv,p)==0


def test_minimum_validation_archived_and_service(ctx):
    cat,p,s,inv=ctx;start(inv)
    for value in (-1,True,1.2,'3',1000000000):
        with pytest.raises(StorageError):inv.set_minimum(p.id,value)
    with pytest.raises(StorageError):inv.set_minimum(s.id,1)
    with pytest.raises(StorageError):inv.set_minimum(9999,1)
    inv.set_minimum(p.id,1)
    with cat.connection:cat.connection.execute('UPDATE products SET active=0 WHERE id=?',(p.id,))
    assert inv.low_stock()==[] and inv.rows()[0]['minimum_quantity']==1


def test_minimum_backup_and_in_transit(ctx,tmp_path):
    from test_inventory_repository import buy
    from mi_negocio.purchases import PurchaseDraft,PurchaseLineInput
    from mi_negocio.purchases_repository import PurchasesRepository
    from mi_negocio.backup_archive import create_backup,unpack_backup
    from mi_negocio.repository import CatalogRepository
    from mi_negocio.inventory_repository import InventoryRepository
    from datetime import date
    cat,p,s,inv=ctx;start(inv);inv.set_minimum(p.id,5)
    PurchasesRepository(cat.connection).create(PurchaseDraft(date.today(),'Proveedor','',(PurchaseLineInput(p.id,10,100),)),request_id='transit')
    assert inv.low_stock()[0]['in_transit']==10
    create_backup(cat.connection,tmp_path/'b.nimbo',{}, password='prueba de respaldo');unpack_backup(tmp_path/'b.nimbo',tmp_path/'restored', password='prueba de respaldo')
    restored=CatalogRepository(tmp_path/'restored/catalog.sqlite3')
    try:assert InventoryRepository(restored.connection).low_stock()[0]['minimum_quantity']==5
    finally:restored.close()
    buy(cat,p,10,'received');assert inv.low_stock()==[]


def test_home_alert_query_work_does_not_grow_with_unconfigured_catalog(ctx):
    from mi_negocio.catalog import ProductInput,validate_product
    cat,p,s,inv=ctx;start(inv);inv.set_minimum(p.id,2)
    statements=[];cat.connection.set_trace_callback(statements.append)
    inv.low_stock();before=sum(s.lstrip().upper().startswith('SELECT') for s in statements)
    cat.connection.set_trace_callback(None)
    for i in range(50):cat.create(validate_product(ProductInput(f'X{i}',f'Otro {i}','product','10')))
    statements.clear();cat.connection.set_trace_callback(statements.append)
    assert len(inv.low_stock())==1
    after=sum(s.lstrip().upper().startswith('SELECT') for s in statements)
    cat.connection.set_trace_callback(None)
    assert after<=before+1
