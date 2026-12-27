"""Confirmación breve de cobros y selección de su forma de pago."""
from PySide6.QtCore import QDate,Signal,Qt
from PySide6.QtWidgets import QDialog,QVBoxLayout,QFormLayout,QHBoxLayout,QPushButton,QComboBox,QCheckBox,QWidget,QFrame,QGridLayout,QButtonGroup,QScrollArea,QSizePolicy
from ..sales import ReceiptInput,SaleLineInput,calculate_totals,money
from .customer_receipt import export_receipt, preview_receipt
from ..commissions import effective_fee
from ..withholding import deducted
from ..catalog import ValidationError
from ..storage import FieldError, StorageError
from .sales_widgets import note,date_edit,account_combo,amount,cents_text,error_text,ToggleSwitch
from .form_validation import show_field_error, check, choice, amount_issue, mark_field, clear_field
from .style import STYLE,format_cop


class PaymentMethodCombo(QComboBox):
    def __init__(self,settings,sale,parent=None):
        super().__init__(parent);self.original_id=sale['method_id'];self.methods={m.id:m for m in settings.list_methods()}
        # The saved snapshot is retained until the user explicitly chooses another method.
        self.addItem(sale['method_name'],self.original_id)
        for method in self.methods.values():
            if method.id!=self.original_id:self.addItem(method.name,method.id)
        self.setAccessibleName('Forma de pago')
    def changed_method(self):
        return self.methods.get(self.currentData()) if self.currentData()!=self.original_id else None


def estimated_commission(method,total):
    rate,fixed=effective_fee(method,total)
    return calculate_totals((SaleLineInput(0,1,total),),0,0,rate,fixed).commission_cents


def preview_payment(parent, sale, amount, commission, received_on, method_name):
    from ..sale_payments import quote
    values = quote(parent.sales.connection, sale, amount, commission)
    pending = values['pending_cents'] + sale['recovery_pending_cents']
    net = sale['total_cents'] - sale['return_credit_cents']
    state = dict(sale, pending_cents=pending, net_total_cents=net, received_cents=net - pending)
    payment = dict(values, id=None, received_on=received_on.isoformat(), method_name=method_name)
    preview_receipt(parent, parent.sales, parent.preferences, state, payment)


class ReceiptDialog(QDialog):
    saved=Signal(int)
    def __init__(self,sale_id,settings,sales,parent=None,*,partial=False,preferences=None):
        from uuid import uuid4
        super().__init__(parent);self.sales=sales;self.sale=sales.get(sale_id);self.request_id=uuid4().hex
        if not sales.permissions()['edit']:raise StorageError('Esta acción está deshabilitada en Configuración → Ventas.')
        if self.sale['cancelled_at'] or not self.sale['collection_pending_cents']:raise StorageError('La venta no tiene saldo por cobrar. Actualiza el listado.')
        title='Registrar abono' if partial else 'Cobrar saldo restante'
        self.setWindowTitle(f'{title} · Venta #{sale_id} — Nimbo');self.setModal(True);self.setStyleSheet(STYLE);self.resize(1040,740)
        root=QVBoxLayout(self);root.setContentsMargins(24,24,24,24)
        header=QHBoxLayout();header.addWidget(note(title,'heading'));header.addWidget(note(f"Venta #{sale_id} · {self.sale['customer_name']}"),1);root.addLayout(header)
        scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setFrameShape(QFrame.NoFrame);root.addWidget(scroll)
        content=QWidget();content.setObjectName('paymentContent');content.setStyleSheet('QWidget#paymentContent {background: #f5f6fb;}');scroll.setWidget(content);columns=QHBoxLayout(content);columns.setContentsMargins(0,16,0,0);columns.setSpacing(24)
        left_widget=QWidget();right_widget=QWidget()
        for panel in (left_widget,right_widget):panel.setMinimumWidth(300);panel.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        left=QVBoxLayout(left_widget);right=QVBoxLayout(right_widget);left.setContentsMargins(0,0,0,0);right.setContentsMargins(0,0,0,0);columns.addWidget(left_widget,3);columns.addWidget(right_widget,2)
        left.addWidget(note('Importe abonado · COP'))
        self.payment_amount=amount(0 if partial else self.sale['collection_pending_cents']);self.payment_amount.setAccessibleName('Importe del abono · COP')
        self.payment_amount.setStyleSheet('font-size: 28px; font-weight: 700; padding: 16px;');self.payment_amount.setMinimumWidth(240);self.payment_amount.setMaximumWidth(16777215)
        if partial:self.payment_amount.clear()
        left.addWidget(self.payment_amount)
        shortcuts=QHBoxLayout();self.all_balance=QPushButton('Todo el saldo · '+format_cop(self.sale['collection_pending_cents']));self.half_balance=QPushButton('Mitad · '+format_cop(max(1,self.sale['collection_pending_cents']//2)))
        shortcuts.addWidget(self.all_balance);shortcuts.addWidget(self.half_balance);left.addLayout(shortcuts)
        self.all_balance.clicked.connect(lambda:self.payment_amount.setText(cents_text(self.sale['collection_pending_cents'])))
        self.half_balance.clicked.connect(lambda:self.payment_amount.setText(cents_text(max(1,self.sale['collection_pending_cents']//2))))
        left.addWidget(note('Es lo que paga el cliente, antes de descontar comisión y retención.'))
        self.receipt_date=date_edit();self.receipt_date.setMinimumDate(QDate.fromString(self.sale['sold_on'],'yyyy-MM-dd'))
        self.account=account_combo(settings,self.sale['destination_account_id'])
        dates=QGridLayout();dates.addWidget(note('Día del pago'),0,0);dates.addWidget(note('Cuenta que recibió'),0,1);dates.addWidget(self.receipt_date,1,0);dates.addWidget(self.account,1,1);left.addLayout(dates)
        left.addWidget(note('Forma de pago de esta cuota'))
        self.method=PaymentMethodCombo(settings,self.sale);self.method.setParent(self);self.method.hide()
        methods=QGridLayout();self.method_group=QButtonGroup(self);self.method_buttons={}
        for index in range(self.method.count()):
            button=QPushButton(self.method.itemText(index));button.setCheckable(True);button.setChecked(index==self.method.currentIndex())
            button.setStyleSheet('QPushButton {padding: 12px 8px;} QPushButton:checked {background: #e3eaff; color: #2348bf; border: 1px solid #3159e8;}')
            self.method_group.addButton(button,index);self.method_buttons[self.method.itemData(index)]=button;methods.addWidget(button,index//4,index%4)
        self.method_group.idClicked.connect(self.method.setCurrentIndex)
        self.method.currentIndexChanged.connect(lambda index:self.method_group.button(index).setChecked(True))
        left.addLayout(methods);left.addWidget(note('No cambia la comisión total de la venta.'));left.addStretch()
        self.adjust=ToggleSwitch('Ajustar comisión total de la venta');self.adjust.setEnabled(not self.sale['payments']);left.addWidget(self.adjust)
        if self.sale['payments']:self.adjust.setToolTip('La comisión total ya quedó fijada con el primer cobro.')
        self.commission=amount(self.sale['commission_cents']);self.commission.setAccessibleName('Comisión total · COP');self.commission.hide();left.addWidget(self.commission)
        def card():
            frame=QFrame();frame.setObjectName('paymentCard');frame.setStyleSheet('QFrame#paymentCard {background: white; border: 1px solid #e1e6f0; border-radius: 16px;}');layout=QVBoxLayout(frame);layout.setContentsMargins(20,20,20,20);layout.setSpacing(14);right.addWidget(frame);return layout
        balance=card();balance.addWidget(note('SALDO POR COBRAR'))
        outstanding=note(format_cop(self.sale['collection_pending_cents']));outstanding.setStyleSheet('font-size: 28px; font-weight: 700; color: #ad4b0d;');balance.addWidget(outstanding)
        self.progress=QWidget();self.progress.setFixedHeight(14);self.progress_layout=QHBoxLayout(self.progress);self.progress_layout.setContentsMargins(0,0,0,0);self.progress_layout.setSpacing(0)
        self.segments=[]
        for color in ('#18ae7b','#3159e8','#e87b28'):
            segment=QFrame();segment.setStyleSheet(f'background: {color}; border: none;');self.progress_layout.addWidget(segment);self.segments.append(segment)
        balance.addWidget(self.progress)
        def value_row(layout,title,color):
            row=QHBoxLayout();label=note(title);label.setStyleSheet(f'color: {color};');value=note('—');value.setStyleSheet(f'color: {color}; font-weight: 600;');value.setAlignment(Qt.AlignRight|Qt.AlignVCenter);row.addWidget(label);row.addWidget(value,1);layout.addLayout(row);return value
        self.collected_value=value_row(balance,'Cobrado','#137844');self.collected_value.setText(format_cop(self.sale['collected_cents']))
        self.abono_value=value_row(balance,'Este abono','#3159e8');self.pending_value=value_row(balance,'Quedará pendiente','#ad4b0d')
        balance.addWidget(note('Total neto de la venta: '+format_cop(self.sale['net_total_cents'])))
        net=card();self.fee_value=value_row(net,'Comisión de esta cuota','#68758c');self.retention_value=value_row(net,'Retención','#68758c');self.deposit_value=value_row(net,'Ingreso a la cuenta','#137844');self.deposit_value.setStyleSheet('color: #137844; font-size: 23px; font-weight: 700;')
        self.summary=note('','saleSummary');self.summary.setParent(self);self.summary.hide()
        self.preview_notice=note('');right.addWidget(self.preview_notice)
        right.addStretch()
        self.error = note('', 'error')
        self.error.hide()
        self.payment_fields = dates
        dates.setColumnStretch(0, 1)
        dates.setColumnStretch(1, 1)
        dates.addWidget(self.error, 2, 1)
        self.account.setAccessibleName('Cuenta que recibió')
        self.method.currentIndexChanged.connect(lambda: clear_field(self.account))
        self.preferences = preferences
        self.payment_pdf = QCheckBox('Generar comprobante de pago · PDF')
        right.addWidget(self.payment_pdf)
        self.preview = QPushButton('Vista previa del comprobante')
        self.preview.setObjectName('secondaryAction')
        self.preview.clicked.connect(lambda: self.persist(preview=True))
        right.addWidget(self.preview)
        self.confirm=QPushButton('Registrar pago');self.confirm.setObjectName('primary');self.confirm.setMinimumHeight(52);self.confirm.clicked.connect(self.persist);right.addWidget(self.confirm)
        cancel=QPushButton('Cancelar');cancel.clicked.connect(self.reject);right.addWidget(cancel)
        self.adjust.toggled.connect(self.update_fee);self.commission.textChanged.connect(self.update_summary);self.payment_amount.textChanged.connect(self.update_summary)
        self.update_summary()
        if partial:self.payment_amount.setFocus()

    def update_fee(self,*_):
        self.commission.setVisible(self.adjust.isChecked());self.update_summary()

    def update_summary(self):
        from ..sale_payments import quote
        for field in (self.payment_amount, self.commission):
            clear_field(field)
        target = self.payment_amount
        try:
            paid = money(self.payment_amount.text())
            commission = None
            if self.adjust.isChecked():
                target = self.commission
                commission = money(self.commission.text())
            values = quote(self.sales.connection, self.sale, paid, commission)
            self.summary.setText(f"Comisión de esta cuota: {format_cop(values['commission_cents'])}\nRetención: {format_cop(values['withholding_cents'])}\nIngreso a la cuenta: {format_cop(values['deposit_cents'])}\nSaldo después del pago: {format_cop(values['pending_cents'])}")
            self.preview_notice.clear()
            if values['undeducted_commission_cents']:
                warning=f"Comisión pendiente en Gastos por la devolución: {format_cop(values['undeducted_commission_cents'])}."
                self.summary.setText(self.summary.text()+'\n'+warning);self.preview_notice.setText(warning)
            for label,key in ((self.abono_value,'amount_cents'),(self.pending_value,'pending_cents'),(self.fee_value,'commission_cents'),(self.retention_value,'withholding_cents'),(self.deposit_value,'deposit_cents')):label.setText(format_cop(values[key]))
            portions=(self.sale['collected_cents'],values['amount_cents'],values['pending_cents'])
            self.confirm.setEnabled(True)
        except (StorageError,ValidationError) as exc:
            message = str(exc) if isinstance(exc, StorageError) else error_text(exc)
            if isinstance(exc, FieldError):
                target = self.commission if exc.field == 'commission' else self.payment_amount
            if not self.payment_amount.text().strip():
                message = 'Indica el importe del abono.'
            elif not target.isHidden() and isinstance(exc, (FieldError, ValidationError)):
                mark_field(target, message)
            self.summary.setText(message);self.preview_notice.setText(message);self.confirm.setEnabled(False)
            for label in (self.abono_value,self.fee_value,self.retention_value,self.deposit_value):label.setText('—')
            self.pending_value.setText(format_cop(self.sale['collection_pending_cents']))
            portions=(self.sale['collected_cents'],0,self.sale['collection_pending_cents'])
        self.preview.setEnabled(self.confirm.isEnabled())
        total=max(1,sum(portions))
        for index,(segment,value) in enumerate(zip(self.segments,portions)):
            segment.setVisible(value>0);self.progress_layout.setStretch(index,max(1,round(value/total*10000)))
        self.progress.setAccessibleName(f"Cobrado: {format_cop(portions[0])}; este abono: {format_cop(portions[1])}; pendiente: {format_cop(portions[2])}")

    def persist(self, *, preview=False):
        issues=[choice(self.account,'la cuenta del cobro'),amount_issue(self.payment_amount,'Importe del abono')]
        if self.adjust.isChecked():issues.append(amount_issue(self.commission,'Comisión total'))
        self.payment_fields.removeWidget(self.error)
        self.payment_fields.addWidget(self.error, 2, 1)
        if not check(self, issues, self.error, clear_message_on_edit=True):
            return
        self.confirm.setEnabled(False)
        try:
            paid = money(self.payment_amount.text())
            day = self.receipt_date.date().toPython()
            commission = money(self.commission.text()) if self.adjust.isChecked() else None
            if preview:
                if self.sales.get(self.sale['id']) != self.sale:
                    raise StorageError('La venta cambió. Vuelve a abrirla para revisar el saldo.')
                preview_payment(self, self.sale, paid, commission, day, self.method.currentText())
                return
            result=self.sales.add_payment(self.sale['id'],paid,day,self.account.currentData(),
                request_id=self.request_id,method_id=self.method.currentData(),expected_sale=self.sale,
                commission_total=commission)
            self.saved.emit(result['id'])
            if self.payment_pdf.isChecked():
                payment = next(p for p in result['payments'] if p['request_id'] == self.request_id)
                export_receipt(self, self.sales, self.preferences, result['id'], payment['id'])
            self.accept()
        except FieldError as exc:
            if exc.field != 'account':
                self.payment_fields.removeWidget(self.error)
                self.payment_fields.addWidget(self.error, 2, 0, 1, 1 if exc.field == 'receipt_date' else 2)
            show_field_error(self, exc, self.error, account=self.account, receipt_date=self.receipt_date,
                             amount=self.payment_amount, commission=self.commission,
                             method=self.method_buttons.get(self.method.currentData()))
        except (StorageError,ValidationError) as exc:self.error.setText(error_text(exc));self.error.show()
        finally:self.confirm.setEnabled(True)
