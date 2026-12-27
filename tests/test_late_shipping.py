from menu_helpers import menu_actions
from datetime import date
import pytest
from test_inventory_repository import ctx,balance
from test_customer_returns import setup,put
from mi_negocio.storage import StorageError
from mi_negocio.catalog import ValidationError
from mi_negocio.settings_repository import SettingsRepository

@pytest.mark.parametrize('paid',[False,True])
def test_late_shipping_preserves_payments_and_stock(ctx,paid):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=paid)
    if not paid:sales.add_payment(sale['id'],100000,date.today(),1,request_id='part')
    before=sales.get(sale['id']);history=sales.payment_history(sale['id']);stock=balance(inv,p)
    result=sales.register_shipping(sale['id'],charged_cents=10000,cost_cents=8000,destination_city='Bogotá',tracking_number='ABC',expected_sale=before)
    assert result['shipping_enabled'] and result['shipping_cost_cents']==8000
    assert result['pending_cents']==before['pending_cents']+10000
    assert sales.payment_history(sale['id'])==history and balance(inv,p)==stock
    assert result['shipping_payment'] is None and sales.history(sale['id'])
    with pytest.raises(StorageError):sales.register_shipping(sale['id'],charged_cents=10000,cost_cents=8000)


def test_late_shipping_rejects_invalid_stale_and_returned_sale(ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    for amount in (-1,True):
        with pytest.raises(ValidationError):sales.register_shipping(sale['id'],charged_cents=amount,cost_cents=0)
    sales.add_payment(sale['id'],100000,date.today(),1,request_id='new')
    with pytest.raises(StorageError):sales.register_shipping(sale['id'],charged_cents=0,cost_cents=1,expected_sale=sale)
    assert not sales.get(sale['id'])['shipping_enabled']
    put(returns,sale)
    with pytest.raises(StorageError):sales.register_shipping(sale['id'],charged_cents=0,cost_cents=1)


def test_register_shipping_menu_and_form(qtbot,ctx):
    from mi_negocio.ui.sales_page import SalesPage
    from mi_negocio.ui.sale_detail_dialog import SaleDetailDialog
    from mi_negocio.ui.sale_shipping_dialog import SaleShippingDialog
    cat,p,inv,sales,sale,returns=setup(ctx)
    settings=SettingsRepository(cat.connection)
    page=SalesPage(cat,settings,sales);qtbot.addWidget(page)
    actions=menu_actions(page.build_sale_menu(0))
    assert actions['Registrar envío'].isEnabled()
    detail=SaleDetailDialog(sale['id'],settings,sales);qtbot.addWidget(detail);detail.show()
    assert detail.register_shipping_button.isVisible()
    dialog=SaleShippingDialog(sale['id'],settings,sales);qtbot.addWidget(dialog)
    dialog.cost.setText('80');dialog.charged.setText('100');dialog.show();qtbot.wait(20)
    dialog.grab().save('/tmp/nimbo-late-shipping.png');dialog.persist()
    assert sales.get(sale['id'])['pending_cents']==10000


def test_shipping_cost_only_keeps_sale_settled_and_money_unchanged(ctx):
    from mi_negocio.money_repository import MoneyRepository
    cat,p,inv,sales,sale,returns=setup(ctx)
    before=MoneyRepository(cat.connection).movements()
    result=sales.register_shipping(sale['id'],charged_cents=0,cost_cents=8000)
    assert result['received'] and result['pending_cents']==0
    assert MoneyRepository(cat.connection).movements()==before


def test_shipping_preserves_historical_retention_and_collects_extra(ctx):
    from mi_negocio.sales import informative_withholding
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    with cat.connection:cat.connection.execute('UPDATE sales SET has_withholding=1,withholding_deducted=1 WHERE id=?',(sale['id'],))
    sales.add_payment(sale['id'],300000,date.today(),1,request_id='all')
    history=sales.payment_history(sale['id'])
    sales.register_shipping(sale['id'],charged_cents=10000,cost_cents=8000)
    assert sales.payment_history(sale['id'])==history
    result=sales.add_payment(sale['id'],10000,date.today(),1,request_id='shipping')
    assert result['pending_cents']==0
    assert result['paid_withholding_cents']==informative_withholding(310000)


def test_shipping_permission_and_cancel_guards(ctx):
    cat,p,inv,sales,sale,returns=setup(ctx)
    sales.set_permission('edit',False)
    with pytest.raises(StorageError):sales.register_shipping(sale['id'],charged_cents=0,cost_cents=1)
    sales.set_permission('edit',True);sales.cancel(sale['id'],'Prueba')
    with pytest.raises(StorageError):sales.register_shipping(sale['id'],charged_cents=0,cost_cents=1)
