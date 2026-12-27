from datetime import date
from PySide6.QtWidgets import QMessageBox
from test_inventory_repository import ctx
from test_customer_returns import setup,put
from mi_negocio.ui.return_corrections import CancelReturnDialog
from mi_negocio.ui.customer_returns import ReturnsDialog,RefundDialog


def test_cancel_and_recovery_buttons_follow_actual_selection(qtbot,ctx,monkeypatch):
    cat,p,inv,sales,sale,repo=setup(ctx);ret=put(repo,sale);repo.refund(ret['id'],date.today(),1)
    listing=ReturnsDialog(repo);qtbot.addWidget(listing)
    assert not listing.cancel_button.isEnabled() and not listing.recover_button.isEnabled()
    listing.table.selectRow(0);assert listing.cancel_button.isEnabled()
    listing.table.clearSelection();assert not listing.cancel_button.isEnabled()
    dialog=CancelReturnDialog(repo,ret['id']);qtbot.addWidget(dialog)
    assert not dialog.save.isEnabled()
    dialog.reason.setPlainText('Modelo equivocado')
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.No)
    dialog.persist();assert not repo.get(ret['id'])['cancelled_at']
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.Yes)
    dialog.persist();assert repo.get(ret['id'])['cancelled_at']
    listing.refresh();listing.table.selectRow(0)
    assert not listing.cancel_button.isEnabled() and not listing.refund_button.isEnabled() and listing.recover_button.isEnabled()
    recovery=RefundDialog(repo,ret['id'],recovery=True);qtbot.addWidget(recovery)
    recovery.account.setCurrentIndex(recovery.account.findData(1));recovery.persist()
    listing.refresh();listing.table.selectRow(0)
    assert not listing.recover_button.isEnabled()


def test_recovery_pending_from_sales_and_home(qtbot,ctx):
    from mi_negocio.ui.sales_page import SalesPage
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.home_dashboard import home_snapshot
    cat,p,inv,sales,sale,repo=setup(ctx);ret=put(repo,sale);repo.refund(ret['id'],date.today(),1);repo.cancel(ret['id'],date.today(),'Error')
    assert home_snapshot(cat,sales)['pending_total']==80000
    page=SalesPage(cat,SettingsRepository(cat.connection),sales);qtbot.addWidget(page)
    page.show_pending()
    assert len(page.rows)==1 and page.rows[0]['pending_cents']==80000
    page.open_sale_detail(sale['id'],True)
    assert isinstance(page.dialog,ReturnsDialog)
    page.dialog.close()


def test_contact_shows_money_to_recover(qtbot,ctx):
    from mi_negocio.ui.contacts_page import ContactsPage
    cat,p,inv,sales,sale,repo=setup(ctx);ret=put(repo,sale);repo.refund(ret['id'],date.today(),1);repo.cancel(ret['id'],date.today(),'Error')
    page=ContactsPage(cat.connection);qtbot.addWidget(page);page.table.selectRow(0)
    assert '800,00' in page.summary.text()
    assert page.history.item(0,3).text()=='Por recuperar'
