from menu_helpers import menu_actions
from datetime import date, timedelta
import sqlite3

import pytest
from pdf_helpers import preview_document
from mi_negocio.backup_archive import check_database
from mi_negocio.catalog import ValidationError
from mi_negocio.home_dashboard import home_snapshot
from mi_negocio.repository import CatalogRepository
from mi_negocio.sales import SaleDraft, SaleLineInput, SalesFilter
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.storage import StorageError
from test_inventory_repository import ctx


def create(ctx, days, ref='F1', name='Ana & Co'):
    cat, product, *_ = ctx
    method = SettingsRepository(cat.connection).list_methods()[0]
    today = date.today()
    draft = SaleDraft(today - timedelta(days=100), ref, (SaleLineInput(product.id, 1, 100000),),
                      method.id, 1, customer_name=name,
                      due_on=None if days is None else today + timedelta(days=days))
    sales = SalesRepository(cat.connection)
    return sales.create(draft, request_id=ref, expected_method=method)


def test_schema_36_migrates_without_assigning_due_dates(ctx, tmp_path):
    cat = ctx[0]
    old = create(ctx, None)
    cat.connection.execute('ALTER TABLE sales DROP COLUMN due_on')
    cat.connection.execute('PRAGMA user_version=36')
    cat.connection.commit()
    cat.close()
    path = tmp_path / 'db'
    assert check_database(path)[0] == 36
    repo = CatalogRepository(path)
    sales = SalesRepository(repo.connection)
    assert sales.get(old['id'])['due_on'] is None
    assert sales.get(old['id'])['pending_cents'] == 100000
    repo.close()
    assert check_database(path)[0] == 50
    with sqlite3.connect(next(tmp_path.glob('db.backup-*'))) as backup:
        assert backup.execute('PRAGMA user_version').fetchone()[0] == 36


def test_due_date_change_validates_and_preserves_payments(ctx):
    sales = SalesRepository(ctx[0].connection)
    today = date.today()
    with pytest.raises(ValidationError):
        create(ctx, -101)
    sale = create(ctx, 7)
    key = sale['id']
    assert create(ctx, 7)['id'] == key
    with pytest.raises(StorageError):
        create(ctx, 8)
    sales.add_payment(key, 30000, today, 1, request_id='part')
    with pytest.raises(StorageError):
        sales.update_due_date(key, today, expected_sale=sale)
    partial = sales.get(key)
    changed = sales.update_due_date(key, today, expected_sale=partial)
    assert changed == dict(partial, due_on=today.isoformat())
    assert len(sales.history(key)) >= 1
    with pytest.raises(StorageError):
        sales.update_due_date(key, today - timedelta(days=101), expected_sale=changed)
    sales.set_permission('edit', False)
    with pytest.raises(StorageError):
        sales.update_due_date(key, None, expected_sale=changed)
    sales.set_permission('edit', True)
    assert sales.update_due_date(key, None, expected_sale=changed)['due_on'] is None
    sales.add_payment(key, 70000, today, 1, request_id='rest')
    with pytest.raises(StorageError):
        sales.update_due_date(key, today, expected_sale=sales.get(key))


def test_debt_filters_and_home_use_open_balances_only(ctx):
    cat = ctx[0]
    sales = SalesRepository(cat.connection)
    for i, days in enumerate([None, 8, 7, 0, -1, -30, -31, -60, -61, -90, -91, -12, -17]):
        sale = create(ctx, days, str(i))
        if i == 4:
            sales.add_payment(sale['id'], 30000, date.today(), 1, request_id='part')
        if i == 11:
            sales.add_payment(sale['id'], 100000, date.today(), 1, request_id='paid')
        if i == 12:
            sales.cancel(sale['id'], 'Error')
    for category, expected in [('undated', [0]), ('later', [1]), ('soon', [2, 3]),
                               ('overdue', list(range(4, 11))), ('1-30', [4, 5]),
                               ('31-60', [6, 7]), ('61-90', [8, 9]), ('91+', [10])]:
        rows = sales.list_sales(SalesFilter(aging=category, cancelled=None))
        assert sorted(int(row['invoice_ref']) for row in rows) == expected
    snapshot = home_snapshot(cat, sales)
    assert snapshot['overdue_total'] == 670000 and snapshot['soon_total'] == 200000
    assert snapshot['pending_total'] == 1070000


def test_create_partial_sale_with_term_and_custom_date(qtbot, ctx):
    from PySide6.QtCore import QDate
    from mi_negocio.ui.sale_dialog import SaleDialog
    cat = ctx[0]
    sales = SalesRepository(cat.connection)
    dialog = SaleDialog(cat, SettingsRepository(cat.connection), sales)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.customer.setText('Ana')
    dialog.product.setCurrentIndex(1)
    dialog.append_line()
    dialog.line_editors[0][1].setText('1000')
    dialog.method_buttons[1].click()
    dialog.account.setCurrentIndex(1)
    dialog.received.setChecked(True)
    assert not dialog.due.isVisible()
    dialog.receipt_mode.setCurrentIndex(1)
    dialog.initial_payment.setText('400')
    due = dialog.due
    assert due.isVisible() and due.value() is None
    for days in (7, 15, 30, 60):
        due.term.setCurrentIndex(due.term.findData(days))
        assert due.value() == date.today() + timedelta(days=days)
    dialog.sold_on.setDate(QDate.currentDate().addDays(-30))
    assert due.value() == date.today() + timedelta(days=30)
    due.term.setCurrentIndex(due.term.findData('custom'))
    due.calendar.setDate(QDate.currentDate().addDays(8))
    dialog.persist()
    assert sales.list_sales()[0]['due_on'] == str(date.today() + timedelta(days=8))


def test_home_opens_aged_sales_and_right_click_updates_date(qtbot, ctx):
    from mi_negocio.ui.main_window import MainWindow
    from PySide6.QtWidgets import QPushButton
    old = create(ctx, -3)
    create(ctx, 5, 'F2')
    window = MainWindow(ctx[0])
    qtbot.addWidget(window)
    window.show()
    home = window.home_page
    qtbot.waitExposed(window)
    qtbot.waitUntil(lambda: any(b.isVisible() and b.text() == "Ver vencidos" for b in home.findChildren(QPushButton)))
    buttons = {b.text(): b for b in home.findChildren(QPushButton) if b.isVisible()}
    buttons['Ver vencidos'].click()
    page = window.sales_page
    assert page.tabs.currentIndex() == 1 and [s['id'] for s in page.rows] == [old['id']]
    assert '3 días' in page.table.item(0, 0).toolTip()
    assert page.table.item(0, 0).background().color().name() == '#fde8e8'
    menu = page.build_sale_menu(0)
    menu_actions(menu)['Cambiar vencimiento'].trigger()
    page.dialog.due.term.setCurrentIndex(0)
    page.dialog.save.click()
    assert not page.rows
    page.show_pending()
    assert len(page.rows) == 2
    page.aging.setCurrentIndex(page.aging.findData('undated'))
    assert page.rows[0]['id'] == old['id']
    page.show_period()
    assert len(page.rows) == 2 and page.aging.currentData() is None
    window.close()


def test_contact_statement_excludes_other_clients_and_cancelled_sales(qtbot, ctx, tmp_path, monkeypatch):
    from mi_negocio.ui.contacts_page import ContactsPage
    from mi_negocio.ui.pdf_preview import PdfPreview
    from PySide6.QtWidgets import QFileDialog
    sale = create(ctx, -5, 'A<1>')
    create(ctx, 7, 'Otro', name='Otra persona')
    sales = SalesRepository(ctx[0].connection)
    sales.cancel(create(ctx, -8, 'Cancelada')['id'], 'Error')
    sales.add_payment(sale['id'], 30000, date.today(), 1, request_id='part')
    page = ContactsPage(ctx[0].connection)
    qtbot.addWidget(page)
    assert not page.statement.isEnabled()
    page.table.setCurrentCell(0, 0)
    assert page.statement.isEnabled()
    html = page.statement_html()
    assert 'A&lt;1&gt;' in html and 'Ana &amp; Co' in html
    assert 'Cancelada' not in html and 'Otro' not in html
    assert '$ 700,00' in html and '$ 300,00' in html and '5 días de atraso' in html
    path = tmp_path / 'estado.pdf'
    monkeypatch.setattr(PdfPreview, 'exec', lambda dialog: dialog.save.click())
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(path), ''))
    page.statement.click()
    assert path.read_bytes().startswith(b'%PDF')
    page.search.setText('Otra persona')
    assert not page.statement.isEnabled()
    page.table.setCurrentCell(0, 0)
    assert 'A&lt;1&gt;' not in page.statement_html()


def test_customer_return_reduces_amount_due_without_changing_term(ctx):
    from test_customer_returns import setup, put
    cat, _, _, sales, sale, returns = setup(ctx, paid=False)
    sales.update_due_date(sale['id'], date.today(), expected_sale=sale)
    sales.add_payment(sale['id'], 150000, date.today(), 1, request_id='part')
    put(returns, sale)
    assert home_snapshot(cat, sales)['soon_total'] == 70000
    put(returns, sale, key='r2')
    assert not sales.list_sales(SalesFilter(aging='soon'))
    assert home_snapshot(cat, sales)['soon_total'] == 0


def test_backup_preserves_dates_and_partial_balances(ctx, tmp_path):
    from mi_negocio.backup_archive import create_backup, unpack_backup
    cat = ctx[0]
    sale = create(ctx, -8)
    SalesRepository(cat.connection).add_payment(sale['id'], 40000, date.today(), 1, request_id='part')
    create_backup(cat.connection, tmp_path / 'copy.nimbo', {}, password='prueba de respaldo')
    unpack_backup(tmp_path / 'copy.nimbo', tmp_path / 'restored', password='prueba de respaldo')
    restored = CatalogRepository(tmp_path / 'restored' / 'catalog.sqlite3')
    try:
        row, = SalesRepository(restored.connection).list_sales(SalesFilter(aging='overdue'))
        assert row['due_on'] == sale['due_on'] and row['pending_cents'] == 60000
    finally:
        restored.close()


def test_statement_customization_and_preview_before_saving(qtbot, ctx, tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFileDialog
    from mi_negocio.ui.business_settings import ReceiptDesignDialog
    from mi_negocio.ui.contacts_page import ContactsPage
    from mi_negocio.ui.pdf_preview import PdfPreview
    from mi_negocio.ui.preferences import DisplayPreferences

    create(ctx, 1, 'FE-01')
    prefs = DisplayPreferences(QSettings(str(tmp_path / 'design.ini'), QSettings.IniFormat))
    prefs.set_business_name('Papel & Punto')
    prefs.set_receipt_text('correo@example.test', 'Solo comprobantes')
    prefs.business_logo_path = tmp_path / 'logo.png'
    logo = QImage(100, 100, QImage.Format_RGB32)
    logo.fill(Qt.green)
    assert logo.save(str(prefs.business_logo_path))
    page = ContactsPage(ctx[0].connection, preferences=prefs)
    qtbot.addWidget(page)
    page.show()
    page.tabs.setCurrentIndex(1)
    assert page.design.isHidden() and not page.statement.isEnabled()
    page.tabs.setCurrentIndex(0)
    page.table.setCurrentCell(0, 0)
    path = tmp_path / 'estado.pdf'

    def cancel_preview(dialog):
        assert dialog.title == 'Estado de cuenta'
        size = preview_document(dialog).pagePointSize(0).toSize()
        assert (size.width(), size.height()) == (612, 792)
        text = preview_document(dialog).getAllText(0).text()
        assert 'correo@example.test' in text and 'Solo comprobantes' not in text
        dialog.reject()

    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *_: pytest.fail('Guardado sin confirmar'))
    monkeypatch.setattr(PdfPreview, 'exec', cancel_preview)
    page.statement.click()
    assert not path.exists() and not page.status.text()

    def edit(dialog):
        assert not dialog.statement_message.toPlainText()
        assert dialog.message.toPlainText() == 'Solo comprobantes'
        dialog.statement_message.setPlainText('Transferir a <Papel>\n' + '\n'.join(
            f'Nota-{i:03d}' for i in range(90)))
        dialog.paper_size.setCurrentIndex(dialog.paper_size.findData('Legal'))
        dialog.background.set_image(prefs.business_logo_path.read_bytes())
        dialog.mode.setCurrentIndex(dialog.mode.findData('watermark'))
        band = QImage(900, 70, QImage.Format_RGB32)
        for field, color in [(dialog.header, Qt.red), (dialog.footer, Qt.blue)]:
            band.fill(color)
            assert band.save(str(tmp_path / 'banda.png'))
            field.set_image((tmp_path / 'banda.png').read_bytes())
        dialog.save.click()
        return dialog.result()

    monkeypatch.setattr(ReceiptDesignDialog, 'exec', edit)
    page.design.click()
    assert prefs.receipt_text()[1] == 'Solo comprobantes'
    assert 'Transferir a &lt;Papel&gt;' in page.statement_html()
    assert 'Solo comprobantes' not in page.statement_html()

    def save_preview(dialog):
        doc = preview_document(dialog)
        assert doc.pageCount() > 1
        text = ''
        for i in range(doc.pageCount()):
            size = doc.pagePointSize(i).toSize()
            assert (size.width(), size.height()) == (612, 1008)
            image = doc.render(i, size)
            assert image.pixelColor(306, 35).red() > 240 and image.pixelColor(306, 35).blue() < 15
            assert image.pixelColor(306, 980).blue() > 240 and image.pixelColor(306, 980).red() < 15
            if i == 0:
                assert image.pixelColor(65, 94).green() > 220 and image.pixelColor(65, 94).red() < 30
            text += doc.getAllText(i).text()
        for i in range(90):
            assert text.count(f'Nota-{i:03d}') == 1
        dialog.save.click()
        assert path.read_bytes() == bytes(dialog.buffer.data())

    monkeypatch.setattr(PdfPreview, 'exec', save_preview)
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *_: (str(path.with_suffix('')), ''))
    page.statement.click()
    assert str(path) in page.status.text()
    assert len(SalesRepository(ctx[0].connection).list_sales()) == 1
