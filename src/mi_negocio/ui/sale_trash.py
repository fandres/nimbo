"""Recuperación de ventas, compras y gastos desde el aviso o la papelera."""
from datetime import datetime
from PySide6.QtCore import QTimer, Qt, Signal, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QColor, QShortcut, QKeySequence
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QGraphicsDropShadowEffect,
    QHBoxLayout, QHeaderView, QLabel, QStyle,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..sale_trash import RestoreCostChange
from ..storage import StorageError
from .sales_widgets import note
from .style import format_cop


def delete_tip(permissions, has_returns):
    if has_returns:
        return 'Esta venta tiene devoluciones y no se puede eliminar.'
    if not permissions['delete']:
        return 'Para eliminar ventas, activa «Permitir enviar ventas a la papelera» en Configuración → Ventas → Permisos.'
    return 'Envía la venta a la papelera. Puedes recuperarla hasta que venza el plazo configurado.'


class UndoOperation(QFrame):
    offered = Signal()

    def __init__(self, page, trash, name, refresh):
        super().__init__(page)
        self.trash = trash
        self.name = name
        self.refresh = refresh
        self.page = page
        self.key = None
        self.setObjectName('undoSale')
        self.setStyleSheet("""
            QFrame#undoSale {background:#e4f7f3; border:1px solid #a3dfd3; border-radius:8px;}
            QPushButton#undoAction {background:#007568; color:white; border:2px solid #007568;}
            QPushButton#undoAction:hover {background:#006155; border-color:#006155;}
            QPushButton#undoAction:pressed {background:#004c43;}
            QPushButton#undoAction:focus {border-color:#103e42;}
        """)
        layout = QHBoxLayout(self)
        self.message = QLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.message, 1)
        self.button = QPushButton('Deshacer · Ctrl+Z')
        self.button.setObjectName('undoAction')
        glow = QGraphicsDropShadowEffect(self.button)
        glow.setOffset(0, 0)
        glow.setBlurRadius(16)
        glow.setColor(QColor(0, 151, 132, 0))
        self.button.setGraphicsEffect(glow)
        self.pulse = QPropertyAnimation(glow, b'color', self)
        self.pulse.setDuration(850)
        self.pulse.setLoopCount(2)
        self.pulse.setEasingCurve(QEasingCurve.InOutSine)
        self.pulse.setStartValue(QColor(0, 151, 132, 0))
        self.pulse.setKeyValueAt(0.5, QColor(0, 151, 132, 220))
        self.pulse.setEndValue(QColor(0, 151, 132, 0))
        self.button.clicked.connect(self.undo)
        layout.addWidget(self.button)
        close = QPushButton('Cerrar')
        close.clicked.connect(self.dismiss)
        layout.addWidget(close)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.dismiss)
        self.shortcut = QShortcut(QKeySequence('Ctrl+Z'), self)
        self.shortcut.setAutoRepeat(False)
        self.shortcut.activated.connect(self.undo)
        self.dismiss()

    def offer(self, key):
        self.key = key
        self.offered.emit()
        self.message.setText(f'{self.name} #{key} en la papelera. Puedes deshacer durante 30 segundos.')
        self.show()
        self.shortcut.setEnabled(True)
        self.timer.start(30000)
        self.pulse.stop()
        hints = QApplication.styleHints()
        accessibility = hints.accessibility() if hasattr(hints, 'accessibility') else None
        reduced = (hasattr(accessibility, 'motionPreference')
                   and accessibility.motionPreference().name == 'ReducedMotion')
        if not reduced and self.style().styleHint(QStyle.SH_Widget_Animation_Duration):
            self.pulse.start()

    def dismiss(self):
        self.timer.stop()
        self.pulse.stop()
        self.button.graphicsEffect().setColor(self.pulse.startValue())
        self.shortcut.setEnabled(False)
        self.key = None
        self.hide()

    def undo(self):
        if self.timer.isActive():
            self.restore(self.key)

    def restore(self, key):
        try:
            try:
                self.trash.restore(key)
            except RestoreCostChange as warning:
                def cost(value):
                    return format_cop(value) if value is not None else 'Sin costo conocido'

                details = '\n'.join(f'{name} · {cost(before)} → {cost(after)}'
                                    for name, before, after in warning.changes)
                answer = QMessageBox.question(
                    self.window(), 'Cambio de costo al restaurar',
                    f'Para restaurar la venta #{key} se necesitan unidades de otro lote. '
                    f'El costo de estos productos cambiará y puede afectar la rentabilidad.\n\n'
                    f'{details}\n\n¿Restaurar con el nuevo costo?',
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                if answer != QMessageBox.Yes:
                    return False
                self.trash.restore(key, confirmed_costs=warning.confirmation)
        except StorageError as error:
            QMessageBox.warning(self.window(), 'No se pudo recuperar el registro', str(error))
            return False
        if self.key == key:
            self.dismiss()
        self.refresh()
        return True


class TrashDialog(QDialog):
    def __init__(self, page, undo, description, help_text, enabled):
        super().__init__(page)
        self.page = page
        self.undo = undo
        self.name = undo.name
        self.setAttribute(Qt.WA_DeleteOnClose)
        title = f'Papelera de {self.name.lower()}s'
        self.setWindowTitle(title + ' — Nimbo')
        self.resize(920, 460)
        layout = QVBoxLayout(self)
        heading = QHBoxLayout()
        heading.addWidget(note(title, 'heading'), 1)
        self.permissions_button = QPushButton('Configurar permisos')
        self.permissions_button.clicked.connect(self.open_permissions)
        heading.addWidget(self.permissions_button)
        layout.addLayout(heading)
        if not enabled:
            layout.addWidget(note('La eliminación está desactivada. Puedes activarla en Configurar permisos.'))
        layout.addWidget(note(help_text))
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels([self.name, 'Fecha', description, 'Total · COP', 'En papelera desde', 'Vence'])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.Stretch)
        header.setMinimumSectionSize(85)
        layout.addWidget(self.table)
        footer = QHBoxLayout()
        self.status = note('')
        footer.addWidget(self.status, 1)
        close = QPushButton('Cerrar')
        close.clicked.connect(self.reject)
        footer.addWidget(close)
        self.restore_button = QPushButton('Restaurar ' + self.name.lower())
        self.restore_button.setObjectName('primary')
        self.restore_button.setEnabled(False)
        self.restore_button.clicked.connect(self.restore)
        self.table.itemSelectionChanged.connect(
            lambda: self.restore_button.setEnabled(bool(self.table.selectedItems())))
        footer.addWidget(self.restore_button)
        layout.addLayout(footer)
        self.refresh()

    def open_permissions(self):
        self.accept()
        self.page.permissions_requested.emit()

    def refresh(self):
        self.table.setRowCount(0)
        try:
            rows = self.undo.trash.list()
        except StorageError as error:
            self.status.setText(str(error))
            return
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            values = [f"#{row['record_id']}", row['occurred_on'], row['label'], format_cop(row['total_cents'])]
            values.extend(datetime.fromtimestamp(row[k]).strftime('%d/%m/%Y %H:%M')
                          for k in ('deleted_at', 'expires_at'))
            for j, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(Qt.UserRole, row['record_id'])
                item.setToolTip(value)
                self.table.setItem(i, j, item)
        self.status.setText('Selecciona un registro para recuperarlo antes de que venza.' if rows else 'La papelera está vacía.')

    def restore(self):
        items = self.table.selectedItems()
        if items:
            key = items[0].data(Qt.UserRole)
            if self.undo.restore(key):
                self.refresh()
                self.status.setText(f'Se recuperó el registro #{key}.')


class SaleTrashDialog(TrashDialog):
    def __init__(self, page):
        super().__init__(page, page.undo_sale, 'Cliente',
            'Se recuperan los cobros y el estado original. Se recalculan los costos por orden de venta. '
            'Si hace falta otro lote con un costo distinto, podrás revisarlo antes de confirmar.',
            page.sales.permissions()['delete'])
