"""Edit the sale-wide fee before recording any collections."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog,QVBoxLayout,QPushButton
from .sales_widgets import note,amount,error_text
from .style import STYLE,format_cop
from .form_validation import check, amount_issue, show_field_error
from ..sales import money
from ..storage import FieldError, StorageError
from ..catalog import ValidationError


class CommissionDialog(QDialog):
    saved=Signal(int)
    def __init__(self,sale_id,sales,parent=None):
        super().__init__(parent);self.sale_id=sale_id;self.sales=sales;self.sale=sales.get(sale_id)
        self.setWindowTitle('Comisión de la venta');self.setStyleSheet(STYLE);self.resize(480,240)
        root=QVBoxLayout(self)
        root.addWidget(note('Comisión total · COP','cardTitle'))
        root.addWidget(note('Este importe se distribuirá entre los abonos. No se cobrará completo en cada cuota.'))
        self.amount=amount(self.sale['commission_cents']);root.addWidget(self.amount)
        root.addWidget(note('Total de la venta: '+format_cop(self.sale['total_cents'])))
        self.error=note('','error');root.addWidget(self.error)
        save=QPushButton('Guardar comisión');save.setObjectName('primary');root.addWidget(save);save.clicked.connect(self.persist)
        save.setEnabled(not self.sale['receipt'] and not self.sale['cancelled_at'] and sales.permissions()['edit'])
        close=QPushButton('Cancelar');root.addWidget(close);close.clicked.connect(self.reject)

    def persist(self):
        if not check(self, [amount_issue(self.amount, 'Comisión')], self.error):
            return
        try:
            self.sales.update_commission(self.sale_id,money(self.amount.text()),expected_sale=self.sale)
            self.saved.emit(self.sale_id);self.accept()
        except FieldError as exc:
            show_field_error(self, exc, self.error, commission=self.amount)
        except (StorageError,ValidationError) as error:self.error.setText(error_text(error))
