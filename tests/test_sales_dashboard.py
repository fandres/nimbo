from datetime import date
from PySide6.QtCore import QDate, Qt
from mi_negocio.repository import CatalogRepository
from mi_negocio.catalog import ProductInput,validate_product
from mi_negocio.ui.main_window import MainWindow
from mi_negocio.sales import SaleDraft,SaleLineInput,ReceiptInput


def test_tabs_filters_ranking_and_actions(qtbot,tmp_path):
    cat=CatalogRepository(tmp_path/'db');w=MainWindow(cat);qtbot.addWidget(w);w.show();w.navigate('sales')
    page=w.sales_page
    p=cat.create(validate_product(ProductInput('A','Máquina','product','100')))
    m=page.settings.list_methods()[0]
    row=page.sales.create(SaleDraft(date.today(),'F1',(SaleLineInput(p.id,2,10000),),m.id,1,customer_name='Cliente'),request_id='one',expected_method=m)
    page.refresh_sales()
    assert page.tabs.tabText(0)=='Resumen' and page.tabs.tabText(1)=='Movimientos'
    assert page.dashboard.data['total']==20000 and page.dashboard.data['products'][0]['units']==2
    page.tabs.setCurrentIndex(1)
    assert page.table.isVisible()
    from PySide6.QtWidgets import QPushButton
    button=next(b for b in page.table.cellWidget(0,7).findChildren(QPushButton) if b.text()=='Confirmar cobro')
    assert button.text()=='Confirmar cobro'
    qtbot.mouseClick(button,Qt.LeftButton)
    from mi_negocio.ui.receipt_dialog import ReceiptDialog
    assert isinstance(page.dialog,ReceiptDialog) and page.dialog.sale['id']==row['id']
    assert not page.sales.get(row['id'])['received']
    page.dialog.reject();page.search.setText('no existe')
    assert page.dashboard.data['total']==0 and not page.rows
    page.search.clear();page.show_pending()
    assert page.tabs.currentIndex()==1 and page.state.currentData() is False
    w.close();cat.close()


def test_quick_period_and_invalid_filters_clear_dashboard(qtbot,tmp_path):
    cat=CatalogRepository(tmp_path/'db');w=MainWindow(cat);qtbot.addWidget(w);page=w.sales_page
    assert page.month.currentData()==date.today().month
    page.last_three_months()
    today=QDate.currentDate()
    assert page.use_dates.isChecked() and page.start.date()==QDate(today.year(),today.month(),1).addMonths(-2)
    assert page.end.date()==today
    page.min_total.setText('200');page.max_total.setText('100')
    assert page.dashboard.data is None and page.error.text()
    page._clear_amounts();assert page.dashboard.data is not None
    w.close();cat.close()


def test_dashboard_fits_desktop_and_preserves_filters(qtbot,tmp_path):
    cat=CatalogRepository(tmp_path/'db');w=MainWindow(cat);qtbot.addWidget(w);w.resize(1320,720);w.show();w.navigate('sales');page=w.sales_page
    page.search.setText('Cliente');page.withholding.setCurrentIndex(1)
    for _ in range(5):qtbot.wait(10)
    assert page.dashboard.verticalScrollBar().maximum()==0
    page.tabs.setCurrentIndex(1);page.tabs.setCurrentIndex(0)
    assert page.search.text()=='Cliente' and page.withholding.currentData() is True
    page.dashboard.kind.setCurrentIndex(1)
    assert 'servicios' in page.dashboard.rank_hint.text()
    page.dashboard.rank_metric.setCurrentIndex(1)
    assert page.dashboard.data['total']==0
    w.close();cat.close()


def test_populated_summary_fits_without_scrolling_after_resize(qtbot, tmp_path):
    from PySide6.QtWidgets import QApplication
    from mi_negocio.demo import seed

    db = tmp_path / 'demo'
    seed(db)
    cat = CatalogRepository(db)
    window = MainWindow(cat)
    qtbot.addWidget(window)
    window.show()
    window.navigate('sales')
    page = window.sales_page
    page.month.setCurrentIndex(0)
    dashboard = page.dashboard
    qtbot.waitExposed(window)
    for width, height in [(1440, 900), (1280, 800), (1320, 720), (1440, 960)]:
        window.resize(width, height)
        QApplication.processEvents()
        QApplication.processEvents()
        assert dashboard.verticalScrollBar().maximum() == 0, (width, height)
        viewport = dashboard.viewport().rect()
        for frame in (dashboard.trend_frame, dashboard.rank_frame, dashboard.recent_frame,
                      dashboard.collection_frame, dashboard.cost_frame):
            assert frame.isVisible() and viewport.contains(frame.geometry())
        assert all(dashboard.recent_rows.itemAt(i).widget().isVisible() for i in range(2))
        assert all(label.isVisible() for label, _, _ in dashboard.rank_rows)
    window.close()
    cat.close()


def test_dashboard_repository_failure_clears_values(qtbot,tmp_path,monkeypatch):
    from mi_negocio.storage import StorageError
    cat=CatalogRepository(tmp_path/'db');w=MainWindow(cat);qtbot.addWidget(w);w.show();page=w.sales_page
    def fail(*args):raise StorageError('Base ocupada')
    monkeypatch.setattr(page.sales,'list_lines',fail)
    page.refresh_sales()
    assert page.dashboard.data is None and page.dashboard.values['total'].text()=='—'
    assert page.error.text()=='Base ocupada'
    w.close();cat.close()


def test_summary_shortcuts_keep_period_and_filter_pending(qtbot,tmp_path):
    cat=CatalogRepository(tmp_path/'db');w=MainWindow(cat);qtbot.addWidget(w);w.show();w.navigate('sales')
    page=w.sales_page;p=cat.create(validate_product(ProductInput('A','Máquina','product','100')));m=page.settings.list_methods()[0]
    for i in range(2):
        page.sales.create(SaleDraft(date.today(),'F'+str(i),(SaleLineInput(p.id,1,10000),),m.id,1,customer_name='Cliente'),request_id=str(i),expected_method=m,receipt=ReceiptInput(date.today(),1,0) if i==0 else None)
    page.search.setText('Cliente');page.refresh_sales()
    period=(page.month.currentData(),page.year.currentData())
    qtbot.mouseClick(page.dashboard.kpi_cards[1],Qt.LeftButton)
    assert page.tabs.currentIndex()==1 and len(page.rows)==2
    page.tabs.setCurrentIndex(0)
    qtbot.mouseClick(page.dashboard.kpi_cards[3],Qt.LeftButton)
    assert page.tabs.currentIndex()==1 and page.state.currentData() is False
    assert len(page.rows)==1 and not page.rows[0]['received']
    assert (page.month.currentData(),page.year.currentData())==period
    assert page.search.text()=='Cliente'
    page.tabs.setCurrentIndex(0)
    qtbot.keyClick(page.dashboard.kpi_cards[0],Qt.Key_Space)
    assert page.tabs.currentIndex()==1
    w.close();cat.close()


def test_sales_indicators_show_their_contents_at_both_widths(qtbot, tmp_path):
    from PySide6.QtWidgets import QApplication, QLabel
    from mi_negocio.ui.style import format_cop

    cat = CatalogRepository(tmp_path / 'db')
    window = MainWindow(cat)
    qtbot.addWidget(window)
    window.show()
    window.navigate('sales')
    page = window.sales_page
    dashboard = page.dashboard
    product = cat.create(validate_product(ProductInput('P01', 'Producto', 'product', '3400000')))
    method = page.settings.list_methods()[0]
    sale = page.sales.create(
        SaleDraft(date.today(), 'F1', (SaleLineInput(product.id, 1, 340000000),),
                  method.id, 1, customer_name='Cliente'),
        request_id='venta', expected_method=method,
    )
    page.sales.add_payment(sale['id'], 200000000, date.today(), 1, request_id='abono')
    page.refresh_sales()
    assert dashboard.values['total'].text() == format_cop(340000000)
    assert dashboard.values['count'].text() == '1'
    assert dashboard.values['average'].text() == format_cop(340000000)
    assert dashboard.values['pending'].text() == format_cop(140000000)

    # Check actual label geometry, since even a collapsed button receives clicks.
    for width, columns in [(1250, 4), (720, 2), (1100, 4)]:
        dashboard.setFixedWidth(width)
        QApplication.processEvents()
        qtbot.waitUntil(lambda: dashboard._compact == (columns == 2))
        for frame in dashboard.kpi_cards:
            for label in frame.findChildren(QLabel):
                assert label.isVisible() and label.text()
                assert frame.contentsRect().contains(label.geometry())
                assert label.height() >= label.fontMetrics().height()
    window.close()
    cat.close()


def test_recent_sales_show_filtered_rows_and_select_movement(qtbot, tmp_path):
    cat = CatalogRepository(tmp_path / 'db')
    window = MainWindow(cat)
    qtbot.addWidget(window)
    window.resize(1400, 980)
    window.show()
    window.navigate('sales')
    page = window.sales_page
    dashboard = page.dashboard
    product = cat.create(validate_product(ProductInput('P01', 'Cuaderno', 'product', '10000')))
    method = page.settings.list_methods()[0]
    for number in range(1, 6):
        customer = 'Papelería' if number < 5 else 'Otro cliente'
        sale = page.sales.create(
            SaleDraft(date.today(), f'F{number}', (SaleLineInput(product.id, 1, 1000000),),
                      method.id, 1, customer_name=customer),
            request_id=str(number), expected_method=method,
        )
        if number == 3:
            page.sales.add_payment(sale['id'], 400000, date.today(), 1, request_id='abono')
        if number == 5:
            page.sales.cancel(sale['id'], 'Duplicada')
    page.refresh_sales()
    page.search.setText('Papelería')
    qtbot.waitExposed(window)
    qtbot.waitUntil(lambda: dashboard.recent_rows.count() == 3)
    buttons = [dashboard.recent_rows.itemAt(i).widget() for i in range(3)]
    for number, button in zip((4, 3, 2), buttons):
        assert f'F{number}' in button.accessibleName()
        assert 'Papelería' in button.accessibleName()
        assert '$ 10.000,00' in button.accessibleName()
    assert 'Recibido parcialmente' in buttons[1].accessibleName()
    assert all(button.isVisible() for button in buttons)
    window.resize(1320, 720)
    qtbot.waitUntil(lambda: not buttons[2].isVisible())
    assert buttons[0].isVisible() and buttons[1].isVisible()
    window.resize(1400, 980)
    qtbot.waitUntil(buttons[2].isVisible)
    qtbot.mouseClick(buttons[1], Qt.LeftButton)
    assert page.tabs.currentIndex() == 1 and page.search.text() == 'Papelería'
    assert page.table.currentRow() == 1 and page.table.item(1, 2).text() == 'F3'
    assert page.table.selectionModel().isRowSelected(1)
    assert page.detail_button.isEnabled() and page.dialog is None
    page.tabs.setCurrentIndex(0)
    page.search.setText('F3')
    assert dashboard.recent_rows.count() == 1
    qtbot.keyClick(dashboard.recent_rows.itemAt(0).widget(), Qt.Key_Space)
    assert page.tabs.currentIndex() == 1 and page.table.currentRow() == 0
    page.tabs.setCurrentIndex(0)
    qtbot.mouseClick(dashboard.all_recent, Qt.LeftButton)
    assert page.tabs.currentIndex() == 1 and page.search.text() == 'F3'
    page.tabs.setCurrentIndex(0)
    page.search.setText('Sin coincidencias')
    assert dashboard.recent_rows.count() == 0 and not dashboard.recent_frame.isVisible()
    page.search.clear()
    page.validity.setCurrentIndex(page.validity.findData(True))
    assert 'Anulada' in dashboard.recent_rows.itemAt(0).widget().accessibleName()
    qtbot.mouseClick(dashboard.all_recent, Qt.LeftButton)
    assert page.tabs.currentIndex() == 1 and page.validity.currentData() is True
    page.tabs.setCurrentIndex(0)
    page.min_total.setText('2')
    page.max_total.setText('1')
    assert dashboard.recent_rows.count() == 0 and not dashboard.recent_frame.isVisible()
    window.close()
    cat.close()
