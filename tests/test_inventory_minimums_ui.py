from test_inventory_repository import ctx,start


def test_minimum_dialog_selection_filter_and_home_navigation(qtbot,ctx):
    from mi_negocio.ui.main_window import MainWindow
    cat,p,s,inv=ctx;start(inv,{p.id:2})
    window=MainWindow(cat);qtbot.addWidget(window)
    page=window.inventory_page
    assert not page.minimum_button.isEnabled()
    page.table.selectRow(0);assert page.minimum_button.isEnabled()
    page.open_minimum();dialog=page.minimum_dialog
    assert not dialog.enabled.isChecked()
    dialog.enabled.setChecked(True);dialog.quantity.setValue(2);dialog.persist()
    assert page.rows[0]['needs_restock']
    window.home_page.refresh_summary()
    assert len(window.home_page.snapshot['low_stock'])==1
    window.home_page.inventory_low_requested.emit()
    assert window.pages.currentWidget() is page
    assert page.low_only.isChecked() and len(page.rows)==1
    inv.set_minimum(p.id,None);page.refresh();assert page.table.rowCount()==0
    assert not page.minimum_button.isEnabled()
