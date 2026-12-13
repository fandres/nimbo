"""Estado de cuenta de un cliente, sin datos internos de costes o comisiones."""
from datetime import date
from html import escape

from ..receivables import due_label, matches_aging
from .style import format_cop


def build_statement(business, customer, sales, today):
    rows = sorted((s for s in sales if not s['cancelled_at'] and s['pending_cents'] > 0),
                  key=lambda s: (s['due_on'] or '9999-12-31', s['sold_on'], s['id']))
    total = sum(s['pending_cents'] for s in rows)
    overdue = sum(s['pending_cents'] for s in rows if matches_aging(s, 'overdue', today))
    soon = sum(s['pending_cents'] for s in rows if matches_aging(s, 'soon', today))
    metrics = ''.join(
        f'<td bgcolor="#f2f5fb" width="33%">{title}<br><b style="color:{color};font-size:16pt">{format_cop(value)}</b></td>'
        for title, value, color in [('Saldo pendiente', total, '#173459'), ('Vencido', overdue, '#ae2937'),
                                    ('Vence hoy o en los próximos 7 días', soon, '#965600')])
    body = []
    for s in rows:
        due = date.fromisoformat(s['due_on']).strftime('%d/%m/%Y') if s['due_on'] else '—'
        color = '#ae2937' if matches_aging(s, 'overdue', today) else '#526580'
        ref = escape(s['invoice_ref']) if s['invoice_ref'] else 'Sin factura'
        state = due_label(s, today)
        if state.startswith('Vence el'):
            state = 'Por vencer' if matches_aging(s, 'soon', today) else 'Al día'
        if s['recovery_pending_cents']:
            state += '<br>Por recuperar ' + format_cop(s['recovery_pending_cents'])
        body.append(f"""<tr>
            <td><b>{ref}</b><br>Venta #{s['id']}</td>
            <td>{date.fromisoformat(s['sold_on']):%d/%m/%Y}</td>
            <td>{due}<br><span style="color:{color}">{state}</span></td>
            <td align="right">{format_cop(s['net_total_cents'])}</td>
            <td align="right">{format_cop(s['received_cents'])}</td>
            <td align="right"><b>{format_cop(s['pending_cents'])}</b></td></tr>""")
    if not body:
        body.append('<tr><td colspan="6">No hay saldos pendientes.</td></tr>')
    document = ' · ' + escape(customer['identification']) if customer['identification'] else ''
    return f"""<html><head><style>
        body {{color:#162e50;font-family:sans-serif;font-size:10pt}}
        h1 {{color:#2458da;font-size:21pt}} h2 {{font-size:13pt}}
        th {{background-color:#e7edfa}} td {{border-bottom:1px solid #dde4ef}}
        p {{color:#526580}}
        </style></head><body>
        <b>{escape(business)}</b>
        <h1>Estado de cuenta</h1>
        <h2>{escape(customer['name'])}{document}</h2>
        <p>Corte al {today:%d/%m/%Y} · Pesos colombianos (COP)</p>
        <table width="100%" cellspacing="0" cellpadding="10"><tr>{metrics}</tr></table>
        <h2>Ventas con saldo pendiente</h2>
        <table width="100%" cellspacing="0" cellpadding="8">
        <thead><tr><th width="18%">Factura</th><th width="13%">Venta</th><th width="20%">Vencimiento</th>
        <th width="16%">Venta neta</th><th width="16%">Pago aplicado</th><th width="17%">Saldo</th></tr></thead>
        {''.join(body)}</table>
        <p>La venta neta descuenta las devoluciones. El pago aplicado incluye los abonos y los ajustes por reembolso.
        Los saldos sin fecha de vencimiento se incluyen en el total pendiente.</p>
        </body></html>"""
