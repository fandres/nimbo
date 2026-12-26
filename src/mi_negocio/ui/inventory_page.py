from .numeric_spinbox import NumericSpinBox as QSpinBox
"""Inventario visible, puesta en marcha y ajustes explícitos con historial."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget,QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,
    QPushButton,QTableWidget,QTableWidgetItem,QHeaderView,QCheckBox,QComboBox,
    QRadioButton,QMessageBox,QDialogButtonBox,QFormLayout)
from .form_validation import check, required
from ..storage import StorageError
from .sales_widgets import note
from .style import STYLE


def table(headers):
    result=QTableWidget(0,len(headers));result.setHorizontalHeaderLabels(headers)
    result.verticalHeader().hide();result.verticalHeader().setDefaultSectionSize(48)
    result.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    result.horizontalHeader().setSectionResizeMode(1,QHeaderView.Stretch)
    result.setEditTriggers(QTableWidget.NoEditTriggers);result.setSelectionBehavior(QTableWidget.SelectRows)
    result.setSelectionMode(QTableWidget.SingleSelection)
    return result


class InventorySetup(QDialog):
    def __init__(self, repository, parent=None):
        super().__init__(parent);self.repository=repository;self.preview=repository.preview()
        self.setWindowTitle('Iniciar inventario');self.resize(980,660);self.setStyleSheet(STYLE)
        root=QVBoxLayout(self);root.setContentsMargins(24,20,24,20);root.setSpacing(12)
        root.addWidget(note('Confirma tu inventario inicial','heading'))
        root.addWidget(note('Este paso se realiza una sola vez por base de datos. Las ventas anteriores no se descontarán.'))
        self.physical=QRadioButton('Confirmar existencias actuales por modelo · recomendado');self.physical.setChecked(True)
        self.physical.setStyleSheet('QRadioButton {background:#eaf0ff;color:#244fb8;padding:14px;border-radius:10px;font-weight:600;}')
        self.receipts=QRadioButton('Usar las compras recibidas registradas');root.addWidget(self.physical);root.addWidget(self.receipts)
        root.addWidget(note('Revisa también los modelos inactivos. En tránsito no significa disponible. Un cero confirma que no tienes unidades.'))
        self.table=table(['Código','Modelo','Compras recibidas','Existencias iniciales']);root.addWidget(self.table,1)
        self.table.setRowCount(len(self.preview['rows']));self.counts={}
        for index,row in enumerate(self.preview['rows']):
            for col,value in enumerate([row['code'],row['name']+(' · inactivo' if not row['active'] else ''),str(row['received'])]):self.table.setItem(index,col,QTableWidgetItem(value))
            count=QSpinBox();count.setRange(0,999999999);count.setAccessibleName('Existencias iniciales de '+row['name'])
            self.table.setCellWidget(index,3,count);self.counts[row['id']]=count
        self.physical_counts={key:0 for key in self.counts}
        self.receipts.toggled.connect(self.change_mode)
        self.reviewed=QCheckBox('Revisé todas las cantidades, incluidos los ceros. Confirmar iniciará el control de stock.');root.addWidget(self.reviewed)
        self.error=note('','error');root.addWidget(self.error)
        buttons=QHBoxLayout();later=QPushButton('Configurar después');later.clicked.connect(self.reject)
        self.confirm=QPushButton('Confirmar e iniciar inventario');self.confirm.setObjectName('primary');self.confirm.setEnabled(False)
        self.reviewed.toggled.connect(self.confirm.setEnabled);self.confirm.clicked.connect(self.persist)
        buttons.addWidget(later);buttons.addStretch();buttons.addWidget(self.confirm);root.addLayout(buttons)

    def change_mode(self, received):
        for row in self.preview['rows']:
            widget=self.counts[row['id']]
            if received:self.physical_counts[row['id']]=widget.value()
            widget.setValue(row['received'] if received else self.physical_counts[row['id']]);widget.setEnabled(not received)
        self.reviewed.setChecked(False)

    def persist(self):
        if not self.reviewed.isChecked():return
        try:
            self.repository.initialize('physical' if self.physical.isChecked() else 'receipts',
                {key:widget.value() for key,widget in self.counts.items()},expected_token=self.preview['token'])
            self.accept()
        except StorageError as error:self.error.setText(str(error))


class InventoryAdjustment(QDialog):
    def __init__(self, repository, row, parent=None):
        super().__init__(parent);self.repository=repository;self.row=row;self.revision=row['revision']
        self.setWindowTitle('Ajustar existencias');self.resize(600,350);self.setStyleSheet(STYLE)
        root=QVBoxLayout(self);root.addWidget(note(row['code']+' · '+row['name'],'cardTitle'))
        root.addWidget(note(f"Existencias actuales: {row['available']}. Este ajuste modifica el stock, no compras, ventas ni dinero."))
        form=QFormLayout();self.quantity=QSpinBox();self.quantity.setRange(0,999999999);self.quantity.setValue(row['available'])
        self.reason=QLineEdit();self.reason.setPlaceholderText('Explica por qué corriges las existencias')
        form.addRow('Nuevo stock',self.quantity);form.addRow('Motivo obligatorio',self.reason);root.addLayout(form)
        self.error=note('','error');root.addWidget(self.error)
        buttons=QDialogButtonBox(QDialogButtonBox.Cancel);buttons.rejected.connect(self.reject)
        save=buttons.addButton('Revisar y guardar ajuste',QDialogButtonBox.AcceptRole);save.setObjectName('primary');save.clicked.connect(self.persist);root.addWidget(buttons)

    def persist(self):
        if not check(self,[required(self.reason,'el motivo del ajuste')],self.error):return
        quantity=self.quantity.value();old=self.row['available']
        response=QMessageBox.question(self,'Confirmar modificación del inventario',
            f"¿Estás seguro de modificar el stock de {self.row['code']} · {self.row['name']}?\n\nActual: {old}\nNuevo: {quantity}\nDiferencia: {quantity-old:+d}\nMotivo: {self.reason.text().strip()}",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
        if response!=QMessageBox.Yes:return
        try:self.repository.adjust(self.row['id'],quantity,self.reason.text(),expected_revision=self.revision);self.accept()
        except StorageError as error:self.error.setText(str(error))


class InventorySettings(QWidget):
    changed=Signal()
    def __init__(self, repository, parent=None):
        super().__init__(parent);self.repository=repository;root=QVBoxLayout(self)
        root.addWidget(note('Ajustes manuales de existencias','cardTitle'))
        self.enabled = QCheckBox('Permitir editar el inventario manualmente')
        root.addWidget(self.enabled)
        root.addWidget(note('Desactivado por defecto. Actívalo para corregir diferencias después de contar '
                            'las unidades físicas. Cada ajuste requiere un motivo y queda en el historial del producto.'))
        self.warning = note('Atención · Ajustes manuales activos\n'
                            'Las unidades que agregues quedarán sin costo de compra y pueden afectar '
                            'el cálculo de la rentabilidad. Si también registras la compra, contarás las unidades dos veces. '
                            'Desactiva esta opción al terminar la corrección.')
        self.warning.setStyleSheet('QLabel { background: #fff3df; color: #844300; border: 1px solid #f1ce90; '
                                   'border-radius: 8px; padding: 10px; }')
        self.warning.hide()
        root.addWidget(self.warning)
        root.addWidget(note('En Inventario, selecciona un producto para configurar su mínimo o, si habilitaste '
                            'la edición, pulsa «Ajustar existencias» e indica el nuevo total.'))
        self.error=note('','error');root.addWidget(self.error);root.addStretch()
        self.refresh();self.enabled.toggled.connect(self.persist)

    def refresh(self):
        try:
            self.enabled.blockSignals(True);self.enabled.setChecked(bool(self.repository.state()['adjustments_enabled']))
            self.warning.setVisible(self.enabled.isChecked())
        except StorageError as error:self.error.setText(str(error))
        finally:self.enabled.blockSignals(False)

    def persist(self, enabled):
        try:
            self.repository.set_adjustments_enabled(enabled)
            self.warning.setVisible(enabled)
            self.error.clear()
            self.changed.emit()
        except StorageError as error:self.error.setText(str(error));self.refresh()


class InventoryMinimum(QDialog):
    def __init__(self, repository, row, parent=None):
        super().__init__(parent);self.repository=repository;self.product_id=row['id']
        self.setWindowTitle('Mínimo de inventario — Nimbo');self.setStyleSheet(STYLE);self.resize(520,280)
        root=QVBoxLayout(self);root.addWidget(note(row['code']+' · '+row['name'],'cardTitle'))
        self.enabled=QCheckBox('Avisar cuando llegue al mínimo o quede por debajo')
        self.enabled.setChecked(row['minimum_quantity'] is not None);root.addWidget(self.enabled)
        self.quantity=QSpinBox();self.quantity.setRange(0,999999999);self.quantity.setValue(row['minimum_quantity'] or 0)
        self.quantity.setEnabled(self.enabled.isChecked());self.enabled.toggled.connect(self.quantity.setEnabled)
        form=QFormLayout();form.addRow('Mínimo de unidades',self.quantity);root.addLayout(form)
        root.addWidget(note('Cero avisa al agotarse. Se usa el disponible real; las unidades en tránsito no cuentan. Desactivar conserva tus existencias.'))
        self.error=note('','error');root.addWidget(self.error)
        buttons=QDialogButtonBox(QDialogButtonBox.Cancel);buttons.rejected.connect(self.reject)
        save=buttons.addButton('Guardar mínimo',QDialogButtonBox.AcceptRole);save.setObjectName('primary');save.clicked.connect(self.persist);root.addWidget(buttons)

    def persist(self):
        try:
            self.repository.set_minimum(self.product_id,self.quantity.value() if self.enabled.isChecked() else None)
            self.accept()
        except StorageError as error:self.error.setText(str(error))


class ReplenishmentDialog(QDialog):
    def __init__(self, repository, parent):
        super().__init__(parent)
        self.repository = repository
        self.setWindowTitle('Reposición y rotación')
        self.resize(min(1200, parent.window().width()), min(650, parent.window().height()))
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(10)
        root.addWidget(note('Reposición y rotación', 'heading'))
        controls = QHBoxLayout()
        self.period = QComboBox()
        self.period.setAccessibleName('Período de análisis')
        for days in (30, 60, 90):
            self.period.addItem(f'Últimos {days} días', days)
        self.filter = QComboBox()
        self.filter.setAccessibleName('Filtrar productos')
        self.filter.addItem('Todos los productos activos', None)
        self.filter.addItem('Con compra sugerida', 'suggested')
        self.filter.addItem('Sin movimiento', 'idle')
        controls.addWidget(self.period)
        controls.addWidget(self.filter)
        self.summary = note('')
        controls.addWidget(self.summary, 1)
        root.addLayout(controls)
        self.table = table(['Código', 'Producto', 'Ventas netas', 'Disponible', 'En tránsito',
                            'Mínimo', 'Sugerido', 'Último registro', 'Rotación'])
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.horizontalHeader().setMinimumSectionSize(74)
        root.addWidget(self.table, 1)
        root.addWidget(note('Sugerido para 30 días · Se proyectan las unidades vendidas en el período, '
                            'descontando devoluciones y excluyendo ventas anuladas. Se suma el mínimo '
                            'y se restan las existencias disponibles y en tránsito.'))
        root.addWidget(note('Sin movimiento · Productos con existencias cuyo último cambio de cantidad '
                            'se registró antes del período. Esta consulta no genera pedidos.'))
        close = QPushButton('Cerrar')
        close.clicked.connect(self.accept)
        root.addWidget(close, 0, Qt.AlignRight)
        self.period.currentIndexChanged.connect(self.refresh)
        self.filter.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.table.setRowCount(0)
        try:
            rows = self.repository.replenishment(self.period.currentData())
        except StorageError as exc:
            self.summary.setText(str(exc))
            return
        key = self.filter.currentData()
        if key:
            rows = [r for r in rows if r[key]]
        self.summary.setText(f"{len(rows)} productos · {sum(r['suggested'] for r in rows)} unidades sugeridas")
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            state = 'Sin movimiento' if row['idle'] else 'Con movimiento' if row['last_movement'] and row['available'] else 'Sin stock'
            values = [row['code'], row['name'], row['net_units'], row['available'], row['in_transit'],
                      row['minimum_quantity'] if row['minimum_quantity'] is not None else '—',
                      row['suggested'], row['last_movement'] or '—', state]
            for j, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setToolTip(str(value))
                if j in range(2, 7):
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if j == 6 and value:
                    item.setForeground(QColor('#2445b8'))
                if j == 8 and row['idle']:
                    item.setForeground(QColor('#996000'))
                self.table.setItem(i, j, item)


class InventoryPage(QWidget):
    changed=Signal()
    adjustment_settings_requested = Signal()
    def __init__(self, repository, parent=None):
        super().__init__(parent);self.repository=repository;self.rows=[]
        root=QVBoxLayout(self);root.setContentsMargins(24,18,24,18);root.setSpacing(14)
        heading=QHBoxLayout();heading.addWidget(note('Inventario','heading'));heading.addStretch()
        self.planning_button = QPushButton('Reposición y rotación')
        self.planning_button.clicked.connect(self.open_planning)
        heading.addWidget(self.planning_button)
        self.setup=QPushButton('Configurar inventario');self.setup.setObjectName('primary');self.setup.clicked.connect(self.open_setup);heading.addWidget(self.setup);root.addLayout(heading)
        summary_row = QHBoxLayout()
        self.summary = note('', 'cardTitle')
        summary_row.addWidget(self.summary, 1)
        self.adjust_settings = QPushButton()
        self.adjust_settings.setObjectName('link')
        self.adjust_settings.clicked.connect(self.adjustment_settings_requested)
        summary_row.addWidget(self.adjust_settings)
        root.addLayout(summary_row)
        self.explanation=note('');root.addWidget(self.explanation)
        filters=QHBoxLayout();self.search=QLineEdit();self.search.setClearButtonEnabled(True);self.search.setPlaceholderText('Buscar por código o modelo');filters.addWidget(self.search,1)
        self.low_only=QCheckBox('Necesitan reposición');filters.addWidget(self.low_only);self.low_only.toggled.connect(self.refresh)
        refresh=QPushButton('Actualizar');refresh.clicked.connect(self.refresh);filters.addWidget(refresh);root.addLayout(filters)
        self.table=table(['Código','Modelo','Disponible','En tránsito','Recibidas¹','Vendidas²','Mínimo','Estado']);root.addWidget(self.table,1)
        self.table.setStyleSheet('QTableWidget::item { padding: 10px 4px; } '
                                 'QHeaderView::section { padding: 12px 3px; }')
        root.addWidget(note('¹ Recepciones vigentes registradas. ² Ventas netas desde el inicio del control. El disponible incluye el saldo inicial y los ajustes.'))
        actions=QHBoxLayout();self.history_button=QPushButton('Ver historial');self.history_button.clicked.connect(self.open_history)
        self.adjust_button=QPushButton('Ajustar existencias');self.adjust_button.clicked.connect(self.open_adjust)
        self.outflow_button=QPushButton('Registrar salida');self.outflow_button.setObjectName('primary');self.outflow_button.clicked.connect(self.open_outflow)
        self.outflows_button=QPushButton('Ver salidas');self.outflows_button.clicked.connect(self.open_outflows)
        self.minimum_button=QPushButton('Configurar mínimo');self.minimum_button.clicked.connect(self.open_minimum)
        actions.setSpacing(6)
        for button in (self.minimum_button, self.outflow_button, self.outflows_button,
                       self.history_button, self.adjust_button):
            button.setStyleSheet('QPushButton { padding: 9px 6px; }')
            actions.addWidget(button)
        actions.addStretch()
        root.addLayout(actions)
        self.error=note('','error');root.addWidget(self.error)
        self.search.textChanged.connect(self.refresh);self.table.itemSelectionChanged.connect(self.selection_changed);self.refresh()

    def refresh(self):
        try:
            previous = self.selected()
            self.state=self.repository.state();rows=self.repository.rows();query=self.search.text().strip().casefold()
            self.rows=[r for r in rows if query in (r['code']+' '+r['name']).casefold() and (not self.low_only.isChecked() or r['needs_restock'])]
            ready=self.state['initialized'];self.setup.setVisible(not ready)
            self.adjust_settings.setVisible(bool(ready))
            status = 'activos' if self.state['adjustments_enabled'] else 'desactivados'
            self.adjust_settings.setText(f'Ajustes manuales {status} · Configurar →')
            self.planning_button.setEnabled(bool(ready))
            self.summary.setText((f"Disponibles: {sum(r['available'] for r in rows)}" if ready else 'Inventario sin configurar')+f"   ·   En tránsito: {sum(r['in_transit'] for r in rows)}")
            self.explanation.setText('Las nuevas ventas descuentan stock; anularlas devuelve las unidades.' if ready else 'Confirma las existencias iniciales. Hasta entonces, las ventas no controlan ni descuentan stock.')
            self.table.setRowCount(0);self.table.setRowCount(len(self.rows))
            for index,row in enumerate(self.rows):
                values=[row['code'],row['name']+(' · inactivo' if not row['active'] else ''),str(row['available']) if ready else 'Sin confirmar',row['in_transit'],row['received'],row['sold'],row['minimum_quantity'] if row['minimum_quantity'] is not None else '—',('Agotado' if row['available']==0 else 'Reponer') if row['needs_restock'] else 'Inactivo' if not row['active'] else 'Sin alerta' if row['minimum_quantity'] is None else 'Sin confirmar' if not ready else 'Suficiente']
                for col,value in enumerate(values):self.table.setItem(index,col,QTableWidgetItem(str(value)))
                if ready:
                    self.table.item(index,2).setForeground(QColor('#b42332' if row['available']==0 else '#996000' if row['needs_restock'] else '#087544'))
                if row['needs_restock']:
                    for col in range(self.table.columnCount()):
                        self.table.item(index,col).setForeground(QColor('#b42332' if row['available']==0 else '#996000'))
                        self.table.item(index,col).setBackground(QColor('#fff3df'))
                    self.table.item(index,7).setToolTip('Disponible igual o inferior al mínimo. En tránsito no cuenta como disponible.')
                if previous and row['id'] == previous['id']:
                    self.table.selectRow(index)
            self.error.clear();self.selection_changed()
        except StorageError as error:self.error.setText(str(error))

    def selected(self):
        selected=self.table.selectionModel().selectedRows()
        index=selected[0].row() if selected else -1
        return self.rows[index] if 0<=index<len(self.rows) else None

    def selection_changed(self):
        row = self.selected()
        selected = row is not None
        self.minimum_button.setEnabled(selected)
        self.history_button.setEnabled(selected)
        self.adjust_button.setEnabled(bool(selected and self.state['initialized'] and self.state['adjustments_enabled']))
        if not self.state['initialized']:
            hint = 'Confirma primero las existencias iniciales en Configurar inventario.'
        elif not self.state['adjustments_enabled']:
            hint = 'Habilita los ajustes manuales en Configuración → Inventario.'
        elif not selected:
            hint = 'Selecciona el producto que quieres ajustar.'
        else:
            hint = 'Indica el total que contaste físicamente y el motivo de la corrección.'
        self.adjust_button.setToolTip(hint)
        self.outflow_button.setEnabled(bool(row and self.state['initialized'] and row['available']>0))
        self.outflow_button.setToolTip('Selecciona un producto con existencias para registrar consumo, uso personal, daño o pérdida.')
        self.outflows_button.setEnabled(bool(self.state['initialized']))

    def open_planning(self):
        self.planning_dialog = ReplenishmentDialog(self.repository, self)
        self.planning_dialog.open()

    def show_low_stock(self):
        self.search.clear();self.low_only.setChecked(True);self.refresh()

    def open_minimum(self):
        row=self.selected()
        if row is None:return
        self.minimum_dialog=InventoryMinimum(self.repository,row,self)
        self.minimum_dialog.accepted.connect(self.completed);self.minimum_dialog.open()

    def completed(self):self.refresh();self.changed.emit()

    def open_outflow(self):
        from ..inventory_outflows import OutflowsRepository
        from .inventory_outflows import OutflowDialog
        row=self.selected()
        if row is None:return
        try:
            self.outflow_dialog=OutflowDialog(OutflowsRepository(self.repository.connection),row['id'],self)
            self.outflow_dialog.accepted.connect(self.completed);self.outflow_dialog.open()
        except StorageError as error:self.error.setText(str(error))

    def open_outflows(self):
        from ..inventory_outflows import OutflowsRepository
        from .inventory_outflows import OutflowsDialog
        if not self.repository.state()['initialized']:return
        self.outflows_dialog=OutflowsDialog(OutflowsRepository(self.repository.connection),self)
        self.outflows_dialog.changed.connect(self.completed);self.outflows_dialog.open()

    def open_setup(self):
        try:
            if self.repository.state()['initialized']:return
            if getattr(self,'setup_dialog',None) is not None and self.setup_dialog.isVisible():return
            self.setup_dialog=InventorySetup(self.repository,self);self.setup_dialog.accepted.connect(self.completed);self.setup_dialog.open()
        except StorageError as error:self.error.setText(str(error))

    def open_adjust(self):
        row=self.selected()
        if row is None:return
        try:
            state=self.repository.state()
            if not state['initialized'] or not state['adjustments_enabled']:raise StorageError('Habilita los ajustes en Configuración → Inventario.')
            current=self.repository.adjustment_preview(row['id'])
            self.adjust_dialog=InventoryAdjustment(self.repository,current,self)
            self.adjust_dialog.accepted.connect(self.completed);self.adjust_dialog.open()
        except StorageError as error:self.error.setText(str(error))

    def open_history(self):
        row=self.selected()
        if row is None:return
        try:history=self.repository.history(row['id'])
        except StorageError as error:self.error.setText(str(error));return
        dialog=QDialog(self);dialog.setWindowTitle('Historial · '+row['name']);dialog.resize(950,520);dialog.setStyleSheet(STYLE)
        root=QVBoxLayout(dialog);root.addWidget(note(row['code']+' · '+row['name'],'cardTitle'))
        grid=table(['Registrado','Motivo','Cambio','Saldo']);root.addWidget(grid);grid.setRowCount(len(history));balance=0
        for index,entry in enumerate(history):
            balance+=entry['delta']
            for col,value in enumerate([entry['created_at'],entry['reason'],f"{entry['delta']:+d}",balance]):grid.setItem(index,col,QTableWidgetItem(str(value)))
        close=QPushButton('Cerrar');close.clicked.connect(dialog.accept);root.addWidget(close);self.history_dialog=dialog;dialog.open()
