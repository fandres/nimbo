"""Plazo para cambiar los productos, independiente del estado del cobro."""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from .discounts import discount_inputs
from .sales import SaleLineInput, calculate_totals


def migrate(connection):
    columns = {r[1] for r in connection.execute('PRAGMA table_info(sales)')}
    for column in ('registered_at', 'products_closed_at'):
        if column not in columns:
            connection.execute(f'ALTER TABLE sales ADD COLUMN {column} TEXT')
    connection.execute("""CREATE TABLE IF NOT EXISTS sale_edit_policy(
        id INTEGER PRIMARY KEY CHECK(id=1),
        mode TEXT NOT NULL CHECK(mode IN ('end_day','hours24','days')),
        days INTEGER NOT NULL CHECK(days BETWEEN 1 AND 365),
        allow_paid INTEGER NOT NULL CHECK(allow_paid IN (0,1)))""")
    connection.execute("INSERT OR IGNORE INTO sale_edit_policy VALUES(1,'end_day',2,1)")
    connection.execute('PRAGMA user_version=43')


def now():
    return datetime.now(timezone.utc)


def deadline(sale, policy):
    """Límite exclusivo. Sin hora histórica se toma el comienzo local de la fecha."""
    sold_on = date.fromisoformat(sale['sold_on'])
    if policy['mode'] == 'hours24' and sale['registered_at']:
        return datetime.fromisoformat(sale['registered_at']) + timedelta(hours=24)
    days = policy['days'] if policy['mode'] == 'days' else 1
    return datetime.combine(sold_on + timedelta(days=days), time.min).astimezone(timezone.utc)


def product_block(sale, policy, can_edit, has_returns, *, correction=False):
    """La hoja y el guardado comparten los límites para ampliar o corregir."""
    if sale['cancelled_at']:
        return 'La venta está anulada.'
    if not can_edit:
        return 'La edición está desactivada en Configuración → Ventas → Permisos.'
    if sale['products_closed_at']:
        return 'La edición de productos fue cerrada manualmente.'
    if sale['invoice_ref'].strip():
        return 'La venta ya tiene factura. Registra los accesorios en otra venta.'
    if has_returns:
        return 'La venta tiene devoluciones registradas.'
    if now() >= deadline(sale, policy):
        return 'Terminó el plazo para editar productos. Puedes registrar otra venta.'
    if sale['payments'] or sale.get('receipt'):
        if not policy['allow_paid']:
            return 'Agregar productos tras un cobro está desactivado en Configuración → Ventas → Permisos.'
        if correction:
            return 'Ya hay cobros registrados. Solo puedes agregar productos desde Acciones.'
    return ''


def extended_lines(sale, additions):
    original = tuple(SaleLineInput(row['product_id'], row['quantity'], row['unit_price_cents'])
                     for row in sale['lines'])
    return original + tuple(additions)


def edited_totals(sale, lines, discount=None):
    return calculate_totals(
        lines, sale['shipping_charged_cents'], sale['shipping_cost_cents'],
        Decimal(sale['rate_percent']), sale['fixed_cents'], vat_enabled=bool(sale['vat_enabled']),
        vat_rate=Decimal(sale['vat_rate']), vat_included=bool(sale['vat_included']),
        **(discount_inputs(sale) if discount is None else discount))
