"""Management profitability snapshot, separate from cash flow and tax settlement."""
from collections import defaultdict
from .storage import operation
from .fifo_repository import reconstruct_fifo
from .sales_repository import SalesRepository
from .expenses_repository import ExpensesRepository
from .expenses import ExpenseFilter
from .inventory_outflows import OutflowsRepository, REASONS


class ProfitabilityRepository:
    def __init__(self, connection):
        self.connection = connection

    def report(self, start, end, query=''):
        if start > end:
            raise ValueError('Revisa el rango de fechas.')
        query = query.strip()
        with operation(self.connection):
            ledger = reconstruct_fifo(self.connection)
            sales = SalesRepository(self.connection)
            kinds = {r['id']: r['kind'] for r in self.connection.execute('SELECT id,kind FROM products')}
            rows = []
            for record in self.connection.execute('SELECT id FROM sales WHERE cancelled_at IS NULL AND sold_on BETWEEN ? AND ? ORDER BY sold_on DESC,id DESC', (str(start), str(end))):
                sale = sales._get(record['id'])
                text = ' '.join([sale['customer_name'], sale['customer_alias'], sale['invoice_ref']] +
                                [line['code']+' '+line['name'] for line in sale['lines']])
                if query.casefold() not in text.casefold():
                    continue
                quantities = defaultdict(int)
                for line in sale['lines']:
                    quantities[line['product_id']] += line['quantity']
                known, unknown, provisional = 0, False, False
                reasons, purchases = set(), set()
                for product, quantity in quantities.items():
                    if kinds.get(product) != 'product':
                        unknown = True
                        reasons.add('Servicio sin costo directo registrado')
                        continue
                    allocation=('sale-original',sale['id']) if (('sale-original',sale['id']),product) in ledger.allocations else sale['id']
                    value = ledger.value(allocation, product)
                    if not sale['stock_tracked'] or value['quantity'] != quantity:
                        unknown = True
                        reasons.add('Venta sin costo trazable para todas sus unidades')
                        continue
                    known += value['known_cents']
                    unknown |= value['cost_cents'] is None
                    provisional |= value['provisional']
                    reasons.update(value['reasons'])
                    purchases.update(value['purchases'])
                terms=self.connection.execute('SELECT commission_cents FROM sale_payment_terms WHERE sale_id=?',(sale['id'],)).fetchone()
                commission = terms[0] if terms else sale['commission_cents']
                estimated = sale['paid_commission_cents'] < commission
                if estimated:
                    reasons.add('Comisión estimada; pendiente de confirmar el cobro')
                income = sale['total_cents'] - sale['vat_cents']
                shipping = sale['shipping_cost_cents'] if sale['shipping_enabled'] else 0
                rows.append(dict(id=sale['id'], sold_on=sale['sold_on'], customer=sale['customer_name'],
                    invoice=sale['invoice_ref'], income_cents=income, cost_cents=None if unknown else known,
                    known_cost_cents=known, commission_cents=commission, shipping_cents=shipping,
                    margin_cents=None if unknown else income-known-commission-shipping,
                    provisional=provisional or estimated, reasons=sorted(reasons), purchases=sorted(purchases)))
            from .customer_returns import CustomerReturnsRepository
            returns=[]
            for ret in CustomerReturnsRepository(self.connection).list():
                events=[(ret['returned_on'],-1,'Devolución')]
                if ret['cancelled_on']:events.append((ret['cancelled_on'],1,'Anulación de devolución'))
                events=[e for e in events if str(start)<=e[0]<=str(end)]
                if not events:continue
                original=sales._get(ret['sale_id'])
                text=' '.join([original['customer_name'],original['customer_alias'],original['invoice_ref']]+[l['code']+' '+l['name'] for l in ret['lines']])
                if query.casefold() not in text.casefold():continue
                recovered=0;unknown=False;provisional=False;reasons=set();purchases=set()
                for line in ret['lines']:
                    if line['disposition']!='available':continue
                    value=ledger.value(('customer-return-original' if ret['cancelled_at'] else 'customer-return',line['id']),line['product_id'])
                    recovered+=value['known_cents'];unknown|=value['cost_cents'] is None
                    provisional|=value['provisional'];reasons.update(value['reasons']);purchases.update(value['purchases'])
                returns.append(dict(ret,recovered_cost_cents=None if unknown else recovered))
                for event_day,sign,label in events:
                    income=sign*(ret['credit_cents']-ret['vat_cents'])
                    cost=sign*recovered
                    rows.append(dict(id=ret['sale_id'],sold_on=event_day,customer=original['customer_name'],
                        invoice=f"{label} #{ret['id']}",income_cents=income,cost_cents=None if unknown else cost,
                        known_cost_cents=cost,commission_cents=0,shipping_cents=0,
                        margin_cents=None if unknown else income-cost,provisional=provisional,
                        reasons=sorted(reasons)+[label+' de cliente'],purchases=sorted(purchases)))
            expenses = ExpensesRepository(self.connection)
            movements = expenses._filter(expenses._movements(), ExpenseFilter(start=start, end=end))
            other_expenses = sum(r['amount_cents'] for r in movements if r['origin'] != 'sale')
            unknown_count = sum(row['cost_cents'] is None for row in rows)
            margin = None if unknown_count else sum(row['margin_cents'] for row in rows)
            outflows = [] if query else OutflowsRepository(self.connection).rows_from_ledger(ledger, start, end)
            outflow_totals = {}
            for reason in REASONS:
                values = [r['valuation'] for r in outflows if r['reason'] == reason]
                known = sum(v['known_cents'] for v in values)
                unknown = sum(v['cost_cents'] is None for v in values)
                outflow_totals[reason] = dict(known_cents=known, cost_cents=None if unknown else known,
                    unknown_count=unknown, provisional=any(v['provisional'] for v in values))
            operational = [v for k,v in outflow_totals.items() if k != 'personal']
            outflow_unknown = sum(v['unknown_count'] for v in operational)
            outflow_cost = None if outflow_unknown else sum(v['known_cents'] for v in operational)
            result = margin-other_expenses-outflow_cost if margin is not None and outflow_cost is not None and not query else None
            return dict(rows=rows, returns=returns, income_cents=sum(r['income_cents'] for r in rows),
                        known_cost_cents=sum(r['known_cost_cents'] for r in rows),
                        commission_cents=sum(r['commission_cents'] for r in rows),
                        shipping_cents=sum(r['shipping_cents'] for r in rows), margin_cents=margin,
                        expenses_cents=other_expenses, result_cents=result,
                        outflows=outflows, outflow_totals=outflow_totals, outflow_cost_cents=outflow_cost,
                        outflow_unknown_count=outflow_unknown,
                        unknown_count=unknown_count,
                        provisional=any(r['provisional'] for r in rows) or any(v['provisional'] for v in operational), query=query)
