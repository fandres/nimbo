from PySide6.QtCore import Qt, QPoint
from PySide6.QtWidgets import QApplication, QLabel
from mi_negocio.repository import CatalogRepository
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.ui.home_page import HomePage
from mi_negocio.ui.style import HOME_ACTION_COLORS, STYLE


def test_full_cards_and_keyboard_trigger_correct_action_once(qtbot,tmp_path):
    repo=CatalogRepository(tmp_path/'db')
    page=HomePage(repo,sales=SalesRepository(repo.connection),purchases_available=True,expenses_available=True)
    qtbot.addWidget(page);page.setStyleSheet(STYLE);page.resize(1100,800);page.show()
    signals=[page.new_sale_requested,page.new_purchase_requested,page.new_expense_requested,page.pending_requested]
    for card,signal in zip(page.action_cards,signals):
        if card.layout():assert card.height() >= card.layout().minimumSize().height()
        assert card.cursor().shape()==Qt.PointingHandCursor
        assert all(label.testAttribute(Qt.WA_TransparentForMouseEvents) for label in card.findChildren(QLabel))
        with qtbot.waitSignal(signal):
            qtbot.mouseClick(card,Qt.LeftButton,pos=QPoint(card.width()-15,card.height()-15))
        card.setFocus()
        with qtbot.waitSignal(signal):
            qtbot.keyClick(card,Qt.Key_Space)
    assert HOME_ACTION_COLORS['purchases']=='#7040b0'
    repo.close()


def test_recent_sales_keep_columns_when_payment_status_changes(qtbot, tmp_path):
    repo = CatalogRepository(tmp_path / 'db')
    page = HomePage(repo)
    qtbot.addWidget(page)
    page.setStyleSheet(STYLE)
    sales = [
        dict(id=i, sold_on='2026-12-06', customer_name='Cliente', invoice_ref='',
             method_name=method, total_cents=total, received=i == 1)
        for i, (method, total) in enumerate([
            ('Efectivo', 15000000), ('Transferencia', 420000000), ('Tarjeta', 7500000)
        ], start=1)
    ]
    page.show()

    def columns():
        page.show_recent_sales(sales)
        QApplication.processEvents()
        rows = [page.recent_rows.itemAt(i).widget() for i in range(3)]
        positions = []
        for button in rows:
            cells = [button.layout().itemAt(i).widget() for i in range(5)]
            positions.append(tuple(cell.x() for cell in cells[:4]) + (cells[4].geometry().right(),))
            for cell in cells[3:]:
                assert cell.width() >= cell.sizeHint().width()
        assert len(set(positions)) == 1
        return positions[0]

    for width in (1100, 760):
        page.resize(width, 850)
        sales[1]['partial'] = False
        before = columns()
        sales[1]['partial'] = True
        assert columns() == before
        button = page.recent_rows.itemAt(1).widget()
        assert 'Recibido parcialmente' in button.accessibleName()
        with qtbot.waitSignal(page.sale_requested) as signal:
            qtbot.mouseClick(button, Qt.LeftButton)
        assert signal.args == [2, False]
    repo.close()
