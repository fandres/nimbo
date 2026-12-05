"""Physical withdrawals: atomic stock events, independently valued from sales."""
from datetime import date, datetime, timezone

from .storage import StorageError, operation
from .inventory_repository import inventory_state, available, move
from .fifo_repository import reconstruct_fifo

REASONS = {
    'consumption': 'Consumo del negocio',
    'personal': 'Uso personal',
    'damage': 'Daño',
    'loss': 'Pérdida',
}


def migrate_outflows(connection):
    connection.execute('''CREATE TABLE IF NOT EXISTS inventory_outflows (
        id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES products(id),
        code TEXT NOT NULL, name TEXT NOT NULL,
        quantity INTEGER NOT NULL CHECK(typeof(quantity)='integer' AND quantity>0),
        occurred_on TEXT NOT NULL,
        reason TEXT NOT NULL CHECK(reason IN ('consumption','personal','damage','loss')),
        notes TEXT NOT NULL DEFAULT '', request_id TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL, cancelled_at TEXT, cancellation_reason TEXT NOT NULL DEFAULT '')''')
    connection.execute('CREATE INDEX IF NOT EXISTS outflows_period ON inventory_outflows(occurred_on,id)')
    connection.execute('PRAGMA user_version=31')


def start_day(state):
    return datetime.fromisoformat(state['initialized_at']).astimezone().date()


def text_field(value, title, maximum, required=False):
    if not isinstance(value, str) or len(value.strip()) > maximum or (required and not value.strip()):
        raise StorageError(f'{title}: escribe un texto válido de hasta {maximum} caracteres.')
    return value.strip()


class OutflowsRepository:
    def __init__(self, connection):
        self.connection = connection

    def _ready(self):
        state = inventory_state(self.connection)
        if not state['initialized']:
            raise StorageError('Configura el inventario antes de registrar una salida.')
        return state

    def _product(self, product_id):
        row = self.connection.execute("SELECT id,code,name FROM products WHERE id=? AND kind='product'", (product_id,)).fetchone()
        if row is None:
            raise StorageError('Selecciona un producto del catálogo, no un servicio.')
        return dict(row)

    def _quantity(self, product_id, quantity):
        if type(quantity) is not int or not 1 <= quantity <= 999999999:
            raise StorageError('Cantidad: escribe un número entero mayor que cero.')
        stock = available(self.connection, product_id)
        if quantity > stock:
            raise StorageError(f'Cantidad: stock insuficiente. Disponibles: {stock}.')
        return stock

    def preview(self, product_id, quantity=1):
        with operation(self.connection):
            state = self._ready()
            product = self._product(product_id)
            stock = self._quantity(product_id, quantity)
            ledger = reconstruct_fifo(self.connection)
            ledger.consume(product_id, quantity, sale_id=('preview', product_id))
            return dict(product, available=stock, remaining=stock-quantity,
                        revision=state['revision'], start_day=start_day(state),
                        valuation=ledger.value(('preview', product_id), product_id))

    def _valued(self, row, ledger):
        row = dict(row)
        row['valuation'] = ledger.value(('outflow-original', row['id']), row['product_id'])
        return row

    def _get(self, key):
        row = self.connection.execute('SELECT * FROM inventory_outflows WHERE id=?', (key,)).fetchone()
        if row is None:
            raise StorageError('No se encuentra la salida de inventario.')
        return self._valued(row, reconstruct_fifo(self.connection))

    def get(self, key):
        with operation(self.connection):
            return self._get(key)

    def list(self, start=None, end=None, query='', state='active'):
        if state not in ('active', 'cancelled', 'all'):
            raise StorageError('Selecciona un estado válido.')
        if start and end and start > end:
            raise StorageError('Revisa el rango de fechas.')
        with operation(self.connection):
            ledger = reconstruct_fifo(self.connection)
            return self.rows_from_ledger(ledger, start, end, query, state)

    def rows_from_ledger(self, ledger, start=None, end=None, query='', state='active'):
        """Use inside the caller's read transaction to share a FIFO snapshot."""
        clauses, args = [], []
        if state != 'all':
            clauses.append('cancelled_at IS '+('NOT NULL' if state == 'cancelled' else 'NULL'))
        if start:
            clauses.append('occurred_on>=?'); args.append(str(start))
        if end:
            clauses.append('occurred_on<=?'); args.append(str(end))
        sql = 'SELECT * FROM inventory_outflows'+(' WHERE '+' AND '.join(clauses) if clauses else '')+' ORDER BY occurred_on DESC,id DESC'
        query = query.strip().casefold()
        return [self._valued(row, ledger) for row in self.connection.execute(sql, args)
                if query in (row['code']+' '+row['name']).casefold()]

    def create(self, product_id, quantity, occurred_on, reason, notes='', *, request_id, expected_revision, expected_valuation=None):
        notes = text_field(notes, 'Observaciones', 2000)
        request_id = text_field(request_id, 'Identificador de solicitud', 128, True)
        if type(occurred_on) is not date:
            raise StorageError('Fecha de salida: selecciona una fecha válida.')
        if reason not in REASONS:
            raise StorageError('Motivo: selecciona consumo, uso personal, daño o pérdida.')
        if type(quantity) is not int or not 1 <= quantity <= 999999999:
            raise StorageError('Cantidad: escribe un número entero mayor que cero.')
        with operation(self.connection):
            previous = self.connection.execute('SELECT * FROM inventory_outflows WHERE request_id=?', (request_id,)).fetchone()
            payload = (product_id, quantity, str(occurred_on), reason, notes)
            if previous:
                if tuple(previous[field] for field in ('product_id','quantity','occurred_on','reason','notes')) != payload:
                    raise StorageError('Esta solicitud ya se guardó con otros datos. Abre una nueva salida.')
                return self._get(previous['id'])
            state = self._ready()
            if state['revision'] != expected_revision:
                raise StorageError('El inventario cambió. Actualiza y revisa la salida antes de confirmarla.')
            if not start_day(state) <= occurred_on <= date.today():
                raise StorageError('Fecha de salida: debe estar entre el inicio del inventario y hoy.')
            product = self._product(product_id)
            self._quantity(product_id, quantity)
            if expected_valuation is not None:
                valuation = self.preview(product_id, quantity)['valuation']
                if valuation != expected_valuation:
                    raise StorageError('El costo cambió. Actualiza y confirma de nuevo la salida.')
            now = datetime.now(timezone.utc).isoformat()
            cursor = self.connection.execute('''INSERT INTO inventory_outflows
                (product_id,quantity,occurred_on,reason,notes,code,name,request_id,created_at)
                VALUES(?,?,?,?,?,?,?,?,?)''', payload+(product['code'], product['name'], request_id, now))
            key = cursor.lastrowid
            move(self.connection, product_id, -quantity, f'outflow:{key}', 'outflow',
                 f'Salida #{key} · {REASONS[reason]}')
            return self._get(key)

    def cancel(self, key, reason):
        reason = text_field(reason, 'Motivo de anulación', 500, True)
        with operation(self.connection):
            row = self.connection.execute('SELECT * FROM inventory_outflows WHERE id=?', (key,)).fetchone()
            if row is None:
                raise StorageError('No se encuentra la salida de inventario.')
            if row['cancelled_at']:
                return self._get(key)
            self._ready()
            move(self.connection, row['product_id'], row['quantity'], f'outflow-cancel:{key}',
                 'outflow_cancellation', f'Anulación de salida #{key} · {reason}')
            self.connection.execute('UPDATE inventory_outflows SET cancelled_at=?,cancellation_reason=? WHERE id=?',
                                    (datetime.now(timezone.utc).isoformat(), reason, key))
            return self._get(key)
