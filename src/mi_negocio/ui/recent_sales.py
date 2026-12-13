"""Filas de ventas compartidas por Inicio y el resumen de Ventas."""
from math import ceil

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetricsF
from PySide6.QtWidgets import QGridLayout

from .card_button import CardButton
from .sales_widgets import note
from .style import format_cop


def recent_sale_buttons(parent, sales, *, show_customer=False):
    if not sales:
        return
    # Cada fila sigue siendo un botón. Reservar el mismo espacio incluso
    # cuando ninguna de las ventas visibles tiene el estado más largo.
    statuses = {
        'cancelled_at': 'Anulada',
        'recovery_pending_cents': 'Por recuperar',
        'settled_by_return': 'Saldada por devolución',
        'partial': 'Recibido parcialmente',
        'received': 'Recibido',
    }
    metrics = QFontMetricsF(parent.font())

    def measure(text):
        # QLabel redondea hacia arriba. Reservar ese mismo ancho en cada fila.
        return ceil(metrics.horizontalAdvance(text))

    date_width = max(measure(sale['sold_on']) for sale in sales)
    status_width = max(measure(text) for text in (*statuses.values(), 'Pendiente')) + 16
    total_width = max(measure(format_cop(sale['total_cents'])) for sale in sales)

    for sale in sales:
        button = CardButton()
        button.setObjectName('homeRecent')
        button.setCursor(Qt.PointingHandCursor)
        row = QGridLayout(button)
        padding = 4 if show_customer else 8
        row.setContentsMargins(8, padding, 8, padding)
        row.setHorizontalSpacing(12)
        row.setColumnMinimumWidth(0, date_width)
        row.setColumnStretch(1, 2 if show_customer else 1)
        row.setColumnStretch(2, 1)
        row.setColumnMinimumWidth(3, status_width)
        row.setColumnMinimumWidth(4, total_width)

        status = next((text for key, text in statuses.items() if sale.get(key)), 'Pendiente')
        reference = 'Venta ' + (sale['invoice_ref'] or '#' + str(sale['id']))
        if show_customer and sale['customer_name']:
            reference += ' · ' + sale['customer_name']
        values = [sale['sold_on'], reference, sale['method_name'], status, format_cop(sale['total_cents'])]
        for column, text in enumerate(values):
            cell = note(text)
            cell.setAttribute(Qt.WA_TransparentForMouseEvents)
            cell.setWordWrap(column in (1, 2))
            if column == 3:
                paid = sale['received'] and not sale.get('recovery_pending_cents')
                colors = 'color:#137844;background:#ddf5e8;' if paid else 'color:#975d00;background:#fff0cd;'
                if sale.get('cancelled_at'):
                    colors = 'color:#758198;background:#edf0f6;'
                cell.setStyleSheet(colors + 'border-radius:9px;padding:4px 8px;')
                row.addWidget(cell, 0, column, Qt.AlignLeft | Qt.AlignVCenter)
            else:
                if column == 4:
                    cell.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                row.addWidget(cell, 0, column)
        button.setAccessibleName(' · '.join(values))
        yield sale, button
