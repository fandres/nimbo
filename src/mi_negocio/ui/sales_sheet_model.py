"""Una fila por venta, incluso con varios productos, abonos o devoluciones."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
import operator
import re
from unicodedata import normalize

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor

from .. import sale_editing
from ..catalog import ValidationError
from ..sales import money, SalesFilter
from ..sales_workbook import write_workbook
from .internal_note import note_tip
from .sales_entry import payment_history
from .style import format_cop


def folded(value):
    return ''.join(c for c in normalize('NFD', value.casefold()) if c != '\u0301')


def sale_state(sale):
    if sale['cancelled_at']:
        return 'Anulada'
    if sale.get('recovery_pending_cents'):
        return 'Por recuperar'
    if sale.get('settled_by_return'):
        return 'Saldada por devolución'
    if sale.get('partial'):
        return 'Recibido parcialmente'
    return 'Recibido' if sale['received'] else 'Pendiente'


OPS = {'<': operator.lt, '>': operator.gt, '=': operator.eq, '>=': operator.ge, '<=': operator.le,
       '!=': operator.ne}


def condition(text, numeric, currency):
    match = re.fullmatch(r'(>=|<=|!=|>|<|=)\s*(.*)', text) if numeric else None
    if match:
        op, raw = match.groups()
        try:
            if currency:
                raw = raw.removeprefix('$').strip()
                amount = money(raw.removeprefix('-'))
                value = Decimal(-amount if raw.startswith('-') else amount).scaleb(-2)
            else:
                value = Decimal(raw.replace(',', '.'))
            if not value.is_finite():
                raise ValueError
        except (InvalidOperation, ValidationError, ValueError):
            raise ValueError('Usa un número después del operador, por ejemplo >50000.') from None
        return lambda v: v is not None and OPS[op](v, value)
    query = folded(text)
    if currency:
        query = query.replace('$', '').replace('.', '').strip()
    return lambda v: v is not None and query in folded(str(v).replace('.', ',') if numeric else str(v))


PRODUCT_COLUMNS = ('product', 'quantity', 'total')
READ_ONLY = {
    'id': 'El número de venta se asigna automáticamente.',
    'date': 'La fecha original se conserva en el registro de venta.',
    'customer': 'El nombre del cliente se conserva tal como se registró en la venta.',
    'received': 'El importe se calcula a partir de los pagos. Revisa Acciones → Historial de cobros.',
    'state': 'El estado se actualiza automáticamente con los cobros y devoluciones.',
}


class SalesSheetModel(QAbstractTableModel):
    def __init__(self, sales, parent):
        super().__init__(parent)
        self.sales = sales
        self.custom = {f.key: f for f in sales.fields.list() if f.in_list}
        self.labels = {'id': 'N.º', 'date': 'Fecha', 'customer': 'Cliente', 'product': 'Producto',
                       'quantity': 'Cant.', 'total': 'Total · COP', 'received': 'Recibido',
                       'pending': 'Saldo', 'state': 'Estado'}
        self.labels.update({k: f.name for k, f in self.custom.items()})
        self.labels['internal_note'] = 'Nota interna'
        self.keys = list(self.labels)
        self.currency = {'total', 'received', 'pending'} | {k for k,f in self.custom.items() if f.kind == 'money'}
        self.numeric = {'id', 'quantity'} | self.currency | {k for k,f in self.custom.items() if f.kind == 'number'}
        self.rows = []
        self.all_rows = []
        self.payment_history = {}

    def reload(self):
        sales = self.sales.list_sales(SalesFilter(cancelled=None))
        products = defaultdict(list)
        for line in self.sales.list_lines(s['id'] for s in sales):
            products[line['sale_id']].append(line)
        rows = []
        for s in sales:
            lines = products[s['id']]
            item = dict(id=s['id'], date=s['sold_on'], customer=s['customer_name'], internal_note=s.get('internal_note', ''),
                        product=' · '.join(line['name'] for line in lines),
                        quantity=sum(line['quantity'] for line in lines), state=sale_state(s), sale=s,
                        detail='\n'.join(f"{l['quantity']} × {l['code']} · {l['name']}" for l in lines))
            for key in ('total', 'received', 'pending'):
                item[key] = (None if s['cancelled_at'] and key != 'total'
                             else Decimal(s[key+'_cents']).scaleb(-2))
            for key, field in self.custom.items():
                raw = s['custom_values'].get(key, '')
                if key in self.numeric:
                    item[key] = Decimal(raw.replace('.', '').replace(',', '.') if field.kind == 'money'
                                        else raw.replace(',', '.')) if raw else None
                else:
                    item[key] = raw
            rows.append(item)
        self.payment_history = payment_history(sales, products)
        self.all_rows = rows
        self.refresh_access()

    def refresh_access(self):
        self.can_edit = self.sales.permissions()['edit']
        policy = self.sales.edit_policy()
        returns = self.sales.sales_with_returns()
        self.next_deadline = None
        for item in self.all_rows:
            sale = item['sale']
            item['product_block'] = sale_editing.product_block(
                sale, policy, self.can_edit, sale['id'] in returns, correction=True)
            if not item['product_block']:
                end = sale_editing.deadline(sale, policy)
                if self.next_deadline is None or end < self.next_deadline:
                    self.next_deadline = end

    def blocked(self, item, key):
        sale = item['sale']
        if sale['cancelled_at']:
            return 'Esta venta está anulada y se conserva solo para consulta.'
        if key in READ_ONLY:
            return READ_ONLY[key]
        if not self.can_edit:
            return 'La edición está desactivada en Configuración → Ventas → Permisos.'
        if key in PRODUCT_COLUMNS:
            return item['product_block']
        if key == 'pending' and not sale['collection_pending_cents']:
            if sale['recovery_pending_cents']:
                return 'Hay dinero por recuperar. Revisa las devoluciones de esta venta.'
            return 'Esta venta no tiene saldo pendiente de cobro.'
        return ''

    def apply(self, filters, cancelled):
        checks = {k:condition(v, k in self.numeric, k in self.currency) for k,v in filters.items() if v}
        rows = [r for r in self.all_rows
                if (cancelled is None or bool(r['sale']['cancelled_at']) == cancelled)
                and all(check(r[k]) or (k == 'product' and check(r['detail'])) for k,check in checks.items())]
        self.reset_rows(rows)

    def reset_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.keys)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role in (Qt.DisplayRole, Qt.ToolTipRole):
            return self.labels[self.keys[section]]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return
        item = self.rows[index.row()]
        key = self.keys[index.column()]
        value = item[key]
        if role == Qt.DisplayRole:
            if key == 'internal_note' and value:
                return ' '.join(value.splitlines())
            if value is None or value == '':
                return '—'
            if key in self.currency:
                return format_cop(int(value * 100))
            return str(value).replace('.', ',') if key in self.numeric else str(value)
        if role == Qt.ToolTipRole:
            text = item['detail'] if key == 'product' else self.data(index)
            if key == 'internal_note' and value:
                text = note_tip(value) + '<br>'
            reason = self.blocked(item, key)
            if reason:
                return f'{text}\nSolo lectura · {reason}'
            hint = {'pending': 'registrar un abono', 'total': 'editar precios y descuento',
                    'quantity': 'editar cantidades', 'product': 'editar productos'}
            return f"{text}\nDoble clic para {hint.get(key, 'editar este campo')}."
        if role == Qt.TextAlignmentRole:
            return Qt.AlignVCenter | (Qt.AlignRight if key in self.numeric else Qt.AlignLeft)
        if role == Qt.ForegroundRole:
            if self.blocked(item, key):
                return QColor('#697489')
            return QColor('#a3490b' if key == 'pending' else '#193458')
        if role == Qt.BackgroundRole and item['pending']:
            return QColor('#fff5e6')

    def export(self, path):
        keys = [key for key in self.keys if key != 'internal_note']
        write_workbook(path, [self.labels[k] for k in keys], ([r[k] for k in keys] for r in self.rows))
