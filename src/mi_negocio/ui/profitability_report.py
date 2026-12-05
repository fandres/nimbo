"""Printable profitability snapshot with explicit missing/provisional valuation."""
from datetime import datetime
from html import escape
from .style import format_cop
from ..inventory_outflows import REASONS


def outflows_html(snapshot):
    if snapshot['query']:
        return ''
    totals = []
    for key, label in REASONS.items():
        value = snapshot['outflow_totals'][key]
        label = 'Retiro para uso personal' if key == 'personal' else label
        cost = 'Costo por determinar' if value['cost_cents'] is None else format_cop(value['cost_cents'])
        extra = f" · conocido parcial: {format_cop(value['known_cents'])}" if value['cost_cents'] is None else ''
        if value['provisional']:
            extra += ' · provisional'
        totals.append(f'<tr><td>{label}</td><td align="right"><b>{cost}</b>{extra}</td></tr>')
    detail = []
    for row in snapshot['outflows']:
        value = row['valuation']
        cost = 'Costo por determinar' if value['cost_cents'] is None else format_cop(value['cost_cents'])
        status = 'Provisional' if value['provisional'] else 'Costos completos' if value['cost_cents'] is not None else 'Sin costo trazable'
        notes = '; '.join(value['reasons'])
        cells = [escape(row['occurred_on']), f"#{row['id']} · {escape(row['code'])} · {escape(row['name'])}",
                 str(row['quantity']), REASONS[row['reason']], cost, status+(f'<br>{escape(notes)}' if notes else '')]
        detail.append('<tr>'+''.join(f'<td>{cell}</td>' for cell in cells)+'</tr>')
    return '''<h2>Salidas de inventario</h2>
    <p class="muted">Consumo, daño y pérdida reducen el resultado una sola vez. El retiro personal se muestra separado;
    no es gasto del negocio. Estas salidas no registran pagos. Solo salidas vigentes, según su fecha de salida.</p>
    <table width="100%" cellspacing="0" cellpadding="6">'''+''.join(totals)+'''</table>
    <table width="100%" cellspacing="0" cellpadding="6"><thead><tr>
    <th>Fecha</th><th>Salida / producto</th><th>Cantidad</th><th>Motivo</th><th>Costo · COP</th><th>Valoración</th>
    </tr></thead>'''+(''.join(detail) or '<tr><td colspan="6">Sin salidas de inventario en este período.</td></tr>')+'</table>'


def amount(value):
    return 'No disponible' if value is None else format_cop(value)


def build_profitability_report(snapshot, start, end):
    rows = snapshot['rows']
    detail = []
    for row in rows:
        state = 'Sin costo trazable' if row['cost_cents'] is None else 'Provisional' if row['provisional'] else 'Costos completos'
        color = '#a35d00' if row['cost_cents'] is None or row['provisional'] else '#087341'
        sources = ', '.join(f'Compra #{key}' for key in row['purchases']) or 'Sin compra vinculada'
        notes = escape('; '.join(row['reasons']))
        cells = [escape(row['sold_on']), f"<b>#{row['id']} · {escape(row['customer'])}</b><br>Factura: {escape(row['invoice'] or 'Sin registrar')}",
                 amount(row['income_cents']), amount(row['cost_cents']),
                 amount(row['commission_cents']+row['shipping_cents']), amount(row['margin_cents'])]
        detail.append('<tr>'+''.join(f'<td align="{("right" if i>1 else "left")}">{v}</td>' for i,v in enumerate(cells))+'</tr>')
        detail.append(f'<tr><td colspan="6"><span style="color:{color}"><b>{state}</b></span> · {sources}'
                      + (f'<br><span class="muted">{notes}</span>' if notes else '') + '</td></tr>')
    if snapshot['query']:
        warning = 'La búsqueda muestra el margen de las ventas encontradas. Limpia la búsqueda para obtener el resultado del período con sus demás gastos.'
    elif snapshot['unknown_count']:
        warning = f"{snapshot['unknown_count']} ventas sin costo trazable: el resultado completo no está disponible. Los costos conocidos se muestran como suma parcial."
    elif snapshot['outflow_unknown_count']:
        warning = f"{snapshot['outflow_unknown_count']} salidas sin costo trazable: el resultado completo no está disponible. Los costos conocidos se muestran como suma parcial."
    elif snapshot['provisional']:
        warning = 'Resultado provisional: incluye costos pendientes de completar o comisiones estimadas.'
    else:
        warning = 'Resultado calculado con los costos registrados. Las correcciones de compras actualizan este informe.'
    return f'''<html><head><style>
    body {{font-family:sans-serif;font-size:10pt;color:#162e50;}}
    h1 {{color:#2458da;font-size:22pt;}} h2 {{font-size:14pt;}}
    th {{background:#eaf0ff;}} td {{border-bottom:1px solid #e3e8f0;}}
    .muted {{color:#64748b;}}
    .metric b {{font-size:16pt;}}
        </style></head><body><h1>Nimbo · Rentabilidad</h1>
    <p><b>Período:</b> {start:%d/%m/%Y} al {end:%d/%m/%Y}<br>
    <b>Búsqueda:</b> {escape(snapshot['query'] or 'Todas las ventas vigentes')}<br>
    <span class="muted">Generado: {datetime.now():%d/%m/%Y %H:%M} · COP · Valoración FIFO</span></p>
    <table width="100%" cellspacing="0" cellpadding="10"><tr>
    <td class="metric" style="color:#162e50" bgcolor="#f6f8fd">Ingresos sin IVA de venta<br><b>{amount(snapshot['income_cents'])}</b></td>
    <td class="metric" style="color:#925900" bgcolor="#f6f8fd">Costo de mercancía conocido{' · parcial' if snapshot['unknown_count'] else ''}<br><b>{amount(snapshot['known_cost_cents'])}</b></td>
    <td class="metric" style="color:#127143" bgcolor="#f6f8fd">Margen tras mercancía, comisión y envío<br><b>{amount(snapshot['margin_cents'])}</b></td></tr></table>
    <p style="color:#a35d00">{warning}</p>
    <table width="100%" cellspacing="0" cellpadding="7"><tr>
    <td>Comisiones: <b>{amount(snapshot['commission_cents'])}</b><br>Envíos: <b>{amount(snapshot['shipping_cents'])}</b></td>
    <td>Otros gastos del período: <b>{amount(snapshot['expenses_cents'])}</b><br>
    Consumo, daño y pérdida: <b>{amount(snapshot['outflow_cost_cents']) if not snapshot['query'] else 'Limpia la búsqueda para consultar'}</b><br>
    Resultado del período{' · provisional' if snapshot['provisional'] else ''}: <b>{amount(snapshot['result_cents'])}</b></td></tr></table>
    <p class="muted">Resultado de gestión, no liquidación fiscal ni saldo de caja. El ingreso incluye el envío cobrado.
    El costo de mercancía incluye el IVA y los cargos registrados en compras; no determina IVA descontable.
    Las retenciones no se descuentan otra vez. Otros gastos excluye comisiones y envíos automáticos de ventas;
    incluye intereses registrados, no capital de préstamos. Servicios y existencias sin costo requieren valoración.</p>
    <h2>Detalle · {len(rows)} ventas y ajustes por devolución</h2>
    <table width="100%" cellspacing="0" cellpadding="6"><thead><tr>
    <th width="10%">Fecha</th><th width="26%">Venta / cliente</th><th width="16%">Ingreso sin IVA</th>
    <th width="16%">Mercancía FIFO</th><th width="16%">Comisión + envío</th><th width="16%">Margen · COP</th>
    </tr></thead>{''.join(detail) or '<tr><td colspan="6">Sin ventas para estos filtros.</td></tr>'}</table>
    {outflows_html(snapshot)}</body></html>'''
