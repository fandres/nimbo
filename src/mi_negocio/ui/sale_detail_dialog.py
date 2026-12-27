"""Detalle de venta con revisión visual y guardado atómico."""
from .customer_receipt import export_receipt, preview_receipt
from .preferences import DisplayPreferences
from .attachments_dialog import attachment_button
from PySide6.QtCore import Signal, QDate, Qt
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QPushButton,
    QLineEdit,QScrollArea,QWidget,QCheckBox,QFrame,QGridLayout,QListWidget,QInputDialog,QMessageBox,QPlainTextEdit)
from .form_validation import clear_field, show_field_error, check, choice, amount_issue, required
from ..sales import ReceiptInput,ShippingPaymentInput,money,SaleLineInput,calculate_totals
from ..discounts import discount_inputs
from ..vat import sale_line_amounts
from decimal import Decimal
import json
from ..storage import FieldError, StorageError
from ..catalog import ValidationError
from .sales_widgets import note,amount,date_edit,account_combo,error_text,shipping_method_combo,cents_text
from .sale_summary import SaleSummary
from .sale_note import SaleNoteDialog
from .internal_note import show_note_status
from .sale_trash import delete_tip
from .receipt_dialog import PaymentMethodCombo,estimated_commission,preview_payment
from .style import STYLE,format_cop


class SaleDetailDialog(QDialog):
    deleted=Signal(int)
    saved=Signal(int)

    def __init__(self,sale_id,settings,sales,parent=None,preferences=None):
        super().__init__(parent)
        self.preferences=preferences or DisplayPreferences()
        self.sale_id,self.sales,self.settings=sale_id,sales,settings
        self.sale=sales.get(sale_id)
        self.pending_lines=None
        self.pending_discount=None
        self.setWindowTitle(f'Venta #{sale_id}')
        self.setModal(True);self.resize(1280,780);self.setMinimumSize(760,460);self.setStyleSheet(STYLE)
        root=QVBoxLayout(self);root.setContentsMargins(20,10,20,10);root.setSpacing(10)
        header = QHBoxLayout()
        header.addWidget(note(f'Venta #{sale_id} · {QDate.fromString(self.sale["sold_on"],"yyyy-MM-dd").toString("dd/MM/yyyy")}', 'heading'), 1)
        self.note_button = QPushButton()
        self.note_button.setObjectName('secondaryAction')
        self.note_button.clicked.connect(self.edit_note)
        header.addWidget(self.note_button)
        root.addLayout(header)
        self.cancelled_notice=note('', 'error')
        root.addWidget(self.cancelled_notice);self.cancelled_notice.hide()
        customer=QFrame();customer.setObjectName('saleSection');customer_box=QVBoxLayout(customer)
        customer_heading=note('Cliente','cardTitle')
        self.customer_info=note(f'{self.sale["customer_name"] or "Sin registrar"}\nCédula / NIT: {self.sale["customer_identification"] or "Sin registrar"} · Correo: {self.sale["customer_email"] or "Sin registrar"}')
        customer_box.addWidget(self.customer_info);root.addWidget(customer)
        return_actions=QHBoxLayout();return_actions.addWidget(customer_heading,1)
        self.sale_pdf = QPushButton('Comprobante de venta · PDF')
        self.sale_pdf.setToolTip('Revisa el comprobante. Los cambios pendientes se muestran como borrador.')
        self.sale_pdf.clicked.connect(self.show_sale_preview)
        return_actions.addWidget(self.sale_pdf)
        self.return_button=QPushButton('Registrar devolución');return_actions.addWidget(self.return_button)
        self.return_history=QPushButton('Ver devoluciones / reembolsos');return_actions.addWidget(self.return_history)
        self.return_balance=note('');customer_box.addWidget(self.return_balance);self.return_balance.hide();customer_box.insertLayout(0,return_actions)
        self.return_button.clicked.connect(self.register_return);self.return_history.clicked.connect(self.show_returns)
        self.scroll=QScrollArea();self.scroll.setWidgetResizable(True)
        body=QWidget();body.setObjectName('saleBody');self.scroll.setWidget(body);root.addWidget(self.scroll,1)
        self.grid=QGridLayout(body);self.grid.setContentsMargins(0,0,0,0);self.grid.setSpacing(12)
        self.sections=[]
        def section(title):
            frame=QFrame();frame.setObjectName('saleSection');layout=QVBoxLayout(frame)
            layout.setContentsMargins(12,10,12,10);layout.setSpacing(8)
            layout.addWidget(note(title,'cardTitle'));self.sections.append(frame)
            return layout
        invoice=section('1 · Productos y factura')
        self.products=QListWidget();self.products.setWordWrap(True);self.products.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);self.products.setMinimumHeight(70);self.products.setMaximumHeight(110)
        self.show_products()
        invoice.addWidget(self.products)
        if sales.fields.list():
            self.fields_button = QPushButton('Información adicional')
            self.fields_button.setObjectName('quietAction')
            invoice.addWidget(self.fields_button)
            self.fields_button.clicked.connect(self.edit_fields)
        self.edit_products=QPushButton('Editar productos');self.edit_products.setObjectName('quietAction')
        heading=invoice.takeAt(0).widget();heading_row=QHBoxLayout();heading_row.addWidget(heading,1);heading_row.addWidget(self.edit_products)
        invoice.insertLayout(0,heading_row);self.edit_products.clicked.connect(self.edit_lines)
        self.invoice_caption=note('Factura electrónica · opcional','fieldHeading');invoice.addWidget(self.invoice_caption)
        self.invoice=QLineEdit(self.sale['invoice_ref']);self.invoice.setPlaceholderText('Ej. FE-123');invoice.addWidget(self.invoice)
        self.withholding=QCheckBox('Se aplicó retención');self.withholding.setChecked(bool(self.sale['has_withholding']))
        self.recorded_withholding=note('');invoice.addWidget(self.recorded_withholding)
        invoice.addWidget(self.withholding);invoice.addWidget(note('Retención · 2,5 % del total; descontada del depósito.' if self.sale['withholding_deducted'] else 'Histórica informativa · 2,5 % del total.'))
        self.email_caption=note('Correo del cliente · opcional','fieldHeading');invoice.addWidget(self.email_caption)
        self.customer_email=QLineEdit(self.sale['customer_email']);self.customer_email.setPlaceholderText('nombre@correo.com');invoice.addWidget(self.customer_email)
        extra=QHBoxLayout()
        self.customer_alias=QLineEdit(self.sale['customer_alias']);self.customer_phone=QLineEdit(self.sale['customer_phone'])
        for title,control in [('Alias o detalles · opcional',self.customer_alias),('Celular · opcional',self.customer_phone)]:
            column=QVBoxLayout();column.addWidget(note(title,'fieldHeading'));column.addWidget(control);control.setAccessibleName(title);extra.addLayout(column)
        invoice.addLayout(extra)
        self.withholding.toggled.connect(self._update_retention_requirement);self._update_retention_requirement()
        invoice.addStretch()
        receipt=section('2 · Cobro de la venta')
        self.payment_method=PaymentMethodCombo(settings,self.sale)
        self.payment_method_caption=note('Forma de pago','fieldHeading');receipt.addWidget(self.payment_method_caption);receipt.addWidget(self.payment_method)
        self.recorded_receipt=note('');receipt.addWidget(self.recorded_receipt)
        self.received=QCheckBox('Ya recibí el dinero')
        self.payment_pdf = QCheckBox('Generar PDF')
        self.payment_pdf.setToolTip('Generar el comprobante de pago al guardar.')
        options = QHBoxLayout()
        options.addWidget(self.received)
        options.addWidget(self.payment_pdf)
        receipt.addLayout(options)
        self.preview_payment = QPushButton('Vista previa del pago')
        self.preview_payment.clicked.connect(self.show_payment_preview)
        self.preview_payment.setObjectName('quietAction')
        self.receipt_status = note('')
        status = QHBoxLayout()
        status.addWidget(self.receipt_status, 1)
        status.addWidget(self.preview_payment)
        receipt.addLayout(status)
        self.receipt_date=date_edit();self.account=account_combo(settings,self.sale['destination_account_id']);self.commission=amount(self.sale['commission_cents'])
        receipt_form=QFormLayout();self.receipt_form=receipt_form;receipt_form.setSpacing(8)
        receipt_form.addRow('Recibido el',self.receipt_date);receipt_form.addRow('Cuenta',self.account);receipt_form.addRow('Comisión · COP',self.commission)
        receipt.addLayout(receipt_form)
        self.add_payment_button=QPushButton('Registrar abono');self.add_payment_button.setObjectName('primary')
        self.payment_history_button=QPushButton('Historial de cobros')
        receipt.addWidget(self.add_payment_button);receipt.addWidget(self.payment_history_button)
        self.add_payment_button.clicked.connect(self.add_payment)
        self.payment_history_button.clicked.connect(self.show_payments)
        self.due_button = QPushButton()
        self.due_button.setObjectName('quietAction')
        self.due_button.clicked.connect(self.edit_due_date)
        receipt.addWidget(self.due_button)
        receipt.addStretch()
        shipping=section('3 · Envío')
        self.shipping_info=note(f'Transportadora: {self.sale["carrier_name"] or "Sin especificar"}\nDestino: {self.sale["destination_city"] or "Sin especificar"}');shipping.addWidget(self.shipping_info)
        self.recorded_shipping=note('');shipping.addWidget(self.recorded_shipping)
        self.register_shipping_button=QPushButton('Registrar envío');shipping.addWidget(self.register_shipping_button);self.register_shipping_button.clicked.connect(self.register_shipping)
        self.tracking_caption=note('Guía / tracking · opcional','fieldHeading');shipping.addWidget(self.tracking_caption)
        self.tracking=QLineEdit(self.sale['tracking_number']);self.tracking.setEnabled(bool(self.sale['shipping_enabled']));shipping.addWidget(self.tracking)
        self.shipping_paid=QCheckBox('Ya pagué el envío');shipping.addWidget(self.shipping_paid)
        self.shipping_date=date_edit();self.shipping_account=account_combo(settings);self.shipping_account.setItemText(0,'Cuenta (opcional)')
        from .sales_widgets import refresh_shipping_accounts
        self.shipping_method=shipping_method_combo()
        self.shipping_method.currentIndexChanged.connect(lambda:refresh_shipping_accounts(settings,self.shipping_account,self.shipping_method))
        ship_form=QFormLayout();self.ship_form=ship_form;ship_form.setSpacing(6)
        ship_form.addRow('Forma de pago',self.shipping_method);ship_form.addRow('Pagado el',self.shipping_date);ship_form.addRow('Cuenta opcional',self.shipping_account)
        shipping.addLayout(ship_form);self.shipping_status=note('');shipping.addWidget(self.shipping_status);shipping.addStretch()
        self.summary=SaleSummary();root.addWidget(self.summary)
        self.error=note('','error');self.error.hide();root.addWidget(self.error)
        footer=QHBoxLayout();footer.addWidget(note('Edita los campos disponibles. Los datos registrados se muestran como solo lectura.'),1)
        self.cancel_button=QPushButton('Anular venta');self.cancel_button.setObjectName('cancelOperation')
        self.cancel_button.setToolTip('Excluye la venta de los totales y conserva su historial.')
        footer.addWidget(self.cancel_button);self.cancel_button.clicked.connect(self.cancel_sale)
        self.delete_button=QPushButton('Eliminar venta');self.delete_button.setObjectName('deleteOperation')
        footer.addWidget(self.delete_button);self.delete_button.clicked.connect(self.delete_sale)
        self.history_button=QPushButton('Historial');footer.addWidget(self.history_button);self.history_button.clicked.connect(self.show_history)
        footer.addWidget(attachment_button(sales.connection,'sale',sale_id,self))
        close=QPushButton('Cerrar');self.save=QPushButton('Guardar cambios');self.save.setObjectName('primary')
        footer.addWidget(close);footer.addWidget(self.save);root.addLayout(footer)
        close.clicked.connect(self.reject);self.save.clicked.connect(self.persist)
        self.received.toggled.connect(self.update_state);self.shipping_paid.toggled.connect(self.update_state)
        self.withholding.toggled.connect(self.update_summary);self.commission.textChanged.connect(self.update_summary)
        self.shipping_account.currentIndexChanged.connect(self.update_state)
        self.payment_method.currentIndexChanged.connect(self.payment_method_changed)
        self.load_saved_state();self.arrange_sections()

    def edit_due_date(self):
        from .sale_due_date import DueDateDialog
        dialog = DueDateDialog(self.sales, self.sale, self)
        if dialog.exec():
            self.sale = dialog.sale
            self.update_due_button()
            self.saved.emit(self.sale_id)

    def update_due_button(self):
        due = self.sale['due_on']
        self.due_button.setVisible(not self.sale['cancelled_at'] and self.sale['pending_cents'] > 0)
        self.due_button.setEnabled(self.sales.permissions()['edit'])
        self.due_button.setText('Vence el ' + QDate.fromString(due, 'yyyy-MM-dd').toString('dd/MM/yyyy')
                                + ' · Cambiar' if due else 'Asignar vencimiento')

    def refresh_payments(self,*args):
        self.sale=self.sales.get(self.sale_id);self.load_saved_state();self.saved.emit(self.sale_id)

    def add_payment(self, *, partial=True):
        from .receipt_dialog import ReceiptDialog
        dialog=ReceiptDialog(self.sale_id,self.settings,self.sales,self,partial=partial,preferences=self.preferences)
        dialog.saved.connect(self.refresh_payments);dialog.exec()

    def show_payments(self):
        from .payment_history import PaymentHistoryDialog
        dialog=PaymentHistoryDialog(self.sale_id,self.sales,self,preferences=self.preferences)
        dialog.saved.connect(self.refresh_payments);dialog.exec()

    def show_returns(self):
        from .customer_returns import ReturnsDialog
        from ..customer_returns import CustomerReturnsRepository
        dialog=ReturnsDialog(CustomerReturnsRepository(self.sales.connection),self,sale_id=self.sale_id)
        def refreshed():
            self.sale=self.sales.get(self.sale_id);self.load_saved_state();self.saved.emit(self.sale_id)
        dialog.changed.connect(refreshed);dialog.exec()

    def register_return(self):
        from .customer_returns import ReturnDialog
        from ..customer_returns import CustomerReturnsRepository
        repo=CustomerReturnsRepository(self.sales.connection)
        try:
            if not self.sales.connection.execute('SELECT 1 FROM sale_return_policies WHERE sale_id=?',(self.sale_id,)).fetchone():
                policy=repo.policy()
                if QMessageBox.question(self,'Condiciones para venta anterior',f"Esta venta no tiene condiciones guardadas. ¿Aplicar la política actual: {policy['days']} días desde la venta y {policy['percent']} % de reembolso?",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
                repo.adopt_policy(self.sale_id)
            dialog=ReturnDialog(repo,self.sale_id,self)
            dialog.recovery_changed.connect(self.refresh_payments)
            if dialog.exec():
                self.sale=self.sales.get(self.sale_id);self.pending_lines=None;self.pending_discount=None;self.load_saved_state();self.saved.emit(self.sale_id)
                self.show_returns()
        except StorageError as exc:self.error.setText(str(exc));self.error.show()

    def register_shipping(self):
        from .sale_shipping_dialog import SaleShippingDialog
        dialog=SaleShippingDialog(self.sale_id,self.settings,self.sales,self)
        if dialog.exec():
            self.sale=self.sales.get(self.sale_id);self.load_saved_state();self.saved.emit(self.sale_id)
            self.shipping_info.setText(f"Transportadora: {self.sale['carrier_name'] or 'Sin especificar'}\nDestino: {self.sale['destination_city'] or 'Sin especificar'}")
            self.tracking.setText(self.sale['tracking_number']);self.tracking.setEnabled(True)

    def payment_method_changed(self):
        clear_field(self.account)
        try:
            self.commission.setText(cents_text(self.preview_sale()['commission_cents']))
            self.error.hide();self.update_summary()
        except ValidationError as exc:self.error.setText(error_text(exc));self.error.show()

    @staticmethod
    def select_account(combo,key,name):
        index=combo.findData(key)
        if index<0 and key is not None:
            combo.addItem(name,key);index=combo.count()-1
        combo.setCurrentIndex(max(0,index))

    def update_note_button(self):
        editable = not self.sale['cancelled_at'] and self.sales.permissions()['edit']
        show_note_status(self.note_button, self.sale['internal_note'], editable)

    def edit_note(self):
        dialog = SaleNoteDialog(self, sales=self.sales, sale=self.sale)
        if dialog.exec():
            self.sale = dialog.sale
            self.update_note_button()
            self.saved.emit(self.sale_id)

    def load_saved_state(self):
        self.update_note_button()
        self.update_due_button()
        r=self.sale['receipt'];p=self.sale['shipping_payment']
        self.payment_method.setEnabled(not r and not self.sale['cancelled_at'] and self.sales.permissions()['edit'])
        self.received.setChecked(bool(self.sale['received']));self.received.setEnabled(not r)
        if r:
            self.receipt_date.setDate(QDate.fromString(r['received_on'],'yyyy-MM-dd'))
            self.select_account(self.account,r['account_id'],r['account_name'])
            self.commission.setText(cents_text(r["commission_cents"]))
        self.shipping_paid.setChecked(bool(p));self.shipping_paid.setEnabled(not p and self.sale['shipping_cost_cents']>0)
        if p:
            self.shipping_date.setDate(QDate.fromString(p['paid_on'],'yyyy-MM-dd'))
            self.select_account(self.shipping_account,p['account_id'],p['account_name'])
            self.shipping_method.setCurrentIndex(self.shipping_method.findData(p['payment_kind']))
        self.update_state()
        self.apply_cancelled_state()

    def apply_cancelled_state(self):
        cancelled=bool(self.sale["cancelled_at"])
        self.cancelled_notice.setVisible(cancelled)
        permissions=self.sales.permissions()
        self.cancel_button.setVisible(not cancelled and permissions['cancel']);self.save.setVisible(not cancelled and permissions['edit'])
        blocked = self.sales.product_edit_block(self.sale)
        self.edit_products.setEnabled(not blocked)
        self.edit_products.setText('Agregar productos' if self.sale['receipt'] else 'Editar productos')
        self.edit_products.setToolTip(blocked or ('Agregar productos o accesorios sin cambiar los cobros registrados'
            if self.sale['receipt'] else 'Corregir productos, cantidades, precios y descuento'))
        hint = blocked or self.sales.edit_deadline_text(self.sale)
        self.products.setToolTip(hint)
        for index in range(self.products.count()):
            item = self.products.item(index)
            item.setToolTip(item.text() + '\n' + hint)
        self.withholding.setToolTip('La retención de los cobros registrados se conserva en el historial.' if self.sale['receipt'] else '')
        self.withholding.setEnabled(not cancelled and permissions['edit'] and not self.sale['receipt'])
        self.add_payment_button.setEnabled(not cancelled and permissions['edit'] and self.sale['collection_pending_cents']>0)
        if cancelled:
            self.cancelled_notice.setText("ANULADA · Excluida de los totales. Motivo: "+(self.sale["cancellation_reason"] or "Sin especificar"))
        has_returns=bool(self.sales.connection.execute('SELECT 1 FROM customer_returns WHERE sale_id=?',(self.sale_id,)).fetchone())
        self.has_returns=has_returns
        self.delete_button.setEnabled(permissions['delete'] and not has_returns)
        self.delete_button.setToolTip(delete_tip(permissions, has_returns))
        self.sale_pdf.setEnabled(not cancelled)
        self.return_button.setEnabled(not cancelled)
        self.return_history.setEnabled(has_returns)
        self.return_balance.setVisible(has_returns)
        self.return_balance.setText(f"Ajuste por devoluciones: {format_cop(self.sale.get('return_credit_cents',0))} · Total neto: {format_cop(self.sale.get('net_total_cents',self.sale['total_cents']))} · Por recuperar: {format_cop(self.sale.get('recovery_pending_cents',0))}" if has_returns else '')
        if has_returns:
            self.save.setEnabled(False);self.cancel_button.setEnabled(False);self.edit_products.setEnabled(False);self.payment_method.setEnabled(False)
            self.cancelled_notice.setText('Venta con devoluciones: conserva sus datos originales. Para cobrar el saldo restante, usa Confirmar cobro desde Ventas.');self.cancelled_notice.show()
        if cancelled or has_returns or not permissions['edit']:
            for widget in (self.customer_alias,self.customer_phone,self.customer_email,self.invoice,self.withholding,self.tracking,self.received,self.receipt_date,self.account,self.commission,self.shipping_paid,self.shipping_date,self.shipping_method,self.shipping_account):widget.setEnabled(False)

        if has_returns and not cancelled and permissions['edit']:
            can_pay=not self.sale['shipping_payment'] and self.sale['shipping_cost_cents']>0 and self.sale['shipping_enabled']
            self.shipping_paid.setEnabled(can_pay)
            for widget in (self.shipping_date,self.shipping_method,self.shipping_account):widget.setEnabled(can_pay and self.shipping_paid.isChecked())
            self.save.setText('Guardar pago del envío');self.save.setEnabled(can_pay and self.shipping_paid.isChecked())

        self.update_recorded_presentation()

    def update_recorded_presentation(self):
        if not hasattr(self,'recorded_shipping'):return
        sale=self.sale;r=sale['receipt'];p=sale['shipping_payment']
        can_edit=not sale['cancelled_at'] and self.sales.permissions()['edit']
        receipt_edit=can_edit and not r and not getattr(self,'has_returns',False)
        self.payment_method.setVisible(receipt_edit);self.payment_method_caption.setVisible(receipt_edit)
        self.received.setVisible(receipt_edit)
        self.payment_pdf.setVisible(receipt_edit and self.received.isChecked())
        self.preview_payment.setVisible(receipt_edit and self.received.isChecked())
        self.receipt_status.setVisible(receipt_edit)
        self.withholding.setVisible(receipt_edit)
        self.recorded_withholding.setVisible(not receipt_edit)
        self.recorded_withholding.setText('Retención registrada · Solo lectura: '+('Sí' if sale['has_withholding'] else 'No'))
        for field in (self.receipt_date,self.account,self.commission):
            self.receipt_form.setRowVisible(field,receipt_edit and self.received.isChecked())
        self.recorded_receipt.setVisible(not receipt_edit)
        if r:
            methods=', '.join(dict.fromkeys(p['method_name'] for p in sale['payments']))
            accounts=', '.join(dict.fromkeys(p['account_name'] for p in sale['payments']))
            self.recorded_receipt.setText(f"Solo lectura · Cobros registrados\nRecibido: {format_cop(sale['collected_cents'])}\nPendiente: {format_cop(sale['pending_cents'])}\nForma de pago: {methods}\nCuenta: {accounts}\nÚltimo cobro: {QDate.fromString(r['received_on'],'yyyy-MM-dd').toString('dd/MM/yyyy')}\nComisión descontada: {format_cop(sale['paid_commission_cents'])}\nRetención: {format_cop(sale['paid_withholding_cents'])}\nPara corregir un registro, abre Historial de cobros.")
        else:self.recorded_receipt.setText(f"Solo lectura · Sin cobros registrados\nSaldo pendiente: {format_cop(sale['pending_cents'])}")
        self.add_payment_button.setVisible(self.add_payment_button.isEnabled())
        self.edit_products.setVisible(self.edit_products.isEnabled())
        shipping=bool(sale['shipping_enabled'])
        self.register_shipping_button.setVisible(not shipping)
        self.register_shipping_button.setEnabled(can_edit and not getattr(self,'has_returns',False))
        self.shipping_info.setVisible(shipping);self.shipping_status.setVisible(shipping)
        tracking_edit=shipping and can_edit and not getattr(self,'has_returns',False)
        self.tracking.setVisible(tracking_edit);self.tracking_caption.setVisible(tracking_edit)
        shipping_edit=shipping and can_edit and sale['shipping_cost_cents']>0
        if getattr(self,'has_returns',False) and p:shipping_edit=False
        self.shipping_paid.setVisible(shipping_edit and not p)
        self.ship_form.setRowVisible(self.shipping_date,shipping_edit and not p and self.shipping_paid.isChecked())
        for field in (self.shipping_method,self.shipping_account):
            self.ship_form.setRowVisible(field,shipping_edit and self.shipping_paid.isChecked())
        self.recorded_shipping.setVisible(not shipping or bool(p) or not tracking_edit)
        if not shipping:self.recorded_shipping.setText('Sin envío registrado. Puedes agregarlo con el botón Registrar envío.')
        elif p:self.recorded_shipping.setText(f"Solo lectura · Pago del envío registrado\nPagado el: {QDate.fromString(p['paid_on'],'yyyy-MM-dd').toString('dd/MM/yyyy')}\nImporte: {format_cop(sale['shipping_cost_cents'])}\nCuenta registrada: {p['account_name'] or 'Sin cuenta'}")
        else:self.recorded_shipping.setText('Solo lectura · Envío pendiente de pago.' if sale['shipping_cost_cents'] else 'Solo lectura · Sin costo de envío.')
        if shipping and not tracking_edit:self.recorded_shipping.setText(self.recorded_shipping.text()+'\nGuía registrada: '+(sale['tracking_number'] or 'Sin registrar'))

    def show_products(self):
        self.products.clear()
        for line in self.sale['lines']:
            text=f'{line["quantity"]} × {line["code"]} · {line["name"]} — {format_cop(line.get("line_total_cents",line["quantity"]*line["unit_price_cents"]))}'
            self.products.addItem(text);self.products.item(self.products.count()-1).setToolTip(text)

    def edit_lines(self):
        from .sale_lines_dialog import SaleLinesDialog
        blocked = self.sales.product_edit_block(self.sale)
        if blocked:
            self.error.setText(blocked)
            self.error.show()
            return
        if self.sale['receipt']:
            dialog = SaleLinesDialog(self.sales.connection, (), self, sale=self.sale, sales=self.sales)
            if dialog.exec() == QDialog.Accepted:
                self.refresh_payments()
                self.show_products()
                if dialog.collect_after:
                    self.add_payment(partial=False)
            return
        original=self.pending_lines or tuple(SaleLineInput(l['product_id'],l['quantity'],l['unit_price_cents']) for l in self.sale['lines'])
        dialog=SaleLinesDialog(self.sales.connection, original, self,
                               discount=self.pending_discount or discount_inputs(self.sale),
                               shipping_charged=self.sale['shipping_charged_cents'])
        if not self.sale['stock_tracked']:
            dialog.layout().insertWidget(1,note('Venta anterior al control de inventario: esta corrección no altera las existencias confirmadas.'))
        dialog.layout().insertWidget(1,note('Se conserva la tasa de IVA y comisión de esta venta. Si ya se cobró, se conserva la comisión real registrada.'))
        if dialog.exec()!=QDialog.Accepted:return
        previous = self.pending_lines, self.pending_discount
        self.pending_lines, self.pending_discount = dialog.result_lines, dialog.result_discount
        try:
            preview = self.preview_sale()
        except ValidationError as exc:
            self.pending_lines, self.pending_discount = previous
            self.error.setText(error_text(exc))
            self.error.show()
            return
        self.products.clear()
        amounts = sale_line_amounts(self.pending_lines, bool(self.sale['vat_enabled']), Decimal(self.sale['vat_rate']),
                                    bool(self.sale['vat_included']), discount_cents=preview['discount_cents'])
        for line, total in zip(self.pending_lines, amounts):
            p=self.sales.connection.execute('SELECT code,name FROM products WHERE id=?',(line.product_id,)).fetchone()
            self.products.addItem(f"{line.quantity} × {p['code']} · {p['name']} — {format_cop(total)}")
        if not self.commission.isModified():
            self.commission.setText(cents_text(preview['commission_cents']))
        self.error.hide()
        self.update_summary()

    def delete_sale(self):
        days = self.sales.trash.days()
        answer=QMessageBox.warning(self,'Enviar venta a la papelera',
            f'¿Enviar la venta #{self.sale_id} a la papelera? Se revertirá su efecto en inventario y saldos. Podrás recuperarla durante {days} días. Después se eliminará definitivamente. Esto no anula la factura electrónica.',
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        if answer!=QMessageBox.Yes:return
        try:
            self.sales.delete(self.sale_id)
            self.saved.emit(self.sale_id)
            self.accept()
            self.deleted.emit(self.sale_id)
        except StorageError as error:self.error.setText(str(error));self.error.show()

    def edit_fields(self):
        from .custom_fields import ValuesDialog
        dialog = ValuesDialog(self, self.sales.fields.list(), sales=self.sales, sale=self.sale)
        if dialog.exec():
            self.sale = dialog.sale
            self.saved.emit(self.sale_id)

    def show_history(self):
        dialog=QDialog(self);dialog.setWindowTitle('Historial de cambios');dialog.resize(700,500)
        root=QVBoxLayout(dialog);text=QPlainTextEdit();text.setReadOnly(True);root.addWidget(text)
        entries=[]
        names = {f.key:f.name for f in self.sales.fields.list(True)}
        for row in self.sales.history(self.sale_id):
            before=json.loads(row['before_json']);after=json.loads(row['after_json'])
            if before.get('internal_note') != after.get('internal_note'):
                entries.append(f"{row['created_at']} · Nota interna · {before.get('internal_note') or '—'} → {after.get('internal_note') or '—'}")
                continue
            old, new = before.get('custom_values', {}), after.get('custom_values', {})
            for key in sorted(old.keys() | new.keys()):
                if old.get(key) != new.get(key):
                    entries.append(f"{row['created_at']} · {names.get(key,key)}: {old.get(key,'—')} → {new.get(key,'—')}")
            if after.get('products_closed_at') and not before.get('products_closed_at'):
                entries.append(row['created_at'] + ' · Cierre manual de edición de productos')
                continue
            entries.append(row['created_at']+'\nAntes: '+format_cop(before['total_cents'])+' → Después: '+format_cop(after['total_cents']))
            for title,data in [('Antes',before),('Después',after)]:
                if data.get('discount_cents'):
                    entries.append(f"{title} · Descuento {format_cop(data['discount_cents'])}")
                entries.append(title+': '+ '; '.join(f"{l['quantity']} × {l['code']} · {l['name']} ({format_cop(l['unit_price_cents'])}/u)" for l in data['lines']))
            for key,label in [('invoice_ref','Factura'),('method_name','Forma de pago'),('customer_email','Correo'),('customer_alias','Alias'),('customer_phone','Celular'),('has_withholding','Retención'),('tracking_number','Guía')]:
                if before[key]!=after[key]:entries.append(f"{label}: {before[key]} → {after[key]}")
            if before.get('due_on') != after.get('due_on'):
                entries.append(f"Vencimiento: {before.get('due_on') or 'Sin fecha'} → {after.get('due_on') or 'Sin fecha'}")
            if before.get('receipt')!=after.get('receipt') and after.get('receipt'):
                paid=after['receipt']
                entries.append(f"Cobro: {paid['received_on']} · {paid['account_name']} · Comisión: {format_cop(paid['commission_cents'])}")
        if self.sale['cancelled_at']:entries.append('Anulada: '+self.sale['cancelled_at']+' · '+(self.sale['cancellation_reason'] or 'Sin motivo'))
        text.setPlainText('\n'.join(entries) or 'Sin cambios registrados.')
        close=QPushButton('Cerrar');root.addWidget(close);close.clicked.connect(dialog.accept);dialog.exec()

    def preview_sale(self):
        result=dict(self.sale)
        if self.pending_lines is not None:
            discount = self.pending_discount or discount_inputs(self.sale)
            result['discount_bps'] = discount['discount_bps']
            result['lines'] = []
            names = {item['product_id']: item['name'] for item in self.sale['lines']}
            for line in self.pending_lines:
                if line.product_id not in names:
                    names[line.product_id] = self.sales.connection.execute(
                        'SELECT name FROM products WHERE id=?', (line.product_id,)).fetchone()[0]
                result['lines'].append(dict(name=names[line.product_id], quantity=line.quantity,
                                            unit_price_cents=line.unit_price_cents))
            totals=calculate_totals(self.pending_lines,self.sale['shipping_charged_cents'],self.sale['shipping_cost_cents'],
                Decimal(self.sale['rate_percent']),self.sale['fixed_cents'],vat_enabled=bool(self.sale['vat_enabled']),
                vat_rate=Decimal(self.sale['vat_rate']),vat_included=bool(self.sale['vat_included']), **discount)
            for field in ('subtotal_cents','total_cents','commission_cents','base_cents','vat_cents','discount_cents'):result[field]=getattr(totals,field)
            result['pending_cents'] = result['net_total_cents'] = totals.total_cents
        method=self.payment_method.changed_method()
        if method:result['commission_cents']=estimated_commission(method,result['total_cents'])
        return result

    def show_sale_preview(self):
        invoice = self.invoice.text().strip()
        collecting = not self.sale['receipt'] and self.received.isChecked() and not self.received.isHidden()
        if self.pending_lines is None and invoice == self.sale['invoice_ref'] and not collecting:
            export_receipt(self, self.sales, self.preferences, self.sale_id)
            return
        try:
            sale = self.preview_sale()
            sale['invoice_ref'] = invoice
            if collecting:
                sale.update(received_cents=sale['total_cents'], pending_cents=0,
                            payments=[dict(method_name=self.payment_method.currentText())])
            preview_receipt(self, self.sales, self.preferences, sale)
        except (StorageError, ValidationError) as exc:
            self.error.setText(error_text(exc))
            self.error.show()

    def show_payment_preview(self):
        if not check(self, [amount_issue(self.commission, 'Comisión')], self.error):
            return
        try:
            sale = self.preview_sale()
            sale.update(invoice_ref=self.invoice.text().strip(), has_withholding=self.withholding.isChecked())
            preview_payment(self, sale, sale['total_cents'], money(self.commission.text()),
                            self.receipt_date.date().toPython(), self.payment_method.currentText())
        except (StorageError, ValidationError) as exc:
            self.error.setText(error_text(exc))
            self.error.show()

    def cancel_sale(self):
        reason,accepted=QInputDialog.getText(self,"Anular venta",f"Anular la venta #{self.sale_id} la excluye de los totales y conserva su historial.\nNo modifica la factura en tu plataforma de facturación.\nMotivo (opcional):")
        if not accepted:return
        try:
            self.sale=self.sales.cancel(self.sale_id,reason)
            self.error.hide();self.load_saved_state();self.saved.emit(self.sale_id)
        except StorageError as e:
            self.error.setText(str(e));self.error.show()

    def update_state(self):
        r=self.sale['receipt'];p=self.sale['shipping_payment']
        for w in (self.receipt_date,self.account,self.commission):w.setEnabled(not r and self.received.isChecked())
        self.receipt_status.setText((f"Recibido parcialmente · Abonado: {format_cop(self.sale['collected_cents'])} · Pendiente: {format_cop(self.sale['pending_cents'])}" if self.sale.get('partial') else 'Cobro registrado.') if r else ('Se registrará al guardar.' if self.received.isChecked() else 'Pendiente de recibir.'))
        enabled=self.sale['shipping_cost_cents']>0 and self.shipping_paid.isChecked()
        self.shipping_date.setEnabled(enabled and not p)
        for w in (self.shipping_account,self.shipping_method):w.setEnabled(enabled)
        self.shipping_status.setText('Sin costo de envío.' if not self.sale['shipping_cost_cents'] else ('Cuenta por completar; es opcional.' if enabled and self.shipping_account.currentData() is None else ('Pago registrado.' if p else ('Se registrará al guardar.' if enabled else 'Pendiente de pago. Puedes registrarlo después.'))))
        if getattr(self,'has_returns',False):
            self.save.setEnabled(bool(self.shipping_paid.isChecked() and not self.sale['shipping_payment'] and self.sales.permissions()['edit']))
        self.update_summary()
        self.update_recorded_presentation()

    def update_summary(self):
        try:
            sale=self.preview_sale()
            commission=money(self.commission.text()) if self.received.isChecked() else sale['commission_cents']
            if commission>sale['total_cents']:raise ValidationError({'comision':'La comisión supera el total.'})
            self.summary.update_amounts(sale['subtotal_cents'],sale['total_cents'],commission,sale['shipping_cost_cents'],self.received.isChecked(),self.withholding.isChecked(),withholding_deducted=bool(sale['withholding_deducted']),vat_enabled=bool(sale['vat_enabled']),vat_cents=sale['vat_cents'],base_cents=sale['base_cents'],discount_cents=sale['discount_cents'])
            if sale.get('partial'):
                self.summary.details[2].setText(f"Depósito recibido: {format_cop(sale['deposit_cents'])}\nSaldo por cobrar: {format_cop(sale['pending_cents'])}")
            if getattr(self,'has_returns',False) or sale.get('return_credit_cents'):
                self.summary.details[2].setText(f"Depósito {'recibido' if sale['received'] else 'estimado'}: {format_cop(sale['deposit_cents'])}\nLas devoluciones y reembolsos se consultan en su historial.")
                self.summary.values[2].setText(format_cop(sale['net_after_shipping_cents']))
                self.summary.information.setText(f"Retención del cobro: {format_cop(sale['collection_withholding_cents'])}. La devolución no revierte automáticamente retenciones ni comisiones.")
        except ValidationError as e:self.summary.setText(error_text(e))

    def arrange_sections(self):
        if not hasattr(self,'grid'):return
        columns=3 if self.width()>=1160 else 1
        while self.grid.count():self.grid.takeAt(0)
        for i in range(3):self.grid.setColumnStretch(i,1 if columns==3 else 0)
        for i,frame in enumerate(self.sections):self.grid.addWidget(frame,i//columns,i%columns)

    def resizeEvent(self,event):
        super().resizeEvent(event);self.arrange_sections()

    def _update_retention_requirement(self):
        needed=self.withholding.isChecked() and self.preferences.require_retention_documents()
        self.invoice_caption.setText('Factura electrónica *' if needed else 'Factura electrónica · opcional')
        self.email_caption.setText('Correo del cliente *' if needed else 'Correo del cliente · opcional')

    def persist(self):
        if getattr(self,'has_returns',False):
            if not self.save.isEnabled():return
            try:
                self.sales._require_permission('edit')
                self.sale=self.sales.pay_shipping(self.sale_id,ShippingPaymentInput(self.shipping_date.date().toPython(),self.shipping_account.currentData(),self.shipping_method.currentData()))
                self.saved.emit(self.sale_id);self.accept()
            except StorageError as exc:self.error.setText(str(exc));self.error.show()
            return
        try:preview=self.preview_sale()
        except ValidationError as error:
            self.error.setText(error_text(error));self.error.show();return
        issues=[]
        if not self.sale['receipt'] and self.received.isChecked():
            issues=[choice(self.account,'la cuenta del cobro'),amount_issue(self.commission,'Comisión')]
            if not issues[1] and money(self.commission.text())>preview['total_cents']:issues.append((self.commission,'La comisión supera el total de la venta.'))
            if self.receipt_date.date().toString('yyyy-MM-dd')<self.sale['sold_on']:issues.append((self.receipt_date,'La recepción del dinero no puede ser anterior a la venta.'))
        self._update_retention_requirement()
        if self.withholding.isChecked() and self.preferences.require_retention_documents():
            issues.extend([required(self.invoice,'el número de factura para la retención'),required(self.customer_email,'el correo del cliente para la retención')])
        if not check(self,issues,self.error):return
        self.save.setEnabled(False)
        try:
            receipt=ReceiptInput(self.receipt_date.date().toPython(),self.account.currentData(),money(self.commission.text())) if not self.sale['receipt'] and self.received.isChecked() else None
            shipping=ShippingPaymentInput(self.shipping_date.date().toPython(),self.shipping_account.currentData(),self.shipping_method.currentData()) if not self.sale['shipping_payment'] and self.shipping_paid.isChecked() else None
            details=None;p=self.sale['shipping_payment']
            if p and (self.shipping_account.currentData(),self.shipping_method.currentData())!=(p['account_id'],p['payment_kind']):
                details=(self.shipping_account.currentData(),self.shipping_method.currentData())
            self.sale=self.sales.save_detail(self.sale_id,invoice_ref=self.invoice.text(),has_withholding=self.withholding.isChecked(),tracking_number=self.tracking.text(),customer_email=self.customer_email.text(),customer_alias=self.customer_alias.text(),customer_phone=self.customer_phone.text(),receipt=receipt,shipping_payment=shipping,shipping_details=details,lines=self.pending_lines,discount=self.pending_discount,payment_method=self.payment_method.changed_method(),expected_sale=self.sale)
            self.pending_lines=None
            self.error.hide();self.load_saved_state();self.saved.emit(self.sale_id)
            if receipt and self.payment_pdf.isChecked():
                export_receipt(self, self.sales, self.preferences, self.sale_id, self.sale['payments'][-1]['id'])
            self.accept()
        except FieldError as exc:
            show_field_error(self, exc, self.error, account=self.account, receipt_date=self.receipt_date,
                             commission=self.commission, method=self.payment_method)
        except (StorageError,ValidationError) as e:
            self.error.setText(error_text(e));self.error.show()
        finally:self.save.setEnabled(True)
