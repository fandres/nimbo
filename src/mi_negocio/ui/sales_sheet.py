"""Consulta con filtros por columna e ingreso de filas en una sola ventana."""
from PySide6.QtCore import Qt, Signal, QSize, QTimer
from PySide6.QtGui import QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QFrame, QHeaderView, QHBoxLayout,
    QStyledItemDelegate, QLineEdit, QPushButton, QMenu, QMessageBox, QTableView, QVBoxLayout, QWidget,
)

from .. import sale_editing
from ..storage import StorageError
from .quick_entry_dialog import EntryRows
from .sales_entry import SaleSuggestions, SalesOptionsDelegate
from .sale_actions import SaleActions
from .sales_sheet_model import PRODUCT_COLUMNS, SalesSheetModel
from .sales_widgets import note
from .selection import selected_row
from .style import ROW_MENU_STYLE, format_cop


class FiltersHeader(QHeaderView):
    """Los editores permanecen alineados al redimensionar y desplazar la tabla."""
    def __init__(self, model, parent):
        super().__init__(Qt.Horizontal, parent)
        self.filters = {}
        self.setMinimumSectionSize(56)
        self.setDefaultAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        for key, label in model.labels.items():
            if key in model.custom and not model.custom[key].searchable:
                continue
            edit = QLineEdit(self.viewport())
            edit.setAccessibleName('Filtrar por ' + label)
            edit.setPlaceholderText('…' if key in ('id','quantity') else 'Filtrar…')
            edit.setToolTip(label + (' · Por ejemplo, >50000, <=10 o =0' if key in model.numeric else ''))
            edit.setStyleSheet('QLineEdit {padding: 3px 6px; min-height: 0; border-radius: 5px;}')
            self.filters[key] = edit
        self.keys = model.keys
        self.sectionResized.connect(self.align_filters)
        self.geometriesChanged.connect(self.align_filters)

    def sizeHint(self):
        return QSize(super().sizeHint().width(), 2*self.fontMetrics().height()+39)

    def paintSection(self, painter, rect, logicalIndex):
        super().paintSection(painter, rect.adjusted(0, 0, 0, -self.fontMetrics().height()-19), logicalIndex)

    def align_filters(self, *_):
        height = self.fontMetrics().height()+12
        for i, key in enumerate(self.keys):
            if key in self.filters:
                self.filters[key].setGeometry(self.sectionViewportPosition(i)+4,
                    self.height()-height-4, max(0,self.sectionSize(i)-8), height)

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.align_filters()


class SheetDelegate(QStyledItemDelegate):
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.palette.setColor(QPalette.HighlightedText, index.data(Qt.ForegroundRole))


class SalesGrid(QTableView):
    custom_width = 0

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            super().mouseDoubleClickEvent(event)
        else:
            event.ignore()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self.model():
            return
        widths = [56, 92, 98, 104, 56, 96, 96, 96, 150]
        extra = max(0, self.viewport().width() - sum(widths) - self.custom_width)
        for i, weight in [(2, 23), (3, 27), (5, 10), (6, 10), (7, 10), (8, 6)]:
            widths[i] += extra * weight // 100
        for i, width in enumerate(widths):
            self.setColumnWidth(i, width)


class SalesSheet(QWidget, EntryRows, SaleActions):
    saved = Signal()
    opening_failed = Signal(str)
    inline = True

    def __init__(self, page):
        super().__init__(page)
        self.sales, self.catalog, self.settings = page.sales, page.catalog, page.settings
        self.dialog = None
        self.target = None
        self.expiry = QTimer(self)
        self.expiry.setSingleShot(True)
        self.expiry.timeout.connect(self.refresh_access)
        self.form_layout = QVBoxLayout(self)
        self.form_layout.setContentsMargins(0,0,0,0)
        self.form_layout.setSpacing(6)
        self.init_entries(self.sales.connection, 'sales', page.preferences)
        self.build_registered(self.form_layout)
        self.error = note('', 'error')
        self.error.hide()
        self.form_layout.addWidget(self.error)
        self.table.setCurrentCell(0, 1)
        self.undo_sale = page.undo_sale
        self.template_button = page.template_button
        self.saved.connect(page.changed)
        self.update_entry_size()

    def restore_view(self, old):
        self.target = old.selected_id()
        self.validity_filter.blockSignals(True)
        self.validity_filter.setCurrentIndex(old.validity_filter.currentIndex())
        self.validity_filter.blockSignals(False)
        for key, edit in self.filters.items():
            if key in old.filters:
                edit.blockSignals(True)
                edit.setText(old.filters[key].text())
                edit.blockSignals(False)
        if old.dirty:
            self.table.setRowCount(0)
            self.records.clear()
            self.original.clear()
            for i, record in enumerate(old.records):
                values = {**self.defaults(), **old.payload(i)}
                self.add_row(payload=values)
                self.records[i] = record
                hidden = {k:v for k,v in values.items() if k not in dict(self.fields)}
                self.original[i] = {**self.defaults(), **old.original[i], **hidden}
                self.table.blockSignals(True)
                self.render_state(i)
                self.suggestions.restore(i, values)
                self.table.blockSignals(False)
        self.more_fields.setChecked(old.more_fields.isChecked())

    def entry_layout(self):
        self.entry_panel = QFrame()
        self.entry_panel.setObjectName('saleEntryPanel')
        self.entry_panel.setStyleSheet('''
            QFrame#saleEntryPanel {background:#e9efff; border:1px solid #a8bff6;
                                   border-left:4px solid #345de4; border-radius:10px;}
            QLabel#entryHeading {color:#2045ae; font-size:16px; font-weight:700;}
        ''')
        self.form_layout.addWidget(self.entry_panel)
        layout = QVBoxLayout(self.entry_panel)
        layout.setContentsMargins(11, 7, 9, 9)
        layout.setSpacing(6)
        return layout

    def option_delegate(self, key, options):
        return SalesOptionsDelegate(options, self.table, free_text=key in self.suggestions.free_text)

    def entry_toolbar(self, root):
        bar = QHBoxLayout()
        bar.addWidget(note('Registrar venta', 'entryHeading'))
        bar.addWidget(note('Tab para aceptar y avanzar · Sugerencias en verde · Ctrl+V para pegar'), 1)
        self.more_fields = QPushButton('Más campos')
        self.more_fields.setCheckable(True)
        self.more_fields.toggled.connect(self.update_entry_size)
        bar.addWidget(self.more_fields)
        add = QPushButton('+ Fila')
        add.clicked.connect(self.insert_blank)
        bar.addWidget(add)
        more = QPushButton('Filas ▾')
        menu = QMenu(more)
        menu.setStyleSheet(ROW_MENU_STYLE)
        self.selection_buttons = [menu.addAction('Duplicar fila', self.duplicate),
                                  menu.addAction('Quitar filas', self.remove_rows)]
        menu.addAction('Pegar desde Excel', self.paste)
        menu.addAction('Reintentar pendientes', lambda:self.persist(retry=True))
        more.clicked.connect(lambda:menu.exec(more.mapToGlobal(more.rect().bottomLeft())))
        bar.addWidget(more)
        bar.addWidget(self.save_button)
        root.addLayout(bar)

    def payload(self, row):
        values = super().payload(row)
        # Al reabrir un pendiente, sustituir solo lo que propuso Nimbo.
        suggested = [key for key, col in self.suggestions.columns.items()
                     if self.table.item(row, col).data(Qt.UserRole)]
        if suggested:
            values['_suggested'] = ','.join(suggested)
        else:
            values.pop('_suggested', None)
        return values

    def add_row(self, checked=False, record=None, payload=None, *, position=None):
        super().add_row(checked, record, payload, position=position)
        row = self.table.rowCount() - 1 if position is None else position
        values = record['payload'] if record else payload or {}
        self.suggestions.restore(row, values)

    def entry_footer(self, root):
        self.suggestions = SaleSuggestions(self)
        self.table.setStyleSheet("""
            QTableWidget {border:1px solid #b8c9f4; background:white; gridline-color:#dde5f5;
                          selection-background-color:#dae6ff; selection-color:#163679;}
            QTableWidget::item {padding:3px;}
            QHeaderView::section {background:#f5f8ff; color:#314e86; padding:5px 3px; font-weight:600;}
            QLineEdit, QComboBox {padding:3px; min-height:0;}
        """)
        self.table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.SelectedClicked |
                                   QAbstractItemView.EditKeyPressed | QAbstractItemView.AnyKeyPressed)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.horizontalHeader().setMinimumSectionSize(45)
        self.table.verticalHeader().setFixedWidth(33)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.horizontalHeader().setFixedHeight(31)
        self.table.horizontalScrollBar().rangeChanged.connect(self.adjust_height)
        self.table.model().rowsInserted.connect(self.adjust_height)
        self.table.model().rowsRemoved.connect(self.adjust_height)
        for label in (self.row_details, self.status):
            label.hide()
        self.row_details.setObjectName('error')
        self.table.currentCellChanged.connect(lambda *_: self.row_details.setVisible(bool(self.row_details.text())))
        self.table.itemChanged.connect(self.entry_changed)
        self.table.setToolTip('Una venta por fila. Usa Más campos antes de pegar si tus filas incluyen factura, IVA o datos de contacto.')

    def entry_changed(self, item):
        if item.column() < len(self.fields):
            self.suggestions.apply(item)
        if item.column() < len(self.fields) and self.fields[item.column()][0] == 'paid' and item.text().casefold() in ('si','sí','1','yes'):
            self.more_fields.setChecked(True)
        self.status.hide()

    def adjust_height(self, *_):
        count = max(1, min(3, self.table.rowCount()))
        self.table.setFixedHeight(33 + 36*count + (self.table.horizontalScrollBar().sizeHint().height()
                                                  if self.table.horizontalScrollBar().maximum() else 0))

    def update_entry_size(self, *_):
        expanded = self.more_fields.isChecked()
        self.more_fields.setText('Menos campos' if expanded else 'Más campos')
        for i, (key, _) in enumerate(self.fields):
            self.table.setColumnHidden(i, not expanded and i >= 8 and not key.startswith('custom_'))
        self.table.setColumnHidden(len(self.fields), not expanded)
        self.table.horizontalHeader().setStretchLastSection(not expanded)
        self.adjust_height()
        self.fit_entries()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_entries()

    def fit_entries(self):
        widths = [91, 104, 138, 49, 106, 112, 117, 74]
        available = self.width() - 61 - (16 if self.table.rowCount() > 3 else 0)
        custom_width = max(106, min(145, (available - sum(widths)) // max(1, len(self.custom))))
        for i, (key, _) in enumerate(self.fields):
            if key.startswith('custom_'):
                self.table.setColumnWidth(i, custom_width)
        extra = max(0, available - sum(widths) - custom_width * len(self.custom))
        for i, weight in [(1, 24), (2, 40), (4, 12), (5, 11), (6, 13)]:
            widths[i] += extra*weight//100
        for i,width in enumerate(widths):
            self.table.setColumnWidth(i,width)
        self.adjust_height()

    def insert_blank(self):
        self.add_row(position=0)
        self.table.setCurrentCell(0, 1)
        self.table.horizontalScrollBar().setValue(0)
        self.table.scrollToTop()
        self.table.setFocus()

    def remove_rows(self):
        super().remove_rows()
        if not self.records or self.records[0]:
            self.insert_blank()
        self.dirty = any(self.row_changed(i) for i in range(len(self.records)))

    def finish_batch(self, first_issue, posted, pending, failed):
        issue = self.records[first_issue[0]] if first_issue else None
        for i in reversed(range(len(self.records))):
            record = self.records[i]
            if (record and record['operation_id'] is not None) or (
                    not record and (not self.row_changed(i) or not any(self.payload(i).values()))):
                self.table.removeRow(i)
                self.records.pop(i)
                self.original.pop(i)
        self.insert_blank()
        if not failed:
            self.status.setText(f'{posted} ventas registradas · {pending} filas guardadas como pendientes.')
        self.status.show()
        if issue:
            if self.table.isColumnHidden(first_issue[1]):
                self.more_fields.setChecked(True)
            return self.records.index(issue), first_issue[1]

    def focus_entry(self, entry_id):
        for i, record in enumerate(self.records):
            if record and record['id'] == entry_id:
                self.table.setCurrentCell(i, 0)
                self.table.scrollToItem(self.table.item(i,0))
                self.table.setFocus()
                return

    def confirm_close(self):
        self.save_button.setFocus()
        if not self.dirty or not any(self.row_changed(i) for i in range(len(self.records))):
            return True
        return QMessageBox.question(self, 'Ventas sin guardar',
            'Hay filas sin guardar en Ventas registradas. ¿Cerrar y descartar esos cambios?',
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def build_registered(self, layout):
        tools = QHBoxLayout()
        self.validity_filter = QComboBox()
        self.validity_filter.addItem('Todas las ventas', None)
        self.validity_filter.addItem('Vigentes', False)
        self.validity_filter.addItem('Anuladas', True)
        tools.addWidget(self.validity_filter)
        self.hint = note('')
        self.reset_hint()
        tools.addWidget(self.hint, 1)
        clear = QPushButton('Limpiar filtros')
        clear.setObjectName('quietAction')
        clear.clicked.connect(self.clear_filters)
        tools.addWidget(clear)
        self.export_button = QPushButton('Exportar a Excel')
        self.export_button.setToolTip('Exporta las ventas visibles sin las notas internas.')
        self.export_button.clicked.connect(self.export)
        tools.addWidget(self.export_button)
        layout.addLayout(tools)
        self.model = SalesSheetModel(self.sales, self)
        self.grid = SalesGrid()
        self.grid.setModel(self.model)
        self.grid.setItemDelegate(SheetDelegate(self.grid))
        self.grid.setStyleSheet('''
            QTableView {background:white; border:1px solid #e2e8f1; gridline-color:#edf1f7;
                        selection-background-color:#e0eaff;}
            QTableView::item {padding:3px;}
            QHeaderView {background:#f8fafd;}
            QHeaderView::section {padding:4px 6px; color:#31486b;}
        ''')
        header = FiltersHeader(self.model, self.grid)
        self.grid.setHorizontalHeader(header)
        self.filters = header.filters
        self.grid.horizontalScrollBar().valueChanged.connect(header.align_filters)
        self.grid.verticalHeader().hide()
        self.grid.verticalHeader().setDefaultSectionSize(39)
        self.grid.setWordWrap(False)
        self.grid.setSelectionMode(QAbstractItemView.SingleSelection)
        self.grid.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.grid.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        for i in range(9, len(self.model.keys)):
            key = self.model.keys[i]
            width = max(120, min(250, header.fontMetrics().horizontalAdvance(self.model.labels[key])+20))
            if key == 'internal_note':
                width = 100
            self.grid.custom_width += width
            self.grid.setColumnWidth(i, width)
        header.setStretchLastSection(True)
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self.context_menu)
        self.grid.doubleClicked.connect(self.edit_cell)
        self.grid.selectionModel().selectionChanged.connect(self.selection_changed)
        self.menu_shortcut = QShortcut(QKeySequence('Shift+F10'), self.grid)
        self.menu_shortcut.setContext(Qt.WidgetShortcut)
        self.menu_shortcut.activated.connect(self.show_actions)
        layout.addWidget(self.grid, 1)
        self.totals = note('')
        layout.addWidget(self.totals)
        card = QFrame()
        card.setObjectName('card')
        row = QHBoxLayout(card)
        self.info = note('', 'subtitle')
        row.addWidget(self.info, 1)
        self.actions_button = QPushButton('Acciones ▾')
        self.actions_button.clicked.connect(self.show_actions)
        self.pay_button = QPushButton('Registrar abono')
        self.pay_button.setObjectName('primary')
        self.pay_button.clicked.connect(self.pay)
        row.addWidget(self.actions_button)
        row.addWidget(self.pay_button)
        layout.addWidget(card)
        for edit in self.filters.values():
            edit.textChanged.connect(self.apply_filters)
        self.validity_filter.currentIndexChanged.connect(self.apply_filters)

    def changed(self, *_):
        self.saved.emit()

    def refresh_registered(self):
        try:
            self.model.reload()
            self.refresh_choices()
        except StorageError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.schedule_expiry()
        self.apply_filters()
        self.target = None

    def schedule_expiry(self):
        self.expiry.stop()
        if self.model.next_deadline:
            delay = (self.model.next_deadline - sale_editing.now()).total_seconds()
            self.expiry.start(max(100, min(86_400_000, int(delay*1000)+50)))

    def refresh_access(self):
        self.model.refresh_access()
        self.grid.viewport().update()
        self.schedule_expiry()

    def clear_filters(self):
        for edit in self.filters.values():
            edit.blockSignals(True)
            edit.clear()
            edit.blockSignals(False)
        self.validity_filter.blockSignals(True)
        self.validity_filter.setCurrentIndex(0)
        self.validity_filter.blockSignals(False)
        self.apply_filters()

    def apply_filters(self, *_):
        key = self.target if self.target is not None else self.selected_id()
        self.error.hide()
        try:
            self.model.apply({k: edit.text().strip() for k,edit in self.filters.items()},
                             self.validity_filter.currentData())
        except ValueError as exc:
            self.error.setText(str(exc))
            self.error.show()
            self.model.reset_rows([])
            self.selection_changed()
            self.totals.clear()
            self.export_button.setEnabled(False)
            return
        self.export_button.setEnabled(bool(self.model.rows))
        active = [r['sale'] for r in self.model.rows if not r['sale']['cancelled_at']]
        total = sum(s['total_cents'] for s in active)
        pending = sum(s['pending_cents'] for s in active)
        summary = f'{len(self.model.rows)} de {len(self.model.all_rows)} ventas'
        self.totals.setText(f'{summary}   ·   Total vigente {format_cop(total)}   ·   Saldo {format_cop(pending)}')
        for i, item in enumerate(self.model.rows):
            if key == item['id']:
                self.grid.selectRow(i)
                self.reveal()
                break
        self.selection_changed()

    def reveal(self):
        self.grid.horizontalHeader().align_filters()
        if self.grid.currentIndex().isValid():
            self.grid.scrollTo(self.grid.currentIndex(), QAbstractItemView.PositionAtCenter)

    def selected_id(self):
        row = selected_row(self.grid)
        return self.model.rows[row]['id'] if row >= 0 else None

    def reset_hint(self):
        self.hint.setText('Doble clic para editar · Celdas grises de solo lectura · Clic derecho para más opciones')
        self.hint.setStyleSheet('')

    def selection_changed(self, *_):
        self.reset_hint()
        row = selected_row(self.grid)
        sale = self.model.rows[row]['sale'] if row >= 0 else None
        self.actions_button.setEnabled(bool(sale))
        self.pay_button.setEnabled(bool(sale and not sale['cancelled_at'] and sale['collection_pending_cents']
                                        and self.sales.permissions()['edit']))
        if not sale:
            self.info.setText('Selecciona una fila para ver sus datos y acciones.' if self.model.rows
                              else 'Sin ventas en esta vista.')
            return
        address = 'Sin envío'
        if sale['shipping_enabled']:
            address = 'Envío · ' + (sale['tracking_number'] or sale['destination_city'] or 'Sin guía')
        commission = format_cop(sale['actual_commission_cents'])
        self.info.setText(f"Venta #{sale['id']}  ·  {sale['customer_name'] or 'Sin nombre'}  ·  "
                          f"Factura {sale['invoice_ref'] or '—'}\n{sale['method_name']}  ·  "
                          f"{sale['account_name']}  ·  Comisión {commission}  ·  {address}")

    def pay(self):
        key = self.selected_id()
        if key is not None and self.pay_button.isEnabled():
            self.open_payment(key, partial=True)

    def context_menu(self, pos):
        index = self.grid.indexAt(pos)
        if index.isValid():
            self.grid.selectRow(index.row())
            self.show_actions(self.grid.viewport().mapToGlobal(pos))

    def show_actions(self, point=None):
        key = self.selected_id()
        if key is not None:
            menu = self.sale_menu(key)
            menu.exec(point or self.actions_button.mapToGlobal(self.actions_button.rect().topLeft()))
            menu.deleteLater()

    def edit_cell(self, index):
        if not index.isValid():
            return
        self.grid.selectRow(index.row())
        item = self.model.rows[index.row()]
        key = self.model.keys[index.column()]
        self.reset_hint()
        try:
            if self.model.next_deadline and self.model.next_deadline <= sale_editing.now():
                self.refresh_access()
            reason = self.model.blocked(item, key)
            if reason:
                self.hint.setText(f"Venta #{item['id']} · Solo lectura. {reason}")
                self.hint.setStyleSheet('color: #8b530a;')
                return
            if key in self.model.custom:
                self.open_values(item['id'], [self.model.custom[key]])
            elif key == 'internal_note':
                self.open_note(item['id'])
            elif key == 'pending':
                self.open_payment(item['id'], partial=True)
            elif key in PRODUCT_COLUMNS:
                from .sale_lines_dialog import SheetLinesDialog
                sale = self.sales.get(item['id'])
                blocked = self.sales.product_edit_block(sale, correction=True)
                if blocked:
                    self.refresh_registered()
                    self.hint.setText(f"Venta #{item['id']} · Solo lectura. {blocked}")
                    return
                self.dialog = SheetLinesDialog(self.sales, sale, key, self)
                self.dialog.accepted.connect(self.changed)
                self.dialog.open()
        except StorageError as exc:
            self.error.setText(str(exc))
            self.error.show()

    def export(self):
        picker = QFileDialog(self, 'Exportar ventas visibles', '', 'Excel (*.xlsx)')
        picker.setAcceptMode(QFileDialog.AcceptSave)
        picker.setDefaultSuffix('xlsx')
        picker.selectFile('Ventas.xlsx')
        if picker.exec():
            try:
                self.model.export(picker.selectedFiles()[0])
            except OSError as exc:
                self.error.setText(f'No se pudo guardar el archivo. {exc}')
                self.error.show()
