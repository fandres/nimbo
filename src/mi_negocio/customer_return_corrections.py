"""Compensating return cancellations and independently confirmed cash recoveries."""
from datetime import date,datetime,timezone
from .storage import StorageError,operation


def migrate_corrections(c):
    columns={r[1] for r in c.execute('PRAGMA table_info(customer_returns)')}
    for name,kind in [('cancelled_at','TEXT'),('cancelled_on','TEXT'),('cancellation_reason',"TEXT NOT NULL DEFAULT ''"),
                      ('recovery_due_cents','INTEGER NOT NULL DEFAULT 0'),('recovered_on','TEXT'),('recovery_account_id','INTEGER REFERENCES accounts(id)')]:
        if name not in columns:c.execute(f'ALTER TABLE customer_returns ADD COLUMN {name} {kind}')
    c.execute('PRAGMA user_version=33')


def recovery_pending(c,sale_id):
    return c.execute('SELECT COALESCE(SUM(recovery_due_cents),0) FROM customer_returns WHERE sale_id=? AND cancelled_at IS NOT NULL AND recovered_on IS NULL',(sale_id,)).fetchone()[0]


def preview(repo,key):
    with operation(repo.connection):
        row=repo.get(key)
        receipt=repo.connection.execute('SELECT * FROM receipts WHERE sale_id=?',(row['sale_id'],)).fetchone()
        revision=repo.connection.execute('SELECT revision FROM inventory_state WHERE id=1').fetchone()[0]
        from .sale_payments import financials
        sale=dict(repo.connection.execute('SELECT * FROM sales WHERE id=?',(row['sale_id'],)).fetchone())
        state=financials(repo.connection,sale)
        paid_before=sum(p['amount_cents'] for p in state['payments'] if (row['refund_cents']>0 if p['request_payload']=='legacy' else p['created_at']<=row['created_at']))
        debt=row['credit_cents']-row['refund_cents'] if not paid_before and state['payments'] and not state['collection_pending_cents'] else 0
        due=(row['refund_cents'] if row['refunded_on'] else 0)+debt
        return dict(row=row,receipt=dict(receipt) if receipt else None,revision=revision,recovery_due_cents=due,recovery_debt_cents=debt,collection_state=state)


def cancel(repo,key,on,reason,expected=None):
    from .customer_returns import day
    day(on)
    if not isinstance(reason,str) or not reason.strip() or len(reason)>2000:raise StorageError('Escribe el motivo de anulación (hasta 2000 caracteres).')
    c=repo.connection
    with operation(c):
        state=preview(repo,key);row=state['row']
        if row['cancelled_at']:
            if row['cancelled_on']==str(on) and row['cancellation_reason']==reason.strip():return row
            raise StorageError('Esta devolución ya fue anulada. Se conserva el motivo original.')
        if expected is not None and expected!=state:raise StorageError('La devolución, su pago o el inventario cambió. Revisa nuevamente antes de anular.')
        earliest=max(row['returned_on'],row['refunded_on'] or '',state['receipt']['received_on'] if state['receipt'] else '')
        if not earliest<=str(on)<=str(date.today()):raise StorageError('La anulación debe ser posterior o igual a la devolución y sus pagos, y no puede ser futura.')
        from .fifo_repository import reconstruct_fifo
        from .inventory_repository import move
        ledger=reconstruct_fifo(c)
        for line in row['lines']:
            if not line['tracked']:continue
            ledger.cancel_customer_return(row['sale_id'],line['id'],line['product_id'],line['disposition']=='available')
            move(c,line['product_id'],-line['quantity'] if line['disposition']=='available' else 0,
                 f"customer-return-cancel:{line['id']}",'customer_return_cancellation',f'Anulación de devolución #{key}: '+reason.strip())
        c.execute('UPDATE customer_returns SET cancelled_at=?,cancelled_on=?,cancellation_reason=?,recovery_due_cents=?,recovery_debt_cents=? WHERE id=?',
                  (datetime.now(timezone.utc).isoformat(),str(on),reason.strip(),state['recovery_due_cents'],state['recovery_debt_cents'],key))
        return repo.get(key)


def recover(repo,key,on,account):
    from .customer_returns import day
    from .money_repository import MoneyRepository
    day(on)
    with operation(repo.connection):
        row=repo.get(key)
        if not row['cancelled_at'] or row['recovery_due_cents']<=0:raise StorageError('Esta devolución no tiene dinero por recuperar.')
        if row['recovered_on']:
            if row['recovered_on']==str(on) and row['recovery_account_id']==account:return row
            raise StorageError('La recuperación ya está registrada y se conserva en el historial.')
        if not row['cancelled_on']<=str(on)<=str(date.today()):raise StorageError('La recuperación debe estar entre la fecha de anulación y hoy.')
        MoneyRepository(repo.connection)._account(account,False)
        repo.connection.execute('UPDATE customer_returns SET recovered_on=?,recovery_account_id=? WHERE id=?',(str(on),account,key))
        return repo.get(key)
