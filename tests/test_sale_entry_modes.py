from PySide6.QtCore import Qt, QSettings
from mi_negocio.ui.preferences import DisplayPreferences
from mi_negocio.ui.quote_dialog import QuoteDialog
from mi_negocio.catalog import ProductInput, validate_product
from test_product_photos import photo
from test_quotes import ctx, proposal, prefs
from test_shortcuts import shell
from test_custom_fields import store


def test_quote_chooses_catalog_image_and_follows_removals(qtbot, ctx, proposal, prefs, tmp_path, monkeypatch):
    from mi_negocio.ui import customer_receipt
    from PySide6.QtGui import QImage
    previews = []
    monkeypatch.setattr(customer_receipt, 'preview_pdf',
                        lambda *args, **options: previews.append(options['photo']))
    cat, product, service, _ = ctx
    repo, *_ = proposal
    data = photo(tmp_path)
    item = cat.create(validate_product(ProductInput('ZZ', 'Equipo', 'product', '500')), photo=data)
    dialog = QuoteDialog(cat, repo, prefs)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.customer.setText('Hugo')
    dialog.pdf.setChecked(False)

    def add(key):
        dialog.product.setCurrentIndex(dialog.product.findData(key))
        dialog.add.click()

    add(service.id)
    assert not dialog.photo.data
    add(item.id)
    assert dialog.photo.data == data == dialog.draft().photo
    dialog.preview.click()
    assert previews == [QImage.fromData(data)]
    dialog.table.cellWidget(1, 4).click()
    assert not dialog.photo.data
    add(item.id)
    dialog.save.click()
    saved = repo.get(dialog.saved_id)
    assert saved['photo'] == data
    customer_receipt.export_quote(dialog, repo, prefs, saved['id'])
    assert previews[1] == previews[0]
    cat.update(item.id, validate_product(ProductInput('ZZ', 'Equipo', 'product', '500')), photo=None)
    edit = QuoteDialog(cat, repo, prefs, quote=saved)
    qtbot.addWidget(edit)
    assert edit.photo.data == data


def test_quote_manual_photo_or_removal_takes_precedence(qtbot, ctx, proposal, prefs, tmp_path):
    cat = ctx[0]
    repo = proposal[0]
    data = photo(tmp_path)
    from mi_negocio.ui.document_design import read_image
    custom = read_image(tmp_path/'foto.png', 100)
    item = cat.create(validate_product(ProductInput('ZZ', 'Equipo', 'product', '500')), photo=data)
    dialog = QuoteDialog(cat, repo, prefs)
    qtbot.addWidget(dialog)
    dialog.photo.set_image(custom)
    dialog.product.setCurrentIndex(dialog.product.findData(item.id))
    dialog.add.click()
    assert dialog.photo.data == custom
    dialog.photo.remove.click()
    dialog.product.setCurrentIndex(dialog.product.findData(item.id))
    dialog.add.click()
    assert dialog.photo.data is None


def test_sales_modes_search_persistence_and_shortcuts(shell, qtbot):
    sales = shell.sales_page
    config = shell.settings_page
    shell.navigate('settings')
    config.focus_search()
    config.search.setText('plantillas de venta')
    qtbot.keyClick(config.search, Qt.Key_Return)
    assert config.current == ('Ventas', 'entry_modes')
    modes = config.sale_modes
    assert all(toggle.isChecked() for toggle in modes.values())
    modes['form'].click()
    prefs = DisplayPreferences(QSettings(config.preferences.settings.fileName(), QSettings.IniFormat))
    assert not prefs.sale_mode_enabled('form')
    qtbot.keyClick(shell, Qt.Key_F9)
    assert sales.isVisible() and sales.tabs.currentIndex() == sales.registered_tab
    assert sales.new_button.isHidden() and not sales.dialog
    shell.navigate('settings')
    modes['sheet'].click()
    assert not sales.tabs.isTabVisible(sales.registered_tab)
    assert sales.tabs.currentIndex() == 1
    shell.navigate('home')
    shell.home_page.new_sale_button.click()
    assert sales.template_button.product_dialog.isVisible()
    sales.template_button.product_dialog.reject()
    shell.navigate('settings')
    modes['templates'].click()
    assert shell.home_page.new_sale_button.isHidden()
    shell.navigate('sales')
    sales.tabs.setCurrentIndex(sales.quotes_tab)
    sales.tabs.setCurrentIndex(0)
    assert sales.template_button.isHidden() and sales.new_button.isHidden()
    shell.navigate('settings')
    for toggle in modes.values():
        toggle.click()
    shell.navigate('sales')
    assert sales.tabs.isTabVisible(sales.registered_tab)
    assert sales.new_button.isVisible() and sales.template_button.isVisible()


def test_sheet_and_templates_disabled_still_allow_sale_detail(store, qtbot, prefs):
    from mi_negocio.ui.sales_page import SalesPage
    from menu_helpers import menu_actions
    cat, settings, sales, method, draft = store
    sale = sales.create(draft, request_id='one', expected_method=method)
    prefs.set_sale_mode('sheet', False)
    prefs.set_sale_mode('templates', False)
    page = SalesPage(cat, settings, sales, preferences=prefs)
    qtbot.addWidget(page)
    page.show()
    page.tabs.setCurrentIndex(1)
    assert 'Guardar como plantilla' not in menu_actions(page.build_sale_menu(0))
    page.open_cell(0, 0)
    assert page.dialog.sale_id == sale['id'] and page.registered is None
    page.dialog.reject()


def test_all_mode_combinations_and_quotation_navigation(shell, qtbot):
    from itertools import product
    sales = shell.sales_page
    modes = shell.settings_page.sale_modes
    for form, sheet, templates in product((False, True), repeat=3):
        shell.navigate('settings')
        modes['form'].setChecked(form)
        modes['sheet'].setChecked(sheet)
        modes['templates'].setChecked(templates)
        shell.navigate('home')
        assert shell.home_page.new_sale_button.isVisible() == any((form, sheet, templates))
        shell.navigate('sales')
        sales.tabs.setCurrentIndex(sales.quotes_tab)
        assert sales.quotes.isVisible()
        assert sales.new_button.isHidden() and sales.template_button.isHidden()
        sales.tabs.setCurrentIndex(1)
        assert sales.new_button.isVisible() == form
        assert sales.tabs.isTabVisible(sales.registered_tab) == sheet
        assert sales.template_button.isVisible() == templates


def test_hide_then_restore_sheet_preserves_work_and_ctrl_n_starts_blank(shell, qtbot):
    page = shell.sales_page
    shell.navigate('sales')
    page.open_sheet()
    table = page.registered.table
    table.item(0, 1).setText('En preparación')
    try:
        shell.navigate('settings')
        modes = shell.settings_page.sale_modes
        modes['sheet'].click()
        modes['form'].click()
        modes['sheet'].click()
        shell.navigate('sales')
        assert table.item(0, 1).text() == 'En preparación'
        qtbot.keyClick(shell, Qt.Key_N, Qt.ControlModifier)
        assert page.tabs.currentIndex() == page.registered_tab
        assert not table.item(0, 1).text()
        assert table.item(1, 1).text() == 'En preparación'
    finally:
        page.registered.dirty = False


def test_only_templates_opens_prefilled_sale_from_home(shell, qtbot):
    page = shell.sales_page
    page.catalog.create(validate_product(ProductInput('A1','Equipo','product','500')))
    modes = shell.settings_page.sale_modes
    modes['form'].click()
    modes['sheet'].click()
    shell.home_page.new_sale_button.click()
    button = page.template_button
    assert button.panel.isVisible()
    button.panel.first_product.activated.emit(1)
    button.editor.apply_button.click()
    button.click()
    button.panel.saved_buttons[0].click()
    assert page.dialog.isVisible() and page.dialog.lines[0].unit_price_cents == 50000
    page.dialog.reject()
