import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QWidget, QVBoxLayout
from mi_negocio.ui.style import STYLE


@pytest.mark.parametrize('name',['primary','secondaryAction','newPurchase','paymentChoice','catalogEdit','catalogDeactivate','catalogActivate','link','quietAction','homeNewSale','futurePrimary'])
def test_disabled_actions_render_neutral_and_ignore_clicks(qtbot,name):
    host=QWidget();host.setStyleSheet(STYLE);box=QVBoxLayout(host)
    button=QPushButton('Confirmar');button.setObjectName(name);button.setMinimumSize(220,44);button.setCheckable(True);button.setChecked(True);box.addWidget(button)
    qtbot.addWidget(host);host.show();button.setEnabled(False)
    clicks=[];button.clicked.connect(lambda:clicks.append(True))
    qtbot.mouseMove(button);qtbot.mouseClick(button,Qt.LeftButton)
    image=button.grab().toImage();color=image.pixelColor(8,button.height()//2)
    assert max(color.red(),color.green(),color.blue())-min(color.red(),color.green(),color.blue())<=15
    assert min(color.red(),color.green(),color.blue())>210
    assert not clicks
    button.setEnabled(True);qtbot.mouseClick(button,Qt.LeftButton);assert clicks==[True]


def test_sales_action_requires_actual_selection(qtbot,tmp_path):
    from test_inventory_ui import context
    from test_inventory_repository import sell
    from mi_negocio.ui.sales_page import SalesPage
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.sales_repository import SalesRepository
    cat,p,inv=context(tmp_path);sell(cat,p)
    page=SalesPage(cat,SettingsRepository(cat.connection),SalesRepository(cat.connection));qtbot.addWidget(page)
    button=next(b for b in page.findChildren(QPushButton) if b.text()=='Ver detalle / Cobrar')
    assert not button.isEnabled()
    page.table.selectRow(0);assert button.isEnabled()
    page.table.clearSelection();assert not button.isEnabled()
    page.close();cat.close()


def test_purchase_product_actions_require_selection(qtbot,tmp_path):
    from test_inventory_ui import context
    from mi_negocio.ui.purchase_dialog import PurchaseDialog
    from mi_negocio.purchases_repository import PurchasesRepository
    from mi_negocio.purchases import PurchaseLineInput
    cat,p,inv=context(tmp_path);dialog=PurchaseDialog(cat,PurchasesRepository(cat.connection));qtbot.addWidget(dialog)
    assert not dialog.edit_line.isEnabled() and not dialog.remove_line.isEnabled()
    dialog.lines=[PurchaseLineInput(p.id,2,100)];dialog.refresh_lines();dialog.lines_table.selectRow(0)
    assert dialog.edit_line.isEnabled() and dialog.remove_line.isEnabled()
    dialog.lines_table.clearSelection();assert not dialog.edit_line.isEnabled() and not dialog.remove_line.isEnabled()
    dialog.close();cat.close()


def test_attachment_actions_require_file(qtbot,tmp_path):
    from test_inventory_ui import context
    from mi_negocio.ui.attachments_dialog import AttachmentsDialog
    cat,p,inv=context(tmp_path);dialog=AttachmentsDialog(cat.connection,'sale',1);qtbot.addWidget(dialog)
    for b in dialog.findChildren(QPushButton):
        if b.text() in ('Abrir','Ver carpeta','Quitar'):assert not b.isEnabled()
    dialog.close();cat.close()


def test_money_actions_require_selection(qtbot,tmp_path):
    from test_inventory_ui import context
    from mi_negocio.ui.money_page import MoneyPage
    from mi_negocio.money_repository import MoneyRepository
    cat,p,inv=context(tmp_path);page=MoneyPage(MoneyRepository(cat.connection));qtbot.addWidget(page)
    assert not page.view_button.isEnabled() and not page.cancel_button.isEnabled()
    buttons=[b for b in page.findChildren(QPushButton) if b.text() in ('Configurar saldo inicial','Historial')]
    assert len(buttons)==2 and all(not b.isEnabled() for b in buttons)
    page.accounts_table.selectRow(0);assert all(b.isEnabled() for b in buttons)
    page.accounts_table.clearSelection();assert all(not b.isEnabled() for b in buttons)
    page.close();cat.close()


def test_cost_actions_and_quick_rows_require_selection(qtbot,tmp_path):
    from test_inventory_ui import context
    from mi_negocio.ui.purchase_cost_editor import PurchaseCostEditor
    from mi_negocio.purchases import PurchaseCostInput
    from mi_negocio.ui.quick_entry_dialog import QuickEntryDialog
    editor=PurchaseCostEditor();qtbot.addWidget(editor)
    buttons=[b for b in editor.findChildren(QPushButton) if b.text() in ('Editar','Quitar')]
    assert all(not b.isEnabled() for b in buttons)
    editor.set_costs((PurchaseCostInput('taxes','',100),));editor.table.selectRow(0)
    assert all(b.isEnabled() for b in buttons)
    editor.table.clearSelection();assert all(not b.isEnabled() for b in buttons)
    cat,p,inv=context(tmp_path);quick=QuickEntryDialog(cat.connection,'expenses');qtbot.addWidget(quick)
    controls=[b for b in quick.findChildren(QPushButton) if b.text() in ('Duplicar fila','Quitar filas')]
    quick.table.clearSelection();assert all(not b.isEnabled() for b in controls)
    quick.table.selectRow(0);assert all(b.isEnabled() for b in controls)
    quick.close();editor.close();cat.close()


def test_catalog_clear_selection_disables_actions(qtbot,tmp_path):
    from test_inventory_ui import context
    from mi_negocio.ui.catalog_page import CatalogPage
    cat,p,inv=context(tmp_path);page=CatalogPage(cat);qtbot.addWidget(page)
    page.table.selectRow(0);assert page.edit_button.isEnabled()
    page.table.clearSelection();assert not page.edit_button.isEnabled() and not page.active_button.isEnabled()
    page.close();cat.close()


def test_loan_actions_and_concept_removal_need_selection(qtbot,tmp_path):
    from test_inventory_ui import context
    from mi_negocio.ui.loans_page import LoansPage
    from mi_negocio.loans_repository import LoansRepository
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.ui.purchase_concepts_editor import PurchaseConceptsEditor
    cat,p,inv=context(tmp_path)
    page=LoansPage(LoansRepository(cat.connection),SettingsRepository(cat.connection));qtbot.addWidget(page)
    buttons=[b for b in page.findChildren(QPushButton) if b.text() in ('Registrar pago','Corregir saldo inicial','Historial','Anular pago seleccionado')]
    assert len(buttons)==4 and all(not b.isEnabled() for b in buttons)
    concepts=PurchaseConceptsEditor(cat.connection);qtbot.addWidget(concepts)
    concepts.table.selectRow(0);assert concepts.remove.isEnabled()
    concepts.table.clearSelection();assert not concepts.remove.isEnabled()
    page.close();concepts.close();cat.close()
