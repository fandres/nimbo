"""Register, inspect and cancel physical inventory withdrawals."""
from datetime import date
from uuid import uuid4

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
    QLineEdit, QPlainTextEdit, QComboBox, QDateEdit, QPushButton, QMessageBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QScrollArea, QWidget)

from ..inventory_outflows import REASONS
from ..storage import StorageError
from .numeric_spinbox import NumericSpinBox
from .form_validation import check, required_reason
from .sales_widgets import note
from .style import STYLE, format_cop
from .attachments_dialog import attachment_button


class OutflowQuantity(NumericSpinBox):
    def fixup(self, text):
        # Keep a cleared field invalid when it loses focus, instead of silently
        # restoring its former value and withdrawing an unintended quantity.
        return text if text.strip() else '0'


def cost_text(value):
    if value['cost_cents'] is None:
        return 'Costo por determinar · conocido parcial: '+format_cop(value['known_cents'])
    return format_cop(value['cost_cents'])+(' · provisional' if value['provisional'] else '')


def day_input(day):
    widget = QDateEdit(QDate(day.year, day.month, day.day))
    widget.setDisplayFormat('dd/MM/yyyy'); widget.setCalendarPopup(True)
    return widget


class OutflowDialog(QDialog):
    def __init__(self, repository, product_id, parent=None):
        super().__init__(parent)
        self.repo = repository; self.product_id = product_id
        self.request_id = uuid4().hex; self.saved_id = None
        self.preview_data = repository.preview(product_id)
        self.setWindowTitle('Registrar salida · Nimbo'); self.setStyleSheet(STYLE); self.resize(650, 580)
        outer = QVBoxLayout(self); outer.setContentsMargins(16,16,16,16)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget(); root = QVBoxLayout(body); root.setSpacing(12)
        root.addWidget(note('Registrar salida de inventario', 'heading'))
        product = QPlainTextEdit(self.preview_data['code']+' · '+self.preview_data['name'])
        product.setReadOnly(True); product.setMaximumHeight(68)
        product.setStyleSheet('background:transparent;border:none;font-weight:600;')
        product.setAccessibleName('Producto'); root.addWidget(product)
        self.stock = note(''); root.addWidget(self.stock)
        form = QFormLayout(); form.setSpacing(10)
        self.quantity = OutflowQuantity(); self.quantity.setRange(0,999999999); self.quantity.setValue(1)
        self.quantity.setAccessibleName('Cantidad que sale')
        self.day = day_input(date.today()); self.day.setAccessibleName('Fecha de salida')
        self.reason = QComboBox(); self.reason.addItem('Selecciona el motivo', None)
        for key,label in REASONS.items(): self.reason.addItem(label, key)
        self.reason.setAccessibleName('Motivo de salida')
        self.notes = QPlainTextEdit(); self.notes.setPlaceholderText('Detalles para recordar · máximo 2000 caracteres')
        self.notes.setMaximumHeight(90); self.notes.setAccessibleName('Observaciones opcionales')
        form.addRow('Cantidad *',self.quantity); form.addRow('Fecha de salida *',self.day)
        form.addRow('Motivo *',self.reason); form.addRow('Observaciones',self.notes); root.addLayout(form)
        root.addWidget(note('Se descuenta del inventario disponible actual. Una fecha anterior no reordena movimientos ya registrados.'))
        self.cost = note('', 'cardTitle'); root.addWidget(self.cost)
        self.cost_notes = note(''); root.addWidget(self.cost_notes)
        root.addWidget(note('No registra una venta ni un pago. El uso personal se muestra separado del gasto del negocio.'))
        self.error = note('', 'error')
        self.refresh_button = QPushButton('Actualizar disponibilidad y costo'); self.refresh_button.clicked.connect(self.refresh_preview)
        root.addStretch(); scroll.setWidget(body); outer.addWidget(scroll,1)
        outer.addWidget(self.error); outer.addWidget(self.refresh_button)
        buttons = QHBoxLayout(); close = QPushButton('Cancelar'); close.clicked.connect(self.reject)
        self.save = QPushButton('Revisar y registrar salida'); self.save.setObjectName('primary'); self.save.clicked.connect(self.persist)
        buttons.addWidget(close); buttons.addWidget(self.save,1); outer.addLayout(buttons)
        for button in (close,self.refresh_button,self.save):button.setAutoDefault(False)
        self.quantity.valueChanged.connect(self.update_estimate)
        self.show_estimate(self.preview_data)

    def show_estimate(self, preview):
        self.stock.setText(f"Disponible: {preview['available']} · Después de la salida: {preview['remaining']}")
        self.cost.setText('Costo estimado de la salida: '+cost_text(preview['valuation']))
        self.cost_notes.setText('; '.join(preview['valuation']['reasons']))

    def update_estimate(self):
        try:
            preview = self.repo.preview(self.product_id, self.quantity.value())
            if preview['revision'] != self.preview_data['revision']:
                raise StorageError('El inventario cambió. Pulsa Actualizar y revisa de nuevo.')
            self.show_estimate(preview); check(self,[],self.error)
        except StorageError as error:
            self.cost.setText('Revisa la cantidad o actualiza la disponibilidad.'); self.error.setText(str(error))

    def refresh_preview(self):
        try:
            self.preview_data = self.repo.preview(self.product_id, self.quantity.value())
            self.show_estimate(self.preview_data); check(self,[],self.error)
        except StorageError as error:
            check(self, [(self.quantity, str(error))], self.error)

    def persist(self):
        if self.saved_id is not None:return
        self.quantity.interpretText(); self.day.interpretText()
        day = self.day.date().toPython()
        issues = []
        if self.quantity.value()<=0:issues.append((self.quantity,'Cantidad: escribe un número entero mayor que cero.'))
        if self.reason.currentData() is None:issues.append((self.reason,'Motivo: selecciona para qué salen estas unidades.'))
        if not self.preview_data['start_day'] <= day <= date.today():
            issues.append((self.day,'Fecha de salida: debe estar entre el inicio del inventario y hoy.'))
        if len(self.notes.toPlainText().strip()) > 2000:issues.append((self.notes,'Observaciones: máximo 2000 caracteres.'))
        if not check(self,issues,self.error):return
        self.save.setEnabled(False)
        try:
            preview = self.repo.preview(self.product_id,self.quantity.value())
            if preview['revision'] != self.preview_data['revision']:
                check(self,[(self.refresh_button,'El inventario cambió. Pulsa Actualizar y revisa de nuevo.')],self.error)
                return
            self.show_estimate(preview)
            question = (f"{preview['code']} · {preview['name']}\nCantidad: {self.quantity.value()}\n"
                f"Fecha: {day:%d/%m/%Y}\nMotivo: {self.reason.currentText()}\n"
                f"Disponible: {preview['available']} → {preview['remaining']}\n"
                f"Costo estimado: {cost_text(preview['valuation'])}\n\n"
                '¿Registrar esta salida? No se creará una venta ni un pago.')
            if QMessageBox.question(self,'Confirmar salida',question,QMessageBox.Yes|QMessageBox.No,QMessageBox.No) != QMessageBox.Yes:return
            row = self.repo.create(self.product_id,self.quantity.value(),day,self.reason.currentData(),self.notes.toPlainText(),
                                   request_id=self.request_id,expected_revision=preview['revision'],expected_valuation=preview['valuation'])
            self.saved_id = row['id']; self.accept()
        except StorageError as error:
            message = str(error)
            field = self.refresh_button if 'cambió' in message else self.quantity
            check(self,[(field,message)],self.error)
        finally:
            self.save.setEnabled(self.saved_id is None)


class OutflowDetail(QDialog):
    changed = Signal()

    def __init__(self, repository, key, parent=None):
        super().__init__(parent); self.repo = repository; self.key = key
        self.row = repository.get(key)
        self.setWindowTitle(f'Salida #{key} · Nimbo'); self.setStyleSheet(STYLE); self.resize(650,520)
        root = QVBoxLayout(self)
        root.addWidget(note(f'Salida #{key}', 'heading'))
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget(); layout = QVBoxLayout(body)
        row = self.row
        for text, style in [
            (row['code']+' · '+row['name'],'cardTitle'),
            (f"Fecha: {date.fromisoformat(row['occurred_on']):%d/%m/%Y} · Cantidad: {row['quantity']}",'cardTitle'),
            ('Motivo: '+REASONS[row['reason']],''),
            ('Costo: '+cost_text(row['valuation']),''),
            ('; '.join(row['valuation']['reasons']),''),
            ('Observaciones: '+(row['notes'] or 'Sin observaciones'),''),
            ('Anulada · '+row['cancelled_at']+'\nMotivo: '+row['cancellation_reason'] if row['cancelled_at'] else 'Vigente','cardTitle'),
            ('Registrada: '+row['created_at'],''),
            ('El costo se actualiza con los costos de compra registrados. No genera pagos ni ventas.','')]:
            layout.addWidget(note(text,style))
        layout.addStretch(); scroll.setWidget(body); root.addWidget(scroll,1)
        self.error = note('', 'error'); root.addWidget(self.error)
        actions = QHBoxLayout()
        self.documents = attachment_button(repository.connection,'inventory_outflow',key,self)
        self.documents.setText('Documentos adjuntos'); actions.addWidget(self.documents)
        self.cancel_button = QPushButton('Anular salida'); self.cancel_button.setObjectName('danger')
        self.cancel_button.setEnabled(not row['cancelled_at']); self.cancel_button.clicked.connect(self.cancel_outflow)
        actions.addWidget(self.cancel_button); close = QPushButton('Cerrar'); close.clicked.connect(self.accept); actions.addWidget(close)
        for button in (self.documents,self.cancel_button,close):button.setAutoDefault(False)
        root.addLayout(actions)

    def cancel_outflow(self):
        reason, accepted = required_reason(self,'Anular salida','Motivo de anulación (máximo 500 caracteres)')
        if not accepted:return
        if not reason.strip() or len(reason.strip())>500:
            check(self,[(self.cancel_button,'Motivo de anulación: escribe entre 1 y 500 caracteres.')],self.error); return
        if QMessageBox.question(self,'Confirmar anulación',
                f"¿Anular la salida #{self.key} y devolver {self.row['quantity']} unidades al inventario?\n"
                'Se conservarán el historial y los adjuntos. Se corregirá el informe del período original.',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No) != QMessageBox.Yes:return
        self.cancel_button.setEnabled(False)
        try:
            self.repo.cancel(self.key,reason); self.changed.emit(); self.accept()
        except StorageError as error:
            self.error.setText(str(error)); self.cancel_button.setEnabled(True)


class OutflowsDialog(QDialog):
    changed = Signal()

    def __init__(self, repository, parent=None):
        super().__init__(parent); self.repo = repository; self.rows = []
        self.setWindowTitle('Salidas de inventario · Nimbo'); self.setStyleSheet(STYLE); self.resize(1000,620)
        root = QVBoxLayout(self); root.addWidget(note('Salidas de inventario','heading'))
        root.addWidget(note('Consulta consumos, retiros personales, daños y pérdidas. Para corregir una salida, anúlala y registra otra.'))
        filters = QHBoxLayout(); today=date.today()
        self.start = day_input(today.replace(day=1)); self.end = day_input(today)
        self.start.setAccessibleName('Desde'); self.end.setAccessibleName('Hasta')
        filters.addWidget(note('Desde')); filters.addWidget(self.start)
        filters.addWidget(note('Hasta')); filters.addWidget(self.end)
        self.state = QComboBox()
        for label,key in [('Vigentes','active'),('Anuladas','cancelled'),('Todas','all')]:self.state.addItem(label,key)
        self.state.setAccessibleName('Estado de la salida'); filters.addWidget(self.state)
        refresh = QPushButton('Actualizar'); refresh.clicked.connect(self.refresh); filters.addWidget(refresh); root.addLayout(filters)
        self.search = QLineEdit(); self.search.setClearButtonEnabled(True); self.search.setPlaceholderText('Buscar código o producto'); root.addWidget(self.search)
        self.table = QTableWidget(0,6); self.table.setHorizontalHeaderLabels(['Fecha','Producto','Cantidad','Motivo','Costo · COP','Estado'])
        self.table.verticalHeader().hide(); self.table.verticalHeader().setDefaultSectionSize(52)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers); self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection); root.addWidget(self.table,1)
        self.error = note('', 'error'); root.addWidget(self.error)
        self.summary = note(''); root.addWidget(self.summary)
        actions = QHBoxLayout(); self.detail_button = QPushButton('Ver detalle / Anular'); self.detail_button.clicked.connect(self.open_detail)
        self.detail_button.setObjectName('primary'); actions.addWidget(self.detail_button)
        close = QPushButton('Cerrar'); close.clicked.connect(self.accept); actions.addStretch(); actions.addWidget(close); root.addLayout(actions)
        for button in (refresh,self.detail_button,close):button.setAutoDefault(False)
        self.search.textChanged.connect(self.refresh); self.state.currentIndexChanged.connect(self.refresh)
        self.start.dateChanged.connect(self.refresh); self.end.dateChanged.connect(self.refresh)
        self.table.itemSelectionChanged.connect(lambda:self.detail_button.setEnabled(bool(self.table.selectionModel().selectedRows())))
        self.table.itemDoubleClicked.connect(self.open_detail); self.refresh()

    def refresh(self):
        try:
            self.rows = self.repo.list(self.start.date().toPython(),self.end.date().toPython(),self.search.text(),self.state.currentData())
            self.table.setRowCount(0); self.table.setRowCount(len(self.rows))
            for index,row in enumerate(self.rows):
                values = [date.fromisoformat(row['occurred_on']).strftime('%d/%m/%Y'), row['code']+' · '+row['name'],
                    str(row['quantity']), REASONS[row['reason']],cost_text(row['valuation']), 'Anulada' if row['cancelled_at'] else 'Vigente']
                for col,value in enumerate(values):
                    item = QTableWidgetItem(value); item.setToolTip(value); self.table.setItem(index,col,item)
                    if col in (2,4):item.setTextAlignment(Qt.AlignRight|Qt.AlignVCenter)
                if row['valuation']['cost_cents'] is None or row['valuation']['provisional']:
                    self.table.item(index,4).setForeground(QColor('#996000'))
            check(self,[],self.error); self.summary.setText(f'{len(self.rows)} salidas · El costo no representa un pago.'); self.detail_button.setEnabled(False)
        except StorageError as error:
            self.rows=[];self.table.setRowCount(0);self.detail_button.setEnabled(False)
            self.summary.clear()
            check(self,[(self.start,str(error))],self.error)

    def open_detail(self,*_):
        selected = self.table.selectionModel().selectedRows()
        index = selected[0].row() if selected else -1
        if not 0<=index<len(self.rows):return
        try:
            self.detail_dialog = OutflowDetail(self.repo,self.rows[index]['id'],self)
            self.detail_dialog.changed.connect(self.completed); self.detail_dialog.open()
        except StorageError as error:self.error.setText(str(error))

    def completed(self):
        self.refresh(); self.changed.emit()
