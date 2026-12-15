"""Clientes y proveedores con ficha compartida e historial de operaciones."""
from datetime import date
from PySide6.QtGui import QPixmap
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLineEdit,
    QCheckBox,QPushButton,QTableWidget,QTableWidgetItem,QHeaderView,QTabBar,
    QMessageBox,QSplitter,QAbstractItemView)
from ..backup_archive import BackupError
from ..contacts import ContactsRepository,FIELDS
from ..storage import StorageError, operation
from .sales_widgets import note
from .customer_statement import build_statement
from .business_settings import ReceiptDesignDialog
from .customer_receipt import receipt_options
from .document_design import business_logo
from .pdf_preview import preview_pdf
from .preferences import DisplayPreferences
from .style import format_cop


class ContactsPage(QWidget):
    open_sale=Signal(int)
    open_purchase=Signal(int)
    changed=Signal()

    def __init__(self,connection,parent=None,preferences=None):
        super().__init__(parent)
        self.preferences = preferences or DisplayPreferences()
        self.repository=ContactsRepository(connection);self.current=None;self.rows=[];self.operations=[]
        box=QVBoxLayout(self);box.setContentsMargins(24,18,24,18)
        box.addWidget(note('Contactos','heading'))
        box.addWidget(note('Clientes y proveedores · editar una ficha no modifica los datos de operaciones anteriores.'))
        self.tabs=QTabBar();self.tabs.addTab('Clientes');self.tabs.addTab('Proveedores');box.addWidget(self.tabs)
        controls=QHBoxLayout()
        self.search=QLineEdit();self.search.setPlaceholderText('Buscar nombre, alias, documento o celular');self.search.setClearButtonEnabled(True)
        self.archived=QCheckBox('Mostrar archivados')
        new=QPushButton('+ Nuevo contacto');new.setObjectName('primary');new.clicked.connect(self.new_contact)
        self.design = QPushButton('Personalizar PDF')
        self.design.setToolTip('Personaliza el estado de cuenta y el diseño compartido con los comprobantes.')
        self.design.clicked.connect(self.edit_statement_design)
        self.tabs.currentChanged.connect(lambda index: self.design.setVisible(index == 0))
        controls.addWidget(self.search,1);controls.addWidget(self.archived)
        controls.addWidget(self.design);controls.addWidget(new);box.addLayout(controls)
        splitter=QSplitter(Qt.Horizontal);box.addWidget(splitter,1)
        self.table=QTableWidget(0,4);self.table.setHorizontalHeaderLabels(['Nombre / alias','Documento','Celular','Estado'])
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
        self.table.verticalHeader().hide();self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows);self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        splitter.addWidget(self.table)
        form_widget=QWidget();form_box=QVBoxLayout(form_widget);form=QFormLayout();self.fields={}
        for key,label in zip(FIELDS,('Nombre *','Documento','Correo','Celular','Alias','Notas')):
            edit=QLineEdit();edit.setMaxLength(2000);self.fields[key]=edit;form.addRow(label,edit)
        form_box.addLayout(form)
        roles=QHBoxLayout();self.customer=QCheckBox('Cliente');self.supplier=QCheckBox('Proveedor');self.active=QCheckBox('Activo')
        for check in (self.customer,self.supplier,self.active):roles.addWidget(check)
        form_box.addLayout(roles)
        save=QPushButton('Guardar contacto');save.setObjectName('primary');save.clicked.connect(self.persist);form_box.addWidget(save)
        self.status=note('');form_box.addWidget(self.status)
        header = QHBoxLayout()
        self.summary = note('Historial')
        header.addWidget(self.summary, 1)
        self.statement = QPushButton('Estado de cuenta · PDF')
        self.statement.setToolTip('Revisa las ventas con saldo pendiente del cliente y guarda el PDF.')
        self.statement.clicked.connect(self.export_statement)
        header.addWidget(self.statement)
        form_box.addLayout(header)
        self.history=QTableWidget(0,4);self.history.setHorizontalHeaderLabels(['Fecha','Operación','Total','Estado'])
        self.history.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
        self.history.verticalHeader().hide();self.history.verticalHeader().setDefaultSectionSize(44)
        for column in (0,2,3):self.history.horizontalHeader().setSectionResizeMode(column,QHeaderView.ResizeToContents)
        self.history.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.history.setToolTip('Doble clic para abrir la operación')
        form_box.addWidget(self.history,1);splitter.addWidget(form_widget);splitter.setSizes([550,450])
        self.tabs.currentChanged.connect(self.refresh);self.search.textChanged.connect(self.refresh);self.archived.toggled.connect(self.refresh)
        self.table.currentCellChanged.connect(lambda *_:self.select())
        self.history.cellDoubleClicked.connect(self.open_operation)
        self.new_contact();self.refresh()

    def refresh(self,*args):
        try:
            self.rows=self.repository.list('customer' if self.tabs.currentIndex()==0 else 'supplier',self.search.text(),self.archived.isChecked())
            self.table.blockSignals(True);self.table.setRowCount(len(self.rows))
            for i,r in enumerate(self.rows):
                for j,text in enumerate((r['name']+(' · '+r['alias'] if r['alias'] else ''),r['identification'],r['phone'],'Activo' if r['active'] else 'Archivado')):
                    item=QTableWidgetItem(text);item.setToolTip(text);self.table.setItem(i,j,item)
            self.table.clearSelection();self.table.setCurrentCell(-1,-1)
            if self.current:
                for i, row in enumerate(self.rows):
                    if row['id'] == self.current['id']:
                        self.table.setCurrentCell(i, 0)
                        break
            self.table.blockSignals(False)
            if self.current:self.show_history()
        except StorageError as exc:self.status.setText(str(exc))

    def edit_statement_design(self):
        connection = self.repository.connection
        try:
            logo = QPixmap.fromImage(business_logo(connection, self.preferences))
            dialog = ReceiptDesignDialog(self.preferences, connection, logo, self)
        except (StorageError, BackupError) as exc:
            self.status.setText(str(exc))
            return
        dialog.statement_message.setFocus()
        if dialog.exec():
            self.status.setText('Diseño del estado de cuenta y los comprobantes guardado.')
        dialog.deleteLater()

    def statement_html(self, logo=None, *, today=None):
        with operation(self.repository.connection):
            customer = self.repository.get(self.current['id'])
            sales, _ = self.repository.history(customer['id'])
        contact, _ = self.preferences.receipt_text()
        return build_statement(self.preferences.business_name(), customer, sales, today or date.today(),
                               logo=logo, contact=contact, message=self.preferences.statement_message())

    def export_statement(self):
        if not self.statement.isEnabled():
            return
        self.status.clear()
        try:
            today = date.today()
            filename = f"Estado-cliente-{self.current['id']}-{today}.pdf"
            options = receipt_options(self.repository.connection, self.preferences)
            html = self.statement_html(options['logo'], today=today)
            path = preview_pdf(self, 'Estado de cuenta', filename, html, **options)
            if path:
                self.status.setText('Estado de cuenta guardado en ' + path)
        except (OSError, ValueError, RuntimeError, StorageError, BackupError) as exc:
            self.status.setText('No se pudo exportar el estado de cuenta. ' + str(exc))

    def new_contact(self):
        self.statement.setEnabled(False)
        self.current=None
        for edit in self.fields.values():edit.clear()
        self.customer.setChecked(self.tabs.currentIndex()==0);self.supplier.setChecked(self.tabs.currentIndex()==1)
        self.active.setChecked(True);self.status.clear();self.history.setRowCount(0);self.operations=[];self.summary.setText('Nuevo contacto')
        self.fields['name'].setFocus()

    def select(self):
        row=self.table.currentRow()
        if row<0 or row>=len(self.rows):return
        self.current=self.repository.get(self.rows[row]['id'])
        for key,edit in self.fields.items():edit.setText(self.current[key])
        for key in ('customer','supplier','active'):getattr(self,key).setChecked(bool(self.current[key]))
        self.status.clear();self.show_history()

    def show_history(self):
        selected = self.table.currentRow()
        self.statement.setEnabled(bool(self.current['customer']) and self.tabs.currentIndex() == 0
                                  and 0 <= selected < len(self.rows)
                                  and self.rows[selected]['id'] == self.current['id'])
        sales,purchases=self.repository.history(self.current['id'])
        pending=sum(s['pending_cents'] for s in sales if not s['cancelled_at'])
        self.summary.setText(f'{len(sales)} ventas · {len(purchases)} compras · Por cobrar: {format_cop(pending)}')
        self.operations=[('sale',s,s['sold_on']) for s in sales]+[('purchase',p,p['purchased_on']) for p in purchases]
        self.operations.sort(key=lambda row:row[2],reverse=True)
        self.history.setRowCount(len(self.operations))
        for i,(kind,row,day) in enumerate(self.operations):
            total=row['total_cents'] if kind=='sale' else row['totals']['total_cents']
            state='Anulada' if row['cancelled_at'] else ('Por recuperar' if row.get('recovery_pending_cents') else 'Saldada por devolución' if row.get('settled_by_return') else 'Recibido parcialmente' if row.get('partial') else 'Recibido' if row['received'] else 'Por cobrar') if kind=='sale' else 'Compra registrada'
            for j,text in enumerate((day,('Venta' if kind=='sale' else 'Compra')+f" #{row['id']}",format_cop(total),state)):
                item=QTableWidgetItem(text);item.setToolTip(text);self.history.setItem(i,j,item)
                if state in ('Por cobrar','Por recuperar'):
                    from PySide6.QtGui import QColor
                    item.setBackground(QColor('#fff3df'))

    def persist(self):
        data={key:edit.text() for key,edit in self.fields.items()}
        data.update({key:getattr(self,key).isChecked() for key in ('customer','supplier','active')})
        try:
            matches=self.repository.duplicates(data,self.current['id'] if self.current else None)
            if matches and QMessageBox.question(self,'Posible duplicado',
                    'Ya existen contactos con ese nombre o documento:\n'+ '\n'.join(r['name']+' · '+(r['identification'] or 'Sin documento') for r in matches[:5])+
                    '\n¿Guardar de todos modos?',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
            self.current=self.repository.save(data,self.current['id'] if self.current else None,self.current['revision'] if self.current else None)
            self.refresh();self.show_history();self.status.setText('Contacto guardado.');self.changed.emit()
        except StorageError as exc:self.status.setText(str(exc));self.fields['name'].setFocus()

    def open_operation(self,row,column):
        if 0<=row<len(self.operations):
            kind,operation,_=self.operations[row]
            (self.open_sale if kind=='sale' else self.open_purchase).emit(operation['id'])
