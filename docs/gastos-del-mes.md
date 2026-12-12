# Gastos del mes

Activa **Configuración → Dinero y gastos → Gastos del mes**. Está desactivado inicialmente. Al activarlo por primera vez se ofrecen Electricidad, Internet, Arriendo, Marketing e Intereses. Marca los que uses o agrega conceptos vinculados a una categoría o a un préstamo existente. Desmarcarlos no borra registros anteriores.

En **Gastos → Gastos del mes**, selecciona el mes (inicialmente el anterior), la fecha de pago y la cuenta comunes. Pulsa **Aplicar a filas por registrar** y completa los importes. Cada fila comienza como **Pagado**, permite cambiar a **Pendiente** y admite su propia cuenta y fecha. Los importes vacíos o en cero no generan gastos.

El gasto pertenece al mes seleccionado: se registra en la fecha de pago si esta cae en el mes, o al cierre del mes si se pagó después o está pendiente. Para el mes en curso se usa hoy como límite. No se aceptan pagos futuros ni anteriores al mes seleccionado.

Cada concepto se registra una sola vez por mes. Puedes completar otras filas después. Los gastos registrados quedan de solo lectura en esta tabla; sus correcciones y anulaciones se hacen en **Movimientos**. Los cambios allí se reflejan al reabrir el mes.

## Si el gasto ya figura en Movimientos

El aviso **Revisar** indica que hay gastos vigentes con el mismo concepto en ese mes o pagos del mismo préstamo. Pasa el cursor sobre el aviso para ver el detalle. Al guardar, Nimbo también compara la categoría y el importe de los gastos, y comprueba el día del pago de las cuotas. Un aviso puede corresponder a dos gastos legítimos.

- **Usar el seleccionado** vincula un registro existente y conserva el importe, la fecha, el estado y la cuenta originales. Solo puedes vincularlo una vez.
- **Es otro movimiento** registra el gasto adicional.
- **Volver a la tabla** permite corregir las filas antes de guardar el lote.

La comprobación se hace al registrar desde **Gastos del mes**. Si cambian tanto el concepto como la categoría o el importe, conviene revisar los movimientos manualmente.

Las cuotas de préstamos separan capital e intereses y utilizan el préstamo seleccionado en Configuración. El capital reduce la deuda y solamente los intereses aparecen como gasto. Una cuota pendiente queda guardada en esta tabla, sin mover dinero ni contabilizar un pago; puedes completarla después. Los pagos registrados se corrigen desde **Préstamos**.

Si una fila tiene un error, no se guarda ninguna fila del lote y se señala la que debes corregir. Las copias de seguridad incluyen la configuración, los meses registrados y sus vínculos. La actualización de la base crea una copia previa mediante el mecanismo existente de migraciones.
