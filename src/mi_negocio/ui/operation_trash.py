"""Acciones compartidas por pedidos y gastos, con confirmación por registro."""
from PySide6.QtWidgets import QHBoxLayout, QMenu, QMessageBox, QPushButton, QVBoxLayout, QWidget

from ..operation_trash import OperationTrash
from ..storage import StorageError
from .numeric_spinbox import NumericSpinBox
from .row_menu import highlighted_action
from .sale_trash import TrashDialog, UndoOperation
from .sales_widgets import ToggleSwitch, note
from .style import ROW_MENU_STYLE, format_cop


def name(kind):
    return 'Compra' if kind == 'purchase' else 'Gasto'


class TrashSettings(QWidget):
    def __init__(self, db, kind):
        super().__init__()
        self.trash = OperationTrash(db, kind)
        plural = name(kind).lower() + 's'
        box = QVBoxLayout(self)
        box.addWidget(note('Papelera de ' + plural, 'cardTitle'))
        self.enabled = ToggleSwitch(f'Permitir enviar {plural} a la papelera')
        self.enabled.setChecked(self.trash.enabled())
        box.addWidget(self.enabled)
        row = QHBoxLayout()
        self.days = NumericSpinBox()
        self.days.setRange(1, 365)
        self.days.setKeyboardTracking(False)
        self.days.setValue(self.trash.days())
        self.days.setAccessibleName('Días en la papelera de ' + plural)
        row.addWidget(note(self.days.accessibleName()))
        row.addWidget(self.days)
        row.addStretch()
        box.addLayout(row)
        box.addWidget(note('El plazo se aplica a las próximas eliminaciones. Al vencer, ya no podrás recuperar el registro.'))
        message = ('La compra y sus pagos salen de los totales. Si ya recibiste los productos, se retiran las unidades disponibles. Las recepciones del inventario inicial o comprometidas en ventas y salidas están protegidas.'
                   if kind == 'purchase' else
                   'Se pueden eliminar gastos manuales y del cierre mensual. Los gastos automáticos se corrigen desde la venta, tarjeta o préstamo que los generó.')
        box.addWidget(note(message))
        self.error = note('', 'error')
        box.addWidget(self.error)
        box.addStretch()
        self.enabled.toggled.connect(self.toggle)
        self.days.valueChanged.connect(self.save_days)

    def toggle(self, enabled):
        try:
            if enabled and QMessageBox.warning(self, 'Habilitar eliminación',
                    'Los registros eliminados dejarán de contar en los totales. Solo podrás recuperarlos antes de que venza el plazo de la papelera. ¿Continuar?',
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                self.enabled.blockSignals(True)
                self.enabled.setChecked(False)
                self.enabled.blockSignals(False)
                return
            self.trash.set_enabled(enabled)
            self.error.clear()
        except StorageError as exc:
            self.enabled.blockSignals(True)
            self.enabled.setChecked(not enabled)
            self.enabled.blockSignals(False)
            self.error.setText(str(exc))

    def save_days(self, days):
        try:
            self.trash.set_days(days)
            self.error.clear()
        except StorageError as exc:
            self.days.blockSignals(True)
            self.days.setValue(self.trash.days())
            self.days.blockSignals(False)
            self.error.setText(str(exc))


def install_trash(page, repo, root, header, refresh):
    kind = repo.trash.kind
    page.undo = UndoOperation(page, repo.trash, name(kind), refresh)
    root.addWidget(page.undo)
    page.trash_button = QPushButton('Papelera')
    page.trash_button.setToolTip('Recuperar ' + name(kind).lower() + 's')
    header.addWidget(page.trash_button)

    def show_trash():
        if kind == 'purchase':
            title, help_text = 'Proveedor', 'Se recuperan el pedido, sus pagos y la recepción original, si la hubo.'
        else:
            title, help_text = 'Concepto', 'Se recuperan el gasto, su estado de pago y su vínculo con el cierre mensual.'
        TrashDialog(page, page.undo, title, help_text, repo.trash.enabled()).open()

    page.trash_button.clicked.connect(show_trash)


def blocked(repo, row):
    module = name(repo.trash.kind) + 's'
    if row.get('origin', 'manual') != 'manual':
        source = {'loan': 'Préstamos', 'sale': 'Ventas', 'card': 'Tarjetas'}[row['origin']]
        return 'Este gasto es automático. Corrígelo desde ' + source + '.'
    if not repo.trash.enabled():
        return f'Activa la eliminación en Configuración → {module} → Permisos.'
    if row.get('receipt'):
        from ..inventory_repository import receipt_reversal_block
        reason = receipt_reversal_block(repo.connection, row['receipt']['id'])
        if reason:
            return reason
    return repo.trash.card_block(row)


def confirm_delete(parent, repo, row):
    purchase = repo.trash.kind == 'purchase'
    label = row['supplier'] if purchase else row['concept']
    amount = row['total_cents'] if purchase else row['amount_cents']
    message = ('Se excluirán el pedido y sus pagos de los totales.' if purchase else
               'Se excluirán el gasto y su pago de los totales.')
    if row.get('receipt') and repo.connection.execute('SELECT initialized FROM inventory_state WHERE id=1').fetchone()[0]:
        message += ' Se retirarán del inventario todas las unidades recibidas de esta compra.'
    title = name(repo.trash.kind)
    answer = QMessageBox.warning(parent, 'Enviar a la papelera',
        f"{title} #{row['id']} · {label} · {format_cop(amount)}\n{message}\n"
        f"Podrás recuperar el registro durante {repo.trash.days()} días. ¿Continuar?",
        QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
    if answer != QMessageBox.Yes:
        return False
    try:
        repo.delete(row['id'], expected_revision=row['revision'])
        return True
    except StorageError as exc:
        QMessageBox.warning(parent, 'No se pudo enviar a la papelera', str(exc))
        return False


def delete_button(dialog, repo, get_row):
    button = QPushButton('Eliminar ' + name(repo.trash.kind).lower())
    button.setObjectName('deleteOperation')
    button.setAutoDefault(False)
    reason = blocked(repo, get_row() if repo.trash.kind == "expense" else {})
    button.setEnabled(not reason)
    button.setToolTip(reason or 'Enviar a la papelera')

    def remove():
        row = get_row()
        if confirm_delete(dialog, repo, row):
            dialog.accept()
            dialog.deleted.emit(row['id'])

    button.clicked.connect(remove)
    return button


def operation_menu(page, repo, row, open_detail):
    menu = QMenu(page)
    menu.setToolTipsVisible(True)
    menu.setStyleSheet(ROW_MENU_STYLE)
    title = name(repo.trash.kind).lower()
    menu.addAction('Ver ' + title).triggered.connect(open_detail)
    if repo.trash.kind == 'expense' and row.get('origin') == 'manual':
        template = menu.addAction('Guardar como plantilla')
        template.setEnabled(not row['cancelled'])
        template.triggered.connect(lambda: page.template_button.from_expense(row['source_id']))
    if repo.trash.kind == 'purchase':
        add = menu.addAction('Agregar productos al pedido')
        reason = page.order_block(row)
        add.setEnabled(not reason)
        add.setToolTip(reason or 'Agregar productos al mismo pedido')
        add.triggered.connect(lambda: page._open(row['id'], add_product=True))
        if row['internal_note'] or not row['cancelled_at']:
            label = 'Editar' if row['internal_note'] else 'Agregar'
            if row['cancelled_at']:
                label = 'Ver'
            menu.addAction(label + ' nota interna').triggered.connect(lambda: page.open_note(row))
        menu.addSeparator()
    reason = blocked(repo, row)
    if reason:
        item = menu.addAction('Eliminar ' + title)
        item.setEnabled(False)
        item.setToolTip(reason)
    else:
        item = highlighted_action(menu, 'Eliminar ' + title, '#ad2334', '#ffe6e9')

        def remove():
            if confirm_delete(page, repo, row):
                page.undo.refresh()
                page.undo.offer(row['id'])

        item.triggered.connect(remove)
    return menu
