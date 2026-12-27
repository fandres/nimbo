# Corrección de devoluciones de clientes

Autorizado por usuario: anular con motivo, conservar historial, revertir inventario y saldo, registrar recuperación real de dinero sin asumir ingreso automático y bloquear si las unidades restituidas ya se consumieron.

Enfoque: evento compensatorio, no borrar ni editar la devolución original. Alternativas descartadas: borrar pierde trazabilidad; editar modifica pagos y tramos históricos. Anulación completa de una devolución, no parcial; para corregir cantidad se anula y se registra de nuevo. No incluye devoluciones a proveedores.

Anulación con fecha y motivo, transaccional e idempotente. Si el destino era disponible, retirar exactamente los tramos originales devueltos: si no están libres, bloquear incluso si hay otras unidades del modelo. Si eran dañados, no cambia disponible. Conservar valoración original para informes de ambos eventos.

Dinero: reembolso sin pagar se cancela como obligación; reembolso ya pagado se mantiene y genera recuperación pendiente por el mismo importe. Si la devolución descontó una venta pendiente que después se cobró, genera recuperación pendiente por el descuento ya aplicado. Si aún no se cobró, aumenta el saldo normal de la venta. Confirmar recuperación completa con fecha/cuenta en un paso separado; no crear ingreso al anular. No incluye abonos parciales de recuperación.

Historial/listado/PDF: vigente/anulada, motivo/fecha, reembolso original, pendiente de recuperar/recuperado y fecha/cuenta. Acciones grises sin selección o cuando no aplican. Venta original permanece protegida por cualquier historial de devolución. Sales/get/list/home muestran deuda de recuperación y encaminan al formulario correcto; no crean segundo recibo de venta. Rentabilidad incluye ajuste compensatorio en fecha de anulación sin reescribir el período de devolución. Respaldo/migración33 compatibles con versión32.

Pruebas: anulación sin pago, pago/reembolso previo, cobro reducido previo, recuperación real, lote revendido aunque exista otro stock, repetición/concurrencia, retorno dañado, centavos tras anular devolución intermedia, fechas/motivos inválidos, informes por período y UI.
