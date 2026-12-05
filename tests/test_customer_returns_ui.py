from datetime import date
from PySide6.QtWidgets import QMessageBox
from test_inventory_repository import ctx
from test_customer_returns import setup
from mi_negocio.ui.customer_returns import ReturnDialog, ReturnsDialog, ReturnSettings
from mi_negocio.settings_repository import SettingsRepository


def test_settings_snapshot_and_dialog_confirmation(qtbot,ctx,monkeypatch):
    cat,p,inv,sales,sale,repo=setup(ctx)
    widget=ReturnSettings(cat.connection);qtbot.addWidget(widget)
    widget.days.setValue(14);widget.percent.setValue(50);widget.persist()
    assert repo.policy()['days']==14
    dlg=ReturnDialog(repo,sale['id']);qtbot.addWidget(dlg);dlg.show()
    assert not dlg.save.isEnabled()
    dlg.controls[0][1].setValue(1);dlg.reason.setPlainText('No corresponde')
    assert dlg.save.isEnabled()
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.No)
    dlg.persist();assert repo.list()==[]
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.Yes)
    dlg.persist();assert repo.list()[0]['credit_cents']==80000


def test_listing_selection_and_refund(qtbot,ctx,monkeypatch):
    from test_customer_returns import put
    from mi_negocio.ui.customer_returns import RefundDialog
    cat,p,inv,sales,sale,repo=setup(ctx);row=put(repo,sale)
    listing=ReturnsDialog(repo);qtbot.addWidget(listing)
    assert not listing.refund_button.isEnabled()
    listing.table.selectRow(0);assert listing.refund_button.isEnabled()
    listing.table.clearSelection();assert not listing.refund_button.isEnabled()
    dlg=RefundDialog(repo,row['id']);qtbot.addWidget(dlg)
    dlg.account.setCurrentIndex(dlg.account.findData(1))
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.Yes)
    dlg.persist()
    assert repo.get(row['id'])['refunded_on']==date.today().isoformat()
    listing.refresh();listing.table.selectRow(0)
    assert not listing.refund_button.isEnabled()


def test_reduced_collection_detail_and_money_source(qtbot,ctx):
    from mi_negocio.sales import ReceiptInput
    from mi_negocio.ui.sale_detail_dialog import SaleDetailDialog
    from mi_negocio.ui.main_window import MainWindow
    from mi_negocio.ui.style import format_cop
    from test_customer_returns import put
    cat,p,inv,sales,sale,repo=setup(ctx,paid=False)
    put(repo,sale)
    sales.confirm_receipt(sale['id'],ReceiptInput(date.today(),1,0))
    row=sales.get(sale['id']);assert row['deposit_cents']==220000
    detail=SaleDetailDialog(sale['id'],SettingsRepository(cat.connection),sales);qtbot.addWidget(detail)
    assert format_cop(220000) in detail.summary.details[2].text()
    ret=put(repo,sale,key='second');repo.refund(ret['id'],date.today(),1)
    w=MainWindow(cat);qtbot.addWidget(w)
    w.open_money_source('customer_return',ret['id'])
    assert w.return_dialog.isVisible()
    assert w.return_dialog.rows[0]['sale_id']==sale['id']
    w.return_dialog.close()


def test_pending_shipping_can_be_paid_after_return_without_editing_sale(qtbot,ctx):
    from mi_negocio.ui.sale_detail_dialog import SaleDetailDialog
    from test_customer_returns import put
    cat,p,inv,sales,sale,repo=setup(ctx)
    with cat.connection:cat.connection.execute('UPDATE sales SET shipping_enabled=1,shipping_cost_cents=1000 WHERE id=?',(sale['id'],))
    put(repo,sale)
    detail=SaleDetailDialog(sale['id'],SettingsRepository(cat.connection),sales);qtbot.addWidget(detail)
    assert detail.shipping_paid.isEnabled()
    detail.shipping_paid.setChecked(True)
    detail.shipping_method.setCurrentIndex(detail.shipping_method.findData('account'))
    detail.shipping_account.setCurrentIndex(detail.shipping_account.findData(1))
    assert detail.save.isEnabled()
    detail.persist()
    row=sales.get(sale['id'])
    assert row['shipping_payment']['account_id']==1
    assert row['total_cents']==300000
    assert not repo.get(1)['refunded_on']


def test_refund_history_and_pdf_show_account_and_date(qtbot,ctx):
    from test_customer_returns import put
    from mi_negocio.ui.customer_returns import return_report
    cat,p,inv,sales,sale,repo=setup(ctx);row=put(repo,sale)
    repo.refund(row['id'],date.today(),1)
    name=cat.connection.execute('SELECT name FROM accounts WHERE id=1').fetchone()[0]
    listing=ReturnsDialog(repo);qtbot.addWidget(listing)
    assert name in listing.table.item(0,4).text()
    assert str(date.today()) in listing.table.item(0,4).text()
    html=return_report(repo.list())
    assert name in html
