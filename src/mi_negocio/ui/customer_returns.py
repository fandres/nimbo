"""Commercial return policy, per-sale returns and independent refund confirmation."""
from uuid import uuid4
from html import escape
from PySide6.QtCore import Qt, QDate, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget,QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QPushButton,
    QSpinBox,QDoubleSpinBox,QTableWidget,QTableWidgetItem,QHeaderView,QComboBox,QPlainTextEdit,
    QMessageBox,QFileDialog)
from ..customer_returns import CustomerReturnsRepository, PendingRecoveryError
from ..settings_repository import SettingsRepository
from ..storage import StorageError
from .sales_widgets import note,date_edit,account_combo
from .style import STYLE,format_cop
from .selection import selected_row
from .numeric_spinbox import NumericSpinBox


class ReturnSettings(QWidget):
    changed=Signal()
    def __init__(self,connection,parent=None):
        super().__init__(parent);self.repo=CustomerReturnsRepository(connection)
        root=QVBoxLayout(self);root.setContentsMargins(0,0,0,0)
        root.addWidget(note('Devoluciones de clientes','cardTitle'))
        form=QHBoxLayout();self.days=NumericSpinBox();self.days.setRange(1,3650);self.days.setSuffix(' días desde la venta')
        self.percent=QDoubleSpinBox();self.percent.setRange(0,100);self.percent.setDecimals(2);self.percent.setSuffix(' %')
        policy=self.repo.policy();self.days.setValue(policy['days']);self.percent.setValue(float(policy['percent']))
        for label, field in (('Plazo para aceptar', self.days), ('Porcentaje a devolver', self.percent)):
            column = QVBoxLayout()
            field.setAccessibleName(label)
            column.addWidget(note(label))
            column.addWidget(field)
            form.addLayout(column, 1)
        root.addLayout(form)
        root.addWidget(note('Solo se aplica a las ventas nuevas. No incluye envío, comisiones ni ajustes de retención. No emite notas crédito fiscales.'))
        footer = QHBoxLayout()
        self.error = note('')
        footer.addWidget(self.error, 1)
        save = QPushButton('Guardar política de devoluciones')
        save.setObjectName('primary')
        footer.addWidget(save)
        root.addLayout(footer)
        save.clicked.connect(self.persist)
    def persist(self):
        try:
            self.repo.set_policy(self.days.value(),f'{self.percent.value():.2f}')
            self.error.setText('Política guardada para nuevas ventas.');self.changed.emit()
        except StorageError as exc:self.error.setText(str(exc))


class ReturnDialog(QDialog):
    saved=Signal(int)
    recovery_changed=Signal()
    def __init__(self,repo,sale_id,parent=None):
        super().__init__(parent);self.repo=repo;self.sale_id=sale_id;self.snapshot=repo.preview(sale_id);self.request_id=uuid4().hex
        self.setWindowTitle(f'Devolución · Venta #{sale_id} — Nimbo');self.setStyleSheet(STYLE);self.resize(900,650)
        root=QVBoxLayout(self);root.addWidget(note('Registrar devolución','heading'))
        p=self.snapshot
        root.addWidget(note(f"Venta #{sale_id} · {p['sale']['customer_name']}\nPlazo: {p['days']} días · Hasta {QDate.fromString(p['deadline'],'yyyy-MM-dd').toString('dd/MM/yyyy')} · Reembolso: {p['percent']} %"))
        self.returned_on=date_edit();form=QFormLayout();form.addRow('Fecha de devolución',self.returned_on);root.addLayout(form)
        root.addWidget(note('Indica las unidades que recibes. “Dañado / no disponible” no aumenta el stock vendible.'))
        self.table=QTableWidget(0,4);self.table.setHorizontalHeaderLabels(['Producto','Puede devolver','Cantidad','Destino'])
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
        for col,width in [(1,125),(2,110),(3,230)]:self.table.setColumnWidth(col,width)
        self.table.verticalHeader().hide();self.table.verticalHeader().setDefaultSectionSize(48);self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.controls=[]
        for line in p['lines']:
            if line['kind']!='product' or line['remaining']<=0:continue
            row=self.table.rowCount();self.table.insertRow(row)
            for col,text in [(0,line['code']+' · '+line['name']),(1,str(line['remaining']))]:
                item=QTableWidgetItem(text);item.setToolTip(text);self.table.setItem(row,col,item)
            qty=NumericSpinBox();qty.setRange(0,line['remaining']);qty.setAccessibleName('Cantidad a devolver de '+line['name'])
            target=QComboBox();target.addItem('Disponible para vender','available');target.addItem('Dañado / no disponible','damaged')
            self.table.setCellWidget(row,2,qty);self.table.setCellWidget(row,3,target);self.controls.append((line,qty,target))
            qty.valueChanged.connect(self.update_quote);target.currentIndexChanged.connect(self.update_quote)
        root.addWidget(self.table,1)
        self.reason=QPlainTextEdit();self.reason.setPlaceholderText('Motivo de la devolución · obligatorio');self.reason.setMaximumHeight(75);root.addWidget(self.reason)
        self.summary=note('','saleSummary');root.addWidget(self.summary);self.error=note('','error');root.addWidget(self.error)
        self.review_recovery=QPushButton('Ver dinero por recuperar')
        self.review_recovery.clicked.connect(self.open_recovery)
        root.addWidget(self.review_recovery)
        root.addWidget(note('Se conserva la venta original. El reembolso se confirma después con fecha y cuenta. No se devuelven automáticamente envío, comisiones ni retenciones.'))
        footer=QHBoxLayout();close=QPushButton('Cancelar');close.clicked.connect(self.reject);footer.addWidget(close)
        self.save=QPushButton('Registrar devolución');self.save.setObjectName('primary');self.save.clicked.connect(self.persist);footer.addWidget(self.save);root.addLayout(footer)
        self.reason.textChanged.connect(self.update_quote);self.returned_on.dateChanged.connect(self.update_quote);self.update_quote()
    def selections(self):return [(l['id'],q.value(),d.currentData()) for l,q,d in self.controls if q.value()>0]
    def open_recovery(self):
        dialog=ReturnsDialog(self.repo,self,sale_id=self.sale_id)
        dialog.filter.setCurrentIndex(dialog.filter.findData('recovery'))
        dialog.filter.setEnabled(False)
        if dialog.rows:
            dialog.table.selectRow(0)
        dialog.changed.connect(self.recovery_changed)
        dialog.exec()
        try:
            current=self.repo.preview(self.sale_id)
            if current['lines'] != self.snapshot['lines'] or current['sale'] != self.snapshot['sale']:
                raise StorageError('La venta cambió. Cierra y abre la devolución para revisar los datos.')
            self.snapshot=current
            self.update_quote()
        except StorageError as exc:
            self.error.setText(str(exc))

    def update_quote(self,*_):
        if not hasattr(self,'save'):return
        self.review_recovery.hide()
        self.save.setEnabled(False);self.error.setText('')
        try:
            quote=self.repo.quote(self.sale_id,self.selections(),self.returned_on.date().toPython())
            discount=quote['credit_cents']-quote['refund_cents']
            self.summary.setText(f"Valor de los productos: {format_cop(quote['gross_cents'])}\nDescuento del saldo por cobrar: {format_cop(discount)}\nA reembolsar: {format_cop(quote['refund_cents'])}\nParte no reembolsada: {format_cop(quote['gross_cents']-quote['credit_cents'])}")
            self.save.setEnabled(bool(self.reason.toPlainText().strip()))
        except StorageError as exc:
            self.summary.setText(str(exc))
            self.review_recovery.setVisible(isinstance(exc,PendingRecoveryError))
    def persist(self):
        if not self.save.isEnabled():return
        try:
            quote=self.repo.quote(self.sale_id,self.selections(),self.returned_on.date().toPython())
            answer=QMessageBox.question(self,'Confirmar devolución',self.summary.text()+'\n\n¿Registrar esta devolución? Se conservará en el historial. Para corregirla después, deberás anularla con un motivo.',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
            if answer!=QMessageBox.Yes:return
            self.save.setEnabled(False)
            row=self.repo.create(self.sale_id,self.selections(),self.returned_on.date().toPython(),self.reason.toPlainText(),request_id=self.request_id,expected=self.snapshot)
            self.saved.emit(row['id']);self.accept()
        except PendingRecoveryError:
            self.update_quote()
        except StorageError as exc:self.error.setText(str(exc));self.save.setEnabled(True)


class RefundDialog(QDialog):
    def __init__(self,repo,key,parent=None,*,recovery=False):
        super().__init__(parent);self.repo=repo;self.key=key;self.recovery=recovery;row=repo.get(key)
        self.setWindowTitle(('Recuperar dinero' if recovery else 'Confirmar reembolso')+' — Nimbo');self.setStyleSheet(STYLE);self.resize(520,330)
        root=QVBoxLayout(self);root.addWidget(note('Registrar dinero recuperado' if recovery else 'Confirmar reembolso','heading'))
        root.addWidget(note(f"Devolución #{key} · Venta #{row['sale_id']}\n{'Dinero por recuperar' if recovery else 'Dinero a devolver'}: {format_cop(row['recovery_due_cents'] if recovery else row['refund_cents'])}"))
        self.paid_on=date_edit();self.paid_on.setMinimumDate(QDate.fromString(row['cancelled_on'] if recovery else row['returned_on'],'yyyy-MM-dd'))
        self.account=account_combo(SettingsRepository(repo.connection));form=QFormLayout();form.addRow('Día de recuperación' if recovery else 'Día del reembolso',self.paid_on);form.addRow('Cuenta que recibió' if recovery else 'Cuenta de salida',self.account);root.addLayout(form)
        self.error=note('','error');root.addWidget(self.error)
        self.save=QPushButton('Confirmar dinero recuperado' if recovery else 'Confirmar dinero devuelto');self.save.setObjectName('primary');self.save.clicked.connect(self.persist);root.addWidget(self.save)
    def persist(self):
        if self.account.currentData() is None:self.error.setText('Selecciona la cuenta.');self.account.setFocus();return
        if QMessageBox.question(self,'Recuperar dinero' if self.recovery else 'Confirmar reembolso','¿Ya recibiste este dinero en la cuenta seleccionada?' if self.recovery else '¿Ya devolviste este dinero desde la cuenta seleccionada?',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        try:
            action=self.repo.recover if self.recovery else self.repo.refund
            action(self.key,self.paid_on.date().toPython(),self.account.currentData());self.accept()
        except StorageError as exc:self.error.setText(str(exc))


def return_state(r):
    if r['cancelled_at']:
        state='Anulada el '+r['cancelled_on']+' · '+r['cancellation_reason']
        if r['recovered_on']:return state+'\nRecuperado '+format_cop(r['recovery_due_cents'])+' el '+r['recovered_on']+' · '+r['recovery_account_name']
        if r['recovery_due_cents']:return state+'\nPor recuperar: '+format_cop(r['recovery_due_cents'])
        return state
    return 'Reembolsado el '+r['refunded_on']+' · '+r['account_name'] if r['refunded_on'] else 'Reembolso pendiente' if r['refund_cents'] else 'Ajuste del cobro / sin reembolso'


def return_report(rows):
    body=[]
    for r in rows:
        products='<br>'.join(escape(f"{l['quantity']} × {l['code']} · {l['name']} · "+('Disponible' if l['disposition']=='available' else 'Dañado / no disponible')) for l in r['lines'])
        state=escape(return_state(r)).replace('\n','<br>')
        if r['cancelled_at'] and r['refunded_on']:state+='<br>Reembolso original: '+escape(r['refunded_on']+' · '+r['account_name'])
        body.append('<tr>'+''.join('<td>'+v+'</td>' for v in [escape(r['returned_on']),f"#{r['id']} · Venta #{r['sale_id']}",products,escape(r['reason']),format_cop(r['credit_cents']),format_cop(r['vat_cents']),state])+'</tr>')
    return '<html><body><h1>Nimbo · Devoluciones de clientes</h1><p>Importes de gestión; IVA proporcional incluido en el ajuste. No sustituye una nota crédito fiscal.</p><table width="100%" cellpadding="6"><tr><th>Fecha</th><th>Referencia</th><th>Productos</th><th>Motivo</th><th>Ajuste</th><th>IVA del ajuste</th><th>Reembolso</th></tr>'+''.join(body)+'</table></body></html>'


class ReturnsDialog(QDialog):
    changed=Signal()
    def __init__(self,repo,parent=None,sale_id=None):
        super().__init__(parent);self.repo=repo;self.sale_id=sale_id
        self.setWindowTitle('Devoluciones de clientes — Nimbo');self.setStyleSheet(STYLE);self.resize(1050,630)
        root=QVBoxLayout(self);root.addWidget(note('Devoluciones de clientes','heading'))
        self.filter=QComboBox();self.filter.addItem('Todas las devoluciones',False);self.filter.addItem('Reembolsos pendientes',True);self.filter.addItem('Dinero por recuperar','recovery');self.filter.addItem('Anuladas','cancelled');root.addWidget(self.filter)
        self.table=QTableWidget(0,6);self.table.setHorizontalHeaderLabels(['Fecha','Venta / devolución','Productos','Ajuste · COP','Reembolso','Estado'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);self.table.verticalHeader().hide();self.table.verticalHeader().setDefaultSectionSize(68)
        self.table.setSelectionBehavior(QTableWidget.SelectRows);self.table.setSelectionMode(QTableWidget.SingleSelection);self.table.setEditTriggers(QTableWidget.NoEditTriggers);root.addWidget(self.table,1)
        self.summary=note('');root.addWidget(self.summary);self.error=note('','error');root.addWidget(self.error)
        footer=QHBoxLayout();self.refund_button=QPushButton('Confirmar reembolso');self.refund_button.setObjectName('primary');footer.addWidget(self.refund_button)
        self.cancel_button=QPushButton('Anular devolución');self.cancel_button.setObjectName('removeAction');footer.addWidget(self.cancel_button);self.cancel_button.clicked.connect(self.cancel_return)
        self.recover_button=QPushButton('Registrar recuperación');footer.addWidget(self.recover_button);self.recover_button.clicked.connect(self.recover)
        export=QPushButton('Exportar PDF');footer.addWidget(export);export.clicked.connect(self.export_pdf)
        close=QPushButton('Cerrar');footer.addWidget(close);close.clicked.connect(self.accept);root.addLayout(footer)
        self.refund_button.clicked.connect(self.refund);self.table.itemSelectionChanged.connect(self.actions);self.filter.currentIndexChanged.connect(self.refresh);self.refresh()
    def refresh(self):
        mode=self.filter.currentData()
        records=self.repo.list(self.sale_id)
        self.recoveries={r['sale_id'] for r in records if r['recovery_due_cents'] and not r['recovered_on']}
        self.rows=[r for r in records if (mode is False or mode is True and not r['cancelled_at'] and r['refund_cents'] and not r['refunded_on'] or mode=='recovery' and r['recovery_due_cents'] and not r['recovered_on'] or mode=='cancelled' and r['cancelled_at'])]
        self.table.setRowCount(len(self.rows))
        for i,r in enumerate(self.rows):
            state=return_state(r)
            values=[r['returned_on'],f"Venta #{r['sale_id']} · Dev. #{r['id']}",'; '.join(f"{l['quantity']} × {l['name']}" for l in r['lines']),format_cop(r['credit_cents']),format_cop(r['refund_cents'])+('\n'+r['refunded_on']+' · '+r['account_name'] if r['refunded_on'] else ''),state]
            for j,value in enumerate(values):
                item=QTableWidgetItem(value);item.setToolTip(value+'\n'+r['reason']+'\n'+(r['cancellation_reason'] or ''));self.table.setItem(i,j,item)
                if r['cancelled_at']:item.setBackground(QColor('#fff3df') if r['recovery_due_cents'] and not r['recovered_on'] else QColor('#edf0f5'))
                elif r['refund_cents'] and not r['refunded_on']:item.setBackground(QColor('#fff3df'))
        self.table.resizeRowsToContents()
        pending=sum(r['refund_cents'] for r in self.rows if not r['refunded_on'] and not r['cancelled_at'])
        recovery=sum(r['recovery_due_cents'] for r in self.rows if not r['recovered_on'])
        self.summary.setText(f'{len(self.rows)} devoluciones · Reembolsos pendientes: {format_cop(pending)} · Por recuperar: {format_cop(recovery)}');self.actions()
    def actions(self):
        index=selected_row(self.table);row=self.rows[index] if 0<=index<len(self.rows) else None
        pending=bool(row and not row['cancelled_at'] and row['refund_cents'] and not row['refunded_on'])
        blocked=pending and row['sale_id'] in self.recoveries
        self.refund_button.setEnabled(pending and not blocked)
        self.refund_button.setToolTip('Revisa el filtro «Dinero por recuperar» para esta venta.' if blocked else '')
        self.cancel_button.setEnabled(bool(row and not row['cancelled_at']))
        self.recover_button.setEnabled(bool(row and row['cancelled_at'] and row['recovery_due_cents'] and not row['recovered_on']))
    def refund(self):
        index=selected_row(self.table)
        if index<0 or not self.refund_button.isEnabled():return
        if RefundDialog(self.repo,self.rows[index]['id'],self).exec():self.refresh();self.changed.emit()
    def cancel_return(self):
        index=selected_row(self.table)
        if index<0 or not self.cancel_button.isEnabled():return
        from .return_corrections import CancelReturnDialog
        if CancelReturnDialog(self.repo,self.rows[index]['id'],self).exec():self.refresh();self.changed.emit()
    def recover(self):
        index=selected_row(self.table)
        if index<0 or not self.recover_button.isEnabled():return
        if RefundDialog(self.repo,self.rows[index]['id'],self,recovery=True).exec():self.refresh();self.changed.emit()
    def export_pdf(self):
        path,_=QFileDialog.getSaveFileName(self,'Exportar devoluciones','devoluciones.pdf','PDF (*.pdf)')
        if not path:return
        from .money_report import write_money_pdf
        try:write_money_pdf(path,return_report(self.rows),title='Nimbo · Devoluciones');self.error.setText('PDF exportado.')
        except (OSError,RuntimeError) as exc:self.error.setText(str(exc))
