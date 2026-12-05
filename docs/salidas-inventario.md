# Salidas de inventario

Para retirar mercancía sin venderla, entra en **Inventario**, selecciona un producto con existencias y pulsa **Registrar salida**. El control de inventario debe estar configurado; no necesitas habilitar los ajustes manuales.

**Registrar salida**, **Ver historial** y **Ajustar existencias** permanecen en gris cuando no hay un producto válido seleccionado. **Ver salidas** permite consultar el listado sin seleccionar un producto.

Indica cantidad, fecha y motivo. Puedes agregar observaciones. Revisa el stock resultante y el costo estimado antes de confirmar. La operación descuenta unidades disponibles: no crea una venta, gasto pagado ni movimiento de dinero.

| Motivo | Cómo aparece en Rentabilidad |
| --- | --- |
| Consumo del negocio | Costo separado que reduce el resultado |
| Daño | Costo separado que reduce el resultado |
| Pérdida | Costo separado que reduce el resultado |
| Uso personal | Retiro del propietario, separado de los gastos del negocio |

**Ver salidas** permite buscar por producto, elegir un período y consultar registros vigentes o anulados. Desde el detalle puedes adjuntar documentos (se guarda una copia por año y mes) o anular con un motivo. Anular devuelve las unidades una sola vez y conserva el registro y sus documentos. Para corregir una salida, anúlala y registra otra.

En **Informes → Rentabilidad**, sin búsqueda activa, se incluye el resumen y detalle de las salidas vigentes del período. El PDF contiene la misma información. El retiro personal no se resta del resultado operativo; consumo, daño y pérdida se descuentan una sola vez. No los registres nuevamente como gastos manuales por el mismo concepto.

La valoración usa las compras de origen. Si existen costos pendientes se indica **provisional**; si no se conoce su costo, se muestra **Costo por determinar**, no cero. Los costos de compra corregidos actualizan la valoración. Una salida operativa sin costo impide mostrar un resultado completo; un retiro personal sin costo solo deja pendiente su propio subtotal.

La fecha de salida sirve para los informes, pero se descuenta del stock disponible en el momento de registrarla. No puede ser futura ni anterior al inicio del inventario. Anular corrige el período de la salida original. No se puede deshacer una recepción que respalda ventas o salidas vigentes sin corregirlas antes.

Las devoluciones de clientes y a proveedores se implementarán en otra etapa. **Registrar salida** no sustituye una devolución ni registra reembolsos.
