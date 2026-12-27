"""Comparar un extracto o un conteo de efectivo con el saldo al cierre."""
from datetime import date, datetime

from PySide6.QtCore import QDate, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLineEdit, QMessageBox,
    QPushButton, QTableWidgetItem, QVBoxLayout,
)

from ..catalog import ValidationError
from ..sales import money
from ..storage import StorageError
from .expenses_page import card
from .loans_page import table
from .sales_widgets import amount, cents_text, date_edit, error_text, note
from .selection import selected_row
from .style import format_cop


def fill_row(grid, index, values):
    for column, text in enumerate(values):
        item = QTableWidgetItem(text)
        item.setToolTip(text)
        if text.startswith('$'):
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        grid.setItem(index, column, item)


class ReconciliationDialog(QDialog):
    saved = Signal()
    source = Signal(dict)

    def __init__(self, repository, account, end, parent=None):
        super().__init__(parent)
        self.repository = repository
        self.account = account
        self.view = None
        self.setWindowTitle('Conciliar cuenta — Nimbo')
        self.resize(950, 680)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 18)
        root.setSpacing(10)
        header = QHBoxLayout()
        header.addWidget(note('Conciliar · ' + account['name'], 'heading'), 1)
        self.history_button = QPushButton('Ver historial')
        self.history_button.clicked.connect(self.show_history)
        header.addWidget(self.history_button)
        root.addLayout(header)

        controls = QHBoxLayout()
        self.cutoff = date_edit()
        self.cutoff.setMinimumDate(QDate.fromString(account['opened_on'], 'yyyy-MM-dd'))
        self.cutoff.setDate(QDate(end.year, end.month, end.day))
        self.actual = amount()
        self.actual.setPlaceholderText('Escribe el saldo')
        self.actual.setAccessibleName('Saldo real en pesos')
        controls.addWidget(note('Fecha de corte'))
        controls.addWidget(self.cutoff)
        controls.addSpacing(16)
        cash = account['kind'] == 'cash'
        controls.addWidget(note('Efectivo contado · COP' if cash else 'Saldo del extracto · COP'))
        controls.addWidget(self.actual, 1)
        controls.addStretch()
        refresh = QPushButton('Actualizar')
        refresh.clicked.connect(self.refresh)
        controls.addWidget(refresh)
        root.addLayout(controls)

        totals = QHBoxLayout()
        self.balance = note('—', 'sectionValue')
        self.difference = note('—', 'sectionValue')
        self.progress = note('—', 'sectionValue')
        for label, field in (('Saldo en Nimbo', self.balance), ('Diferencia', self.difference),
                             ('Movimientos revisados', self.progress)):
            box, layout = card(label)
            layout.addWidget(field)
            totals.addWidget(box, 1)
        root.addLayout(totals)
        self.notice = note('')
        root.addWidget(self.notice)
        tools = QHBoxLayout()
        self.mark_all = QPushButton('Marcar todos')
        self.mark_all.clicked.connect(self.toggle_all)
        self.pending_only = QCheckBox('Solo sin revisar')
        self.pending_only.toggled.connect(self.filter_rows)
        self.origin = QPushButton('Ver origen')
        self.origin.clicked.connect(self.open_origin)
        tools.addWidget(self.mark_all)
        tools.addWidget(self.pending_only)
        tools.addStretch()
        tools.addWidget(self.origin)
        root.addLayout(tools)

        self.table = table(['Revisado', 'Fecha', 'Movimiento', 'Entrada · COP', 'Salida · COP'])
        for col, width in ((0, 100), (1, 125), (3, 160), (4, 160)):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.Interactive)
            self.table.setColumnWidth(col, width)
        root.addWidget(self.table, 1)
        self.comment = QLineEdit()
        self.comment.setPlaceholderText('Nota opcional · Por ejemplo, falta registrar una comisión del banco')
        self.comment.setMaxLength(500)
        root.addWidget(self.comment)
        root.addWidget(note('La diferencia es el saldo real menos el saldo en Nimbo. Guardar la revisión conserva los saldos y movimientos originales.'))
        self.error = note('', 'error')
        root.addWidget(self.error)
        buttons = QHBoxLayout()
        cancel = QPushButton('Cerrar')
        cancel.clicked.connect(self.reject)
        self.save_button = QPushButton('Guardar revisión')
        self.save_button.setObjectName('primary')
        self.save_button.clicked.connect(self.save)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.save_button)
        root.addLayout(buttons)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)

        self.load()
        self.actual.textChanged.connect(self.update_totals)
        self.cutoff.dateChanged.connect(self.refresh)
        self.table.itemChanged.connect(self.item_changed)
        self.table.itemSelectionChanged.connect(self.update_origin)
        self.table.cellDoubleClicked.connect(lambda row, col: self.open_origin() if col else None)
        self.actual.setFocus()

    def load(self):
        self.view = self.repository.reconciliation(self.account['id'], self.cutoff.date().toPython())
        self.error.hide()
        self.checked = self.view['checked'].copy()
        value = self.view['actual']
        self.initial_text = '' if value is None else ('-' if value < 0 else '') + cents_text(abs(value))
        with QSignalBlocker(self.actual):
            self.actual.setText(self.initial_text)
        self.comment.setText(self.view['note'])
        self.balance.setText(format_cop(self.view['balance']))
        self.history_button.setEnabled(bool(self.view['history']))
        self.pending_only.setChecked(False)
        with QSignalBlocker(self.table):
            self.table.clearSelection()
            self.table.setRowCount(0)
            self.table.setRowCount(len(self.view['rows']))
            for i, row in enumerate(self.view['rows']):
                delta = row['delta']
                text = row['concept']
                if 'payment_id' in row:
                    text += ' · Pago #' + str(row['payment_id'])
                fill_row(self.table, i, ('', date.fromisoformat(row['date']).strftime('%d/%m/%Y'), text,
                                          format_cop(delta) if delta >= 0 else '—',
                                          format_cop(-delta) if delta < 0 else '—'))
                item = self.table.item(i, 0)
                item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                item.setCheckState(Qt.Checked if i in self.checked else Qt.Unchecked)
                self.table.item(i, 3 if delta >= 0 else 4).setForeground(QColor('#137844' if delta >= 0 else '#a36715'))
        self.filter_rows()
        self.update_origin()
        self.update_totals()

    def can_discard(self):
        if (self.initial_text == self.actual.text() and self.checked == self.view['checked']
                and self.comment.text() == self.view['note']):
            return True
        return QMessageBox.question(self, 'Revisión sin guardar', '¿Descartar los cambios de esta revisión?',
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def reject(self):
        if self.can_discard():
            super().reject()

    def refresh(self, *_):
        if self.can_discard():
            try:
                self.load()
                return
            except (StorageError, ValidationError) as exc:
                self.error.setText(error_text(exc))
                self.error.show()
        with QSignalBlocker(self.cutoff):
            self.cutoff.setDate(self.view['end'])

    def item_changed(self, item):
        if item.column() != 0:
            return
        if item.checkState() == Qt.Checked:
            self.checked.add(item.row())
        else:
            self.checked.discard(item.row())
        if self.pending_only.isChecked():
            self.table.setRowHidden(item.row(), item.row() in self.checked)
        self.update_origin()
        self.update_totals()

    def toggle_all(self):
        count = self.table.rowCount()
        mark = len(self.checked) < count
        self.checked = set(range(count)) if mark else set()
        with QSignalBlocker(self.table):
            for i in range(count):
                self.table.item(i, 0).setCheckState(Qt.Checked if mark else Qt.Unchecked)
        self.filter_rows()
        self.update_totals()

    def filter_rows(self):
        for i in range(self.table.rowCount()):
            self.table.setRowHidden(i, self.pending_only.isChecked() and i in self.checked)
        self.update_origin()

    def update_origin(self):
        row = selected_row(self.table)
        self.origin.setEnabled(row >= 0 and not self.table.isRowHidden(row))

    def open_origin(self):
        if self.origin.isEnabled():
            self.source.emit(self.view['rows'][selected_row(self.table)])

    def real_balance(self):
        text = self.actual.text().strip()
        if text.startswith('-') and self.view['kind'] == 'cash':
            raise ValidationError({'saldo': 'El efectivo contado no puede ser negativo.'})
        return -money(text[1:]) if text.startswith('-') else money(text)

    def update_totals(self):
        count = self.table.rowCount()
        self.progress.setText(f'{len(self.checked)} de {count}')
        self.mark_all.setEnabled(count > 0)
        self.mark_all.setText('Desmarcar todos' if count and len(self.checked) == count else 'Marcar todos')
        self.save_button.setEnabled(False)
        self.save_button.setText('Guardar pendiente')
        self.difference.setText('—')
        self.notice.setStyleSheet('color: #875500;')
        latest = next((h for h in self.view['history'] if h['cutoff'] <= str(self.view['end'])), None)
        if latest and latest['status'] == 'Revisar':
            self.notice.setText('El saldo inicial o los movimientos cambiaron. Vuelve a revisar este corte.')
        else:
            self.notice.setText('Marca los movimientos que comprobaste. Puedes guardar la revisión y retomarla más tarde.')
        if not self.actual.text().strip():
            return
        try:
            diff = self.real_balance() - self.view['balance']
        except ValidationError as exc:
            self.notice.setText(error_text(exc))
            return
        self.difference.setText(format_cop(diff))
        color = '#a36715' if diff else '#137844'
        self.difference.setStyleSheet(f'color: {color};')
        self.save_button.setEnabled(True)
        if not diff and len(self.checked) == count:
            self.notice.setStyleSheet('color: #137844;')
            self.notice.setText('Los saldos coinciden y todos los movimientos están revisados.')
            self.save_button.setText('Confirmar conciliación')

    def save(self):
        try:
            self.repository.save_reconciliation(self.view, self.real_balance(), self.checked, self.comment.text())
            self.saved.emit()
            self.accept()
        except (StorageError, ValidationError) as exc:
            self.error.setText(error_text(exc))
            self.error.show()

    def show_history(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('Historial de conciliaciones · ' + self.account['name'])
        dialog.resize(1040, 480)
        box = QVBoxLayout(dialog)
        box.addWidget(note('Doble clic para retomar la última revisión de esa fecha. «Revisar» indica que los datos cambiaron después del corte.'))
        grid = table(['Corte', 'Nimbo', 'Real', 'Diferencia', 'Sin revisar', 'Estado', 'Nota'])
        history = self.view['history']
        grid.setRowCount(len(history))
        for i, h in enumerate(history):
            fill_row(grid, i, (date.fromisoformat(h['cutoff']).strftime('%d/%m/%Y'), format_cop(h['balance']),
                               format_cop(h['actual']), format_cop(h['difference']), str(len(h['pending'])),
                               h['status'], h['note']))
            grid.item(i, 0).setToolTip(datetime.fromisoformat(h['saved_at']).astimezone().strftime('Guardado el %d/%m/%Y a las %H:%M'))
            grid.item(i, 5).setForeground(QColor('#137844' if h['status'] == 'Conciliado' else '#a36715'))
        box.addWidget(grid)
        grid.cellDoubleClicked.connect(lambda *_: dialog.accept())
        if dialog.exec() == QDialog.Accepted and selected_row(grid) >= 0:
            day = QDate.fromString(history[selected_row(grid)]['cutoff'], 'yyyy-MM-dd')
            if day < self.cutoff.minimumDate():
                QMessageBox.information(self, 'Corte anterior', 'Este corte es anterior al saldo inicial actual.')
            elif day != self.cutoff.date():
                self.cutoff.setDate(day)
            else:
                self.refresh()
