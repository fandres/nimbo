# Campos personalizados en Ventas

Para registrar quién entregó un pedido o en qué bodega se preparó, abre **Ventas → + Campos personalizados**. También tienes el administrador en **Configuración → Ventas → Campos** y en el menú del encabezado de **Movimientos**.

## Ejemplo de despacho

1. Pulsa **+ Agregar campo**, escribe **Despachado por** y elige **Lista desplegable**. Escribe un nombre por línea y guarda.
2. Agrega **Lugar de despacho** de tipo **Texto corto**. Puedes proponer un valor inicial, por ejemplo «Sede central».
3. En **Nueva venta**, completa la sección **Información adicional**. También puedes indicar los datos al convertir una cotización.
4. Si el despacho se realiza más tarde, haz doble clic en una celda personalizada de **Movimientos**. Para modificar varios datos, usa el clic derecho en la fila y elige **Información adicional**.

En ventas vigentes puedes completar estos datos después del cierre de productos si tienes habilitada la edición de ventas. Los cambios quedan en **Historial de cambios**. Las ventas anuladas son de solo lectura.

## Tipos de campo

| Tipo | Cómo completar el campo |
| --- | --- |
| Texto corto | Hasta 200 caracteres. Útil para referencias con ceros iniciales. |
| Texto largo | Hasta 4.000 caracteres. Admite varias líneas. |
| Número | Sin separador de miles. Admite signo y hasta ocho decimales. |
| Importe · COP | Por ejemplo, 125.000,50. Es informativo y no modifica los totales. |
| Fecha | Día, mes y año, por ejemplo 21/12/2026. También acepta 2026-12-21. |
| Sí / No | Elige una respuesta o déjalo vacío si es opcional. |
| Lista desplegable | Elige una de las opciones que definiste. |

## Visibilidad y búsqueda

- Cada campo puede aparecer en **Nueva venta**, en la tabla y en la opción **Fila de venta** de Ventas registradas. Al pegar desde Excel, las columnas personalizadas van al final de las columnas de datos, antes del estado.
- Los campos son opcionales por defecto. Al hacer obligatorio un campo, se activa también en Nueva venta y en la fila de Ventas registradas. Una fila rápida incompleta queda pendiente. Las ventas antiguas conservan sus datos sin recibir valores predeterminados retroactivos.
- Si habilitas **Búsqueda y filtros**, el buscador incluye el contenido del campo. Elige su nombre en **Todos los campos** para consultar las ventas que lo tienen diligenciado o escribe un término para filtrar por ese dato.
- Haz clic derecho sobre los encabezados para mostrar u ocultar columnas. Cliente y Acciones se conservan en la tabla.
- **Comprobante de venta** e **Informe PDF de Ventas** vienen desmarcados. Actívalos por separado solo para los datos que quieras compartir. La configuración vigente se aplica al volver a generar los PDF.
- Puedes renombrar, desactivar y reactivar un campo. Su tipo se conserva. Si necesitas otro tipo, crea un campo nuevo. Las copias de seguridad incluyen las definiciones y los valores.

Consulta también la [hoja de ventas](hoja-de-ventas.md) para filtrar columnas y exportar las filas a Excel.
