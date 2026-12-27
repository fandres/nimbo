"""Comprobantes comerciales para el cliente, sin datos internos del negocio."""
from datetime import date
from html import escape
from contextlib import contextmanager

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPageSize
from PySide6.QtWidgets import QMessageBox

from ..backup_archive import BackupError
from ..document_design import receipt_design
from ..quotes import QuoteDesign
from .document_design import business_logo
from .discount_fields import discount_label
from .quote_design import current_design
from ..storage import StorageError
from .pdf_preview import preview_pdf
from .preferences import DisplayPreferences
from .style import format_cop


def _date(value):
    return date.fromisoformat(value).strftime('%d/%m/%Y')


def _amount(label, cents, color=None):
    style = f'color:{color};font-size:13pt;font-weight:bold' if color else 'color:#243b56'
    bg = '#eef3fc' if color else '#f8fafd'
    return (f'<tr bgcolor="{bg}"><td width="55%" style="{style}">{label}</td>'
            f'<td width="45%" align="right" style="{style}">{format_cop(cents)}</td></tr>')


def _items(sale):
    rows = ''.join(
        f'<tr><td>{escape(line["name"])}</td><td align="center">{line["quantity"]}</td>'
        f'<td align="right">{format_cop(line["unit_price_cents"])}</td>'
        f'<td align="right">{format_cop(line["quantity"] * line["unit_price_cents"])}</td></tr>'
        for line in sale['lines'])
    return f"""<table width="100%" cellspacing="0" cellpadding="8">
        <thead><tr bgcolor="#e6edfc"><th width="40%" align="left">Producto o servicio</th>
        <th width="10%">Cant.</th><th width="25%" align="right">Precio unitario</th>
        <th width="25%" align="right">Importe</th></tr></thead>{rows}</table>"""


def _charges(sale):
    rows = []
    if sale.get('discount_cents'):
        subtotal = sum(line['quantity'] * line['unit_price_cents'] for line in sale['lines'])
        rows.append(_amount('Subtotal antes del descuento', subtotal))
        rows.append(_amount(discount_label(sale['discount_bps']), -sale['discount_cents']))
    if sale['vat_enabled']:
        label = 'IVA incluido' if sale['vat_included'] else 'IVA'
        rows.append(_amount(f'{label} ({escape(sale["vat_rate"])} %)', sale['vat_cents']))
    if sale['shipping_charged_cents']:
        rows.append(_amount('Envío', sale['shipping_charged_cents']))
    return rows


def _sale_amounts(sale):
    rows = _charges(sale)
    rows.append(_amount('Total de la venta', sale['total_cents'], '#173459'))
    if sale['return_credit_cents']:
        rows.append(_amount('Devoluciones', -sale['return_credit_cents']))
        rows.append(_amount('Total neto', sale['net_total_cents']))
    rows.append(_amount('Pago aplicado', sale['received_cents'], '#107242'))
    return rows


def _payment_amounts(sale, payment):
    rows = []
    if sale['pending_cents'] is not None:
        if sale.get('discount_cents'):
            rows.extend(_charges(sale))
        rows.append(_amount('Total de la venta', sale['total_cents']))
        if sale['return_credit_cents']:
            rows.append(_amount('Devoluciones', -sale['return_credit_cents']))
        rows.append(_amount('Pagos anteriores aplicados',
                            sale['received_cents'] - payment['amount_cents']))
    rows.append(_amount('Pago aplicado' if payment['withholding_cents'] else 'Pago recibido',
                        payment['amount_cents'], '#107242'))
    if payment['withholding_cents']:
        rows.append(_amount('Retención incluida', payment['withholding_cents']))
        rows.append(_amount('Importe tras retención',
                            payment['amount_cents'] - payment['withholding_cents']))
    return rows


def _title(label, key):
    return f'{label} N.º {key:06d}' if key is not None else label + ' · Borrador'


def _text_lines(text):
    # Paginate each line independently so a long paragraph is not drawn across two bands.
    return ''.join(f'<div>{escape(line) or "&nbsp;"}</div>' for line in text.splitlines())


def document_message(message):
    return (f'<table width="100%" cellspacing="0" cellpadding="8"><tr>'
              f'<td style="color:#536883">{_text_lines(message)}</td></tr></table>') if message else ''


def build_receipt(sale, payment, preferences, logo=None, *, fields=()):
    _, message = preferences.receipt_text()
    footer = document_message(message)
    reference = f'Venta #{sale["id"]} · ' if sale['id'] is not None else ''
    reference += _date(sale["sold_on"])
    if sale['invoice_ref']:
        reference += ' · Factura ' + escape(sale['invoice_ref'])
    if payment:
        title = _title('Comprobante de pago', payment['id'])
        detail = f'<p>Fecha de pago · {_date(payment["received_on"])} &nbsp; | &nbsp; {escape(payment["method_name"])}</p>'
        rows = _payment_amounts(sale, payment)
    else:
        title = _title('Comprobante de venta', sale['id'])
        detail = f'<p>Estado al {date.today():%d/%m/%Y}</p>' + _items(sale)
        extras = _details((escape(f.name), sale.get('custom_values', {}).get(f.key, ''))
                          for f in fields if f.active and f.receipt)
        if extras:
            detail += '<p>' + extras.replace('\n', '<br>') + '</p>'
        rows = _sale_amounts(sale)
        methods = list(dict.fromkeys(escape(p['method_name']) for p in sale['payments']))
        if methods:
            detail += '<p>Forma de pago · ' + ', '.join(methods) + '</p>'
    pending = sale['pending_cents']
    if pending is None:
        note = 'Pago histórico sin información del saldo al registrarlo.'
    else:
        label = 'Saldo tras este pago' if payment else 'Saldo pendiente'
        rows.append(_amount(label, pending, '#9b5200' if pending else '#107242'))
        note = f'Vencimiento · {_date(sale["due_on"])}' if pending and sale.get('due_on') else ''
    return _document(sale, preferences, logo, title, reference, detail, rows, note, footer)


def _image_cell(name, image, width, height):
    if image is None or image.isNull():
        return ''
    size = image.size().scaled(width, height, Qt.KeepAspectRatio)
    return (f'<td width="{size.width() + 12}" align="center" valign="middle">'
            f'<img src="nimbo:{name}" width="{size.width()}" height="{size.height()}"></td>')


def _details(pairs):
    return '<br>'.join(f'<b>{label}</b> &nbsp;{escape(value)}' for label, value in pairs if value)


def build_quote(quote, preferences, logo=None, *, design=None, photo=None):
    design = design or QuoteDesign(contact=preferences.receipt_text()[0],
                                    show_logo=preferences.show_receipt_logo())
    symbol = _image_cell('logo', logo, 98, 82) if design.show_logo else ''
    product = _image_cell('photo', photo, 245, 176)
    company = _details([('NIT / CC', design.tax_id), ('CIIU', design.ciiu),
                        ('Contacto', design.representative), ('Ubicación', design.location)])
    channels = _details([('Tel.', design.phone), ('Correo', design.email),
                         ('Web', design.website), ('', design.contact)])
    channels = f'<td width="42%" align="right">{channels}</td>' if channels else ''
    customer = _details([('Cédula / NIT', quote['customer_identification']),
                         ('Ciudad', quote.get('customer_city')), ('Dirección', quote.get('customer_address')),
                         ('Tel.', quote['customer_phone']), ('Correo', quote['customer_email'])])
    validity = _date(quote['valid_until']) if quote['valid_until'] else 'Sin fecha límite'
    rows = _charges(quote)
    rows.append(_amount('Total cotizado', quote['total_cents'], '#173459'))
    sections = []
    for key, label in [('notes', 'Observaciones'), ('additional_notes', 'Información adicional')]:
        if quote.get(key):
            text = _text_lines(quote[key])
            sections.append(f'<b style="color:#245797">{label}</b>{text}')
    footer = ''
    if sections:
        width = 100 // len(sections)
        cells = ''.join(f'<td width="{width}%" valign="top">{text}</td>' for text in sections)
        footer = f'<table width="100%" cellspacing="0" cellpadding="9"><tr>{cells}</tr></table>'
    return f"""<html><head><style>
        body {{font-family:sans-serif;font-size:10pt;color:#193657}}
        h1 {{font-size:19pt;color:#194881}}
        p {{color:#536883}}
        th {{background-color:#214d82;color:white}}
        td {{border-bottom:1px solid #dfe8f1}}
        </style></head><body>
        <table width="100%" cellspacing="0" cellpadding="6"><tr>{symbol}
        <td><b style="font-size:15pt">{escape(preferences.business_name())}</b><br>{company}</td>
        {channels}</tr></table>
        <h1>{_title('Cotización', quote['id'])}</h1>
        <p>Emisión · {_date(quote['issued_on'])} &nbsp; | &nbsp; Vigencia · {validity}</p>
        <table width="100%" cellspacing="0" cellpadding="9"><tr>
        <td valign="middle"><b style="color:#245797">CLIENTE</b><br>
        <b style="font-size:12pt">{escape(quote['customer_name'])}</b><br>{customer}</td>
        {product}</tr></table>
        {_items(quote)}
        <table width="100%" cellspacing="0" cellpadding="8">{''.join(rows)}</table>
        {footer}
        <p style="font-size:9pt">Pesos colombianos (COP) · Propuesta comercial sujeta a disponibilidad.
        No sustituye la factura electrónica.</p>
        </body></html>"""


def business_header(business, contact, logo):
    symbol = _image_cell('logo', logo, 100, 66)
    channel = '<br>' + escape(contact) if contact else ''
    return f"""<table width="100%" cellspacing="0" cellpadding="6"><tr>{symbol}
        <td><b style="font-size:16pt">{escape(business)}</b>{channel}</td>
        </tr></table>"""


def _document(sale, preferences, logo, title, reference, detail, rows, note, footer):
    contact, _ = preferences.receipt_text()
    header = business_header(preferences.business_name(), contact, logo if preferences.show_receipt_logo() else None)
    customer = escape(sale['customer_name'] or 'Sin registrar')
    if sale['customer_identification']:
        customer += ' · ' + escape(sale['customer_identification'])
    return f"""<html><head><style>
        body {{font-family:sans-serif;font-size:10pt;color:#162e50}}
        h1 {{color:#2458da;font-size:19pt}} p {{color:#536883}}
        td {{border-bottom:1px solid #e1e8f1}}
        </style></head><body>
        {header}
        <h1>{title}</h1>
        <b>Cliente · {customer}</b><p>{reference}</p>
        {detail}
        <table width="100%" cellspacing="0" cellpadding="9">{''.join(rows)}</table>
        <p align="right">{note}</p>
        {footer}
        <p style="font-size:9pt">Pesos colombianos (COP) · Documento comercial.
        No sustituye la factura electrónica.</p>
        </body></html>"""


@contextmanager
def _document_errors(parent):
    try:
        yield
    except (StorageError, BackupError, OSError, ValueError) as exc:
        QMessageBox.warning(parent, 'Vista previa', 'No se pudo generar el PDF. Puedes volver a intentarlo.\n' + str(exc))


def export_receipt(parent, sales, preferences, sale_id, payment_id=None):
    """La operación ya está guardada. Cancelar el PDF no modifica la venta."""
    kind = 'pago' if payment_id is not None else 'venta'
    number = payment_id if payment_id is not None else sale_id
    with _document_errors(parent):
        sale, payment = sales.receipt_data(sale_id, payment_id)
        preview_receipt(parent, sales, preferences, sale, payment, filename=f'{kind}-{number:06d}.pdf')


def receipt_options(connection, preferences):
    logo = business_logo(connection, preferences) if preferences.show_receipt_logo() else None
    if logo is not None and logo.isNull():
        logo = None
    return dict(logo=logo, **_page_options(receipt_design(connection)))


def preview_receipt(parent, sales, preferences, sale, payment=None, *, filename=None):
    with _document_errors(parent):
        prefs = preferences or DisplayPreferences()
        options = receipt_options(sales.connection, prefs)
        html = build_receipt(sale, payment, prefs, options['logo'], fields=sales.fields.list())
        title = 'Comprobante de pago' if payment else 'Comprobante de venta'
        preview_pdf(parent, title, filename, html, **options)


def _decode(data):
    if not data:
        return None
    image = QImage.fromData(data)
    if image.isNull():
        raise ValueError('Revisa las imágenes del documento y del negocio.')
    return image


def _page_options(design):
    sizes = {'Letter': QPageSize.Letter, 'Legal': QPageSize.Legal, 'A4': QPageSize.A4}
    return dict(
        page_size=sizes[design.paper_size],
        header=(_decode(design.header_image), design.top_mm) if design.header_image else None,
        footer=(_decode(design.footer_image), design.bottom_mm) if design.footer_image else None,
        background=_decode(design.background) if design.mode != 'none' else None,
        frame_margins=(design.top_mm, design.bottom_mm) if design.mode == 'frame' else None,
    )


def export_quote(parent, quotes, preferences, key):
    with _document_errors(parent):
        preview_quote(parent, quotes, preferences, quotes.get(key), filename=f'cotizacion-{key:06d}.pdf')


def preview_quote(parent, quotes, preferences, quote, *, filename=None):
    with _document_errors(parent):
        prefs = preferences or DisplayPreferences()
        design = current_design(quotes, prefs)
        logo = None
        if design.show_logo:
            logo = _decode(design.logo) if design.logo else business_logo(quotes.connection, prefs)
            if logo.isNull():
                logo = None
        photo = _decode(quote['photo'])
        html = build_quote(quote, prefs, logo, design=design, photo=photo)
        preview_pdf(parent, 'Cotización', filename, html, logo=logo, photo=photo,
                    **_page_options(design))
