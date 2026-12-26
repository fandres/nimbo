"""Acciones comunes de Movimientos y la hoja de ventas, siempre por ID."""
from PySide6.QtWidgets import QMenu, QMessageBox

from ..storage import StorageError
from .customer_receipt import export_receipt
from .sale_detail_dialog import SaleDetailDialog
from .sale_dialog import SaleDialog
from .row_menu import highlighted_action
from .style import ROW_MENU_STYLE
from .sale_trash import delete_tip


class SaleActions:
    def open_note(self, key):
        from .sale_note import SaleNoteDialog
        if self.dialog and self.dialog.isVisible():
            self.dialog.raise_()
            return
        self.dialog = SaleNoteDialog(self.window(), sales=self.sales, sale=self.sales.get(key))
        self.dialog.accepted.connect(self.changed)
        self.dialog.open()

    def open_values(self, key, fields=None):
        from .custom_fields import ValuesDialog
        if self.dialog and self.dialog.isVisible():
            self.dialog.raise_()
            return
        self.dialog = ValuesDialog(self.window(), fields or self.sales.fields.list(),
                                   sales=self.sales, sale=self.sales.get(key))
        self.dialog.accepted.connect(self.changed)
        self.dialog.open()

    def sale_menu(self, key):
        sale = self.sales.get(key)
        permissions = self.sales.permissions()
        active = not sale['cancelled_at']
        editable = active and permissions['edit']
        has_returns = bool(self.sales.connection.execute(
            'SELECT 1 FROM customer_returns WHERE sale_id=?', (key,)).fetchone())
        menu = QMenu(self)
        menu.setStyleSheet(ROW_MENU_STYLE)
        menu.setToolTipsVisible(True)

        def group(title):
            sub = menu.addMenu(title)
            sub.setToolTipsVisible(True)
            return sub

        def action(parent, label, callback, enabled=True, tip='', tone=None):
            if tone and enabled:
                item = highlighted_action(parent, label, *tone)
            else:
                item = parent.addAction(label)
            item.setEnabled(enabled)
            item.triggered.connect(callback)
            if tip:
                item.setToolTip(tip)

        collect = editable and sale['collection_pending_cents'] > 0
        action(menu, 'Ver venta', lambda: self.open_sale_detail(key))
        action(menu, 'Registrar abono', lambda: self.open_payment(key, True), collect)
        action(menu, 'Cobrar saldo restante', lambda: self.open_payment(key, False), collect)
        menu.addSeparator()

        edit = group('Editar venta')
        if self.preferences.sale_mode_enabled('templates'):
            action(edit, 'Guardar como plantilla', lambda: self.template_button.from_sale(sale), active)
        note_label = 'Agregar nota interna' if not sale['internal_note'] else (
            'Editar nota interna' if editable else 'Ver nota interna')
        action(edit, note_label, lambda: self.open_note(key), editable or bool(sale['internal_note']))
        if self.sales.fields.list():
            action(edit, 'Información adicional', lambda: self.open_values(key))
        blocked = self.sales.product_edit_block(sale)
        action(edit, 'Agregar productos o accesorios', lambda: self.open_additions(sale),
               not blocked, blocked or self.sales.edit_deadline_text(sale))
        action(edit, 'Editar productos', lambda: self.detail_action(key, 'edit_lines'),
               not blocked and not sale['receipt'],
               blocked or ('Ya hay cobros. Usa Agregar productos o accesorios.' if sale['receipt'] else ''))
        action(edit, 'Cerrar edición de productos', lambda: self.close_products(sale), not blocked, blocked)
        edit.addSeparator()
        action(edit, 'Modificar envío' if sale['shipping_enabled'] else 'Registrar envío',
               lambda: self.detail_action(key, 'shipping'), editable and not has_returns)
        action(edit, 'Modificar comisiones', lambda: self.detail_action(key, 'commission'),
               editable and not has_returns and not sale['receipt'])
        action(edit, 'Cambiar vencimiento' if sale['due_on'] else 'Asignar vencimiento',
               lambda: self.open_due_date(sale), editable and sale['pending_cents'] > 0)

        documents = group('Documentos')
        action(documents, 'Comprobante de venta · PDF',
               lambda: export_receipt(self, self.sales, self.preferences, key), active)
        last_payment = sale['payments'][-1]['id'] if sale['payments'] else None
        action(documents, 'Comprobante del último pago · PDF',
               lambda: export_receipt(self, self.sales, self.preferences, key, last_payment),
               active and last_payment is not None)
        action(documents, 'Documentos adjuntos', lambda: self.open_documents(key))

        returns = group('Devoluciones')
        action(returns, 'Registrar devolución', lambda: self.detail_action(key, 'register_return'), active)
        action(returns, 'Ver devoluciones / reembolsos', lambda: self.detail_action(key, 'show_returns'), has_returns)

        history = group('Historial')
        action(history, 'Historial de cobros', lambda: self.open_payments(key))
        action(history, 'Historial de cambios', lambda: self.detail_action(key, 'show_history'))

        menu.addSeparator()
        action(menu, 'Anular venta', lambda: self.detail_action(key, 'cancel_sale'),
               active and permissions['cancel'] and not has_returns,
               'Excluye la venta de los totales y conserva su historial.', ('#915000', '#fff1d6'))
        action(menu, 'Eliminar venta', lambda: self.detail_action(key, 'delete_sale'),
               permissions['delete'] and not has_returns, delete_tip(permissions, has_returns),
               ('#ad2334', '#ffe6e9'))
        return menu

    def open_documents(self,key):
        from .attachments_dialog import AttachmentsDialog
        dialog=AttachmentsDialog(self.sales.connection,'sale',key,self);dialog.exec();self.changed()

    def open_additions(self, sale):
        from .sale_lines_dialog import SaleLinesDialog
        if self.dialog and self.dialog.isVisible():
            self.dialog.raise_()
            return
        dialog = SaleLinesDialog(self.sales.connection, (), self.window(), sale=sale, sales=self.sales)
        self.dialog = dialog
        def saved():
            self.changed()
            if dialog.collect_after:
                self.open_payment(sale['id'])
        dialog.accepted.connect(saved)
        dialog.show()

    def close_products(self, sale):
        answer = QMessageBox.question(self, 'Cerrar edición de productos',
            f"¿Cerrar la edición de productos de la venta #{sale['id']}? "
            "Este cierre es definitivo. Podrás seguir cobrando el saldo pendiente.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if answer == QMessageBox.Yes:
            try:
                self.sales.close_products(sale['id'], expected_sale=sale)
                self.changed()
            except StorageError as error:
                self.error.setText(str(error))
                self.error.show()

    def open_payment(self,key,partial=False):
        if self.dialog and self.dialog.isVisible():self.dialog.raise_();return
        from .receipt_dialog import ReceiptDialog
        try:
            self.dialog=ReceiptDialog(key,self.settings,self.sales,self.window(),partial=partial,preferences=self.preferences)
            self.dialog.saved.connect(self.changed);self.dialog.show()
        except StorageError as e:self.error.setText(str(e));self.error.show()

    def open_due_date(self, sale):
        from .sale_due_date import DueDateDialog
        if self.dialog and self.dialog.isVisible():
            self.dialog.raise_()
            return
        self.dialog = DueDateDialog(self.sales, sale, self.window())
        self.dialog.saved.connect(self.changed)
        self.dialog.show()

    def open_payments(self,key):
        if self.dialog and self.dialog.isVisible():self.dialog.raise_();return
        from .payment_history import PaymentHistoryDialog
        self.dialog=PaymentHistoryDialog(key,self.sales,self.window(),preferences=self.preferences)
        self.dialog.saved.connect(self.changed);self.dialog.show()

    def detail_action(self,key,target):
        if self.dialog and self.dialog.isVisible():self.dialog.raise_();return
        if target=='commission':
            from .commission_dialog import CommissionDialog
            self.dialog=CommissionDialog(key,self.sales,self.window())
            self.dialog.saved.connect(self.changed);self.dialog.show();return
        if target=='shipping' and not self.sales.get(key)['shipping_enabled']:
            from .sale_shipping_dialog import SaleShippingDialog
            self.dialog=SaleShippingDialog(key,self.settings,self.sales,self.window())
            self.dialog.saved.connect(self.changed);self.dialog.show();return
        self.open_sale_detail(key)
        if not isinstance(self.dialog,SaleDetailDialog) or self.dialog.sale_id!=key:return
        if target=='shipping':
            self.dialog.scroll.ensureWidgetVisible(self.dialog.sections[2]);self.dialog.tracking.setFocus()
        else:getattr(self.dialog,target)()

    def open_new_sale(self, *, template=None):
        if not self.preferences.sale_mode_enabled('templates' if template else 'form'):
            return
        if self.dialog and self.dialog.isVisible():self.dialog.raise_();return
        try:
            self.dialog=SaleDialog(self.catalog,self.settings,self.sales,self.window(),preferences=self.preferences)
            if template:
                try:
                    self.dialog.apply_template(template)
                except StorageError as error:
                    self.dialog.deleteLater()
                    self.dialog = None
                    QMessageBox.warning(self, 'Plantillas', str(error))
                    return
            self.dialog.saved.connect(self.changed)
            self.dialog.show()
        except StorageError as e:
            self.error.setText(str(e));self.error.show();self.opening_failed.emit(str(e))

    def open_sale_detail(self,key,collect=False):
        if self.dialog and self.dialog.isVisible():self.dialog.raise_();return
        try:
            if collect and self.sales.get(key)['recovery_pending_cents']:
                from .customer_returns import ReturnsDialog
                from ..customer_returns import CustomerReturnsRepository
                self.dialog=ReturnsDialog(CustomerReturnsRepository(self.sales.connection),self.window(),sale_id=key)
                self.dialog.changed.connect(self.changed);self.dialog.show();return
            if collect:
                from .receipt_dialog import ReceiptDialog
                self.dialog=ReceiptDialog(key,self.settings,self.sales,self.window(),preferences=self.preferences)
            else:
                self.dialog=SaleDetailDialog(key,self.settings,self.sales,self.window(),preferences=self.preferences)
                self.dialog.deleted.connect(self.undo_sale.offer)
            self.dialog.saved.connect(self.changed);self.dialog.show()
        except StorageError as e:self.error.setText(str(e));self.error.show();self.opening_failed.emit(str(e))
