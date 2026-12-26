"""Papelera local. Los movimientos de inventario se compensan, nunca se borran."""
import json
import time
from uuid import uuid4

from .inventory_repository import move
from .storage import StorageError, operation


# Orden de inserción. Los registros dependientes se retiran en orden inverso.
TABLES = {
    'sales': 'id', 'sale_lines': 'sale_id', 'receipts': 'sale_id',
    'shipping_payments': 'sale_id', 'sale_payment_terms': 'sale_id',
    'sale_collection_amounts': 'sale_id', 'sale_return_policies': 'sale_id',
    'sale_payments': 'sale_id', 'sale_revisions': 'sale_id',
    'contact_sales': 'sale_id', 'sale_field_values': 'owner_id',
}


def now():
    return int(time.time())


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS sale_trash(
        sale_id INTEGER PRIMARY KEY, request_id TEXT UNIQUE NOT NULL,
        deleted_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
        customer TEXT NOT NULL, total_cents INTEGER NOT NULL, sold_on TEXT NOT NULL,
        movement_key TEXT NOT NULL, snapshot TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS sale_trash_policy(
        id INTEGER PRIMARY KEY CHECK(id=1), days INTEGER NOT NULL CHECK(days BETWEEN 1 AND 365))""")
    db.execute('INSERT OR IGNORE INTO sale_trash_policy VALUES(1,30)')
    db.execute('PRAGMA user_version=45')


def purge(db):
    cutoff = now()
    db.execute("""DELETE FROM attachments WHERE owner_kind='trashed_sale'
                  AND owner_id IN (SELECT sale_id FROM sale_trash WHERE expires_at<=?)""", (cutoff,))
    db.execute('DELETE FROM sale_trash WHERE expires_at<=?', (cutoff,))


class SaleTrash:
    def __init__(self, db):
        self.db = db

    def days(self):
        return self.db.execute('SELECT days FROM sale_trash_policy WHERE id=1').fetchone()[0]

    def set_days(self, days):
        if type(days) is not int or not 1 <= days <= 365:
            raise StorageError('Elige entre 1 y 365 días de conservación.')
        with operation(self.db):
            self.db.execute('UPDATE sale_trash_policy SET days=? WHERE id=1', (days,))

    def list(self):
        with operation(self.db):
            purge(self.db)
            return [dict(r) for r in self.db.execute("""SELECT sale_id,customer,sold_on,sale_id AS record_id,customer AS label,total_cents,
                sold_on AS occurred_on,deleted_at,expires_at FROM sale_trash ORDER BY deleted_at DESC,sale_id DESC""")]

    def _store(self, sale):
        """Dentro de la transacción de SalesRepository.delete, después de validar permisos."""
        db, key = self.db, sale['id']
        purge(db)
        data = {table: [dict(row) for row in db.execute(
            f'SELECT * FROM {table} WHERE {owner}=? ORDER BY rowid', (key,))]
            for table, owner in TABLES.items()}
        stamp = now()
        movement = f'trash:{key}:{uuid4().hex}'
        db.execute('INSERT INTO sale_trash VALUES(?,?,?,?,?,?,?,?,?)',
                   (key, sale['request_id'], stamp, stamp + self.days()*86400,
                    sale['customer_name'] or '', sale['total_cents'], sale['sold_on'],
                    movement, json.dumps(data, ensure_ascii=False)))
        if not sale['cancelled_at']:
            rows = db.execute("""SELECT product_id,SUM(delta) FROM inventory_movements
                WHERE operation_key=? OR operation_key LIKE ? GROUP BY product_id HAVING SUM(delta)<0""",
                (f'sale:{key}', f'sale-edit:{key}:%')).fetchall()
            for product, delta in rows:
                move(db, product, -delta, movement, 'cancellation', f'Venta #{key} en papelera')
        db.execute("UPDATE attachments SET owner_kind='trashed_sale' WHERE owner_kind='sale' AND owner_id=?", (key,))
        db.execute('UPDATE sale_id_sequence SET last_id=MAX(last_id,?) WHERE id=1', (key,))
        for table, owner in reversed(TABLES.items()):
            db.execute(f'DELETE FROM {table} WHERE {owner}=?', (key,))

    def restore(self, key, *, confirmed_costs=None):
        db = self.db
        with operation(db):
            entry = db.execute('SELECT * FROM sale_trash WHERE sale_id=? AND expires_at>?',
                               (key, now())).fetchone()
            if not entry:
                raise StorageError('La venta ya se restauró o venció su plazo en la papelera.')
            try:
                data = json.loads(entry['snapshot'])
                if len(data['sales']) != 1 or not data['sale_lines']:
                    raise ValueError
                # Las ventas enviadas a la papelera antes del esquema 47 no tenían nota.
                if not isinstance(data['sales'][0], dict):
                    raise ValueError
                data['sales'][0].setdefault('internal_note', '')
                for table, owner in TABLES.items():
                    columns = [r[1] for r in db.execute(f'PRAGMA table_info({table})')]
                    # SQLite puede haber reutilizado estos ID internos. Mantener el orden de las líneas.
                    rows = data[table]
                    if table in ('sale_lines', 'sale_revisions') and any(
                            db.execute(f'SELECT 1 FROM {table} WHERE id=?', (r['id'],)).fetchone() for r in rows):
                        columns.remove('id')
                    for row in rows:
                        if row[owner] != key:
                            raise ValueError
                        db.execute(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                                   [row[col] for col in columns])
            except (ValueError, KeyError, TypeError) as exc:
                raise StorageError('La copia de la venta está incompleta. Revisa el respaldo.') from exc
            rows = db.execute('SELECT product_id,delta,name FROM inventory_movements WHERE operation_key=? ORDER BY id',
                              (entry['movement_key'],)).fetchall()
            fallback = _restore_plan(db, entry, rows, confirmed_costs) if rows else set()
            for product, delta, _ in rows:
                prefix = 'restore:' if product in fallback else 'restore-fifo:'
                move(db, product, -delta, prefix + entry['movement_key'].split(':', 1)[1],
                     'sale', f'Restauración de venta #{key}')
            db.execute("UPDATE attachments SET owner_kind='sale' WHERE owner_kind='trashed_sale' AND owner_id=?", (key,))
            db.execute('DELETE FROM sale_trash WHERE sale_id=?', (key,))


class RestoreCostChange(StorageError):
    def __init__(self, movement, changes):
        super().__init__('La restauración requiere otro lote y puede cambiar el costo de la venta.')
        self.changes = tuple(changes)
        self.confirmation = (movement, self.changes)


def _restore_plan(db, entry, rows, confirmed_costs):
    from .fifo_repository import RestoreTrial, reconstruct_fifo

    trial = RestoreTrial(entry['movement_key'])
    reconstruct_fifo(db, trial=trial)
    if not trial.conflicts:
        return set()

    # Never borrow from a later receipt to cover a historical shortage. Preview
    # today's FIFO cost only for products that cannot keep their allocation.
    ledger = reconstruct_fifo(db)
    changes = []
    for product, quantity, name in rows:
        if product not in trial.conflicts:
            continue
        if ledger.available(product) < quantity:
            raise StorageError(f'Stock insuficiente para {name}. Disponibles: {ledger.available(product)}.')
        ledger.consume(product, quantity, sale_id=entry['sale_id'])
        before = trial.original_costs[product]
        after = ledger.value(entry['sale_id'], product)['cost_cents']
        if before != after:
            changes.append((name, before, after))
    if changes:
        warning = RestoreCostChange(entry['movement_key'], changes)
        if confirmed_costs != warning.confirmation:
            raise warning
    return trial.conflicts
