"""Edición de propuestas. El inventario se comprueba al convertir la cotización."""
from PySide6.QtCore import QDate, Qt, QSignalBlocker, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFrame,
                               QGridLayout, QHBoxLayout, QHeaderView, QLineEdit, QPlainTextEdit,
                               QPushButton, QScrollArea, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from ..catalog import ValidationError
from ..discounts import discount_inputs
from .discount_fields import DiscountFields
from ..quotes import QuoteDraft
from ..sales import SaleLineInput, money
from ..storage import StorageError
from .contact_picker import ContactPicker
from .customer_receipt import export_quote, preview_quote
from .form_validation import amount_issue, check, required
from .document_design import ImageField
from .numeric_spinbox import NumericSpinBox
from .sales_widgets import SelectAllEdit, amount, date_edit, error_text, note
from .style import STYLE, format_cop
from .vat_fields import VatFields


class QuoteDialog(QDialog):
    def __init__(self, catalog, quotes, preferences, parent=None, quote=None):
        super().__init__(parent)
        self.quotes = quotes
        self.catalog = catalog
        self.preferences = preferences
        self.quote = quote or {}
        self.saved_id = None
        title = f'Cotización #{quote["id"]}' if quote else 'Nueva cotización'
        self.setWindowTitle(title)
        self.setStyleSheet(STYLE)
        self.resize(1020, min(790, self.screen().availableGeometry().height() - 54))
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 12, 20, 12)
        heading = QHBoxLayout()
        heading.addWidget(note(title, 'heading'))
        heading.addStretch()
        self.expires = QCheckBox('Válida hasta')
        self.valid_until = date_edit()
        self.valid_until.setDateRange(QDate.currentDate(), QDate(9999, 12, 31))
        self.valid_until.setDate(QDate.currentDate().addDays(15))
        self.expires.setChecked(True)
        self.expires.toggled.connect(self.valid_until.setEnabled)
        heading.addWidget(self.expires)
        heading.addWidget(self.valid_until)
        root.addLayout(heading)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        scroll.setWidget(body)
        root.addWidget(scroll, 1)
        content = QVBoxLayout(body)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(6)

        def card():
            frame = QFrame()
            frame.setObjectName('saleSection')
            layout = QVBoxLayout(frame)
            layout.setContentsMargins(14, 7, 14, 7)
            layout.setSpacing(4)
            content.addWidget(frame)
            return layout

        contact = QGridLayout()
        card().addLayout(contact)
        self.fields = {}
        for i, (key, label) in enumerate([('name', 'Cliente *'), ('identification', 'Cédula / NIT'),
                                           ('email', 'Correo'), ('phone', 'Celular')]):
            field = QLineEdit(self.quote.get('customer_' + key, ''))
            field.setAccessibleName(label)
            hint = 'Busca o escribe un cliente' if not i else 'Opcional'
            if key == 'identification' and preferences.require_sale_identification():
                hint = 'Necesario para vender'
            field.setPlaceholderText(hint)
            contact.addWidget(note(label, 'fieldHeading'), 0, i)
            contact.addWidget(field, 1, i)
            contact.setColumnStretch(i, (3, 2, 2, 2)[i])
            self.fields[key] = field
        self.customer = self.fields['name']
        self.picker = ContactPicker(catalog.connection, 'customer', self.customer,
                                    {k: v for k, v in self.fields.items() if k != 'name'})
        self.picker.selected_id = self.quote.get('contact_id')
        for col, (key, label) in enumerate([('city', 'Ciudad / municipio'), ('address', 'Dirección')]):
            field = QLineEdit(self.quote.get('customer_' + key, ''))
            field.setAccessibleName(label)
            field.setPlaceholderText(label + ' · opcional')
            contact.addWidget(field, 2, col * 2, 1, 2)
            self.fields[key] = field
        products = card()
        search = QHBoxLayout()
        self.product = QComboBox()
        self.product.setEditable(True)
        self.product.setInsertPolicy(QComboBox.NoInsert)
        self.product.setLineEdit(SelectAllEdit())
        self.product.lineEdit().setPlaceholderText('Buscar producto o servicio por código o nombre')
        self.product.addItem('', None)
        self.products = {p.id: p for p in catalog.list_products(active=True)}
        for p in self.products.values():
            self.product.addItem(f'{p.code} · {p.name}', p.id)
        self.product.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.product.completer().setFilterMode(Qt.MatchContains)
        self.product.completer().setCaseSensitivity(Qt.CaseInsensitive)
        self.add = QPushButton('+ Agregar')
        self.add.setObjectName('secondaryAction')
        self.add.clicked.connect(self.append_item)
        # El combo editable puede emitir returnPressed dos veces durante una selección.
        self.add_timer = QTimer(self)
        self.add_timer.setSingleShot(True)
        self.add_timer.timeout.connect(self.append_item)
        self.product.lineEdit().returnPressed.connect(lambda: self.add_timer.start(0))
        search.addWidget(self.product, 1)
        search.addWidget(self.add)
        products.addLayout(search)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(['Producto o servicio', 'Cant.', 'Precio · COP', 'Importe · COP', ''])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setMinimumHeight(155)
        for i, width in enumerate((95, 155, 164, 90), 1):
            self.table.setColumnWidth(i, width)
        products.addWidget(self.table, 1)
        content.setStretchFactor(products.parentWidget(), 1)
        self.vat = VatFields(preferences.vat_default('sales'))
        pricing = QHBoxLayout()
        pricing.addWidget(self.vat, 1)
        self.discount = DiscountFields(**discount_inputs(self.quote))
        pricing.addWidget(self.discount)
        products.addLayout(pricing)
        options = card()
        shipping = QHBoxLayout()
        self.shipping = QCheckBox('Incluir envío')
        self.charge, self.cost = amount(), amount()
        shipping.addWidget(self.shipping)
        for label, field in [('Cobro al cliente', self.charge), ('Costo interno', self.cost)]:
            shipping.addWidget(note(label + ' · COP'))
            shipping.addWidget(field)
            field.setEnabled(False)
            self.shipping.toggled.connect(field.setEnabled)
            field.textChanged.connect(self.recalculate)
        shipping.addStretch()
        options.addLayout(shipping)
        texts = QGridLayout()
        self.notes = QPlainTextEdit(self.quote.get('notes', ''))
        self.additional_notes = QPlainTextEdit(self.quote.get('additional_notes', ''))
        for col, (field, label, hint) in enumerate([
                (self.notes, 'Observaciones', 'Condiciones, plazo de entrega…'),
                (self.additional_notes, 'Información adicional', 'Instalación, garantía, otros detalles…')]):
            field.setAccessibleName(label)
            field.setPlaceholderText(hint)
            field.setTabChangesFocus(True)
            field.setFixedHeight(76)
            field.setStyleSheet('background:white; border:1px solid #d7dfe9; border-radius:7px; padding:6px')
            texts.addWidget(note(label, 'fieldHeading'), 0, col)
            texts.addWidget(field, 1, col)
            texts.setColumnStretch(col, 1)
        self.photo = ImageField('foto', self.quote.get('photo'), 1100, compact=True)
        self.auto_photo = not self.photo.data
        self.photo.setToolTip('Se propone la primera foto disponible del catálogo. Puedes cambiarla o quitarla para esta cotización.')
        self.photo.changed.connect(self.manual_photo)
        texts.addWidget(note('Foto del producto', 'fieldHeading'), 0, 2)
        texts.addWidget(self.photo, 1, 2)
        options.addLayout(texts)
        self.error = note('', 'error')
        self.error.hide()
        root.addWidget(self.error)
        self.total = note('', 'cardTitle')
        root.addWidget(self.total)
        footer = QHBoxLayout()
        self.pdf = QCheckBox('Exportar PDF al guardar')
        self.pdf.setChecked(True)
        footer.addWidget(self.pdf)
        footer.addStretch()
        self.preview = QPushButton('Vista previa')
        self.preview.setObjectName('secondaryAction')
        self.preview.clicked.connect(lambda: self.persist(preview=True))
        footer.addWidget(self.preview)
        cancel = QPushButton('Cancelar')
        cancel.clicked.connect(self.reject)
        self.save = QPushButton('Guardar cotización')
        self.save.setObjectName('primary')
        self.save.clicked.connect(self.persist)
        footer.addWidget(cancel)
        footer.addWidget(self.save)
        root.addLayout(footer)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        if quote:
            self.expires.setChecked(bool(quote['valid_until']))
            if quote['valid_until']:
                self.valid_until.setMinimumDate(QDate.fromString(quote['issued_on'], Qt.ISODate))
                self.valid_until.setDate(QDate.fromString(quote['valid_until'], Qt.ISODate))
            self.vat.set_values(bool(quote['vat_enabled']), quote['vat_rate'], bool(quote['vat_included']))
            self.shipping.setChecked(bool(quote['shipping_enabled']))
            for field, key in [(self.charge, 'shipping_charged_cents'), (self.cost, 'shipping_cost_cents')]:
                field.setText(format_cop(quote[key])[2:])
            for line in quote['lines']:
                self.insert_item(line['product_id'], line['quantity'], line['unit_price_cents'],
                                 line['code'] + ' · ' + line['name'])
        self.discount.changed.connect(self.recalculate)
        self.vat.changed.connect(self.recalculate)
        self.shipping.toggled.connect(self.recalculate)
        self.recalculate()
        self.customer.setFocus()

    def append_item(self):
        self.add_timer.stop()
        index = self.product.findText(self.product.currentText())
        product = self.products.get(self.product.itemData(index))
        if not product:
            check(self, [(self.product, 'Selecciona un producto o servicio del catálogo.')], self.error)
            return
        self.error.hide()
        self.insert_item(product.id, 1, product.price_cop_cents, self.product.itemText(index))
        self.update_catalog_photo()
        self.product.setCurrentIndex(0)
        self.product.clearEditText()
        self.product.setFocus()
        self.table.scrollToBottom()
        self.recalculate()

    def insert_item(self, key, quantity, price, label):
        row = self.table.rowCount()
        self.table.insertRow(row)
        item = QTableWidgetItem(label)
        item.setData(Qt.UserRole, key)
        item.setToolTip(label)
        self.table.setItem(row, 0, item)
        qty = NumericSpinBox()
        qty.setRange(1, 999999)
        qty.setValue(quantity)
        cost = amount(price)
        cost.setText(format_cop(price)[2:])
        remove = QPushButton('Quitar')
        remove.setObjectName('quietAction')
        remove.setAutoDefault(False)
        self.table.setCellWidget(row, 1, qty)
        self.table.setCellWidget(row, 2, cost)
        self.table.setCellWidget(row, 4, remove)
        qty.valueChanged.connect(self.recalculate)
        cost.textChanged.connect(self.recalculate)
        remove.clicked.connect(lambda: self.remove_item(item))

    def remove_item(self, item):
        self.table.removeRow(item.row())
        self.update_catalog_photo()
        self.recalculate()

    def manual_photo(self):
        self.auto_photo = False

    def update_catalog_photo(self):
        if not self.auto_photo:
            return
        keys = [self.table.item(i, 0).data(Qt.UserRole) for i in range(self.table.rowCount())]
        try:
            photos = self.catalog.photos(keys)
        except StorageError as error:
            self.error.setText(str(error))
            self.error.show()
            photos = {}
        with QSignalBlocker(self.photo):
            self.photo.set_image(next((photos[key] for key in keys if key in photos), None))

    def line_inputs(self):
        return tuple(SaleLineInput(self.table.item(i, 0).data(Qt.UserRole),
                                    self.table.cellWidget(i, 1).value(),
                                    money(self.table.cellWidget(i, 2).text()))
                      for i in range(self.table.rowCount()))

    def draft(self):
        lines = self.line_inputs()
        shipping = self.shipping.isChecked()
        return QuoteDraft(lines=lines, contact_id=self.picker.selected_id,
                          valid_until=self.valid_until.date().toPython() if self.expires.isChecked() else None,
                          notes=self.notes.toPlainText(), additional_notes=self.additional_notes.toPlainText(),
                          photo=self.photo.data, shipping_enabled=shipping,
                          shipping_charged_cents=money(self.charge.text()) if shipping else 0,
                          shipping_cost_cents=money(self.cost.text()) if shipping else 0,
                          **{'customer_' + k: field.text() for k, field in self.fields.items()},
                          **self.vat.values(), **self.discount.values())

    def recalculate(self):
        if not self.table.rowCount():
            self.total.setText('Agrega productos o servicios para calcular el total.')
            return
        for i in range(self.table.rowCount()):
            try:
                value = format_cop(self.table.cellWidget(i, 1).value() * money(self.table.cellWidget(i, 2).text()))
            except ValidationError:
                value = '—'
            item = QTableWidgetItem(value)
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(i, 3, item)
        try:
            totals = self.draft().totals()
            reduction = f'Descuento − {format_cop(totals.discount_cents)}    ·    ' if totals.discount_cents else ''
            self.total.setText(reduction + f'Base {format_cop(totals.base_cents)}    ·    IVA {format_cop(totals.vat_cents)}'
                               f'    ·    Total cotizado {format_cop(totals.total_cents)}')
        except ValidationError as exc:
            self.total.setText(exc.errors.get('descuento', 'Revisa los importes y el IVA.'))

    def persist(self, *, preview=False):
        issues = [required(self.customer, 'el nombre del cliente')]
        if not self.table.rowCount():
            issues.append((self.product, 'Agrega un producto o servicio.'))
        issues.extend(amount_issue(self.table.cellWidget(i, 2), 'Precio') for i in range(self.table.rowCount()))
        issues.extend(self.vat.issues())
        if self.shipping.isChecked():
            issues.extend([amount_issue(self.charge, 'Cobro al cliente'), amount_issue(self.cost, 'Costo interno')])
        if not any(issues):
            issues.append(self.discount.issue(self.line_inputs(), money(self.charge.text()) if self.shipping.isChecked() else 0))
        if not check(self, issues, self.error, clear_message_on_edit=True):
            return
        try:
            prepare = self.quotes.preview if preview else self.quotes.save
            result = prepare(self.draft(), key=self.quote.get('id'), revision=self.quote.get('revision'))
        except (StorageError, ValidationError) as exc:
            self.error.setText(error_text(exc))
            self.error.show()
            return
        if preview:
            preview_quote(self, self.quotes, self.preferences, result)
            return
        self.saved_id = result['id']
        self.save.setEnabled(False)
        if self.pdf.isChecked():
            export_quote(self, self.quotes, self.preferences, self.saved_id)
        self.accept()
