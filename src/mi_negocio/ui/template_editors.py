"""Editar datos reutilizables sin pasar por el registro de una venta o gasto."""
from dataclasses import asdict

from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout,
                               QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from ..sales import SaleLineInput, money
from ..storage import StorageError
from .document_design import ImageField
from .form_validation import amount_issue, check, choice, required
from .sale_lines_dialog import SaleLinesDialog
from .sales_widgets import amount, cents_text, note
from .style import STYLE
from .vat_fields import VatFields


def select(combo, key):
    combo.setCurrentIndex(max(0, combo.findData(key)))


class TemplateFields:
    def setup(self, owner, row, data, footer):
        self.store = owner.store
        self.previous = row if row.get('id') else None
        self.setWindowTitle(('Editar' if self.previous else 'Crear') + ' plantilla de ' +
                            ('venta' if self.store.kind == 'sale' else 'gasto'))
        top = QHBoxLayout()
        title = QVBoxLayout()
        title.addWidget(note('Nombre de la plantilla *', 'fieldHeading'))
        self.name = QLineEdit(row.get('name', '')[:80])
        self.name.setMaxLength(80)
        self.name.setPlaceholderText('Ej. Máquina con accesorios' if self.store.kind == 'sale' else 'Ej. Internet')
        title.addWidget(self.name)
        top.addLayout(title, 1)
        self.photo = ImageField('foto', row.get('photo'), 320)
        self.photo.setToolTip('Foto opcional de la plantilla · PNG, JPG o WebP')
        top.addWidget(self.photo)
        self.layout().insertLayout(0, top)
        self.account = QComboBox()
        self.accounts = owner.page.settings.list_accounts(include_cards=self.store.kind == 'expense')
        self.fill_accounts(data.get('account_id'))
        if self.previous:
            delete = QPushButton('Eliminar plantilla')
            delete.setObjectName('cancelOperation')
            delete.clicked.connect(self.delete_template)
            footer.insertWidget(0, delete)
        self.apply_button.setText('Guardar plantilla')
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.name.setFocus()
        self.name.selectAll()

    def fill_accounts(self, selected, policy=None):
        self.account.clear()
        self.account.addItem('Elegir al registrar', None)
        for account in self.accounts:
            if policy != 'bank' or account.kind == 'bank':
                self.account.addItem(account.name, account.id)
        select(self.account, selected)

    def delete_template(self):
        if QMessageBox.question(self, 'Eliminar plantilla', '¿Eliminar solo esta plantilla? '
                                'Las operaciones registradas se conservarán.',
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.store.delete(self.previous)
            self.accept()
        except StorageError as exc:
            self.error.setText(str(exc))
            self.error.show()

    def save_template(self, data):
        try:
            self.store.save(self.name.text(), data, previous=self.previous, photo=self.photo.data)
            self.accept()
        except StorageError as exc:
            check(self, [(self.name, str(exc))], self.error)


class SaleTemplateEditor(SaleLinesDialog, TemplateFields):
    def __init__(self, owner, row):
        data = row.get('payload', {})
        lines = [SaleLineInput(**line) for line in data.get('lines', [])]
        discount = {k: data.get(k, 0) for k in ('discount_bps', 'discount_fixed_cents')}
        super().__init__(owner.store.connection, lines, owner.page.window(), discount=discount)
        self.resize(min(920, self.screen().availableGeometry().width()-32),
                    min(660, self.screen().availableGeometry().height()-54))
        root = self.layout()
        self.setup(owner, row, data, self.footer)
        self.repository = owner.page.catalog
        self.photo.setToolTip('Se usa la primera foto disponible del catálogo, en el orden de la tabla. Puedes elegir otra para esta plantilla.')
        self.photo.remove.setText('Quitar foto propia')
        self.photo.changed.connect(self.describe_photo)
        self.catalog_prices = QCheckBox('Usar los precios vigentes del catálogo al abrir la venta')
        self.catalog_prices.setChecked(data.get('catalog_prices', True))
        self.catalog_prices.toggled.connect(self.update_prices)
        root.insertWidget(root.indexOf(self.table), self.catalog_prices)
        if not lines:
            self.add_line()
        else:
            self.update_photo()
        self.update_prices()
        self.vat = VatFields(owner.page.preferences.vat_default('sales'))
        if 'vat_enabled' in data:
            self.vat.set_values(data['vat_enabled'], data['vat_rate'], data['vat_included'])
        root.insertWidget(root.indexOf(self.error), self.vat)
        self.shipping = QCheckBox('Incluir envío')
        self.charged = amount(data.get('shipping_charged_cents', 0))
        self.cost = amount(data.get('shipping_cost_cents', 0))
        shipping = QHBoxLayout()
        shipping.addWidget(self.shipping)
        for label, field in [('Cobro al cliente · COP', self.charged), ('Costo · COP', self.cost)]:
            shipping.addWidget(note(label))
            shipping.addWidget(field)
            self.shipping.toggled.connect(field.setEnabled)
            field.setEnabled(False)
        self.shipping.setChecked(data.get('shipping_enabled', False))
        root.insertLayout(root.indexOf(self.error), shipping)
        payment = QHBoxLayout()
        self.method = QComboBox()
        self.method.addItem('Elegir al registrar', None)
        self.policies = {}
        for method in owner.page.settings.list_methods():
            self.method.addItem(method.name, method.id)
            self.policies[method.id] = method.account_kind
        self.method.currentIndexChanged.connect(
            lambda: self.fill_accounts(self.account.currentData(), self.policies.get(self.method.currentData())))
        select(self.method, data.get('method_id'))
        for label, field in [('Forma de pago', self.method), ('Cuenta de destino', self.account)]:
            payment.addWidget(note(label))
            payment.addWidget(field, 1)
        root.insertLayout(root.indexOf(self.error), payment)

    def add_line(self, line=None):
        super().add_line(line)
        product, qty, price, _ = self.rows[-1]
        qty.setMaximum(999999)
        if line and not any(p['id'] == line.product_id and p['active'] for p in self.catalog):
            if product.currentIndex() > 0:
                product.removeItem(product.currentIndex())
            product.setCurrentIndex(0)
        product.currentIndexChanged.connect(lambda: price.setProperty('fixedPrice', None))
        product.currentIndexChanged.connect(self.update_photo)
        if hasattr(self, 'catalog_prices'):
            price.setEnabled(not self.catalog_prices.isChecked())
            self.update_photo()

    def remove_line(self, controls):
        super().remove_line(controls)
        self.update_photo()

    def update_photo(self):
        keys = dict.fromkeys(product.currentData() for product, *_ in self.rows if product.currentData())
        self.product_count = len(keys)
        self.photo.fallback = None
        if keys:
            try:
                photos = self.repository.photos(keys)
                data = next((photos[key] for key in keys if key in photos), None)
                if data:
                    self.photo.fallback = QImage.fromData(data)
            except StorageError as exc:
                self.error.setText(str(exc))
                self.error.show()
        self.photo.set_image(self.photo.data)

    def describe_photo(self, custom):
        parts = []
        if self.product_count > 1:
            parts.append(f'Kit +{self.product_count - 1} · {self.product_count} productos distintos')
        if custom:
            parts.append('Foto propia de la plantilla')
        elif self.photo.fallback is not None:
            parts.append('Foto del catálogo')
        parts.append('El cliente y el cobro se completan en cada venta.')
        self.instructions.setText(' · '.join(parts))

    def update_prices(self):
        current = self.catalog_prices.isChecked()
        prices = {p['id']: p['price_cop_cents'] for p in self.catalog}
        for product, _, price, _ in self.rows:
            price.setEnabled(not current)
            if current:
                price.setProperty('fixedPrice', price.text())
                price.setText(cents_text(prices.get(product.currentData(), 0)))
            elif price.property('fixedPrice') is not None:
                price.setText(price.property('fixedPrice'))

    def apply(self):
        issues = [required(self.name, 'el nombre de la plantilla'), *self.vat.issues()]
        if self.shipping.isChecked():
            issues += [amount_issue(self.charged, 'Cobro del envío'), amount_issue(self.cost, 'Costo del envío')]
        if check(self, issues, self.error):
            self.shipping_charged = money(self.charged.text()) if self.shipping.isChecked() else 0
            super().apply()

    def save_correction(self, lines, discount):
        self.save_template(dict(lines=[asdict(line) for line in lines],
                                catalog_prices=self.catalog_prices.isChecked(),
                                method_id=self.method.currentData(), account_id=self.account.currentData(),
                                shipping_enabled=self.shipping.isChecked(),
                                shipping_charged_cents=self.shipping_charged,
                                shipping_cost_cents=money(self.cost.text()) if self.shipping.isChecked() else 0,
                                vat_enabled=self.vat.enabled.isChecked(), vat_rate=str(self.vat.values()['vat_rate']),
                                vat_included=self.vat.included.isChecked(), **discount))


class ExpenseTemplateEditor(QDialog, TemplateFields):
    def __init__(self, owner, row):
        super().__init__(owner.page.window())
        self.setStyleSheet(STYLE)
        self.resize(660, 400)
        data = row.get('payload', {})
        root = QVBoxLayout(self)
        form = QFormLayout()
        root.addLayout(form)
        self.concept = QLineEdit(data.get('concept',''))
        self.category = QComboBox()
        self.category.addItem('Selecciona una categoría', None)
        for cat in owner.page.repository.categories():
            self.category.addItem(cat['name'], cat['id'])
        select(self.category, data.get('category_id'))
        self.amount = amount(data.get('amount_cents', 0))
        self.paid = QCheckBox('Proponer como pagado')
        self.paid.setChecked(data.get('paid', True))
        self.error = note('', 'error')
        root.addWidget(self.error)
        footer = QHBoxLayout()
        cancel = QPushButton('Cancelar')
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        self.apply_button = QPushButton()
        self.apply_button.setObjectName('primary')
        self.apply_button.clicked.connect(self.apply)
        footer.addWidget(self.apply_button)
        root.addLayout(footer)
        self.setup(owner, row, data, footer)
        form.addRow('Concepto *', self.concept)
        form.addRow('Categoría *', self.category)
        form.addRow('Valor · COP', self.amount)
        form.addRow('', note('Deja el valor en cero si cambia en cada gasto.'))
        form.addRow('', self.paid)
        form.addRow('Cuenta de pago', self.account)
        self.paid.toggled.connect(self.account.setEnabled)
        self.account.setEnabled(self.paid.isChecked())

    def apply(self):
        issues = [required(self.name, 'el nombre de la plantilla'), required(self.concept, 'el concepto'),
                  choice(self.category, 'una categoría'), amount_issue(self.amount, 'Valor del gasto')]
        if check(self, issues, self.error):
            self.save_template(dict(concept=self.concept.text().strip(), category_id=self.category.currentData(),
                                    amount_cents=money(self.amount.text()), paid=self.paid.isChecked(),
                                    account_id=self.account.currentData() if self.paid.isChecked() else None))
