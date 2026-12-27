# Auditoría de consistencia de Nimbo 1.0

## Resultado de la corrección

En Linux, la suite general completó **1.022 pruebas sin fallos**. Los cuatro casos de A1, A2 y A3 ya pasan y forman parte de la suite general. Los [controles de consistencia](../../tests/test_release_consistency.py) también cubren una devolución que solo reduce el saldo pendiente, otras ventas, reembolsos creados previamente y la revisión desde el formulario. Las [pruebas FIFO](../../tests/test_fifo.py) incluyen anulaciones fuera de orden, redondeo a centavos y ventas ampliadas.

- **A1.** El formulario y el registro del pago comprueban si la venta tiene dinero por recuperar. Solo se habilita otro reembolso cuando se resuelve el pendiente. Se conserva el historial y no se crean recuperaciones automáticas.
- **A2.** Ambos caminos del ejemplo dejan $10.000 de costo. El cálculo reconstruye el orden de los tramos originales al anular una devolución.
- **A3.** Se valida el lote completo al revertir una recepción o enviar la compra a la papelera. En el ejemplo la recepción queda intacta y se conserva la unidad de la segunda compra.

La migración y las dos restauraciones se repitieron con los mismos resultados. Estas correcciones no modifican automáticamente movimientos de dinero ni operaciones históricas.

### Observación de la papelera resuelta

Las nuevas restauraciones recuperan el orden de consumo original por producto cuando se pueden respetar las existencias y los movimientos intermedios. La primera venta del ejemplo conserva $10.000 de costo, la segunda queda en $30.000 y el total sigue en $40.000. En el historial se mantienen tanto la eliminación como la restauración. Las restauraciones de versiones anteriores conservan su tratamiento previo.

Si hace falta usar otro lote y cambia el costo, **Deshacer** y **Restaurar** solicitan confirmación. Se vuelven a comprobar los importes al aceptar. Las [pruebas de consistencia](../../tests/test_data_consistency.py) comprueban márgenes, devoluciones, restauraciones repetidas, recepciones revertidas, varios productos y cambios mientras se confirma.

## Hallazgos originales antes de las correcciones

En Linux, la suite general pasó 1.007 pruebas, incluidos 11 controles cruzados nuevos. Fallaron cuatro comprobaciones adicionales de lanzamiento, dos del mismo problema de reembolso. La migración de la RC5 y las dos restauraciones pasaron. Se usaron bases temporales y datos ficticios. La auditoría no altera las operaciones de Nimbo ni la base del negocio.

### A1 · Segundo reembolso mientras hay dinero por recuperar

**Prioridad alta.** Cobrar una venta de una unidad por $50.000, devolverla, confirmar el reembolso, anular la devolución y registrarla de nuevo como corrección. Sin registrar recuperación, el sistema permite confirmar otra salida por la misma unidad.

| Política | Primera salida | Segunda salida admitida | Flujo neto de la venta tras ambas | Sigue por recuperar |
|---|---:|---:|---:|---:|
| 80 % | $40.000 | $40.000 | −$30.000 | $40.000 |
| 100 % | $50.000 | $50.000 | −$50.000 | $50.000 |

Son dos confirmaciones manuales de registros distintos. Nimbo conserva la deuda por recuperar y no transfiere dinero. El riesgo aparece al corregir un registro y volver a pagar o contabilizar la misma salida. Repetir una solicitud con el mismo identificador es un caso distinto.

[Devoluciones](../../src/mi_negocio/customer_returns.py) calcula el nuevo reembolso con el saldo ordinario por cobrar. [Cobros](../../src/mi_negocio/sale_payments.py) registra por separado el dinero por recuperar. La confirmación comprueba el reembolso individual.

**Criterio propuesto.** Antes de crear o confirmar otro reembolso de esa venta, mostrar la recuperación pendiente y dirigir al registro anterior. Impedir otra salida hasta resolver la anterior. Si solo se corrigen datos, conviene poder vincular el pago previo sin generar un nuevo movimiento. Evitar que se registre una recuperación ficticia. Conservar el historial y verificar que una recuperación real permita continuar. Véase la [guía de devoluciones](../devoluciones-clientes.md).

### A2 · Anular una devolución cambia el costo de la siguiente

**Prioridad alta.** Recibir dos unidades del mismo producto en lotes de $10.000 y $30.000. Vender ambas a $50.000 cada una. Comparar dos caminos desde la misma venta, con devolución al inventario y sin pagar reembolsos.

| Operación | Unidades disponibles | Costo de venta que queda en Rentabilidad |
|---|---:|---:|
| Devolver una unidad directamente | 1 | $10.000 |
| Devolver ambas, anular y devolver una | 1 | $30.000 |

El segundo camino reduce el margen informado en **$20.000** respecto del primero. Un control que solo compare cantidades no lo detecta.

[El cálculo FIFO](../../src/mi_negocio/fifo.py) extrae los lotes desde el final de la asignación y al anular los agrega en el orden de extracción. Se invierte el orden de los dos lotes.

**Criterio propuesto.** Restituir la posición y los intervalos originales de cada lote respetando las demás devoluciones vigentes. Comparar cantidades, costos y márgenes con el camino directo para devoluciones completas y parciales, incluidas anulaciones fuera de orden.

### A3 · Revertir una recepción retira existencias de otro lote

**Prioridad alta.** Recibir una unidad de $10.000 y otra de $30.000 del mismo producto en compras distintas. Ajustar el conteo de dos a una. La única unidad disponible pertenece a la segunda compra. Eliminar la primera compra está bloqueado, pero revertir su recepción retira la unidad de la segunda y deja el disponible en cero.

[Inventario](../../src/mi_negocio/inventory_repository.py) exige el lote completo al enviar la compra a la papelera. La reversión ordinaria omite ese control de [disponibilidad por lote](../../src/mi_negocio/fifo_repository.py). [La reconstrucción FIFO](../../src/mi_negocio/fifo.py) consume de otro lote cuando falta cantidad en el original.

**Criterio propuesto.** Validar la disponibilidad completa del lote de origen antes de una nueva reversión, incluso si hay stock suficiente del mismo modelo. Explicar qué ajuste revisar. Conservar la lectura de movimientos históricos y probar que un rechazo mantenga intactas la recepción y las existencias.

### Observación original sobre la papelera

Con los mismos dos lotes, vender una unidad, enviar esa venta a la papelera, vender la unidad liberada y restaurar la primera venta. La [restauración](../../src/mi_negocio/sale_trash.py) registra una nueva salida. La primera venta pasa de $10.000 a $30.000 de costo y la segunda queda en $10.000. El costo conjunto sigue en $40.000 y quedan cero unidades. Puede variar el margen por venta o período. Este caso motivó la corrección descrita arriba.

## Qué se verificó

- [Controles cruzados](../../tests/test_data_consistency.py) de ventas, unidades vendidas, existencias, costo, Inicio, pendientes, flujo de dinero, gastos, resultado, integridad SQLite y claves foráneas en los escenarios aplicables.
- Venta con abono, comisión, productos adicionales, envío, reintento de cobro, papelera, restauración y anulación. Restaurar sin stock se rechazó sin duplicar dinero ni mover unidades.
- Cotización con descuento e IVA convertida una sola vez, abono y devoluciones disponibles y dañadas. Anulación de devolución seguida de recuperación real.
- Compra pagada, salidas por uso personal, consumo, pérdida y daño. Gasto pendiente, pago, conciliación, papelera, recuperación y anulación. Transferencias, tarjeta, préstamo, intereses y corrección de cuota.
- [Migración y respaldos](../../packaging/audit_rc5.py) con la papelería generada por las fuentes locales verificadas de la RC5 al 27/11/2025. Se compararon todas las filas y columnas originales de 64 tablas al migrar del esquema 42 al 50 y en la copia previa. Se restauraron en bases independientes un ZIP de la RC5 y una copia cifrada actual. Se comprobaron la integridad, las claves foráneas y los indicadores calculados por ambas versiones.

| Indicador de la papelería | RC5, migración y restauraciones |
|---|---:|
| Ventas / compras / gastos | 174 / 6 / 36 |
| Total vendido | $6.622.900 |
| Por cobrar | $30.000 |
| Unidades disponibles | 821 |
| Saldos de las dos cuentas | $1.730.900 y $2.136.500 |
| Costo conocido | $3.878.500 |

En ambas versiones 50 ventas incluyen servicios sin costo directo registrado. El resultado global permanece indeterminado. La migración no perdió esos costos.

## Cómo repetir la auditoría

Desde la raíz del proyecto, con el entorno de pruebas instalado y las fuentes originales en `dist/Nimbo-1.0.0-rc.5-sources.zip`. Los importes internos están en centavos y los ejemplos del informe en pesos colombianos.

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -q --tb=short
PYTHONPATH=src .venv/bin/python packaging/audit_rc5.py
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -qs tests/test_data_consistency.py
QT_QPA_PLATFORM=offscreen .venv/bin/pytest -q --tb=short tests/test_release_consistency.py
```

El último comando permite repetir de forma aislada los casos de la auditoría. La suite general también los ejecuta automáticamente.

Esta revisión cubre los flujos descritos en el código local. Quedan fuera la base real, la validación manual en los instaladores de cada sistema y las interrupciones físicas durante escrituras.
