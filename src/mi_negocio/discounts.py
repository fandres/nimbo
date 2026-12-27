"""Descuento comercial general sobre los precios escritos, sin incluir envío."""
from .catalog import ValidationError


def migrate_discounts(connection):
    for table in ('sales', 'quotes'):
        columns = {row[1] for row in connection.execute(f'PRAGMA table_info({table})')}
        if 'discount_bps' not in columns:
            connection.execute(f"""ALTER TABLE {table} ADD COLUMN discount_bps INTEGER NOT NULL DEFAULT 0
                CHECK(typeof(discount_bps)='integer' AND discount_bps BETWEEN 0 AND 10000)""")
        if 'discount_cents' not in columns:
            connection.execute(f"""ALTER TABLE {table} ADD COLUMN discount_cents INTEGER NOT NULL DEFAULT 0
                CHECK(typeof(discount_cents)='integer' AND discount_cents>=0)""")
    connection.execute('PRAGMA user_version=42')


def discount_inputs(record):
    """Un porcentaje se recalcula al editar. Un importe en pesos se conserva."""
    bps = record.get('discount_bps', 0)
    return dict(discount_bps=bps, discount_fixed_cents=0 if bps else record.get('discount_cents', 0))


def discount_amount(subtotal, *, shipping_charged=0, discount_bps=0, discount_fixed_cents=0):
    if type(discount_bps) is not int or not 0 <= discount_bps <= 10000:
        raise ValidationError({'descuento': 'El porcentaje de descuento debe estar entre 0 y 100 %.'})
    if type(discount_fixed_cents) is not int or discount_fixed_cents < 0:
        raise ValidationError({'descuento': 'El descuento debe ser un importe positivo.'})
    if discount_bps and discount_fixed_cents:
        raise ValidationError({'descuento': 'Elige un porcentaje o un importe fijo.'})
    # Un punto básico equivale a 0,01 %. Redondeo comercial una sola vez.
    value = (subtotal * discount_bps + 5000) // 10000 if discount_bps else discount_fixed_cents
    if value > subtotal:
        raise ValidationError({'descuento': 'El descuento supera el valor de los productos y servicios.'})
    if discount_bps and not value:
        raise ValidationError({'descuento': 'El descuento debe ser al menos de un centavo.'})
    if value and value == subtotal and not shipping_charged:
        raise ValidationError({'descuento': 'El descuento debe dejar un total a pagar mayor que cero.'})
    return value
