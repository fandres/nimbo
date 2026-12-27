# Devoluciones de clientes

Diseño aprobado en conversación: plazo desde la venta configurable (inicial 7 días), reembolso porcentual configurable (inicial 80 %), parcial o total por líneas, conservar venta e historial. Fuera de plazo se informa revisión de garantía, sin implementar garantías.

Se elige un registro independiente de devolución, frente a editar o anular la venta: conserva cantidades/precios originales, evita duplicar inventario y permite conciliar el reembolso. Configuración en Ventas, copiada en ventas nuevas. Ventas anteriores sin política requieren adopción explícita de la política actual. Nunca se modifica su política por cambiar ajustes generales.

Decisiones de implementación: devolución de productos, no servicios; fecha dentro de venta/plazo/hoy. Cantidades acumuladas limitadas a lo vendido; estado por línea disponible o dañado. Solo restituir stock que salió mediante esa venta; ventas no controladas requieren resolver inventario por ajuste explícito. Movimiento FIFO por tramos originales. No se devuelve envío, comisión ni retención automáticamente. Se muestra el porcentaje no reembolsado. IVA del ajuste se discrimina proporcionalmente como información de gestión, no emisión de nota crédito fiscal.

Venta cobrada: importe a reembolsar, con fecha y cuenta al confirmar pago (puede quedar pendiente). Venta no cobrada: reducción del cobro en el porcentaje acordado; la diferencia sigue por cobrar. Cobros guardan importe bruto para que devoluciones posteriores no reescriban movimientos anteriores. Reembolso pendiente visible en listado. Idempotencia y validación dentro de transacción. Registro inmutable en esta etapa; ventas con devoluciones bloquean cambios financieros, anulación y borrado para impedir restituciones dobles.

Informes: listado de ventas muestra neto y ajuste conservando original; rentabilidad registra ajuste en fecha de devolución, recupera costo solo de unidades disponibles. Daño mantiene costo original, sin gasto duplicado. Dinero descuenta solo reembolsos confirmados. Respaldos incluyen nuevas tablas. Se conservan cambios locales y datos reales intactos.
