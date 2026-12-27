# Validación del flujo de dinero antes de RC1

Caso automatizado con datos ficticios en una carpeta temporal. No accede a la
base del negocio. Prueba: `tests/test_money_flow_integration.py`.

## Recorrido y resultados esperados

| Paso | Disponible | Otros resultados |
| --- | ---: | --- |
| Configurar saldo inicial | $1.000.000 | Las demás cuentas comienzan en cero |
| Guardar gasto incompleto de $50.000 | $1.000.000 | Pendiente; no genera movimiento |
| Completar fecha, categoría, pago y cuenta | $950.000 | Un solo gasto, incluso al reintentar |
| Crear venta de $200.000 | $950.000 | $200.000 por cobrar; comisión estimada de $10.000 |
| Confirmar cobro con comisión 5 % y retención 2,5 % | $1.135.000 | Depósito $185.000; retenciones $5.000; por cobrar cero |

Inicio y los informes deben mostrar ventas por $200.000 y gastos por $60.000
(gasto manual más comisión). El flujo de efectivo es $135.000: entran $185.000
y salen $50.000. La comisión ya está descontada del depósito; no se vuelve a
restar del banco. La retención se conserva en su cuenta auxiliar y no se suma
al dinero disponible. Los pendientes incompletos no alteran estos totales.

Se verifica también que un cobro repetido sea rechazado, que anular la venta
retire su efecto monetario y que un respaldo completo restaure el estado previo
a la anulación, incluyendo XML adjunto, fila incompleta y preferencias. Después
de restaurar se repiten las comprobaciones de saldos, informes, integridad de
SQLite y claves foráneas.

## Prueba manual pendiente en los equipos de destino

Usar una copia de los datos y repetir el recorrido en Debian y Windows 11.
Comprobar legibilidad, navegación al campo pendiente, cambio Sí/No, confirmación
de cobro, exportación y lectura del PDF. Verificar también la restauración con
la aplicación cerrada y volver a abrirla. Wine complementa estas pruebas, pero
no sustituye una sesión en Windows 11 real. No se genera una nueva candidata
hasta revisar los resultados y corregir lo necesario.
