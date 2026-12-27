"""Descuento general opcional para venta y cotización."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QWidget

from ..catalog import ValidationError
from ..discounts import discount_amount
from ..sales import money
from .form_validation import clear_field
from .sales_widgets import amount, cents_text, error_text, note
from .style import format_cop


def discount_label(bps):
    if not bps:
        return 'Descuento'
    rate = cents_text(bps).rstrip('0').rstrip(',')
    return f'Descuento ({rate} %)'


class DiscountFields(QWidget):
    changed = Signal()

    def __init__(self, *, discount_bps=0, discount_fixed_cents=0):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(5)
        self.add = QPushButton('+ Agregar descuento')
        self.add.setObjectName('secondaryAction')
        self.add.setStyleSheet('padding: 1px 9px; font-size: 12px;')
        self.add.setAutoDefault(False)
        row.addWidget(self.add)
        self.caption = note('Descuento', 'fieldHeading')
        self.kind = QComboBox()
        self.kind.setAccessibleName('Tipo de descuento')
        self.kind.addItem('%', 'percent')
        self.kind.addItem('COP', 'fixed')
        self.kind.setCurrentIndex(1 if discount_fixed_cents else 0)
        self.value = amount()
        self.value.setMinimumWidth(84)
        self.value.setMaximumWidth(158)
        self.value.setAccessibleName('Descuento comercial')
        self.remove = QPushButton('Quitar')
        self.remove.setObjectName('quietAction')
        self.remove.setAutoDefault(False)
        self.remove.setAccessibleName('Quitar descuento')
        for widget in (self.caption, self.kind, self.value, self.remove):
            row.addWidget(widget)
        row.addStretch()
        self.setToolTip('Se aplica a los productos y servicios antes de sumar el IVA y el envío.')
        self.set_active(bool(discount_bps or discount_fixed_cents))
        if discount_bps:
            self.value.setText(cents_text(discount_bps).rstrip('0').rstrip(','))
        elif discount_fixed_cents:
            self.value.setText(format_cop(discount_fixed_cents)[2:])
        self.add.clicked.connect(lambda: self.set_active(True))
        self.remove.clicked.connect(lambda: self.set_active(False))
        self.kind.currentIndexChanged.connect(self.reset_value)
        self.value.textChanged.connect(lambda: self.changed.emit())

    def reset_value(self):
        clear_field(self.value)
        self.value.clear()
        self.value.setPlaceholderText('Ej. 10' if self.kind.currentIndex() == 0 else 'Ej. 15.000')
        if self.active:
            self.value.setFocus()

    def set_active(self, active):
        self.active = active
        self.add.setVisible(not active)
        for widget in (self.caption, self.kind, self.value, self.remove):
            widget.setVisible(active)
        self.reset_value()
        self.changed.emit()

    def values(self):
        if not self.active:
            return dict(discount_bps=0, discount_fixed_cents=0)
        try:
            value = money(self.value.text())
        except ValidationError:
            value = 0
        if not value:
            raise ValidationError({'descuento': 'Escribe un descuento mayor que cero con hasta dos decimales.'})
        if self.kind.currentData() == 'percent':
            return dict(discount_bps=value, discount_fixed_cents=0)
        return dict(discount_bps=0, discount_fixed_cents=value)

    def issue(self, lines, shipping_charged=0):
        if self.active and lines:
            try:
                subtotal = sum(line.quantity * line.unit_price_cents for line in lines)
                discount_amount(subtotal, shipping_charged=shipping_charged, **self.values())
            except ValidationError as exc:
                return self.value, error_text(exc)
