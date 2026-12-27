from .selection import selected_row
from .style import DISABLED_BUTTON_STYLE
"""Spreadsheet-like entry, with durable incomplete rows."""
import csv
import io
from datetime import date
from PySide6.QtCore import Qt, Signal, QSignalBlocker
from PySide6.QtGui import QColor, QKeySequence
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QPushButton,QTableWidget,
    QTableWidgetItem,QHeaderView,QApplication,QMessageBox,QStyledItemDelegate,QComboBox,QCompleter,QWidget)
from ..quick_entries import QuickEntriesRepository, day
from ..settings_repository import SettingsRepository
from ..expenses_repository import ExpensesRepository
from ..storage import StorageError
from .preferences import DisplayPreferences
from .sales_widgets import AmountEdit, note
from .amount_format import grouped
from .icons import icon

SALES=[('date','Fecha'),('customer','Cliente'),('product','Producto / código'),('quantity','Cant.'),('amount','Precio/u · COP'),('method','Forma de pago'),('account','Cuenta destino'),('paid','Cobrado'),('paid_on','Fecha de cobro'),('invoice','Factura'),('vat','IVA'),('rate','IVA %'),('withholding','Retención'),('email','Correo'),('identification','Cédula / NIT'),('alias','Alias / detalles'),('phone','Celular')]
EXPENSES=[('date','Fecha'),('concept','Concepto'),('category','Categoría'),('amount','Importe · COP'),('paid','Pagado'),('paid_on','Fecha de pago'),('account','Cuenta de pago'),('invoice','Comprobante'),('note','Nota')]


def quick_button(parent=None):
    button=QPushButton('Ingreso rápido',parent);button.setIcon(icon('table'));button.setCursor(Qt.PointingHandCursor)
    button.setToolTip('Registrar varias filas o completar pendientes')
    button.setStyleSheet('QPushButton {background:#e8eeff;color:#284bb5;border:1px solid #c6d3fa;border-radius:8px;padding:9px 14px;} QPushButton:hover {background:#d9e3ff;border-color:#315bea;} QPushButton:pressed {background:#ccd9ff;}' + DISABLED_BUTTON_STYLE)
    return button


class AmountDelegate(QStyledItemDelegate):
    def createEditor(self, parent, option, index):
        return AmountEdit(parent=parent)

    def displayText(self, value, locale):
        return grouped(str(value)) if value is not None else ''


class OptionsDelegate(QStyledItemDelegate):
    def __init__(self,options,parent):super().__init__(parent);self.options=options
    def createEditor(self,parent,option,index):
        editor=QComboBox(parent);editor.setEditable(True);editor.addItem('');editor.addItems(self.options)
        editor.setInsertPolicy(QComboBox.NoInsert)
        editor.setStyleSheet('QComboBox {padding: 0px 20px 0px 4px; min-height: 0px; border-radius: 3px;} QComboBox QLineEdit {padding: 0px; min-height: 0px; border: none; background: transparent;}')
        editor.completer().setCaseSensitivity(Qt.CaseInsensitive);editor.completer().setFilterMode(Qt.MatchContains)
        editor.completer().setCompletionMode(QCompleter.PopupCompletion)
        return editor
    def updateEditorGeometry(self,editor,option,index):
        editor.setGeometry(option.rect.adjusted(1,1,-1,-1))
    def setEditorData(self,editor,index):editor.setEditText(index.data() or '')
    def setModelData(self,editor,model,index):model.setData(index,editor.currentText())


class EntryTable(QTableWidget):
    paste_requested=Signal()
    def keyPressEvent(self,event):
        if event.matches(QKeySequence.Paste):self.paste_requested.emit();return
        super().keyPressEvent(event)


class EntryRows:
    """Edición y registro de filas compartidos por la pestaña y los diálogos."""
    inline = False

    def init_entries(self, connection, kind, preferences, entry_id=None):
        self.kind=kind;self.preferences=preferences or DisplayPreferences()
        self.repository=QuickEntriesRepository(connection,self.preferences)
        from ..custom_fields import CustomFields
        self.custom = [f for f in CustomFields(connection, 'sales').list() if f.quick] if kind=='sales' else []
        self.fields=(SALES if kind=='sales' else EXPENSES) + [(f.key, f.name) for f in self.custom]
        if kind == 'sales':
            # Al final para conservar el orden de las columnas al pegar desde Excel.
            self.fields.append(('internal_note', 'Nota interna'))
        self.records=[];self.original=[];self.dirty=False
        root = self.entry_layout()
        self.save_button = QPushButton('Guardar filas')
        self.save_button.setObjectName('primary')
        self.save_button.clicked.connect(self.persist)
        self.entry_toolbar(root)
        self.table=EntryTable(0,len(self.fields)+1);self.table.setHorizontalHeaderLabels([title for _,title in self.fields]+['Estado / por completar'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive);self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setSelectionMode(QTableWidget.ExtendedSelection);self.table.setTabKeyNavigation(True)
        widths={'date':110,'customer':175,'product':190,'quantity':65,'amount':145,'method':145,'account':155,'paid':85,'rate':75,'concept':220,'email':210}
        for i,(key,_) in enumerate(self.fields):self.table.setColumnWidth(i,widths.get(key,145))
        self.table.setColumnWidth(len(self.fields),420);root.addWidget(self.table,1)
        self.table.itemChanged.connect(self._edited);self.table.paste_requested.connect(self.paste)
        self.table.itemSelectionChanged.connect(self.update_selection_actions)
        self.row_details=note('');root.addWidget(self.row_details)
        self.table.currentCellChanged.connect(self.show_row_details)
        self.status=note('');root.addWidget(self.status)
        self.entry_footer(root)
        if self.inline:
            self.add_row()
        else:
            self.refresh_choices()
        for record in self.repository.pending(kind):self.add_row(record=record)
        if entry_id:
            for i,record in enumerate(self.records):
                if record and record['id']==entry_id:self.table.setCurrentCell(i,0);self.table.scrollToItem(self.table.item(i,0));break
        if not self.inline:self.add_row()
        self.dirty=False
        for button in self.findChildren(QPushButton):button.setAutoDefault(False)

    def refresh_choices(self):
        connection, kind = self.repository.connection, self.kind
        settings=SettingsRepository(connection)
        methods = settings.list_methods()
        accounts = settings.list_accounts(include_cards=kind=='expenses')
        options={'paid':['No','Sí'],'withholding':['No','Sí'],'vat':['No aplica','Sumar IVA','IVA incluido'],
                 'method':[m.name for m in methods],
                 'account':[a.name for a in accounts]}
        if kind == 'expenses':
            options['category'] = [c['name'] for c in ExpensesRepository(connection).categories()]
        elif self.inline:
            options.update(self.suggestions.choices(connection, methods, accounts))
        elif kind == 'sales':
            options['product'] = [r['code']+' · '+r['name'] for r in connection.execute(
                'SELECT code,name FROM products WHERE active=1 ORDER BY code')]
        amounts = {'amount'}
        for field in self.custom:
            if field.kind == 'money':
                amounts.add(field.key)
            elif field.kind in ('bool','choice'):
                options[field.key] = ['Sí','No'] if field.kind == 'bool' else list(field.options)
        for i,(key,_) in enumerate(self.fields):
            old = self.table.itemDelegateForColumn(i)
            if old is not None:
                if key in options:
                    old.options = options[key]
                continue
            if key in amounts:
                self.table.setItemDelegateForColumn(i, AmountDelegate(self.table))
            elif key in options:
                delegate = self.option_delegate(key, options[key])
                self.table.setItemDelegateForColumn(i, delegate)

    def option_delegate(self, key, options):
        return OptionsDelegate(options, self.table)

    def update_selection_actions(self):
        rows={i.row() for i in self.table.selectedIndexes()}
        self.selection_buttons[0].setEnabled(bool(rows))
        self.selection_buttons[1].setEnabled(any(r<len(self.records) and (not self.records[r] or self.records[r]['operation_id'] is None) for r in rows))

    def show_row_details(self,row,*_):
        record=self.records[row] if 0<=row<len(self.records) else None
        text=record['error'] if record and record['operation_id'] is None else ''
        self.row_details.setText(('Fila '+str(row+1)+' · '+text) if text else '')

    def defaults(self):
        values={'date':date.today().strftime('%d/%m/%Y'),'paid':'No'}
        values.update({f.key:f.default for f in self.custom})
        if self.kind=='sales':values.update(quantity='1',vat='Sumar IVA' if self.preferences.vat_default('sales') else 'No aplica',rate='19',withholding='No')
        return values

    def add_row(self,checked=False,record=None,payload=None,*,position=None):
        values=record['payload'] if record else (payload if payload is not None else self.defaults())
        if record and self.custom:
            values = {**{f.key:f.default for f in self.custom}, **values}
        self.table.blockSignals(True)
        row = self.table.rowCount() if position is None else position
        self.table.insertRow(row)
        self.records.insert(row,record)
        self.original.insert(row,dict(values))
        for col,(key,_) in enumerate(self.fields):self.table.setItem(row,col,QTableWidgetItem(values.get(key,'')))
        self.table.setItem(row,len(self.fields),QTableWidgetItem(''))
        self.render_state(row);self.table.blockSignals(False)
        if payload is not None:self.dirty=True;self.original[row]={}

    def payload(self,row):
        # Mantener campos ocultos si se reabre una fila pendiente tras cambiar columnas.
        result = dict(self.original[row])
        result.update({key:self.table.item(row,col).text().strip() for col,(key,_) in enumerate(self.fields)})
        return result

    def render_state(self,row):
        record=self.records[row];posted=bool(record and record['operation_id'] is not None)
        message='Registrada · #'+str(record['operation_id']) if posted else ('Pendiente de completar · '+record['error'] if record else 'Sin guardar')
        status=self.table.item(row,len(self.fields));status.setText(message);status.setToolTip(message)
        status.setFlags(status.flags() & ~Qt.ItemIsEditable)
        for col in range(self.table.columnCount()):
            item=self.table.item(row,col);item.setToolTip(message)
            if record and col<len(self.fields):
                issue=record.get('error_fields',{}).get(self.fields[col][0])
                if issue:item.setToolTip(issue)
            if posted:item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            item.setForeground(QColor('#137844' if posted else '#ac2938' if record else '#183052'))
            item.setBackground(QColor('#f0faf4' if posted else '#fff0f1' if record else '#ffffff'))

    def _edited(self,item):
        self.dirty=True
        if item.column()<len(self.fields):
            self.table.blockSignals(True);self.table.item(item.row(),len(self.fields)).setText('Cambios sin guardar');self.table.blockSignals(False)

    def duplicate(self):
        row=selected_row(self.table)
        if row>=0:self.add_row(payload=self.payload(row));self.table.setCurrentCell(self.table.rowCount()-1,0)

    def remove_rows(self):
        rows=sorted({i.row() for i in self.table.selectedIndexes()},reverse=True)
        if not rows:return
        if any(self.records[r] for r in rows):
            if QMessageBox.question(self,'Quitar pendientes','¿Quitar las filas pendientes seleccionadas? Las operaciones ya registradas se conservan.')!=QMessageBox.Yes:return
        for row in rows:
            record=self.records[row]
            if record and record['operation_id'] is not None:continue
            try:
                if record:self.repository.discard(record['id'],record['revision']);self.saved.emit()
            except StorageError as exc:self.status.setText(str(exc));self.status.show();continue
            self.table.removeRow(row);self.records.pop(row);self.original.pop(row)
        self.dirty=True

    def paste(self):
        text=QApplication.clipboard().text()
        if not text:return
        values=list(csv.reader(io.StringIO(text),delimiter='\t'))
        start=max(0,selected_row(self.table));column=max(0,self.table.currentColumn())
        if column>=len(self.fields):column=0
        if self.inline and values and column == 1 and len(values[0]) >= 8 and not self.records[start]:
            # La primera celda enfocada es Cliente, pero Excel puede incluir la fecha.
            try:
                day(values[0][0])
            except ValueError:
                pass
            else:
                column = 0
        columns = list(range(column, len(self.fields)))
        if len(values)>500 or any(len(v)>len(columns) for v in values):
            self.status.show()
            self.status.setText('Pega hasta 500 filas y solo las columnas de datos, en el orden de los encabezados.');return
        if self.inline and values:
            visible = [i for i in columns if not self.table.isColumnHidden(i)]
            if any(len(row) > len(visible) for row in values):
                self.more_fields.setChecked(True)
            else:
                columns = visible
            for offset in range(1, len(values)):
                row = start + offset
                if row >= len(self.records) or self.records[row] or self.row_changed(row):
                    self.add_row(position=row)
        for offset,cells in enumerate(values):
            row=start+offset
            while row>=self.table.rowCount():self.add_row()
            if self.records[row] and self.records[row]['operation_id'] is not None:
                self.status.setText('No se puede pegar sobre filas registradas. Agrega filas nuevas.');return
        for offset,cells in enumerate(values):
            for col, value in zip(columns, cells):
                item = self.table.item(start + offset, col)
                # Un valor pegado es explícito incluso si coincide con la sugerencia.
                if self.inline and item.text() == value and item.data(Qt.UserRole):
                    with QSignalBlocker(self.table):
                        self.suggestions.mark(item, '')
                item.setText(value)

    def row_changed(self, row):
        payload = self.payload(row)
        return any(payload[key] != self.original[row].get(key, '') for key, _ in self.fields)

    def persist(self,checked=False,*,retry=False):
        self.save_button.setFocus()  # Commit any active cell editor before reading.
        posted=pending=0;failed=False;errors=[];first_issue=None
        self.save_button.setEnabled(False)
        try:
            for row in range(self.table.rowCount()):
                record=self.records[row];payload=self.payload(row)
                if record and record['operation_id'] is not None:continue
                unchanged=all(payload[key]==self.original[row].get(key,'') for key,_ in self.fields)
                if not record and (unchanged or not any(payload.values())):continue
                if record and unchanged and not retry:continue
                try:
                    result=self.repository.save(self.kind,payload,record['id'] if record else None,record['revision'] if record else None)
                except StorageError as exc:
                    errors.append(f'Fila {row+1}: {exc}');failed=True;continue
                self.records[row]=result;self.original[row]=payload
                self.table.blockSignals(True);self.render_state(row);self.table.blockSignals(False)
                if result['operation_id'] is None:
                    pending+=1
                    if first_issue is None:
                        fields=result.get('error_fields',{})
                        first_issue=next(((row,col) for col,(key,_) in enumerate(self.fields) if key in fields),None)
                else:posted+=1
            self.show_row_details(selected_row(self.table))
            self.dirty=failed
            self.status.setText(f'{posted} registradas · {pending} pendientes guardadas.'+(' No se guardaron: '+' · '.join(errors) if failed else ' Puedes cerrar y retomarlas desde Movimientos.'))
            if self.inline:
                first_issue = self.finish_batch(first_issue, posted, pending, failed)
            self.saved.emit()
            if first_issue is not None:
                row,col=first_issue
                self.table.setCurrentCell(row,col)
                self.table.scrollToItem(self.table.item(row,col))
                self.table.setFocus()
                self.show_row_details(row)
                self.table.editItem(self.table.item(row,col))
        finally:self.save_button.setEnabled(True)


class QuickEntryDialog(QDialog, EntryRows):
    saved=Signal()

    def entry_layout(self):
        layout = QVBoxLayout(self)
        layout.addWidget(note('Ingreso rápido · '+('Ventas' if self.kind=='sales' else 'Gastos'),'heading'))
        return layout

    def __init__(self,connection,kind,parent=None,preferences=None,entry_id=None):
        super().__init__(parent)
        self.setWindowTitle('Ingreso rápido de '+('ventas' if kind=='sales' else 'gastos')+' — Nimbo');self.resize(1150,650)
        self.init_entries(connection, kind, preferences, entry_id)

    def entry_toolbar(self, root):
        root.addWidget(note('Cada fila es una operación independiente. Puedes guardar datos incompletos: quedarán en rojo como pendientes de completar.'))
        root.addWidget(note('Tab: siguiente celda · Ctrl+V: pegar filas sin encabezados · Fechas: dd/mm/aaaa · Importes en COP. Desliza horizontalmente para ver más campos.'))
        bar=QHBoxLayout();self.selection_buttons=[]
        for title,callback in [('Agregar fila',self.add_row),('Duplicar fila',self.duplicate),('Quitar filas',self.remove_rows),('Pegar desde Excel',self.paste),('Reintentar pendientes',lambda:self.persist(retry=True))]:
            button=QPushButton(title);button.clicked.connect(callback);bar.addWidget(button)
            if title in ('Duplicar fila','Quitar filas'):self.selection_buttons.append(button);button.setEnabled(False)
        bar.addStretch();root.addLayout(bar)

    def entry_footer(self, root):
        root.addWidget(note('Las filas completas se registran. Las incompletas no mueven dinero ni existencias. Configuración → Ingreso rápido permite mostrarlas por separado como provisionales en informes.'))
        footer=QHBoxLayout();close=QPushButton('Cerrar');close.clicked.connect(self.reject);footer.addWidget(close)
        footer.addWidget(self.save_button);root.addLayout(footer)

    def reject(self):
        if self.dirty and QMessageBox.question(self,'Cambios sin guardar','¿Cerrar sin guardar los cambios de las filas?')!=QMessageBox.Yes:return
        super().reject()

    def closeEvent(self,event):
        if self.dirty:
            event.ignore();self.reject()
        else:super().closeEvent(event)


class PendingEntries(QWidget):
    open_requested=Signal(str)
    def __init__(self,connection,kind,parent=None):
        super().__init__(parent);self.repository=QuickEntriesRepository(connection);self.kind=kind;self.rows=[]
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.title=note('Pendientes de completar · Todos los períodos (fuera de los totales)','error');layout.addWidget(self.title)
        self.table=QTableWidget(0,3);self.table.setHorizontalHeaderLabels(['Fecha','Cliente / concepto','Por completar · doble clic para editar'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);self.table.setEditTriggers(QTableWidget.NoEditTriggers);self.table.setMaximumHeight(170)
        layout.addWidget(self.table);self.table.cellDoubleClicked.connect(lambda row,col:self.open_requested.emit(self.rows[row]['id']))
        self.refresh()
    def refresh(self):
        self.rows=self.repository.pending(self.kind);self.table.setRowCount(len(self.rows));self.setVisible(bool(self.rows))
        self.title.setText(f'Pendientes de completar: {len(self.rows)} · Todos los períodos · Fuera de los totales')
        for i,row in enumerate(self.rows):
            p=row['payload']
            for j,text in enumerate([p.get('date',''),p.get('customer',p.get('concept','')) or 'Sin nombre',row['error']]):
                item=QTableWidgetItem(text);item.setForeground(QColor('#ac2938'));item.setBackground(QColor('#fff0f1'));item.setToolTip(text);self.table.setItem(i,j,item)
