"""Reconstruct valuation using existing inventory events; never writes or commits."""
from collections import defaultdict
from dataclasses import dataclass, field
import json
from .fifo import FifoLedger, Lot
from .purchase_allocation import ALLOCATION_FIELDS, purchase_progress
from .purchases_repository import PurchasesRepository, draft_from_record
from .storage import StorageError


@dataclass
class RestoreTrial:
    """Replay as if the sale never left inventory, independently per product."""
    trash_key: str
    original_costs: dict = field(default_factory=dict)
    conflicts: set = field(default_factory=set)

    def can_replay(self, ledger, product, delta, kind, parts):
        if product in self.conflicts:
            return False
        if delta < 0:
            if kind == 'reversal':
                # A reversal must still be able to remove its own receipt.
                available = sum(q for lot in ledger.lots[product] if lot.receipt_id == int(parts[1])
                                for _, q in lot.free)
            else:
                available = ledger.available(product)
            if available < -delta:
                self.conflicts.add(product)
                return False
        return True


def reconstruct_fifo(connection, *, trial=None):
    ledger = FifoLedger()
    state = connection.execute('SELECT * FROM inventory_state WHERE id=1').fetchone()
    receipts = {r['id']: dict(r) for r in connection.execute('SELECT * FROM purchase_receipts')}
    deleted_dates = dict(connection.execute('SELECT id,received_on FROM trash_receipt_dates'))
    lines = defaultdict(list)
    for row in connection.execute('SELECT * FROM receipt_lines ORDER BY id'):
        lines[row['receipt_id']].append(dict(row))
    purchase_lines = {r['id']: dict(r) for r in connection.execute('SELECT * FROM purchase_lines')}
    progress = {}
    repo = PurchasesRepository(connection)
    for row in connection.execute('SELECT id FROM purchases'):
        record = repo._get(row['id'])
        progress[row['id']] = purchase_progress(draft_from_record(record), bool(record['cancelled_at']))['state']

    def add_receipt(receipt_id, product_id):
        receipt = receipts.get(receipt_id)
        added = 0
        for line in lines[receipt_id]:
            if line['product_id'] != product_id:
                continue
            source = purchase_lines.get(line['purchase_line_id'])
            reason, total, provisional = '', None, False
            if (not receipt or not source or source['quantity'] != line['quantity']
                    or source['product_id'] != product_id or source['purchase_id'] != receipt['purchase_id']):
                reason = 'Línea de compra de origen no coincide con la recepción'
            elif receipt['reversed_at']:
                reason = 'Recepción de origen revertida'
            elif progress.get(receipt['purchase_id']) == 'cancelled':
                reason = 'Compra de origen anulada'
            else:
                total = source['subtotal_cents'] + source['vat_cents']
                total += sum(source[field] for field in ALLOCATION_FIELDS.values())
                total += sum(json.loads(source['extra_allocations_json'] or '{}').values())
                provisional = progress.get(receipt['purchase_id']) != 'complete'
                if provisional:
                    reason = 'Compra con costos pendientes o gastos sin distribuir'
            ledger.add(Lot(('receipt', line['id']), product_id, line['quantity'], total,
                           (receipt['received_on'] if receipt else '', receipt_id, line['id']),
                           purchase_id=receipt['purchase_id'] if receipt else None,
                           receipt_id=receipt_id, reason=reason, provisional=provisional))
            added += line['quantity']
        return added

    baseline = [r[0] for r in connection.execute('SELECT receipt_id FROM inventory_baseline_receipts ORDER BY receipt_id')]
    # Paired events still belong to the stock history. Only valuation skips them.
    # Older restore: events retain their original allocation at restoration time.
    paired = {(product, 'trash:' + key.split(':', 1)[1]) for product, key in connection.execute(
        "SELECT product_id,operation_key FROM inventory_movements WHERE kind='sale' AND operation_key GLOB 'restore-fifo:*'")}
    for event in connection.execute('SELECT * FROM inventory_movements ORDER BY id'):
        product, delta, kind = event['product_id'], event['delta'], event['kind']
        parts = event['operation_key'].split(':')
        if parts[0] == 'restore-fifo' or (product, event['operation_key']) in paired:
            continue
        if trial and event['operation_key'] == trial.trash_key:
            trial.original_costs[product] = ledger.value(int(parts[1]), product)['cost_cents']
            continue
        testing = trial is not None and product in trial.original_costs
        if testing and not trial.can_replay(ledger, product, delta, kind, parts):
            continue
        if kind == 'opening':
            added = sum(add_receipt(key, product) for key in baseline) if state['mode'] == 'receipts' else 0
            if delta > added:
                ledger.add(Lot(('opening', event['id']), product, delta-added, None,
                               (event['created_at'][:10], 0, event['id']), reason='Existencias iniciales sin costo trazable'))
            elif added > delta:
                ledger.consume(product, added-delta)
        elif kind == 'receipt':
            rid = int(parts[1])
            if rid in deleted_dates:
                # Conservar el orden de los lotes hasta el movimiento de reversión.
                ledger.add(Lot(('archived', event['id']), product, delta, None,
                               (deleted_dates[rid], rid, event['id']), receipt_id=rid))
                continue
            added = add_receipt(rid, product)
            if added < delta:
                ledger.add(Lot(('missing-receipt', event['id']), product, delta-added, None,
                               (event['created_at'][:10], 0, event['id']), reason='Recepción sin detalle trazable'))
        elif kind in ('sale', 'cancellation'):
            sale_id = int(parts[1])
            if delta < 0:
                ledger.consume(product, -delta, sale_id=sale_id)
            elif delta > 0:
                ledger.restore(sale_id, product, delta)
        elif kind == 'customer_return':
            line=connection.execute('SELECT l.*,r.sale_id FROM customer_return_lines l JOIN customer_returns r ON r.id=l.return_id WHERE l.id=?',(int(parts[1]),)).fetchone()
            ledger.customer_return(line['sale_id'],line['id'],product,line['quantity'],line['disposition']=='available')
        elif kind == 'customer_return_cancellation':
            line=connection.execute('SELECT l.*,r.sale_id FROM customer_return_lines l JOIN customer_returns r ON r.id=l.return_id WHERE l.id=?',(int(parts[1]),)).fetchone()
            try:
                ledger.cancel_customer_return(line['sale_id'],line['id'],product,line['disposition']=='available')
            except StorageError:
                if not testing:
                    raise
                # The proposed allocation would invalidate an existing cancellation.
                trial.conflicts.add(product)
        elif kind == 'outflow':
            key = ('outflow', int(parts[1]))
            ledger.consume(product, -delta, sale_id=key)
            # Historical tranches remain consultable after cancellation. Only the
            # active allocation is restored or participates in receipt protection.
            ledger.allocations[('outflow-original', key[1]), product] = list(ledger.allocations[key, product])
        elif kind == 'outflow_cancellation':
            ledger.restore(('outflow', int(parts[1])), product, delta)
        elif kind == 'reversal':
            ledger.reverse(int(parts[1]), product, -delta)
        elif delta < 0:
            ledger.consume(product, -delta)
        elif delta > 0:
            ledger.add(Lot(('adjustment', event['id']), product, delta, None,
                           (event['created_at'][:10], 0, event['id']), reason='Ajuste positivo sin costo de compra'))
    return ledger


def receipt_has_sales(connection, receipt_id, *, require_full_lot=False):
    ledger = reconstruct_fifo(connection)
    if require_full_lot:
        available = defaultdict(int)
        for product, lots in ledger.lots.items():
            for lot in lots:
                if lot.receipt_id == receipt_id:
                    available[product] += sum(count for _, count in lot.free)
        for product, qty in connection.execute(
                'SELECT product_id,SUM(quantity) FROM receipt_lines WHERE receipt_id=? GROUP BY product_id',
                (receipt_id,)):
            if available[product] < qty:
                return True
    active = {r[0] for r in connection.execute('SELECT id FROM sales WHERE cancelled_at IS NULL')}
    active.update(('outflow', r[0]) for r in connection.execute('SELECT id FROM inventory_outflows WHERE cancelled_at IS NULL'))
    active.update(('customer-return',r[0]) for r in connection.execute("SELECT id FROM customer_return_lines"))
    return any(lot.receipt_id == receipt_id and qty > 0
               for (sale_id, _), tranches in ledger.allocations.items() if sale_id in active
               for lot, _, qty in tranches)
