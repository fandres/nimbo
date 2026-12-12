"""Conceptos seleccionables para el registro mensual opcional."""
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QCheckBox,QLineEdit,QComboBox,QPushButton,QScrollArea
from ..monthly_expenses import MonthlyExpenses
from ..expenses_repository import ExpensesRepository
from ..loans_repository import LoansRepository
from ..storage import StorageError
from .sales_widgets import note

class MonthlyExpenseSettings(QWidget):
    changed=Signal()
    def __init__(self,connection,parent=None):
        super().__init__(parent);self.repo=MonthlyExpenses(connection)
        box=QVBoxLayout(self);box.addWidget(note('Gastos del mes','cardTitle'))
        self.enabled=QCheckBox('Activar tabla de gastos del mes');self.enabled.setChecked(self.repo.enabled());box.addWidget(self.enabled)
        box.addWidget(note('Selecciona los conceptos que quieres completar al cierre de cada mes. No se generan gastos automáticamente. Desmarcar un concepto conserva los meses anteriores.'))
        self.list=QWidget();self.list_box=QVBoxLayout(self.list);scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(self.list);box.addWidget(scroll,1)
        self.name=QLineEdit();self.name.setPlaceholderText('Nuevo concepto habitual')
        self.source=QComboBox();self.source.addItem('Selecciona categoría o préstamo',None)
        self.refresh_sources()
        row=QHBoxLayout();row.addWidget(self.name,1);row.addWidget(self.source,1);self.add=QPushButton('Agregar concepto');row.addWidget(self.add);box.addLayout(row)
        box.addWidget(note('Para cuotas bancarias selecciona un préstamo: la tabla separará capital e intereses. Puedes crearlo primero en Gastos → Préstamos.'))
        self.error=note('','error');box.addWidget(self.error)
        self.enabled.toggled.connect(self.set_enabled);self.add.clicked.connect(self.add_template);self.reload()
    def refresh_sources(self):
        selected=self.source.currentData();self.source.clear();self.source.addItem('Selecciona categoría o préstamo',None)
        for c in ExpensesRepository(self.repo.connection).categories():self.source.addItem('Gasto · '+c['name'],'expense:'+str(c['id']))
        for loan in LoansRepository(self.repo.connection).list_loans():self.source.addItem('Préstamo · '+loan['name'],'loan:'+str(loan['id']))
        self.source.setCurrentIndex(max(0,self.source.findData(selected)))
    def showEvent(self,event):
        super().showEvent(event);self.refresh_sources();self.reload()
    def reload(self):
        while self.list_box.count():
            item=self.list_box.takeAt(0)
            if item.widget():item.widget().deleteLater()
        categories={c['id']:c['name'] for c in ExpensesRepository(self.repo.connection).categories(True)}
        for t in self.repo.templates():
            label=t['name']+' · '+('Cuota de préstamo' if t['loan_id'] else categories.get(t['category_id'],''))
            check=QCheckBox(label);check.setChecked(bool(t['enabled']));self.list_box.addWidget(check)
            check.toggled.connect(lambda value,key=t['id']:self.select(key,value))
        self.list_box.addStretch()
    def set_enabled(self,value):
        try:self.repo.set_enabled(value);self.reload();self.refresh_sources();self.changed.emit();self.error.clear()
        except StorageError as exc:
            self.error.setText(str(exc));self.enabled.blockSignals(True);self.enabled.setChecked(self.repo.enabled());self.enabled.blockSignals(False)
    def select(self,key,value):
        try:self.repo.select_template(key,value);self.changed.emit();self.error.clear()
        except StorageError as exc:self.error.setText(str(exc));self.reload()
    def add_template(self):
        try:
            source=self.source.currentData()
            if not source:raise StorageError('Selecciona una categoría o préstamo.')
            kind,key=source.split(':');self.repo.add_template(self.name.text(),**{'loan_id' if kind=='loan' else 'category_id':int(key)})
            self.name.clear();self.reload();self.changed.emit();self.error.clear()
        except StorageError as exc:self.error.setText(str(exc))
