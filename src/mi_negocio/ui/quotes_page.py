"""Cotizaciones independientes de los filtros y totales de ventas."""
from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (QWidget, QGridLayout, QHBoxLayout, QVBoxLayout, QComboBox, QPushButton,
                               QTableWidget, QTableWidgetItem, QHeaderView, QLineEdit, QFrame, QMenu)

from ..quotes import QuotesRepository, conversion_payment, quote_status
from ..sales import money
from ..catalog import ValidationError
from ..storage import StorageError
from .customer_receipt import export_quote
from .form_validation import clear_field, mark_field
from .quote_design import edit_design
from .quote_dialog import QuoteDialog
from .sales_widgets import AmountEdit, note, error_text
from .selection import selected_row
from .style import ROW_MENU_STYLE, format_cop


class QuotesPage(QWidget):
    converted = Signal(int)
    open_sale = Signal(int)

    def __init__(self, catalog, settings, preferences):
        super().__init__()
        self.catalog, self.settings, self.preferences = catalog, settings, preferences
        self.repo = QuotesRepository(catalog.connection)
        self.rows = []
        self.accounts = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(12)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText('Buscar por cliente, documento o número de cotización')
        self.search.setClearButtonEnabled(True)
        self.state = QComboBox()
        self.state.addItems(['Todos los estados', 'Vigente', 'Vencida', 'Convertida'])
        self.new = QPushButton('+ Nueva cotización')
        self.new.setObjectName('primary')
        bar.addWidget(self.search, 1)
        bar.addWidget(self.state)
        self.design = QPushButton('Personalizar PDF')
        self.design.clicked.connect(lambda: edit_design(self, self.repo, self.preferences))
        bar.addWidget(self.design)
        bar.addWidget(self.new)
        layout.addLayout(bar)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ['N.º', 'Emisión', 'Cliente', 'Acciones', 'Válida hasta', 'Total · COP', 'Estado'])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(52)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        layout.addWidget(self.table, 1)
        self.empty = note('Todavía no hay cotizaciones. Pulsa + Nueva cotización para preparar una propuesta.')
        layout.addWidget(self.empty)
        self.summary = note('')
        layout.addWidget(self.summary)
        self.panel = QFrame()
        self.panel.setObjectName('saleSection')
        panel = QVBoxLayout(self.panel)
        panel.addWidget(note('La venta y cualquier cobro inicial se registran con fecha de hoy. '
                             'Si controlas inventario, se descuentan las unidades.'))
        fields = QGridLayout()
        fields.setVerticalSpacing(4)
        self.payment_mode = QComboBox()
        self.payment_mode.addItem('Pendiente de cobro', 'pending')
        self.payment_mode.addItem('Abono', 'partial')
        self.payment_mode.addItem('Pago completo', 'full')
        self.initial_payment = AmountEdit()
        self.initial_payment.setPlaceholderText('0,00')
        self.payment_label = note('Abono · COP', 'fieldHeading')
        self.initial_payment.setAccessibleName(self.payment_label.text())
        fields.addWidget(self.payment_label, 0, 1)
        fields.addWidget(self.initial_payment, 1, 1)
        self.method = QComboBox()
        self.account = QComboBox()
        for col, label, field in [(0, 'Cobro inicial', self.payment_mode),
                                  (2, 'Forma de pago', self.method), (3, 'Cuenta de destino', self.account)]:
            field.setAccessibleName(label)
            if field is not self.payment_mode:
                field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                field.setMinimumContentsLength(9)
            fields.addWidget(note(label, 'fieldHeading'), 0, col)
            fields.addWidget(field, 1, col)
            fields.setColumnStretch(col, 1)
        self.convert = QPushButton('Convertir en venta')
        self.convert.setObjectName('primary')
        fields.addWidget(self.convert, 1, 4)
        panel.addLayout(fields)
        layout.addWidget(self.panel)
        self.error = note('', 'error')
        self.error.hide()
        layout.addWidget(self.error)
        self.search.textChanged.connect(self.refresh)
        self.state.currentIndexChanged.connect(self.refresh)
        self.table.itemSelectionChanged.connect(self.reset_payment)
        self.table.cellDoubleClicked.connect(self.open_selected)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.show_quote_menu)
        self.menu_shortcut = QShortcut(QKeySequence('Shift+F10'), self.table)
        self.menu_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.menu_shortcut.activated.connect(self.show_quote_menu)
        self.new.clicked.connect(lambda: self.open_editor())
        self.payment_mode.currentIndexChanged.connect(self.change_payment_mode)
        self.initial_payment.textChanged.connect(self.update_actions)
        self.method.currentIndexChanged.connect(self.filter_accounts)
        self.account.currentIndexChanged.connect(self.update_actions)
        self.convert.clicked.connect(self.convert_selected)
        self.update_actions()

    def showEvent(self, event):
        super().showEvent(event)
        self.reload()

    def reload(self):
        try:
            self.accounts = self.settings.list_accounts()
            methods = self.settings.list_methods()
            previous = self.method.currentData()
            self.method.blockSignals(True)
            self.method.clear()
            for method in methods:
                self.method.addItem(method.name, method)
                if previous and method.id == previous.id:
                    self.method.setCurrentIndex(self.method.count()-1)
            self.method.blockSignals(False)
            self.filter_accounts()
            self.refresh()
        except StorageError as exc:
            self.error.setText(str(exc))
            self.error.show()

    def filter_accounts(self):
        method = self.method.currentData()
        kind = method.account_kind if method else 'any'
        accounts = [a for a in self.accounts if kind != 'bank' or a.kind == 'bank']
        default = next((a for a in accounts if a.is_default and a.kind == kind), None)
        if not default:
            default = next((a for a in accounts if a.kind == kind), None)
        self.account.clear()
        for account in accounts:
            self.account.addItem(account.name, account.id)
        if default:
            self.account.setCurrentIndex(self.account.findData(default.id))
        self.update_actions()

    def selected(self):
        index = selected_row(self.table)
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def refresh(self, *_args, select=None):
        self.error.hide()
        self.table.clearSelection()
        self.rows = []
        self.table.setRowCount(0)
        try:
            quotes = self.repo.list_quotes()
        except StorageError as exc:
            self.error.setText(str(exc))
            self.error.show()
            self.update_actions()
            return
        query = self.search.text().casefold().strip().lstrip('#')
        for q in quotes:
            state = quote_status(q)
            if self.state.currentIndex() and self.state.currentText() != state:
                continue
            if query not in f"{q['id']:06d} {q['customer_name']} {q['customer_identification']}".casefold():
                continue
            i = len(self.rows)
            self.rows.append(q)
            self.table.insertRow(i)
            expiry = date.fromisoformat(q['valid_until']).strftime('%d/%m/%Y') if q['valid_until'] else 'Sin límite'
            cells = [f"{q['id']:06d}", date.fromisoformat(q['issued_on']).strftime('%d/%m/%Y'),
                     q['customer_name'], '', expiry, format_cop(q['total_cents']), state]
            for col, value in enumerate(cells):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if col == 5:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if col == 6:
                    item.setForeground(QColor({'Vigente':'#2445b8', 'Vencida':'#b62738', 'Convertida':'#137844'}[state]))
                self.table.setItem(i, col, item)
            actions = self.row_actions(i, q)
            self.table.setCellWidget(i, 3, actions)
            if i == 0:
                # Qt descuenta el relleno de la celda al colocar los botones.
                self.table.setColumnWidth(3, actions.sizeHint().width() + 24)
            if q['id'] == select:
                self.table.selectRow(i)
        self.empty.setVisible(not self.rows)
        self.empty.setText('No hay cotizaciones con estos filtros.' if quotes else
                           'Pulsa + Nueva cotización para preparar tu primera propuesta.')
        self.update_actions()

    def row_actions(self, row, quote):
        cell = QWidget(self.table)
        layout = QHBoxLayout(cell)
        layout.setContentsMargins(6, 0, 6, 0)
        layout.setSpacing(6)
        action = QPushButton('Ver venta' if quote['sale_id'] else 'Editar')
        action.setEnabled(not quote['sale_id'] or bool(quote['linked_sale']))
        if not action.isEnabled():
            action.setToolTip('La venta vinculada fue eliminada.')
        pdf = QPushButton('Exportar PDF')
        pdf.setToolTip('Revisar la cotización y guardar el PDF.')
        for button in (action, pdf):
            button.setAccessibleName(f"{button.text()} · Cotización {quote['id']:06d}")
            button.setStyleSheet('font-size: 12px; padding: 7px 10px;')
            button.setCursor(Qt.PointingHandCursor)
            layout.addWidget(button)
        cell.ensurePolished()
        action.setMinimumWidth(action.fontMetrics().horizontalAdvance('Ver venta') + 26)

        def run(callback):
            self.table.selectRow(row)
            callback()

        action.clicked.connect(lambda: run(self.open_selected))
        pdf.clicked.connect(lambda: run(self.export))
        return cell

    def build_quote_menu(self, row):
        if not 0 <= row < len(self.rows):
            return None
        self.table.selectRow(row)
        quote = self.rows[row]
        menu = QMenu(self)
        menu.setStyleSheet(ROW_MENU_STYLE)

        def action(label, callback, enabled=True):
            item = menu.addAction(label)
            item.setEnabled(enabled)
            item.triggered.connect(lambda: self.selected() is quote and callback())

        action('Editar', self.open_selected, quote['sale_id'] is None)
        action('Exportar PDF', self.export)
        menu.addSeparator()
        action('Convertir en venta', self.convert_selected, self.convert.isEnabled())
        action('Ver venta', self.open_selected, bool(quote['linked_sale']))
        return menu

    def show_quote_menu(self, pos=None):
        row = selected_row(self.table) if pos is None else self.table.rowAt(pos.y())
        menu = self.build_quote_menu(row)
        if menu is None:
            return
        if pos is None:
            pos = self.table.visualItemRect(self.table.item(row, 0)).center()
        menu.exec(self.table.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def reset_payment(self):
        self.error.hide()
        self.payment_mode.setCurrentIndex(0)
        self.initial_payment.clear()
        self.update_actions()

    def change_payment_mode(self):
        self.error.hide()
        self.update_actions()
        if self.payment_mode.currentData() == 'partial':
            self.initial_payment.setFocus()
            self.initial_payment.selectAll()

    def payment_amount(self):
        if self.payment_mode.currentData() == 'partial' and self.initial_payment.text().strip():
            return money(self.initial_payment.text())
        return None

    def update_actions(self):
        q = self.selected()
        linked = bool(q and q['sale_id'])
        current = bool(q and quote_status(q) == 'Vigente')
        needs_document = current and self.preferences.require_sale_identification() and not q['customer_identification']
        self.panel.setVisible(not linked)
        self.payment_mode.setEnabled(current)
        partial = self.payment_mode.currentData() == 'partial'
        self.payment_label.setVisible(partial)
        self.initial_payment.setVisible(partial)
        self.method.setEnabled(current)
        self.account.setEnabled(current)
        ready = bool(current and not needs_document and self.method.currentData() and self.account.currentData())
        clear_field(self.initial_payment)
        if linked:
            status = ' eliminada' if not q['linked_sale'] else ' anulada' if q['sale_cancelled'] else ''
            text = f"Cotización #{q['id']} convertida en venta #{q['sale_id']}{status}."
        elif q and not current:
            text = 'Cotización vencida. Edita la vigencia para convertirla.'
        elif needs_document:
            text = 'Pulsa Editar y agrega la cédula o NIT que requiere la venta.'
        elif current and not ready:
            text = 'Configura una forma de pago y una cuenta compatibles.'
        elif current:
            total = q['total_cents']
            text = f"{q['customer_name']}  ·  Total {format_cop(total)}"
            try:
                paid = conversion_payment(total, self.payment_mode.currentData(), self.payment_amount())
                text += f"  ·  Saldo por cobrar {format_cop(total - paid)}"
            except (ValidationError, StorageError) as exc:
                ready = False
                message = error_text(exc)
                text += f"  ·  {message}"
                if partial and self.initial_payment.text():
                    mark_field(self.initial_payment, message)
        else:
            text = 'Selecciona una cotización vigente para convertirla en venta.'
        self.summary.setText(text)
        self.convert.setEnabled(ready)

    def open_selected(self, *_):
        q = self.selected()
        if q and q['sale_id']:
            if q['linked_sale']:
                self.open_sale.emit(q['sale_id'])
        elif q:
            self.open_editor(q['id'])

    def open_editor(self, key=None):
        try:
            quote = self.repo.get(key) if key is not None else None
            dialog = QuoteDialog(self.catalog, self.repo, self.preferences, self, quote)
            if dialog.exec():
                self.search.clear()
                self.state.setCurrentIndex(0)
                self.refresh(select=dialog.saved_id)
            dialog.deleteLater()
        except StorageError as exc:
            self.error.setText(str(exc))
            self.error.show()

    def export(self):
        q = self.selected()
        if q:
            export_quote(self, self.repo, self.preferences, q['id'])

    def convert_selected(self):
        q = self.selected()
        if not q or not self.convert.isEnabled():
            return
        from ..custom_fields import CustomFields
        from .custom_fields import ValuesDialog
        fields = [f for f in CustomFields(self.repo.connection, 'sales').list() if f.on_form]
        custom = {}
        if fields:
            dialog = ValuesDialog(self, fields)
            if not dialog.exec():
                return
            custom = dialog.values
        self.convert.setEnabled(False)
        try:
            sale = self.repo.convert(q['id'], q['revision'], self.method.currentData(),
                                     self.account.currentData(),
                                     payment_mode=self.payment_mode.currentData(),
                                     initial_payment_cents=self.payment_amount(),
                                     custom_values=custom,
                                     require_identification=self.preferences.require_sale_identification())
        except (StorageError, ValidationError) as exc:
            mode = self.payment_mode.currentIndex()
            amount = self.initial_payment.text()
            self.refresh(select=q['id'])
            # Solo volver a proponer el cobro si la cotización sigue intacta.
            if self.selected() == q and quote_status(q) == 'Vigente':
                self.initial_payment.setText(amount)
                self.payment_mode.setCurrentIndex(mode)
            self.error.setText(error_text(exc))
            self.error.show()
            return
        self.search.clear()
        self.state.setCurrentIndex(0)
        self.refresh(select=q['id'])
        self.converted.emit(sale['id'])
