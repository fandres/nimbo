from PySide6.QtWidgets import QLabel
from test_inventory_repository import ctx
from test_customer_returns import setup
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.sales import money


def test_payment_shortcuts_preview_and_custom_method(qtbot,ctx,tmp_path):
    from mi_negocio.ui.receipt_dialog import ReceiptDialog
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    settings=SettingsRepository(cat.connection)
    dialog=ReceiptDialog(sale['id'],settings,sales,partial=True);qtbot.addWidget(dialog);dialog.show()
    assert not dialog.confirm.isEnabled()
    qtbot.keyClicks(dialog.payment_amount, '2000,50')
    assert dialog.payment_amount.text() == '2.000,50'
    assert dialog.abono_value.text() == '$ 2.000,50'
    assert dialog.pending_value.text() == '$ 999,50'
    dialog.half_balance.click()
    assert dialog.payment_amount.text() == '1.500,00'
    assert money(dialog.payment_amount.text())==150000
    assert dialog.pending_value.text()=='$ 1.500,00'
    assert dialog.confirm.isEnabled()
    dialog.all_balance.click()
    assert money(dialog.payment_amount.text())==300000
    assert dialog.pending_value.text()=='$ 0,00'
    dialog.payment_amount.setText('3001')
    assert not dialog.confirm.isEnabled() and 'supera' in dialog.preview_notice.text()
    dialog.half_balance.click()
    method_id=dialog.method.itemData(dialog.method.count()-1)
    dialog.method_buttons[method_id].click()
    assert dialog.method.currentData()==method_id
    qtbot.wait(20)
    dialog.grab().save('/tmp/nimbo-abono-preview.png')
    dialog.account.setCurrentIndex(1);dialog.persist()
    updated=sales.get(sale['id'])
    assert updated['collected_cents']==150000 and updated['pending_cents']==150000
    assert sales.payment_history(sale['id'])[0]['method_id']==method_id


def test_partial_table_colors_refresh_after_final_payment(qtbot,ctx):
    from mi_negocio.ui.sales_page import SalesPage
    from datetime import date
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    sales.add_payment(sale['id'],100000,date.today(),1,request_id='part')
    page=SalesPage(cat,SettingsRepository(cat.connection),sales);qtbot.addWidget(page);page.resize(1200,780);page.show()
    row=next(i for i,s in enumerate(page.rows) if s['id']==sale['id'])
    widget=page.table.cellWidget(row,3)
    labels=widget.findChildren(QLabel)
    assert len(labels)==3
    assert '#137844' in labels[1].styleSheet() and 'Abonado' in labels[1].text()
    assert '#ad4b0d' in labels[2].styleSheet() and 'Pendiente' in labels[2].text()
    sales.add_payment(sale['id'],200000,date.today(),1,request_id='rest')
    page.refresh_sales()
    assert page.table.cellWidget(row,3) is None
