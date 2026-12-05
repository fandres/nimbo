# Registrar salidas de inventario

Fecha: 28 de noviembre de 2026. Estado: aprobado por el usuario el 28 de noviembre de 2026.

## Objetivo y alcance acordado

El usuario necesita retirar unidades sin inventar una venta y entender su destino en los informes. Confirma desarrollar primero las salidas por consumo del negocio, uso personal, daño y pérdida. Las devoluciones de clientes y a proveedores, incluso parciales, se desarrollarán en otra etapa.

La salida tendrá registro propio, historial y anulación. Se preservan las ventas, compras y ajustes existentes; no se reinterpretan movimientos históricos como consumos. No se genera una versión ni se publica en GitHub como parte de este cambio.

## Enfoques considerados

1. Ampliar el ajuste manual con un motivo: sencillo, pero su semántica actual establece un saldo y no permite consultar ni anular una salida con costo trazable.
2. Registrar una salida independiente y enlazarla al movimiento de inventario: permite motivo, fecha, costo, historial, adjuntos y anulación. Es la propuesta recomendada presentada al usuario; su confirmación permite concretar este diseño. El usuario aprobó este documento antes de iniciar la implementación.

Se reutilizarán Python, PySide6, SQLite y la valoración FIFO existentes. No habrá nuevo módulo instalable ni nuevas dependencias.

## Experiencia propuesta

En Inventario, añadir **Registrar salida** junto a las acciones de existencias. Al seleccionar un producto, abrir un formulario con:

- Producto y existencias disponibles, visibles y no editables.
- Cantidad que sale (entero positivo, como las cantidades actuales de inventario).
- Fecha de salida, hoy por defecto; permite una fecha pasada, no futura.
- Motivo obligatorio sin preselección: Consumo del negocio, Uso personal, Daño o Pérdida.
- Observaciones opcionales.
- Vista previa de existencias restantes y costo estimado: completo, provisional o por determinar.

Antes de guardar, mostrar producto, cantidad, motivo, fecha y stock resultante en una confirmación. La confirmación indicará que la operación no registra una venta ni un pago. Un stock insuficiente o modificado desde la vista previa exige actualizar y revisar; no se corrige silenciosamente la cantidad.

Decisión propuesta del implementador: habilitar esta operación cuando el inventario esté inicializado, independientemente del permiso de **Ajustar existencias**. Registrar un consumo normal es distinto de corregir un saldo arbitrariamente. Los servicios no admiten salidas; los productos inactivos con stock sí, para poder retirar existencias restantes.

Añadir **Ver salidas**, disponible con inventario inicializado, con período, búsqueda de producto y filtro Vigentes / Anuladas / Todas. Mostrar fecha, producto, cantidad, motivo, costo y estado. El detalle permite consultar observaciones, adjuntar copias PDF/XML/PNG/JPG y anular. Una salida guardada no se edita ni se borra definitivamente: para corregir, se anula y se registra otra.

Al anular, solicitar motivo obligatorio y confirmación. Restituir unidades una sola vez, preservar el registro original, la fecha de anulación, su motivo y los adjuntos. El historial del producto identifica tanto la salida como su anulación con el número de salida; los saldos siguen en orden de registro.

## Informes y significado de los importes

**Motivo** (consumo, uso personal, daño, pérdida) y **estado** (vigente, anulada) serán campos distintos.

En Informes → Rentabilidad y su PDF, añadir un bloque **Salidas de inventario** para el período seleccionado:

- Consumo del negocio, daño y pérdida: costo separado por motivo, que reduce el resultado del período una sola vez.
- Uso personal: costo mostrado como **Retiro para uso personal**, separado del resultado operativo; reduce inventario, no se presenta como gasto del negocio.
- Detalle de salidas vigentes: fecha, producto, cantidad, motivo, costo y condición de valoración.

El margen de las ventas mantiene su definición actual. El resultado global pasa a ser margen de ventas menos otros gastos registrados menos el costo de consumo, daño y pérdida. No se insertan gastos automáticos en Gastos ni movimientos en Dinero; así no se duplica una salida de efectivo. La corrección de costos de una compra actualiza la valoración del informe, como ocurre con las ventas.

Si cualquier salida que reduce el resultado carece de costo trazable, el resultado completo se muestra no disponible; los costos conocidos se identifican como suma parcial. Una salida personal sin costo no invalida el resultado operativo, pero su subtotal debe figurar por determinar. Si existe costo provisional que afecta al resultado, este se marca provisional. No se reemplaza un costo desconocido por cero.

Las salidas anuladas se excluyen del resultado y permanecen consultables en su historial. La anulación corrige el período de la salida original, conforme al comportamiento actual de las ventas anuladas; no crea un ingreso en la fecha de anulación. Este es un informe de gestión, no un cierre contable ni liquidación tributaria.

La búsqueda actual de Rentabilidad corresponde a ventas (cliente, producto, factura): conservar ese alcance. Con búsqueda activa, ocultar el bloque global de salidas y seguir sin mostrar resultado global, con una indicación para limpiar la búsqueda. Consultar salidas individuales por producto desde **Ver salidas**. Sin búsqueda, mostrar todas las salidas vigentes del rango.

No cambiar los indicadores de gastos pagados ni saldo de dinero del inicio: una salida física no representa un nuevo pago.

## Persistencia, valoración y coherencia

Migración de esquema 30 a 31, aditiva y transaccional. Nueva tabla de salidas con id, producto, código/nombre históricos, cantidad, fecha efectiva, motivo, observaciones, fecha de creación, identificador único de solicitud, fecha y motivo de anulación. FK al producto; no eliminar productos referenciados.

Cada alta crea en la misma transacción una salida y un movimiento negativo con clave `outflow:<id>` y tipo propio. Anular crea el movimiento inverso `outflow-cancel:<id>` y actualiza el estado, atómicamente. Validar inventario inicializado, revisión vigente, producto válido, cantidad disponible, motivo y fecha también en repositorio, no solo en UI. Validar límites de longitud razonables de observaciones y motivos de anulación; decidirlos durante implementación.

Un identificador de solicitud generado al abrir el formulario permite que reintentar la misma operación no duplique la salida; un contenido distinto con el mismo identificador debe rechazarse. Deshabilitar guardar durante la operación. Una segunda anulación nunca restituye unidades otra vez.

FIFO sigue reconstruyéndose en orden de registro, igual que el sistema actual. La fecha efectiva sirve para filtrar informes; una fecha anterior no reordena consumos ya registrados. Indicar junto a la fecha que se descuenta del inventario disponible actual. No admitir fecha anterior al día de inicio del control de inventario, para evitar salidas fuera del período controlado. Comparar fechas de negocio en la zona local, no recortar sin conversión timestamps UTC.

Conservar asignaciones de lotes con una clave diferenciada de las ventas (por ejemplo `('outflow', id)`); no mezclar ids numéricos de salida y venta. Al anular, restaurar exactamente los tramos consumidos por esa salida, conservando redondeos, compra de origen y valoración. Las salidas no incrementan **Vendidas**.

Impedir deshacer una recepción que respalda una salida vigente, además de las ventas que ya protege el sistema. El mensaje debe explicar que hay unidades utilizadas en ventas o salidas. Tras anular la salida se puede volver a evaluar la reversión; otras operaciones vigentes pueden seguir impidiéndola. Auditar los demás caminos de edición o anulación de compras para conservar esta protección.

Los ajustes negativos antiguos conservan su comportamiento. Los positivos sin costo trazable siguen sin inventar un precio. Las salidas de estas existencias pueden guardarse, pero se muestran como costo por determinar.

## Adjuntos y copias de seguridad

Reutilizar el repositorio de adjuntos con un propietario específico `inventory_outflow`, guardando copias en `Documentos/<año>/<mes>/Inventario/<salida>/`. Adjuntar después de guardar la salida; un error de copia no deshace ni repite el movimiento de stock. Anular no borra documentos.

Actualizar el máximo de versión del esquema en apertura y validación de respaldos. El validador debe aceptar respaldos antiguos admitidos sin exigir la tabla nueva; la apertura los migrará. Incluir la nueva tabla, movimientos y adjuntos en respaldo/restauración. No migrar ni modificar la base real del usuario durante desarrollo o pruebas.

## Pruebas y criterios de aceptación

1. Una salida de 2 unidades desde stock 5 deja 3, sin ventas, cobros, gastos ni dinero nuevos.
2. Rechazar cantidad cero, negativa, superior al stock, motivo ausente, servicio, inventario no inicializado, fecha futura o previa al inicio; mantener atomicidad.
3. Revisión desactualizada, doble clic y reintento no duplican movimientos. Anular restaura stock una sola vez y conserva historial/adjuntos.
4. FIFO con varios lotes, costos distintos y redondeo en centavos: salida y posterior anulación conservan tramos; una venta intercalada conserva su costo. Salidas personales también consumen lotes para ventas posteriores.
5. Bloquear reversión de recepción usada por salida vigente; revisar de nuevo tras anular.
6. Rentabilidad: cada motivo, fecha, anulaciones, búsquedas, costos desconocidos/provisionales y período sin ventas. Costo descontado una sola vez; retiros personales separados.
7. PDF y vista previa coherentes, texto legible, importes desconocidos explícitos. Historial y contador Vendidas correctos.
8. Migración desde esquema 30 y restauración de respaldo anterior; respaldo nuevo con salida y documentos; integridad y claves foráneas.
9. Pruebas UI con navegación por teclado, errores con foco en el campo y tamaño de ventana habitual. Actualizar inventario e informes tras guardar/anular.
10. Ejecutar pruebas específicas y suite completa; validar visualmente con base temporal/demo, sin usar datos reales. No publicar ni empaquetar una release en esta tarea.

## Diferido

Devoluciones de clientes/proveedores, reembolsos, cambios de producto, notas crédito, asientos fiscales, cambios manuales de valoración, cierres de período, cantidades fraccionarias, múltiples almacenes y consumo por lotes elegido manualmente. Mantener el diseño separado para añadir devoluciones posteriormente sin convertirlas en consumos.
