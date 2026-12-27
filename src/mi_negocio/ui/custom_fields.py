"""Controles compartidos para definir campos y capturar sus valores."""
from dataclasses import replace
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget, QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLineEdit,
    QPlainTextEdit, QComboBox, QCheckBox, QPushButton, QTableWidget, QTableWidgetItem, QHeaderView,
    QScrollArea, QFrame, QSizePolicy)
from ..custom_fields import Field, KINDS
from ..catalog import ValidationError
from ..storage import FieldError, StorageError
from .sales_widgets import AmountEdit, note, error_text
from .form_validation import check, show_field_error
from .selection import selected_row
from .style import STYLE


def footer(dialog, layout, title):
    row = QHBoxLayout()
    row.addStretch()
    cancel = QPushButton('Cancelar')
    cancel.clicked.connect(dialog.reject)
    row.addWidget(cancel)
    dialog.save = QPushButton(title)
    dialog.save.setObjectName('primary')
    row.addWidget(dialog.save)
    layout.addLayout(row)


class FieldEditor(QDialog):
    def __init__(self, repository, parent, field=None):
        super().__init__(parent)
        self.repo = repository
        self.original = field or Field('')
        self.setWindowTitle('Editar campo' if field else 'Agregar campo personalizado')
        self.setStyleSheet(STYLE)
        self.resize(570, 465)
        box = QVBoxLayout(self)
        box.addWidget(note(self.windowTitle(), 'sectionValue'))
        grid = QGridLayout()
        box.addLayout(grid)
        self.name = QLineEdit(self.original.name)
        self.name.setPlaceholderText('Ej. Despachado por')
        self.name.setMaxLength(60)
        self.kind = QComboBox()
        for key, caption in KINDS.items():
            self.kind.addItem(caption, key)
        self.kind.setCurrentIndex(self.kind.findData(self.original.kind))
        self.kind.setEnabled(field is None)
        self.kind.setToolTip('El tipo se conserva para respetar los datos guardados.')
        self.options = QPlainTextEdit()
        self.options.setPlainText('\n'.join(self.original.options))
        self.options.setPlaceholderText('Una opción por línea')
        self.options.setFixedHeight(78)
        self.default = QLineEdit(self.original.default)
        self.default.setPlaceholderText('Opcional')
        for i, (title, control) in enumerate([('Nombre', self.name), ('Tipo de campo', self.kind),
                                              ('Valor predeterminado', self.default)]):
            grid.addWidget(note(title, 'fieldHeading'), 0, i)
            grid.addWidget(control, 1, i)
            grid.setColumnStretch(i, 1)
            control.setAccessibleName(title)
        box.addWidget(self.options)
        self.options.setAccessibleName('Opciones de la lista')
        self.kind.currentIndexChanged.connect(self.adjust_options)
        self.adjust_options()
        box.addWidget(note('Dónde usarlo', 'cardTitle'))
        flags = QGridLayout()
        box.addLayout(flags)
        self.controls = {}
        for i, (key, title) in enumerate([
                ('on_form','Nueva venta'), ('in_list','Columna en Movimientos'),
                ('quick','Fila de venta'), ('searchable','Búsqueda y filtros'),
                ('receipt','Comprobante de venta'), ('report','Informe PDF de Ventas'),
                ('required','Obligatorio al crear la venta'), ('active','Campo activo')]):
            control = QCheckBox(title)
            flags.addWidget(control, i//2, i%2)
            control.setChecked(getattr(self.original, key))
            self.controls[key] = control
        self.controls['required'].toggled.connect(self.require_inputs)
        self.require_inputs(self.original.required)
        box.addWidget(note('Los importes son informativos. Los campos inactivos conservan sus datos.'))
        self.error = note('', 'error')
        box.addWidget(self.error)
        box.addStretch()
        footer(self, box, 'Guardar campo')
        self.save.clicked.connect(self.persist)

    def adjust_options(self):
        key = self.kind.currentData()
        self.options.setVisible(key == 'choice')
        self.default.setPlaceholderText({'bool':'Sí o No', 'date':'dd/mm/aaaa', 'choice':'Una de las opciones',
                                         'money':'Ej. 25.000,00'}.get(key, 'Opcional'))

    def require_inputs(self, required):
        for key in ('on_form', 'quick'):
            if required:
                self.controls[key].setChecked(True)
            self.controls[key].setEnabled(not required)

    def persist(self):
        field = replace(self.original, name=self.name.text(), kind=self.kind.currentData(),
                        default=self.default.text(), options=tuple(self.options.toPlainText().splitlines()),
                        **{key:c.isChecked() for key,c in self.controls.items()})
        try:
            self.result_field = self.repo.save(field)
        except FieldError as exc:
            show_field_error(self, exc, self.error, name=self.name, options=self.options, default=self.default)
            return
        except StorageError as exc:
            self.error.setText(str(exc))
            self.error.show()
            return
        self.accept()


class FieldsPanel(QWidget):
    changed = Signal()

    def __init__(self, repository):
        super().__init__()
        self.repo = repository
        box = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(note('Campos personalizados', 'cardTitle'), 1)
        self.add = QPushButton('+ Agregar campo')
        self.add.setObjectName('primary')
        self.add.clicked.connect(lambda: self.edit())
        row.addWidget(self.add)
        box.addLayout(row)
        box.addWidget(note('Crea columnas como «Despachado por» o «Lugar de despacho». '
                           'Haz doble clic en una celda de Movimientos para completar el dato.'))
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['Nombre','Tipo','En la tabla','Estado'])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setColumnWidth(1, 154)
        self.table.setColumnWidth(2, 105)
        self.table.setColumnWidth(3, 98)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(42)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        box.addWidget(self.table, 1)
        bottom = QHBoxLayout()
        self.error = note('', 'error')
        bottom.addWidget(self.error, 1)
        self.change = QPushButton('Editar')
        self.active = QPushButton('Desactivar')
        bottom.addWidget(self.change)
        bottom.addWidget(self.active)
        box.addLayout(bottom)
        self.change.clicked.connect(lambda: self.edit(self.selected()))
        self.active.clicked.connect(self.toggle)
        self.table.itemSelectionChanged.connect(self.selection)
        self.table.cellDoubleClicked.connect(lambda row, col: self.edit(self.fields[row]))
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def selected(self):
        row = selected_row(self.table)
        return self.fields[row] if 0 <= row < len(self.fields) else None

    def selection(self):
        field = self.selected()
        self.change.setEnabled(bool(field))
        self.active.setEnabled(bool(field))
        self.active.setText('Activar' if field and not field.active else 'Desactivar')

    def refresh(self, selected=None):
        self.table.clearSelection()
        self.fields = self.repo.list(True)
        self.table.setRowCount(len(self.fields))
        for i, field in enumerate(self.fields):
            for j, value in enumerate((field.name, KINDS[field.kind], 'Sí' if field.in_list and field.active else 'No',
                                       'Activo' if field.active else 'Inactivo')):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(i, j, item)
            if field.id == selected:
                self.table.selectRow(i)
        self.selection()

    def updated(self, field):
        self.error.clear()
        self.refresh(field.id)
        self.changed.emit()

    def edit(self, field=None):
        editor = self.editor = FieldEditor(self.repo, self, field)
        editor.accepted.connect(lambda: self.updated(editor.result_field))
        editor.open()

    def toggle(self):
        field = self.selected()
        if field:
            try:
                self.updated(self.repo.save(replace(field, active=not field.active)))
            except StorageError as exc:
                self.error.setText(str(exc))


class FieldsDialog(QDialog):
    def __init__(self, repo, parent):
        super().__init__(parent)
        self.setWindowTitle('Campos personalizados · Ventas')
        self.setStyleSheet(STYLE)
        self.resize(720, 450)
        layout = QVBoxLayout(self)
        self.panel = FieldsPanel(repo)
        layout.addWidget(self.panel)
        close = QPushButton('Cerrar')
        close.clicked.connect(self.accept)
        layout.addWidget(close, 0, Qt.AlignRight)


class ValuesForm(QWidget):
    def __init__(self, fields, values=None, columns=2):
        super().__init__()
        self.fields = fields
        self.previous = values
        self.inputs = {}
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        for i, f in enumerate(fields):
            value = f.default if values is None else values.get(f.key, '')
            if f.kind in ('bool','choice'):
                control = QComboBox()
                control.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                control.setMinimumContentsLength(10)
                control.addItem('Selecciona…', '')
                options = ('Sí','No') if f.kind == 'bool' else f.options
                for option in options:
                    control.addItem(option, option)
                if value and value not in options:
                    control.addItem(value, value)
                control.setCurrentIndex(control.findData(value))
            elif f.kind == 'long':
                control = QPlainTextEdit()
                control.setFixedHeight(80)
                control.setPlainText(value)
            else:
                control = AmountEdit(value) if f.kind == 'money' else QLineEdit(value)
                control.setPlaceholderText({'date':'dd/mm/aaaa', 'money':'Importe en COP',
                                            'number':'Ej. 12,5'}.get(f.kind, ''))
            self.inputs[f.key] = control
            control.setAccessibleName(f.name)
            control.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            label = f.name + (' *' if f.required and (values is None or value) else '')
            grid.addWidget(note(label, 'fieldHeading'), 2*(i//columns), i%columns)
            grid.addWidget(control, 2*(i//columns)+1, i%columns)
            grid.setColumnStretch(i%columns, 1)

    def values(self):
        result = {}
        for key, w in self.inputs.items():
            if isinstance(w, QComboBox):
                result[key] = w.currentData()
            elif isinstance(w, QPlainTextEdit):
                result[key] = w.toPlainText()
            else:
                result[key] = w.text()
        return result

    def validated(self, owner, error):
        values = self.values()
        issues = []
        for field in self.fields:
            raw = values[field.key]
            if self.previous is not None and raw == self.previous.get(field.key, ''):
                continue
            try:
                values[field.key] = field.normalize(raw)
            except ValueError as exc:
                issues.append((self.inputs[field.key], f'{field.name}: {exc}'))
        if issues:
            check(owner, issues, error, clear_message_on_edit=True)
            return None
        return values


class ValuesDialog(QDialog):
    def __init__(self, parent, fields, *, sales=None, sale=None):
        super().__init__(parent)
        self.setWindowTitle('Información adicional · ' + (f"Venta #{sale['id']}" if sale else 'Nueva venta'))
        self.setStyleSheet(STYLE)
        self.resize(520, min(540, 180 + 90*len(fields)))
        layout = QVBoxLayout(self)
        layout.addWidget(note(self.windowTitle(), 'cardTitle'))
        self.form = ValuesForm(fields, sale['custom_values'] if sale else None, columns=1)
        body = QWidget()
        body.setObjectName('saleBody')
        col = QVBoxLayout(body)
        col.addWidget(self.form)
        col.addStretch()
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        self.error = note('', 'error')
        layout.addWidget(self.error)
        footer(self, layout, 'Guardar datos' if sale else 'Continuar')
        self.save.setDefault(True)
        self.sales, self.sale = sales, sale
        self.save.clicked.connect(self.persist)
        if sale and (sale['cancelled_at'] or not sales.permissions()['edit']):
            self.form.setEnabled(False)
            self.save.hide()
        elif fields:
            next(iter(self.form.inputs.values())).setFocus()

    def persist(self):
        self.values = self.form.validated(self, self.error)
        if self.values is None:
            return
        if self.sale:
            try:
                self.sale = self.sales.update_fields(self.sale['id'], self.values, expected_sale=self.sale)
            except (ValidationError, StorageError) as exc:
                self.error.setText(error_text(exc))
                return
        self.accept()
