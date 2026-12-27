from menu_helpers import menu_actions
from datetime import date, datetime, timedelta
import pytest

from mi_negocio.sales import SaleLineInput, SaleDraft
from mi_negocio.storage import StorageError
from test_sale_management import setup_sale


def test_deadline_rechecked_on_save_and_collection_stays_open(tmp_path, monkeypatch):
    c, repo, settings, p, inv, method, sale = setup_sale(tmp_path)
    from mi_negocio import sale_editing
    line = SaleLineInput(p.id, 1, 30000)
    unpaid = repo.create(SaleDraft(date.today(), '', (line,), method.id, 1, customer_name='Ana'),
                         request_id='two', expected_method=method)
    midnight = datetime.combine(date.today()+timedelta(days=1), datetime.min.time()).astimezone()
    monkeypatch.setattr(sale_editing, 'now', lambda: midnight - timedelta(seconds=1))
    assert not repo.product_edit_block(unpaid)
    monkeypatch.setattr(sale_editing, 'now', lambda: midnight)
    with pytest.raises(StorageError, match='plazo'):
        repo.save_detail(unpaid['id'], invoice_ref='', has_withholding=False, tracking_number='',
                         lines=(line, line), expected_sale=unpaid)
    with pytest.raises(StorageError, match='plazo'):
        repo.add_products(sale['id'], (line,), expected_sale=sale)
    repo.add_payment(unpaid['id'], 30000, date.today(), 1, request_id='after')
    assert repo.get(unpaid['id'])['received']
    assert inv.rows()[0]['available'] == 2
    c.close()


def test_added_products_keep_payments_and_stock_atomic(tmp_path):
    c, repo, settings, p, inv, method, sale = setup_sale(tmp_path)
    line = SaleLineInput(p.id, 1, 30000)
    key = sale['id']
    initial_changes = len(repo.history(key))
    with pytest.raises(StorageError):
        repo.add_products(key, (SaleLineInput(p.id, 4, 50000),), expected_sale=sale)
    assert repo.get(key) == sale
    changed = repo.add_products(key, (line,), expected_sale=sale)
    assert changed['payments'] == sale['payments']
    assert changed['partial'] and changed['pending_cents'] == 30000
    assert inv.rows()[0]['available'] == 2
    with pytest.raises(StorageError, match='cambió'):
        repo.add_products(key, (line,), expected_sale=sale)
    changed = repo.add_products(key, (line,), expected_sale=changed)
    assert changed['pending_cents'] == 60000 and len(repo.history(key)) == initial_changes + 2
    repo.close_products(key, expected_sale=changed)
    repo.set_edit_policy('days', 10, True)
    with pytest.raises(StorageError, match='cerrada'):
        repo.add_products(key, (line,), expected_sale=repo.get(key))
    repo.add_payment(key, 60000, date.today(), 1, request_id='rest')
    final = repo.get(key)
    assert final['received'] and final['paid_commission_cents'] == 1000
    repo.cancel(key)
    assert inv.rows()[0]['available'] == 5
    c.close()


def test_policy_persists_and_respects_invoice(tmp_path, monkeypatch):
    c, repo, settings, p, inv, method, sale = setup_sale(tmp_path)
    from mi_negocio import sale_editing
    from mi_negocio.repository import CatalogRepository
    from mi_negocio.sales_repository import SalesRepository
    repo.set_edit_policy('hours24', 3, False)
    c.close()
    c = CatalogRepository(tmp_path/'db')
    repo = SalesRepository(c.connection)
    assert repo.product_edit_block(sale)
    repo.set_edit_policy('hours24', 3, True)
    end = datetime.fromisoformat(sale['registered_at']) + timedelta(hours=24)
    monkeypatch.setattr(sale_editing, 'now', lambda: end - timedelta(seconds=1))
    assert not repo.product_edit_block(sale)
    monkeypatch.setattr(sale_editing, 'now', lambda: end)
    assert repo.product_edit_block(sale)
    repo.set_edit_policy('days', 3, True)
    assert not repo.product_edit_block(sale)
    repo.update_invoice(sale['id'], 'F-1')
    with pytest.raises(StorageError, match='factura'):
        repo.add_products(sale['id'], (SaleLineInput(p.id, 1, 30000),),
                          expected_sale=repo.get(sale['id']))
    c.close()


def test_menu_add_products_then_collect_and_close(tmp_path, qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from mi_negocio.ui.sales_page import SalesPage
    from mi_negocio.ui.receipt_dialog import ReceiptDialog
    c, repo, settings, p, inv, method, sale = setup_sale(tmp_path)
    page = SalesPage(c, settings, repo)
    qtbot.addWidget(page)

    def actions():
        return menu_actions(page.build_sale_menu(0))

    assert not actions()['Editar productos'].isEnabled()
    actions()['Agregar productos o accesorios'].trigger()
    dialog = page.dialog
    product, qty, price, remove = dialog.rows[0]
    product.setCurrentIndex(product.findData(p.id))
    assert '3.000,00' in dialog.summary.text()
    dialog.collect.click()
    assert isinstance(page.dialog, ReceiptDialog)
    assert page.dialog.sale['pending_cents'] == 100000
    page.dialog.reject()
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.Yes)
    actions()['Cerrar edición de productos'].trigger()
    assert not actions()['Agregar productos o accesorios'].isEnabled()
    assert actions()['Cobrar saldo restante'].isEnabled()
    c.close()


def test_edit_settings(tmp_path, qtbot):
    from mi_negocio.ui.settings_page import SettingsPage
    c, repo, settings, p, inv, method, sale = setup_sale(tmp_path)
    page = SettingsPage(settings)
    qtbot.addWidget(page)
    assert page.edit_window.currentData() == 'end_day'
    page.edit_window.setCurrentIndex(page.edit_window.findData('days'))
    page.edit_days.setValue(5)
    page.allow_paid_products.click()
    assert repo.edit_policy() == dict(mode='days', days=5, allow_paid=0)
    c.close()


def test_addition_with_vat_discount_and_withholding_keeps_payment_receipt(tmp_path):
    from mi_negocio.sales import ReceiptInput
    c, repo, settings, p, inv, method, _ = setup_sale(tmp_path)
    line = SaleLineInput(p.id, 1, 100000)
    sale = repo.create(SaleDraft(date.today(), '', (line,), method.id, 1, customer_name='Ana',
                                 vat_enabled=True, has_withholding=True, discount_bps=1000),
                       request_id='discount', expected_method=method,
                       receipt=ReceiptInput(date.today(), 1, 1000), initial_payment_cents=50000)
    key = sale['id']
    first = sale['payments'][0]
    changed = repo.add_products(key, (line,), expected_sale=sale)
    assert changed['lines'][0] == sale['lines'][0]
    assert changed['total_cents'] == 214200 and changed['pending_cents'] == 164200
    assert changed['discount_cents'] == 20000 and changed['vat_cents'] == 34200
    assert repo.receipt_data(key)[0]['total_cents'] == 214200
    assert repo.receipt_data(key, first['id'])[0]['total_cents'] == 107100
    final = repo.add_payment(key, 164200, date.today(), 1, request_id='rest')
    assert final['payments'][0] == first
    assert final['paid_withholding_cents'] == 5355 and final['paid_commission_cents'] == 1000
    assert final['received'] and inv.rows()[0]['available'] == 1
    c.close()


def test_old_database_and_manual_close_survive_restart(tmp_path):
    from mi_negocio.backup_archive import check_database
    from mi_negocio.repository import CatalogRepository
    from mi_negocio.sales_repository import SalesRepository
    c, repo, settings, p, inv, method, sale = setup_sale(tmp_path)
    with c.connection:
        c.connection.execute('DROP TABLE sale_edit_policy')
        c.connection.execute('ALTER TABLE sales DROP COLUMN registered_at')
        c.connection.execute('ALTER TABLE sales DROP COLUMN products_closed_at')
        c.connection.execute('PRAGMA user_version=42')
    c.close()
    path = tmp_path/'db'
    assert check_database(path)[0] == 42
    c = CatalogRepository(path)
    repo = SalesRepository(c.connection)
    old = repo.get(sale['id'])
    assert old['registered_at'] is None and old['payments'] == sale['payments']
    repo.close_products(old['id'], expected_sale=old)
    c.close()
    assert check_database(path)[0] == 50
    c = CatalogRepository(path)
    repo = SalesRepository(c.connection)
    assert 'cerrada' in repo.product_edit_block(repo.get(old['id']))
    c.close()


def test_calendar_days_and_product_guards(tmp_path):
    c, repo, settings, p, inv, method, _ = setup_sale(tmp_path)
    line = SaleLineInput(p.id, 1, 30000)
    previous = repo.create(SaleDraft(date.today()-timedelta(days=1), '', (line,), method.id, 1,
                                     customer_name='Ana'), request_id='yesterday', expected_method=method)
    assert repo.product_edit_block(previous)
    repo.set_edit_policy('days', 2, True)
    assert not repo.product_edit_block(previous)
    repo.set_permission('edit', False)
    with pytest.raises(StorageError, match='desactivada'):
        repo.add_products(previous['id'], (line,), expected_sale=previous)
    repo.set_permission('edit', True)
    cancelled = repo.cancel(previous['id'])
    with pytest.raises(StorageError, match='anulada'):
        repo.add_products(previous['id'], (line,), expected_sale=cancelled)
    c.close()


def test_double_click_detail_additions_refresh_saved_sale(qtbot, tmp_path, monkeypatch):
    from mi_negocio.ui.sale_detail_dialog import SaleDetailDialog
    from mi_negocio.ui.sale_lines_dialog import SaleLinesDialog
    c, repo, settings, p, inv, method, sale = setup_sale(tmp_path)
    detail = SaleDetailDialog(sale['id'], settings, repo)
    qtbot.addWidget(detail)

    def add_accessory(dialog):
        dialog.rows[0][0].setCurrentIndex(1)
        dialog.apply()
        return dialog.result()

    monkeypatch.setattr(SaleLinesDialog, 'exec', add_accessory)
    detail.edit_products.click()
    assert detail.products.count() == 2
    assert detail.sale['pending_cents'] == 100000
    assert '1.000,00' in detail.recorded_receipt.text()
    assert detail.add_payment_button.isEnabled()
    c.close()
