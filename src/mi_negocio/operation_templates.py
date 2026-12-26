"""Plantillas del negocio. Guardarlas nunca ejecuta una operación."""
import json
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from .discounts import discount_inputs
from .sales import MAX_CENTS
from .storage import StorageError, operation


def migrate(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS operation_templates(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL CHECK(kind IN ('sale','expense')),
        name TEXT NOT NULL, name_key TEXT NOT NULL, payload TEXT NOT NULL,
        photo BLOB, revision INTEGER NOT NULL DEFAULT 1,
        UNIQUE(kind,name_key))''')
    # Las primeras bases 49 se crearon antes de incorporar fotos y envíos.
    if 'photo' not in {r[1] for r in connection.execute('PRAGMA table_info(operation_templates)')}:
        connection.execute('ALTER TABLE operation_templates ADD COLUMN photo BLOB')
        shipping = dict(shipping_enabled=False, shipping_charged_cents=0, shipping_cost_cents=0)
        for key, payload in connection.execute("SELECT id,payload FROM operation_templates WHERE kind='sale'").fetchall():
            try:
                data = json.loads(payload)
            except (TypeError, ValueError):
                continue  # La lectura habitual informa si una plantilla es inválida.
            if isinstance(data, dict) and shipping.keys().isdisjoint(data):
                data.update(shipping)
                connection.execute('UPDATE operation_templates SET payload=? WHERE id=?', (json.dumps(data), key))
    connection.execute('''CREATE TABLE IF NOT EXISTS template_preferences(
        kind TEXT PRIMARY KEY CHECK(kind IN ('sale','expense')),
        suggestions INTEGER NOT NULL CHECK(suggestions BETWEEN 0 AND 999))''')
    connection.execute('''CREATE TABLE IF NOT EXISTS product_photos(
        product_id INTEGER PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
        photo BLOB NOT NULL)''')
    connection.execute('PRAGMA user_version=50')


def sale_values(sale):
    return dict(lines=[{key: line[key] for key in ('product_id', 'quantity', 'unit_price_cents')}
                       for line in sale['lines']],
                catalog_prices=True, method_id=sale['method_id'], account_id=sale['destination_account_id'],
                shipping_enabled=bool(sale['shipping_enabled']),
                shipping_charged_cents=sale['shipping_charged_cents'],
                shipping_cost_cents=sale['shipping_cost_cents'],
                vat_enabled=bool(sale['vat_enabled']), vat_included=bool(sale['vat_included']),
                vat_rate=str(sale['vat_rate']), **discount_inputs(sale))


def expense_values(expense):
    return dict(concept=expense['concept'], category_id=expense['category_id'],
                amount_cents=expense['amount_cents'], paid=bool(expense['paid_on']),
                account_id=expense['account_id'])


def validate(kind, data):
    def number(value, minimum=0, maximum=MAX_CENTS):
        return type(value) is int and minimum <= value <= maximum

    def optional_id(value):
        return value is None or number(value, 1)

    try:
        if not optional_id(data['account_id']):
            raise ValueError
        if kind == 'expense':
            if not (set(data) == {'concept', 'category_id', 'amount_cents', 'paid', 'account_id'}
                    and isinstance(data['concept'], str) and data['concept'].strip()
                    and number(data['category_id'], 1) and number(data['amount_cents'])
                    and type(data['paid']) is bool):
                raise ValueError
        else:
            if not (set(data) == {'lines', 'catalog_prices', 'method_id', 'account_id',
                                  'vat_enabled', 'vat_included', 'vat_rate', 'discount_bps',
                                  'discount_fixed_cents','shipping_enabled','shipping_charged_cents',
                                  'shipping_cost_cents'}
                    and type(data['shipping_enabled']) is bool
                    and number(data['shipping_charged_cents']) and number(data['shipping_cost_cents'])
                    and optional_id(data['method_id']) and isinstance(data['lines'], list) and data['lines']
                    and all(type(data[k]) is bool for k in ('catalog_prices','vat_enabled','vat_included'))
                    and 0 <= Decimal(data['vat_rate']) <= 100
                    and number(data['discount_bps'], 0, 10000) and number(data['discount_fixed_cents'])
                    and not (data['discount_bps'] and data['discount_fixed_cents'])):
                raise ValueError
            for line in data['lines']:
                if not (set(line) == {'product_id', 'quantity', 'unit_price_cents'}
                        and number(line['product_id'], 1) and number(line['quantity'], 1, 999999)
                        and number(line['unit_price_cents'])):
                    raise ValueError
    except (TypeError, KeyError, InvalidOperation, ValueError) as exc:
        raise StorageError('Revisa los datos de la plantilla antes de continuar.') from exc


def majority(values):
    counts = Counter(values)
    if counts:
        key, count = counts.most_common(1)[0]
        if count >= 2 and 2 * count > sum(counts.values()):
            return key


def product_suggestion(group):
    product = group[0]
    method = majority(row['method'] for row in group)
    account = majority(row['account'] for row in group if row['method'] == method) if method else None
    line = dict(product_id=product['product_id'], quantity=1, unit_price_cents=product['price_cop_cents'])
    data = dict(lines=[line], catalog_prices=True, method_id=method, account_id=account,
                shipping_enabled=False, shipping_cost_cents=0, shipping_charged_cents=0,
                discount_bps=0, discount_fixed_cents=0)
    return dict(name=product['name'], payload=data)


class Templates:
    def __init__(self, connection, kind):
        self.connection = connection
        self.kind = kind

    def limit(self):
        with operation(self.connection):
            row = self.connection.execute('SELECT suggestions FROM template_preferences WHERE kind=?',
                                          (self.kind,)).fetchone()
            return row[0] if row else 3

    def set_limit(self, count):
        with operation(self.connection):
            self.connection.execute('INSERT OR REPLACE INTO template_preferences VALUES (?,?)',
                                    (self.kind, count))

    def suggestions(self):
        count = self.limit()
        if not count:
            return []
        today = date.today()
        args = ((today - timedelta(days=89)).isoformat(), today.isoformat(), count)
        with operation(self.connection):
            if self.kind == 'expense':
                rows = self.connection.execute('''
                    WITH ranked AS (
                      SELECT e.*, c.name category,
                        ROW_NUMBER() OVER w AS position, COUNT(*) OVER (
                          PARTITION BY e.category_id, lower(trim(e.concept))) AS frequency
                      FROM expenses e JOIN expense_categories c ON c.id=e.category_id
                      WHERE e.cancelled_at IS NULL AND c.enabled AND e.spent_on BETWEEN ? AND ?
                      WINDOW w AS (PARTITION BY e.category_id, lower(trim(e.concept))
                                   ORDER BY e.spent_on DESC, e.id DESC))
                    SELECT * FROM ranked WHERE position=1
                    ORDER BY frequency DESC, spent_on DESC, id DESC LIMIT ?''', args)
                return [dict(name=r['concept'], detail=r['category'], payload=expense_values(r))
                        for r in rows]
            # Net quantities determine rank. Count payment preferences once per sale,
            # independent of line count and installments.
            rows = self.connection.execute('''
                WITH returned AS (
                  SELECT l.sale_line_id, SUM(l.quantity) units FROM customer_return_lines l
                  JOIN customer_returns r ON r.id=l.return_id WHERE r.cancelled_at IS NULL
                  GROUP BY l.sale_line_id),
                sold AS (
                  SELECT l.product_id, s.id, s.sold_on, s.method_id, s.destination_account_id,
                         SUM(l.quantity-COALESCE(r.units,0)) units
                  FROM sales s JOIN sale_lines l ON l.sale_id=s.id
                  JOIN products p ON p.id=l.product_id
                  LEFT JOIN returned r ON r.sale_line_id=l.id
                  WHERE p.active AND s.cancelled_at IS NULL AND s.sold_on BETWEEN ? AND ?
                  GROUP BY l.product_id,s.id HAVING SUM(l.quantity-COALESCE(r.units,0))>0),
                top AS (
                  SELECT product_id, SUM(units) volume FROM sold GROUP BY product_id
                  ORDER BY volume DESC, MAX(sold_on) DESC, product_id LIMIT ?),
                methods AS (
                  SELECT s.product_id, s.id, t.volume,
                    CASE WHEN COUNT(DISTINCT COALESCE(a.method_id,s.method_id))=1
                         THEN COALESCE(a.method_id,s.method_id) END method,
                    CASE WHEN COUNT(DISTINCT a.account_id)<=1
                         THEN COALESCE(a.account_id,s.destination_account_id) END account,
                    ROW_NUMBER() OVER (PARTITION BY s.product_id ORDER BY s.sold_on DESC,s.id DESC) pos
                  FROM sold s JOIN top t ON t.product_id=s.product_id
                  LEFT JOIN sale_payments a ON a.sale_id=s.id AND a.cancelled_at IS NULL
                  GROUP BY s.product_id,s.id)
                SELECT m.*,p.name,p.price_cop_cents FROM methods m JOIN products p ON p.id=m.product_id
                WHERE pos<=20 ORDER BY volume DESC, m.product_id,pos''',args)
            groups = {}
            for row in rows:
                groups.setdefault(row['product_id'], []).append(row)
            return [product_suggestion(group) for group in groups.values()]

    def list(self):
        with operation(self.connection):
            return [self._decode(row) for row in self.connection.execute(
                'SELECT id,name,revision,photo,payload FROM operation_templates WHERE kind=? ORDER BY name_key',
                (self.kind,))]

    def get(self, key):
        with operation(self.connection):
            row = self.connection.execute(
                'SELECT id,name,revision,payload,photo FROM operation_templates WHERE id=? AND kind=?',
                (key, self.kind)).fetchone()
            if not row:
                raise StorageError('La plantilla ya no está disponible.')
            return self._decode(row)

    def _decode(self, row):
        result = dict(row)
        try:
            result['payload'] = json.loads(row['payload'])
        except (ValueError, TypeError) as exc:
            raise StorageError('No se pudo leer la plantilla.') from exc
        validate(self.kind, result['payload'])
        return result

    def save(self, name, data, *, previous=None, photo=None):
        name = ' '.join(name.split())
        if not name or len(name) > 80:
            raise StorageError('Escribe un nombre de hasta 80 caracteres.')
        validate(self.kind, data)
        with operation(self.connection):
            key = previous['id'] if previous else None
            duplicate = self.connection.execute(
                'SELECT id FROM operation_templates WHERE kind=? AND name_key=?',
                (self.kind, name.casefold())).fetchone()
            if duplicate and duplicate['id'] != key:
                raise StorageError('Ya hay una plantilla con ese nombre. Elige otro o edita la existente.')
            values = (name, name.casefold(), json.dumps(data, ensure_ascii=False), photo, self.kind)
            if previous:
                cursor = self.connection.execute('''UPDATE operation_templates
                    SET name=?,name_key=?,payload=?,photo=?,revision=revision+1
                    WHERE kind=? AND id=? AND revision=?''', (*values, key, previous['revision']))
                if not cursor.rowcount:
                    raise StorageError('La plantilla cambió. Vuelve a abrirla.')
            else:
                key = self.connection.execute('''INSERT INTO operation_templates(name,name_key,payload,photo,kind)
                    VALUES(?,?,?,?,?)''', values).lastrowid
            return self.get(key)

    def delete(self, previous):
        with operation(self.connection):
            cursor = self.connection.execute(
                'DELETE FROM operation_templates WHERE kind=? AND id=? AND revision=?',
                (self.kind, previous['id'], previous['revision']))
            if not cursor.rowcount:
                raise StorageError('La plantilla cambió. Vuelve a abrir el menú.')
