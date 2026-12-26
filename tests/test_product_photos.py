import json

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from mi_negocio.backup_archive import check_database, create_backup, unpack_backup
from mi_negocio.catalog import ProductInput, validate_product
from mi_negocio.operation_templates import Templates, sale_values
from mi_negocio.repository import CatalogRepository
from mi_negocio.ui.document_design import read_image
from mi_negocio.ui.sales_page import SalesPage
from test_custom_fields import store
from test_ui import enter, save, window


def photo(tmp_path):
    image = QImage(700, 450, QImage.Format_RGB32)
    image.fill(0xff2266bb)
    path = tmp_path / 'foto.png'
    assert image.save(str(path))
    return read_image(path, 320)


def test_upgrade_early_templates_and_backup(store, tmp_path):
    cat, settings, sales, method, draft = store
    data = sale_values(sales.create(draft, request_id='sale', expected_method=method))
    legacy = {k: v for k, v in data.items() if not k.startswith('shipping_')}
    with cat.connection as db:
        db.execute('DROP TABLE IF EXISTS product_photos')
        db.execute('DROP TABLE template_preferences')
        db.execute('ALTER TABLE operation_templates DROP COLUMN photo')
        db.execute("INSERT INTO operation_templates(kind,name,name_key,payload) VALUES ('sale','Kit','kit',?)",
                   (json.dumps(legacy),))
        db.execute('PRAGMA user_version=49')
    cat.close()
    path = tmp_path / 'db'
    assert check_database(path)[0] == 49
    upgraded = CatalogRepository(path)
    try:
        assert any(check_database(p)[0] == 49 for p in tmp_path.glob('db.backup-*'))
        assert check_database(path)[0] == 50
        templates = Templates(upgraded.connection, 'sale')
        assert templates.get(1)['payload'] == data
        assert templates.list()[0]['photo'] is None
        assert templates.limit() == 3 and templates.suggestions()
        assert Templates(upgraded.connection, 'expense').list() == []
    finally:
        upgraded.close()


def test_catalog_photo_lifecycle_and_backup(window, qtbot, tmp_path):
    dialog = enter(window, qtbot)
    data = photo(tmp_path)
    dialog.photo.set_image(data)
    save(dialog, qtbot)
    assert not window.table.item(0, 1).icon().isNull()
    cat = window.repository
    key = cat.list_products()[0].id
    cat.update(key, validate_product(ProductInput('010', 'Máquina', 'product', '90')))
    create_backup(cat.connection, tmp_path/'copy.nimbo', {}, password='prueba de respaldo')
    unpack_backup(tmp_path/'copy.nimbo', tmp_path/'restored', password='prueba de respaldo')
    restored = CatalogRepository(tmp_path/'restored'/'catalog.sqlite3')
    try:
        assert restored.photos([key]) == {key: data}
    finally:
        restored.close()
    window.table.selectRow(0)
    window.edit_button.click()
    assert window.dialog.photo.data == data
    window.dialog.photo.remove.click()
    window.dialog.reject()
    assert cat.photos([key])[key] == data
    window.edit_button.click()
    window.dialog.photo.remove.click()
    save(window.dialog, qtbot)
    assert window.table.item(0, 1).icon().isNull() and not cat.photos([key])


def test_first_template_without_active_products(store, qtbot, tmp_path):
    cat, settings, sales, method, draft = store
    cat.set_active(draft.lines[0].product_id, False)
    page = SalesPage(cat, settings, sales)
    qtbot.addWidget(page)
    page.show()
    button = page.template_button
    button.click()
    dialog = button.product_dialog
    assert dialog.isVisible()
    dialog.code.setText('P2')
    dialog.name.setText('Equipo')
    dialog.price.setText('1500')
    dialog.photo.set_image(photo(tmp_path))
    save(dialog, qtbot)
    editor = button.editor
    assert editor.isVisible() and editor.name.text() == 'Equipo'
    assert editor.rows[0][0].currentData() == cat.list_products(active=True)[0].id
    assert not editor.photo.preview.pixmap().isNull()
    editor.apply_button.click()
    assert not sales.list_sales()
    button.click()
    assert button.panel.saved_buttons[0].iconSize().width() == 62
    button.panel.close()


def test_choose_catalog_product_from_first_gallery(store, qtbot, tmp_path):
    cat, settings, sales, method, draft = store
    key = draft.lines[0].product_id
    product = validate_product(ProductInput('P1','Producto','product','100'))
    cat.update(key, product, photo=photo(tmp_path))
    sales.create(draft, request_id='sale', expected_method=method)
    page = SalesPage(cat, settings, sales)
    qtbot.addWidget(page)
    page.show()
    button = page.template_button
    button.click()
    assert button.panel.suggestion_buttons[0].iconSize().width() == 62
    combo = button.panel.first_product
    combo.showPopup()
    qtbot.keyClick(combo.view(), Qt.Key_Down)
    qtbot.keyClick(combo.view(), Qt.Key_Return)
    editor = button.editor
    assert editor.name.text() == 'Producto' and editor.rows[0][0].currentData() == key
    editor.apply_button.click()
    assert button.store.get(1)['photo'] is None
    cat.update(key, product, photo=None)
    button.click()
    assert button.panel.saved_buttons[0].iconSize().width() == 34
    button.panel.close()


def test_first_product_appears_in_catalog_even_if_template_cancelled(qtbot, tmp_path):
    from mi_negocio.ui.main_window import MainWindow
    cat = CatalogRepository(tmp_path/'db')
    main = MainWindow(cat)
    qtbot.addWidget(main)
    main.show()
    try:
        main.navigate('sales')
        button = main.sales_page.template_button
        button.click()
        dialog = button.product_dialog
        dialog.code.setText('B01')
        dialog.name.setText('Bolígrafo')
        dialog.price.setText('900')
        save(dialog, qtbot)
        button.editor.reject()
        main.navigate('catalog')
        assert main.catalog_page.table.rowCount() == 1
        assert main.catalog_page.table.item(0, 1).text() == 'Bolígrafo'
        assert not button.store.list()
    finally:
        main.close()
        cat.close()


def test_template_photo_override_and_combo(store, qtbot, tmp_path):
    cat, settings, sales, method, draft = store
    key = draft.lines[0].product_id
    data = photo(tmp_path)
    cat.update(key, validate_product(ProductInput('P1','Producto','product','100')), photo=data)
    page = SalesPage(cat, settings, sales)
    qtbot.addWidget(page)
    page.show()
    button = page.template_button
    button.edit({})
    editor = button.editor
    editor.rows[0][0].setCurrentIndex(1)
    assert editor.photo.fallback is not None
    editor.add_line()
    assert editor.photo.fallback is not None
    editor.rows[-1][-1].click()
    assert editor.photo.fallback is not None
    editor.photo.set_image(read_image(tmp_path/'foto.png', 120))
    assert editor.photo.data != data
    editor.photo.remove.click()
    assert editor.photo.data is None and not editor.photo.preview.pixmap().isNull()
    editor.reject()
    assert cat.photos([key])[key] == data


def test_failed_photo_write_keeps_product_unchanged(store, tmp_path):
    import pytest
    from mi_negocio.storage import StorageError
    cat, settings, sales, method, draft = store
    with cat.connection as db:
        db.execute('DROP TABLE product_photos')
    with pytest.raises(StorageError):
        cat.update(draft.lines[0].product_id, validate_product(ProductInput('P1','Otro','product','125')),
                   photo=photo(tmp_path))
    assert cat.list_products()[0].name == 'Producto'


def test_product_photo_is_used_by_suggestions_even_with_custom_template(store, qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    from mi_negocio.ui.catalog_page import CatalogPage
    cat, settings, sales, method, draft = store
    sales.create(draft, request_id='sale', expected_method=method)
    page = SalesPage(cat, settings, sales)
    catalog = CatalogPage(cat)
    qtbot.addWidget(page)
    qtbot.addWidget(catalog)
    catalog.show()
    catalog.table.selectRow(0)
    catalog.edit_button.click()
    photo(tmp_path)
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *args: (str(tmp_path/'foto.png'), ''))
    catalog.dialog.photo.choose.click()
    save(catalog.dialog, qtbot)
    page.show()
    button = page.template_button
    button.edit(button.store.suggestions()[0])
    editor = button.editor
    assert not editor.photo.preview.pixmap().isNull()
    custom = QImage(100, 100, QImage.Format_RGB32)
    custom.fill(0xffbb0011)
    assert custom.save(str(tmp_path/'custom.png'))
    editor.photo.set_image(read_image(tmp_path/'custom.png', 320))
    editor.apply_button.click()
    button.click()
    panel = button.panel
    try:
        def center_color(card):
            image = card.icon().pixmap(card.iconSize()).toImage()
            return image.pixelColor(image.rect().center())
        suggested = center_color(panel.suggestion_buttons[0])
        saved = center_color(panel.saved_buttons[0])
        assert suggested.blue() > suggested.red()
        assert saved.red() > saved.blue()
    finally:
        panel.close()


def test_kit_badge_counts_distinct_products_and_uses_first_available_photo(store, qtbot, tmp_path):
    from PySide6.QtWidgets import QLabel
    cat, settings, sales, method, draft = store
    second = cat.create(validate_product(ProductInput('P2','Máquina','product','900')), photo=photo(tmp_path))
    third = cat.create(validate_product(ProductInput('P3','Base','product','50')))
    page = SalesPage(cat, settings, sales)
    qtbot.addWidget(page)
    page.show()
    button = page.template_button
    button.edit({})
    editor = button.editor
    editor.name.setText('Equipo y accesorios')
    editor.rows[0][0].setCurrentIndex(editor.rows[0][0].findData(draft.lines[0].product_id))
    editor.rows[0][1].setValue(4)
    for key in (second.id, third.id):
        editor.add_line()
        combo = editor.rows[-1][0]
        combo.setCurrentIndex(combo.findData(key))
    assert not editor.photo.preview.pixmap().isNull()
    assert 'Kit +2' in editor.instructions.text()
    editor.apply_button.click()
    payload = button.store.get(1)['payload']
    button.store.save('Individual', dict(payload, lines=payload['lines'][:1]))
    button.click()
    panel = button.panel
    try:
        kit, single = panel.saved_buttons
        assert kit.findChild(QLabel, 'kitBadge').text() == 'Kit +2'
        assert kit.iconSize().width() == 62
        assert '3 productos' in kit.accessibleName()
        assert single.findChild(QLabel, 'kitBadge') is None
        assert '4 ud.' in single.accessibleName()
    finally:
        panel.close()
    cat.update(second.id, validate_product(ProductInput('P2','Máquina','product','900')), photo=None)
    button.click()
    try:
        kit = button.panel.saved_buttons[0]
        assert kit.iconSize().width() == 34
        assert kit.findChild(QLabel, 'kitBadge').isVisible()
    finally:
        button.panel.close()
