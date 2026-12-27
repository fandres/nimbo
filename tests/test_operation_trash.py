from datetime import date
import pytest

from mi_negocio.expenses import ExpenseDraft
from mi_negocio.expenses_repository import ExpensesRepository
from mi_negocio.fifo_repository import reconstruct_fifo
from mi_negocio.money_repository import MoneyRepository
from mi_negocio.monthly_expenses import MonthlyExpenses
from mi_negocio.purchases_repository import PurchasesRepository
from mi_negocio.purchase_receipts_repository import PurchaseReceiptsRepository
from mi_negocio.storage import StorageError
from test_inventory_repository import ctx, start, sell, balance
from test_fifo_repository import valued_buy


def expense(cat, request='first'):
    repo = ExpensesRepository(cat.connection)
    category = repo.save_category(None, request)
    return repo.save(ExpenseDraft(request, 10000, date.today(), category, date.today(), 1), request_id=request)


def net(cat):
    return MoneyRepository(cat.connection).summary(date.today(), date.today())['net']


def test_restore_received_purchase_with_payments(ctx):
    cat, p, _, inv = ctx
    start(inv)
    repo = PurchasesRepository(cat.connection)
    row, receipt = valued_buy(cat, p, 2, 100, 'buy')
    money = MoneyRepository(cat.connection)
    payment = money.add('purchase_payment', date.today(), 200, 'Pago', 1,
                        request_id='payment', purchase_id=row['id'], purchase_category='merchandise')
    with pytest.raises(StorageError):
        repo.delete(row['id'], expected_revision=row['revision'])
    repo.trash.set_enabled(True)
    repo.delete(row['id'], expected_revision=row['revision'])
    assert not repo.list_purchases() and net(cat) == 0 and balance(inv, p) == 0
    assert reconstruct_fifo(cat.connection).available(p.id) == 0
    other, received = valued_buy(cat, p, 1, 300, 'next')
    assert other['id'] > row['id'] and received['id'] > receipt['id']
    added = money.add('contribution', date.today(), 50, 'Capital', to_account=1, request_id='new')
    assert added['id'] > payment['id']
    repo.trash.restore(row['id'])
    assert repo.get(row['id']) == row
    assert net(cat) == -150 and balance(inv, p) == 3
    repo.delete(row['id'], expected_revision=row['revision'])
    repo.trash.restore(row['id'])
    sale = sell(cat,p)
    ledger = reconstruct_fifo(cat.connection)
    assert ledger.value(sale['id'],p.id)['cost_cents'] == 100
    assert ledger.available(p.id) == balance(inv,p) == 2
    with pytest.raises(StorageError, match='ventas'):
        repo.delete(row['id'], expected_revision=row['revision'])
    assert not repo.trash.list() and repo.get(row['id']) == row and net(cat) == -150


def test_baseline_and_stale_receipt_protected(ctx):
    cat,p,_,inv = ctx
    row, receipt = valued_buy(cat,p,2,100,'base')
    start(inv,mode='receipts')
    repo = PurchasesRepository(cat.connection)
    repo.trash.set_enabled(True)
    for rev in (1, row['revision']):
        with pytest.raises(StorageError):
            repo.delete(row['id'],expected_revision=rev)
    assert not repo.trash.list() and balance(inv,p)==2


def test_expense_restore_and_expire(ctx, monkeypatch):
    from mi_negocio import operation_trash
    cat,*_ = ctx
    repo = ExpensesRepository(cat.connection)
    row = expense(cat)
    assert repo.trash.days()==30
    with pytest.raises(StorageError):
        repo.delete(row['id'],expected_revision=row['revision'])
    repo.trash.set_enabled(True)
    repo.trash.set_days(3)
    repo.delete(row['id'],expected_revision=row['revision'])
    assert net(cat)==0 and not repo.history(row['id'])
    other = expense(cat,'second')
    assert other['id']>row['id']
    repo.trash.restore(row['id'])
    assert net(cat)==-20000 and repo.get(row['id'])==row and repo.history(row['id'])
    with pytest.raises(StorageError):
        repo.trash.restore(row['id'])
    repo.delete(row['id'],expected_revision=row['revision'])
    item = repo.trash.list()[0]
    assert item['expires_at']-item['deleted_at']==3*86400
    monkeypatch.setattr(operation_trash,'now',lambda:item['expires_at'])
    with pytest.raises(StorageError):
        repo.trash.restore(row['id'])
    assert not repo.trash.list() and net(cat)==-10000


def test_monthly_expense_roundtrip(ctx):
    cat,*_=ctx
    monthly=MonthlyExpenses(cat.connection)
    monthly.set_enabled(True)
    repo=ExpensesRepository(cat.connection)
    repo.trash.set_enabled(True)
    template=monthly.templates()[0]['id']
    month=date.today().strftime('%Y-%m')
    data=dict(template_id=template, amount_cents=1000, paid=True, paid_on=str(date.today()), account_id=1)
    entry=monthly.save(month,[data])[template]
    repo.delete(entry['expense_id'],expected_revision=1)
    assert template not in monthly.entries(month)
    repo.trash.restore(entry['expense_id'])
    assert monthly.entries(month)[template]==entry


def test_shared_undo_and_permissions(qtbot, ctx, monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import Qt
    from mi_negocio.ui.main_window import MainWindow
    from mi_negocio.ui.sale_trash import TrashDialog
    cat,p,_,inv=ctx
    start(inv)
    order,_=valued_buy(cat,p,2,500,'test')
    spent=expense(cat)
    window=MainWindow(cat)
    qtbot.addWidget(window)
    window.show()
    monkeypatch.setattr(QMessageBox,'warning',lambda *args:QMessageBox.Yes)
    for module,page,section,repo in [
            ('purchases',window.purchases_page,'purchase_trash',window.purchases_page.purchases),
            ('expenses',window.expenses_page,'expense_trash',window.expenses_page.repository)]:
        window.navigate(module)
        page.trash_button.click()
        page.findChild(TrashDialog).permissions_button.click()
        assert window.settings_page.current[1]==section and not repo.trash.enabled()
        settings=window.settings_page.editors[section]
        settings.enabled.click()
        settings.days.setValue(10)
        assert repo.trash.enabled() and repo.trash.days()==10
        window.navigate(module)
        if module=='purchases':
            page._open(order['id'])
        else:
            page._open_dialog(spent['id'])
        page.dialog.delete_button.click()
        QApplication.processEvents()
        assert page.undo.isVisible() and page.undo.timer.interval()==30000
        assert not window.sales_page.undo_sale.isVisible()
    assert not window.purchases_page.undo.isVisible()
    assert net(cat)==0 and balance(inv,p)==0
    window.activateWindow()
    QApplication.processEvents()
    qtbot.keyClick(window,Qt.Key_Z,Qt.ControlModifier)
    assert net(cat)==-10000 and balance(inv,p)==0
    window.navigate('purchases')
    page=window.purchases_page
    page.trash_button.click()
    dialog=next(d for d in page.findChildren(TrashDialog) if d.isVisible())
    dialog.table.selectRow(0)
    dialog.restore_button.click()
    assert dialog.table.rowCount()==0 and balance(inv,p)==2
    assert page.rows[0]['id']==order['id']
    dialog.close()
    window.close()


def test_context_delete_and_derived_guard(qtbot,ctx,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from mi_negocio.ui.main_window import MainWindow
    from mi_negocio.ui.operation_trash import operation_menu
    cat,p,_,inv=ctx
    spent=expense(cat)
    window=MainWindow(cat)
    qtbot.addWidget(window)
    window.show()
    window.navigate('expenses')
    page=window.expenses_page
    page.tabs.setCurrentIndex(1)
    row=page.rows[0]
    def delete_action(record):
        return operation_menu(page,page.repository,record,lambda:None).actions()[-1]
    assert not delete_action(row).isEnabled()
    page.repository.trash.set_enabled(True)
    for origin in ('sale','loan','card'):
        assert not delete_action(dict(row,origin=origin)).isEnabled()
    monkeypatch.setattr(QMessageBox,'warning',lambda *args:QMessageBox.No)
    delete_action(row).trigger()
    assert not page.undo.isVisible() and net(cat)==-10000
    monkeypatch.setattr(QMessageBox,'warning',lambda *args:QMessageBox.Yes)
    delete_action(row).trigger()
    assert page.undo.isVisible() and net(cat)==0
    page.undo.button.click()
    assert page.repository.get(spent['id'])==spent
    window.close()


@pytest.mark.parametrize('mode', ['physical', 'receipts'])
def test_inventory_initialized_while_in_trash(ctx, mode):
    cat, p, _, inv = ctx
    row, _ = valued_buy(cat, p, 2, 100, 'pre-opening')
    repo = PurchasesRepository(cat.connection)
    repo.trash.set_enabled(True)
    repo.delete(row['id'], expected_revision=row['revision'])
    start(inv, {p.id: 2} if mode == 'physical' else None, mode)
    repo.trash.restore(row['id'])
    assert reconstruct_fifo(cat.connection).available(p.id) == balance(inv, p) == 2


def test_adjustment_protects_receipt_even_with_other_units(ctx):
    cat, p, _, inv = ctx
    start(inv)
    row, _ = valued_buy(cat, p, 2, 100, 'older')
    valued_buy(cat, p, 4, 200, 'newer')
    inv.set_adjustments_enabled(True)
    inv.adjust(p.id, 5, 'Conteo físico', expected_revision=inv.state()['revision'])
    repo = PurchasesRepository(cat.connection)
    repo.trash.set_enabled(True)
    with pytest.raises(StorageError, match='ajustes'):
        repo.delete(row['id'], expected_revision=row['revision'])
    assert not repo.trash.list() and balance(inv, p) == 5


def test_reversed_receipt_stays_reversed(ctx):
    cat, p, _, inv = ctx
    start(inv)
    row, receipt = valued_buy(cat, p, 2, 100, 'mistake')
    PurchaseReceiptsRepository(cat.connection).reverse(receipt['id'], 'Error', expected_revision=row['revision'])
    repo = PurchasesRepository(cat.connection)
    repo.trash.set_enabled(True)
    before = repo.get(row['id'])
    repo.delete(row['id'], expected_revision=before['revision'])
    repo.trash.restore(row['id'])
    assert repo.get(row['id']) == before
    assert balance(inv, p) == 0


def test_previous_database_and_encrypted_backup_with_attachments(ctx, tmp_path):
    from mi_negocio.attachments import AttachmentsRepository
    from mi_negocio.backup_archive import check_database, create_backup, unpack_backup
    from mi_negocio.repository import CatalogRepository
    cat, p, _, inv = ctx
    start(inv)
    order, _ = valued_buy(cat, p, 2, 500, 'test')
    spent = expense(cat)
    with cat.connection:
        for table in ('operation_trash', 'operation_trash_policy', 'trash_reserved_ids', 'trash_receipt_dates'):
            cat.connection.execute('DROP TABLE ' + table)
        cat.connection.execute('PRAGMA user_version=45')
    cat.close()
    assert check_database(tmp_path/'db')[0] == 45
    source = tmp_path/'invoice.pdf'
    source.write_bytes(b'%PDF-1.4')
    archive = tmp_path/'test.nimbo'
    records = [(PurchasesRepository, order), (ExpensesRepository, spent)]
    migrated = CatalogRepository(tmp_path/'db')
    try:
        files = AttachmentsRepository(migrated.connection)
        for cls, record in records:
            repo = cls(migrated.connection)
            assert not repo.trash.enabled() and repo.get(record['id']) == record
            files.add(repo.trash.kind, record['id'], source)
            repo.trash.set_enabled(True)
            repo.delete(record['id'], expected_revision=record['revision'])
            assert not files.list(repo.trash.kind, record['id'])
        create_backup(migrated.connection, archive, {}, password='prueba de respaldo')
    finally:
        migrated.close()
    unpack_backup(archive, tmp_path/'restored', password='prueba de respaldo')
    restored = CatalogRepository(tmp_path/'restored'/'catalog.sqlite3')
    try:
        files = AttachmentsRepository(restored.connection)
        for cls, record in records:
            repo = cls(restored.connection)
            repo.trash.restore(record['id'])
            assert repo.get(record['id']) == record
            attachment, = files.list(repo.trash.kind, record['id'])
            assert files.path(attachment).read_bytes() == source.read_bytes()
        assert not restored.connection.execute('PRAGMA foreign_key_check').fetchall()
    finally:
        restored.close()


def test_disabled_card_control_protects_payments(ctx):
    from mi_negocio.credit_cards import CreditCardsRepository
    cat, p, _, inv = ctx
    start(inv)
    cards = CreditCardsRepository(cat.connection)
    cards.set_enabled(True)
    account = cards.save_card('Visa')['account_id']
    purchase, _ = valued_buy(cat, p, 2, 100, 'card')
    MoneyRepository(cat.connection).add('purchase_payment', date.today(), 200, 'Pago', account,
        request_id='card-payment', purchase_id=purchase['id'], purchase_category='merchandise')
    expenses = ExpensesRepository(cat.connection)
    category = expenses.save_category(None, 'Comida')
    spent = expenses.save(ExpenseDraft('Almuerzo', 1000, date.today(), category, date.today(), account),
                          request_id='card-expense')
    cards.set_enabled(False)
    for repo, row in ((PurchasesRepository(cat.connection), purchase), (expenses, spent)):
        repo.trash.set_enabled(True)
        with pytest.raises(StorageError, match='tarjetas'):
            repo.delete(row['id'], expected_revision=row['revision'])
        assert repo.get(row['id']) == row
    assert balance(inv, p) == 2
