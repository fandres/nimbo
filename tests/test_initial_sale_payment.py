from datetime import date
import pytest
from mi_negocio.sales import SaleDraft,SaleLineInput,ReceiptInput
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.storage import StorageError
from test_inventory_repository import ctx,start,balance


def test_create_with_initial_payment_is_atomic_and_idempotent(ctx):
    cat,p,service,inv=ctx;start(inv)
    from test_fifo_repository import valued_buy
    valued_buy(cat,p,5,10000,'stock')
    sales=SalesRepository(cat.connection);m=SettingsRepository(cat.connection).list_methods()[0]
    draft=SaleDraft(date.today(),'',(SaleLineInput(p.id,1,100000),),m.id,1,customer_name='Cliente')
    args=dict(request_id='first',expected_method=m,receipt=ReceiptInput(date.today(),1,5000),initial_payment_cents=40000)
    sale=sales.create(draft,**args)
    assert sale['partial'] and sale['pending_cents']==60000
    assert sale['paid_commission_cents']==2000 and sale['deposit_cents']==38000
    assert balance(inv,p)==4
    assert sales.create(draft,**args)['id']==sale['id']
    assert len(sales.payment_history(sale['id']))==1
    with pytest.raises(StorageError):sales.create(draft,**dict(args,initial_payment_cents=50000))
    for value in (0,-1,100001,True):
        with pytest.raises(StorageError):sales.create(draft,**dict(args,request_id='invalid',initial_payment_cents=value))
    assert len(sales.list_sales())==1 and balance(inv,p)==4


def test_new_sale_records_initial_abono_without_second_window(qtbot,ctx):
    from mi_negocio.ui.sale_dialog import SaleDialog
    cat,p,service,inv=ctx
    sales=SalesRepository(cat.connection);settings=SettingsRepository(cat.connection)
    d=SaleDialog(cat,settings,sales);qtbot.addWidget(d);d.show()
    d.customer.setText('Cliente');d.product.setCurrentIndex(1);d.append_line()
    d.line_editors[0][1].setText('1000');d.method_buttons[1].click();d.account.setCurrentIndex(1);d.received.setChecked(True)
    d.receipt_mode.setCurrentIndex(d.receipt_mode.findData('partial'))
    d.initial_payment.setText('400')
    total=d.totals().total_cents
    assert d.initial_payment.isVisible()
    assert 'Saldo pendiente' in d.initial_payment_summary.text()
    assert d.summary.headings[2].text()=='Ingreso de este abono'
    assert d.summary.values[2].text()=='$ 400,00'
    d.persist()
    row=sales.list_sales()[0]
    assert row['collected_cents']==40000 and row['pending_cents']==total-40000
    assert row['partial']
