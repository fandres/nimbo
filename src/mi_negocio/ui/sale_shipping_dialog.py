"""Registro de un envío omitido al crear una venta."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog,QVBoxLayout,QFormLayout,QHBoxLayout,QPushButton,QLineEdit,QComboBox
from ..sales import money
from ..catalog import ValidationError
from ..storage import StorageError
from .sales_widgets import note,amount,error_text
from .form_validation import check,amount_issue
from .style import STYLE,format_cop


class SaleShippingDialog(QDialog):
    saved=Signal(int)

    def __init__(self,sale_id,settings,sales,parent=None):
        super().__init__(parent);self.sales=sales;self.sale=sales.get(sale_id)
        self.setWindowTitle(f'Registrar envío · Venta #{sale_id} — Nimbo');self.setModal(True);self.resize(560,500);self.setStyleSheet(STYLE)
        root=QVBoxLayout(self);root.setContentsMargins(24,20,24,20);root.addWidget(note('Registrar envío','heading'))
        root.addWidget(note(f"Venta #{sale_id} · {self.sale['customer_name']}"))
        self.carrier=QComboBox();self.carrier.addItem('Sin especificar',None)
        for carrier in settings.list_carriers():self.carrier.addItem(carrier['name'],carrier['id'])
        self.city=QLineEdit();self.tracking=QLineEdit();self.charged=amount();self.cost=amount()
        form=QFormLayout()
        for label,field in [('Transportadora',self.carrier),('Destino · opcional',self.city),('Guía / tracking · opcional',self.tracking),('Cobro al cliente · COP',self.charged),('Costo del envío · COP',self.cost)]:
            field.setAccessibleName(label);form.addRow(label,field)
        root.addLayout(form)
        root.addWidget(note('Si el cliente no paga un valor adicional, deja el cobro en cero. El costo del envío queda pendiente de pago y podrás confirmarlo en el detalle de la venta.'))
        root.addWidget(note('Los abonos anteriores y la comisión acordada se conservan.'))
        self.preview=note('');root.addWidget(self.preview);self.error=note('','error');self.error.hide();root.addWidget(self.error)
        buttons=QHBoxLayout();cancel=QPushButton('Cancelar');cancel.clicked.connect(self.reject);buttons.addWidget(cancel)
        self.save=QPushButton('Registrar envío');self.save.setObjectName('primary');self.save.clicked.connect(self.persist);buttons.addWidget(self.save);root.addLayout(buttons)
        self.charged.textChanged.connect(self.update_preview);self.update_preview()

    def update_preview(self):
        try:self.preview.setText('Saldo por cobrar después: '+format_cop(self.sale['pending_cents']+money(self.charged.text())))
        except ValidationError:self.preview.setText('Completa el importe del cobro para calcular el saldo.')

    def persist(self):
        if not check(self,[amount_issue(self.charged,'Cobro al cliente'),amount_issue(self.cost,'Costo del envío')],self.error):return
        self.save.setEnabled(False)
        try:
            result=self.sales.register_shipping(self.sale['id'],charged_cents=money(self.charged.text()),cost_cents=money(self.cost.text()),carrier_id=self.carrier.currentData(),destination_city=self.city.text(),tracking_number=self.tracking.text(),expected_sale=self.sale)
            self.saved.emit(result['id']);self.accept()
        except (StorageError,ValidationError) as exc:self.error.setText(error_text(exc));self.error.show()
        finally:self.save.setEnabled(True)
