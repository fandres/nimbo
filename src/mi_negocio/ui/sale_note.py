from .internal_note import InternalNoteDialog


class SaleNoteDialog(InternalNoteDialog):
    def __init__(self, parent, *, sales=None, sale=None, draft=''):
        title = f"Nota interna · Venta #{sale['id']}" if sale else 'Nota interna · Nueva venta'
        super().__init__(parent, title, sale['internal_note'] if sale else draft,
                         'Ej. Llamar al cliente antes de despachar el pedido.',
                         readonly=bool(sale and (sale['cancelled_at'] or not sales.permissions()['edit'])),
                         apply_label='Guardar nota' if sale else 'Aplicar a la venta')
        self.sales, self.sale = sales, sale

    def save_note(self):
        if self.sale:
            self.sale = self.sales.update_note(self.sale['id'], self.text, expected_sale=self.sale)
