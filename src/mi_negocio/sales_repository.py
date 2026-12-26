"""Ventas y pagos atómicos con instantáneas históricas."""
from dataclasses import asdict
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from uuid import uuid4
from collections import defaultdict
from .customer_returns import total_credit, guard_returns, snapshot_policy
from .customer_return_corrections import recovery_pending
from .withholding import deducted
from .vat import sale_line_amounts
from .discounts import discount_inputs
from .sale_trash import SaleTrash, now as trash_now
from . import sale_editing
from .custom_fields import CustomFields
from .commissions import effective_fee, decode_tiers, validate_fee
from .sales import calculate_totals, validate_sale, check_cents, SalesFilter, informative_withholding, SHIPPING_PAYMENT_KINDS
from .receivables import matches_aging
from .storage import FieldError, StorageError, operation


class SalesRepository:
    def __init__(self, connection):
        self.connection = connection
        self.trash = SaleTrash(connection)
        self.fields = CustomFields(connection, 'sales')

    def update_note(self, sale_id, text, *, expected_sale):
        with operation(self.connection):
            self._require_permission('edit')
            before = self._editable(sale_id)
            if before != expected_sale:
                raise StorageError('La venta cambió. Vuelve a abrirla antes de modificar la nota.')
            self.connection.execute('UPDATE sales SET internal_note=? WHERE id=?', (text.strip(), sale_id))
            return self._record_change(before)

    def update_fields(self, sale_id, values, *, expected_sale):
        with operation(self.connection):
            self._require_permission('edit')
            before = self._editable(sale_id)
            if before != expected_sale:
                raise StorageError('La venta cambió. Vuelve a abrirla para revisar sus datos.')
            self.fields.write(sale_id, values, previous=before['custom_values'])
            return self._record_change(before)

    def permissions(self):
        return {r['action']:bool(r['enabled']) for r in self.connection.execute('SELECT * FROM sale_permissions')}

    def set_permission(self, action, enabled):
        if action not in ('edit','cancel','delete'):raise StorageError('Permiso no válido.')
        with operation(self.connection):
            self.connection.execute('UPDATE sale_permissions SET enabled=? WHERE action=?',(int(bool(enabled)),action))

    def _require_permission(self, action):
        if not self.permissions()[action]:
            raise StorageError('Esta acción está deshabilitada en Configuración → Ventas.')

    def history(self, sale_id):
        with operation(self.connection):
            return [dict(r) for r in self.connection.execute('SELECT * FROM sale_revisions WHERE sale_id=? ORDER BY id DESC',(sale_id,))]

    def delete(self, sale_id):
        with operation(self.connection):
            self._require_permission('delete')
            sale=self._get(sale_id)
            guard_returns(self.connection,sale_id)
            self.trash._store(sale)

    def edit_policy(self):
        return dict(self.connection.execute('SELECT mode,days,allow_paid FROM sale_edit_policy WHERE id=1').fetchone())

    def set_edit_policy(self, mode, days, allow_paid):
        if mode not in ('end_day', 'hours24', 'days') or type(days) is not int or not 1 <= days <= 365:
            raise StorageError('Elige un plazo de edición válido, de 1 a 365 días.')
        with operation(self.connection):
            self.connection.execute('UPDATE sale_edit_policy SET mode=?,days=?,allow_paid=? WHERE id=1',
                                    (mode, days, int(bool(allow_paid))))

    def edit_deadline_text(self, sale):
        end = sale_editing.deadline(sale, self.edit_policy()).astimezone()
        return f"La edición de productos se cierra el {end:%d/%m/%Y} a las {end:%H:%M}."

    def product_edit_block(self, sale, *, correction=False):
        has_returns = self.connection.execute(
            'SELECT 1 FROM customer_returns WHERE sale_id=?', (sale['id'],)).fetchone()
        return sale_editing.product_block(sale, self.edit_policy(), self.permissions()['edit'], has_returns, correction=correction)

    def sales_with_returns(self):
        with operation(self.connection):
            return {r[0] for r in self.connection.execute('SELECT DISTINCT sale_id FROM customer_returns')}

    def _require_product_edit(self, sale, expected_sale=None):
        if expected_sale is not None and sale != expected_sale:
            raise StorageError('La venta cambió. Vuelve a abrirla para revisar los datos.')
        reason = self.product_edit_block(sale)
        if reason:
            raise StorageError(reason)

    def _record_change(self, before):
        after = self._get(before['id'])
        if before != after:
            self.connection.execute('INSERT INTO sale_revisions(sale_id,created_at,before_json,after_json) VALUES(?,?,?,?)',
                (before['id'], datetime.now(timezone.utc).isoformat(), json.dumps(before, ensure_ascii=False),
                 json.dumps(after, ensure_ascii=False)))
        return after

    def close_products(self, sale_id, *, expected_sale):
        with operation(self.connection):
            sale = self._editable(sale_id)
            self._require_product_edit(sale, expected_sale)
            self.connection.execute('UPDATE sales SET products_closed_at=? WHERE id=?',
                                    (sale_editing.now().isoformat(), sale_id))
            return self._record_change(sale)

    def add_products(self, sale_id, additions, *, expected_sale):
        with operation(self.connection):
            sale = self._editable(sale_id)
            self._require_product_edit(sale, expected_sale)
            additions = tuple(additions)
            if not additions:
                raise StorageError('Selecciona al menos un producto o servicio.')
            self._replace_lines(sale, additions, None, append=True)
            self._validate_withholding(self._get(sale_id), sale['has_withholding'])
            return self._record_change(sale)

    def _extend_retention(self, sale, total):
        extra = deducted(dict(sale, total_cents=total)) - deducted(sale)
        self.connection.execute('UPDATE sale_payment_terms SET withholding_cents=withholding_cents+? WHERE sale_id=?',
                                (extra, sale['id']))

    def _replace_lines(self, sale, lines, discount, *, append=False):
        if append:
            lines = sale_editing.extended_lines(sale, lines)
        elif sale['receipt'] or sale['payments']:
            raise StorageError('La venta tiene cobros registrados. Solo puedes agregar productos.')
        if discount is None:
            discount = discount_inputs(sale)
        totals = sale_editing.edited_totals(sale, lines, discount)
        keep = len(sale['lines']) if append else 0
        old={l['product_id']:l for l in sale['lines']}
        products={}
        for line in lines[keep:]:
            p=self.connection.execute('SELECT * FROM products WHERE id=?',(line.product_id,)).fetchone()
            if not p or (not p['active'] and (append or line.product_id not in old)):
                raise StorageError('Selecciona un producto activo del catálogo.')
            products[line.product_id]=p
        from .inventory_repository import move
        tracked=sale['stock_tracked']
        if tracked:
            delta=defaultdict(int)
            if not append:
                consumed=self.connection.execute('SELECT product_id,SUM(delta) AS delta FROM inventory_movements WHERE operation_key=? OR operation_key LIKE ? GROUP BY product_id',
                    (f"sale:{sale['id']}",f"sale-edit:{sale['id']}:%")).fetchall()
                for movement in consumed:delta[movement['product_id']]-=movement['delta']
            for line in lines[keep:]:
                if products[line.product_id]['kind']=='product':delta[line.product_id]-=line.quantity
            operation_key=f"sale-edit:{sale['id']}:{uuid4().hex}"
            reason = 'Productos agregados a venta' if append else 'Corrección de venta'
            for product_id,change in delta.items():
                if change:move(self.connection,product_id,change,operation_key,'sale',f"{reason} #{sale['id']}")
        if not append:
            self.connection.execute('DELETE FROM sale_lines WHERE sale_id=?',(sale['id'],))
        amounts = sale_line_amounts(lines, bool(sale['vat_enabled']), Decimal(sale['vat_rate']),
                                    bool(sale['vat_included']), discount_cents=totals.discount_cents)
        for index, (line, total) in enumerate(zip(lines, amounts)):
            if index < keep:
                # El prorrateo del descuento puede cambiar al ampliar la venta.
                self.connection.execute('UPDATE sale_lines SET line_total_cents=? WHERE id=?',
                                        (total, sale['lines'][index]['id']))
                continue
            p=products[line.product_id] if append else old.get(line.product_id,products[line.product_id])
            self.connection.execute('INSERT INTO sale_lines(sale_id,product_id,code,name,quantity,unit_price_cents,line_total_cents) VALUES(?,?,?,?,?,?,?)',
                (sale['id'],line.product_id,p['code'],p['name'],line.quantity,line.unit_price_cents,total))
        commission = totals.commission_cents
        if sale['payments'] or sale['receipt']:
            commission = sale['commission_cents']
            self._extend_retention(sale, totals.total_cents)
        self.connection.execute('''UPDATE sales SET subtotal_cents=?,total_cents=?,commission_cents=?,
            base_cents=?,vat_cents=?,discount_bps=?,discount_cents=? WHERE id=?''',
            (totals.subtotal_cents,totals.total_cents,commission,totals.base_cents,
             totals.vat_cents,discount.get('discount_bps', 0),totals.discount_cents,sale['id']))

    def _account(self, key, allow_card=False):
        if not self.connection.execute('SELECT id FROM accounts WHERE id=? AND enabled=1',(key,)).fetchone():
            raise StorageError('Selecciona una cuenta activa.')
        card=self.connection.execute('SELECT 1 FROM credit_cards WHERE account_id=?',(key,)).fetchone()
        if card and (not allow_card or not self.connection.execute('SELECT enabled FROM credit_card_settings WHERE id=1').fetchone()[0]):
            raise StorageError('Para usar esta tarjeta activa su control y selecciona pago con tarjeta crédito.')

    def _collection_account(self, key, account_kind):
        try:
            self._account(key)
        except StorageError as exc:
            raise FieldError('account', str(exc)) from exc
        if account_kind == 'bank' and self.connection.execute(
                'SELECT kind FROM accounts WHERE id=?', (key,)).fetchone()[0] != 'bank':
            raise FieldError('account', 'Para esta forma de pago elige una cuenta bancaria o billetera.')

    def _get(self, key):
        row=self.connection.execute('SELECT s.*, a.name AS account_name FROM sales s JOIN accounts a ON a.id=s.destination_account_id WHERE s.id=?',(key,)).fetchone()
        if row is None: raise StorageError('La venta no existe.')
        result=dict(row)
        result['custom_values'] = self.fields.values([key]).get(key, {})
        result['lines']=[dict(r) for r in self.connection.execute('SELECT * FROM sale_lines WHERE sale_id=? ORDER BY id',(key,))]
        for name,table in [('receipt','receipts'),('shipping_payment','shipping_payments')]:
            r=self.connection.execute(f'SELECT p.*,a.name AS account_name FROM {table} p LEFT JOIN accounts a ON a.id=p.account_id WHERE sale_id=?',(key,)).fetchone()
            result[name]=dict(r) if r else None
        result['withholding_cents']=informative_withholding(result['total_cents']) if result['has_withholding'] else 0
        result['received']=result['receipt'] is not None
        actual=result['receipt']['commission_cents'] if result['receipt'] else result['commission_cents']
        result['deposit_cents']=result['total_cents']-actual-deducted(result)
        result['return_credit_cents']=total_credit(self.connection,key)
        result['net_total_cents']=result['total_cents']-result['return_credit_cents']
        result['recovery_pending_cents']=recovery_pending(self.connection,key)
        result['pending_cents']=result['recovery_pending_cents'] if result['received'] else result['net_total_cents']
        collection=self.connection.execute('SELECT * FROM sale_collection_amounts WHERE sale_id=?',(key,)).fetchone()
        gross=collection['gross_cents'] if collection else result['total_cents'] if result['received'] else result['net_total_cents']
        retained=collection['withholding_cents'] if collection else deducted(dict(result,total_cents=gross))
        result['collection_gross_cents']=gross;result['collection_withholding_cents']=retained
        if collection:result['withholding_cents']=retained
        result['settled_by_return']=bool(not result['received'] and result['return_credit_cents'] and result['net_total_cents']==0)
        result['deposit_cents']=gross-actual-retained
        refund_due=self.connection.execute('SELECT COALESCE(SUM(refund_cents),0) FROM customer_returns WHERE sale_id=? AND (cancelled_at IS NULL OR refunded_on IS NOT NULL)',(key,)).fetchone()[0]
        recovered=self.connection.execute('SELECT COALESCE(SUM(recovery_due_cents),0) FROM customer_returns WHERE sale_id=? AND recovered_on IS NOT NULL',(key,)).fetchone()[0]
        result['net_after_shipping_cents']=result['deposit_cents']-result['shipping_cost_cents']-refund_due+recovered
        from .sale_payments import financials
        result.update(financials(self.connection,result))
        return result

    def _editable(self, sale_id):
        sale=self._get(sale_id)
        if sale['cancelled_at']:
            raise StorageError('Esta venta está anulada y se conserva solo para consulta.')
        return sale

    def cancel(self, sale_id, reason=''):
        with operation(self.connection):
            self._require_permission('cancel')
            sale=self._get(sale_id)
            guard_returns(self.connection,sale_id)
            if not sale['cancelled_at']:
                from .inventory_repository import cancel_sale
                cancel_sale(self.connection,sale_id)
                self.connection.execute('UPDATE sales SET cancelled_at=?,cancellation_reason=? WHERE id=?',
                    (datetime.now(timezone.utc).isoformat(),reason.strip(),sale_id))
            return self._get(sale_id)

    def get(self, sale_id):
        with operation(self.connection): return self._get(sale_id)

    def create(self,draft,*,request_id,expected_method,receipt=None,shipping_payment=None,contact_id=None,initial_payment_cents=None,custom_values=None,internal_note=''):
        validate_sale(draft)
        if initial_payment_cents is not None and receipt is None:raise StorageError('El abono inicial necesita fecha, cuenta y datos del cobro.')
        if not request_id: raise StorageError('Falta el identificador de guardado.')
        request = asdict(draft)
        internal_note = internal_note.strip()
        if internal_note:
            request['internal_note'] = internal_note
        if custom_values:
            request['custom_values'] = custom_values
        if not draft.discount_bps and not draft.discount_fixed_cents:
            request.pop('discount_bps')
            request.pop('discount_fixed_cents')
        if draft.due_on is None:
            request.pop('due_on')  # Conservar los reintentos de ventas anteriores al esquema 37.
        payload=json.dumps([request,asdict(expected_method),asdict(receipt) if receipt else None,asdict(shipping_payment) if shipping_payment else None],default=str,sort_keys=True)
        if initial_payment_cents is not None:payload=json.dumps([json.loads(payload),{'initial_payment_cents':initial_payment_cents}],sort_keys=True)
        with operation(self.connection):
            if self.connection.execute('SELECT 1 FROM sale_trash WHERE request_id=? AND expires_at>?', (request_id, trash_now())).fetchone():
                raise StorageError('Esta venta está en la papelera. Restáurala desde Ventas.')
            existing=self.connection.execute('SELECT id,request_payload FROM sales WHERE request_id=?',(request_id,)).fetchone()
            if existing:
                if existing['request_payload']!=payload: raise StorageError('La solicitud ya fue guardada con otros datos. Abre una nueva venta.')
                from .contacts import ContactsRepository
                ContactsRepository(self.connection).check_replay('customer',existing['id'],contact_id)
                return self._get(existing['id'])
            method=self.connection.execute('SELECT * FROM payment_methods WHERE id=? AND enabled=1',(draft.method_id,)).fetchone()
            if not method or expected_method.id!=draft.method_id:
                raise StorageError('La forma de pago ya no está habilitada. Actualiza las opciones.')
            snapshot=(method['name'],method['provider'],Decimal(method['rate_percent']),method['fixed_cents'],method['placement'],bool(method['default_received']),method['account_kind'],decode_tiers(method['tiers_json']))
            expected=(expected_method.name,expected_method.provider,expected_method.rate_percent,expected_method.fixed_cents,expected_method.placement,expected_method.default_received,expected_method.account_kind,expected_method.tiers)
            if snapshot!=expected: raise StorageError('Cambió la configuración de pago. Actualiza las opciones y revisa los importes.')
            self._collection_account(draft.destination_account_id, method['account_kind'])
            pricing = dict(vat_enabled=draft.vat_enabled, vat_rate=draft.vat_rate, vat_included=draft.vat_included,
                           discount_bps=draft.discount_bps, discount_fixed_cents=draft.discount_fixed_cents)
            base=calculate_totals(draft.lines,draft.shipping_charged_cents,draft.shipping_cost_cents,Decimal(0),0,**pricing)
            rate,fixed=draft.commission_override if draft.commission_override is not None else effective_fee(expected_method,base.total_cents)
            validate_fee(rate,fixed)
            totals=calculate_totals(draft.lines,draft.shipping_charged_cents,draft.shipping_cost_cents,rate,fixed,**pricing)
            values=(request_id,payload,draft.sold_on.isoformat(),draft.invoice_ref.strip(),draft.method_id,method['name'],method['provider'],str(rate),fixed,draft.destination_account_id,int(draft.shipping_enabled),draft.shipping_charged_cents,draft.shipping_cost_cents,totals.subtotal_cents,totals.total_cents,totals.commission_cents)
            next_id=self.connection.execute('SELECT MAX(last_id,(SELECT COALESCE(MAX(id),0) FROM sales))+1 FROM sale_id_sequence WHERE id=1').fetchone()[0]
            self.connection.execute('UPDATE sale_id_sequence SET last_id=? WHERE id=1',(next_id,))
            values=(next_id, draft.due_on.isoformat() if draft.due_on else None)+values
            key=self.connection.execute('INSERT INTO sales(id,due_on,request_id,request_payload,sold_on,invoice_ref,method_id,method_name,provider,rate_percent,fixed_cents,destination_account_id,shipping_enabled,shipping_charged_cents,shipping_cost_cents,subtotal_cents,total_cents,commission_cents) VALUES('+','.join('?' for _ in values)+')',values).lastrowid
            self.connection.execute('''UPDATE sales SET vat_enabled=?,vat_rate=?,vat_included=?,base_cents=?,
                vat_cents=?,discount_bps=?,discount_cents=? WHERE id=?''',
                (int(draft.vat_enabled),str(draft.vat_rate),int(draft.vat_included),totals.base_cents,
                 totals.vat_cents,draft.discount_bps,totals.discount_cents,key))
            snapshot_policy(self.connection,key)
            self.fields.write(key, custom_values or {}, creating=True)
            self.connection.execute('UPDATE sales SET withholding_deducted=1,registered_at=?,internal_note=? WHERE id=?',
                                    (sale_editing.now().isoformat(), internal_note, key))
            self.connection.execute('UPDATE sales SET customer_alias=?,customer_phone=? WHERE id=?',(draft.customer_alias.strip(),draft.customer_phone.strip(),key))
            carrier_name = ''
            if draft.carrier_id is not None:
                carrier = self.connection.execute('SELECT name FROM carriers WHERE id=? AND enabled=1',(draft.carrier_id,)).fetchone()
                if not carrier or not draft.shipping_enabled:
                    raise StorageError('Selecciona una transportadora activa para el envío.')
                carrier_name = carrier['name']
            self.connection.execute('UPDATE sales SET customer_name=?,carrier_id=?,carrier_name=?,destination_city=?,has_withholding=?,tracking_number=?,customer_identification=?,customer_email=? WHERE id=?',
                (draft.customer_name.strip(),draft.carrier_id,carrier_name,draft.destination_city.strip() if draft.shipping_enabled else '',int(draft.has_withholding),draft.tracking_number.strip() if draft.shipping_enabled else '',draft.customer_identification.strip(),draft.customer_email.strip(),key))
            amounts = sale_line_amounts(draft.lines, draft.vat_enabled, draft.vat_rate, draft.vat_included,
                                        discount_cents=totals.discount_cents)
            for line,line_total in zip(draft.lines, amounts):
                p=self.connection.execute('SELECT code,name FROM products WHERE id=? AND active=1',(line.product_id,)).fetchone()
                if not p: raise StorageError('Un producto ya no está activo. Revisa el catálogo.')
                self.connection.execute('INSERT INTO sale_lines(sale_id,product_id,code,name,quantity,unit_price_cents,line_total_cents) VALUES(?,?,?,?,?,?,?)',(key,line.product_id,p['code'],p['name'],line.quantity,line.unit_price_cents,line_total))
            from .inventory_repository import sale_out
            sale_out(self.connection,key,draft.lines)
            self.connection.execute('UPDATE sales SET stock_tracked=(SELECT initialized FROM inventory_state WHERE id=1) WHERE id=?',(key,))
            self._validate_withholding(self._get(key),draft.has_withholding,receipt.commission_cents if receipt else None)
            if receipt: self._receipt(key,receipt,creating=True,amount_cents=initial_payment_cents)
            if shipping_payment: self._shipping(key,shipping_payment)
            from .contacts import ContactsRepository
            ContactsRepository(self.connection).capture('customer',key,dict(name=draft.customer_name,
                identification=draft.customer_identification,email=draft.customer_email,
                phone=draft.customer_phone,alias=draft.customer_alias),contact_id)
            return self._get(key)

    def _validate_withholding(self,sale,enabled,commission=None):
        proposed=dict(sale,has_withholding=enabled)
        if commission is None:
            commission=sale['receipt']['commission_cents'] if sale['receipt'] else sale['commission_cents']
        if commission+deducted(proposed)>sale['total_cents']:
            raise FieldError('commission', 'La comisión y la retención superan el total cobrado.')

    def update_due_date(self, sale_id, due_on, *, expected_sale):
        with operation(self.connection):
            self._require_permission('edit')
            before = self._editable(sale_id)
            if before != expected_sale:
                raise StorageError('La venta cambió. Vuelve a abrirla antes de ajustar el vencimiento.')
            if before['pending_cents'] <= 0:
                raise StorageError('Esta venta ya no tiene saldo pendiente.')
            if due_on is not None and (type(due_on) is not date or due_on.isoformat() < before['sold_on']):
                raise StorageError('El vencimiento debe ser igual o posterior a la venta.')
            value = due_on.isoformat() if due_on else None
            if before['due_on'] == value:
                return before
            self.connection.execute('UPDATE sales SET due_on=? WHERE id=?', (value, sale_id))
            after = self._get(sale_id)
            self.connection.execute('INSERT INTO sale_revisions(sale_id,created_at,before_json,after_json) VALUES(?,?,?,?)',
                (sale_id, datetime.now(timezone.utc).isoformat(), json.dumps(before), json.dumps(after)))
            return after

    def update_commission(self,sale_id,amount_cents,*,expected_sale=None):
        with operation(self.connection):
            self._require_permission('edit');sale=self._editable(sale_id)
            guard_returns(self.connection,sale_id)
            if expected_sale is not None and sale!=expected_sale:raise StorageError('La venta cambió. Vuelve a abrir para revisar los datos.')
            if sale['receipt']:raise StorageError('La comisión está distribuida entre los cobros; corrige primero sus registros.')
            if type(amount_cents) is not int or amount_cents<0 or amount_cents>sale['total_cents']-deducted(sale):
                raise FieldError('commission', 'La comisión no puede superar el total después de la retención.')
            self.connection.execute('UPDATE sales SET commission_cents=?,rate_percent=0,fixed_cents=? WHERE id=?',(amount_cents,amount_cents,sale_id))
            after=self._get(sale_id)
            self.connection.execute('INSERT INTO sale_revisions(sale_id,created_at,before_json,after_json) VALUES(?,?,?,?)',
                (sale_id,datetime.now(timezone.utc).isoformat(),json.dumps(sale,ensure_ascii=False),json.dumps(after,ensure_ascii=False)))
            return after

    def payment_history(self,sale_id):
        from .sale_payments import history
        with operation(self.connection):return history(self.connection,sale_id)

    def receipt_data(self, sale_id, payment_id=None):
        """Venta vigente o estado justo después de registrar un pago específico."""
        with operation(self.connection):
            sale = self._get(sale_id)
            if sale['cancelled_at']:
                raise StorageError('La venta está anulada. No se puede emitir el comprobante.')
            if payment_id is None:
                return sale, None
            payment = next((p for p in sale['payments'] if p['id'] == payment_id), None)
            if not payment:
                raise StorageError('El pago no pertenece a esta venta o fue anulado.')
            # Los cobros migrados son anteriores al historial de abonos.
            if payment['request_payload'] != 'legacy':
                revisions = self.connection.execute(
                    'SELECT after_json FROM sale_revisions WHERE sale_id=? ORDER BY id', (sale_id,))
                for row in revisions:
                    state = json.loads(row[0])
                    payments = state.get('payments', [])
                    if payments and payments[-1]['id'] == payment_id:
                        return state, payment
            # Sin una instantánea no se debe atribuir el saldo de hoy a un pago antiguo.
            return dict(sale, pending_cents=None), payment

    def cancel_payment(self,payment_id,reason):
        from .sale_payments import project
        if not isinstance(reason,str) or not reason.strip() or len(reason)>2000:raise StorageError('Escribe el motivo de corrección (hasta 2000 caracteres).')
        with operation(self.connection):
            self._require_permission('edit')
            row=self.connection.execute('SELECT * FROM sale_payments WHERE id=?',(payment_id,)).fetchone()
            if not row:raise StorageError('El abono no existe.')
            sale=self._editable(row['sale_id']);guard_returns(self.connection,sale['id'])
            if row['cancelled_at']:raise StorageError('El abono ya fue anulado.')
            latest=self.connection.execute('SELECT MAX(id) FROM sale_payments WHERE sale_id=? AND cancelled_at IS NULL',(sale['id'],)).fetchone()[0]
            if latest!=payment_id:raise StorageError('Corrige primero el último abono para conservar el reparto de comisión y retención.')
            self.connection.execute('UPDATE sale_payments SET cancelled_at=?,cancellation_reason=? WHERE id=?',
                (datetime.now(timezone.utc).isoformat(),reason.strip(),payment_id))
            project(self.connection,sale['id'])
            if len(sale['payments'])==1:self.connection.execute('DELETE FROM sale_payment_terms WHERE sale_id=?',(sale['id'],))
            after=self._get(sale['id'])
            self.connection.execute('INSERT INTO sale_revisions(sale_id,created_at,before_json,after_json) VALUES(?,?,?,?)',
                (sale['id'],datetime.now(timezone.utc).isoformat(),json.dumps(sale,ensure_ascii=False),json.dumps(after,ensure_ascii=False)))
            return after

    def payment_quote(self,sale_id,amount_cents):
        from .sale_payments import quote
        with operation(self.connection):return quote(self.connection,self._editable(sale_id),amount_cents)

    def add_payment(self,sale_id,amount_cents,received_on,account_id,*,request_id,method_id=None,expected_sale=None,commission_total=None):
        from .sale_payments import add
        with operation(self.connection):
            return add(self,sale_id,amount_cents,received_on,account_id,request_id=request_id,method_id=method_id,expected_sale=expected_sale,commission=commission_total)

    def _receipt(self,key,receipt,*,creating=False,amount_cents=None):
        from .sale_payments import add
        sale=self._editable(key)
        if not sale['collection_pending_cents']:raise StorageError('Esta venta ya tiene un cobro registrado o quedó saldada por devolución.')
        return add(self,key,sale['collection_pending_cents'] if amount_cents is None else amount_cents,receipt.received_on,receipt.account_id,
            request_id=uuid4().hex,commission=receipt.commission_cents if not sale['receipt'] else None,require_permission=not creating)

    def _set_payment_method(self,sale,method):
        guard_returns(self.connection,sale['id'])
        if sale['receipt']:raise StorageError('La forma de pago de un cobro registrado se conserva en el historial.')
        self._require_permission('edit')
        from .settings_repository import SettingsRepository
        current=next((m for m in SettingsRepository(self.connection).list_methods() if m.id==method.id),None)
        if current!=method:raise StorageError('Cambió la forma de pago en Configuración. Cierra y vuelve a abrir para actualizarla.')
        rate,fixed=effective_fee(method,sale['total_cents']);validate_fee(rate,fixed)
        from .sales import SaleLineInput
        total=calculate_totals((SaleLineInput(0,1,sale['total_cents']),),0,0,rate,fixed)
        self.connection.execute('UPDATE sales SET method_id=?,method_name=?,provider=?,rate_percent=?,fixed_cents=?,commission_cents=? WHERE id=?',
            (method.id,method.name,method.provider,str(rate),fixed,total.commission_cents,sale['id']))

    def confirm_receipt(self,sale_id,receipt,*,payment_method=None,expected_sale=None):
        with operation(self.connection):
            self._require_permission('edit')
            before=self._editable(sale_id)
            if expected_sale is not None and before!=expected_sale:
                raise StorageError('La venta cambió desde que abriste el cobro. Cierra y vuelve a abrir para revisar los datos actuales.')
            if payment_method is not None:self._set_payment_method(before,payment_method)
            self._receipt(sale_id,receipt)
            after=self._get(sale_id)
            self.connection.execute('INSERT INTO sale_revisions(sale_id,created_at,before_json,after_json) VALUES(?,?,?,?)',
                (sale_id,datetime.now(timezone.utc).isoformat(),json.dumps(before,ensure_ascii=False),json.dumps(after,ensure_ascii=False)))
            return after

    def _shipping(self,key,payment):
        sale=self._editable(key)
        if sale['shipping_payment']: raise StorageError('El envío ya está pagado.')
        if not sale['shipping_enabled'] or sale['shipping_cost_cents']<=0: raise StorageError('Esta venta no tiene costo de envío pendiente.')
        if payment.paid_on>date.today(): raise StorageError('La fecha de pago no puede ser futura.')
        if payment.account_id is not None:self._account(payment.account_id,payment.payment_kind=='credit_card')
        if payment.payment_kind not in SHIPPING_PAYMENT_KINDS:
            raise StorageError('Selecciona una forma de pago del envío válida.')
        self.connection.execute('INSERT INTO shipping_payments(sale_id,paid_on,account_id,payment_kind) VALUES(?,?,?,?)',(key,payment.paid_on.isoformat(),payment.account_id,payment.payment_kind))

    def pay_shipping(self,sale_id,payment):
        with operation(self.connection):
            self._shipping(sale_id,payment)
            return self._get(sale_id)

    def update_shipping_payment_details(self, sale_id, account_id, payment_kind):
        with operation(self.connection):
            if not self._editable(sale_id)['shipping_payment']:
                raise StorageError('Primero registra el pago del envío.')
            if account_id is not None:self._account(account_id,payment_kind=='credit_card')
            if payment_kind not in SHIPPING_PAYMENT_KINDS:
                raise StorageError('Selecciona una forma de pago del envío válida.')
            self.connection.execute('UPDATE shipping_payments SET account_id=?,payment_kind=? WHERE sale_id=?',(account_id,payment_kind,sale_id))
            return self._get(sale_id)

    def save_detail(self, sale_id, *, invoice_ref, has_withholding, tracking_number,
                    receipt=None, shipping_payment=None, shipping_details=None, customer_email=None, customer_alias=None, customer_phone=None, lines=None, payment_method=None, expected_sale=None, discount=None):
        """Guarda el formulario completo en una sola transacción."""
        with operation(self.connection):
            self._require_permission('edit')
            sale = self._editable(sale_id)
            before=sale
            guard_returns(self.connection,sale_id)
            if expected_sale is not None and before!=expected_sale:raise StorageError('La venta cambió. Cierra y vuelve a abrir para actualizar los datos.')
            if lines is not None:
                self._require_product_edit(sale)
                self._replace_lines(sale,lines,discount)
                sale=self._get(sale_id)
            if payment_method is not None:
                self._set_payment_method(sale,payment_method);sale=self._get(sale_id)
            if sale['receipt'] and bool(has_withholding)!=bool(sale['has_withholding']):raise StorageError('La venta tiene cobros registrados; no se puede cambiar su retención.')
            self._validate_withholding(sale,has_withholding,receipt.commission_cents if receipt else None)
            # La instantánea del pago debe incluir la factura introducida al cobrar.
            self.connection.execute('UPDATE sales SET invoice_ref=?,has_withholding=?,tracking_number=? WHERE id=?',
                (invoice_ref.strip(),int(has_withholding),tracking_number.strip() if sale['shipping_enabled'] else '',sale_id))
            if receipt is not None:
                self._receipt(sale_id, receipt)
            if shipping_payment is not None:
                self._shipping(sale_id, shipping_payment)
            if shipping_details is not None:
                if not sale['shipping_payment']:
                    raise StorageError('El pago del envío todavía no está registrado.')
                account_id, payment_kind = shipping_details
                if account_id is not None:self._account(account_id,payment_kind=='credit_card')
                if payment_kind not in SHIPPING_PAYMENT_KINDS:
                    raise StorageError('Selecciona una forma de pago del envío válida.')
                self.connection.execute('UPDATE shipping_payments SET account_id=?,payment_kind=? WHERE sale_id=?',(account_id,payment_kind,sale_id))
            for field,value in (('customer_alias',customer_alias),('customer_phone',customer_phone)):
                if value is not None:self.connection.execute(f'UPDATE sales SET {field}=? WHERE id=?',(value.strip(),sale_id))
            if customer_email is not None:
                self.connection.execute('UPDATE sales SET customer_email=? WHERE id=?',(customer_email.strip(),sale_id))
            return self._record_change(before)

    def update_invoice(self,sale_id,reference,has_withholding=None):
        with operation(self.connection):
            self._require_permission('edit')
            self._editable(sale_id)
            guard_returns(self.connection,sale_id)
            if self.connection.execute('UPDATE sales SET invoice_ref=? WHERE id=?',(reference.strip(),sale_id)).rowcount!=1:
                raise StorageError('La venta no existe.')
            if has_withholding is not None:
                sale=self._get(sale_id)
                if sale['receipt'] and bool(has_withholding)!=bool(sale['has_withholding']):raise StorageError('La venta tiene cobros registrados; no se puede cambiar su retención.')
                self._validate_withholding(self._get(sale_id),has_withholding)
                self.connection.execute('UPDATE sales SET has_withholding=? WHERE id=?',(int(has_withholding),sale_id))

    def register_shipping(self,sale_id,*,charged_cents,cost_cents,carrier_id=None,destination_city='',tracking_number='',expected_sale=None):
        """Add an omitted shipment without rewriting collections or stock movements."""
        check_cents(charged_cents);check_cents(cost_cents)
        with operation(self.connection):
            self._require_permission('edit');sale=self._editable(sale_id)
            guard_returns(self.connection,sale_id)
            if expected_sale is not None and sale!=expected_sale:raise StorageError('La venta cambió. Vuelve a abrir para revisar los datos.')
            if sale['shipping_enabled']:raise StorageError('Esta venta ya tiene un envío registrado.')
            carrier_name=''
            if carrier_id is not None:
                carrier=self.connection.execute('SELECT name FROM carriers WHERE id=? AND enabled=1',(carrier_id,)).fetchone()
                if not carrier:raise StorageError('Selecciona una transportadora activa.')
                carrier_name=carrier['name']
            total=sale['total_cents']+charged_cents;check_cents(total)
            # Preserve the agreed commission; only the newly charged shipping adds debt.
            self.connection.execute('UPDATE sales SET shipping_enabled=1,shipping_charged_cents=?,shipping_cost_cents=?,carrier_id=?,carrier_name=?,destination_city=?,tracking_number=?,total_cents=? WHERE id=?',
                (charged_cents,cost_cents,carrier_id,carrier_name,destination_city.strip(),tracking_number.strip(),total,sale_id))
            # Existing deductions remain immutable. The additional retention, when applicable,
            # is collected from subsequent payments under the same sale retention policy.
            if charged_cents:
                self._extend_retention(sale, total)
            return self._record_change(sale)

    def update_tracking(self, sale_id, tracking_number):
        with operation(self.connection):
            self._require_permission('edit')
            sale = self._editable(sale_id)
            if not sale['shipping_enabled']:
                raise StorageError('Esta venta no tiene envío.')
            self.connection.execute('UPDATE sales SET tracking_number=? WHERE id=?',(tracking_number.strip(),sale_id))

    def list_sales(self,filters=SalesFilter()):
        clauses=[]; args=[]
        if filters.cancelled is not None:
            clauses.append('s.cancelled_at IS '+('NOT NULL' if filters.cancelled else 'NULL'))
        for column,operator,value in [('s.sold_on','>=',filters.start),('s.sold_on','<=',filters.end),('COALESCE(r.account_id,s.destination_account_id)','=',None)]:
            if value is not None:
                clauses.append(column+operator+'?');args.append(value.isoformat() if isinstance(value,date) else value)
        if filters.account_id is not None:
            clauses.append('(s.destination_account_id=? OR EXISTS(SELECT 1 FROM sale_payments sp WHERE sp.sale_id=s.id AND sp.account_id=? AND sp.cancelled_at IS NULL))');args.extend([filters.account_id,filters.account_id])
        if filters.vat_enabled is not None:
            clauses.append('s.vat_enabled=?');args.append(int(filters.vat_enabled))
        if filters.has_withholding is not None:
            clauses.append('s.has_withholding=?');args.append(int(filters.has_withholding))
        # Collection state is filtered after including recovery obligations.
        if filters.query or filters.custom_key:
            search = []
            if not filters.custom_key:
                search.append('(instr(casefold(s.invoice_ref),?)>0 OR instr(casefold(s.customer_name),?)>0 OR instr(casefold(s.customer_alias),?)>0 OR instr(casefold(s.customer_phone),?)>0 OR instr(casefold(s.internal_note),?)>0 OR EXISTS(SELECT 1 FROM sale_lines l WHERE l.sale_id=s.id AND (instr(casefold(l.code),?)>0 OR instr(casefold(l.name),?)>0)))')
                args.extend([filters.query.casefold()]*7)
            search.append("""EXISTS(SELECT 1 FROM sale_field_values v JOIN custom_fields f ON v.field_id=f.id
                WHERE v.owner_id=s.id AND f.active AND f.searchable AND (? IS NULL OR 'custom_'||f.id=?)
                AND instr(casefold(v.value),?)>0)""")
            args.extend([filters.custom_key, filters.custom_key, filters.query.casefold()])
            clauses.append('('+' OR '.join(search)+')')
        with operation(self.connection):
            rows=self.connection.execute('SELECT s.*, a.name AS account_name, r.sale_id IS NOT NULL AS received, COALESCE(r.commission_cents,s.commission_cents) AS actual_commission_cents FROM sales s LEFT JOIN receipts r ON r.sale_id=s.id JOIN accounts a ON a.id=COALESCE(r.account_id,s.destination_account_id)'+(' WHERE '+' AND '.join(clauses) if clauses else '')+' ORDER BY s.sold_on DESC,s.id DESC',args).fetchall()
            custom = self.fields.values([row['id'] for row in rows])
        result=[]
        today = date.today()
        for r in rows:
            item=dict(r,withholding_cents=informative_withholding(r['total_cents']) if r['has_withholding'] else 0)
            item['custom_values'] = custom.get(r['id'], {})
            from .sale_payments import financials
            item.update(financials(self.connection,item))
            terms=self.connection.execute('SELECT commission_cents FROM sale_payment_terms WHERE sale_id=?',(r['id'],)).fetchone()
            item['actual_commission_cents']=terms[0] if terms else r['commission_cents']
            item['original_total_cents']=r['total_cents']
            item['total_cents']=item['net_total_cents']
            if filters.aging and not matches_aging(item, filters.aging, today):
                continue
            if filters.partial is not None and bool(item['partial'])!=filters.partial:continue
            if filters.received is False and not item['pending_cents']:continue
            if filters.received is True and (not item['received'] or item['pending_cents']):continue
            item['withholding_cents']=item['paid_withholding_cents'] if item['payments'] and item['withholding_deducted'] else informative_withholding(item['total_cents']) if item['has_withholding'] else 0
            item['vat_cents']-=self.connection.execute('SELECT COALESCE(SUM(vat_cents),0) FROM customer_returns WHERE sale_id=? AND cancelled_at IS NULL',(r['id'],)).fetchone()[0]
            result.append(item)
        return result

    def list_lines(self, sale_ids):
        """Historical labels/prices and current catalog classification, in bounded batches."""
        ids=list(dict.fromkeys(sale_ids));result=[]
        if not ids:return result
        with operation(self.connection):
            for offset in range(0,len(ids),500):
                batch=ids[offset:offset+500]
                result.extend(dict(row) for row in self.connection.execute(
                    'SELECT l.*,p.kind FROM sale_lines l JOIN products p ON p.id=l.product_id WHERE l.sale_id IN ('+
                    ','.join('?' for _ in batch)+') ORDER BY l.id DESC',batch))
            for line in result:
                returned=self.connection.execute('SELECT COALESCE(SUM(l.quantity),0),COALESCE(SUM(l.credit_cents),0) FROM customer_return_lines l JOIN customer_returns r ON r.id=l.return_id WHERE l.sale_line_id=? AND r.cancelled_at IS NULL',(line['id'],)).fetchone()
                line['original_quantity']=line['quantity'];line['returned_quantity']=returned[0]
                line['quantity']-=returned[0];line['line_total_cents']-=returned[1]
        return result

    def shipping_cities(self):
        with operation(self.connection):
            rows=self.connection.execute("SELECT MIN(TRIM(destination_city)) AS city FROM sales WHERE TRIM(destination_city)<>'' GROUP BY casefold(TRIM(destination_city)) ORDER BY casefold(TRIM(destination_city))").fetchall()
            return [row['city'] for row in rows]

    def home_summary(self,today):
        sales=self.list_sales()
        monthly=[s for s in sales if today.replace(day=1).isoformat()<=s['sold_on']<=today.isoformat()]
        pending=[s for s in sales if s['pending_cents']>0]
        return dict(month_subtotal_cents=sum(s['subtotal_cents'] for s in monthly),month_shipping_cents=sum(s['shipping_charged_cents'] for s in monthly),pending_total_cents=sum(s['pending_cents'] for s in pending),pending_count=len(pending),recent_sales=sales[:3])
