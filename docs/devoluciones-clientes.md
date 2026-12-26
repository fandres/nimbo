# Devoluciones de clientes

## Configurar las condiciones

En **Configuración → Ventas → General**, guarda el plazo para aceptar una devolución y el porcentaje que se devuelve. Los valores iniciales son **7 días desde la venta** y **80 %**. El plazo incluye la fecha límite indicada en el formulario; no es el plazo para pagar el reembolso.

Cada venta nueva conserva la política vigente al registrarla. Los cambios de configuración solo afectan ventas nuevas. Para una venta anterior sin política, se pide confirmar expresamente la aplicación de las condiciones actuales; no se asignan silenciosamente.

## Registrar una devolución

1. Abre el detalle de la venta y pulsa **Registrar devolución**.
2. Indica la fecha real, las cantidades y el motivo. Puedes devolver parte de los productos o todos, sin superar las unidades que aún admiten devolución.
3. Para cada línea elige **Disponible para vender** o **Dañado / no disponible**. Solo el primer estado reintegra unidades vendibles. Una venta que no descontó inventario no puede devolver automáticamente unidades al disponible; requiere revisar las existencias por separado.
4. Revisa el valor de los productos, el ajuste o reembolso y la parte no reembolsada. Confirma el registro.

Ejemplo: se devuelve un producto de $100.000 con una política del 80 %. El ajuste es de $80.000 y la parte no reembolsada es $20.000. En una venta todavía no cobrada, esos $80.000 reducen la deuda; el resto sigue pendiente. Si el ajuste deja el saldo en cero, se muestra **Saldada por devolución**, sin crear un cobro ficticio.

Cuando hay abonos, el ajuste reduce primero el saldo por cobrar y solo su exceso genera reembolso. Consulta [Cobros y abonos](cobros-rapidos.md) para el reparto de comisiones y las correcciones.

Las fechas futuras y las fechas fuera del plazo de aceptación no se permiten. Las garantías y las devoluciones a proveedores son funcionalidades distintas, previstas para otra etapa. Esta operación admite productos, no servicios.

## Reintegrar el dinero

Si la venta ya estaba cobrada, la devolución queda con **Reembolso pendiente**. En **Ventas → Devoluciones**, selecciona el registro y pulsa **Confirmar reembolso** cuando realmente hayas devuelto el dinero. Indica fecha y cuenta de salida. El listado conserva el importe, la fecha y la cuenta; puedes filtrar pendientes y exportar un PDF.

El dinero solo disminuye cuando se confirma el reembolso. El depósito original no se reescribe. Desde el movimiento en **Dinero**, **Ver origen** abre la devolución correspondiente.

## Inventario, informes e historial

- El inventario recupera los lotes originales de las unidades disponibles. Las unidades dañadas no aumentan el disponible.
- Las ventas y el ranking descuentan las unidades e importes devueltos. La venta original conserva sus cantidades y precios para consulta.
- El informe de Ventas muestra importes netos de las devoluciones vinculadas, incluso si se registraron después del período de venta. Rentabilidad muestra el ajuste en la fecha de devolución y recupera el costo únicamente de las unidades disponibles.
- Las comisiones, el envío y las retenciones no se reintegran automáticamente. Los pagos de envío todavía pendientes se pueden registrar desde el detalle de la venta.
- El IVA proporcional del ajuste se conserva como información de gestión; Nimbo no emite una nota crédito fiscal.

## Corregir una devolución

En **Ventas → Devoluciones**, selecciona el registro y pulsa **Anular devolución**. Indica fecha y motivo; se conservan el registro original y la anulación. Puedes corregir la devolución dentro del plazo de la venta. Si ya pagaste el reembolso, revisa primero el dinero por recuperar.

- Las unidades disponibles que había reintegrado la devolución salen nuevamente del inventario. Si esas unidades ya se vendieron o utilizaron, se bloquea la anulación aunque existan otras del mismo modelo. Las unidades dañadas no cambian el disponible.
- Si el reembolso todavía no se pagó, se cancela ese pendiente.
- Si ya se devolvió dinero, queda **Por recuperar**. También ocurre cuando se cobró una venta con un descuento por devolución y después se anula esa devolución.
- Cuando realmente vuelva el dinero, selecciona **Registrar recuperación** e indica fecha y cuenta. La recuperación es por el importe completo; no admite abonos parciales en esta etapa. Anular no ingresa dinero automáticamente.
- Ventas e Inicio muestran el pendiente y permiten abrir su recuperación. El historial y el PDF conservan motivo, fechas, reembolso original y recuperación. Rentabilidad registra la compensación en la fecha de anulación.

### Si hay dinero por recuperar

Mientras una venta tenga dinero por recuperar, Nimbo bloquea cualquier devolución que genere otro reembolso para esa venta. También bloquea la confirmación de sus reembolsos pendientes. Puedes seguir registrando devoluciones que solo reduzcan el saldo por cobrar y trabajar con otras ventas.

Pulsa **Ver dinero por recuperar** en el formulario o abre **Ventas → Devoluciones → Dinero por recuperar**. Comprueba la venta y la cuenta. Usa **Registrar recuperación** únicamente cuando el dinero haya vuelto. Al cerrar la lista, el formulario conserva el motivo y las cantidades. Revisa el importe antes de guardar.

Al anular una devolución, las unidades vuelven a su posición original en el cálculo del costo de la venta. Así, corregir una devolución conserva el costo que tendría si se hubiera ingresado correctamente desde el principio.

Una venta con historial de devoluciones sigue protegida frente a cambios financieros, anulación y eliminación. Sus cobros pendientes y pagos de envío se registran por sus acciones específicas.
