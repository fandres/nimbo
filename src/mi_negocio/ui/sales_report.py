"""Sales report from the exact filtered screen snapshot, without changing records."""
from datetime import date, datetime
from html import escape
from .report_format import filter_description
from .style import format_cop


def build_sales_report(rows, filters, *, fields=()):
    rows = list(rows)
    active = [row for row in rows if not row['cancelled_at']]
    total = sum(row['total_cents'] for row in active)
    vat = sum(row.get('vat_cents',0) for row in active)
    received = sum(row.get('received_cents',row['total_cents'] if row['received'] else 0) for row in active)
    received_label='Cobro neto ajustado' if any(r.get('recovery_pending_cents') for r in active) else 'Recibido bruto'
    retained = sum(row['withholding_cents'] for row in active if row['has_withholding'])
    metadata = filter_description(filters)
    body = []
    for row in rows:
        state = 'Anulada' if row['cancelled_at'] else 'Dinero por recuperar' if row.get('recovery_pending_cents') else 'Saldada por devolución' if row.get('settled_by_return') else 'Recibido parcialmente' if row.get('partial') else 'Recibido' if row['received'] else 'Por cobrar'
        customer = '<b>' + escape(row['customer_name'] or 'Sin nombre') + '</b>'
        customer += '<br><span style="color:#64748b">Cédula / NIT: ' + escape(row['customer_identification'] or 'Sin registrar') + '</span>'
        for field in fields:
            value = row.get('custom_values', {}).get(field.key)
            if field.active and field.report and value:
                customer += '<br><b>' + escape(field.name) + '</b> ' + escape(value).replace('\n','<br>')
        payment = escape(row['method_name']) + '<br>' + escape(row['account_name'])
        amount = format_cop(row['total_cents'])
        if row.get('discount_cents'):
            amount += '<br><span class="muted">Descuento aplicado: ' + format_cop(row['discount_cents']) + '</span>'
        if row.get('partial'):
            amount += '<br>Abonado: '+format_cop(row['collected_cents'])+'<br>Pendiente: '+format_cop(row['pending_cents'])
        if row.get('return_credit_cents'):
            amount += '<br><span class="muted">Original: '+format_cop(row['original_total_cents'])+' · Devoluciones: '+format_cop(row['return_credit_cents'])+'</span>'
        if row.get('recovery_pending_cents'):
            amount += '<br><span class="muted">Por recuperar: '+format_cop(row['recovery_pending_cents'])+'</span>'
        if row.get('vat_enabled'):
            amount += '<br><span class="muted">IVA: ' + format_cop(row.get('vat_cents',0)) + '</span>'
        if row.get('due_on') and row.get('pending_cents') and not row['cancelled_at']:
            state += '<br>Vence ' + date.fromisoformat(row['due_on']).strftime('%d/%m/%Y')
        values = [date.fromisoformat(row['sold_on']).strftime('%d/%m/%Y'), customer,
                  escape(row['invoice_ref'] or 'Sin factura') + '<br>Venta #' + str(row['id']),
                  payment, '<span style="color:' + ('#64748b' if row['cancelled_at'] else '#127143' if row['received'] and not row.get('recovery_pending_cents') else '#925900') + '"><b>' + state + '</b></span>', amount,
                  format_cop(row['withholding_cents']) if row['has_withholding'] else 'No aplica']
        cells = ''.join(f'<td align="{"right" if i >= 5 else "left"}">{value}</td>' for i, value in enumerate(values))
        body.append('<tr' + (' bgcolor="#edf0f5"' if row['cancelled_at'] else '') + '>' + cells + '</tr>')
    if not rows:
        body.append('<tr><td colspan="7">Sin ventas para estos filtros.</td></tr>')
    return f'''<html><head><style>
        body {{ color:#162e50; font-family:sans-serif; font-size:10pt; }}
        h1 {{ color:#2458da; font-size:22pt; }} h2 {{ font-size:14pt; }}
        .metric b {{ font-size:18pt; }}
        th {{ background-color:#f4f6fb; }} td {{ border-bottom:1px solid #e3e8f0; }}
        .muted {{ color:#64748b; }}
        </style></head><body><p class="muted">Cobros acumulados de estas ventas, seleccionadas por fecha de venta. Para ingresos por fecha de cada abono, consulta Dinero.</p>
        <h1>Nimbo · Informe de ventas</h1><p>{metadata}<br>
        <span class="muted">Generado: {datetime.now():%d/%m/%Y %H:%M} · Moneda: COP</span></p>
        <table width="100%" cellspacing="0" cellpadding="9"><tr>
        <td class="metric" bgcolor="#f6f8fd">Total vigente<br><b>{format_cop(total)}</b></td>
        <td class="metric" style="color:#127143" bgcolor="#f6f8fd">{received_label}<br><b>{format_cop(received)}</b></td>
        <td class="metric" style="color:#925900" bgcolor="#f6f8fd">Por cobrar bruto<br><b>{format_cop(total-received)}</b></td>
        <td class="metric" style="color:#2445b8" bgcolor="#f6f8fd">Retenciones<br><b>{format_cop(retained)}</b></td>
        </tr></table>
        <p>IVA incluido en los totales vigentes: <b>{format_cop(vat)}</b></p>
        <h2>Detalle · {len(rows)} ventas ({len(active)} vigentes)</h2>
        <table width="100%" cellspacing="0" cellpadding="6"><thead><tr>
        <th width="10%">Fecha</th><th width="24%">Cliente / identificación</th>
        <th width="11%">Factura</th><th width="20%">Forma de pago / cuenta</th>
        <th width="9%">Estado</th><th width="14%">Total · COP</th><th width="12%">Retención · COP</th>
        </tr></thead>{''.join(body)}</table>
        <p class="muted">Las filas anuladas se conservan para consulta; su total y retención no suman al resumen.</p>
        <p class="muted">El cobro neto ajustado descuenta devoluciones y dinero pendiente de recuperar; puede ser negativo cuando los ajustes superan lo cobrado. Los movimientos efectivos se consultan en Dinero. Los totales excluyen ventas anuladas y descuentan los ajustes por devoluciones vinculadas, incluso posteriores al período de venta. Los reembolsos pagados se consultan en Dinero; el resultado por fecha de devolución está en Rentabilidad. Importes brutos: incluyen envío cobrado;
        no descuentan comisiones ni costos y no representan depósitos bancarios ni utilidad.<br>
        Retención: 2,5 % del total de cada venta marcada, incluido envío cobrado.
        En ventas nuevas reduce el depósito; las ventas anteriores conservan el tratamiento informativo.
        Los totales brutos de este informe no descuentan retención. Este informe no sustituye el certificado de retención.</p>
        </body></html>'''
