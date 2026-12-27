import json
from zipfile import ZipFile

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from mi_negocio.backup_archive import check_database
from mi_negocio.repository import CatalogRepository
from mi_negocio.sales import SalesFilter
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.storage import StorageError
from mi_negocio.ui.customer_receipt import build_receipt
from mi_negocio.ui.preferences import DisplayPreferences
from mi_negocio.ui.sale_detail_dialog import SaleDetailDialog
from mi_negocio.ui.sale_dialog import SaleDialog
from mi_negocio.ui.sales_page import SalesPage
from menu_helpers import menu_actions
from test_custom_fields import store
from test_quick_entries import sale as quick_sale


def test_internal_note_after_close_revision_and_trash(store):
    cat, settings, repo, method, draft = store
    sale = repo.create(draft, request_id='new', expected_method=method, internal_note='  Entrega especial ')
    key = sale['id']
    assert sale['internal_note'] == 'Entrega especial'
    assert repo.create(draft, request_id='new', expected_method=method, internal_note='Entrega especial') == sale
    with pytest.raises(StorageError):
        repo.create(draft, request_id='new', expected_method=method, internal_note='Cambio')
    closed = repo.close_products(key, expected_sale=sale)
    text = 'Coordinar entrega\nLlamar antes del jueves'
    updated = repo.update_note(key, text, expected_sale=closed)
    assert updated == dict(closed, internal_note=text)
    assert json.loads(repo.history(key)[0]['after_json'])['internal_note'] == text
    with pytest.raises(StorageError, match='cambió'):
        repo.update_note(key, 'Otra', expected_sale=closed)
    assert [row['id'] for row in repo.list_sales(SalesFilter(query='JUEVES'))] == [key]
    repo.set_permission('delete', True)
    repo.delete(key)
    repo.trash.restore(key)
    assert repo.get(key) == updated
    repo.set_permission('edit', False)
    with pytest.raises(StorageError, match='deshabilitada'):
        repo.update_note(key, '', expected_sale=updated)
    repo.set_permission('edit', True)
    cleared = repo.update_note(key, '', expected_sale=updated)
    assert not cleared['internal_note']
    cancelled = repo.cancel(key)
    with pytest.raises(StorageError, match='anulada'):
        repo.update_note(key, text, expected_sale=cancelled)


def test_legacy_trash_without_note(store, tmp_path):
    cat, _, repo, method, draft = store
    sale = repo.create(draft, request_id='old', expected_method=method)
    repo.set_permission('delete', True)
    repo.delete(sale['id'])
    with cat.connection as db:
        snapshot = json.loads(db.execute('SELECT snapshot FROM sale_trash').fetchone()[0])
        del snapshot['sales'][0]['internal_note']
        db.execute('UPDATE sale_trash SET snapshot=?', (json.dumps(snapshot),))
        db.execute('ALTER TABLE sales DROP COLUMN internal_note')
        db.execute('PRAGMA user_version=46')
    cat.close()
    assert check_database(tmp_path/'db')[0] == 46
    reopened = CatalogRepository(tmp_path/'db')
    try:
        repo = SalesRepository(reopened.connection)
        repo.trash.restore(sale['id'])
        assert repo.get(sale['id']) == sale
    finally:
        reopened.close()


def enter_note(text):
    editor = QApplication.activeModalWidget()
    editor.editor.setPlainText(text)
    editor.save.click()


def test_new_sale_detail_and_private_documents(store, qtbot, tmp_path):
    cat, settings, repo, method, draft = store
    form = SaleDialog(cat, settings, repo)
    qtbot.addWidget(form)
    form.show()
    QTimer.singleShot(0, lambda: enter_note('Bodega Azul'))
    form.note_button.click()
    assert not repo.list_sales()
    form.customer.setText('Ana')
    form.product.setCurrentIndex(1)
    form.add_line.click()
    form.method_buttons[1].click()
    form.account.setCurrentIndex(1)
    form.save.click()
    sale = repo.get(form.saved_id)
    assert sale['internal_note'] == 'Bodega Azul'
    for payment in (None, sale['payments'][0]):
        assert 'Bodega Azul' not in build_receipt(sale, payment, DisplayPreferences())
    detail = SaleDetailDialog(sale['id'], settings, repo)
    qtbot.addWidget(detail)
    detail.show()
    assert 'Bodega Azul' in detail.note_button.toolTip()
    QTimer.singleShot(0, lambda: enter_note('Ruta privada'))
    detail.note_button.click()
    assert repo.get(sale['id'])['internal_note'] == 'Ruta privada'
    detail.close()
    page = SalesPage(cat, settings, repo)
    qtbot.addWidget(page)
    page.show()
    page.tabs.setCurrentIndex(1)
    page.search.setText('ruta')
    assert 'Ruta privada' in page.table.item(0, 1).toolTip()
    menu_actions(page.sale_menu(sale['id']))['Editar nota interna'].trigger()
    assert page.dialog.editor.toPlainText() == 'Ruta privada'
    page.dialog.reject()
    page.open_sheet(sale_id=sale['id'])
    sheet = page.registered
    sheet.filters['internal_note'].setText('privada')
    assert sheet.model.rowCount() == 1
    path = tmp_path/'ventas.xlsx'
    sheet.model.export(path)
    with ZipFile(path) as book:
        assert not any(b'Ruta privada' in book.read(name) for name in book.namelist())
    sheet.edit_cell(sheet.model.index(0, sheet.model.keys.index('internal_note')))
    sheet.dialog.editor.setPlainText('Recoger en tienda')
    sheet.dialog.save.click()
    assert repo.get(sale['id'])['internal_note'] == 'Recoger en tienda'
    assert sheet.model.rowCount() == 0


def test_quick_note_and_undo_animation(store, qtbot):
    cat, settings, repo, method, draft = store
    page = SalesPage(cat, settings, repo)
    qtbot.addWidget(page)
    page.show()
    page.tabs.setCurrentIndex(page.registered_tab)
    sheet = page.registered
    sheet.more_fields.setChecked(True)
    values = dict(quick_sale(), account='1', method=str(method.id), internal_note='Entrega mañana')
    for i, (key, _) in enumerate(sheet.fields):
        if key in values:
            sheet.table.item(0, i).setText(values[key])
    sheet.persist()
    row, = repo.list_sales()
    assert row['internal_note'] == 'Entrega mañana'
    repo.set_permission('delete', True)
    repo.delete(row['id'])
    undo = page.undo_sale
    undo.offer(row['id'])
    assert undo.timer.interval() == 30000 and undo.button.objectName() == 'undoAction'
    assert undo.pulse.loopCount() == 2 and undo.pulse.totalDuration() < 2000
    undo.pulse.setCurrentTime(425)
    assert undo.button.graphicsEffect().color().alpha() > 0
    undo.button.click()
    assert not undo.timer.isActive() and not undo.isVisible()
    assert undo.button.graphicsEffect().color().alpha() == 0
    assert repo.get(row['id'])['internal_note'] == 'Entrega mañana'
