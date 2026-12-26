from dataclasses import replace
from datetime import date, timedelta

import pytest

from mi_negocio.backup_archive import check_database
from mi_negocio.catalog import ProductInput, validate_product
from mi_negocio.expenses import ExpenseDraft
from mi_negocio.expenses_repository import ExpensesRepository
from mi_negocio.operation_templates import Templates, sale_values, expense_values
from mi_negocio.repository import CatalogRepository
from mi_negocio.sales import ReceiptInput, SaleLineInput, money
from mi_negocio.storage import StorageError
from mi_negocio.ui.expenses_page import ExpensesPage
from mi_negocio.ui.sales_page import SalesPage
from menu_helpers import menu_actions
from test_custom_fields import store
from test_inventory_repository import ctx


def test_isolation_migration_and_template_lifecycle(tmp_path):
    path = tmp_path/'db'
    cat = CatalogRepository(path)
    with cat.connection as db:
        db.execute('DROP TABLE operation_templates')
        db.execute("DROP TABLE template_preferences")
        db.execute('PRAGMA user_version=48')
    cat.close()
    assert check_database(path)[0] == 48
    cat = CatalogRepository(path)
    try:
        sales = Templates(cat.connection, 'sale')
        expenses = Templates(cat.connection, 'expense')
        values = dict(concept='Transporte', category_id=1, amount_cents=1000, paid=False, account_id=None)
        saved = expenses.save('  Ruta   semanal ', values)
        assert saved['name'] == 'Ruta semanal' and not sales.list()
        with pytest.raises(StorageError):
            expenses.save('ruta semanal', values)
        with pytest.raises(StorageError):
            expenses.save('  ', values)
        edited = expenses.save('Ruta 1', dict(values, amount_cents=2400), previous=saved)
        assert expenses.get(saved['id']) == edited
        with pytest.raises(StorageError):
            expenses.delete(saved)
        with pytest.raises(StorageError):
            sales.get(saved['id'])
        assert check_database(path)[0] == 50
    finally:
        cat.close()
    cat = CatalogRepository(path)
    try:
        expenses = Templates(cat.connection, 'expense')
        assert expenses.get(saved['id']) == edited
        expenses.delete(edited)
        assert not expenses.list()
    finally:
        cat.close()


def test_only_reusable_data_from_past_sale_and_expense(store):
    cat, settings, sales, method, draft = store
    sale = sales.create(replace(draft, invoice_ref='AB-123', customer_email='eva@example.test'),
                        request_id='source', expected_method=method,
                        receipt=ReceiptInput(date.today(), 1, 0), internal_note='privado')
    data = sale_values(sale)
    assert data['lines'][0]['quantity'] == 1
    assert not {'customer_name','customer_email','invoice_ref','internal_note','receipt','sold_on'} & data.keys()
    expenses = ExpensesRepository(cat.connection)
    record = expenses.save(ExpenseDraft('Internet', 40000, date.today(), expenses.categories()[0]['id'],
                                       date.today(), 1, voucher='AB-123', note='privado'), request_id='old')
    assert set(expense_values(record)) == {'concept', 'amount_cents', 'category_id', 'paid', 'account_id'}


def test_top_products_active_and_recent(store):
    from test_sales_entry_suggestions import transfer_sales
    cat, settings, sales, method, draft = store
    bank = transfer_sales(store)
    p = cat.create(validate_product(ProductInput('B','Base','product','70')))
    sales.create(replace(draft, lines=(SaleLineInput(p.id,3,4500),)),request_id='base',expected_method=method)
    old = replace(draft, sold_on=date.today()-timedelta(days=90),
                  lines=(replace(draft.lines[0], quantity=20),))
    sales.create(old, request_id='old', expected_method=method)
    void = sales.create(replace(old,sold_on=date.today()), request_id='void', expected_method=method)
    sales.cancel(void['id'],'Prueba')
    templates = Templates(cat.connection, 'sale')
    rows = templates.suggestions()
    assert [r['name'] for r in rows] == ['Base','Producto']
    assert rows[1]['payload']['account_id'] == bank.id
    assert rows[1]['payload']['lines'][0]['unit_price_cents'] == 10000
    templates.set_limit(1)
    assert len(Templates(cat.connection, 'sale').suggestions()) == 1
    templates.set_limit(0)
    assert not templates.suggestions()
    assert Templates(cat.connection, 'expense').limit() == 3


def test_photo_and_combo_survive_backup_and_keep_buyer_blank(store,qtbot,tmp_path):
    from PySide6.QtGui import QImage
    from mi_negocio.ui.document_design import read_image
    from mi_negocio.backup_archive import create_backup, unpack_backup
    cat, settings, sales, method, draft = store
    second = cat.create(validate_product(ProductInput('B','Base','product','70')))
    src = replace(draft, shipping_enabled=True, shipping_charged_cents=2300,
                  shipping_cost_cents=1800, discount_bps=1000, vat_enabled=True,
                  lines=(replace(draft.lines[0],unit_price_cents=8500),SaleLineInput(second.id,2,5000)))
    sales.create(src,request_id='combo',expected_method=method)
    page = SalesPage(cat,settings,sales)
    qtbot.addWidget(page)
    page.show()
    menu_actions(page.build_sale_menu(0))['Guardar como plantilla'].trigger()
    editor = page.template_button.editor
    editor.name.setText('Combo')
    editor.catalog_prices.setChecked(False)
    picture = QImage(600,360,QImage.Format_RGB32)
    picture.fill(0xff123456)
    assert picture.save(str(tmp_path/'foto.png'))
    editor.photo.set_image(read_image(tmp_path/'foto.png',editor.photo.limit))
    editor.apply_button.click()
    assert len(sales.list_sales()) == 1
    create_backup(cat.connection,tmp_path/'copy.nimbo',{},password='prueba de respaldo')
    unpack_backup(tmp_path/'copy.nimbo',tmp_path/'restored',password='prueba de respaldo')
    restored = CatalogRepository(tmp_path/'restored'/'catalog.sqlite3')
    try:
        data = Templates(restored.connection,'sale').get(1)
        assert 0 < QImage.fromData(data['photo']).width() <= 320
    finally:
        restored.close()
    page.template_button.click()
    panel = page.template_button.panel
    assert not panel.saved_buttons[0].icon().isNull()
    panel.saved_buttons[0].click()
    dialog = page.dialog
    assert dialog.customer.text()=='' and not dialog.received.isChecked()
    assert dialog.account.currentData()==1 and dialog.selected_method.id==method.id
    assert dialog.sold_on.date().toPython()==date.today()
    assert dialog.shipping.isChecked() and money(dialog.shipping_cost.text())==1800
    assert dialog.vat.enabled.isChecked() and dialog.discount.values()['discount_bps']==1000
    assert tuple(dialog.lines)==src.lines
    assert len(sales.list_sales())==1
    dialog.customer.setText('Cliente nuevo')
    dialog.persist()
    assert len(sales.list_sales())==2 and sales.get(dialog.saved_id)['customer_name']=='Cliente nuevo'


def test_expense_recent_and_manual_template(store, qtbot):
    cat, settings, *_ = store
    repo = ExpensesRepository(cat.connection)
    category = repo.categories()[0]['id']
    for i in range(2):
        day = date.today()-timedelta(days=2-i)
        repo.save(ExpenseDraft('Internet',40000+i,day,category,day,1,voucher='R1'),request_id=str(i))
    page = ExpensesPage(repo,settings)
    qtbot.addWidget(page)
    page.show()
    page.template_button.click()
    panel = page.template_button.panel
    assert len(panel.suggestion_buttons)==1
    panel.suggestion_buttons[0].click()
    d = page.dialog
    assert money(d.amount.text())==40001 and d.paid.isChecked()
    assert d.account.currentData()==1 and d.voucher.text()=='' and d.spent_on.date().toPython()==date.today()
    d.reject()
    page.template_button.click()
    page.template_button.panel.create.click()
    editor = page.template_button.editor
    editor.name.setText('Campaña')
    editor.concept.setText('Anuncios')
    editor.category.setCurrentIndex(1)
    editor.amount.setText('75000')
    editor.paid.setChecked(False)
    editor.apply_button.click()
    assert cat.connection.execute('SELECT COUNT(*) FROM expenses').fetchone()[0]==2
    page.template_button.click()
    page.template_button.panel.saved_buttons[0].click()
    d=page.dialog
    assert d.pending.isChecked() and money(d.amount.text())==7500000
    d.persist()
    assert repo.get(3)['concept']=='Anuncios' and repo.get(3)['paid_on'] is None


def test_new_sale_template_uses_updated_price(store,qtbot):
    cat,settings,sales,method,draft=store
    page=SalesPage(cat,settings,sales)
    qtbot.addWidget(page)
    page.show()
    page.template_button.click()
    page.template_button.panel.create.click()
    editor=page.template_button.editor
    editor.name.setText('Máquina')
    editor.rows[0][0].setCurrentIndex(1)
    editor.apply_button.click()
    with cat.connection as db:
        db.execute('UPDATE products SET price_cop_cents=58000')
    page.template_button.click()
    page.template_button.panel.saved_buttons[0].click()
    assert page.dialog.lines[0].unit_price_cents==58000
    assert not sales.list_sales()
    page.dialog.reject()


def test_fully_returned_product_is_not_suggested(ctx):
    from test_customer_returns import setup, put
    cat, _, _, _, sale, returns = setup(ctx)
    templates = Templates(cat.connection, 'sale')
    assert len(templates.suggestions()) == 1
    put(returns, sale, qty=3)
    assert templates.suggestions() == []


def test_photo_from_suggestion_can_be_removed_and_inactive_products_protected(store,qtbot,monkeypatch,tmp_path):
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from test_sales_entry_suggestions import transfer_sales
    cat,settings,sales,_,_=store
    transfer_sales(store)
    page=SalesPage(cat,settings,sales)
    qtbot.addWidget(page)
    page.show()
    button=page.template_button
    button.click()
    button.panel.suggestion_buttons[0].click()
    qtbot.waitUntil(page.dialog.customer.hasFocus)
    assert page.dialog.selected_method.name=='Transferencia'
    assert not page.dialog.received.isChecked()
    page.dialog.reject()
    button.edit(button.store.suggestions()[0])
    image=QImage(160,160,QImage.Format_RGB32)
    image.fill(0xff2266bb)
    path=str(tmp_path/'foto.png')
    assert image.save(path)
    monkeypatch.setattr(QFileDialog,'getOpenFileName',lambda *args:(path,''))
    button.editor.photo.choose.click()
    button.editor.apply_button.click()
    button.click()
    assert button.panel.suggestion_buttons[0].iconSize().width()==62
    button.panel.close()
    button.edit(button.store.get(1))
    button.editor.photo.remove.click()
    button.editor.apply_button.click()
    assert button.store.get(1)['photo'] is None
    with cat.connection as db:
        db.execute('UPDATE products SET active=0')
    assert not button.store.suggestions()
    monkeypatch.setattr(QMessageBox,'warning',lambda *args:QMessageBox.Ok)
    button.use(button.store.get(1))
    assert page.dialog is None
    page.new_button.click()
    assert page.dialog.isVisible() and not page.dialog.lines
    page.dialog.reject()


def test_expense_template_from_context_menu_skips_derived_expenses(store,qtbot):
    from mi_negocio.ui.operation_trash import operation_menu
    cat,settings,*_=store
    repo=ExpensesRepository(cat.connection)
    repo.save(ExpenseDraft('Internet',50000,date.today(),repo.categories()[0]['id']),request_id='e')
    page=ExpensesPage(repo,settings)
    qtbot.addWidget(page)
    page.tabs.setCurrentIndex(1)
    row=page.rows[0]
    for origin in ('card','sale','loan'):
        menu=operation_menu(page,repo,dict(row,origin=origin),lambda:None)
        assert 'Guardar como plantilla' not in menu_actions(menu)
    menu_actions(operation_menu(page,repo,row,lambda:None))['Guardar como plantilla'].trigger()
    page.template_button.editor.apply_button.click()
    assert page.template_button.store.get(1)['payload']['concept']=='Internet'


def test_gallery_fits_three_shortcuts_and_keeps_saved_when_hidden(store,qtbot):
    cat,settings,sales,method,draft=store
    for i in range(3):
        product=cat.create(validate_product(ProductInput(str(i),'Unidad '+str(i),'product','50000')))
        sales.create(replace(draft,lines=(SaleLineInput(product.id,1,5000000),)),
                     request_id=str(i),expected_method=method)
    page=SalesPage(cat,settings,sales)
    qtbot.addWidget(page)
    page.resize(960,700)
    page.show()
    button=page.template_button
    button.store.save('Equipo',sale_values(sales.get(1)))
    button.click()
    panel=button.panel
    qtbot.waitUntil(panel.isVisible)
    assert len({b.y() for b in panel.suggestion_buttons}) == 1
    panel.count.setValue(0)
    assert not panel.suggestion_buttons and len(panel.saved_buttons)==1
    panel.close()
    button.click()
    assert not button.panel.suggestion_buttons and button.panel.count.value()==0
    button.panel.close()
