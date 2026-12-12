# Cobros completos y abonos desde Ventas

En **Ventas → Movimientos**, haz clic derecho sobre una venta y selecciona **Registrar abono** o **Cobrar saldo restante**. El botón **Confirmar cobro** también abre el formulario con el saldo prellenado. Introduce el importe bruto que paga el cliente, la fecha, la cuenta y la forma de pago. Antes de guardar se muestran comisión, retención, ingreso neto y saldo restante.

## Estados y filtros

- **Pendiente**: todavía no tiene cobros.
- **Recibido parcialmente**, en naranja: tiene abonos y aún queda saldo por cobrar. La fila muestra el total, lo abonado y lo pendiente.
- **Recibido**: se completó el cobro.
- **Sin pagar completamente** filtra ventas con saldo pendiente, incluidas las que tienen abonos. **Recibido parcialmente** muestra solo las ventas abonadas. Ambos filtros están en Ventas e Informes, combinados con fecha, cliente y cuenta.

El filtro de fecha de Ventas selecciona la fecha de la venta: el saldo y el cobro acumulado corresponden a esas ventas. Para consultar entradas efectivas de enero o febrero, usa **Dinero**, que asigna cada abono a su fecha y cuenta reales.

## Comisión única y retención

La comisión se acuerda una vez para la venta y se distribuye proporcionalmente entre los abonos. El cálculo acumulado conserva los centavos y evita que una cuota pequeña tenga un ingreso negativo. La retención se reparte también por cobro y va a la cuenta **Retenciones de renta**. El informe de retenciones agrupa los importes efectivamente retenidos por fecha y año de cada pago; las ventas sin cobros y las históricas informativas siguen mostrándose por fecha de venta.

Cambiar la forma de pago de una cuota no recalcula la comisión acordada. Antes del primer cobro, **Modificar comisiones** o **Ajustar comisión total de la venta** permite corregir su importe. En Gastos, la comisión permanece asociada a la plataforma de la venta; el detalle indica también el medio utilizado para cobrar cada abono.

## Historial y correcciones

**Historial de cobros** muestra importe bruto, comisión, retención, neto, fecha, cuenta y forma de pago de cada registro. Para corregir un error de captura se puede anular el último abono activo, indicando el motivo. Se conserva el registro anulado. Para corregir uno anterior, primero deben corregirse los posteriores. Esto no registra un reembolso al cliente.

No se modifican retroactivamente productos, precios, comisión ni retención de una venta con cobros activos. Primero hay que corregir esos cobros desde su historial. Con devoluciones vinculadas se conserva la protección de los registros financieros: no se permite anular abonos por esta vía.

Las fechas deben estar entre la venta y hoy y no ser anteriores a los cobros o devoluciones ya registrados. Se validan cuenta, saldo, permisos y cambios hechos desde otra ventana al guardar. Los abonos no descuentan inventario otra vez.

## Devoluciones

Una devolución reduce primero el saldo pendiente; solo el exceso ya cobrado genera un reembolso. Si reduce tanto el saldo que no se puede descontar toda la comisión acordada, se permite cobrar el saldo sin ingreso negativo y se informa del remanente de comisión que permanece pendiente en Gastos. Las comisiones ya descontadas no se devuelven automáticamente.

## Menú de la venta

Incluye ver venta, registrar abono, cobrar saldo, historial de cobros, editar productos, modificar envío o comisión, devoluciones, adjuntos, historial de cambios y anular. Eliminar aparece únicamente cuando está habilitado en Configuración. Las acciones incompatibles están desactivadas. **Mayús+F10** abre el menú de la fila seleccionada; el clic derecho sobre espacio vacío no actúa sobre otra venta.

## Compatibilidad

La migración 35 transforma cada cobro antiguo en un registro individual, conservando importes, fecha y cuenta, incluidos comprobantes históricos de ventas gratuitas. Los nuevos abonos deben ser mayores que cero. Las copias de seguridad incluyen pagos, condiciones de comisión e historial. Este cambio no genera ni publica un instalador nuevo.

## Datos registrados y campos editables

El detalle de una venta con cobros muestra un resumen **Solo lectura · Cobros registrados**, en lugar de controles deshabilitados que parezcan editables. El acceso a **Historial de cobros** permite revisar y corregir errores según las reglas anteriores. Factura y datos de contacto mantienen sus campos cuando se permite editarlos.

Si no hay envío, se indica **Sin envío registrado** y se ocultan sus controles. Un pago de envío ya registrado muestra fecha e importe como resumen; únicamente permanecen visibles las correcciones de cuenta o forma de pago que admite el programa. En el menú contextual, las acciones no disponibles aparecen en gris y no pueden seleccionarse.

## Abono al crear una venta

En **Nueva venta → Cobro recibido**, elige **Pago completo** o **Abono**. En Abono, introduce el importe bruto recibido: el resumen discrimina la comisión y retención de ese pago, el ingreso neto a la cuenta y el saldo pendiente. La venta y su primer cobro se guardan juntos; un dato inválido no deja una venta ni una salida de inventario a medias.

La ventana **Registrar abono** incluye atajos **Todo el saldo** y **Mitad**, selección del medio de pago y una barra que distingue lo cobrado, el pago actual y lo que faltará por cobrar. En la tabla, el total aparece en azul oscuro, lo abonado en verde y lo pendiente en naranja. Las etiquetas conservan su significado sin depender únicamente del color.

## Registrar un envío después de la venta

Si se omitió el envío, el menú contextual ofrece **Registrar envío**. También está disponible en la sección **Envío** del detalle. Permite indicar transportadora, destino, guía, cobro adicional al cliente y costo del envío.

Se puede registrar con la venta pendiente, abonada o totalmente cobrada. Un cobro adicional aumenta el saldo pendiente; si el cliente no debe pagar más, se deja en cero. La comisión acordada y los cobros anteriores se conservan. Si aplica retención, la diferencia correspondiente al cobro adicional se distribuye en los siguientes pagos. El costo queda pendiente de pago hasta confirmarlo desde el detalle; registrar el envío no mueve dinero ni existencias por sí solo.

El registro queda en el historial y no se permite repetirlo ni agregarlo a ventas anuladas, con devoluciones vinculadas o con la edición deshabilitada en Configuración.
