"""Tabla mensual de conceptos habituales con pagos explícitos."""
from datetime import date
from calendar import monthrange
from PySide6.QtCore import QDate,Signal,Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QListWidget,QDialog,QVBoxLayout,QHBoxLayout,QPushButton,QDateEdit,QTableWidget,QTableWidgetItem,QHeaderView,QComboBox,QMessageBox
from ..monthly_expenses import MonthlyExpenses,MonthlyRowError,MonthlyDuplicate
from ..sales import money
from ..catalog import ValidationError
from ..storage import StorageError
from .sales_widgets import note,amount,date_edit,account_combo,cents_text,error_text
from .style import STYLE,format_cop


def match_text(row):
    amount = format_cop(row['amount_cents'] + row['interest_cents'])
    status = 'Pagado · ' + row['account'] if row['paid_on'] else 'Pendiente'
    linked = ' · Ya vinculado' if row['linked'] else ''
    return f"#{row['id']} · {row['day']} · {row['concept']} · {amount} · {status}{linked}"


class MonthlyExpenseDialog(QDialog):
    saved=Signal()
    def __init__(self,connection,settings,parent=None):
        super().__init__(parent);self.repo=MonthlyExpenses(connection);self.settings=settings;self.dirty=False;self.loading=True;self.editors=[]
        self.setWindowTitle('Gastos del mes — Nimbo');self.setStyleSheet(STYLE);self.resize(1180,650)
        root=QVBoxLayout(self);root.addWidget(note('Gastos del mes','heading'))
        root.addWidget(note('Completa solo los importes que quieras registrar. Pagado es el estado inicial; puedes cambiarlo por fila.'))
        bar=QHBoxLayout();self.month=QDateEdit();self.month.setDisplayFormat('MM/yyyy');self.month.setCalendarPopup(True);self.month.setMaximumDate(QDate.currentDate())
        today=date.today();first=today.replace(day=1)
        previous=date(first.year-1,12,1) if first.month==1 else date(first.year,first.month-1,1)
        self.month.setDate(QDate(previous.year,previous.month,1));bar.addWidget(note('Mes'));bar.addWidget(self.month)
        self.common_date=date_edit();self.common_account=account_combo(settings)
        bar.addWidget(note('Fecha de pago común'));bar.addWidget(self.common_date);bar.addWidget(note('Cuenta común'));bar.addWidget(self.common_account,1)
        apply=QPushButton('Aplicar a filas por registrar');apply.clicked.connect(self.apply_common);bar.addWidget(apply);root.addLayout(bar)
        self.table=QTableWidget(0,7);self.table.setHorizontalHeaderLabels(['Concepto','Importe · COP','Intereses · COP','Estado','Día del pago','Cuenta','Registro'])
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
        self.table.horizontalHeaderItem(1).setToolTip('Para una cuota de préstamo, escribe aquí el capital.')
        for col,width in ((1,155),(2,120),(3,140),(4,125),(5,160),(6,145)):self.table.setColumnWidth(col,width)
        self.table.verticalHeader().setDefaultSectionSize(48);root.addWidget(self.table,1)
        root.addWidget(note('Fecha del gasto: el día de pago si pertenece al mes, o el cierre del mes en los demás casos. Las cuotas pendientes de préstamos quedan en esta tabla hasta registrar su pago.'))
        root.addWidget(note('Los registros guardados se corrigen desde Movimientos o Préstamos. Si hay coincidencias, puedes revisarlas antes de guardar.'))
        self.error=note('','error');root.addWidget(self.error)
        footer=QHBoxLayout();close=QPushButton('Cerrar');close.clicked.connect(self.reject);footer.addWidget(close)
        self.save=QPushButton('Guardar importes del mes');self.save.setObjectName('primary');self.save.clicked.connect(self.persist);footer.addWidget(self.save);root.addLayout(footer)
        self.current_month=self.month.date();self.month.dateChanged.connect(self.change_month);self.reload(reset_date=True)
    def mark_dirty(self,*_):
        if not self.loading:self.dirty=True
    def can_discard(self):
        return not self.dirty or QMessageBox.question(self,'Importes sin guardar','Hay cambios sin guardar. ¿Descartarlos?',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes
    def reject(self):
        if self.can_discard():super().reject()
    def change_month(self,value):
        if value.toString('yyyy-MM')==self.current_month.toString('yyyy-MM'):
            self.current_month=value
            return
        if not self.can_discard():
            self.month.blockSignals(True);self.month.setDate(self.current_month);self.month.blockSignals(False);return
        self.current_month=value;self.reload(reset_date=True)
    def reload(self,reset_date=False):
        self.loading=True;self.editors=[];month=self.month.date().toString('yyyy-MM');entries=self.repo.entries(month)
        selected=self.month.date().toPython();end=min(date(selected.year,selected.month,monthrange(selected.year,selected.month)[1]),date.today())
        if reset_date:self.common_date.setDate(QDate(end.year,end.month,end.day))
        templates=[t for t in self.repo.templates() if t['enabled'] or t['id'] in entries];self.table.setRowCount(0);self.table.setRowCount(len(templates))
        for i,t in enumerate(templates):
            entry=entries.get(t['id']);record=entry['record'] if entry else None;draft=entry['draft'] if entry else {}
            if record:
                draft=dict(amount_cents=record['capital_cents'] if t['loan_id'] else record['amount_cents'],interest_cents=record.get('interest_cents',0),paid=bool(record['paid_on']),paid_on=record['paid_on'],account_id=record['account_id'])
            self.table.setItem(i,0,QTableWidgetItem(t['name']+(' · préstamo' if t['loan_id'] else '')));self.table.item(i,0).setFlags(Qt.ItemIsSelectable|Qt.ItemIsEnabled)
            value=amount();interest=amount();value.clear();interest.clear()
            if draft:value.setText(cents_text(draft['amount_cents']));interest.setText(cents_text(draft.get('interest_cents',0)))
            state=QComboBox();state.addItem('Pagado',True);state.addItem('Pendiente',False);state.setCurrentIndex(0 if draft.get('paid',True) else 1)
            day=date_edit();day.setDate(QDate.fromString(draft.get('paid_on') or self.common_date.date().toString('yyyy-MM-dd'),'yyyy-MM-dd'))
            account=account_combo(self.settings,draft.get('account_id') or self.common_account.currentData())
            if record and record['account_id'] and account.findData(record['account_id'])<0:
                name=self.repo.connection.execute('SELECT name FROM accounts WHERE id=?',(record['account_id'],)).fetchone()[0];account.addItem(name,record['account_id']);account.setCurrentIndex(account.count()-1)
            widgets=(value,interest,state,day,account)
            for col,w in enumerate(widgets,1):self.table.setCellWidget(i,col,w);w.setEnabled(not bool(record));w.setStyleSheet('QComboBox {padding: 4px;} QWidget:disabled {color: #8391a5; background: #f0f2f6;}')
            interest.setEnabled(bool(t['loan_id']) and not bool(record))
            self.table.setItem(i,6,QTableWidgetItem(('Anulado' if record.get('cancelled_at') else 'Registrado') if record else 'Cuota pendiente' if entry else 'Por registrar'));self.table.item(i,6).setFlags(Qt.ItemIsSelectable|Qt.ItemIsEnabled)
            if not record:
                matches = self.repo.matches(month, t)
                if matches:
                    item = self.table.item(i, 6)
                    item.setText('Revisar · ' + str(len(matches)))
                    item.setToolTip('\n'.join(map(match_text, matches)))
                    item.setForeground(QColor('#875500'))
                    item.setBackground(QColor('#fff3d6'))
            editor=dict(template=t,value=value,interest=interest,state=state,day=day,account=account,locked=bool(record));self.editors.append(editor)
            def state_changed(_,e=editor):
                active=bool(e['state'].currentData()) and not e['locked'];e['day'].setEnabled(active);e['account'].setEnabled(active);self.mark_dirty()
            state.currentIndexChanged.connect(state_changed);state_changed(0)
            for signal in (value.textChanged,interest.textChanged,day.dateChanged,account.currentIndexChanged):signal.connect(self.mark_dirty)
        self.loading=False;self.dirty=False;self.error.setText('No hay conceptos seleccionados. Agrégalos en Configuración → Dinero y gastos → Gastos del mes.' if not templates else '')
    def apply_common(self):
        for e in self.editors:
            if not e['locked']:
                e['day'].setDate(self.common_date.date());e['account'].setCurrentIndex(max(0,e['account'].findData(self.common_account.currentData())))
    def review_duplicate(self, editor, row, matches):
        dialog = QDialog(self)
        dialog.setWindowTitle('Posible duplicado — Nimbo')
        dialog.resize(740, 330)
        layout = QVBoxLayout(dialog)
        total = format_cop(row['amount_cents'] + row['interest_cents'])
        layout.addWidget(note(f"{editor['template']['name']} · {total}", 'cardTitle'))
        layout.addWidget(note('Encontramos movimientos similares. Si es el mismo, selecciona el registro que quieres conservar. Se usarán su importe, fecha, estado y cuenta originales.'))
        choices = QListWidget()
        choices.addItems(list(map(match_text, matches)))
        layout.addWidget(choices)
        footer = QHBoxLayout()
        back = QPushButton('Volver a la tabla')
        back.clicked.connect(dialog.reject)
        another = QPushButton('Es otro movimiento')
        separate = 2
        another.clicked.connect(lambda: dialog.done(separate))
        link = QPushButton('Usar el seleccionado')
        link.setObjectName('primary')
        link.clicked.connect(dialog.accept)
        link.setEnabled(False)
        choices.currentRowChanged.connect(lambda i: link.setEnabled(i >= 0 and not matches[i]['linked']))
        if len(matches) == 1:
            choices.setCurrentRow(0)
        for button in (back, another, link):
            footer.addWidget(button)
        back.setDefault(True)
        layout.addLayout(footer)
        result = dialog.exec()
        if result == separate:
            return {'reviewed': matches}
        if result == QDialog.Accepted and link.isEnabled():
            return {'reviewed': matches, 'link_id': matches[choices.currentRow()]['id']}
        return None

    def persist(self):
        rows=[];indices=[];self.save.setEnabled(False);self.error.setStyleSheet('color: #ac3d49;')
        try:
            for index,e in enumerate(self.editors):
                if e['locked']:continue
                if not e['value'].text().strip() and not e['interest'].text().strip():continue
                try:value=money(e['value'].text()) if e['value'].text().strip() else 0;interest=money(e['interest'].text()) if e['interest'].text().strip() else 0
                except ValidationError:
                    self.table.scrollToItem(self.table.item(index,0));e['value'].setFocus();raise
                if not value and not interest:continue
                indices.append(index);rows.append(dict(template_id=e['template']['id'],amount_cents=value,interest_cents=interest,paid=e['state'].currentData(),paid_on=e['day'].date().toString('yyyy-MM-dd'),account_id=e['account'].currentData()))
            while True:
                try:
                    self.repo.save(self.month.date().toString('yyyy-MM'), rows)
                    break
                except MonthlyDuplicate as conflict:
                    index = indices[conflict.row]
                    self.table.selectRow(index)
                    self.table.scrollToItem(self.table.item(index, 0))
                    row = rows[conflict.row]
                    decision = self.review_duplicate(self.editors[index], row, conflict.matches)
                    if decision is None:
                        self.error.setText('Revisa la fila seleccionada. Todavía no se guardó el lote.')
                        self.editors[index]['value'].setFocus()
                        return
                    row.pop('link_id', None)
                    row.update(decision)
            self.reload();self.error.setStyleSheet('color: #137844;');self.error.setText('Importes guardados. Las filas vacías no generan registros.');self.saved.emit()
        except MonthlyRowError as exc:
            index=indices[exc.row];self.table.selectRow(index);self.table.scrollToItem(self.table.item(index,0));e=self.editors[index]
            e['account' if not e['account'].currentData() and e['state'].currentData() else 'day' if 'fecha' in str(exc).lower() else 'value'].setFocus();self.error.setText(str(exc))
        except (StorageError,ValidationError) as exc:self.error.setText(error_text(exc))
        finally:self.save.setEnabled(True)
