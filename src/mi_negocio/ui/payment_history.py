"""Read-only collection ledger with explicit correction of the latest entry."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QTableWidget,QTableWidgetItem,QHeaderView,QPushButton,QInputDialog,QMessageBox
from .sales_widgets import note
from .customer_receipt import export_receipt
from .selection import selected_row
from .style import STYLE,format_cop
from ..storage import StorageError


class PaymentHistoryDialog(QDialog):
    saved=Signal(int)
    def __init__(self,sale_id,sales,parent=None,*,preferences=None):
        super().__init__(parent);self.sale_id=sale_id;self.sales=sales
        self.setWindowTitle(f'Cobros y abonos · Venta #{sale_id}');self.setStyleSheet(STYLE);self.resize(990,470)
        root=QVBoxLayout(self);self.summary=note('','cardTitle');root.addWidget(self.summary)
        root.addWidget(note('Anular un registro corrige un error de captura y conserva el historial. No registra una devolución de dinero al cliente.'))
        self.table=QTableWidget(0,8);self.table.setHorizontalHeaderLabels(['Fecha','Cuenta','Forma de pago','Abono','Comisión','Retención','Ingreso neto','Estado'])
        self.table.setSelectionBehavior(QTableWidget.SelectRows);self.table.setSelectionMode(QTableWidget.SingleSelection);self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents);self.table.horizontalHeader().setStretchLastSection(True);root.addWidget(self.table,1)
        self.error=note('','error');root.addWidget(self.error)
        footer=QHBoxLayout();self.correct=QPushButton('Anular registro de abono');footer.addWidget(self.correct);footer.addStretch();close=QPushButton('Cerrar');footer.addWidget(close);root.addLayout(footer)
        self.preferences = preferences
        self.pdf = QPushButton('Comprobante de pago · PDF')
        footer.insertWidget(0, self.pdf)
        self.pdf.clicked.connect(self.export_selected)
        close.clicked.connect(self.accept);self.correct.clicked.connect(self.cancel_payment);self.table.itemSelectionChanged.connect(self.update_actions);self.refresh()

    def export_selected(self):
        i = selected_row(self.table)
        if self.pdf.isEnabled() and 0 <= i < len(self.rows):
            export_receipt(self, self.sales, self.preferences, self.sale_id, self.rows[i]['id'])

    def refresh(self):
        sale=self.sales.get(self.sale_id);self.sale=sale;self.rows=self.sales.payment_history(self.sale_id)
        self.summary.setText(f"Cobrado: {format_cop(sale['collected_cents'])} · Por cobrar: {format_cop(sale['collection_pending_cents'])} · Por recuperar: {format_cop(sale['recovery_pending_cents'])}")
        self.table.setRowCount(len(self.rows))
        for i,r in enumerate(self.rows):
            values=[r['received_on'],r['account_name'],r['method_name'],format_cop(r['amount_cents']),format_cop(r['commission_cents']),format_cop(r['withholding_cents']),format_cop(r['amount_cents']-r['commission_cents']-r['withholding_cents']),'Anulado: '+r['cancellation_reason'] if r['cancelled_at'] else 'Registrado']
            for j,v in enumerate(values):self.table.setItem(i,j,QTableWidgetItem(v))
        self.table.resizeRowsToContents();self.update_actions()

    def update_actions(self):
        i=selected_row(self.table);row=self.rows[i] if 0<=i<len(self.rows) else None
        self.pdf.setEnabled(bool(row and not row['cancelled_at'] and not self.sale['cancelled_at']))
        latest=max((r['id'] for r in self.rows if not r['cancelled_at']),default=None)
        returns=self.sales.connection.execute('SELECT 1 FROM customer_returns WHERE sale_id=?',(self.sale_id,)).fetchone()
        self.correct.setEnabled(bool(row and row['id']==latest and not self.sale['cancelled_at'] and not returns and self.sales.permissions()['edit']))
        self.correct.setToolTip('Solo se corrige el último abono vigente, sin devoluciones vinculadas. Los anteriores se conservan en orden.')

    def cancel_payment(self):
        i=selected_row(self.table)
        if not self.correct.isEnabled() or not 0<=i<len(self.rows):return
        reason,ok=QInputDialog.getText(self,'Corregir abono','Motivo de la corrección:')
        if not ok:return
        if QMessageBox.question(self,'Anular registro','Se retirará este registro de los saldos y se conservará en el historial. ¿Continuar?',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        try:
            self.sales.cancel_payment(self.rows[i]['id'],reason);self.refresh();self.saved.emit(self.sale_id)
        except StorageError as exc:self.error.setText(str(exc))
