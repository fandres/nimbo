from menu_helpers import menu_actions
from datetime import date

import pytest
from pdf_helpers import preview_document
from PySide6.QtCore import QSettings
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from mi_negocio.sales import SaleDraft, SaleLineInput, ReceiptInput
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.storage import StorageError
from mi_negocio.ui.customer_receipt import build_receipt
from mi_negocio.ui.payment_history import PaymentHistoryDialog
from mi_negocio.ui.pdf_preview import PdfPreview
from mi_negocio.ui.preferences import DisplayPreferences
from mi_negocio.ui.receipt_dialog import ReceiptDialog
from mi_negocio.ui.sales_page import SalesPage
from test_customer_returns import setup, put
from test_inventory_repository import ctx


@pytest.fixture
def prefs(tmp_path):
    return DisplayPreferences(QSettings(str(tmp_path / 'local.ini'), QSettings.IniFormat))


def test_payment_snapshot_excludes_later_payments_and_returns(ctx, prefs):
    _, _, _, sales, sale, returns = setup(ctx, paid=False)
    key = sale['id']
    first = sales.add_payment(key, 100000, date.today(), 1, request_id='first')
    pid = first['payments'][0]['id']
    put(returns, first)
    second = sales.add_payment(key, 120000, date.today(), 1, request_id='second')
    assert second['pending_cents'] == 0
    old = build_receipt(*sales.receipt_data(key, pid), prefs)
    assert 'Saldo tras este pago' in old and '$ 2.000,00' in old and 'Devoluciones' not in old
    latest = build_receipt(*sales.receipt_data(key, second['payments'][-1]['id']), prefs)
    assert '$ 1.000,00' in latest and '$ 1.200,00' in latest and '$ -800,00' in latest
    current = build_receipt(*sales.receipt_data(key), prefs)
    assert 'Total neto' in current and '$ 2.200,00' in current and '$ 0,00' in current


def test_receipts_exclude_cancelled_and_wrong_payment(ctx):
    _, _, _, sales, sale, _ = setup(ctx)
    key = sale['id']
    pid = sale['payments'][0]['id']
    with pytest.raises(StorageError):
        sales.receipt_data(key, pid+1)
    sales.cancel_payment(pid, 'Duplicado')
    with pytest.raises(StorageError):
        sales.receipt_data(key, pid)
    sales.cancel(key, 'Error')
    with pytest.raises(StorageError):
        sales.receipt_data(key)


def test_sale_pdf_has_only_customer_data_and_preserves_cents(ctx, prefs):
    cat, p, _, _ = ctx
    sales = SalesRepository(cat.connection)
    method = SettingsRepository(cat.connection).list_methods()[0]
    draft = SaleDraft(date.today(), 'FE<&>', (SaleLineInput(p.id, 2, 10001),), method.id,
                      1, True, 30000, 98765, customer_name='<Ana>', customer_alias='privado',
                      customer_email='privado@example.test', vat_enabled=True)
    sale = sales.create(draft, request_id='initial', expected_method=method,
                        receipt=ReceiptInput(date.today(), 1, 1357), initial_payment_cents=30000)
    prefs.set_business_name('Papel & Punto')
    prefs.set_receipt_text('tienda@example.test', '<Gracias>')
    html = build_receipt(*sales.receipt_data(sale['id']), prefs)
    for text in ['Papel &amp; Punto', 'tienda@example.test', '&lt;Gracias&gt;', '&lt;Ana&gt;',
                 'FE&lt;&amp;&gt;', 'Máquina', '$ 200,02', '$ 38,00', '$ 538,02', '$ 238,02', 'Envío']:
        assert text in html
    for text in ['privado', 'comisión', '$ 987,65', '$ 13,57', 'account_id']:
        assert text not in html
    cat.connection.execute('DELETE FROM sale_revisions')
    historical = build_receipt(*sales.receipt_data(sale['id'], sale['payments'][0]['id']), prefs)
    assert 'Pago histórico' in historical and 'Saldo tras este pago' not in historical


def test_pdf_from_menu_and_history(qtbot, ctx, tmp_path, prefs, monkeypatch):
    monkeypatch.setattr(PdfPreview, 'exec', lambda dialog: dialog.save.click())
    cat, _, _, sales, sale, _ = setup(ctx, paid=False)
    settings = SettingsRepository(cat.connection)
    page = SalesPage(cat, settings, sales, preferences=prefs)
    qtbot.addWidget(page)
    actions = menu_actions(page.build_sale_menu(0))
    assert not actions['Comprobante del último pago · PDF'].isEnabled()
    logo = QImage(66, 66, QImage.Format_RGB32)
    logo.fill(0xff3456)
    assert logo.save(str(tmp_path / 'logo.png'))
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *a: (str(tmp_path / a[2]), ''))
    actions['Comprobante de venta · PDF'].trigger()
    assert (tmp_path / 'venta-000001.pdf').read_bytes().startswith(b'%PDF')
    d = ReceiptDialog(sale['id'], settings, sales, partial=True, preferences=prefs)
    qtbot.addWidget(d)
    d.payment_amount.setText('1200')
    d.payment_pdf.setChecked(True)
    d.persist()
    assert (tmp_path / 'pago-000001.pdf').read_bytes().startswith(b'%PDF')
    sales.add_payment(sale['id'], 50000, date.today(), 1, request_id='second')
    actions = menu_actions(page.build_sale_menu(0))
    actions['Comprobante del último pago · PDF'].trigger()
    assert (tmp_path / 'pago-000002.pdf').is_file()
    d = PaymentHistoryDialog(sale['id'], sales, preferences=prefs)
    qtbot.addWidget(d)
    assert not d.pdf.isEnabled()
    d.table.selectRow(0)
    assert d.pdf.isEnabled()
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *a: (str(tmp_path / ('copia-'+a[2])), ''))
    d.pdf.click()
    assert (tmp_path / 'copia-pago-000001.pdf').is_file()
    sales.cancel_payment(2, 'Corrección')
    d.refresh()
    d.table.selectRow(1)
    assert not d.pdf.isEnabled()


def test_failed_export_never_repeats_or_reverts_payment(qtbot, ctx, prefs, monkeypatch, tmp_path):
    monkeypatch.setattr(PdfPreview, 'exec', lambda dialog: dialog.save.click())
    cat, _, _, sales, sale, _ = setup(ctx, paid=False)
    messages = []
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *a: (str(tmp_path / 'missing' / 'file'), ''))
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: messages.append(args[2]))
    dialog = ReceiptDialog(sale['id'], SettingsRepository(cat.connection), sales, preferences=prefs)
    qtbot.addWidget(dialog)
    dialog.payment_pdf.setChecked(True)
    dialog.persist()
    assert messages and dialog.result() == QDialog.Accepted
    assert len(sales.payment_history(sale['id'])) == 1
    assert sales.get(sale['id'])['pending_cents'] == 0


def test_payment_keeps_invoice_and_balance_when_shipping_is_added_later(ctx, prefs):
    _, _, _, sales, sale, _ = setup(ctx, paid=False)
    key = sale['id']
    paid = sales.save_detail(key, invoice_ref='FE-42', has_withholding=True,
                             tracking_number='', receipt=ReceiptInput(date.today(), 1, 750))
    pid = paid['payments'][0]['id']
    sales.register_shipping(key, charged_cents=20000, cost_cents=15000)
    state, payment = sales.receipt_data(key, pid)
    assert state['pending_cents'] == 0 and sales.get(key)['pending_cents'] == 20000
    html = build_receipt(state, payment, prefs)
    assert 'FE-42' in html and 'Retención incluida' in html
    assert '$ 75,00' in html and '$ 2.925,00' in html and '$ 7,50' not in html


def test_cancel_pdf_after_new_sale_keeps_the_sale(qtbot, ctx, prefs, monkeypatch):
    monkeypatch.setattr(PdfPreview, 'exec', lambda dialog: dialog.save.click())
    from mi_negocio.ui.sale_dialog import SaleDialog
    cat, _, _, _ = ctx
    sales = SalesRepository(cat.connection)
    dialog = SaleDialog(cat, SettingsRepository(cat.connection), sales, preferences=prefs)
    qtbot.addWidget(dialog)
    dialog.customer.setText('Ana')
    dialog.product.setCurrentIndex(1)
    dialog.append_line()
    dialog.line_editors[0][1].setText('1000')
    dialog.method_buttons[1].click()
    dialog.account.setCurrentIndex(1)
    dialog.received.setChecked(False)
    dialog.sale_pdf.setChecked(True)
    requests = []
    def cancel(*args):
        requests.append(args[2])
        return '', ''
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', cancel)
    dialog.persist()
    assert requests == ['venta-000001.pdf']
    assert dialog.result() == QDialog.Accepted
    assert len(sales.list_sales()) == 1 and not sales.get(1)['payments']


def test_receipt_editor_preserves_lines_and_logo_choice(qtbot, ctx, prefs, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QCheckBox, QPlainTextEdit
    from mi_negocio.ui.business_settings import BusinessSettings

    editor = BusinessSettings(prefs, tmp_path / 'logo.png', ctx[0].connection)
    qtbot.addWidget(editor)
    message = 'Gracias por tu compra.\nLunes a viernes\n\nPapel & Punto <demo>'
    def edit(dialog):
        field = dialog.findChild(QPlainTextEdit)
        assert field.toPlainText() == 'Gracias por tu compra.'
        assert field.minimumHeight() >= field.fontMetrics().lineSpacing() * 4
        field.setPlainText(message)
        toggle = dialog.findChild(QCheckBox)
        assert toggle.isChecked()
        toggle.click()
        dialog.save.click()
        return dialog.result()
    monkeypatch.setattr(QDialog, 'exec', edit)
    editor.edit_receipts()
    restored = DisplayPreferences(QSettings(str(tmp_path / 'local.ini'), QSettings.IniFormat))
    assert restored.receipt_text() == ('', message)
    assert not restored.show_receipt_logo()

    def cancel(dialog):
        field = dialog.findChild(QPlainTextEdit)
        assert field.toPlainText() == message
        field.clear()
        dialog.findChild(QCheckBox).click()
        return QDialog.Rejected
    monkeypatch.setattr(QDialog, 'exec', cancel)
    editor.edit_receipts()
    assert prefs.receipt_text() == ('', message)
    assert not prefs.show_receipt_logo()


def test_receipt_uses_current_business_logo_and_escaped_lines(qtbot, ctx, prefs, tmp_path, monkeypatch):
    from mi_negocio.ui.main_window import MainWindow
    from mi_negocio.ui import customer_receipt

    cat, _, _, sales, sale, _ = setup(ctx)
    window = MainWindow(cat, tmp_path / 'brand' / 'logo.png', preferences=prefs)
    qtbot.addWidget(window)
    editor = window.settings_page.business
    image = QImage(220, 110, QImage.Format_RGB32)
    image.fill(0x325bd9)
    source = tmp_path / 'original.png'
    assert image.save(str(source))
    editor.load_logo(source)
    assert editor.logo_path.is_file()
    message = 'Gracias\nA & B\n\n<Última línea>'
    prefs.set_receipt_text('', message)
    captured = []
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: ('sample.pdf', ''))
    monkeypatch.setattr(customer_receipt, 'preview_pdf',
                        lambda parent, title, filename, html, **options: captured.append((html, options['logo'])))
    for pid in (None, sale['payments'][0]['id']):
        customer_receipt.export_receipt(window, sales, prefs, sale['id'], pid)
        html, logo = captured[-1]
        assert 'Gracias</div><div>A &amp; B</div><div>&nbsp;</div><div>&lt;Última línea&gt;' in html
        assert 'src="nimbo:logo" width="100" height="50"' in html
        assert logo.pixelColor(0, 0) == image.pixelColor(0, 0)
    prefs.set_receipt_text('', '', show_logo=False)
    customer_receipt.export_receipt(window, sales, prefs, sale['id'])
    html, logo = captured[-1]
    assert logo is None and 'nimbo:logo' not in html and 'Gracias' not in html
    assert editor.logo_path.is_file() and not window.business_logo.pixmap().isNull()


def test_sale_and_payment_draft_previews_leave_balances_intact(qtbot, ctx, prefs, monkeypatch):
    from mi_negocio.ui.sale_dialog import SaleDialog
    from mi_negocio.ui.sale_detail_dialog import SaleDetailDialog
    from test_inventory_repository import balance

    cat, product, inv, sales, sale, _ = setup(ctx, paid=False)
    settings = SettingsRepository(cat.connection)
    previews = []

    def inspect(dialog):
        assert dialog.filename is None and not hasattr(dialog, 'save')
        previews.append(preview_document(dialog).getAllText(0).text())

    monkeypatch.setattr(PdfPreview, 'exec', inspect)
    stock = balance(inv, product)
    new = SaleDialog(cat, settings, sales, preferences=prefs)
    qtbot.addWidget(new)
    new.show()
    new.customer.setText('Andrea')
    new.invoice.setText('FE-201')
    new.product.setCurrentIndex(new.product.findData(product.id))
    new.append_line()
    new.line_editors[0][1].setText('1000')
    new.method_buttons[1].click()
    new.account.setCurrentIndex(1)
    new.received.setChecked(True)
    new.receipt_mode.setCurrentIndex(new.receipt_mode.findData('partial'))
    new.initial_payment.setText('400')
    before = cat.connection.total_changes
    new.preview.click()
    assert new.saved_id is None and new.save.isEnabled()
    assert 'Borrador' in previews[0] and 'FE-201' in previews[0]
    assert '400,00' in previews[0] and '600,00' in previews[0]
    assert cat.connection.total_changes == before and balance(inv, product) == stock
    detail = SaleDetailDialog(sale['id'], settings, sales, preferences=prefs)
    qtbot.addWidget(detail)
    detail.invoice.setText('FE-202')
    detail.received.setChecked(True)
    detail.withholding.setChecked(True)
    detail.preview_payment.click()
    assert 'FE-202' in previews[1] and 'Retención incluida' in previews[1] and '75,00' in previews[1]
    detail.sale_pdf.click()
    assert 'FE-202' in previews[2] and 'Pago aplicado' in previews[2]
    abono = ReceiptDialog(sale['id'], settings, sales, partial=True, preferences=prefs)
    qtbot.addWidget(abono)
    assert not abono.preview.isEnabled()
    abono.payment_amount.setText('1200')
    abono.preview.click()
    assert '1.200,00' in previews[3] and '1.800,00' in previews[3]
    assert 'Comprobante de pago' in previews[3]
    assert abono.confirm.isEnabled() and sales.get(sale['id']) == sale
    assert not sales.payment_history(sale['id']) and len(sales.list_sales()) == 1


def test_preview_shows_all_pages_saves_exact_bytes_or_returns(qtbot, tmp_path, monkeypatch):
    from PySide6.QtPrintSupport import QPrintPreviewWidget
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer
    from mi_negocio.ui.pdf_preview import preview_pdf

    path = tmp_path / 'prueba.pdf'
    html = '<p>Productos</p>' * 90
    seen = []

    def inspect():
        dialog = QApplication.activeModalWidget()
        try:
            assert isinstance(dialog, PdfPreview)
            assert preview_document(dialog).pageCount() >= 2
            dialog.zoom.setCurrentIndex(1)
            assert dialog.viewer.zoomMode() == QPrintPreviewWidget.FitInView
            dialog.zoom.setCurrentIndex(3)
            assert dialog.viewer.zoomFactor() == 1.25
            seen.append(bytes(dialog.buffer.data()))
            if len(seen) == 2:
                dialog.save.click()
        finally:
            if dialog.isVisible():
                dialog.reject()

    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(path.with_suffix('')), ''))
    QTimer.singleShot(20, inspect)
    preview_pdf(None, 'Prueba', path.name, html)
    assert not path.exists()
    QTimer.singleShot(20, inspect)
    preview_pdf(None, 'Prueba', path.name, html)
    assert len(seen) == 2 and path.read_bytes() == seen[1]


def test_receipt_design_migrates_and_survives_backup(ctx, tmp_path):
    from mi_negocio.backup_archive import check_database, create_backup, unpack_backup
    from mi_negocio.document_design import PageDesign, receipt_design, save_receipt_design
    from mi_negocio.quotes import QuoteDesign, QuotesRepository
    from mi_negocio.repository import CatalogRepository

    cat = ctx[0]
    quote = QuoteDesign(paper_size='A4', header_image=b'quote')
    QuotesRepository(cat.connection).save_design(quote)
    with cat.connection:
        cat.connection.execute('DROP TABLE receipt_design')
        cat.connection.execute('PRAGMA user_version=40')
    cat.close()
    path = tmp_path / 'db'
    assert check_database(path)[0] == 40
    upgraded = CatalogRepository(path)
    try:
        assert receipt_design(upgraded.connection).paper_size == 'Letter'
        design = PageDesign(paper_size='Legal', header_image=b'header', footer_image=b'footer',
                            top_mm=31, bottom_mm=23, mode='frame', background=b'frame')
        save_receipt_design(upgraded.connection, design)
        create_backup(upgraded.connection, tmp_path / 'copy.nimbo', {}, password='prueba de respaldo')
    finally:
        upgraded.close()
    unpack_backup(tmp_path / 'copy.nimbo', tmp_path / 'restored', password='prueba de respaldo')
    restored = CatalogRepository(tmp_path / 'restored' / 'catalog.sqlite3')
    try:
        assert receipt_design(restored.connection) == design
        assert QuotesRepository(restored.connection).design() == quote
    finally:
        restored.close()


def test_receipt_page_settings_save_cancel_and_remove(qtbot, ctx, prefs, tmp_path, monkeypatch):
    from PySide6.QtGui import QPixmap
    from mi_negocio.document_design import receipt_design
    from mi_negocio.ui.business_settings import ReceiptDesignDialog

    def open_editor():
        editor = ReceiptDesignDialog(prefs, ctx[0].connection, QPixmap())
        qtbot.addWidget(editor)
        editor.show()
        return editor

    editor = open_editor()
    assert editor.paper_size.currentText().startswith('Carta')
    editor.mode.setCurrentIndex(editor.mode.findData('frame'))
    editor.save.click()
    assert editor.error.isVisible() and editor.tabs.currentIndex() == 1
    source = tmp_path / 'marco.png'
    image = QImage(800, 70, QImage.Format_RGB32)
    image.fill(0x315dde)
    assert image.save(str(source))
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *args: (str(source), ''))
    editor.background.choose.click()
    editor.mode.setCurrentIndex(editor.mode.findData('watermark'))
    editor.tabs.setCurrentIndex(2)
    editor.paper_size.setCurrentIndex(editor.paper_size.findData('Legal'))
    editor.header.choose.click()
    editor.footer.choose.click()
    editor.top.setValue(36)
    editor.bottom.setValue(21)
    editor.save.click()
    assert editor.result() == QDialog.Accepted
    source.unlink()
    saved = receipt_design(ctx[0].connection)
    assert saved.paper_size == 'Legal' and saved.mode == 'watermark'
    assert saved.header_image and saved.footer_image and saved.background
    assert (saved.top_mm, saved.bottom_mm) == (36, 21)
    cancel = open_editor()
    cancel.header.remove.click()
    cancel.reject()
    assert receipt_design(ctx[0].connection) == saved
    edit = open_editor()
    assert edit.header.data == saved.header_image
    edit.footer.remove.click()
    assert edit.top.isEnabled() and not edit.bottom.isEnabled()
    edit.save.click()
    assert receipt_design(ctx[0].connection).footer_image is None


@pytest.mark.parametrize('paper,dimensions,header,footer', [
    ('Letter', (612, 792), False, False),
    ('Letter', (612, 792), True, True),
    ('Legal', (612, 1008), True, False),
    ('A4', (595, 842), False, True),
])
def test_sale_and_payment_page_design(qtbot, ctx, prefs, tmp_path, monkeypatch,
                                      paper, dimensions, header, footer):
    from PySide6.QtCore import Qt
    from PySide6.QtPdf import QPdfDocument
    from mi_negocio.document_design import PageDesign, save_receipt_design
    from mi_negocio.ui.customer_receipt import export_receipt

    def banner(color):
        image = QImage(1200, 90, QImage.Format_RGB32)
        image.fill(color)
        path = tmp_path / 'banner.png'
        assert image.save(str(path))
        return path.read_bytes()

    cat, _, _, sales, sale, _ = setup(ctx)
    if header or footer:
        save_receipt_design(cat.connection, PageDesign(
            paper_size=paper, top_mm=32, bottom_mm=24,
            header_image=banner(Qt.red) if header else None,
            footer_image=banner(Qt.blue) if footer else None))
    prefs.set_receipt_text('', '\n'.join(f'Línea-{i:03d}' for i in range(100)))
    monkeypatch.setattr(PdfPreview, 'exec', lambda dialog: dialog.save.click())
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(tmp_path / args[2]), ''))
    for kind, pid in [('venta', None), ('pago', sale['payments'][0]['id'])]:
        export_receipt(None, sales, prefs, sale['id'], pid)
        pdf = QPdfDocument(None)
        assert pdf.load(str(tmp_path / f'{kind}-000001.pdf')) == QPdfDocument.Error.None_
        assert pdf.pageCount() >= 2
        text = ''
        for page in range(pdf.pageCount()):
            size = pdf.pagePointSize(page).toSize()
            assert (size.width(), size.height()) == dimensions
            text += ''.join(pdf.getAllText(page).text().split())
            bitmap = pdf.render(page, size)
            top = bitmap.pixelColor(size.width() // 2, round(16 * 72 / 25.4))
            bottom = bitmap.pixelColor(size.width() // 2, size.height() - round(12 * 72 / 25.4))
            assert (top.red() > 240 and top.blue() < 15) == header
            assert (bottom.blue() > 240 and bottom.red() < 15) == footer
        for i in range(100):
            assert text.count(f'Línea-{i:03d}') == 1
