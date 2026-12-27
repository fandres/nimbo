from menu_helpers import menu_actions
from datetime import date
from PySide6.QtCore import QPoint,Qt
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.ui.sales_page import SalesPage
from mi_negocio.ui.receipt_dialog import ReceiptDialog
from test_inventory_repository import ctx
from test_customer_returns import setup


def test_abono_form_displays_balance_and_saves_partial(qtbot,ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    dialog=ReceiptDialog(sale['id'],SettingsRepository(cat.connection),sales,partial=True);qtbot.addWidget(dialog)
    dialog.payment_amount.setText('1200')
    assert '1.800,00' in dialog.summary.text()
    dialog.persist()
    assert sales.get(sale['id'])['pending_cents']==180000
    page=SalesPage(cat,SettingsRepository(cat.connection),sales);qtbot.addWidget(page)
    assert page.table.item(0,6).text()=='Recibido parcialmente'
    assert '1.200,00' in page.table.item(0,3).text() and '1.800,00' in page.table.item(0,3).text()


def test_context_menu_targets_row_and_obeys_permissions(qtbot,ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    page=SalesPage(cat,SettingsRepository(cat.connection),sales);qtbot.addWidget(page)
    menu=page.build_sale_menu(0)
    actions=menu_actions(menu)
    assert actions['Registrar abono'].isEnabled()
    assert actions['Cobrar saldo restante'].isEnabled()
    assert not actions['Eliminar venta'].isEnabled()
    assert 'Configuración → Ventas → Permisos' in actions['Eliminar venta'].toolTip()
    assert [a.text() for a in menu.actions() if not a.isSeparator()] == [
        'Ver venta', 'Registrar abono', 'Cobrar saldo restante',
        'Editar venta', 'Documentos', 'Devoluciones', 'Historial',
        'Anular venta', 'Eliminar venta']
    assert [a.text() for a in menu.actions() if a.menu()] == [
        'Editar venta', 'Documentos', 'Devoluciones', 'Historial']
    assert page.build_sale_menu(-1) is None
    sales.set_permission('edit',False);sales.set_permission('cancel',False)
    actions=menu_actions(page.build_sale_menu(0))
    assert not actions['Registrar abono'].isEnabled() and not actions['Anular venta'].isEnabled()
    assert actions['Ver venta'].isEnabled()
    sales.set_permission('cancel',True);sales.cancel(sale['id'])
    actions=menu_actions(page.build_sale_menu(0))
    assert not actions['Registrar abono'].isEnabled() and not actions['Registrar envío'].isEnabled()


def test_menu_disables_deletion_after_return(qtbot, ctx):
    from test_customer_returns import put
    cat, _, _, sales, sale, returns = setup(ctx)
    sales.set_permission('delete', True)
    put(returns, sale)
    page = SalesPage(cat, SettingsRepository(cat.connection), sales)
    qtbot.addWidget(page)
    actions = menu_actions(page.sale_menu(sale['id']))
    assert not actions['Anular venta'].isEnabled()
    assert not actions['Eliminar venta'].isEnabled()
    assert 'devoluciones' in actions['Eliminar venta'].toolTip()
    assert actions['Ver devoluciones / reembolsos'].isEnabled()


def test_detail_partial_never_labels_full_collection(qtbot,ctx):
    from mi_negocio.ui.sale_detail_dialog import SaleDetailDialog
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    sales.add_payment(sale['id'],100000,date.today(),1,request_id='a')
    dialog=SaleDetailDialog(sale['id'],SettingsRepository(cat.connection),sales);qtbot.addWidget(dialog)
    assert '2.000,00' in dialog.receipt_status.text()
    assert not dialog.received.isChecked()
    assert dialog.add_payment_button.isEnabled()
    assert dialog.edit_products.isEnabled() and dialog.edit_products.text() == 'Agregar productos'


def test_partial_amount_column_fits_balance_text(qtbot,ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    sales.add_payment(sale['id'],100000,date.today(),1,request_id='sizing')
    page=SalesPage(cat,SettingsRepository(cat.connection),sales);qtbot.addWidget(page)
    page.resize(1280,760);page.tabs.setCurrentIndex(1);page.show()
    widest=max(page.table.fontMetrics().horizontalAdvance(line) for line in page.table.item(0,3).text().splitlines())
    assert page.table.columnWidth(3)>=widest+36


def test_partial_status_is_orange_and_fits_in_list(qtbot,ctx):
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    sales.add_payment(sale['id'],100000,date.today(),1,request_id='partial-status')
    page=SalesPage(cat,SettingsRepository(cat.connection),sales);qtbot.addWidget(page)
    item=page.table.item(0,6)
    assert item.text()=='Recibido parcialmente'
    assert item.foreground().color().name()=='#975d00'
    assert page.table.columnWidth(6)>=page.table.fontMetrics().horizontalAdvance(item.text())+24


def test_pending_filter_includes_partial_and_partial_filter_excludes_unpaid(qtbot,ctx):
    from mi_negocio.sales import SaleDraft,SaleLineInput
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    settings=SettingsRepository(cat.connection);method=settings.list_methods()[0]
    second=sales.create(SaleDraft(date.today(),'',(SaleLineInput(p.id,1,100000),),method.id,1,customer_name='Sin abonos'),request_id='second',expected_method=method)
    sales.add_payment(sale['id'],100000,date.today(),1,request_id='partial-filter')
    page=SalesPage(cat,settings,sales);qtbot.addWidget(page)
    i=page.state.findText('Sin pagar completamente');assert i>=0
    page.state.setCurrentIndex(i)
    assert {r['id'] for r in page.rows}=={sale['id'],second['id']}
    i=page.state.findText('Recibido parcialmente');assert i>=0
    page.state.setCurrentIndex(i)
    assert [r['id'] for r in page.rows]==[sale['id']]


def test_reports_can_filter_partially_received_sales(qtbot,ctx):
    from mi_negocio.ui.reports_page import ReportPanel
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    sales.add_payment(sale['id'],100000,date.today(),1,request_id='report-partial')
    panel=ReportPanel('sales',cat.connection);qtbot.addWidget(panel)
    i=panel.state.findText('Recibido parcialmente');assert i>=0
    panel.state.setCurrentIndex(i)
    assert len(panel.rows)==1 and panel.rows[0]['partial']


def test_status_badge_does_not_paint_duplicate_text_behind_it(qtbot,ctx):
    from PySide6.QtWidgets import QStyleOptionViewItem
    cat,p,inv,sales,sale,returns=setup(ctx,paid=False)
    sales.add_payment(sale['id'],100000,date.today(),1,request_id='badge')
    page=SalesPage(cat,SettingsRepository(cat.connection),sales);qtbot.addWidget(page)
    option=QStyleOptionViewItem()
    delegate=page.table.itemDelegateForColumn(6)
    assert delegate is not None
    delegate.initStyleOption(option,page.table.model().index(0,6))
    assert option.text==''
    assert page.table.item(0,6).text()=='Recibido parcialmente'
