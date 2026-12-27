from datetime import date, timedelta

import pytest

from mi_negocio.purchases import PurchaseDraft, PurchaseLineInput
from mi_negocio.purchases_repository import PurchasesRepository
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.storage import StorageError
from test_inventory_repository import ctx, start, sell


def test_plan_deducts_transit_and_cancelled_sales_and_keeps_minimum(ctx):
    cat, product, _, inventory = ctx
    with pytest.raises(StorageError):
        inventory.replenishment(30)
    start(inventory, {product.id: 11})
    inventory.set_minimum(product.id, 3)
    sell(cat, product, 7)
    second = sell(cat, product, 2, 'cancelled')
    SalesRepository(cat.connection).cancel(second['id'])
    PurchasesRepository(cat.connection).create(PurchaseDraft(
        date.today(), 'Proveedor', '', (PurchaseLineInput(product.id, 1, 5000),)), request_id='pending')
    before = inventory.state()
    plan, = inventory.replenishment(30)
    assert plan['available'] == 4 and plan['in_transit'] == 1
    assert plan['net_units'] == 7 and plan['suggested'] == 5
    assert inventory.replenishment(60)[0]['suggested'] == 2
    assert inventory.state() == before


def test_plan_subtracts_returns_and_detects_idle_stock(ctx):
    from test_customer_returns import setup, put
    cat, product, inventory, _, sale, returns = setup(ctx)
    put(returns, sale)
    plan, = inventory.replenishment(30)
    assert plan['net_units'] == 2 and plan['suggested'] == 0
    assert not plan['idle']
    later, = inventory.replenishment(30, today=date.today()+timedelta(days=30))
    assert later['idle'] and later['net_units'] == 0
    with pytest.raises(StorageError):
        inventory.replenishment(0)


def test_planning_filters_show_only_matching_products(qtbot, ctx):
    from mi_negocio.ui.inventory_page import InventoryPage
    cat, product, _, inventory = ctx
    page = InventoryPage(inventory)
    qtbot.addWidget(page)
    page.show()
    assert not page.planning_button.isEnabled()
    start(inventory, {product.id: 5})
    sell(cat, product, 4)
    page.refresh()
    page.planning_button.click()
    dialog = page.planning_dialog
    dialog.period.setCurrentIndex(dialog.period.findData(30))
    dialog.filter.setCurrentIndex(dialog.filter.findData('suggested'))
    assert dialog.table.rowCount() == 1
    assert dialog.table.item(0, 6).text() == '3'
    dialog.filter.setCurrentIndex(dialog.filter.findData('idle'))
    assert dialog.table.rowCount() == 0
    dialog.close()
