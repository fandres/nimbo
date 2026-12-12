"""Conciliación manual. Los cortes son revisiones del libro, nunca movimientos."""
import hashlib
import json

from .expenses_repository import payload
from .storage import StorageError


def review(account, end, movements, events):
    opened = account['opened_on']
    if not opened or opened > str(end):
        raise StorageError('Configura el saldo inicial de esta cuenta antes del corte.')

    # Hash the ledger once in chronological order, including the identity of
    # individual installments. Row indexes are reused only for an identical prefix.
    rows = [r for r in movements if r['account_id'] == account['id'] and r['date'] >= opened]
    rows.sort(key=lambda r: (r['date'], r['origin'], r['source_id'], r.get('payment_id', 0)))
    digest = hashlib.sha256(payload([account['id'], opened, account['opening_cents'], account['revision']]).encode())
    history = [dict(json.loads(e['snapshot']), id=e['id'], saved_at=e['changed_at']) for e in events]
    cutoffs = {str(end)} | {h['cutoff'] for h in history}
    signatures = {}
    count = 0
    for day in sorted(cutoffs):
        while count < len(rows) and rows[count]['date'] <= day:
            r = rows[count]
            digest.update(payload([r['date'], r['origin'], r['source_id'], r.get('payment_id'),
                                   r['kind'], r['delta'], r['concept']]).encode())
            count += 1
        signatures[day] = (digest.hexdigest(), count)

    history.sort(key=lambda h: (h['cutoff'], h['id']), reverse=True)
    for h in history:
        h['difference'] = h['actual'] - h['balance']
        if h['signature'] != signatures[h['cutoff']][0]:
            h['status'] = 'Revisar'
        elif h['difference'] or h['pending']:
            h['status'] = 'Pendiente'
        else:
            h['status'] = 'Conciliado'

    signature, count = signatures[str(end)]
    rows = rows[:count]
    previous = next((h for h in history if h['cutoff'] <= str(end)), None)
    exact = previous if previous and previous['cutoff'] == str(end) else {}
    checked = set()
    if previous and previous['status'] != 'Revisar':
        checked = set(range(signatures[previous['cutoff']][1])).difference(previous['pending'])
    return dict(account_id=account['id'], kind=account['kind'], end=end, rows=rows, checked=checked,
                balance=account['opening_cents'] + sum(r['delta'] for r in rows),
                actual=exact.get('actual'), note=exact.get('note', ''), history=history,
                signature=signature, revision=previous['id'] if previous else None)
