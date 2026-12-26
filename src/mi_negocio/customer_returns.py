"""Customer returns: immutable commercial adjustments, original lots and cash refunds."""
from datetime import date, timedelta, datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from .storage import StorageError, operation


class PendingRecoveryError(StorageError):
    def __init__(self):
        super().__init__('Esta venta tiene dinero por recuperar. Revisa la devolución anterior '
                         'antes de otro reembolso. Registra la recuperación solo si recibiste el dinero.')


def migrate_returns(c):
    statements = [
        'CREATE TABLE IF NOT EXISTS return_policy (id INTEGER PRIMARY KEY CHECK(id=1), days INTEGER NOT NULL, percent TEXT NOT NULL)',
        "INSERT OR IGNORE INTO return_policy VALUES(1,7,'80')",
        'CREATE TABLE IF NOT EXISTS sale_return_policies (sale_id INTEGER PRIMARY KEY REFERENCES sales(id), days INTEGER NOT NULL, percent TEXT NOT NULL)',
        'CREATE TABLE IF NOT EXISTS sale_collection_amounts (sale_id INTEGER PRIMARY KEY REFERENCES sales(id), gross_cents INTEGER NOT NULL, withholding_cents INTEGER NOT NULL)',
        '''CREATE TABLE IF NOT EXISTS customer_returns (id INTEGER PRIMARY KEY AUTOINCREMENT, sale_id INTEGER NOT NULL REFERENCES sales(id),
            returned_on TEXT NOT NULL, reason TEXT NOT NULL, days INTEGER NOT NULL, percent TEXT NOT NULL,
            credit_cents INTEGER NOT NULL, vat_cents INTEGER NOT NULL, refund_cents INTEGER NOT NULL,
            refunded_on TEXT, account_id INTEGER REFERENCES accounts(id), request_id TEXT NOT NULL UNIQUE,
            request_payload TEXT NOT NULL, created_at TEXT NOT NULL)''',
        '''CREATE TABLE IF NOT EXISTS customer_return_lines (id INTEGER PRIMARY KEY AUTOINCREMENT, return_id INTEGER NOT NULL REFERENCES customer_returns(id),
            sale_line_id INTEGER NOT NULL REFERENCES sale_lines(id), product_id INTEGER NOT NULL REFERENCES products(id),
            quantity INTEGER NOT NULL CHECK(quantity>0), disposition TEXT NOT NULL CHECK(disposition IN ('available','damaged')),
            gross_cents INTEGER NOT NULL, credit_cents INTEGER NOT NULL, vat_cents INTEGER NOT NULL,
            tracked INTEGER NOT NULL, code TEXT NOT NULL, name TEXT NOT NULL)''',
        'CREATE INDEX IF NOT EXISTS customer_returns_sale ON customer_returns(sale_id)',
        'CREATE INDEX IF NOT EXISTS customer_returns_date ON customer_returns(returned_on)',
        'PRAGMA user_version=32',
    ]
    for sql in statements:c.execute(sql)


def total_credit(c, sale_id):
    return c.execute('SELECT COALESCE(SUM(credit_cents),0) FROM customer_returns WHERE sale_id=? AND cancelled_at IS NULL',(sale_id,)).fetchone()[0]


def guard_returns(c, sale_id):
    if c.execute('SELECT 1 FROM customer_returns WHERE sale_id=?',(sale_id,)).fetchone():
        raise StorageError('Esta venta tiene devoluciones. Se conservan sus datos financieros, productos e historial; no puede editarse, anularse ni eliminarse.')


def snapshot_policy(c, sale_id):
    c.execute('INSERT OR IGNORE INTO sale_return_policies SELECT ?,days,percent FROM return_policy WHERE id=1',(sale_id,))


def day(value):
    if type(value) is not date:raise StorageError('Selecciona una fecha válida.')
    return value


def part(total, start, count, quantity):
    return total*(start+count)//quantity-total*start//quantity


class CustomerReturnsRepository:
    def __init__(self, connection):self.connection=connection

    def policy(self):
        return dict(self.connection.execute('SELECT days,percent FROM return_policy WHERE id=1').fetchone())

    def set_policy(self, days, percent):
        try:rate=Decimal(str(percent))
        except (InvalidOperation,ValueError):raise StorageError('Indica un porcentaje entre 0 y 100.')
        if type(days) is not int or not 1<=days<=3650:raise StorageError('El plazo debe ser de 1 a 3650 días.')
        if not rate.is_finite() or not 0<=rate<=100 or rate.as_tuple().exponent < -2:
            raise StorageError('Indica un porcentaje entre 0 y 100, con hasta dos decimales.')
        with operation(self.connection):self.connection.execute('UPDATE return_policy SET days=?,percent=? WHERE id=1',(days,format(rate.normalize(),'f')))

    def _sale(self, sale_id):
        row=self.connection.execute('SELECT * FROM sales WHERE id=?',(sale_id,)).fetchone()
        if not row or row['cancelled_at']:raise StorageError('Selecciona una venta vigente.')
        return dict(row)

    def adopt_policy(self, sale_id):
        with operation(self.connection):
            self._sale(sale_id);snapshot_policy(self.connection,sale_id)

    def preview(self, sale_id):
        with operation(self.connection):
            sale=self._sale(sale_id)
            policy=self.connection.execute('SELECT days,percent FROM sale_return_policies WHERE sale_id=?',(sale_id,)).fetchone()
            if not policy:raise StorageError('Esta venta anterior no tiene política de devolución. Aplica expresamente la política actual para continuar.')
            sold=date.fromisoformat(sale['sold_on'])
            deadline=date.fromordinal(min(date.max.toordinal(),sold.toordinal()+policy['days']))
            lines=[]
            for row in self.connection.execute('SELECT l.*,p.kind FROM sale_lines l JOIN products p ON p.id=l.product_id WHERE sale_id=? ORDER BY l.id',(sale_id,)):
                line=dict(row)
                line['returned']=self.connection.execute('SELECT COALESCE(SUM(l.quantity),0) FROM customer_return_lines l JOIN customer_returns r ON r.id=l.return_id WHERE l.sale_line_id=? AND r.cancelled_at IS NULL',(row['id'],)).fetchone()[0]
                line['remaining']=line['quantity']-line['returned']
                lines.append(line)
            paid=self.connection.execute('SELECT * FROM receipts WHERE sale_id=?',(sale_id,)).fetchone()
            from .sale_payments import financials
            state=financials(self.connection,sale)
            return dict(sale=sale,days=policy['days'],percent=policy['percent'],deadline=deadline.isoformat(),lines=lines,
                        receipt=dict(paid) if paid else None,collection_state=state,credit_cents=total_credit(self.connection,sale_id))

    def _quote(self, preview, selections, returned_on):
        day(returned_on)
        if not preview['sale']['sold_on']<=returned_on.isoformat()<=min(preview['deadline'],date.today().isoformat()):
            raise StorageError('La fecha está fuera del plazo de devolución o es futura. Revisa si corresponde una garantía.')
        source={r['id']:r for r in preview['lines']};seen=set();result=[]
        if not selections:raise StorageError('Indica al menos un producto y su cantidad a devolver.')
        rate=int(Decimal(preview['percent'])*100)
        for key,qty,disposition in selections:
            line=source.get(key)
            if not line or key in seen or type(qty) is not int or not 1<=qty<=line['remaining']:
                raise StorageError('Revisa las cantidades: no puedes devolver más unidades de las vendidas ni repetir una línea.')
            seen.add(key)
            if line['kind']!='product':raise StorageError('Esta devolución admite productos, no servicios.')
            if disposition not in ('available','damaged'):raise StorageError('Selecciona el estado de cada producto.')
            # Stock can only be restored when the original sale actually consumed it.
            consumed=-self.connection.execute("SELECT COALESCE(SUM(delta),0) FROM inventory_movements WHERE product_id=? AND (operation_key=? OR operation_key LIKE ?)",(line['product_id'],f"sale:{preview['sale']['id']}",f"sale-edit:{preview['sale']['id']}:%")).fetchone()[0]
            tracked=bool(preview['sale']['stock_tracked'] and consumed>0)
            if disposition=='available' and not tracked:
                raise StorageError('Esta venta no descontó inventario de este producto. Registra el retorno como no disponible y revisa las existencias mediante un ajuste.')
            full=line['line_total_cents']
            subtotal=preview['sale']['subtotal_cents']
            # Allocate VAT by line prefixes to keep the sum exact across all lines.
            prefix=sum(l['line_total_cents'] for l in preview['lines'] if l['id']<key)
            credit_prefix=(prefix*rate+5000)//10000
            credit=((prefix+full)*rate+5000)//10000-credit_prefix
            total_credit=(subtotal*rate+5000)//10000
            total_vat_credit=(preview['sale']['vat_cents']*rate+5000)//10000
            vat_credit=part(total_vat_credit,credit_prefix,credit,total_credit) if total_credit else 0
            active=self.connection.execute('SELECT COALESCE(SUM(l.gross_cents),0),COALESCE(SUM(l.credit_cents),0),COALESCE(SUM(l.vat_cents),0) FROM customer_return_lines l JOIN customer_returns r ON r.id=l.return_id WHERE l.sale_line_id=? AND r.cancelled_at IS NULL',(key,)).fetchone()
            # Redistribute only the unreturned cents; cancelled intervals may leave holes.
            result.append(dict(line_id=key,product_id=line['product_id'],quantity=qty,disposition=disposition,
                gross_cents=(full-active[0])*qty//line['remaining'],
                credit_cents=(credit-active[1])*qty//line['remaining'],
                vat_cents=(vat_credit-active[2])*qty//line['remaining'],tracked=int(tracked),code=line['code'],name=line['name']))
        state = preview['collection_state']
        credit = sum(line['credit_cents'] for line in result)
        refund = max(0, credit - state['collection_pending_cents'])
        if refund and state['recovery_pending_cents']:
            raise PendingRecoveryError()
        return dict(preview=preview, lines=result, credit_cents=credit, refund_cents=refund,
                    gross_cents=sum(line['gross_cents'] for line in result))

    def quote(self,sale_id,selections,returned_on):
        with operation(self.connection):
            return self._quote(self.preview(sale_id),selections,returned_on)

    def create(self,sale_id,selections,returned_on,reason,*,request_id,expected=None):
        if not isinstance(reason,str) or not reason.strip() or len(reason)>2000:raise StorageError('Escribe el motivo de la devolución (hasta 2000 caracteres).')
        if not request_id or len(request_id)>128:raise StorageError('Falta el identificador de guardado.')
        raw=json.dumps([sale_id,selections,str(returned_on),reason.strip()],sort_keys=True)
        with operation(self.connection):
            old=self.connection.execute('SELECT id,request_payload FROM customer_returns WHERE request_id=?',(request_id,)).fetchone()
            if old:
                if old['request_payload']!=raw:raise StorageError('Esta solicitud ya se guardó con otros datos.')
                return self.get(old['id'])
            preview=self.preview(sale_id)
            if expected is not None and preview!=expected:raise StorageError('La venta cambió. Cierra y abre la devolución para revisar los datos.')
            quote=self._quote(preview,selections,returned_on)
            lines=quote['lines']
            if preview['receipt'] and returned_on.isoformat()<preview['receipt']['received_on']:
                raise StorageError('La devolución no puede ser anterior al cobro ya registrado.')
            if preview['receipt']:
                from .withholding import deducted
                self.connection.execute('INSERT OR IGNORE INTO sale_collection_amounts VALUES(?,?,?)',(sale_id,preview['sale']['total_cents'],deducted(preview['sale'])))
            vat=sum(l['vat_cents'] for l in lines)
            key=self.connection.execute('''INSERT INTO customer_returns(sale_id,returned_on,reason,days,percent,credit_cents,vat_cents,refund_cents,request_id,request_payload,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)''',(sale_id,returned_on.isoformat(),reason.strip(),preview['days'],preview['percent'],quote['credit_cents'],vat,quote['refund_cents'],request_id,raw,datetime.now(timezone.utc).isoformat())).lastrowid
            from .inventory_repository import move
            for l in lines:
                line_id=self.connection.execute('''INSERT INTO customer_return_lines(return_id,sale_line_id,product_id,quantity,disposition,gross_cents,credit_cents,vat_cents,tracked,code,name)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)''',(key,l['line_id'],l['product_id'],l['quantity'],l['disposition'],l['gross_cents'],l['credit_cents'],l['vat_cents'],l['tracked'],l['code'],l['name'])).lastrowid
                if l['tracked']:
                    move(self.connection,l['product_id'],l['quantity'] if l['disposition']=='available' else 0,
                         f'customer-return:{line_id}','customer_return',f'Devolución #{key} · Venta #{sale_id} · '+l['disposition'])
            return self.get(key)

    def get(self,key):
        row=self.connection.execute('SELECT * FROM customer_returns WHERE id=?',(key,)).fetchone()
        if not row:raise StorageError('La devolución no existe.')
        result=dict(row)
        account=self.connection.execute('SELECT name FROM accounts WHERE id=?',(row['account_id'],)).fetchone()
        result['account_name']=account[0] if account else ''
        recovery=self.connection.execute('SELECT name FROM accounts WHERE id=?',(row['recovery_account_id'],)).fetchone()
        result['recovery_account_name']=recovery[0] if recovery else ''
        result['lines']=[dict(r) for r in self.connection.execute('SELECT * FROM customer_return_lines WHERE return_id=? ORDER BY id',(key,))]
        return result

    def list(self,sale_id=None):
        with operation(self.connection):
            return [self.get(r[0]) for r in self.connection.execute('SELECT id FROM customer_returns'+(' WHERE sale_id=?' if sale_id is not None else '')+' ORDER BY returned_on DESC,id DESC', (sale_id,) if sale_id is not None else ())]

    def refund(self,key,paid_on,account_id):
        day(paid_on)
        with operation(self.connection):
            row=self.get(key)
            if row['cancelled_at']:raise StorageError('La devolución fue anulada; no admite reembolsos.')
            if row['refunded_on']:
                if row['refunded_on']==str(paid_on) and row['account_id']==account_id:return row
                raise StorageError('El reembolso ya fue confirmado y se conserva en el historial.')
            if not row['refund_cents']:raise StorageError('Esta devolución no tiene dinero pendiente de reembolso.')
            from .customer_return_corrections import recovery_pending
            if recovery_pending(self.connection, row['sale_id']):
                raise PendingRecoveryError()
            if not row['returned_on']<=str(paid_on)<=str(date.today()):raise StorageError('Elige una fecha entre la devolución y hoy.')
            from .money_repository import MoneyRepository
            MoneyRepository(self.connection)._account(account_id,False)
            self.connection.execute('UPDATE customer_returns SET refunded_on=?,account_id=? WHERE id=?',(str(paid_on),account_id,key))
            return self.get(key)

    def cancellation_preview(self,key):
        from .customer_return_corrections import preview
        return preview(self,key)

    def cancel(self,key,cancelled_on,reason,*,expected=None):
        from .customer_return_corrections import cancel
        return cancel(self,key,cancelled_on,reason,expected)

    def recover(self,key,recovered_on,account_id):
        from .customer_return_corrections import recover
        return recover(self,key,recovered_on,account_id)
