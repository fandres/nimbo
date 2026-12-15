# Cartera y reposición en Nimbo

## Acordar un vencimiento

En **Nueva venta → Pago**, cuando quede saldo pendiente, selecciona un plazo de
7, 15, 30 o 60 días calendario desde la fecha de venta. También puedes elegir una
fecha personalizada a partir del día de la venta. La opción inicial es **Sin
vencimiento**, también para ventas de versiones anteriores.

Para asignar, cambiar o quitar la fecha, usa el clic derecho en **Ventas →
Movimientos** o el botón de vencimiento en el detalle de la venta. Necesitas
permiso de edición y saldo pendiente. Los cambios quedan en el historial. Un
abono reduce la deuda y conserva el vencimiento del saldo restante.

## Revisar la cartera

- **Inicio → Para atender** muestra los saldos vencidos y los que vencen desde
  hoy hasta dentro de siete días, inclusive. Los accesos consultan todos los meses.
- **Ventas → Más filtros → Cartera** permite combinar el vencimiento con el
  período de venta, el cliente y el estado de cobro. Para ver la cartera completa
  selecciona todos los meses. El atraso empieza al día siguiente del vencimiento
  y se agrupa en 1–30, 31–60, 61–90 y más de 90 días.
- Las filas en rojo tienen saldo vencido. En la columna de fecha, deja el cursor
  sobre el vencimiento para consultar el día exacto. Las ventas sin vencimiento
  cuentan en el saldo por cobrar, pero no generan alertas de atraso.
- **Contactos → Clientes → Estado de cuenta · PDF** genera un documento del
  cliente seleccionado con sus ventas vigentes con saldo, independientemente
  de los filtros de Ventas. El documento separa la venta neta, el pago aplicado
  y el saldo pendiente. Excluye compras, notas internas y comisiones.

## Personalizar y guardar el estado de cuenta

En **Contactos → Clientes**, pulsa **Personalizar PDF**. El contacto, el logo,
el fondo, los marcos y el tamaño de papel se comparten con los comprobantes
de venta y pago. Si ya los configuraste en **Mi negocio**, puedes usarlos
directamente. Cambiar el diseño aquí también actualiza los próximos comprobantes.

- **Contacto y mensajes** permite escribir un mensaje exclusivo para los estados
  de cuenta, por ejemplo instrucciones de pago. Deja el campo vacío para omitirlo.
- **Logo y fondo** permite mostrar el logo del negocio y elegir una marca de agua
  tenue o un marco de página completa.
- **Página y marcos** permite elegir Carta (predeterminado), Legal o A4. Puedes
  cargar una imagen superior y otra inferior con sus márgenes para cada página.

Guarda los cambios, selecciona un cliente y pulsa **Estado de cuenta · PDF**.
Revisa los saldos y las páginas con el zoom. Pulsa **Guardar PDF…** para elegir
el destino o **Cerrar** para volver sin crear un archivo.

## Planear una compra

En **Inventario → Reposición y rotación**, con el inventario inicial confirmado,
elige una ventana de 30, 60 o 90 días que termina hoy. La sugerencia cubre los
próximos 30 días. Nimbo proyecta el promedio diario de unidades vendidas, redondea
hacia arriba, suma el mínimo del producto y resta lo disponible y en tránsito.
El resultado nunca es negativo. Sin mínimo configurado se usa cero.

Por ejemplo, si vendiste 21 unidades netas en 60 días, la proyección es de 11.
Con un mínimo de 3 unidades, 4 disponibles y 1 en tránsito, la sugerencia es
comprar 9 unidades.

Las ventas se cuentan por fecha de venta, excluyendo las anuladas y restando
las unidades devueltas de esas ventas. Una historia corta o una temporada
atípica pueden afectar la estimación. La consulta no modifica existencias ni
genera compras.

**Sin movimiento** muestra productos activos con existencias cuyo último cambio
de cantidad se registró antes del período. Se usa la fecha local de registro en
el historial de inventario, que puede diferir de la fecha de una venta ingresada
con retraso.

## Actualización

El esquema 37 añade un vencimiento opcional a cada venta. Nimbo crea una copia
antes de migrar una base existente. Para abrir los datos con la RC3 se necesita
una copia anterior a la migración.
