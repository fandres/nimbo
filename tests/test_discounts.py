from pdf_helpers import preview_document
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from PySide6.QtWidgets import QDialog

from mi_negocio.backup_archive import check_database, create_backup, unpack_backup
from mi_negocio.catalog import ValidationError
from mi_negocio.customer_returns import CustomerReturnsRepository
from mi_negocio.profitability_repository import ProfitabilityRepository
from mi_negocio.quotes import QuotesRepository, QuoteDraft
from mi_negocio.repository import CatalogRepository
from mi_negocio.sales import SaleDraft, SaleLineInput, ReceiptInput, calculate_totals
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.storage import StorageError
from mi_negocio.ui.customer_receipt import build_quote, build_receipt
from mi_negocio.ui.pdf_preview import PdfPreview
from mi_negocio.ui.quote_dialog import QuoteDialog
from mi_negocio.ui.sale_detail_dialog import SaleDetailDialog
from mi_negocio.ui.sale_dialog import SaleDialog
from mi_negocio.ui.sale_lines_dialog import SaleLinesDialog
from mi_negocio.ui.sales_report import build_sales_report
from test_inventory_repository import ctx, start, balance
from test_fifo_repository import valued_buy
from test_customer_returns import put
from test_quotes import prefs


@pytest.mark.parametrize('included,price', [(True, 119000), (False, 100000)])
def test_discount_before_vat_and_fees_but_not_shipping(included, price):
    t = calculate_totals([SaleLineInput(1, 1, price)], 10000, 3000, Decimal(2), 100,
                         vat_enabled=True, vat_included=included, discount_bps=1000)
    assert t.discount_cents == price // 10
    assert (t.base_cents, t.vat_cents, t.subtotal_cents) == (90000, 17100, 107100)
    assert (t.total_cents, t.commission_cents, t.net_after_shipping_cents) == (117100, 2442, 111658)


@pytest.mark.parametrize('discount', [
    dict(discount_bps=10001), dict(discount_bps=-1), dict(discount_fixed_cents=-1),
    dict(discount_bps=100, discount_fixed_cents=1), dict(discount_fixed_cents=1001),
    dict(discount_bps=10000), dict(discount_bps=0.5), dict(discount_bps=1),
])
def test_invalid_discount_rejected(discount):
    with pytest.raises(ValidationError) as exc:
        calculate_totals([SaleLineInput(1, 1, 1000)], 0, 0, Decimal(0), 0, **discount)
    assert 'descuento' in exc.value.errors


def test_converted_quote_prorates_to_the_cent_and_preserves_prices(ctx, prefs):
    cat, p, service, inv = ctx
    start(inv, {p.id: 2})
    method = SettingsRepository(cat.connection).list_methods()[0]
    quotes = QuotesRepository(cat.connection)
    lines = (SaleLineInput(p.id, 2, 10001), SaleLineInput(service.id, 1, 10003))
    draft = QuoteDraft('Ana', lines, discount_bps=1000, vat_enabled=True)
    quote = quotes.save(draft)
    assert quote['discount_cents'] == 3001
    sale = quotes.convert(quote['id'], 1, method, 1)
    assert sale['discount_bps'] == 1000 and sale['discount_cents'] == 3001
    assert sale['base_cents'] == 27004 and sale['vat_cents'] == 5131
    assert sale['total_cents'] == quote['total_cents'] == sale['pending_cents'] == 32135
    assert sum(line['line_total_cents'] for line in sale['lines']) == 32135
    assert [line['unit_price_cents'] for line in sale['lines']] == [10001, 10003]
    assert balance(inv, p) == 0
    for html in (build_quote(quote, prefs), build_receipt(sale, None, prefs)):
        assert 'Descuento (10 %)' in html and '$ -30,01' in html and '$ 321,35' in html
    assert 'Descuento aplicado' in build_sales_report(SalesRepository(cat.connection).list_sales(), [])


def test_discount_installment_returns_and_profit(ctx, prefs):
    cat, p, _, inv = ctx
    start(inv)
    valued_buy(cat, p, 4, 10000, 'lot')
    method = SettingsRepository(cat.connection).list_methods()[0]
    repo = SalesRepository(cat.connection)
    today = date.today()
    draft = SaleDraft(today, '', (SaleLineInput(p.id, 3, 100000),), method.id, 1,
                      customer_name='Ana', discount_fixed_cents=30000)
    sale = repo.create(draft, request_id='sale', expected_method=method,
                       receipt=ReceiptInput(today, 1, 0), initial_payment_cents=100000)
    assert sale['pending_cents'] == 170000
    payment = repo.receipt_data(sale['id'], sale['payments'][0]['id'])
    assert '$ -300,00' in build_receipt(*payment, prefs)
    with pytest.raises(StorageError):
        repo.save_detail(sale['id'], invoice_ref='', has_withholding=False, tracking_number='',
                         lines=draft.lines, discount=dict(discount_fixed_cents=100))
    repo.add_payment(sale['id'], 170000, today, 1, request_id='rest')
    report = ProfitabilityRepository(cat.connection)
    assert report.report(today, today)['margin_cents'] == 240000
    returned = put(CustomerReturnsRepository(cat.connection), sale)
    assert returned['refund_cents'] == 72000
    assert repo.list_sales()[0]['total_cents'] == 198000
    assert report.report(today, today)['margin_cents'] == 178000
    assert balance(inv, p) == 2


def test_discount_changes_commission_tier_and_withholding(ctx):
    from mi_negocio.commissions import CommissionTier
    from mi_negocio.sales import PaymentMethod

    cat, p, _, _ = ctx
    method = SettingsRepository(cat.connection).save_method(PaymentMethod(
        0, 'Demo', '', Decimal(5), 0, tiers=(CommissionTier(100000, Decimal(3)),)))
    draft = SaleDraft(date.today(), 'F-1', (SaleLineInput(p.id, 1, 110000),), method.id, 1,
                      customer_name='Ana', discount_bps=1000, has_withholding=True)
    repo = SalesRepository(cat.connection)
    sale = repo.create(draft, request_id='discount-tier', expected_method=method)
    assert sale['total_cents'] == 99000
    assert sale['commission_cents'] == 4950
    assert sale['withholding_cents'] == 2475
    with pytest.raises(StorageError):
        repo.create(replace(draft, discount_bps=500), request_id='discount-tier', expected_method=method)


def test_quote_form_fixed_discount_and_edit(qtbot, ctx, prefs, monkeypatch):
    cat, p, _, _ = ctx
    repo = QuotesRepository(cat.connection)
    dialog = QuoteDialog(cat, repo, prefs)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.customer.setText('Ana')
    dialog.product.setCurrentIndex(dialog.product.findData(p.id))
    dialog.append_item()
    dialog.discount.add.click()
    dialog.discount.kind.setCurrentIndex(1)
    dialog.discount.value.setText('150')
    dialog.pdf.setChecked(False)
    dialog.save.click()
    assert dialog.discount.value.property('invalid') and repo.list_quotes() == []
    dialog.discount.value.setText('10,01')
    assert '$ 89,99' in dialog.total.text()
    pages = []
    monkeypatch.setattr(PdfPreview, 'exec', lambda d: pages.append(preview_document(d).getAllText(0).text()))
    dialog.preview.click()
    assert 'Descuento' in pages[0] and '89,99' in pages[0] and not repo.list_quotes()
    dialog.save.click()
    q = repo.get(dialog.saved_id)
    edit = QuoteDialog(cat, repo, prefs, quote=q)
    qtbot.addWidget(edit)
    assert edit.discount.kind.currentData() == 'fixed' and edit.discount.value.text() == '10,01'
    edit.table.cellWidget(0, 1).setValue(2)
    assert edit.draft().totals().total_cents == 18999
    edit.discount.remove.click()
    assert edit.draft().totals().total_cents == 20000
    edit.pdf.setChecked(False)
    edit.save.click()
    assert repo.get(q['id'])['discount_cents'] == 0


def test_sale_form_discount_preview_edit_and_remove(qtbot, ctx, prefs, monkeypatch):
    cat, p, _, _ = ctx
    repo = SalesRepository(cat.connection)
    settings = SettingsRepository(cat.connection)
    dialog = SaleDialog(cat, settings, repo, preferences=prefs)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.customer.setText('Ana')
    dialog.product.setCurrentIndex(dialog.product.findData(p.id))
    dialog.append_line()
    dialog.method_buttons[1].click()
    dialog.account.setCurrentIndex(1)
    dialog.received.setChecked(False)
    dialog.discount.add.click()
    dialog.discount.value.setText('101')
    dialog.save.click()
    assert dialog.discount.value.property('invalid') and not repo.list_sales()
    dialog.discount.value.setText('12,5')
    assert dialog.totals().total_cents == 8750
    assert dialog.table.item(0, 3).text() == '$ 87,50'
    assert '12,50' in dialog.summary.discount_information.text()
    pages = []
    monkeypatch.setattr(PdfPreview, 'exec', lambda d: pages.append(preview_document(d).getAllText(0).text()))
    dialog.preview.click()
    assert 'Descuento' in pages[0] and '87,50' in pages[0] and not repo.list_sales()
    dialog.save.click()
    sale = repo.get(dialog.saved_id)
    assert sale['total_cents'] == 8750 and sale['discount_bps'] == 1250
    detail = SaleDetailDialog(sale['id'], settings, repo, preferences=prefs)
    qtbot.addWidget(detail)
    def edit(lines):
        assert lines.discount.value.text() == '12,5'
        lines.rows[0][1].setValue(2)
        lines.apply()
        return lines.result()
    monkeypatch.setattr(SaleLinesDialog, 'exec', edit)
    detail.edit_lines()
    assert detail.preview_sale()['total_cents'] == 17500
    detail.show_payment_preview()
    assert '200,00' in pages[-1] and '175,00' in pages[-1] and '25,00' in pages[-1]
    detail.persist()
    assert detail.result() == QDialog.Accepted
    assert repo.get(sale['id'])['discount_cents'] == 2500
    restored = repo.save_detail(sale['id'], lines=(SaleLineInput(p.id, 2, 10000),), discount={},
                                invoice_ref='', has_withholding=False, tracking_number='')
    assert restored['discount_cents'] == 0 and restored['total_cents'] == 20000


def test_upgrade_from_41_and_backup(ctx, tmp_path):
    cat, p, _, _ = ctx
    method = SettingsRepository(cat.connection).list_methods()[0]
    lines = (SaleLineInput(p.id, 1, 10000),)
    draft = SaleDraft(date.today(), '', lines, method.id, 1, customer_name='Demo')
    original = SalesRepository(cat.connection).create(draft, request_id='old', expected_method=method)
    q = QuotesRepository(cat.connection).save(QuoteDraft('Demo', lines))
    with cat.connection:
        for table in ('sales', 'quotes'):
            for field in ('discount_cents', 'discount_bps'):
                cat.connection.execute(f'ALTER TABLE {table} DROP COLUMN {field}')
        cat.connection.execute('PRAGMA user_version=41')
    cat.close()
    path = tmp_path / 'db'
    assert check_database(path)[0] == 41
    upgraded = CatalogRepository(path)
    try:
        assert QuotesRepository(upgraded.connection).get(q['id']) == q
        sales = SalesRepository(upgraded.connection)
        assert sales.create(draft, request_id='old', expected_method=method) == original
        saved = sales.create(replace(draft, discount_bps=1500), request_id='new', expected_method=method)
        create_backup(upgraded.connection, tmp_path / 'copy.nimbo', {}, password='prueba de respaldo')
    finally:
        upgraded.close()
    unpack_backup(tmp_path / 'copy.nimbo', tmp_path / 'restored', password='prueba de respaldo')
    restored = CatalogRepository(tmp_path / 'restored' / 'catalog.sqlite3')
    try:
        assert SalesRepository(restored.connection).get(saved['id']) == saved
    finally:
        restored.close()
