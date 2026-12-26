"""Sugerencias locales para las filas nuevas de Ventas registradas."""
from collections import Counter, defaultdict
from html import escape

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemDelegate, QComboBox, QCompleter, QLineEdit

from ..contacts import ContactsRepository
from ..operation_templates import majority
from .amount_format import grouped
from .quick_entry_dialog import OptionsDelegate
from .sales_widgets import cents_text


def payment_history(sales, lines):
    """Una observación por producto y venta, aunque haya varias líneas o abonos."""
    history = defaultdict(list)
    for sale in sales:  # Más recientes primero.
        if sale['cancelled_at']:
            continue
        payments = {(p['method_id'] or sale['method_id'], p['account_id']) for p in sale['payments']}
        if not payments:
            payments.add((sale['method_id'], sale['destination_account_id']))
        methods = {method for method, _ in payments}
        method = next(iter(methods)) if len(methods) == 1 else None
        account = next(iter(payments))[1] if len(payments) == 1 else None
        for product in {line['product_id'] for line in lines[sale['id']] if line['quantity'] > 0}:
            if len(history[product]) < 20:
                history[product].append((method, account))
    return history


class CompletionTab(QObject):
    """El desplegable también puede recibir Tab en lugar del editor de la tabla."""
    def __init__(self, delegate, editor):
        super().__init__(editor)
        self.delegate = delegate
        self.editor = editor
        editor.completer().popup().installEventFilter(self)
        if isinstance(editor, QComboBox):
            editor.lineEdit().installEventFilter(self)

    def eventFilter(self, watched, event):
        return self.delegate.complete_tab(self.editor, event)


class SalesOptionsDelegate(OptionsDelegate):
    def __init__(self, options, parent, *, free_text):
        super().__init__(options, parent)
        self.free_text = free_text

    def createEditor(self, parent, option, index):
        if self.free_text:
            editor = QLineEdit(parent)
            completer = QCompleter(self.options, editor)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
            completer.setFilterMode(Qt.MatchContains)
            editor.setCompleter(completer)
            completer.activated[str].connect(lambda _: self.commitData.emit(editor))
        else:
            editor = super().createEditor(parent, option, index)
            editor.activated.connect(lambda _: self.commitData.emit(editor))
        editor.tab_completion = CompletionTab(self, editor)
        return editor

    def setEditorData(self, editor, index):
        if self.free_text:
            editor.setText(index.data() or '')
        else:
            super().setEditorData(editor, index)
        (editor if self.free_text else editor.lineEdit()).selectAll()

    def setModelData(self, editor, model, index):
        model.setData(index, editor.text() if self.free_text else editor.currentText())

    def eventFilter(self, editor, event):
        return self.complete_tab(editor, event) or super().eventFilter(editor, event)

    def complete_tab(self, editor, event):
        if (event.type() != QEvent.KeyPress or event.key() != Qt.Key_Tab
                or event.modifiers() != Qt.NoModifier):
            return False
        field = editor if self.free_text else editor.lineEdit()
        text = field.text().strip()
        completer = editor.completer()
        popup = completer.popup()
        highlighted = popup.currentIndex().data() if popup.isVisible() else None
        completer.setCompletionPrefix(text)
        if text and highlighted:
            field.setText(highlighted)
        elif text and completer.completionCount() == 1:
            completer.setCurrentRow(0)
            field.setText(completer.currentCompletion())
        popup.hide()
        self.commitData.emit(editor)
        self.closeEditor.emit(editor, QAbstractItemDelegate.EditNextItem)
        return True


class SaleSuggestions:
    def __init__(self, sheet):
        self.sheet = sheet
        self.columns = {key: i for i, (key, _) in enumerate(sheet.fields)}
        self.free_text = {'customer'} | {f.key for f in sheet.custom if f.kind == 'text'}

    def choices(self, connection, methods, accounts):
        self.methods = {m.id: m for m in methods}
        self.accounts = {a.id: a for a in accounts}
        self.products = defaultdict(dict)
        labels = []
        for product in connection.execute(
                'SELECT id,code,name,price_cop_cents FROM products WHERE active=1 ORDER BY code'):
            label = product['code'] + ' · ' + product['name']
            labels.append(label)
            for key in (label, product['code'], product['name']):
                self.products[key.casefold()][product['id']] = product
        customers = ContactsRepository(connection).list('customer')
        counts = Counter(c['name'].casefold() for c in customers)
        self.contacts = {c['name'].casefold(): c for c in customers if counts[c['name'].casefold()] == 1}
        options = {'product': labels, 'customer': list(dict.fromkeys(c['name'] for c in customers))}
        for key in self.free_text - {'customer'}:
            options[key] = sorted({r['sale']['custom_values'][key] for r in self.sheet.model.all_rows
                                   if not r['sale']['cancelled_at'] and r['sale']['custom_values'].get(key)},
                                  key=str.casefold)
        return options

    def mark(self, target, source):
        target.setData(Qt.UserRole, source or None)
        if not self.sheet.records[target.row()]:
            target.setToolTip(source + ' · Puedes cambiarlo con el teclado.' if source else '')
            target.setBackground(QColor('#eaf8f4' if source else '#ffffff'))
            target.setForeground(QColor('#106b57' if source else '#183052'))

    def restore(self, row, values):
        with QSignalBlocker(self.sheet.table):
            for key in values.get('_suggested', '').split(','):
                if key in self.columns:
                    self.mark(self.sheet.table.item(row, self.columns[key]), 'Sugerencia de Nimbo')

    def apply(self, item):
        row = item.row()
        key = self.sheet.fields[item.column()][0]
        table = self.sheet.table

        def cell(name):
            return table.item(row, self.columns[name])

        def suggest(name, value, source):
            target = cell(name)
            if target.text().strip() and not target.data(Qt.UserRole):
                return
            target.setText(value)
            self.mark(target, source if value else '')

        with QSignalBlocker(table):
            # Un dato modificado por la persona deja de seguir a la sugerencia.
            if item.data(Qt.UserRole):
                self.mark(item, '')
            if key == 'customer':
                contact = self.contacts.get(item.text().strip().casefold(), {})
                fields = ('identification', 'email', 'phone', 'alias')
                for field in fields:
                    suggest(field, contact.get(field, ''), 'Ficha del cliente')
                if not self.sheet.records[row]:
                    tip = escape(item.text())
                    if any(cell(field).data(Qt.UserRole) for field in fields):
                        tip += '<br>Datos de contacto sugeridos. Revísalos en Más campos.'
                    item.setToolTip(tip)
            if key not in ('product', 'method'):
                return
            matches = self.products.get(cell('product').text().strip().casefold(), {})
            product = next(iter(matches.values())) if len(matches) == 1 else None
            history = self.sheet.model.payment_history.get(product['id'], []) if product else []
            if key == 'product':
                if not self.sheet.records[row]:
                    item.setToolTip(escape(item.text()))
                price = grouped(cents_text(product['price_cop_cents'])) if product else ''
                suggest('amount', price, 'Precio del catálogo')
                usual = self.methods.get(majority(m for m, _ in history))
                suggest('method', usual.name if usual else '', 'Forma de pago habitual del producto')
            selected = cell('method').text().strip().casefold()
            method = next((m for m in self.methods.values() if m.name.casefold() == selected), None)
            account = None
            source = 'Cuenta habitual del producto para esta forma de pago'
            if method:
                account = self.accounts.get(majority(a for m, a in history if m == method.id))
                if not account or (method.account_kind == 'bank' and account.kind != 'bank'):
                    source = 'Cuenta predeterminada para esta forma de pago'
                    account = next((a for a in self.accounts.values()
                                    if a.kind == method.account_kind and a.is_default), None)
            suggest('account', account.name if account else '', source)
