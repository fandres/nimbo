# Abonos y acciones de ventas

Estado: aprobado por el usuario; implementado, con revisión independiente y pruebas.

## Objetivo y decisiones confirmadas
Cada venta acepta varios abonos, conserva cuánto se ha cobrado y cuánto falta. La comisión se define una sola vez para la venta y, cuando existe, se distribuye proporcionalmente entre las cuotas. Clic derecho sobre una venta ofrece las acciones disponibles según su estado y los permisos de Configuración.

## Enfoque
Se usará un historial de cobros individuales por venta. Un importe acumulado único perdería fechas, cuentas y trazabilidad; mantener el modelo de un cobro completo con un campo visual de abono produciría saldos e informes incorrectos. Se conserva SQLite/PySide6 y se migran los cobros existentes sin alterar importes, fechas ni cuentas.

## Cobros
- Registrar abono: importe bruto aplicado a la deuda, fecha, cuenta y forma de pago. Mostrar antes de guardar comisión asignada, retención si corresponde, ingreso neto y saldo restante.
- Cobrar saldo: el mismo formulario con el importe pendiente prellenado.
- Cada cobro conserva su desglose histórico y una identidad propia para evitar duplicaciones al guardar.
- No admitir cero, importes negativos ni superiores al saldo. Volver a validar saldo y estado dentro de la transacción.
- Estados: Pendiente, Recibido parcialmente (naranja), Recibido; mantener naranja mientras exista saldo. Mostrar total, abonado y pendiente; las ventas anuladas conservan su historial separado de los totales vigentes.
- No mover inventario al registrar abonos: el descuento ya pertenece a la venta.

## Comisiones y retenciones
La comisión total acordada no se recalcula por cada cuota ni al cambiar su forma de pago. Se asigna por proporción acumulada, en centavos, y el último cobro absorbe el redondeo. Sin comisión, todas las cuotas tienen comisión cero.

Propuesta técnica: aplicar también la retención de la venta proporcionalmente a cada cobro y registrarla en su cuenta separada. El importe introducido representa deuda cancelada, antes de descontar comisión y retención; el formulario lo explicita. Nunca modificar retroactivamente movimientos confirmados al editar la venta o su comisión. Si una edición requiere corregir cobros existentes, ofrecer una explicación y bloquearla hasta corregir esos registros.

## Menú contextual
Clic derecho selecciona la fila bajo el cursor; el espacio vacío no actúa sobre otra venta. Acciones: ver venta, registrar abono, cobrar saldo, ver historial de cobros, editar productos/datos, modificar envío, modificar comisión, devoluciones, documentos, historial de cambios y anular. Eliminar solo si está permitido en Configuración. Acciones incompatibles quedan desactivadas; mantener botones accesibles sin ratón y soporte de tecla de menú contextual.

Los accesos de edición abren el apartado correspondiente, conservando las validaciones existentes. Una venta cobrada no ofrece nuevos abonos; una anulada no permite cobros ni edición comercial.

## Integración
Inicio, Ventas, Contactos, Dinero, informes y exportaciones usarán importes parciales reales y fechas de cada cobro. La comparación por períodos no debe asignar todo el ingreso a la fecha del último abono.

Las devoluciones reducen primero la deuda pendiente y generan reembolso solo por el exceso ya cobrado. Su anulación conserva las obligaciones de recuperación existentes y no inventa ingresos. Esta integración debe quedar cubierta antes de habilitar abonos en producción.

## Verificación y límites
Pruebas de migración de cobros completos, cuotas en cuentas/fechas diferentes, comisión fija y porcentual, redondeo, retención, saldo exacto, sobrepago, guardado repetido, edición, anulación, devolución antes/después de abonos e informes por período. Pruebas de menú en filas vigentes/anuladas y con permisos desactivados.

Fuera de alcance: calendarios de cuotas futuras, intereses, recordatorios automáticos, crédito de proveedores y publicación de otra versión sin indicación del usuario.

## Precisiones durante implementación
- El usuario pidió explícitamente «Recibido parcialmente» en naranja y filtros para clientes con pagos incompletos. Se añadieron «Sin pagar completamente» y «Recibido parcialmente» en Ventas e Informes.
- Ventas conserva la consulta por fecha de venta y cobros acumulados de ese conjunto, con explicación visible. Dinero consulta flujos por fecha de cada abono. Retenciones efectivamente registradas se agrupan por año del pago.
- Una devolución puede impedir deducir toda la comisión fija: se limita la deducción al abono y se conserva el remanente como comisión pendiente en Gastos, avisándolo en el formulario.
