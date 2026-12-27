import pytest
from datetime import date
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox
import mi_negocio.ui.inventory_outflows as module
from test_inventory_ui import context
from test_inventory_repository import start, balance
from test_inventory_outflows import take
from mi_negocio.inventory_outflows import OutflowsRepository
from mi_negocio.ui.inventory_page import InventoryPage


def test_buttons_without_adjustment_permission_and_confirm_guard(qtbot,tmp_path,monkeypatch):
    cat,p,inv=context(tmp_path);page=InventoryPage(inv);qtbot.addWidget(page);page.show()
    assert not page.outflow_button.isEnabled()
    start(inv,{p.id:5});page.refresh()
    assert page.outflows_button.isEnabled() and not page.outflow_button.isEnabled()
    page.table.selectRow(0)
    assert page.outflow_button.isEnabled() and not page.adjust_button.isEnabled()
    page.outflow_button.click();dialog=page.outflow_dialog
    dialog.quantity.setValue(2);dialog.persist()
    assert 'Motivo' in dialog.error.text()
    qtbot.waitUntil(dialog.reason.hasFocus)
    dialog.reason.setCurrentIndex(dialog.reason.findData('consumption'))
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.No)
    dialog.persist();assert balance(inv,p)==5
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.Yes)
    dialog.persist();assert balance(inv,p)==3
    assert page.table.item(0,2).text()=='3'
    assert OutflowsRepository(cat.connection).get(dialog.saved_id)['quantity']==2
    page.close();cat.close()


def test_list_detail_cancel_and_filter(qtbot,tmp_path,monkeypatch):
    cat,p,inv=context(tmp_path);start(inv,{p.id:4});row=take(cat,p,2,'personal')
    page=InventoryPage(inv);qtbot.addWidget(page);page.show();page.open_outflows()
    history=page.outflows_dialog
    assert len(history.rows)==1 and history.table.item(0,3).text()=='Uso personal'
    history.search.setText('no existe');assert history.table.rowCount()==0
    history.search.clear();history.table.selectRow(0);history.open_detail()
    detail=history.detail_dialog
    assert detail.documents.isEnabled() and detail.cancel_button.isEnabled()
    monkeypatch.setattr(module,'required_reason',lambda *a,**k:('',True))
    detail.cancel_outflow();assert balance(inv,p)==2 and detail.error.text()
    monkeypatch.setattr(module,'required_reason',lambda *a,**k:('No se utilizó',True))
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.Yes)
    detail.cancel_outflow();assert balance(inv,p)==4
    assert history.table.rowCount()==0 and page.table.item(0,2).text()=='4'
    history.state.setCurrentIndex(history.state.findData('cancelled'))
    assert history.table.rowCount()==1 and history.table.item(0,5).text()=='Anulada'
    history.table.selectRow(0);history.open_detail()
    assert not history.detail_dialog.cancel_button.isEnabled()
    page.close();cat.close()


def test_stale_form_requires_explicit_refresh(qtbot,tmp_path,monkeypatch):
    cat,p,inv=context(tmp_path);start(inv,{p.id:4})
    page=InventoryPage(inv);qtbot.addWidget(page);page.show();page.table.selectRow(0);page.open_outflow()
    dialog=page.outflow_dialog;dialog.reason.setCurrentIndex(dialog.reason.findData('loss'))
    take(cat,p,1,key='other')
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.Yes)
    dialog.persist()
    assert balance(inv,p)==3 and 'cambió' in dialog.error.text()
    dialog.refresh_button.click();dialog.persist()
    assert balance(inv,p)==2
    page.close();cat.close()


def test_main_window_refreshes_profitability_after_outflow(qtbot,tmp_path):
    from mi_negocio.ui.main_window import MainWindow
    from test_fifo_repository import valued_buy
    cat,p,inv=context(tmp_path);start(inv);valued_buy(cat,p,5,100,'a')
    window=MainWindow(cat);qtbot.addWidget(window)
    window.reports_page.tabs.setCurrentIndex(3)
    panel=window.reports_page.panels[3]
    before=panel.html
    take(cat,p,2)
    window.inventory_page.completed()
    assert panel.html!=before and 'Consumo del negocio' in panel.html
    assert '#1 · 001' in panel.html
    window.close();cat.close()


def test_clear_selection_disables_inventory_and_history_actions(qtbot,tmp_path):
    cat,p,inv=context(tmp_path);start(inv,{p.id:4});take(cat,p)
    page=InventoryPage(inv);qtbot.addWidget(page);page.show();page.table.selectRow(0)
    page.table.clearSelection()
    assert not page.outflow_button.isEnabled() and not page.history_button.isEnabled()
    page.open_outflow();assert not hasattr(page,'outflow_dialog')
    page.open_outflows();history=page.outflows_dialog;history.table.selectRow(0);history.table.clearSelection()
    assert not history.detail_button.isEnabled()
    history.open_detail();assert not hasattr(history,'detail_dialog')
    page.close();cat.close()


def test_changed_cost_during_confirmation_requires_reconfirmation(qtbot,tmp_path,monkeypatch):
    from dataclasses import replace
    from test_fifo_repository import valued_buy
    from mi_negocio.purchases_repository import PurchasesRepository,draft_from_record
    cat,p,inv=context(tmp_path);start(inv);buy,receipt=valued_buy(cat,p,3,100,'a')
    page=InventoryPage(inv);qtbot.addWidget(page);page.show();page.table.selectRow(0);page.open_outflow()
    dialog=page.outflow_dialog;dialog.reason.setCurrentIndex(1)
    def change_cost(*args,**kwargs):
        draft=draft_from_record(buy)
        PurchasesRepository(cat.connection).update(buy['id'],replace(draft,lines=(replace(draft.lines[0],unit_cost_cents=110),)),expected_revision=buy['revision'])
        return QMessageBox.Yes
    monkeypatch.setattr(QMessageBox,'question',change_cost)
    dialog.persist()
    assert balance(inv,p)==3 and not OutflowsRepository(cat.connection).list()
    assert 'costo' in dialog.error.text().lower()
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.Yes)
    dialog.refresh_button.click();dialog.persist()
    assert balance(inv,p)==2
    assert OutflowsRepository(cat.connection).get(dialog.saved_id)['valuation']['cost_cents']==110
    page.close();cat.close()


@pytest.mark.parametrize('typed',['0',''])
def test_zero_or_empty_quantity_is_not_silently_changed_to_one(qtbot,tmp_path,monkeypatch,typed):
    cat,p,inv=context(tmp_path);start(inv,{p.id:4})
    page=InventoryPage(inv);qtbot.addWidget(page);page.show();page.table.selectRow(0);page.open_outflow()
    dialog=page.outflow_dialog;dialog.reason.setCurrentIndex(1)
    qtbot.waitUntil(dialog.isVisible)
    edit=dialog.quantity.lineEdit();edit.setFocus();edit.selectAll();qtbot.keyClick(edit,Qt.Key_Backspace)
    if typed:qtbot.keyClicks(edit,typed)
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.Yes)
    qtbot.mouseClick(dialog.save,Qt.LeftButton)
    assert balance(inv,p)==4 and 'Cantidad' in dialog.error.text()
    page.close();cat.close()


def test_long_unbroken_product_fits_small_window(qtbot,tmp_path):
    cat,p,inv=context(tmp_path);start(inv,{p.id:2})
    with cat.connection:cat.connection.execute('UPDATE products SET code=?,name=? WHERE id=?',('X'*150,'Y'*300,p.id))
    from mi_negocio.ui.inventory_outflows import OutflowDialog
    dialog=OutflowDialog(OutflowsRepository(cat.connection),p.id);qtbot.addWidget(dialog)
    dialog.resize(700,480);dialog.show();qtbot.waitUntil(dialog.isVisible)
    assert dialog.width()<=700 and dialog.height()<=480
    assert dialog.save.isVisible() and dialog.save.geometry().bottom()<dialog.height()
    dialog.close();cat.close()


def test_corrected_validation_clears_old_marks_and_counts(qtbot,tmp_path):
    from PySide6.QtCore import QDate
    cat,p,inv=context(tmp_path);start(inv,{p.id:4})
    page=InventoryPage(inv);qtbot.addWidget(page);page.show();page.table.selectRow(0);page.open_outflow()
    dialog=page.outflow_dialog;dialog.reason.setCurrentIndex(1);take(cat,p)
    dialog.persist();assert dialog.refresh_button.property('invalid')
    dialog.refresh_preview();assert not dialog.refresh_button.property('invalid')
    dialog.reject();page.open_outflows();history=page.outflows_dialog
    history.start.setDate(QDate.currentDate().addDays(-1));history.end.setDate(QDate.currentDate().addDays(-2))
    assert history.table.rowCount()==0 and '1 salidas' not in history.summary.text()
    assert history.start.property('invalid')
    history.end.setDate(QDate.currentDate())
    assert not history.start.property('invalid') and not history.error.text()
    assert history.table.rowCount()==1
    page.close();cat.close()
