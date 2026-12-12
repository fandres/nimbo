"""Individual sale collections; immutable amounts and a legacy receipt projection."""
from datetime import date, datetime, timezone
import json
from .storage import StorageError
from .withholding import deducted


def migrate_payments(c):
    c.execute('''CREATE TABLE IF NOT EXISTS sale_payments(
        id INTEGER PRIMARY KEY AUTOINCREMENT, sale_id INTEGER NOT NULL REFERENCES sales(id),
        amount_cents INTEGER NOT NULL CHECK(amount_cents>=0), received_on TEXT NOT NULL,
        account_id INTEGER NOT NULL REFERENCES accounts(id), method_id INTEGER REFERENCES payment_methods(id),
        method_name TEXT NOT NULL, commission_cents INTEGER NOT NULL CHECK(commission_cents>=0),
        withholding_cents INTEGER NOT NULL CHECK(withholding_cents>=0),
        request_id TEXT NOT NULL UNIQUE, request_payload TEXT NOT NULL, created_at TEXT NOT NULL,
        cancelled_at TEXT, cancellation_reason TEXT NOT NULL DEFAULT '',
        CHECK(commission_cents+withholding_cents<=amount_cents))''')
    c.execute('CREATE INDEX IF NOT EXISTS sale_payments_sale ON sale_payments(sale_id,id)')
    c.execute('''CREATE TABLE IF NOT EXISTS sale_payment_terms(sale_id INTEGER PRIMARY KEY REFERENCES sales(id),
        commission_cents INTEGER NOT NULL, withholding_cents INTEGER NOT NULL)''')
    if 'recovery_debt_cents' not in {r[1] for r in c.execute('PRAGMA table_info(customer_returns)')}:
        c.execute('ALTER TABLE customer_returns ADD COLUMN recovery_debt_cents INTEGER NOT NULL DEFAULT 0')
    c.execute('UPDATE customer_returns SET recovery_debt_cents=recovery_due_cents WHERE cancelled_at IS NOT NULL AND refund_cents=0')
    for row in c.execute('SELECT s.*,r.received_on,r.account_id,r.commission_cents actual FROM sales s JOIN receipts r ON r.sale_id=s.id').fetchall():
        r=dict(row)
        if c.execute('SELECT 1 FROM sale_payments WHERE sale_id=?',(r['id'],)).fetchone():continue
        old=c.execute('SELECT * FROM sale_collection_amounts WHERE sale_id=?',(r['id'],)).fetchone()
        gross=old['gross_cents'] if old else r['total_cents']
        retention=old['withholding_cents'] if old else deducted(r)
        c.execute('''INSERT INTO sale_payments(sale_id,amount_cents,received_on,account_id,method_id,method_name,
            commission_cents,withholding_cents,request_id,request_payload,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
            (r['id'],gross,r['received_on'],r['account_id'],r['method_id'],r['method_name'],r['actual'],retention,
             f"legacy:{r['id']}",'legacy',r['received_on']))
        c.execute('INSERT INTO sale_payment_terms VALUES(?,?,?)',(r['id'],r['actual'],retention))
    c.execute('PRAGMA user_version=35')


def history(c,sale_id):
    return [dict(r) for r in c.execute('''SELECT p.*,a.name account_name FROM sale_payments p
        JOIN accounts a ON a.id=p.account_id WHERE sale_id=? ORDER BY p.id''',(sale_id,))]


def financials(c,sale):
    key=sale['id']
    payments=[p for p in history(c,key) if not p['cancelled_at']]
    gross=sum(p['amount_cents'] for p in payments)
    commission=sum(p['commission_cents'] for p in payments)
    retained=sum(p['withholding_cents'] for p in payments)
    returns=c.execute('''SELECT COALESCE(SUM(CASE WHEN cancelled_at IS NULL THEN credit_cents ELSE 0 END),0),
        COALESCE(SUM(CASE WHEN cancelled_at IS NULL THEN refund_cents ELSE 0 END),0),
        COALESCE(SUM(CASE WHEN cancelled_at IS NOT NULL THEN recovery_debt_cents ELSE 0 END),0),
        COALESCE(SUM(CASE WHEN cancelled_at IS NOT NULL AND recovered_on IS NULL THEN recovery_due_cents ELSE 0 END),0)
        FROM customer_returns WHERE sale_id=?''',(key,)).fetchone()
    credit,refund,shifted,recovery=returns
    net=sale['total_cents']-credit
    pending=max(0,net-gross+refund-shifted)
    return dict(payments=payments,collected_cents=gross,paid_commission_cents=commission,
        paid_withholding_cents=retained,return_credit_cents=credit,net_total_cents=net,
        collection_pending_cents=pending,recovery_pending_cents=recovery,pending_cents=pending+recovery,
        received=bool(payments and not pending),partial=bool(payments and pending),
        received_cents=net-pending-recovery,settled_by_return=bool(not payments and credit and net==0))


def quote(c,sale,amount,commission=None):
    if type(amount) is not int or amount<=0:raise StorageError('Indica un importe de abono mayor que cero.')
    state=financials(c,sale);pending=state['collection_pending_cents']
    if amount>pending:raise StorageError('El abono supera el saldo pendiente de la venta.')
    terms=c.execute('SELECT * FROM sale_payment_terms WHERE sale_id=?',(sale['id'],)).fetchone()
    if terms and commission is not None and commission!=terms['commission_cents']:raise StorageError('La comisión total ya quedó fijada con el primer abono.')
    budget=terms['commission_cents'] if terms else sale['commission_cents'] if commission is None else commission
    retention=terms['withholding_cents'] if terms else deducted(dict(sale,total_cents=state['net_total_cents']))
    return payment_allocation(amount,pending,budget,retention,collected=state['collected_cents'],
                              paid_commission=state['paid_commission_cents'],paid_withholding=state['paid_withholding_cents'])


def payment_allocation(amount,pending,budget,retention,*,collected=0,paid_commission=0,paid_withholding=0):
    """Shared integer-cent preview for existing and not-yet-created sales."""
    if type(amount) is not int or amount<=0:raise StorageError('Indica un importe de abono mayor que cero.')
    if amount>pending:raise StorageError('El abono supera el saldo pendiente de la venta.')
    if type(budget) is not int or budget<0:raise StorageError('Revisa la comisión de la venta.')
    fee_paid=paid_commission;ret_paid=paid_withholding
    fee_left=max(0,budget-fee_paid);ret_left=max(0,retention-ret_paid)
    base=collected+pending
    if not collected and budget+retention>base:raise StorageError('La comisión y la retención superan el total por cobrar.')
    # Cumulative targets avoid postponing every fractional cent to the final installment.
    # Allocate deductions jointly so rounding never exceeds this installment's capacity.
    target=(budget+retention)*(collected+amount)//base
    combined=min(amount,fee_left+ret_left,max(0,target-fee_paid-ret_paid))
    fee_target=budget*(collected+amount)//base
    fee=min(fee_left,combined,max(0,fee_target-fee_paid))
    ret=min(ret_left,combined-fee)
    fee+=min(fee_left-fee,combined-fee-ret)
    # Returns may reduce collectible principal below the outstanding fee. Any fee that
    # cannot be deducted remains in Expenses as pending; historical deductions stay fixed.
    return dict(amount_cents=amount,commission_cents=fee,withholding_cents=ret,
                deposit_cents=amount-fee-ret,pending_cents=pending-amount,
                commission_budget=budget,withholding_budget=retention,
                undeducted_commission_cents=fee_left-fee if amount==pending else 0)


def project(c,key):
    rows=[r for r in history(c,key) if not r['cancelled_at']]
    c.execute('DELETE FROM receipts WHERE sale_id=?',(key,))
    c.execute('DELETE FROM sale_collection_amounts WHERE sale_id=?',(key,))
    if not rows:return
    latest=max(rows,key=lambda r:(r['received_on'],r['id']))
    c.execute('INSERT INTO receipts VALUES(?,?,?,?)',(key,latest['received_on'],latest['account_id'],sum(r['commission_cents'] for r in rows)))
    c.execute('INSERT INTO sale_collection_amounts VALUES(?,?,?)',(key,sum(r['amount_cents'] for r in rows),sum(r['withholding_cents'] for r in rows)))


def add(repo,key,amount,on,account,*,request_id,method_id=None,expected_sale=None,commission=None,require_permission=True):
    c=repo.connection
    if type(on) is not date:raise StorageError('Selecciona una fecha válida.')
    if not isinstance(request_id,str) or not request_id or len(request_id)>128:raise StorageError('Falta el identificador de guardado.')
    raw=json.dumps([key,amount,str(on),account,method_id,commission],sort_keys=True)
    old=c.execute('SELECT * FROM sale_payments WHERE request_id=?',(request_id,)).fetchone()
    if old:
        if old['request_payload']!=raw:raise StorageError('Este abono ya fue guardado con otros datos.')
        if old['cancelled_at']:raise StorageError('Este abono fue anulado; utiliza un nuevo registro.')
        return repo._get(key)
    if require_permission:repo._require_permission('edit')
    sale=repo._editable(key)
    if expected_sale is not None and sale!=expected_sale:raise StorageError('La venta cambió. Vuelve a abrir el cobro para revisar su saldo.')
    if not sale['sold_on']<=str(on)<=str(date.today()):raise StorageError('La fecha de cobro debe estar entre la venta y hoy.')
    last_event=c.execute('SELECT MAX(returned_on) FROM customer_returns WHERE sale_id=?',(key,)).fetchone()[0]
    last_payment=max((p['received_on'] for p in sale['payments']),default='')
    last_cancel=c.execute('SELECT MAX(cancelled_on) FROM customer_returns WHERE sale_id=?',(key,)).fetchone()[0]
    if str(on)<max(last_event or '',last_payment,last_cancel or ''):raise StorageError('El abono debe ser posterior o igual a los cobros y devoluciones registrados.')
    repo._account(account)
    method_id=method_id if method_id is not None else sale['method_id']
    method=c.execute('SELECT * FROM payment_methods WHERE id=?',(method_id,)).fetchone()
    if not method or (not method['enabled'] and method_id!=sale['method_id']):raise StorageError('Selecciona una forma de pago activa.')
    if method['account_kind']=='bank' and c.execute('SELECT kind FROM accounts WHERE id=?',(account,)).fetchone()[0]!='bank':
        raise StorageError('Para esta forma de pago elige una cuenta bancaria o billetera.')
    values=quote(c,sale,amount,commission)
    c.execute('INSERT OR IGNORE INTO sale_payment_terms VALUES(?,?,?)',(key,values['commission_budget'],values['withholding_budget']))
    c.execute('''INSERT INTO sale_payments(sale_id,amount_cents,received_on,account_id,method_id,method_name,
        commission_cents,withholding_cents,request_id,request_payload,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
        (key,amount,str(on),account,method_id,method['name'],values['commission_cents'],values['withholding_cents'],request_id,raw,datetime.now(timezone.utc).isoformat()))
    project(c,key)
    after=repo._get(key)
    c.execute('INSERT INTO sale_revisions(sale_id,created_at,before_json,after_json) VALUES(?,?,?,?)',
        (key,datetime.now(timezone.utc).isoformat(),json.dumps(sale,ensure_ascii=False),json.dumps(after,ensure_ascii=False)))
    return after
