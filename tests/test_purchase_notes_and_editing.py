from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
import json

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from mi_negocio import purchases_repository
from mi_negocio.backup_archive import check_database
from mi_negocio.purchase_receipts_repository import PurchaseReceiptsRepository
from mi_negocio.purchases import PurchasesFilter
from mi_negocio.purchases_repository import PurchasesRepository, draft_from_record
from mi_negocio.repository import CatalogRepository
from mi_negocio.storage import StorageError
from test_purchases_repository import setup


def clock(monkeypatch, instant):
    monkeypatch.setattr(purchases_repository, 'now', lambda: instant.astimezone(timezone.utc).isoformat())


def test_purchase_closes_at_local_midnight_even_if_backdated(setup, monkeypatch):
    cat, repo, draft = setup
    midnight = datetime.combine(date.today(), time.min)
    clock(monkeypatch, midnight - timedelta(minutes=5))
    row = repo.create(replace(draft, purchased_on=date.today()-timedelta(days=10)), request_id='backdated')
    assert repo.edit_policy()['mode'] == 'end_day'
    clock(monkeypatch, midnight - timedelta(seconds=1))
    updated = repo.update(row['id'], replace(draft_from_record(row), reference='Original'), expected_revision=1)
    clock(monkeypatch, midnight)
    with pytest.raises(StorageError, match='plazo'):
        repo.update(row['id'], draft, expected_revision=2)
    assert repo.get(row['id']) == updated
    PurchaseReceiptsRepository(cat.connection).receive(row['id'], date.today(), expected_revision=2)
    received = repo.update_note(row['id'], 'Recibida', expected_revision=3)
    assert received['receipt'] and received['internal_note'] == 'Recibida'
    with pytest.raises(StorageError, match='plazo'):
        repo.update(row['id'], replace(draft_from_record(received), reference='Otro pedido'), expected_revision=4)


def test_purchase_edit_policy_modes_do_not_extend_on_update(setup, monkeypatch):
    cat, repo, draft = setup
    start = datetime.combine(date.today(), time(15))
    clock(monkeypatch, start)
    row = repo.create(draft, request_id='policy')
    key = row['id']
    for mode, days in [('days', 0), ('days', 366), ('invalid', 1)]:
        with pytest.raises(StorageError):
            repo.set_edit_policy(mode, days)
    repo.set_edit_policy('hours24', 2)
    clock(monkeypatch, start+timedelta(hours=23))
    repo.update(key, draft, expected_revision=1)
    clock(monkeypatch, start+timedelta(hours=24))
    with pytest.raises(StorageError, match='plazo'):
        repo.update(key, draft, expected_revision=2)
    repo.set_edit_policy('days', 2)
    repo.update(key, draft, expected_revision=2)
    clock(monkeypatch, datetime.combine(start.date()+timedelta(days=2), time.min))
    with pytest.raises(StorageError, match='plazo'):
        repo.update(key, draft, expected_revision=3)


def test_note_history_search_stale_trash_and_cancellation(setup):
    cat, repo, draft = setup
    row = repo.create(draft, request_id='notes', internal_note=' Avisar a Pedro ')
    key = row['id']
    assert repo.list_purchases(PurchasesFilter(query='PEDRO')) == [row]
    with pytest.raises(StorageError):
        repo.create(draft, request_id='notes', internal_note='Otro')
    note = 'Consultar al proveedor\nGuía pendiente'
    changed = repo.update_note(key, note, expected_revision=1)
    assert changed['revisions'][-1]['snapshot']['internal_note'] == 'Avisar a Pedro'
    assert changed['total_cents'] == row['total_cents'] and changed['lines'] == row['lines']
    assert repo.update_note(key, note, expected_revision=2) == changed
    with pytest.raises(StorageError, match='cambió'):
        repo.update_note(key, 'Omitir', expected_revision=1)
    repo.trash.set_enabled(True)
    repo.delete(key, expected_revision=2)
    repo.trash.restore(key)
    assert repo.get(key) == changed
    assert not repo.update_note(key, '', expected_revision=2)['internal_note']
    repo.cancel(key, 'Error', expected_revision=3)
    with pytest.raises(StorageError, match='anulada'):
        repo.update_note(key, note, expected_revision=4)


def test_old_purchase_in_trash(setup, tmp_path):
    cat, repo, draft = setup
    row = repo.create(draft, request_id='old')
    repo.trash.set_enabled(True)
    repo.delete(row['id'], expected_revision=1)
    with cat.connection as db:
        snapshot = json.loads(db.execute('SELECT snapshot FROM operation_trash').fetchone()[0])
        del snapshot['purchases'][0]['internal_note']
        db.execute('UPDATE operation_trash SET snapshot=?', (json.dumps(snapshot),))
        db.execute('ALTER TABLE purchases DROP COLUMN internal_note')
        db.execute('DROP TABLE purchase_edit_policy')
        db.execute('PRAGMA user_version=47')
    cat.close()
    path = tmp_path/'db.sqlite3'
    assert check_database(path)[0] == 47
    restored = CatalogRepository(path)
    try:
        repo = PurchasesRepository(restored.connection)
        repo.trash.restore(row['id'])
        assert repo.get(row['id']) == row
        assert repo.edit_policy()['mode'] == 'end_day'
    finally:
        restored.close()


def test_add_accessory_to_existing_order_and_receive_once(setup, qtbot):
    from mi_negocio.catalog import ProductInput, validate_product
    from mi_negocio.ui.purchases_page import PurchasesPage
    from mi_negocio.ui.operation_trash import operation_menu
    from mi_negocio.inventory_repository import InventoryRepository

    cat, repo, draft = setup
    accessory = cat.create(validate_product(ProductInput('002', 'Accesorio', 'product', '75')))
    key = repo.create(draft, request_id='order')['id']
    page = PurchasesPage(cat, repo)
    qtbot.addWidget(page)
    page.show()
    assert not page.add_product.isEnabled()
    page.table.setCurrentItem(page.table.topLevelItem(0).child(0))
    assert page.add_product.isEnabled()
    page.add_product.click()
    form = page.dialog
    line = form.line_dialog
    assert line.isVisible() and line.quantity.isEnabled()
    line.product.setCurrentIndex(line.product.findData(accessory.id))
    line.amount.setText('75')
    line.accept_line()
    assert len(form.lines) == 2
    form.save_button.click()
    assert not form.isVisible(), form.error.text()
    order, = repo.list_purchases()
    assert order['id'] == key and order['total_cents'] == 27500
    assert order['quantity'] == 3 and not order['receipt']
    inventory = InventoryRepository(cat.connection)
    assert sum(item['in_transit'] for item in inventory.rows()) == 3
    page.table.setCurrentItem(page.table.topLevelItem(0))
    page.open_receipt()
    assert page.dialog.lines.rowCount() == 2
    page.dialog.confirm.click()
    assert sum(item['in_transit'] for item in inventory.rows()) == 0
    page.table.setCurrentItem(page.table.topLevelItem(0))
    assert not page.add_product.isEnabled() and 'recibido' in page.add_product.toolTip()
    order = repo.get(key)
    assert order['received_quantity'] == 3
    menu = operation_menu(page, repo, order, lambda: None)
    assert not next(a for a in menu.actions() if 'Agregar productos' in a.text()).isEnabled()
    saved = draft_from_record(order)
    with pytest.raises(StorageError, match='recibida'):
        repo.update(key, replace(saved, lines=saved.lines+draft.lines), expected_revision=3)
    assert repo.get(key) == order


def test_settings_close_open_form_preserve_notes_and_costs(qtbot, setup, monkeypatch):
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.ui.settings_page import SettingsPage
    from mi_negocio.ui.purchase_dialog import PurchaseDialog
    from mi_negocio.purchases import PurchaseCostInput

    cat, repo, draft = setup
    start = datetime.combine(date.today(), time(14))
    clock(monkeypatch, start)
    settings = SettingsPage(SettingsRepository(cat.connection))
    qtbot.addWidget(settings)
    assert settings.purchase_edit_window.currentData() == 'end_day'
    settings.purchase_edit_window.setCurrentIndex(settings.purchase_edit_window.findData('days'))
    settings.purchase_edit_days.setValue(3)
    assert repo.edit_policy() == {'mode': 'days', 'days': 3}

    def enter_note():
        dialog = QApplication.activeModalWidget()
        dialog.editor.setPlainText('Entregar en bodega')
        dialog.save.click()

    new = PurchaseDialog(cat, repo)
    qtbot.addWidget(new)
    new.show()
    new.supplier.setText('Tienda')
    new.lines = list(draft.lines)
    new.refresh_lines()
    QTimer.singleShot(0, enter_note)
    new.note_button.click()
    new.save()
    row, = repo.list_purchases()
    assert row['internal_note'] == 'Entregar en bodega'
    key = row['id']
    clock(monkeypatch, start + timedelta(days=2))
    dialog = PurchaseDialog(cat, repo, purchase_id=key)
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.add_line.isEnabled()
    clock(monkeypatch, start + timedelta(days=3))
    dialog.edit_timer.timeout.emit()
    assert not dialog.add_line.isEnabled() and dialog.open_line_editor() is None
    assert not dialog.supplier.isEnabled() and not dialog.products_panel.isEnabled()
    assert dialog.cost_editor.isEnabled() and dialog.note_button.isEnabled()
    dialog.tracking.setText('ENV-123')
    dialog.save()
    assert not dialog.isVisible(), dialog.error.text()
    changed = repo.get(key)
    assert changed['tracking_number'] == 'ENV-123'
    cost = PurchaseCostInput('taxes', '', 200)
    result = repo.update(key, replace(draft_from_record(changed), costs=(cost,)), expected_revision=2)
    assert result['total_cents'] == 20200
    with pytest.raises(StorageError, match='plazo'):
        repo.update(key, replace(draft_from_record(result), lines=draft_from_record(result).lines+draft.lines),
                    expected_revision=3)
