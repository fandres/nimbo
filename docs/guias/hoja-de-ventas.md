# Ventas registradas

En **Ventas → Ventas registradas** puedes ingresar y consultar ventas en la misma pestaña. La ventana conserva el tamaño y la posición que elegiste. También puedes hacer doble clic sobre una venta en **Movimientos** para ir a su fila. La pestaña muestra todos los períodos y tiene filtros propios.

## Registrar una o varias ventas

1. Escribe en la primera fila. El cursor empieza en **Cliente**. Usa Tab para avanzar. Cada fila registra una venta independiente con un producto o servicio. Para vender varios productos juntos, usa **+ Nueva venta**.
2. Usa **+ Fila** para agregar otra o pega varias con Ctrl+V desde Excel, sin encabezados. Respeta el orden de las columnas visibles. Si vas a incluir factura, IVA, fecha de cobro o datos de contacto, activa **Más campos** antes de pegar.
3. Pulsa **Guardar filas**. Las completas pasan al listado. Las incompletas quedan en rojo y puedes completarlas más tarde. Al guardar queda otra fila vacía al principio. El menú **Filas** permite duplicar, quitar o reintentar pendientes.

Los cambios sin guardar se conservan al cambiar de pestaña. Si cierras Nimbo, guarda las filas para conservarlas.

### Sugerencias al escribir

El recuadro azul **Registrar venta** reúne las filas de captura. Escribe parte de un nombre o código y pulsa **Tab** para aceptar una coincidencia única y avanzar. Si hay varias, elige una con las flechas o el ratón. Los valores sugeridos en verde se pueden reemplazar antes de guardar.

- **Cliente** busca entre los contactos activos. Si hay una sola ficha con ese nombre, completa los datos disponibles en **Más campos**. También puedes escribir un nombre nuevo.
- **Producto / código** propone el precio unitario actual del catálogo. Si cambias de producto, Nimbo actualiza las sugerencias y conserva los valores que escribiste.
- **Forma de pago** se propone cuando aparece al menos dos veces y en más de la mitad de las últimas 20 ventas vigentes de ese producto. Cada venta cuenta una vez. Se consideran los cobros registrados o, si todavía no hay cobros, la forma de pago elegida al vender.
- **Cuenta destino** propone la cuenta habitual para esa combinación de producto y forma de pago o la predeterminada para el tipo de cuenta correspondiente.
- Los **campos personalizados de texto corto** ofrecen valores ya usados en ventas vigentes.

**Cobrado** empieza en **No**. Revisa las sugerencias, confirma el cobro solo si recibiste el dinero y pulsa **Guardar filas**.

## Consultar y corregir ventas

- Haz doble clic en **Producto**, **Cant.** o **Total** para abrir el editor de productos con el foco en el producto, la cantidad o el precio unitario. Revisa el nuevo total antes de guardar.
- El texto gris indica solo lectura. Pasa el cursor por la celda o haz doble clic para conocer el motivo. El plazo de edición de productos vence al cierre del día de la venta por defecto. Puedes cambiarlo en **Configuración → Ventas → Permisos**. También se respetan las restricciones por cobros, facturas, devoluciones y cierres manuales.
- Haz doble clic en un **Saldo** pendiente para registrar un abono. Los [campos personalizados](campos-personalizados.md) se editan con doble clic y pueden completarse después del cierre de productos si la venta sigue vigente y tienes permiso.
- En **Movimientos** o **Ventas registradas**, haz clic derecho sobre una venta para verla, registrar un abono o cobrar el saldo. En **Ventas registradas** también puedes abrir el menú desde **Acciones**.
- En **Editar venta** encontrarás los productos, el envío, las comisiones, el vencimiento y los campos personalizados. **Documentos** reúne los comprobantes y adjuntos. **Devoluciones** permite registrar o consultar devoluciones y reembolsos. **Historial** muestra los cobros y los cambios.
- Para combinar filtros escribe, por ejemplo, parte del nombre del cliente y `>50000` en **Saldo**. **Limpiar filtros** vuelve a mostrar todas las filas.
- **Exportar a Excel** genera un archivo .xlsx con las ventas filtradas y los campos personalizados visibles. Las anuladas se identifican en Estado y se excluyen del total vigente. Selecciona **Vigentes** para omitirlas en el archivo.

## Notas internas

En **Nueva venta** pulsa **+ Nota interna**, escribe las indicaciones y pulsa **Aplicar a la venta**. La nota se guarda con la venta. Para agregarla en la fila rápida activa **Más campos** y ve a **Nota interna**.

En **Ventas registradas** haz doble clic en la columna **Nota interna** para leer o editar el texto. En **Movimientos**, el lápiz junto al cliente indica que hay una nota. Pasa el cursor para leerla o abre **Editar venta** con clic derecho. También puedes buscar la venta por una palabra de la nota.

Puedes editar la nota después de cerrar los productos si tienes permiso de edición y la venta sigue vigente. Para quitarla, borra su contenido y pulsa **Guardar nota**. Los cambios quedan en el historial de la venta. Las notas se conservan al restaurar desde la papelera y se omiten en los comprobantes y en la exportación a Excel.

## Recuperar una venta eliminada

Al final del menú, **Anular venta** aparece en ámbar y conserva la venta en el historial. **Eliminar venta** aparece en rojo cuando puedes enviarla a la papelera. Las opciones bloqueadas se muestran en gris.

La eliminación está desactivada de forma predeterminada. Abre **Ventas → Papelera → Configurar permisos** o **Configuración → Ventas → Permisos** y activa **Permitir enviar ventas a la papelera**. Ahí también puedes elegir cuántos días conservarlas. El plazo inicial es de 30 días y admite entre 1 y 365 días. Cambiarlo solo afecta a las próximas eliminaciones.

- Al confirmar **Eliminar venta**, tienes 30 segundos para pulsar **Deshacer** o **Ctrl+Z**. El aviso corresponde a la última eliminación entre Ventas, Compras y Gastos.
- Si cierras el aviso o reinicias Nimbo, abre **Ventas → Papelera**, selecciona la venta y pulsa **Restaurar venta** antes del vencimiento indicado.
- Mientras esté en la papelera, la venta queda fuera de los totales y sus unidades vuelven al inventario si se habían descontado. Si al restaurar faltan unidades, la venta permanece en la papelera y puedes volver a intentarlo antes de su vencimiento.
- Se recuperan los cobros, los pagos de envío, el historial, los campos personalizados y los vínculos a documentos. Una venta que ya estaba anulada se recupera anulada.
- Al vencer el plazo se pierde la opción de recuperar la venta. Los archivos físicos adjuntos se conservan. La papelera no modifica la factura electrónica ni realiza transacciones bancarias.

Para conservar el registro de una venta que no se concretó, usa **Anular venta**. Las ventas con devoluciones quedan protegidas contra la eliminación.

Consulta también la [guía de la papelera de Ventas, Compras y Gastos](papelera.md).
