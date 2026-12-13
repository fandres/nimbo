"""Plazos opcionales para una venta pendiente o con abonos."""
from PySide6.QtCore import QDate, Signal
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..storage import StorageError
from .sales_widgets import date_edit, note
from .style import format_cop


class DueDateField(QWidget):
    def __init__(self, sold_on, due_on=None):
        super().__init__()
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        box.addWidget(note('Vencimiento del saldo · opcional', 'fieldHeading'))
        self.term = QComboBox()
        self.term.setAccessibleName('Plazo desde la fecha de venta')
        self.term.addItem('Sin vencimiento', None)
        for days in (7, 15, 30, 60):
            self.term.addItem(f'{days} días', days)
        self.term.addItem('Fecha personalizada', 'custom')
        box.addWidget(self.term)
        self.calendar = date_edit()
        self.calendar.setMaximumDate(QDate(9999, 12, 31))
        self.calendar.setAccessibleName('Fecha de vencimiento')
        box.addWidget(self.calendar)
        self.term.currentIndexChanged.connect(self.update_term)
        self.set_sale_date(sold_on)
        if due_on:
            self.term.setCurrentIndex(self.term.findData('custom'))
            self.calendar.setDate(QDate.fromString(due_on, 'yyyy-MM-dd'))

    def set_sale_date(self, sold_on):
        self.sold_on = sold_on
        self.calendar.setMinimumDate(sold_on)
        for i in range(1, self.term.count() - 1):
            days = self.term.itemData(i)
            self.term.setItemText(i, f"{days} días · {sold_on.addDays(days).toString('dd/MM/yyyy')}")
        self.update_term()

    def update_term(self):
        term = self.term.currentData()
        self.calendar.setVisible(term == 'custom')
        if isinstance(term, int):
            self.calendar.setDate(self.sold_on.addDays(term))

    def value(self):
        return self.calendar.date().toPython() if self.term.currentData() is not None else None


class DueDateDialog(QDialog):
    saved = Signal(int)

    def __init__(self, sales, sale, parent):
        super().__init__(parent)
        self.sales, self.sale = sales, sale
        self.setModal(True)
        self.setWindowTitle('Vencimiento de la venta')
        self.setMinimumWidth(400)
        box = QVBoxLayout(self)
        sold_on = QDate.fromString(sale['sold_on'], 'yyyy-MM-dd')
        box.addWidget(note(f"Venta #{sale['id']} · {sale['customer_name']}", 'cardTitle'))
        box.addWidget(note(f"Vendida el {sold_on.toString('dd/MM/yyyy')} · Saldo {format_cop(sale['pending_cents'])}"))
        self.due = DueDateField(sold_on, sale['due_on'])
        box.addWidget(self.due)
        box.addWidget(note('El plazo cuenta desde la venta. Puedes elegir otra fecha o quitar el vencimiento.'))
        self.error = note('', 'error')
        self.error.hide()
        box.addWidget(self.error)
        actions = QHBoxLayout()
        cancel = QPushButton('Cancelar')
        cancel.clicked.connect(self.reject)
        self.save = QPushButton('Guardar vencimiento')
        self.save.setObjectName('primary')
        self.save.clicked.connect(self.persist)
        actions.addWidget(cancel)
        actions.addWidget(self.save)
        box.addLayout(actions)

    def persist(self):
        try:
            self.sale = self.sales.update_due_date(self.sale['id'], self.due.value(), expected_sale=self.sale)
        except StorageError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.saved.emit(self.sale['id'])
        self.accept()
