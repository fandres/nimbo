from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import QFileDialog, QPushButton
import pytest
from pdf_helpers import preview_document

from mi_negocio.backup_archive import check_database, create_backup, unpack_backup
from mi_negocio.contacts import ContactsRepository
from mi_negocio.quotes import QuotesRepository, QuoteDraft, quote_status
from mi_negocio.repository import CatalogRepository
from mi_negocio.sales import SaleLineInput
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.storage import StorageError
from mi_negocio.ui.customer_receipt import build_quote
from mi_negocio.ui.pdf_preview import PdfPreview
from mi_negocio.ui.preferences import DisplayPreferences
from mi_negocio.ui.quote_dialog import QuoteDialog
from mi_negocio.ui.sales_page import SalesPage
from test_inventory_repository import ctx, start, balance, buy


@pytest.fixture
def prefs(tmp_path):
    return DisplayPreferences(QSettings(str(tmp_path / 'quotes.ini'), QSettings.IniFormat))


@pytest.fixture
def proposal(ctx):
    cat, product, service, inv = ctx
    method = SettingsRepository(cat.connection).list_methods()[0]
    repo = QuotesRepository(cat.connection)
    draft = QuoteDraft('Ana & Cía', (SaleLineInput(product.id, 2, 10001), SaleLineInput(service.id, 1, 90000)),
                       customer_email='ana@example.test', customer_phone='555',
                       valid_until=date.today(), notes='Entrega <hoy>\nA convenir',
                       shipping_enabled=True, shipping_charged_cents=70000, shipping_cost_cents=67890,
                       vat_enabled=True, vat_rate=Decimal('19'))
    return repo, method, draft


def test_converts_once_and_preserves_price_contact_and_pending_balance(ctx, proposal):
    cat, product, service, inv = ctx
    repo, method, draft = proposal
    start(inv, {product.id: 4})
    contacts = ContactsRepository(cat.connection)
    customer = contacts.save(dict(name=draft.customer_name, customer=True))
    draft = replace(draft, contact_id=customer['id'])
    q = repo.save(draft)
    sales = SalesRepository(cat.connection)
    assert balance(inv, product) == 4 and not sales.list_sales()
    assert quote_status(q) == 'Vigente'
    with cat.connection:
        cat.connection.execute('UPDATE products SET price_cop_cents=99999')
    sale = repo.convert(q['id'], q['revision'], method, 1)
    assert sale['sold_on'] == date.today().isoformat()
    assert sale['customer_phone'] == '555' and sale['customer_email'] == 'ana@example.test'
    assert sale['total_cents'] == q['total_cents'] == sale['pending_cents'] == 200902
    assert sale['vat_cents'] == 20900 and sale['shipping_cost_cents'] == 67890
    assert [r['unit_price_cents'] for r in sale['lines']] == [10001, 90000]
    assert not sale['payments'] and not sale['invoice_ref'] and not sale['due_on']
    assert cat.connection.execute('SELECT contact_id FROM contact_sales').fetchone()[0] == customer['id']
    assert balance(inv, product) == 2
    with pytest.raises(StorageError, match='Ya se generó'):
        repo.convert(q['id'], q['revision'], method, 1)
    assert len(sales.list_sales()) == 1 and balance(inv, product) == 2
    assert quote_status(repo.get(q['id'])) == 'Convertida'
    sales.cancel(sale['id'])
    assert balance(inv, product) == 4
    assert repo.list_quotes()[0]['sale_cancelled']
    sales.set_permission('delete', True)
    sales.delete(sale['id'])
    assert repo.list_quotes()[0]['linked_sale'] is None
    with pytest.raises(StorageError):
        repo.convert(q['id'], q['revision'], method, 1)


def test_insufficient_stock_stale_and_disabled_product_never_partially_convert(ctx, proposal):
    cat, p, _, inv = ctx
    repo, method, draft = proposal
    start(inv)
    q = repo.save(draft)
    with pytest.raises(StorageError, match='Stock insuficiente'):
        repo.convert(q['id'], 1, method, 1)
    assert not SalesRepository(cat.connection).list_sales()
    assert not ContactsRepository(cat.connection).list()
    assert repo.get(q['id']) == q
    buy(cat, p)
    cat.set_active(p.id, False)
    with pytest.raises(StorageError):
        repo.convert(q['id'], 1, method, 1)
    assert balance(inv, p) == 3
    cat.set_active(p.id, True)
    new = repo.save(replace(draft, notes='Cambio'), key=q['id'], revision=1)
    with pytest.raises(StorageError, match='cambió'):
        repo.convert(q['id'], 1, method, 1)
    with pytest.raises(StorageError, match='cambió'):
        repo.save(draft, key=q['id'], revision=1)
    assert repo.get(q['id']) == new
    with pytest.raises(StorageError, match='NIT'):
        repo.convert(q['id'], 2, method, 1, require_identification=True)
    assert not SalesRepository(cat.connection).list_sales()


def test_expiration_renewal_and_pdf_content(proposal, prefs):
    repo, method, draft = proposal
    q = repo.save(draft)
    with repo.connection:
        repo.connection.execute('UPDATE quotes SET issued_on=?, valid_until=?',
                                (str(date.today()-timedelta(days=2)), str(date.today()-timedelta(days=1))))
    assert quote_status(repo.get(q['id'])) == 'Vencida'
    with pytest.raises(StorageError, match='venció'):
        repo.convert(q['id'], 1, method, 1)
    current = repo.save(replace(draft, valid_until=None), key=q['id'], revision=1)
    html = build_quote(current, prefs)
    for text in ['Cotización N.º 000001', 'Ana &amp; Cía', 'Sin fecha límite',
                 'Entrega &lt;hoy&gt;</div><div>A convenir', 'Máquina', 'Servicio', '$ 2.009,02']:
        assert text in html
    for text in ['Pago aplicado', 'Gracias por tu compra', '$ 678,90', 'Comisión', 'Saldo pendiente']:
        assert text not in html
    assert repo.convert(q['id'], 2, method, 1)['id']


def test_quote_migration_and_restored_link(ctx, proposal, tmp_path):
    cat = ctx[0]
    _, method, draft = proposal
    with cat.connection:
        cat.connection.execute('DROP TABLE quote_lines')
        cat.connection.execute('DROP TABLE quotes')
        cat.connection.execute('PRAGMA user_version=37')
    cat.close()
    assert check_database(tmp_path / 'db')[0] == 37
    migrated = CatalogRepository(tmp_path / 'db')
    assert check_database(next(tmp_path.glob('db.backup-*')))[0] == 37
    repo = QuotesRepository(migrated.connection)
    q = repo.save(draft)
    sale = repo.convert(q['id'], 1, method, 1)
    create_backup(migrated.connection, tmp_path / 'copy.nimbo', {}, password='prueba de respaldo')
    migrated.close()
    unpack_backup(tmp_path / 'copy.nimbo', tmp_path / 'restored', password='prueba de respaldo')
    restored = CatalogRepository(tmp_path / 'restored' / 'catalog.sqlite3')
    try:
        loaded = QuotesRepository(restored.connection).get(q['id'])
        assert loaded['sale_id'] == sale['id'] and loaded['lines'] == q['lines']
    finally:
        restored.close()


def row_buttons(tab, row):
    return {b.text(): b for b in tab.table.cellWidget(row, 3).findChildren(QPushButton)}


def test_quotes_tab_single_click_and_filter_isolation(qtbot, ctx, proposal, prefs, tmp_path, monkeypatch):
    monkeypatch.setattr(PdfPreview, 'exec', lambda dialog: dialog.save.click())
    cat = ctx[0]
    repo, method, draft = proposal
    repo.save(draft)
    page = SalesPage(cat, SettingsRepository(cat.connection), SalesRepository(cat.connection), preferences=prefs)
    qtbot.addWidget(page)
    page.search.setText('Otro cliente')
    page.show()
    page.tabs.setCurrentIndex(page.quotes_tab)
    tab = page.quotes
    assert not page.sales_filters.isVisible() and tab.isVisible()
    assert not tab.convert.isEnabled()
    actions = row_buttons(tab, 0)
    assert set(actions) == {'Editar', 'Exportar PDF'}
    path = tmp_path / 'quote.pdf'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(path), ''))
    actions['Exportar PDF'].click()
    assert tab.convert.isEnabled()
    assert path.read_bytes().startswith(b'%PDF')
    with qtbot.waitSignal(page.sales_changed):
        tab.convert.click()
    actions = row_buttons(tab, 0)
    assert set(actions) == {'Ver venta', 'Exportar PDF'}
    assert all(b.isEnabled() for b in actions.values()) and not tab.convert.isEnabled()
    assert len(page.sales.list_sales()) == 1 and not page.rows
    tab.search.setText('nadie')
    assert tab.table.rowCount() == 0 and not tab.convert.isEnabled()
    page.tabs.setCurrentIndex(1)
    assert page.sales_filters.isVisible() and page.search.text() == 'Otro cliente'


def test_row_actions_follow_clicked_quote_after_filtering(qtbot, ctx, proposal, prefs, monkeypatch):
    from mi_negocio.ui import quotes_page

    repo, _, draft = proposal
    first = repo.save(replace(draft, customer_name='Tienda Norte'))
    second = repo.save(replace(draft, customer_name='Tienda Sur'))
    tab = quotes_page.QuotesPage(ctx[0], SettingsRepository(repo.connection), prefs)
    qtbot.addWidget(tab)
    tab.resize(1020, 630)
    tab.show()
    calls = []
    monkeypatch.setattr(tab, 'open_editor', lambda key: calls.append(('edit', key)))
    monkeypatch.setattr(quotes_page, 'export_quote',
                        lambda parent, repo, prefs, key: calls.append(('pdf', key)))
    tab.table.selectRow(0)
    row_buttons(tab, 1)['Editar'].click()
    assert tab.selected()['id'] == first['id']
    row_buttons(tab, 0)['Exportar PDF'].click()
    assert tab.selected()['id'] == second['id']
    tab.search.setText('Norte')
    row_buttons(tab, 0)['Exportar PDF'].click()
    assert tab.selected()['id'] == first['id']
    assert calls == [('edit', first['id']), ('pdf', second['id']), ('pdf', first['id'])]


def test_quote_actions_fit_and_align_across_states(qtbot, ctx, proposal, prefs):
    from mi_negocio.ui.quotes_page import QuotesPage
    from mi_negocio.ui.style import STYLE

    repo, method, draft = proposal
    linked = repo.save(draft)
    repo.convert(linked['id'], linked['revision'], method, 1)
    repo.save(draft)
    tab = QuotesPage(ctx[0], SettingsRepository(repo.connection), prefs)
    qtbot.addWidget(tab)
    tab.setStyleSheet(STYLE)
    tab.resize(890, 630)
    tab.show()
    qtbot.waitUntil(lambda: tab.windowHandle().isExposed())
    active, converted = row_buttons(tab, 0), row_buttons(tab, 1)
    assert active['Exportar PDF'].x() == converted['Exportar PDF'].x()
    for button in (*active.values(), *converted.values()):
        assert button.width() >= button.sizeHint().width()


def test_editor_reopen_edit_and_remove(qtbot, ctx, proposal, prefs, monkeypatch):
    exported = []
    monkeypatch.setattr(PdfPreview, 'exec', lambda preview: exported.append(preview.filename))
    cat, product, service, _ = ctx
    repo, _, _ = proposal
    d = QuoteDialog(cat, repo, prefs)
    qtbot.addWidget(d)
    assert d.pdf.isChecked()
    d.show()
    d.save.click()
    assert d.customer.property('invalid')
    d.customer.setText('Prueba')
    d.product.setCurrentIndex(d.product.findData(product.id))
    qtbot.keyClick(d.product.lineEdit(), Qt.Key_Return)
    qtbot.waitUntil(lambda: d.table.rowCount() == 1)
    assert not d.error.isVisible()
    d.product.setCurrentIndex(d.product.findData(service.id))
    d.add.click()
    d.table.cellWidget(0, 4).click()
    d.table.cellWidget(0, 1).setValue(3)
    d.table.cellWidget(0, 2).setText('25.000')
    d.vat.enabled.setChecked(True)
    d.vat.included.click()
    d.notes.setPlainText('Texto\nOtra línea')
    d.save.click()
    q = repo.get(d.saved_id)
    assert exported == ['cotizacion-000001.pdf']
    assert q['total_cents'] == 7500000
    edit = QuoteDialog(cat, repo, prefs, quote=q)
    qtbot.addWidget(edit)
    assert edit.pdf.isChecked()
    edit.pdf.setChecked(False)
    assert edit.notes.toPlainText() == d.notes.toPlainText()
    edit.expires.setChecked(False)
    edit.save.click()
    assert exported == ['cotizacion-000001.pdf']
    updated = repo.get(d.saved_id)
    assert not updated['valid_until'] and updated['vat_included'] and updated['revision'] == 2


def test_simultaneous_conversion_creates_one_sale_and_one_stock_movement(ctx, proposal, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    cat, p, _, inv = ctx
    start(inv, {p.id: 4})
    repo, method, draft = proposal
    q = repo.save(draft)
    barrier = Barrier(2)

    def convert():
        other = CatalogRepository(tmp_path / 'db')
        try:
            barrier.wait(timeout=5)
            QuotesRepository(other.connection).convert(q['id'], 1, method, 1)
            return True
        except StorageError as exc:
            assert 'Ya se generó' in str(exc)
            return False
        finally:
            other.close()

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: convert(), range(2)))
    assert sum(results) == 1
    assert len(SalesRepository(cat.connection).list_sales()) == 1
    assert balance(inv, p) == 2


def test_conversion_checks_settings_and_opens_linked_sale(qtbot, ctx, proposal, prefs):
    cat = ctx[0]
    repo, _, draft = proposal
    q = repo.save(draft)
    prefs.set_require_sale_identification(True)
    page = SalesPage(cat, SettingsRepository(cat.connection), SalesRepository(cat.connection), preferences=prefs)
    qtbot.addWidget(page)
    page.tabs.setCurrentIndex(page.quotes_tab)
    page.show()
    tab = page.quotes
    tab.table.selectRow(0)
    assert not tab.convert.isEnabled() and 'NIT' in tab.summary.text()
    repo.save(replace(draft, customer_identification='123'), key=q['id'], revision=1)
    tab.refresh(select=q['id'])
    tab.method.setCurrentIndex(tab.method.findText('Transferencia'))
    assert tab.account.currentData() == 2
    tab.convert.click()
    row_buttons(tab, 0)['Ver venta'].click()
    assert page.dialog.sale['id'] == repo.get(q['id'])['sale_id']
    assert page.dialog.sale['method_name'] == 'Transferencia'
    page.dialog.close()


def test_quote_design_upgrade_from_38_and_backup(ctx, proposal, tmp_path):
    from mi_negocio.quotes import QuoteDesign

    repo, _, draft = proposal
    original = repo.save(draft)
    with repo.connection:
        repo.connection.execute('DROP TABLE quote_details')
        repo.connection.execute('DROP TABLE quote_design')
        repo.connection.execute('PRAGMA user_version=38')
    ctx[0].close()
    path = tmp_path / 'db'
    assert check_database(path)[0] == 38
    upgraded = CatalogRepository(path)
    try:
        assert check_database(next(tmp_path.glob('db.backup-*')))[0] == 38
        repo = QuotesRepository(upgraded.connection)
        assert repo.get(original['id']) == original
        assert repo.design() is None
        design = QuoteDesign(location='Tunja', website='demo.example', logo=b'logo',
                             mode='frame', background=b'frame', paper_size='Legal',
                             header_image=b'header', footer_image=b'footer')
        repo.save_design(design)
        saved = repo.save(replace(draft, customer_city='Cali', customer_address='Sede sur',
                                  photo=b'photo', additional_notes='Más datos'),
                          key=original['id'], revision=1)
        assert 'photo' not in repo.list_quotes()[0]
        create_backup(upgraded.connection, tmp_path / 'copy.nimbo', {}, password='prueba de respaldo')
    finally:
        upgraded.close()
    unpack_backup(tmp_path / 'copy.nimbo', tmp_path / 'restored', password='prueba de respaldo')
    restored = CatalogRepository(tmp_path / 'restored' / 'catalog.sqlite3')
    try:
        repo = QuotesRepository(restored.connection)
        assert repo.design() == design and repo.get(original['id']) == saved
    finally:
        restored.close()


def test_quote_paper_defaults_to_letter_when_upgrading_39(ctx, proposal, tmp_path):
    from mi_negocio.quotes import QuoteDesign

    repo, _, _ = proposal
    previous = QuoteDesign(logo=b'logo', mode='watermark', background=b'watermark', top_mm=34)
    repo.save_design(previous)
    with repo.connection:
        for column in ('paper_size', 'header_image', 'footer_image'):
            repo.connection.execute(f'ALTER TABLE quote_design DROP COLUMN {column}')
        repo.connection.execute('PRAGMA user_version=39')
    ctx[0].close()
    path = tmp_path / 'db'
    assert check_database(path)[0] == 39
    upgraded = CatalogRepository(path)
    try:
        design = QuotesRepository(upgraded.connection).design()
        assert design == previous and design.paper_size == 'Letter'
        assert check_database(path)[0] == 50
    finally:
        upgraded.close()


def test_quote_page_editor(qtbot, proposal, prefs, tmp_path, monkeypatch):
    from PySide6.QtGui import QImage
    from mi_negocio.ui.quote_design import QuoteDesignDialog

    repo, _, _ = proposal
    path = tmp_path / 'banner.png'
    image = QImage(1200, 90, QImage.Format_RGB32)
    image.fill(Qt.blue)
    assert image.save(str(path))
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *args: (str(path), ''))
    editor = QuoteDesignDialog(repo, prefs)
    qtbot.addWidget(editor)
    assert editor.paper_size.currentText().startswith('Carta')
    assert not editor.top.isEnabled() and not editor.bottom.isEnabled()
    editor.paper_size.setCurrentIndex(editor.paper_size.findData('Legal'))
    editor.header.choose.click()
    assert editor.top.isEnabled() and not editor.bottom.isEnabled()
    editor.footer.choose.click()
    editor.top.setValue(32)
    editor.bottom.setValue(18)
    editor.save.click()
    restored = QuoteDesignDialog(repo, prefs)
    qtbot.addWidget(restored)
    assert restored.paper_size.currentData() == 'Legal'
    assert restored.header.data and restored.footer.data
    assert (restored.top.value(), restored.bottom.value()) == (32, 18)
    restored.header.remove.click()
    assert not restored.top.isEnabled() and restored.bottom.isEnabled()
    restored.save.click()
    assert repo.design().header_image is None and repo.design().footer_image


def test_quote_branding_editor_and_photo(qtbot, ctx, proposal, prefs, tmp_path, monkeypatch):
    from PySide6.QtGui import QImage
    from mi_negocio.ui.quote_design import QuoteDesignDialog
    from mi_negocio.ui.document_design import read_image

    repo, _, draft = proposal
    path = tmp_path / 'ejemplo.png'
    image = QImage(1200, 600, QImage.Format_ARGB32)
    image.fill(Qt.blue)
    assert image.save(str(path))
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *args: (str(path), ''))
    editor = QuoteDesignDialog(repo, prefs)
    qtbot.addWidget(editor)
    editor.show()
    editor.fields['phone'].setText('123')
    editor.mode.setCurrentIndex(1)
    editor.save.click()
    assert editor.error.isVisible() and repo.design() is None
    editor.logo.choose.click()
    editor.background.choose.click()
    editor.show_logo.setChecked(False)
    editor.save.click()
    saved = repo.design()
    assert saved.mode == 'frame' and saved.phone == '123' and not saved.show_logo
    assert QImage.fromData(saved.logo).width() == 700
    restored = QuoteDesignDialog(repo, prefs)
    qtbot.addWidget(restored)
    assert restored.background.data == saved.background
    restored.background.remove.click()
    restored.logo.remove.click()
    restored.reject()
    assert repo.design() == saved
    q = repo.save(draft)
    d = QuoteDialog(ctx[0], repo, prefs, quote=q)
    qtbot.addWidget(d)
    d.fields['city'].setText('Pasto')
    d.fields['address'].setText('Calle 2')
    d.additional_notes.setPlainText('Instalación\nRequisitos')
    d.photo.choose.click()
    d.pdf.setChecked(False)
    path.write_bytes(b'invalid')
    with pytest.raises(ValueError):
        read_image(path, 900)
    d.save.click()
    current = repo.get(q['id'])
    assert current['customer_city'] == 'Pasto' and current['customer_address'] == 'Calle 2'
    assert QImage.fromData(current['photo']).width() == 1100
    edit = QuoteDialog(ctx[0], repo, prefs, quote=current)
    qtbot.addWidget(edit)
    assert edit.photo.data == current['photo']
    assert edit.additional_notes.toPlainText() == 'Instalación\nRequisitos'
    edit.photo.remove.click()
    edit.pdf.setChecked(False)
    edit.save.click()
    assert repo.get(q['id'])['photo'] is None


@pytest.mark.parametrize('mode,show_logo', [('none', True), ('frame', True), ('watermark', False), ('none', False)])
def test_quote_pdf_modes(qtbot, proposal, prefs, tmp_path, monkeypatch, mode, show_logo):
    monkeypatch.setattr(PdfPreview, 'exec', lambda dialog: dialog.save.click())
    from PySide6.QtGui import QImage
    from PySide6.QtPdf import QPdfDocument
    from mi_negocio.quotes import QuoteDesign
    from mi_negocio.ui import customer_receipt
    from mi_negocio.ui.document_design import read_image

    repo, _, draft = proposal
    image = QImage(200, 300, QImage.Format_RGB32)
    image.fill(Qt.blue)
    assert image.save(str(tmp_path / 'logo.png'))
    data = read_image(tmp_path / 'logo.png', 200)
    prefs.set_receipt_text('contacto privado', 'mensaje privado', show_logo=False)
    design = QuoteDesign(website='ejemplo.test', phone='12345', email='ventas@example.test',
                         location='Tunja', tax_id='999', ciiu='123', representative='A & B',
                         show_logo=show_logo, mode=mode, background=data)
    repo.save_design(design)
    q = repo.save(replace(draft, customer_address='Sede <sur>', customer_city='Medellín',
                          additional_notes='Garantía\nInstalación', photo=data, notes='Condiciones'))
    path = tmp_path / 'personalizada.pdf'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(path), ''))
    preview = customer_receipt.preview_pdf
    captured = {}

    def record(parent, title, filename, html, **options):
        captured.update(options, html=html)
        preview(parent, title, filename, html, **options)

    monkeypatch.setattr(customer_receipt, 'preview_pdf', record)
    customer_receipt.export_quote(None, repo, prefs, q['id'])
    assert ('nimbo:logo' in captured['html']) == show_logo
    assert (captured['logo'] is not None) == show_logo
    assert (captured['background'] is not None) == (mode != 'none')
    assert bool(captured['frame_margins']) == (mode == 'frame')
    for text in ('nimbo:photo', 'Sede &lt;sur&gt;', 'Medellín', 'Garantía</div><div>Instalación',
                 'A &amp; B', 'ejemplo.test', 'ventas@example.test', 'Tunja', '12345', '999', 'CIIU'):
        assert text in captured['html']
    assert 'privado' not in captured['html']
    pdf = QPdfDocument(None)
    assert pdf.load(str(path)) == QPdfDocument.Error.None_
    assert pdf.pageCount() == 1
    assert 'Instalación' in pdf.getAllText(0).text()


@pytest.mark.parametrize('paper,dimensions,header,footer,mode', [
    ('Letter', (612, 792), False, False, 'none'),
    ('Letter', (612, 792), True, True, 'none'),
    ('Legal', (612, 1008), True, False, 'watermark'),
    ('Legal', (612, 1008), False, False, 'none'),
    ('A4', (595, 842), False, True, 'none'),
])
def test_quote_pdf_paper_and_bands(qtbot, proposal, prefs, tmp_path, monkeypatch,
                                   paper, dimensions, header, footer, mode):
    from PySide6.QtGui import QImage
    from PySide6.QtPdf import QPdfDocument
    from mi_negocio.quotes import QuoteDesign
    from mi_negocio.ui.customer_receipt import export_quote

    def band(color):
        image = QImage(1200, 90, QImage.Format_RGB32)
        image.fill(color)
        path = tmp_path / 'band.png'
        assert image.save(str(path))
        return path.read_bytes()

    repo, _, draft = proposal
    if header or footer or paper != 'Letter':
        repo.save_design(QuoteDesign(paper_size=paper, mode=mode,
                                     background=band(Qt.green) if mode == 'watermark' else None,
                                     header_image=band(Qt.red) if header else None,
                                     footer_image=band(Qt.blue) if footer else None))
    quote = repo.save(replace(draft, lines=draft.lines * 20))
    path = tmp_path / 'paper.pdf'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(path), ''))
    monkeypatch.setattr(PdfPreview, 'exec', lambda dialog: dialog.save.click())
    export_quote(None, repo, prefs, quote['id'])
    pdf = QPdfDocument(None)
    assert pdf.load(str(path)) == QPdfDocument.Error.None_
    assert pdf.pageCount() >= 2
    for page in range(pdf.pageCount()):
        size = pdf.pagePointSize(page).toSize()
        assert (size.width(), size.height()) == dimensions
        bitmap = pdf.render(page, size)
        top = bitmap.pixelColor(size.width() // 2, round(12.5 * 72 / 25.4))
        bottom = bitmap.pixelColor(size.width() // 2, size.height() - round(10 * 72 / 25.4))
        # Qt can compress embedded images and round individual channels.
        assert (top.red() > 240 and top.blue() < 15) == header
        assert (bottom.blue() > 240 and bottom.red() < 15) == footer


def test_frame_repeats_without_losing_content_across_pages(qtbot, proposal, prefs, tmp_path):
    from PySide6.QtGui import QImage, QPageLayout
    from PySide6.QtPdf import QPdfDocument
    from mi_negocio.ui.money_report import write_money_pdf

    repo, _, draft = proposal
    quote = repo.save(draft)
    quote['lines'] = [dict(quote['lines'][0], name=f'Item-{i:03d}') for i in range(90)]
    quote['additional_notes'] = '\n'.join(f'Nota-{i:03d}' for i in range(60))
    path = tmp_path / 'largas.pdf'
    image = QImage(105, 148, QImage.Format_RGB32)
    image.fill(Qt.white)
    for i in range(105):
        image.setPixelColor(i, 0, Qt.blue)
    write_money_pdf(path, build_quote(quote, prefs), orientation=QPageLayout.Portrait,
                    background=image, frame_margins=(30, 20))
    pdf = QPdfDocument(None)
    assert pdf.load(str(path)) == QPdfDocument.Error.None_
    assert pdf.pageCount() >= 4
    text = ''
    for page in range(pdf.pageCount()):
        text += "".join(pdf.getAllText(page).text().split())
        bitmap = pdf.render(page, image.size())
        assert bitmap.pixelColor(20, 0).blue() > bitmap.pixelColor(20, 0).red()
    for prefix, count in [('Item', 90), ('Nota', 60)]:
        for i in range(count):
            assert text.count(f'{prefix}-{i:03d}') == 1


def test_unsaved_quote_preview_keeps_current_edits_and_number(qtbot, ctx, proposal, prefs, monkeypatch):
    cat, product, _, _ = ctx
    repo, _, _ = proposal
    previews = []

    def inspect(dialog):
        assert dialog.filename is None and not hasattr(dialog, 'save')
        previews.append(preview_document(dialog).getAllText(0).text())

    monkeypatch.setattr(PdfPreview, 'exec', inspect)
    dialog = QuoteDialog(cat, repo, prefs)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.preview.click()
    assert not previews and dialog.customer.property('invalid')
    dialog.customer.setText('Andrea')
    dialog.product.setCurrentIndex(dialog.product.findData(product.id))
    dialog.add.click()
    dialog.table.cellWidget(0, 2).setText('45.000')
    dialog.additional_notes.setPlainText('Envío gratuito')
    before = cat.connection.total_changes
    dialog.preview.click()
    assert dialog.isVisible() and dialog.save.isEnabled()
    assert 'Borrador' in previews[0] and '45.000,00' in previews[0]
    assert 'Envío gratuito' in previews[0] and 'Andrea' in previews[0]
    assert cat.connection.total_changes == before and not repo.list_quotes()
    dialog.pdf.setChecked(False)
    dialog.save.click()
    assert dialog.saved_id == 1
    original = repo.get(1)
    edit = QuoteDialog(cat, repo, prefs, quote=original)
    qtbot.addWidget(edit)
    edit.customer.setText('Nuevo nombre')
    edit.preview.click()
    assert 'Nuevo nombre' in previews[1] and '000001' in previews[1]
    assert repo.get(1) == original


def test_quote_context_menu_targets_clicked_row_and_respects_status(qtbot, ctx, proposal, prefs, monkeypatch):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from mi_negocio.ui import quotes_page

    repo, _, draft = proposal
    first = repo.save(replace(draft, customer_name='Primero'))
    second = repo.save(replace(draft, customer_name='Segundo'))
    page = quotes_page.QuotesPage(ctx[0], SettingsRepository(repo.connection), prefs)
    qtbot.addWidget(page)
    page.resize(1000, 650)
    page.show()
    page.table.selectRow(0)
    calls = []
    monkeypatch.setattr(page, 'open_editor', lambda key: calls.append(('edit', key)))
    monkeypatch.setattr(quotes_page, 'export_quote',
                        lambda parent, repo, prefs, key: calls.append(('pdf', key)))

    def actions(menu):
        return {a.text(): a for a in menu.actions() if not a.isSeparator()}

    def choose_edit():
        menu = QApplication.activePopupWidget()
        menu.close()
        assert 'QMenu::item:disabled' in menu.styleSheet()
        entries = actions(menu)
        assert not entries['Ver venta'].isEnabled()
        assert entries['Convertir en venta'].isEnabled()
        entries['Editar'].trigger()

    QTimer.singleShot(0, choose_edit)
    page.table.customContextMenuRequested.emit(page.table.visualItemRect(page.table.item(1, 2)).center())
    assert calls == [('edit', first['id'])]
    assert page.selected()['id'] == first['id']
    assert page.build_quote_menu(-1) is None
    prefs.set_require_sale_identification(True)
    assert not actions(page.build_quote_menu(0))['Convertir en venta'].isEnabled()
    prefs.set_require_sale_identification(False)
    page.search.setText('Primero')
    menu = actions(page.build_quote_menu(0))
    menu['Exportar PDF'].trigger()
    assert calls[-1] == ('pdf', first['id'])
    with qtbot.waitSignal(page.converted):
        menu['Convertir en venta'].trigger()
    assert repo.get(second['id'])['sale_id'] is None
    linked = repo.get(first['id'])['sale_id']
    converted = actions(page.build_quote_menu(1))
    assert not converted['Editar'].isEnabled() and not converted['Convertir en venta'].isEnabled()
    assert converted['Exportar PDF'].isEnabled()
    with qtbot.waitSignal(page.open_sale) as signal:
        converted['Ver venta'].trigger()
    assert signal.args == [linked]
    with repo.connection:
        repo.connection.execute('UPDATE quotes SET valid_until=? WHERE id=?',
                                (str(date.today() - timedelta(days=1)), second['id']))
    page.refresh()
    expired = actions(page.build_quote_menu(0))
    assert expired['Editar'].isEnabled() and expired['Exportar PDF'].isEnabled()
    assert not expired['Convertir en venta'].isEnabled() and not expired['Ver venta'].isEnabled()


@pytest.mark.parametrize('mode,amount', [('partial', 100050), ('full', None)])
def test_quote_paid_conversion_keeps_discount_stock_and_payment_terms(ctx, proposal, mode, amount):
    cat, product, _, inv = ctx
    repo, method, draft = proposal
    start(inv, {product.id: 4})
    with cat.connection:
        cat.connection.execute("UPDATE payment_methods SET rate_percent='2', fixed_cents=100 WHERE id=?",
                               (method.id,))
    method = SettingsRepository(cat.connection).list_methods()[0]
    q = repo.save(replace(draft, discount_fixed_cents=10000))
    sale = repo.convert(q['id'], q['revision'], method, 1, payment_mode=mode, initial_payment_cents=amount)
    paid = amount or q['total_cents']
    assert sale['total_cents'] == q['total_cents'] == 189002
    assert sale['discount_cents'] == 10000 and sale['commission_cents'] == 3880
    assert sale['received_cents'] == paid and sale['pending_cents'] == q['total_cents'] - paid
    assert sale['partial'] == (mode == 'partial') and sale['received'] == (mode == 'full')
    payment, = sale['payments']
    assert payment['received_on'] == sale['sold_on'] == date.today().isoformat()
    assert payment['account_id'] == 1 and payment['method_id'] == method.id
    assert payment['commission_cents'] == 3880 * paid // q['total_cents']
    with pytest.raises(StorageError, match='Ya se generó'):
        repo.convert(q['id'], q['revision'], method, 1, payment_mode='full')
    assert balance(inv, product) == 2
    assert cat.connection.execute('SELECT COUNT(*) FROM sale_payments').fetchone()[0] == 1


@pytest.mark.parametrize('mode,amount', [
    ('partial', None), ('partial', 0), ('partial', -1), ('partial', 200902), ('partial', 200903),
    ('full', 10), ('pending', 10), ('other', None),
])
def test_invalid_quote_payment_leaves_quote_open(ctx, proposal, mode, amount):
    cat, product, _, inv = ctx
    repo, method, draft = proposal
    start(inv, {product.id: 4})
    q = repo.save(draft)
    with pytest.raises(StorageError):
        repo.convert(q['id'], q['revision'], method, 1, payment_mode=mode, initial_payment_cents=amount)
    assert repo.get(q['id'])['sale_id'] is None and balance(inv, product) == 4
    assert not SalesRepository(cat.connection).list_sales()


def test_quote_payment_controls_and_context_menu(qtbot, ctx, proposal, prefs):
    from mi_negocio.ui.quotes_page import QuotesPage

    repo, _, draft = proposal
    first = repo.save(draft)
    second = repo.save(replace(draft, customer_name='Segundo'))
    page = QuotesPage(ctx[0], SettingsRepository(repo.connection), prefs)
    qtbot.addWidget(page)
    page.resize(960, 560)
    page.show()
    page.table.selectRow(0)
    assert page.payment_mode.currentData() == 'pending' and page.initial_payment.isHidden()
    page.payment_mode.setCurrentIndex(page.payment_mode.findData('partial'))
    assert page.initial_payment.isVisible() and not page.convert.isEnabled()
    for value in ('0', 'texto', '2.009,02', '2.010'):
        page.initial_payment.setText(value)
        assert not page.convert.isEnabled()
        assert page.initial_payment.property('invalid')
    page.table.selectRow(1)
    assert page.payment_mode.currentData() == 'pending' and not page.initial_payment.text()
    page.payment_mode.setCurrentIndex(page.payment_mode.findData('partial'))
    page.method.setCurrentIndex(page.method.findText('Transferencia'))
    qtbot.keyClicks(page.initial_payment, '1000,50')
    assert page.initial_payment.text() == '1.000,50'
    assert '1.008,52' in page.summary.text() and page.convert.isEnabled()
    menu = page.build_quote_menu(1)
    with qtbot.waitSignal(page.converted):
        next(a for a in menu.actions() if a.text() == 'Convertir en venta').trigger()
    sales = SalesRepository(repo.connection)
    partial = sales.get(repo.get(first['id'])['sale_id'])
    assert partial['partial'] and partial['received_cents'] == 100050
    assert partial['payments'][0]['account_id'] == 2
    page.table.selectRow(0)
    assert page.payment_mode.currentData() == 'pending'
    page.payment_mode.setCurrentIndex(page.payment_mode.findData('full'))
    assert page.initial_payment.isHidden()
    with qtbot.waitSignal(page.converted):
        page.convert.click()
    full = sales.get(repo.get(second['id'])['sale_id'])
    assert full['received'] and full['received_cents'] == second['total_cents']


def test_failed_quote_link_rolls_back_payment_and_allows_retry(qtbot, ctx, proposal, prefs):
    from mi_negocio.ui.quotes_page import QuotesPage

    cat, product, _, inv = ctx
    repo, _, draft = proposal
    start(inv, {product.id: 4})
    q = repo.save(draft)
    page = QuotesPage(cat, SettingsRepository(cat.connection), prefs)
    qtbot.addWidget(page)
    page.show()
    page.table.selectRow(0)
    page.payment_mode.setCurrentIndex(page.payment_mode.findData('partial'))
    page.initial_payment.setText('500')
    cat.connection.execute("""CREATE TEMP TRIGGER fail_link BEFORE UPDATE OF sale_id ON quotes
                              BEGIN SELECT RAISE(ABORT, 'fail'); END""")
    page.convert.click()
    assert page.error.isVisible() and repo.get(q['id'])['sale_id'] is None
    assert not SalesRepository(cat.connection).list_sales() and balance(inv, product) == 4
    assert not cat.connection.execute('SELECT * FROM sale_payments').fetchall()
    assert page.payment_mode.currentData() == 'partial' and page.initial_payment.text() == '500'
    cat.connection.execute('DROP TRIGGER fail_link')
    page.convert.click()
    sale = SalesRepository(cat.connection).get(repo.get(q['id'])['sale_id'])
    assert sale['received_cents'] == 50000 and balance(inv, product) == 2
