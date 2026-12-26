"""Inventario por modelo: apertura explícita y movimientos dentro de la transacción."""
from collections import defaultdict
from uuid import uuid4
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from .storage import StorageError, operation


def inventory_state(connection):
    return dict(connection.execute('SELECT * FROM inventory_state WHERE id=1').fetchone())


def available(connection, product_id):
    return connection.execute('SELECT COALESCE(SUM(delta),0) FROM inventory_movements WHERE product_id=?',(product_id,)).fetchone()[0]


def move(connection, product_id, delta, key, kind, reason):
    product=connection.execute('SELECT code,name,kind FROM products WHERE id=?',(product_id,)).fetchone()
    if not product or product['kind']!='product':raise StorageError('Selecciona un producto del catálogo, no un servicio.')
    if available(connection,product_id)+delta<0:
        raise StorageError(f"Stock insuficiente para {product['code']} · {product['name']}. Disponibles: {available(connection,product_id)}.")
    connection.execute('INSERT INTO inventory_movements(product_id,delta,operation_key,kind,reason,code,name,created_at) VALUES(?,?,?,?,?,?,?,?)',
        (product_id,delta,key,kind,reason,product['code'],product['name'],datetime.now(timezone.utc).isoformat()))
    connection.execute('UPDATE inventory_state SET revision=revision+1 WHERE id=1')


def sale_out(connection, sale_id, lines):
    if not inventory_state(connection)['initialized']:return
    quantities=defaultdict(int)
    for line in lines:
        product=connection.execute('SELECT kind FROM products WHERE id=?',(line.product_id,)).fetchone()
        if product and product['kind']=='product':quantities[line.product_id]+=line.quantity
    for key,quantity in quantities.items():move(connection,key,-quantity,f'sale:{sale_id}','sale',f'Venta #{sale_id}')


def cancel_sale(connection, sale_id):
    rows=connection.execute('SELECT product_id,SUM(delta) AS delta FROM inventory_movements WHERE operation_key=? OR operation_key LIKE ? GROUP BY product_id',(f'sale:{sale_id}',f'sale-edit:{sale_id}:%')).fetchall()
    for row in rows:move(connection,row['product_id'],-row['delta'],f'cancel:{sale_id}','cancellation',f'Anulación de venta #{sale_id}')


def receipt_in(connection, receipt_id, *, restoring=False):
    if not inventory_state(connection)['initialized']:return
    key = f'receipt:{receipt_id}'
    if restoring and connection.execute('SELECT 1 FROM inventory_movements WHERE operation_key=?', (key,)).fetchone():
        key += ':' + uuid4().hex
    reason = 'Restauración de recepción' if restoring else 'Recepción'
    for row in connection.execute('SELECT product_id,SUM(quantity) AS qty FROM receipt_lines WHERE receipt_id=? GROUP BY product_id',(receipt_id,)).fetchall():
        move(connection,row['product_id'],row['qty'],key,'receipt',f'{reason} #{receipt_id}')


def receipt_reversal_block(connection, receipt_id):
    if not inventory_state(connection)['initialized']:return
    if connection.execute('SELECT 1 FROM inventory_baseline_receipts WHERE receipt_id=?',(receipt_id,)).fetchone():
        return 'Esta recepción forma parte del inventario inicial confirmado. Corrige las existencias mediante un ajuste con motivo desde Inventario.'
    from .fifo_repository import receipt_has_sales
    if receipt_has_sales(connection, receipt_id, require_full_lot=True):
        return (f'La recepción #{receipt_id} respalda ventas, salidas o ajustes de inventario. '
                'Revisa el historial en Inventario. Las unidades de otra compra no pueden sustituir las de esta recepción.')


def reverse_receipt(connection, receipt_id, *, trash=False):
    if not inventory_state(connection)['initialized']:return
    reason = receipt_reversal_block(connection, receipt_id)
    if reason:
        raise StorageError(reason)
    rows=connection.execute('SELECT product_id,delta FROM inventory_movements WHERE operation_key=?',(f'receipt:{receipt_id}',)).fetchall()
    key = f'reverse:{receipt_id}'
    if trash:
        key += ':' + uuid4().hex
    reason = 'Compra en papelera · recepción' if trash else 'Reversión de recepción'
    for row in rows:
        move(connection,row['product_id'],-row['delta'],key,'reversal',f'{reason} #{receipt_id}')


class InventoryRepository:
    def __init__(self, connection):self.connection=connection

    def set_minimum(self, product_id, quantity):
        if quantity is not None and (type(quantity) is not int or not 0<=quantity<=999999999):
            raise StorageError('Indica un mínimo entero entre 0 y 999999999.')
        with operation(self.connection):
            if not self.connection.execute("SELECT 1 FROM products WHERE id=? AND kind='product'",(product_id,)).fetchone():
                raise StorageError('Selecciona un producto, no un servicio.')
            if quantity is None:
                self.connection.execute('DELETE FROM inventory_minimums WHERE product_id=?',(product_id,))
            else:
                self.connection.execute('INSERT INTO inventory_minimums VALUES(?,?) ON CONFLICT(product_id) DO UPDATE SET minimum_quantity=excluded.minimum_quantity',(product_id,quantity))

    def low_stock(self):
        with operation(self.connection):
            if not inventory_state(self.connection)['initialized']:return []
            rows=[dict(r) for r in self.connection.execute("""
                SELECT p.id,p.code,p.name,p.active,m.minimum_quantity,COALESCE(SUM(v.delta),0) AS available
                FROM inventory_minimums m JOIN products p ON p.id=m.product_id
                LEFT JOIN inventory_movements v ON v.product_id=p.id
                WHERE p.active=1 AND p.kind='product'
                GROUP BY p.id HAVING COALESCE(SUM(v.delta),0)<=m.minimum_quantity
                ORDER BY available,p.name,p.code""")]
            for row in rows:
                row['needs_restock']=True
                row['in_transit']=self.connection.execute('SELECT COALESCE(SUM(l.quantity),0) FROM purchase_lines l JOIN purchases p ON p.id=l.purchase_id WHERE l.product_id=? AND p.cancelled_at IS NULL AND NOT EXISTS(SELECT 1 FROM purchase_receipts r WHERE r.purchase_id=p.id AND r.reversed_at IS NULL)',(row['id'],)).fetchone()[0]
            return rows

    def state(self):
        with operation(self.connection):return inventory_state(self.connection)

    def _preview(self):
        products=[dict(r) for r in self.connection.execute("SELECT id,code,name,kind,active FROM products ORDER BY id")]
        receipts=[dict(r) for r in self.connection.execute('SELECT r.id,l.product_id,l.quantity FROM purchase_receipts r JOIN receipt_lines l ON l.receipt_id=r.id WHERE r.reversed_at IS NULL ORDER BY r.id,l.id')]
        counts=defaultdict(int)
        for r in receipts:counts[r['product_id']]+=r['quantity']
        token=hashlib.sha256(json.dumps([products,receipts],sort_keys=True).encode()).hexdigest()
        return {'token':token,'rows':[dict(p,received=counts[p['id']]) for p in products if p['kind']=='product']}

    def preview(self):
        with operation(self.connection):return self._preview()

    def initialize(self, mode, counts, *, expected_token):
        with operation(self.connection):
            if inventory_state(self.connection)['initialized']:raise StorageError('El inventario ya está configurado.')
            preview=self._preview()
            if preview['token']!=expected_token:raise StorageError('Cambió el catálogo o las recepciones. Cierra y vuelve a abrir el asistente para revisar las cantidades.')
            if mode not in ('physical','receipts'):raise StorageError('Selecciona cómo iniciar el inventario.')
            if mode=='receipts':counts={r['id']:r['received'] for r in preview['rows']}
            if set(counts)!={r['id'] for r in preview['rows']} or any(type(q) is not int or not 0<=q<=999999999 for q in counts.values()):
                raise StorageError('Confirma una cantidad entera válida para cada modelo, incluidos los ceros.')
            for product_id,qty in counts.items():move(self.connection,product_id,qty,'opening','opening','Existencias físicas confirmadas' if mode=='physical' else 'Inicio desde compras recibidas')
            self.connection.execute('INSERT INTO inventory_baseline_receipts SELECT id FROM purchase_receipts WHERE reversed_at IS NULL')
            self.connection.execute('UPDATE inventory_state SET initialized=1,mode=?,initialized_at=?,revision=revision+1 WHERE id=1',(mode,datetime.now(timezone.utc).isoformat()))

    def rows(self):
        with operation(self.connection):
            state=inventory_state(self.connection)
            rows=[dict(r) for r in self.connection.execute("SELECT id,code,name,active FROM products WHERE kind='product' ORDER BY name,code")]
            minimums=dict(self.connection.execute('SELECT product_id,minimum_quantity FROM inventory_minimums'))
            for row in rows:
                row['minimum_quantity']=minimums.get(row['id'])
                row['available']=available(self.connection,row['id']) if state['initialized'] else None
                row['needs_restock']=bool(row['active'] and row['available'] is not None and row['minimum_quantity'] is not None and row['available']<=row['minimum_quantity'])
                row['received']=self.connection.execute('SELECT COALESCE(SUM(l.quantity),0) FROM receipt_lines l JOIN purchase_receipts r ON r.id=l.receipt_id WHERE r.reversed_at IS NULL AND l.product_id=?',(row['id'],)).fetchone()[0]
                row['sold']=self.connection.execute("SELECT -COALESCE(SUM(delta),0) FROM inventory_movements WHERE product_id=? AND kind IN ('sale','cancellation')",(row['id'],)).fetchone()[0]
                row['sold']-=self.connection.execute('SELECT COALESCE(SUM(l.quantity),0) FROM customer_return_lines l JOIN customer_returns r ON r.id=l.return_id WHERE l.product_id=? AND l.tracked=1 AND r.cancelled_at IS NULL',(row['id'],)).fetchone()[0]
                row['in_transit']=self.connection.execute('SELECT COALESCE(SUM(l.quantity),0) FROM purchase_lines l JOIN purchases p ON p.id=l.purchase_id WHERE l.product_id=? AND p.cancelled_at IS NULL AND NOT EXISTS(SELECT 1 FROM purchase_receipts r WHERE r.purchase_id=p.id AND r.reversed_at IS NULL)',(row['id'],)).fetchone()[0]
            return rows

    def replenishment(self, days, *, today=None):
        """Demanda neta por fecha de venta y última modificación física del stock."""
        if days not in (30, 60, 90):
            raise StorageError('Selecciona un período de 30, 60 o 90 días.')
        today = today or date.today()
        start = today - timedelta(days=days - 1)
        with operation(self.connection):
            if not inventory_state(self.connection)['initialized']:
                raise StorageError('Configura las existencias iniciales para estimar la reposición.')
            units = dict(self.connection.execute("""
                WITH returned AS (
                    SELECT l.sale_line_id, SUM(l.quantity) AS qty
                    FROM customer_return_lines l JOIN customer_returns r ON r.id=l.return_id
                    WHERE r.cancelled_at IS NULL GROUP BY l.sale_line_id
                )
                SELECT l.product_id, SUM(l.quantity - COALESCE(r.qty, 0))
                FROM sale_lines l JOIN sales s ON s.id=l.sale_id
                LEFT JOIN returned r ON r.sale_line_id=l.id
                WHERE s.cancelled_at IS NULL AND s.sold_on BETWEEN ? AND ?
                GROUP BY l.product_id
            """, (start.isoformat(), today.isoformat())))
            last = dict(self.connection.execute("""
                SELECT product_id, MAX(date(created_at, 'localtime'))
                FROM inventory_movements WHERE delta != 0 GROUP BY product_id
            """))
            result = []
            for row in self.rows():
                if not row['active']:
                    continue
                key = row['id']
                net = units.get(key, 0)
                demand = (net * 30 + days - 1) // days
                target = demand + (row['minimum_quantity'] or 0)
                suggested = max(0, target - row['available'] - row['in_transit'])
                idle = row['available'] > 0 and bool(last.get(key)) and last[key] < start.isoformat()
                result.append(dict(row, net_units=net, suggested=suggested,
                                   last_movement=last.get(key), idle=idle))
            return sorted(result, key=lambda r: (-r['suggested'], r['name'], r['code']))

    def history(self, product_id):
        with operation(self.connection):return [dict(r) for r in self.connection.execute('SELECT * FROM inventory_movements WHERE product_id=? ORDER BY id',(product_id,))]

    def set_adjustments_enabled(self, enabled):
        with operation(self.connection):self.connection.execute('UPDATE inventory_state SET adjustments_enabled=?,revision=revision+1 WHERE id=1',(int(bool(enabled)),))

    def adjustment_preview(self, product_id):
        with operation(self.connection):
            state=inventory_state(self.connection)
            if not state['initialized'] or not state['adjustments_enabled']:raise StorageError('Habilita los ajustes en Configuración → Inventario.')
            product=self.connection.execute("SELECT id,code,name FROM products WHERE id=? AND kind='product'",(product_id,)).fetchone()
            if not product:raise StorageError('El producto ya no está disponible para ajustar.')
            return dict(product,available=available(self.connection,product_id),revision=state['revision'])

    def adjust(self, product_id, quantity, reason, *, expected_revision):
        with operation(self.connection):
            state=inventory_state(self.connection)
            if not state['initialized'] or not state['adjustments_enabled']:raise StorageError('Los ajustes de inventario no están habilitados en Configuración.')
            if state['revision']!=expected_revision:raise StorageError('El inventario cambió. Actualiza y revisa de nuevo el ajuste.')
            if type(quantity) is not int or not 0<=quantity<=999999999 or not reason.strip():raise StorageError('Escribe una cantidad válida y el motivo del ajuste.')
            move(self.connection,product_id,quantity-available(self.connection,product_id),f"adjust:{state['revision']}",'adjustment',reason.strip())
