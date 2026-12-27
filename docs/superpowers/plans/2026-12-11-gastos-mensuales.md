# Gastos mensuales — plan de implementación

**Objetivo aprobado:** módulo opcional, desactivado inicialmente, de conceptos habituales seleccionables en Configuración. Tabla mensual con Pagado por defecto, cuenta y fecha comunes ajustables por fila. Vacíos no se registran. Reabrir el mes no duplica operaciones.

**Arquitectura:** plantillas y vínculos mes/concepto en SQLite; guardar con los repositorios existentes de gastos y préstamos dentro de una transacción. Operaciones registradas se consultan y corrigen en sus módulos originales. Cuotas pendientes se mantienen en la tabla mensual sin mover dinero; capital e intereses separados.

**Tecnología:** Python, SQLite, PySide6. Sin nuevas dependencias.

## Pasos
- [x] Persistencia y migración 36: configuración, plantillas activables, entradas mensuales únicas, guardado atómico y validación de fechas/cuentas.
- [x] Configuración: activar módulo, agregar concepto por categoría o préstamo y retirar de meses futuros sin borrar historial.
- [x] Tabla mensual: importes, intereses de préstamo, estado, fecha y cuenta por fila; valores comunes, filas guardadas de solo lectura, foco en error.
- [x] Integración en Gastos, documentación y pruebas completas con base temporal.

## Casos de revisión
Duplicados al reabrir o guardar desde dos ventanas; fallos en una fila sin guardado parcial; conceptos desactivados con historial; pagos de préstamos superiores al saldo; cuenta inactiva y fecha futura; cambios de mes con importes sin guardar.

## Registro
Diseño aprobado en el chat. Se reutilizan los gastos y pagos de préstamos existentes para que dinero, informes y copias de seguridad los incluyan. No se generan gastos automáticamente.
