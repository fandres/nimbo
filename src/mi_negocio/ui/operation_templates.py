"""Accesos a las operaciones frecuentes, sin alterar el espacio de las tablas."""
from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from ..operation_templates import Templates, expense_values, sale_values
from ..storage import StorageError
from .icons import icon
from .numeric_spinbox import NumericSpinBox
from .product_dialog import product_form
from .sales_widgets import note
from .style import STYLE, format_cop
from .template_editors import ExpenseTemplateEditor, SaleTemplateEditor


class TemplateButton(QPushButton):
    product_created = Signal()

    def __init__(self, page, kind):
        super().__init__('Plantillas ▾', page)
        self.page = page
        self.store = Templates(page.settings.connection, kind)
        self.setIcon(icon('catalog'))
        self.setObjectName('secondaryAction')
        self.setToolTip('Usa una sugerencia o crea una plantilla con foto.')
        self.clicked.connect(self.show_panel)

    def show_panel(self):
        try:
            saved = self.store.list()
            products = []
            if self.store.kind == 'sale' and not saved:
                products = self.page.catalog.list_products(active=True)
                if not products:
                    self.product_dialog = product_form(self.page.window(), self.page.catalog, self.start_template)
                    self.product_dialog.setWindowTitle('Agrega un producto para crear tu primera plantilla')
                    self.product_dialog.active.setEnabled(False)
                    self.product_dialog.save_button.setText('Guardar y crear plantilla')
                    self.product_dialog.accepted.connect(self.product_created)
                    self.product_dialog.open()
                    return
            self.panel = TemplatePanel(self, saved, products)
            self.panel.show()
            if products:
                self.panel.first_product.setFocus()
        except StorageError as error:
            QMessageBox.warning(self, 'Plantillas', str(error))

    def start_template(self, product):
        line = dict(product_id=product.id, quantity=1, unit_price_cents=product.price_cop_cents)
        self.edit(dict(name=product.name, payload=dict(lines=[line])))

    def from_sale(self, sale):
        self.edit(dict(name=sale['lines'][0]['name'], payload=sale_values(sale)))

    def from_expense(self, key):
        try:
            expense = self.page.repository.get(key)
            self.edit(dict(name=expense['concept'], payload=expense_values(expense)))
        except StorageError as error:
            QMessageBox.warning(self, 'Plantillas', str(error))

    def edit(self, row):
        try:
            editor = SaleTemplateEditor if self.store.kind == 'sale' else ExpenseTemplateEditor
            self.editor = editor(self, row)
            self.editor.setAttribute(Qt.WA_DeleteOnClose)
            self.editor.open()
        except StorageError as error:
            QMessageBox.warning(self, 'Plantillas', str(error))

    def use(self, row):
        if self.store.kind == 'sale':
            self.page.open_new_sale(template=row['payload'])
        else:
            self.page._open_dialog(template=row['payload'])


def photo_key(data):
    if 'concept' in data:
        return data['category_id'], data['concept'].casefold()
    if len(data['lines']) == 1:
        return data['lines'][0]['product_id']


class ShortcutLabel(QLabel):
    def __init__(self, text, role):
        super().__init__()
        self.full_text = text
        self.setTextFormat(Qt.PlainText)
        self.setObjectName(role)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(self.full_text, Qt.ElideRight, self.width()))


class TemplatePanel(QFrame):
    def __init__(self, owner, saved, products):
        super().__init__(owner, Qt.Popup)
        self.owner = owner
        self.store = owner.store
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setObjectName('templatePanel')
        self.setStyleSheet(STYLE + '''
            QFrame#templatePanel { background: white; border: 1px solid #a4baf7; border-left: 4px solid #315bea; }
            QPushButton#shortcut { background: #f2f6ff; border-color: #cfdbfa; padding: 6px; text-align:left; }
            QPushButton#shortcut:hover, QPushButton#shortcut:focus { background:#e6eeff; border: 1px solid #315bea; }
            QPushButton#shortcut QLabel { background: transparent; }
            QPushButton#shortcut QLabel#kitBadge { background: #dce6ff; color: #2146b6;
                border-radius: 7px; padding: 2px 8px; font-size: 11px; font-weight: 700; }
        ''')
        self.sales = self.store.kind == 'sale'
        self.saved = saved
        self.products = products
        self.photos = {photo_key(row['payload']): row['photo'] for row in self.saved if row['photo']}
        self.methods = {m.id:m.name for m in owner.page.settings.list_methods()} if self.sales else {}
        screen = owner.screen().availableGeometry().adjusted(8, 8, -8, -8)
        self.panel_width = min(880, screen.width(), max(600, owner.page.width()-48))
        root = QVBoxLayout(self)
        root.setContentsMargins(15, 12, 15, 12)
        header = QHBoxLayout()
        header.addWidget(note('Más vendidos' if self.sales else 'Gastos frecuentes', 'cardTitle'))
        header.addWidget(note('Últimos 90 días'), 1)
        header.addWidget(note('Mostrar'))
        self.count = NumericSpinBox()
        self.count.setRange(0, 999)
        self.count.setAccessibleName('Cantidad de sugerencias automáticas')
        self.count.setValue(self.store.limit())
        self.count.setKeyboardTracking(False)
        self.count.setMinimumWidth(82)
        self.count.setToolTip('Pon 0 para mostrar solo tus plantillas.')
        self.count.valueChanged.connect(self.change_limit)
        header.addWidget(self.count)
        header.addWidget(note('sugerencias'))
        close = QPushButton('×')
        close.setObjectName('quietAction')
        close.setFixedSize(30, 30)
        close.setStyleSheet('QPushButton#quietAction {font-size:18px;}')
        close.setAccessibleName('Cerrar plantillas')
        close.clicked.connect(self.close)
        header.addWidget(close)
        root.addLayout(header)
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet('QScrollArea, QWidget#choices {background: white;}')
        root.addWidget(self.scroll)
        self.populate()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def change_limit(self, count):
        try:
            self.store.set_limit(count)
            self.populate()
        except StorageError as error:
            self.close()
            QMessageBox.warning(self.owner, 'Plantillas', str(error))

    def populate(self):
        suggestions = self.store.suggestions()
        self.product_photos = {}
        if self.sales:
            keys = {line['product_id'] for row in self.saved + suggestions for line in row['payload']['lines']}
            self.product_photos = self.owner.page.catalog.photos(keys)
        content = QWidget()
        content.setObjectName('choices')
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 4, 4, 4)
        self.suggestion_buttons = self.cards(body, suggestions, automatic=True)
        if not suggestions and self.count.value():
            body.addWidget(note('Cuando haya movimientos recientes aparecerán aquí tus sugerencias.'))
        header = QHBoxLayout()
        if self.products:
            body.addWidget(note('Crea tu primera plantilla', 'cardTitle'))
            self.first_product = QComboBox()
            self.first_product.setAccessibleName('Producto o servicio para la primera plantilla')
            self.first_product.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            self.first_product.addItem('Elige un producto o servicio del catálogo')
            for product in self.products:
                self.first_product.addItem(f'{product.code} · {product.name}', product)
            self.first_product.activated.connect(self.pick_product)
            header.addWidget(self.first_product, 1)
        else:
            header.addWidget(note('Mis plantillas', 'cardTitle'), 1)
        self.create = QPushButton('+ Crear plantilla')
        self.create.setObjectName('secondaryAction')
        self.create.clicked.connect(lambda: self.choose({}, True))
        header.addWidget(self.create)
        body.addLayout(header)
        self.saved_buttons = self.cards(body, self.saved, automatic=False)
        if self.products:
            body.addWidget(note('Al elegir un producto podrás añadir más, ajustar cantidades y cambiar la foto.'))
        elif not self.saved:
            body.addWidget(note('Crea una plantilla con foto o guarda una operación desde el menú de clic derecho.'))
        body.addStretch()
        self.scroll.setWidget(content)
        owner = self.owner
        screen = owner.screen().availableGeometry().adjusted(8, 8, -8, -8)
        anchor = owner.mapToGlobal(QPoint(owner.width(), owner.height()+5))
        height = min(content.sizeHint().height()+88, max(280, screen.bottom()-anchor.y()), screen.height())
        self.resize(self.panel_width, height)
        self.move(max(screen.left(), min(anchor.x(), screen.right())-self.width()),
                  max(screen.top(), min(anchor.y(), screen.bottom()-self.height())))

    def pick_product(self, index):
        if index > 0:
            product = self.first_product.itemData(index)
            self.close()
            self.owner.start_template(product)

    def choose(self, row, edit=False):
        self.close()
        if edit:
            self.owner.edit(row)
        else:
            self.owner.use(row)

    def cards(self, body, rows, *, automatic):
        buttons = []
        if not rows:
            return buttons
        grid = QGridLayout()
        columns = min(3, max(1, (self.panel_width-50)//236))
        for col in range(columns):
            grid.setColumnStretch(col, 1)
        body.addLayout(grid)
        for i, row in enumerate(rows):
            data = row['payload']
            name = row['name']
            pair = QHBoxLayout()
            pair.setSpacing(2)
            button = QPushButton()
            button.setObjectName('shortcut')
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedHeight(84)
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            keys = dict.fromkeys(line['product_id'] for line in data.get('lines', []))
            photo = None if automatic else row['photo']
            if not photo:
                photo = next((self.product_photos[k] for k in keys if k in self.product_photos), None)
            if automatic and not photo:
                photo = self.photos.get(photo_key(data))
            image = QPixmap()
            if photo:
                image.loadFromData(photo)
            if image.isNull():
                button.setIcon(icon('purchases' if self.sales else 'expense', size=30))
                button.setIconSize(QSize(34, 34))
            else:
                button.setIcon(QIcon(image))
                button.setIconSize(QSize(62, 62))
            labels = QVBoxLayout(button)
            labels.setContentsMargins(button.iconSize().width()+16, 6, 5, 6)
            labels.setSpacing(0)
            lines = [(name, 'fieldHeading')]
            if automatic:
                value = data['lines'][0]['unit_price_cents'] if self.sales else data['amount_cents']
                detail = self.methods.get(data['method_id'], 'Elegir pago') if self.sales else row['detail']
                lines += [(format_cop(value), 'fieldHeading'), (detail, 'muted')]
            elif self.sales:
                quantity = sum(line['quantity'] for line in data['lines'])
                lines.append((f'{quantity} ud. · ' + ('Catálogo' if data['catalog_prices'] else 'Precio fijo'), 'muted'))
            else:
                lines.append((format_cop(data['amount_cents']) if data['amount_cents'] else 'Valor variable', 'muted'))
            info = ' · '.join(text for text, _ in lines)
            if len(keys) > 1:
                badge = QLabel(f'Kit +{len(keys) - 1}')
                badge.setObjectName('kitBadge')
                badge.setAttribute(Qt.WA_TransparentForMouseEvents)
                labels.addWidget(badge, 0, Qt.AlignLeft)
                info = f'Kit de {len(keys)} productos distintos · {info}'
            button.setToolTip(info)
            button.setAccessibleName(info)
            for n, (text, role) in enumerate(lines):
                label = ShortcutLabel(text, role)
                if n == 1 and automatic:
                    label.setStyleSheet('color:#315bea;')
                labels.addWidget(label)
            button.clicked.connect(lambda checked=False, r=row: self.choose(r))
            pair.addWidget(button, 1)
            buttons.append(button)
            edit = QPushButton()
            edit.setIcon(icon('plus' if automatic else 'edit'))
            edit.setFixedWidth(31)
            edit.setStyleSheet('padding: 7px 3px;')
            tip = ('Guardar como plantilla y agregar foto' if automatic else 'Editar plantilla y foto')
            edit.setToolTip(tip)
            edit.setAccessibleName(tip + ' · ' + name)
            edit.clicked.connect(lambda checked=False, r=row: self.choose(r, True))
            pair.addWidget(edit)
            grid.addLayout(pair, i//columns, i%columns)
        return buttons
