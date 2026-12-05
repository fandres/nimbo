"""Explicit, dated cancellation; money recovery is a separate action."""
from PySide6.QtWidgets import QDialog,QVBoxLayout,QFormLayout,QPlainTextEdit,QPushButton,QHBoxLayout,QMessageBox
from ..storage import StorageError
from .sales_widgets import note,date_edit
from .style import STYLE,format_cop


class CancelReturnDialog(QDialog):
    def __init__(self,repo,key,parent=None):
        super().__init__(parent);self.repo=repo;self.key=key;self.snapshot=repo.cancellation_preview(key)
        self.setWindowTitle('Anular devolución — Nimbo');self.setStyleSheet(STYLE);self.resize(620,450)
        row=self.snapshot['row'];units=sum(l['quantity'] for l in row['lines'] if l['tracked'] and l['disposition']=='available')
        root=QVBoxLayout(self);root.addWidget(note('Anular devolución','heading'))
        root.addWidget(note(f"Devolución #{key} · Venta #{row['sale_id']}\nSe retirarán {units} unidades del disponible y se conservará el historial."))
        root.addWidget(note('Si esas unidades ya se vendieron o utilizaron, la anulación se bloqueará.'))
        due=self.snapshot['recovery_due_cents']
        root.addWidget(note('Dinero por recuperar: '+format_cop(due)+'\nSe registrará como pendiente. Anular no ingresa dinero a ninguna cuenta.' if due else 'No se genera un ingreso de dinero. Se restablece el saldo de la venta que corresponda.','saleSummary'))
        self.cancelled_on=date_edit();form=QFormLayout();form.addRow('Fecha de anulación',self.cancelled_on);root.addLayout(form)
        self.reason=QPlainTextEdit();self.reason.setPlaceholderText('Motivo de anulación · obligatorio');self.reason.setMaximumHeight(110);root.addWidget(self.reason)
        self.error=note('','error');root.addWidget(self.error)
        footer=QHBoxLayout();close=QPushButton('Volver');close.clicked.connect(self.reject);footer.addWidget(close)
        self.save=QPushButton('Confirmar anulación');self.save.setObjectName('removeAction');footer.addWidget(self.save);root.addLayout(footer)
        self.save.setEnabled(False);self.reason.textChanged.connect(lambda:self.save.setEnabled(bool(self.reason.toPlainText().strip())))
        self.save.clicked.connect(self.persist)
    def persist(self):
        if not self.save.isEnabled():return
        if QMessageBox.question(self,'Anular devolución','¿Confirmar la anulación y conservar el motivo en el historial? El dinero recuperado se registra por separado.',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        self.save.setEnabled(False)
        try:self.repo.cancel(self.key,self.cancelled_on.date().toPython(),self.reason.toPlainText(),expected=self.snapshot);self.accept()
        except StorageError as exc:self.error.setText(str(exc));self.save.setEnabled(True)
