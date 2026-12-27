from menu_helpers import menu_actions
from datetime import date
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.ui.sale_detail_dialog import SaleDetailDialog
from mi_negocio.ui.sales_page import SalesPage
from test_inventory_repository import ctx
from test_customer_returns import setup


def test_paid_sale_shows_receipt_summary_not_disabled_form(qtbot,ctx):
    cat,p,inv,sales,sale,returns=setup(ctx)
    d=SaleDetailDialog(sale['id'],SettingsRepository(cat.connection),sales);qtbot.addWidget(d);d.show()
    assert not d.payment_method.isVisible()
    assert not d.received.isVisible()
    assert not d.receipt_date.isVisible() and not d.account.isVisible() and not d.commission.isVisible()
    assert d.recorded_receipt.isVisible() and 'Solo lectura' in d.recorded_receipt.text()
    assert '3.000,00' in d.recorded_receipt.text()
    assert not d.withholding.isVisible()
    assert d.recorded_withholding.isVisible()
    assert d.invoice.isVisible() and d.invoice.isEnabled()
    assert not d.shipping_date.isVisible() and not d.shipping_method.isVisible()
    assert not d.tracking.isVisible()
    assert 'Sin envío' in d.recorded_shipping.text()


def test_unpaid_sale_still_offers_valid_collection_fields(qtbot,ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    d=SaleDetailDialog(sale['id'],SettingsRepository(cat.connection),sales);qtbot.addWidget(d);d.show()
    assert d.received.isVisible() and d.received.isEnabled()
    d.received.setChecked(True)
    assert d.receipt_date.isVisible() and d.account.isVisible()
    d.persist()
    assert sales.get(sale['id'])['received']


def test_menu_disabled_actions_have_explicit_gray_style_and_no_shipping(qtbot,ctx):
    cat,p,inv,sales,sale,returns=setup(ctx)
    page=SalesPage(cat,SettingsRepository(cat.connection),sales);qtbot.addWidget(page)
    menu=page.build_sale_menu(0)
    assert 'QMenu::item:disabled' in menu.styleSheet()
    actions=menu_actions(menu)
    assert not actions['Registrar abono'].isEnabled()
    assert actions['Registrar envío'].isEnabled()


def test_paid_shipping_hides_locked_date_but_keeps_supported_account_correction(qtbot,ctx):
    from mi_negocio.sales import ShippingPaymentInput
    cat,p,inv,sales,sale,returns=setup(ctx)
    with cat.connection:cat.connection.execute('UPDATE sales SET shipping_enabled=1,shipping_cost_cents=1000 WHERE id=?',(sale['id'],))
    sales.pay_shipping(sale['id'],ShippingPaymentInput(date.today(),1,'account'))
    d=SaleDetailDialog(sale['id'],SettingsRepository(cat.connection),sales);qtbot.addWidget(d);d.show()
    assert not d.shipping_date.isVisible() and not d.shipping_paid.isVisible()
    assert 'Solo lectura' in d.recorded_shipping.text()
    assert d.shipping_account.isVisible() and d.shipping_account.isEnabled()
    assert d.tracking.isVisible() and d.tracking.isEnabled()


def test_locked_shipping_preserves_tracking_in_summary(qtbot,ctx):
    cat,p,inv,sales,sale,returns=setup(ctx)
    with cat.connection:cat.connection.execute("UPDATE sales SET shipping_enabled=1,tracking_number='GUIA-123' WHERE id=?",(sale['id'],))
    sales.cancel(sale['id'],'Prueba')
    d=SaleDetailDialog(sale['id'],SettingsRepository(cat.connection),sales);qtbot.addWidget(d);d.show()
    assert not d.tracking.isVisible()
    assert 'GUIA-123' in d.recorded_shipping.text()
