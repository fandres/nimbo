"""Papelera transaccional de compras y gastos registrados directamente."""
import json

from .sale_trash import now
from .storage import StorageError, operation

# Orden de inserción. La eliminación usa el orden inverso.
TABLES = {
    'purchase': {
        'purchases': 'id', 'purchase_lines': 'purchase_id', 'purchase_costs': 'purchase_id',
        'purchase_revisions': 'purchase_id', 'contact_purchases': 'purchase_id',
        'money_entries': 'purchase_id', 'purchase_receipts': 'purchase_id', 'receipt_lines': 'receipt_id',
    },
    'expense': {'expenses': 'id', 'expense_revisions': 'expense_id', 'monthly_expense_entries': 'expense_id'},
}
RESERVED = {'expenses', 'purchases', 'purchase_receipts', 'receipt_lines', 'money_entries'}


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS operation_trash(
        kind TEXT NOT NULL, record_id INTEGER NOT NULL, request_id TEXT NOT NULL,
        deleted_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, label TEXT NOT NULL,
        occurred_on TEXT NOT NULL, total_cents INTEGER NOT NULL, snapshot TEXT NOT NULL,
        PRIMARY KEY(kind,record_id), UNIQUE(kind,request_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS operation_trash_policy(
        kind TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 0,
        days INTEGER NOT NULL DEFAULT 30 CHECK(days BETWEEN 1 AND 365))""")
    db.executemany('INSERT OR IGNORE INTO operation_trash_policy(kind) VALUES(?)', [(k,) for k in TABLES])
    db.execute('CREATE TABLE IF NOT EXISTS trash_reserved_ids(name TEXT PRIMARY KEY, last_id INTEGER NOT NULL)')
    # El orden FIFO de los movimientos históricos se conserva aun al vencer la papelera.
    db.execute('CREATE TABLE IF NOT EXISTS trash_receipt_dates(id INTEGER PRIMARY KEY, received_on TEXT NOT NULL)')
    db.execute('PRAGMA user_version=46')


def next_id(db, table):
    """SQLite puede reutilizar el último ID eliminado. No reutilizar referencias históricas."""
    if table not in RESERVED:
        raise ValueError(table)
    return db.execute(f"""SELECT MAX(COALESCE((SELECT MAX(id) FROM {table}),0),
        COALESCE((SELECT last_id FROM trash_reserved_ids WHERE name=?),0))+1""", (table,)).fetchone()[0]


def purge(db):
    cutoff = now()
    for kind in TABLES:
        db.execute("""DELETE FROM attachments WHERE owner_kind=? AND owner_id IN
            (SELECT record_id FROM operation_trash WHERE kind=? AND expires_at<=?)""",
            ('trashed_'+kind, kind, cutoff))
    db.execute('DELETE FROM operation_trash WHERE expires_at<=?', (cutoff,))


class OperationTrash:
    def __init__(self, db, kind):
        self.db = db
        self.kind = kind
        self.tables = TABLES[kind]

    def enabled(self):
        return bool(self.db.execute('SELECT enabled FROM operation_trash_policy WHERE kind=?',
                                    (self.kind,)).fetchone()[0])

    def days(self):
        return self.db.execute('SELECT days FROM operation_trash_policy WHERE kind=?', (self.kind,)).fetchone()[0]

    def set_enabled(self, enabled):
        with operation(self.db):
            self.db.execute('UPDATE operation_trash_policy SET enabled=? WHERE kind=?', (bool(enabled), self.kind))

    def set_days(self, days):
        if type(days) is not int or not 1 <= days <= 365:
            raise StorageError('Elige entre 1 y 365 días de conservación.')
        with operation(self.db):
            self.db.execute('UPDATE operation_trash_policy SET days=? WHERE kind=?', (days, self.kind))

    def list(self):
        with operation(self.db):
            purge(self.db)
            return [dict(r) for r in self.db.execute("""SELECT record_id,label,occurred_on,total_cents,
                deleted_at,expires_at FROM operation_trash WHERE kind=? ORDER BY deleted_at DESC,record_id DESC""",
                (self.kind,))]

    def check_request(self, request_id):
        if self.db.execute("""SELECT 1 FROM operation_trash
                WHERE kind=? AND request_id=? AND expires_at>?""", (self.kind,request_id,now())).fetchone():
            raise StorageError('Este registro está en la papelera. Recupéralo antes de volver a guardarlo.')

    def card_block(self, row):
        if not row or self.db.execute('SELECT enabled FROM credit_card_settings WHERE id=1').fetchone()[0]:
            return ''
        if self.kind == 'purchase':
            linked = self.db.execute("""SELECT 1 FROM money_entries m JOIN credit_cards c ON c.account_id=m.from_account
                WHERE m.purchase_id=? AND m.cancelled_at IS NULL""", (row['id'],)).fetchone()
        else:
            linked = self.db.execute("""SELECT 1 FROM expenses e JOIN credit_cards c ON c.account_id=e.account_id
                WHERE e.id=? AND e.cancelled_at IS NULL""", (row['id'],)).fetchone()
        if linked:
            return 'Activa el control de tarjetas en Configuración antes de eliminar este registro.'
        return ''

    def _store(self, row, expected_revision):
        """Se ejecuta dentro de la transacción del repositorio."""
        if not self.enabled():
            raise StorageError('Activa la eliminación desde Papelera → Configurar permisos.')
        if row['revision'] != expected_revision:
            raise StorageError('El registro cambió. Actualiza la vista antes de eliminarlo.')
        reason = self.card_block(row)
        if reason:
            raise StorageError(reason)
        db, key = self.db, row['id']
        purge(db)
        data = {}
        if self.kind == 'purchase':
            label, day, total = row['supplier'], row['purchased_on'], row['total_cents']
            if row['receipt']:
                from .inventory_repository import inventory_state, reverse_receipt
                data['tracked'] = bool(inventory_state(db)['initialized'])
                reverse_receipt(db, row['receipt']['id'], trash=True)
        else:
            label, day, total = row['concept'], row['spent_on'], row['amount_cents']
        for table, owner in reversed(self.tables.items()):
            condition = (f'{owner}=?' if table != 'receipt_lines' else
                         'receipt_id IN (SELECT id FROM purchase_receipts WHERE purchase_id=?)')
            rows = [dict(r) for r in db.execute(f'SELECT * FROM {table} WHERE {condition} ORDER BY rowid', (key,))]
            data[table] = rows
            if not rows:
                continue
            if table in RESERVED:
                db.execute("""INSERT INTO trash_reserved_ids VALUES(?,?)
                    ON CONFLICT(name) DO UPDATE SET last_id=MAX(last_id,excluded.last_id)""", (table, rows[-1]['id']))
            if table == 'purchase_receipts':
                db.executemany('INSERT INTO trash_receipt_dates VALUES(?,?)',
                               [(r['id'], r['received_on']) for r in rows])
            db.execute(f'DELETE FROM {table} WHERE {condition}', (key,))
        db.execute('UPDATE attachments SET owner_kind=? WHERE owner_kind=? AND owner_id=?',
                   ('trashed_'+self.kind, self.kind, key))
        stamp = now()
        db.execute('INSERT INTO operation_trash VALUES(?,?,?,?,?,?,?,?,?)',
                   (self.kind, key, row['request_id'], stamp, stamp+self.days()*86400,
                    label, day, total, json.dumps(data, ensure_ascii=False)))

    def _insert(self, data, key):
        db = self.db
        if len(data[next(iter(self.tables))]) != 1:
            raise ValueError
        receipt_ids = {r['id'] for r in data.get('purchase_receipts', [])}
        if self.kind == 'purchase' and (not data['purchase_lines'] or
                receipt_ids != {r['receipt_id'] for r in data['receipt_lines']}):
            raise ValueError
        for table, owner in self.tables.items():
            rows = data[table]
            if not rows:
                continue
            columns = [r[1] for r in db.execute(f'PRAGMA table_info({table})')]
            if table not in RESERVED and 'id' in columns and any(
                    db.execute(f'SELECT 1 FROM {table} WHERE id=?', (r['id'],)).fetchone() for r in rows):
                if table == 'purchase_lines':
                    raise StorageError('Ya existe una línea de compra con ese identificador.')
                columns.remove('id')
            for row in rows:
                if table == 'purchases' and isinstance(row, dict):
                    # Compras que ya estaban en papelera antes del esquema 48.
                    row.setdefault('internal_note', '')
                if row[owner] not in (receipt_ids if table == 'receipt_lines' else {key}):
                    raise ValueError
                if table == 'monthly_expense_entries' and db.execute(
                        'SELECT 1 FROM monthly_expense_entries WHERE month=? AND template_id=?',
                        (row['month'],row['template_id'])).fetchone():
                    raise StorageError('Ya existe un gasto para ese mes y concepto. Revisa Gastos del mes.')
                db.execute(f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                           [row[col] for col in columns])

    def restore(self, key):
        db = self.db
        with operation(db):
            entry = db.execute("""SELECT snapshot FROM operation_trash
                WHERE kind=? AND record_id=? AND expires_at>?""", (self.kind,key,now())).fetchone()
            if not entry:
                raise StorageError('El registro ya se recuperó o venció su plazo en la papelera.')
            try:
                data = json.loads(entry['snapshot'])
                self._insert(data, key)
                if self.kind == 'purchase':
                    from .inventory_repository import inventory_state, receipt_in
                    state = inventory_state(db)
                    for receipt in data['purchase_receipts']:
                        rid = receipt['id']
                        db.execute('DELETE FROM trash_receipt_dates WHERE id=?', (rid,))
                        if receipt['reversed_at']:
                            continue
                        if not data['tracked'] and state['initialized'] and state['mode'] == 'physical':
                            # El conteo físico posterior a la compra ya incluye estas unidades.
                            db.execute('INSERT INTO inventory_baseline_receipts VALUES(?)', (rid,))
                        else:
                            receipt_in(db, rid, restoring=True)
            except (ValueError, TypeError, KeyError) as error:
                raise StorageError('El registro está incompleto. Revisa la copia de seguridad.') from error
            db.execute('UPDATE attachments SET owner_kind=? WHERE owner_kind=? AND owner_id=?',
                       (self.kind, 'trashed_'+self.kind, key))
            db.execute('DELETE FROM operation_trash WHERE kind=? AND record_id=?', (self.kind,key))
