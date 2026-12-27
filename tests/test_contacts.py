from datetime import date
import pytest
from mi_negocio.contacts import ContactsRepository
from mi_negocio.repository import CatalogRepository
from mi_negocio.storage import StorageError
from mi_negocio.catalog import ProductInput,validate_product
from mi_negocio.sales import SaleDraft,SaleLineInput
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.settings_repository import SettingsRepository


def test_contact_capture_history_and_concurrent_changes(tmp_path):
    cat=CatalogRepository(tmp_path/'db');repo=ContactsRepository(cat.connection)
    p=cat.create(validate_product(ProductInput('1','Cuaderno','product','1000')))
    method=SettingsRepository(cat.connection).list_methods()[0]
    sales=SalesRepository(cat.connection)
    def sell(document,request):
        return sales.create(SaleDraft(date.today(),'',(SaleLineInput(p.id,1,100000),),method.id,1,
            customer_name='Ana',customer_identification=document),request_id=request,expected_method=method)
    a=sell('111','one');b=sell('222','two');sell('111','three')
    assert len(repo.list())==2
    contact=next(r for r in repo.list() if r['identification']=='111')
    updated=repo.save(dict(contact,name='Ana Torres',supplier=True),contact['id'],contact['revision'])
    assert len(repo.history(contact['id'])[0])==2
    assert sales.get(a['id'])['customer_name']=='Ana'
    with pytest.raises(StorageError):repo.save(contact,contact['id'],contact['revision'])
    repo.save(dict(updated,active=False),updated['id'],updated['revision'])
    assert len(repo.list())==1
    assert len(repo.list(include_archived=True))==2
    assert repo.duplicates(dict(name='Ana',identification='222'))
    cat.close()


def test_migration_preserves_operation_snapshots(tmp_path):
    cat=CatalogRepository(tmp_path/'db')
    c=cat.connection
    c.execute('DROP TABLE contact_sales');c.execute('DROP TABLE contact_purchases');c.execute('DROP TABLE contacts')
    c.execute('PRAGMA user_version=29');c.commit();cat.close()
    cat=CatalogRepository(tmp_path/'db')
    assert cat.connection.execute('PRAGMA user_version').fetchone()[0] == 50
    assert not cat.connection.execute('PRAGMA foreign_key_check').fetchall()
    assert list(tmp_path.glob('db.backup-*'))
    cat.close()


def test_contact_picker_fills_customer_fields_and_hides_archived(qtbot,tmp_path):
    from mi_negocio.ui.sale_dialog import SaleDialog
    from mi_negocio.ui.purchase_dialog import PurchaseDialog
    from mi_negocio.purchases_repository import PurchasesRepository
    cat=CatalogRepository(tmp_path/'db');repo=ContactsRepository(cat.connection)
    row=repo.save(dict(name='Papel y Punto',identification='123',email='demo@example.test',
        phone='3001234567',alias='Papelería',customer=True,supplier=True))
    archived=repo.save(dict(name='Archivado',customer=True,supplier=True,active=False))
    d=SaleDialog(cat,SettingsRepository(cat.connection),SalesRepository(cat.connection));qtbot.addWidget(d)
    assert len(d.contact_picker.options)==1
    d.contact_picker.select(next(iter(d.contact_picker.options)))
    assert d.customer.text()==row['name'] and d.customer_phone.text()==row['phone']
    assert d.customer_email.text()==row['email'] and d.customer_identification.text()=='123'
    assert d.contact_picker.selected_id==row['id']
    d.contact_picker.clear_selection();assert d.contact_picker.selected_id is None
    buy=PurchaseDialog(cat,PurchasesRepository(cat.connection));qtbot.addWidget(buy)
    assert not any('Archivado' in label for label in buy.supplier_suggestions)
    label=next(iter(buy.supplier_suggestions));buy.select_supplier(label)
    assert buy.supplier.text()==row['name'] and buy.selected_contact_id==row['id']
    cat.close()


def test_page_opens_history_and_archives_contact(qtbot,tmp_path):
    from mi_negocio.ui.contacts_page import ContactsPage
    from mi_negocio.purchases_repository import PurchasesRepository
    from mi_negocio.purchases import PurchaseDraft,PurchaseLineInput
    cat=CatalogRepository(tmp_path/'db');repo=ContactsRepository(cat.connection)
    p=cat.create(validate_product(ProductInput('1','Cuaderno','product','1000')))
    purchase=PurchasesRepository(cat.connection).create(PurchaseDraft(date.today(),'Proveedor','',
        (PurchaseLineInput(p.id,1,50000),)),request_id='purchase')
    page=ContactsPage(cat.connection);qtbot.addWidget(page)
    page.tabs.setCurrentIndex(1);page.table.selectRow(0)
    assert page.current is not None, (page.rows,page.table.currentRow(),page.table.selectedItems(),page.table.signalsBlocked(),page.tabs.currentIndex())
    assert page.current['name']=='Proveedor' and page.history.rowCount()==1
    with qtbot.waitSignal(page.open_purchase) as signal:page.open_operation(0,0)
    assert signal.args==[purchase['id']]
    page.fields['name'].setText('Proveedor actualizado');page.persist()
    assert PurchasesRepository(cat.connection).get(purchase['id'])['supplier']=='Proveedor'
    page.active.setChecked(False);page.persist()
    assert not repo.list('supplier')
    cat.close()


def test_legacy_backups_and_contact_backup_restore(tmp_path):
    from mi_negocio.backup_archive import create_backup,check_database
    from mi_negocio.backup_restore import prepare_restore,apply_restore
    path=tmp_path/'business'/'catalog.sqlite3';cat=CatalogRepository(path)
    repo=ContactsRepository(cat.connection);contact=repo.save(dict(name='Original',customer=True))
    backup=tmp_path/'backup.nimbo';create_backup(cat.connection,backup,{}, password='prueba de respaldo')
    repo.save(dict(contact,name='Modificado'),contact['id'],contact['revision'])
    prepare_restore(cat.connection,backup,{}, password='prueba de respaldo', safety_password='otra clave de prueba');cat.close();apply_restore(path,lambda _:None)
    cat=CatalogRepository(path)
    assert ContactsRepository(cat.connection).get(contact['id'])['name']=='Original'
    for table in ('contact_sales','contact_purchases','contacts'):cat.connection.execute('DROP TABLE '+table)
    cat.connection.execute('PRAGMA user_version=29');cat.connection.commit();cat.close()
    assert check_database(path)[0]==29
    cat=CatalogRepository(path);assert cat.connection.execute('PRAGMA user_version').fetchone()[0] == 50
    cat.close()


def test_migration_links_existing_documents_without_rewriting_them(tmp_path):
    from mi_negocio.purchases import PurchaseDraft,PurchaseLineInput
    from mi_negocio.purchases_repository import PurchasesRepository
    path=tmp_path/'db';cat=CatalogRepository(path)
    p=cat.create(validate_product(ProductInput('1','Artículo','product','1')))
    method=SettingsRepository(cat.connection).list_methods()[0]
    sales=SalesRepository(cat.connection)
    sale=sales.create(SaleDraft(date.today(),'ANTERIOR',(SaleLineInput(p.id,1,100),),method.id,1,
        customer_name='Negocio Uno'),request_id='old-sale',expected_method=method)
    purchases=PurchasesRepository(cat.connection)
    purchase=purchases.create(PurchaseDraft(date.today(),'Negocio Uno','ANTES',
        (PurchaseLineInput(p.id,2,50),)),request_id='old-purchase')
    for table in ('contact_sales','contact_purchases','contacts'):cat.connection.execute('DROP TABLE '+table)
    cat.connection.execute('PRAGMA user_version=29');cat.connection.commit();cat.close()
    cat=CatalogRepository(path);repo=ContactsRepository(cat.connection)
    assert len(repo.list())==1
    contact=repo.list()[0];assert contact['customer'] and contact['supplier']
    history=repo.history(contact['id'])
    assert history[0][0]==sale and history[1][0]==purchase
    cat.close()


def test_missing_identity_never_bridges_different_documents(tmp_path):
    cat=CatalogRepository(tmp_path/'db');repo=ContactsRepository(cat.connection)
    p=cat.create(validate_product(ProductInput('1','Producto','product','1')))
    method=SettingsRepository(cat.connection).list_methods()[0];sales=SalesRepository(cat.connection)
    for index,document in enumerate(('', '111', '222', '111')):
        sales.create(SaleDraft(date.today(),'',(SaleLineInput(p.id,1,100),),method.id,1,
            customer_name='Ana',customer_identification=document),request_id=str(index),expected_method=method)
    assert len(repo.list())==3
    identified=next(r for r in repo.list() if r['identification']=='111')
    assert len(repo.history(identified['id'])[0])==2
    # Backfill must produce the same separation even with newest-first traversal.
    for table in ('contact_sales','contact_purchases','contacts'):cat.connection.execute('DROP TABLE '+table)
    cat.connection.execute('PRAGMA user_version=29');cat.connection.commit();cat.close()
    cat=CatalogRepository(tmp_path/'db');assert len(ContactsRepository(cat.connection).list())==3
    cat.close()


def test_explicit_selection_replay_and_archive_are_atomic(tmp_path):
    cat=CatalogRepository(tmp_path/'db');repo=ContactsRepository(cat.connection)
    a=repo.save(dict(name='Cliente',customer=True));b=repo.save(dict(name='Cliente',customer=True))
    p=cat.create(validate_product(ProductInput('1','Producto','product','1')))
    method=SettingsRepository(cat.connection).list_methods()[0];sales=SalesRepository(cat.connection)
    draft=SaleDraft(date.today(),'',(SaleLineInput(p.id,1,100),),method.id,1,customer_name='Cliente')
    saved=sales.create(draft,request_id='one',expected_method=method,contact_id=a['id'])
    assert sales.create(draft,request_id='one',expected_method=method,contact_id=a['id'])==saved
    with pytest.raises(StorageError):sales.create(draft,request_id='one',expected_method=method,contact_id=b['id'])
    repo.save(dict(b,active=False),b['id'],b['revision'])
    with pytest.raises(StorageError):sales.create(draft,request_id='two',expected_method=method,contact_id=b['id'])
    assert len(sales.list_sales())==1 and len(repo.history(a['id'])[0])==1
    cat.close()
