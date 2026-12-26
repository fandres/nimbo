from dataclasses import replace
from datetime import date

import pytest

from mi_negocio.backup_archive import check_database, create_backup, unpack_backup
from mi_negocio.catalog import ProductInput, validate_product, ValidationError
from mi_negocio.quick_entries import QuickEntriesRepository
from mi_negocio.repository import CatalogRepository
from mi_negocio.sales import SalesFilter, SaleDraft, SaleLineInput
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.storage import StorageError
from test_quick_entries import sale as quick_sale


@pytest.fixture
def store(tmp_path):
    cat = CatalogRepository(tmp_path/'db')
    p = cat.create(validate_product(ProductInput('P1','Producto','product','100')))
    settings = SettingsRepository(cat.connection)
    repo = SalesRepository(cat.connection)
    method = settings.list_methods()[0]
    draft = SaleDraft(date.today(), '', (SaleLineInput(p.id, 1, 10000),), method.id, 1, customer_name='Eva')
    yield cat, settings, repo, method, draft
    cat.close()


def test_definition_history_and_data_after_close(store):
    from mi_negocio.custom_fields import Field
    cat, settings, repo, method, draft = store
    old = repo.create(draft, request_id='old', expected_method=method)
    repo.close_products(old['id'], expected_sale=old)
    f = repo.fields.save(Field('Despachó', 'choice', options=('Ana', 'Luis'), default='Ana'))
    sale = repo.get(old['id'])
    assert sale['custom_values'] == {}
    changed = repo.update_fields(old['id'], {f.key:'Luis'}, expected_sale=sale)
    assert changed['custom_values'] == {f.key:'Luis'}
    assert changed['total_cents'] == 10000 and changed['lines'] == sale['lines']
    assert 'Luis' in repo.history(old['id'])[0]['after_json']
    with pytest.raises(StorageError):
        repo.update_fields(old['id'], {f.key:'Ana'}, expected_sale=sale)
    updated = repo.fields.save(replace(f, name='Responsable', active=False))
    assert repo.fields.list() == []
    assert repo.get(old['id'])['custom_values'] == {f.key:'Luis'}
    repo.fields.save(replace(updated, active=True))
    assert repo.list_sales(SalesFilter(query='lUiS'))[0]['id'] == old['id']
    assert not repo.list_sales(SalesFilter(query='Eva', custom_key=f.key))
    assert repo.create(draft, request_id='new', expected_method=method)['custom_values'][f.key] == 'Ana'


@pytest.mark.parametrize('kind,raw,expected,bad', [
    ('text', '  ABC-012 ', 'ABC-012', 'a'*201),
    ('long', 'A\nB', 'A\nB', 'a'*4001),
    ('number', '-4,50', '-4,50', '12a'),
    ('money', '1.500,05', '1.500,05', '-12'),
    ('date', '2026-02-28', '28/02/2026', '29/02/2026'),
    ('bool', 'si', 'Sí', 'tal vez'),
    ('choice', 'norte', 'Norte', 'Centro'),
], ids=['text', 'long', 'number', 'money', 'date', 'bool', 'choice'])
def test_validation_atomic_and_informational(store, kind, raw, expected, bad):
    from mi_negocio.custom_fields import Field
    cat, settings, repo, method, draft = store
    f = repo.fields.save(Field('Extra', kind, required=True,
                               options=('Norte','Sur') if kind=='choice' else ()))
    for value in (bad, ''):
        with pytest.raises(ValidationError):
            repo.create(draft, request_id='1', expected_method=method, custom_values={f.key:value})
        assert not repo.list_sales()
    saved = repo.create(draft, request_id='1', expected_method=method, custom_values={f.key:raw})
    assert saved['custom_values'] == {f.key:expected}
    assert saved['total_cents'] == 10000 and saved['pending_cents'] == 10000
    with pytest.raises(StorageError):
        repo.create(draft, request_id='1', expected_method=method, custom_values={f.key:'otro'})


def test_quick_pending_and_backup(store, tmp_path):
    from mi_negocio.custom_fields import Field
    cat, settings, repo, method, draft = store
    f = repo.fields.save(Field('Despacho', 'date', required=True))
    quick = QuickEntriesRepository(cat.connection)
    data = dict(quick_sale(), account='1', method=str(method.id))
    row = quick.save('sales', data)
    assert not row['operation_id'] and 'Despacho' in row['error']
    data[f.key] = '12/12/2026'
    row = quick.save('sales', data, row['id'], row['revision'])
    assert row['operation_id']
    create_backup(cat.connection, tmp_path/'test.nimbo', {}, password='prueba de respaldo')
    unpack_backup(tmp_path/'test.nimbo', tmp_path/'restored', password='prueba de respaldo')
    restored = CatalogRepository(tmp_path/'restored'/'catalog.sqlite3')
    try:
        sales = SalesRepository(restored.connection)
        assert sales.fields.list() == [f]
        assert sales.get(row['operation_id'])['custom_values'] == {f.key:'12/12/2026'}
    finally:
        restored.close()


def test_previous_schema_migration(store, tmp_path):
    cat, settings, repo, method, draft = store
    saved = repo.create(draft, request_id='legacy', expected_method=method)
    with cat.connection:
        for table in ('sale_field_values', 'custom_fields', 'hidden_columns'):
            cat.connection.execute(f'DROP TABLE {table}')
        cat.connection.execute('PRAGMA user_version=43')
    cat.close()
    assert check_database(tmp_path/'db')[0] == 43
    upgraded = CatalogRepository(tmp_path/'db')
    try:
        assert SalesRepository(upgraded.connection).create(draft, request_id='legacy', expected_method=method) == saved
    finally:
        upgraded.close()


def test_sales_discovery_columns_edit_search_and_settings(store, qtbot):
    from mi_negocio.ui.sales_page import SalesPage
    from mi_negocio.ui.settings_page import SettingsPage
    cat, settings, repo, method, draft = store
    sale = repo.create(draft, request_id='x', expected_method=method)
    page = SalesPage(cat, settings, repo)
    qtbot.addWidget(page)
    page.resize(1200,720)
    page.show()
    assert page.fields_button.isVisible()
    page.fields_button.click()
    panel = page.dialog.panel
    panel.add.click()
    editor = panel.editor
    editor.name.setText('Despachado por')
    editor.save.click()
    f = repo.fields.list()[0]
    assert f.name == 'Despachado por'
    page.dialog.accept()
    page.tabs.setCurrentIndex(1)
    assert page.table.horizontalHeaderItem(8).text() == 'Despachado por'
    page.table.cellDoubleClicked.emit(0, 8)
    page.dialog.form.inputs[f.key].setText('Ana')
    page.dialog.save.click()
    assert page.table.item(0,8).text() == 'Ana'
    page.scope.setCurrentIndex(page.scope.findData(f.key))
    page.search.setText('Eva')
    assert not page.rows
    page.search.setText('an')
    assert page.rows[0]['id'] == sale['id']
    menu = page.columns_menu()
    next(a for a in menu.actions() if a.text() == 'Despachado por').trigger()
    assert page.table.columnCount() == 8
    assert repo.get(sale['id'])['custom_values'][f.key] == 'Ana'
    prefs = SettingsPage(settings)
    qtbot.addWidget(prefs)
    prefs.navigate('Ventas','fields')
    assert prefs.fields_panel.table.item(0,0).text() == 'Despachado por'


def test_new_sale_required_and_quick_fields(store, qtbot):
    from mi_negocio.custom_fields import Field
    from mi_negocio.ui.sale_dialog import SaleDialog
    from mi_negocio.ui.quick_entry_dialog import QuickEntryDialog
    cat, settings, repo, method, draft = store
    f = repo.fields.save(Field('Lugar', 'choice', options=('Sede','Bodega'), required=True))
    repo.fields.save(Field('Interno', quick=False, on_form=False))
    dialog = SaleDialog(cat, settings, repo)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.customer.setText('Prueba')
    dialog.product.setCurrentIndex(1)
    dialog.add_line.click()
    dialog.method_buttons[1].click()
    dialog.account.setCurrentIndex(1)
    dialog.save.click()
    assert not repo.list_sales() and 'Lugar' in dialog.error.text()
    dialog.custom_form.inputs[f.key].setCurrentIndex(2)
    dialog.save.click()
    assert repo.get(dialog.saved_id)['custom_values'] == {f.key:'Bodega'}
    quick = QuickEntryDialog(cat.connection,'sales')
    qtbot.addWidget(quick)
    assert dict(quick.fields)[f.key] == 'Lugar'
    assert 'Interno' not in dict(quick.fields).values()
    data = dict(quick_sale(), account='1', method=str(method.id))
    for i,(key,_) in enumerate(quick.fields):
        quick.table.item(0,i).setText(data.get(key,''))
    quick.persist()
    column = list(dict(quick.fields)).index(f.key)
    assert quick.table.currentColumn() == column
    quick.table.item(0,column).setText('Sede')
    quick.persist()
    assert repo.get(quick.records[0]['operation_id'])['custom_values'] == {f.key:'Sede'}


def test_opt_in_documents_and_quote_conversion(store):
    from mi_negocio.custom_fields import Field
    from mi_negocio.quotes import QuotesRepository, QuoteDraft
    from mi_negocio.ui.customer_receipt import build_receipt
    from mi_negocio.ui.preferences import DisplayPreferences
    from mi_negocio.ui.sales_report import build_sales_report
    cat, settings, repo, method, draft = store
    public = repo.fields.save(Field('Serie', required=True, receipt=True, report=True))
    internal = repo.fields.save(Field('Privado',default='Nunca mostrar'))
    quotes = QuotesRepository(cat.connection)
    q = quotes.save(QuoteDraft('Cliente',draft.lines))
    with pytest.raises(ValidationError):
        quotes.convert(q['id'],q['revision'],method,1)
    sale = quotes.convert(q['id'],q['revision'],method,1,custom_values={public.key:'SN<123>'})
    assert sale['custom_values'][internal.key] == 'Nunca mostrar'
    for html in (build_receipt(sale,None,DisplayPreferences(),fields=repo.fields.list()),
                 build_sales_report(repo.list_sales(),[],fields=repo.fields.list())):
        assert 'SN&lt;123&gt;' in html and 'Nunca mostrar' not in html


def test_client_and_action_are_visible_with_two_columns(qtbot, store):
    from mi_negocio.custom_fields import Field
    from mi_negocio.ui.sales_page import SalesPage
    from PySide6.QtWidgets import QApplication
    cat, settings, repo, method, draft = store
    repo.fields.save(Field('Despachado por'))
    repo.fields.save(Field('Lugar de despacho'))
    repo.create(draft, request_id='1', expected_method=method)
    page = SalesPage(cat, settings, repo)
    qtbot.addWidget(page)
    page.tabs.setCurrentIndex(1)
    page.resize(1120,750)
    page.show()
    QApplication.processEvents()
    assert page.table.columnWidth(1) >= 135
    assert not page.table.horizontalScrollBar().isVisible()
    repo.fields.save(Field('Nombre de la persona que recibe el paquete'))
    page.refresh_sales()
    QApplication.processEvents()
    assert page.table.columnWidth(1) >= 135


def test_required_fields_reject_archived_and_unknown_changes(store):
    from mi_negocio.custom_fields import Field
    cat, settings, repo, method, draft = store
    f = repo.fields.save(Field('Canal','choice',options=('Local','Web'),required=True))
    sale = repo.create(draft, request_id='x', expected_method=method, custom_values={f.key:'Web'})
    with pytest.raises(ValidationError):
        repo.update_fields(sale['id'], {f.key:''}, expected_sale=sale)
    repo.set_permission('edit',False)
    with pytest.raises(StorageError):
        repo.update_fields(sale['id'], {f.key:'Local'}, expected_sale=sale)
    repo.set_permission('edit',True)
    repo.fields.save(replace(f,active=False))
    with pytest.raises(StorageError):
        repo.update_fields(sale['id'], {f.key:'Local'}, expected_sale=sale)
    with pytest.raises(StorageError):
        repo.fields.save(Field('  CANAL  '))
    repo.set_permission('delete', True)
    repo.delete(sale['id'])
    assert not repo.fields.values([sale['id']])


def test_quick_pending_keeps_existing_value_when_column_is_hidden(store, qtbot):
    from mi_negocio.custom_fields import Field
    from mi_negocio.ui.quick_entry_dialog import QuickEntryDialog
    cat, settings, repo, method, draft = store
    f = repo.fields.save(Field('Lugar','text'))
    quick = QuickEntriesRepository(cat.connection)
    data = dict(quick_sale(), customer='', account='1', method=str(method.id))
    data[f.key] = 'Centro'
    pending = quick.save('sales', data)
    repo.fields.save(replace(f, quick=False))
    d = QuickEntryDialog(cat.connection,'sales')
    qtbot.addWidget(d)
    d.table.item(0,1).setText('Luis')
    d.persist()
    assert repo.get(quick.get(pending['id'])['operation_id'])['custom_values'][f.key] == 'Centro'


def test_quick_pending_with_new_default_and_archived_field(store, qtbot):
    from mi_negocio.custom_fields import Field
    from mi_negocio.ui.quick_entry_dialog import QuickEntryDialog
    cat, settings, repo, method, draft = store
    f = repo.fields.save(Field('Lugar','text'))
    quick = QuickEntriesRepository(cat.connection)
    data = dict(quick_sale(), customer='', account='1', method=str(method.id))
    data[f.key] = 'Centro'
    pending = quick.save('sales', data)
    repo.fields.save(replace(f, active=False))
    g = repo.fields.save(Field('Paquetes','number',default='1',required=True))
    d = QuickEntryDialog(cat.connection,'sales')
    qtbot.addWidget(d)
    assert d.table.item(0,list(dict(d.fields)).index(g.key)).text() == '1'
    d.table.item(0,1).setText('Luis')
    d.persist()
    repo.fields.save(f)
    saved = repo.get(quick.get(pending['id'])['operation_id'])
    assert saved['custom_values'] == {g.key:'1', f.key:'Centro'}


def test_quote_form_can_cancel_before_creating_sale(store, qtbot):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from mi_negocio.custom_fields import Field
    from mi_negocio.quotes import QuotesRepository, QuoteDraft
    from mi_negocio.ui.quotes_page import QuotesPage
    from mi_negocio.ui.preferences import DisplayPreferences
    cat, settings, repo, method, draft = store
    f = repo.fields.save(Field('Referencia', required=True))
    qrepo = QuotesRepository(cat.connection)
    quote = qrepo.save(QuoteDraft('Cliente', draft.lines))
    d = QuotesPage(cat,settings,DisplayPreferences())
    qtbot.addWidget(d)
    d.show()
    d.table.selectRow(0)
    QTimer.singleShot(0,lambda: QApplication.activeModalWidget().reject())
    d.convert.click()
    assert not repo.list_sales() and d.convert.isEnabled()
    def fill():
        form = QApplication.activeModalWidget()
        form.form.inputs[f.key].setText('Almacén 12')
        form.save.click()
    QTimer.singleShot(0,fill)
    d.convert.click()
    assert repo.get(qrepo.get(quote['id'])['sale_id'])['custom_values'] == {f.key:'Almacén 12'}


def test_manager_validation_and_standard_columns(store, qtbot):
    from mi_negocio.ui.sales_page import SalesPage
    cat, settings, repo, method, draft = store
    page = SalesPage(cat,settings,repo)
    qtbot.addWidget(page)
    page.show()
    page.tabs.setCurrentIndex(1)
    menu = page.columns_menu()
    next(a for a in menu.actions() if a.text() == 'Factura').trigger()
    assert page.table.isColumnHidden(2)
    next(a for a in menu.actions() if a.text().startswith('+ Agregar campo')).trigger()
    panel = page.dialog.panel
    editor = panel.editor
    editor.name.setText('Operador')
    editor.kind.setCurrentIndex(editor.kind.findData('choice'))
    editor.options.setPlainText('Ana\nANA')
    editor.save.click()
    assert editor.error.text() and not repo.fields.list()
    editor.options.setPlainText('Ana\nLuis')
    editor.default.setText('Luisa')
    editor.save.click()
    assert editor.error.text() and not repo.fields.list()
    editor.default.setText('Ana')
    editor.save.click()
    assert repo.fields.list()[0].options == ('Ana','Luis')
    panel.active.click()
    assert not repo.fields.list()
    panel.active.click()
    assert repo.fields.list()[0].name == 'Operador'
    assert page.table.isColumnHidden(2)
    page.dialog.reject()


def test_no_column_name_collision_or_mistaken_accounting_column(store):
    from mi_negocio.custom_fields import Field
    cat, settings, repo, method, draft = store
    for name in ('   ', 'Cliente', 'Total · COP', '  Fecha  ', 'Estado'):
        with pytest.raises(StorageError):
            repo.fields.save(Field(name))
