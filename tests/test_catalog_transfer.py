from dataclasses import replace
import pytest
from mi_negocio.repository import CatalogRepository
from mi_negocio.catalog import ProductInput,validate_product
from mi_negocio.catalog_transfer import write_csv,read_csv,preview,apply_preview
from mi_negocio.storage import StorageError


def test_roundtrip_codes_unicode_and_formula_text(tmp_path):
    repo=CatalogRepository(tmp_path/'db')
    for code,name in [('001','=Prueba'),('ABC','Árbol; "azul"'),("'x",'@nombre')]:
        repo.create(validate_product(ProductInput(code,name,'product','1234.56',False,brand='Marca',subtype='Útiles')))
    path=tmp_path/'catalog.csv';write_csv(path,repo.list_products());rows=read_csv(path)
    assert {r[0] for r in rows}=={'001','ABC',"'x"}
    assert "'=Prueba" in path.read_text(encoding='utf-8-sig')
    target=CatalogRepository(tmp_path/'new');plan=preview(target,rows)
    assert plan.valid and plan.counts['create']==3
    apply_preview(target,plan)
    assert [(p.code,p.name,p.price_cop_cents,p.active) for p in target.list_products()]==[(p.code,p.name,p.price_cop_cents,p.active) for p in repo.list_products()]
    target.close();repo.close()


def test_duplicates_invalid_prices_and_no_partial_import(tmp_path):
    repo=CatalogRepository(tmp_path/'db')
    rows=(('1','Uno','Producto','1','Sí','',''),('1','Dos','Producto','2','Sí','',''),('3','Tres','Producto','1.000,00','Sí','',''))
    plan=preview(repo,rows)
    assert plan.counts['error']==3
    with pytest.raises(StorageError):apply_preview(repo,plan)
    assert repo.list_products()==[]
    repo.close()


def test_modes_stale_preview_and_atomic_failure(tmp_path):
    repo=CatalogRepository(tmp_path/'db');old=repo.create(validate_product(ProductInput('1','Viejo','product','10')))
    rows=(('1','Nuevo','Producto','12','Sí','',''),('2','Otro','Servicio','5','No','',''))
    assert preview(repo,rows,'create').counts=={'skip':1,'create':1}
    assert preview(repo,rows,'update').counts=={'update':1,'skip':1}
    plan=preview(repo,rows)
    repo.update(old.id,replace(old,name='Cambio concurrente'))
    with pytest.raises(StorageError):apply_preview(repo,plan)
    plan=preview(repo,rows)
    repo.connection.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON products WHEN NEW.code='2' BEGIN SELECT RAISE(ABORT,'test'); END")
    repo.connection.commit()
    with pytest.raises(StorageError):apply_preview(repo,plan)
    assert repo.list_products()[0].name=='Cambio concurrente'
    repo.connection.execute('DROP TRIGGER fail_insert');repo.connection.commit()
    apply_preview(repo,plan)
    assert len(repo.list_products())==2
    assert preview(repo,rows).counts['skip']==2
    repo.close()


def test_preview_confirmation_can_be_cancelled(qtbot,tmp_path,monkeypatch):
    from mi_negocio.ui.catalog_import_dialog import CatalogImportDialog
    from PySide6.QtWidgets import QMessageBox
    repo=CatalogRepository(tmp_path/'db');source=tmp_path/'data.csv'
    source.write_text('codigo;nombre;tipo;precio_cop;activo;marca;subtipo\n001;Cuaderno;Producto;8000;Sí;;\n',encoding='utf-8')
    dialog=CatalogImportDialog(repo,source);qtbot.addWidget(dialog)
    assert dialog.save.isEnabled()
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.No)
    dialog.persist();assert repo.list_products()==[]
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.Yes)
    dialog.persist();assert repo.list_products()[0].code=='001'
    repo.close()


def test_import_preserves_stock_and_historical_prices(tmp_path):
    from datetime import date
    from mi_negocio.inventory_repository import InventoryRepository
    from mi_negocio.sales_repository import SalesRepository
    from mi_negocio.sales import SaleDraft,SaleLineInput
    from mi_negocio.settings_repository import SettingsRepository
    repo=CatalogRepository(tmp_path/'db')
    product=repo.create(validate_product(ProductInput('1','Original','product','100')))
    inventory=InventoryRepository(repo.connection);stock=inventory.preview()
    inventory.initialize('physical',{product.id:3},expected_token=stock['token'])
    sales=SalesRepository(repo.connection);method=SettingsRepository(repo.connection).list_methods()[0]
    sale=sales.create(SaleDraft(date.today(),'',(SaleLineInput(product.id,1,10000),),method.id,1,customer_name='Cliente'),request_id='one',expected_method=method)
    plan=preview(repo,(('1','Renombrado','Producto','200','Sí','Marca','Subtipo'),))
    apply_preview(repo,plan)
    assert inventory.rows()[0]['available']==2
    assert sales.get(sale['id'])['lines'][0]['name']=='Original'
    assert sales.get(sale['id'])['total_cents']==10000
    invalid=preview(repo,(('1','Servicio','Servicio','200','Sí','',''),))
    assert invalid.counts['error']==1
    repo.close()


def test_parser_header_empty_and_wrong_columns(tmp_path):
    for content in ('','codigo;nombre\n1;A', 'codigo;nombre;tipo;precio_cop;activo;marca;subtipo\n',
        'codigo;nombre;tipo;precio_cop;activo;marca;subtipo\n1;A;Producto;1;Sí'):
        path=tmp_path/'invalid.csv';path.write_text(content)
        with pytest.raises(ValueError):read_csv(path)
