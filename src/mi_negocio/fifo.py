"""Read-only FIFO valuation in integer-cent ranges, independent of stock writes."""
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field


@dataclass
class Lot:
    key: object
    product_id: int
    quantity: int
    total_cents: int | None
    order: tuple
    purchase_id: int | None = None
    receipt_id: int | None = None
    reason: str = ''
    provisional: bool = False
    free: list = field(default_factory=list)

    def __post_init__(self):
        self.free = [(0, self.quantity)] if self.quantity else []

    def cost(self, start, quantity):
        if self.total_cents is None:
            return None
        return self.total_cents*(start+quantity)//self.quantity - self.total_cents*start//self.quantity


class FifoLedger:
    def __init__(self):
        self.lots = defaultdict(list)
        self.allocations = defaultdict(list)

    def add(self, lot):
        self.lots[lot.product_id].append(lot)
        self.lots[lot.product_id].sort(key=lambda item: item.order)

    def available(self, product_id):
        return sum(q for lot in self.lots[product_id] for _, q in lot.free)

    def consume(self, product_id, quantity, sale_id=None, receipt_id=None):
        taken = []
        for lot in self.lots[product_id]:
            if receipt_id is not None and lot.receipt_id != receipt_id:
                continue
            while quantity and lot.free:
                start, count = lot.free.pop(0)
                used = min(quantity, count)
                taken.append((lot, start, used))
                if used < count:
                    lot.free.insert(0, (start+used, count-used))
                quantity -= used
            if not quantity:
                break
        if quantity and receipt_id is None:
            # Historical inconsistency: preserve the quantity, never invent its price.
            lot = Lot(('missing', sale_id, product_id), product_id, quantity, None,
                      ('', 0), reason='Movimiento sin existencias trazables')
            lot.free = []
            taken.append((lot, 0, quantity))
            quantity = 0
        if sale_id is not None:
            self.allocations[sale_id, product_id].extend(taken)
        return quantity

    def restore(self, sale_id, product_id, quantity):
        tranches = self.allocations[sale_id, product_id]
        while quantity and tranches:
            lot, start, count = tranches.pop()
            used = min(quantity, count)
            if used < count:
                tranches.append((lot, start, count-used))
            if lot not in self.lots[product_id]:
                self.add(lot)
            lot.free.append((start+count-used, used))
            lot.free.sort()
            quantity -= used
        if quantity:
            self.add(Lot(('return', sale_id, product_id), product_id, quantity, None,
                         ('', 0), reason='Restitución sin costo trazable'))

    def customer_return(self, sale_id, line_id, product_id, quantity, restock):
        original=(('sale-original',sale_id),product_id)
        if original not in self.allocations:
            self.allocations[original]=list(self.allocations[sale_id,product_id])
        tranches=self.allocations[sale_id,product_id]
        target=self.allocations[('customer-return',line_id),product_id]
        while quantity and tranches:
            lot,start,count=tranches.pop();used=min(quantity,count)
            if used<count:tranches.append((lot,start,count-used))
            offset=start+count-used;target.append((lot,offset,used))
            if restock:
                if lot not in self.lots[product_id]:self.add(lot)
                lot.free.append((offset,used));lot.free.sort()
            quantity-=used
        if quantity:
            lot=Lot(('untraced-return',line_id),product_id,quantity,None,('',0),reason='Devolución sin costo trazable')
            target.append((lot,0,quantity))
            if restock:self.add(lot)

    def cancel_customer_return(self, sale_id, line_id, product_id, restocked):
        from .storage import StorageError
        key=(('customer-return',line_id),product_id)
        tranches=self.allocations[key]
        if not tranches:raise StorageError('No se encuentran las unidades originales de esta devolución.')
        # Validate every exact cent range before removing any free stock.
        if restocked:
            for lot,start,qty in tranches:
                covered=sum(max(0,min(start+qty,a+n)-max(start,a)) for a,n in lot.free)
                if covered!=qty:raise StorageError('Las unidades devueltas ya fueron vendidas o utilizadas. Corrige esos movimientos antes de anular; otras unidades del modelo no las sustituyen.')
            for lot,start,qty in tranches:
                kept=[]
                for a,n in lot.free:
                    end=a+n
                    if end<=start or a>=start+qty:kept.append((a,n));continue
                    if a<start:kept.append((a,start-a))
                    if end>start+qty:kept.append((start+qty,end-start-qty))
                lot.free=kept
        self.allocations[('customer-return-original',line_id),product_id]=list(tranches)
        self._reinsert_sale_ranges(sale_id, product_id, tranches)
        self.allocations[key]=[]

    def _reinsert_sale_ranges(self, sale_id, product_id, returned):
        # An edit can append an older lot. Restore the sale's own sequence,
        # including split ranges, without reintroducing other active returns.
        original = self.allocations[('sale-original', sale_id), product_id]
        positions = defaultdict(list)
        for index, (lot, start, _) in enumerate(original):
            positions[id(lot)].append((start, index))
        for ranges in positions.values():
            ranges.sort()

        def position(tranche):
            lot, start, _ = tranche
            ranges = positions[id(lot)]
            index = bisect_right(ranges, (start, len(original))) - 1
            # Legacy returns without a traceable allocation go last.
            return (ranges[index][1] if index >= 0 else len(original), start)

        active = self.allocations[sale_id, product_id]
        active.extend(returned)
        active.sort(key=position)

    def reverse(self, receipt_id, product_id, quantity):
        for lot in self.lots[product_id]:
            if lot.receipt_id == receipt_id:
                lot.total_cents = None
                lot.reason = 'Recepción de origen revertida'
        remaining = self.consume(product_id, quantity, receipt_id=receipt_id)
        if remaining:
            self.consume(product_id, remaining)

    def value(self, sale_id, product_id):
        tranches = self.allocations[sale_id, product_id]
        known = sum(lot.cost(start, qty) or 0 for lot, start, qty in tranches)
        unknown = not tranches or any(lot.total_cents is None for lot, _, _ in tranches)
        return dict(cost_cents=None if unknown else known, known_cents=known,
                    quantity=sum(q for _, _, q in tranches),
                    provisional=any(lot.provisional for lot, _, _ in tranches),
                    reasons=sorted({lot.reason for lot, _, _ in tranches if lot.reason}),
                    purchases=sorted({lot.purchase_id for lot, _, _ in tranches if lot.purchase_id is not None}))
