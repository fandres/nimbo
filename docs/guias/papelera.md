# Cómo recuperar una venta, una compra o un gasto

Si acabas de eliminar el registro, pulsa **Deshacer** o **Ctrl+Z** en los siguientes **30 segundos**. El aviso corresponde a la eliminación más reciente, incluso si cambias de módulo.

Si cerraste el aviso, eliminaste otro registro o reiniciaste Nimbo, abre **Papelera** en el módulo de origen. Selecciona el registro y pulsa **Restaurar** antes de la fecha y hora que aparecen en **Vence**.

## Activar la opción

Abre **Papelera → Configurar permisos** en Ventas, Compras o Gastos. Cada módulo tiene su propio permiso, desactivado inicialmente. El plazo de conservación empieza en **30 días** y se puede ajustar entre 1 y 365 días. Los cambios de plazo se aplican a las próximas eliminaciones. Puedes restaurar lo que ya esté en la papelera aunque desactives el permiso.

Para eliminar un registro, haz clic derecho sobre la fila y selecciona **Eliminar**. También puedes hacerlo desde el detalle. Antes de confirmar, revisa el número y el importe. Si la opción está en gris, deja el cursor encima para consultar el motivo.

Usa **Anular** cuando necesites conservar el registro de la operación en el historial. **Eliminar** lo retira del listado y de los totales hasta que lo restaures. Si recuperas un registro que ya estaba anulado, seguirá anulado.

## Qué ocurre con los registros relacionados

- **Compras**. Al eliminar el pedido se retiran sus pagos y, si corresponde, las unidades recibidas. Restaurarlo recupera el pedido, los costos, los pagos y el estado original de la recepción. Nimbo protege las recepciones del inventario inicial y las que respaldan ventas, salidas o ajustes. Si ya hiciste un conteo físico mientras la compra estaba en la papelera, se respeta el conteo.
- **Gastos**. Se recuperan el gasto, su pago y su vínculo con Gastos del mes. Si ya hay otro registro para ese concepto y mes, revisa la tabla mensual antes de reintentar. Los gastos automáticos se corrigen en la venta, el préstamo o la tarjeta que los generó.
- **Ventas**. Se recuperan los cobros, el envío y los datos guardados. Debe haber existencias suficientes para volver a descontar las unidades. Consulta la [guía de ventas](hoja-de-ventas.md).

### Cómo se recupera el costo de una venta

Al usar **Deshacer** o **Restaurar**, Nimbo comprueba cada producto y vuelve a calcular los costos por orden de registro (FIFO). Si había unidades suficientes en cada momento, la venta recuperada conserva su posición original. Las ventas posteriores pueden cambiar de margen al volver a asignarse los lotes.

Por ejemplo, si recibiste una unidad de $10.000 y otra de $30.000, la primera venta recupera el costo de $10.000 y la segunda queda con $30.000. El costo conjunto sigue siendo $40.000.

Si el producto se agotó y lo repusiste después, puede ser necesario usar otro lote. Cuando cambia el costo, revisa los importes del aviso antes de aceptar. Si eliges **No**, la venta sigue en la papelera y sus cobros permanecen fuera del saldo. Si faltan existencias, Nimbo impide la restauración.

Al restaurar se recuperan los vínculos a los documentos adjuntos. Cuando vence el plazo, Nimbo deja de ofrecer la recuperación y conserva los archivos físicos. Para proteger tus datos a largo plazo, mantén [copias de seguridad](copias-de-seguridad.md).
