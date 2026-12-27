# Cambios de Nimbo

## 1.0.0 estable · Cambios desde la RC5

[Descargar Nimbo 1.0.0](https://github.com/fandres/nimbo/releases/tag/v1.0.0) · [Notas de la RC5](docs/releases/1.0.0-rc.5.md)

**Antes de actualizar**, crea una copia completa y cierra Nimbo. Al abrir una base de la RC5, esta compilación actualiza el esquema de 42 a 50. Para volver a la RC5, utiliza el respaldo anterior en una instalación compatible. Evita abrir la base migrada con una versión anterior.

### Ventas y productos

- **[Ventas registradas](docs/guias/hoja-de-ventas.md)** permite escribir en la fila azul, avanzar con Tab o pegar varias ventas desde Excel. Al elegir un producto se propone el precio de catálogo. Los pagos habituales sirven para sugerir método y cuenta. El cobro requiere confirmación.
- **[Campos personalizados](docs/guias/campos-personalizados.md)** permiten registrar, por ejemplo, quién despachó el pedido. Puedes buscar por esos datos y exportar a Excel las columnas visibles. Las notas internas quedan fuera de la exportación y del comprobante.
- **Plantillas de ventas y gastos** permiten repetir operaciones habituales. Puedes guardar kits y reconocerlos por la foto y la cantidad de productos. Las plantillas de venta dejan el cliente en blanco y el cobro pendiente.
- **Fotos del catálogo** disponibles también en plantillas y cotizaciones. En cada cotización puedes reemplazar o quitar la imagen propuesta antes de exportar el PDF.
- **Edición de productos** hasta el cierre del día por defecto, con plazo configurable. El doble clic abre las opciones disponibles y las celdas grises indican datos de solo lectura.

### Compras, inventario y recuperación

- Puedes [ampliar un pedido](docs/guias/compras.md) y añadir notas internas. La recepción cierra la edición de productos y cantidades aunque quede tiempo en el plazo configurado.
- Los ajustes manuales de existencias se habilitan desde Configuración. La opción viene desactivada y cada ajuste requiere un motivo.
- La [papelera](docs/guias/papelera.md) permite recuperar ventas, compras y gastos. Tras eliminar un registro tienes 30 segundos para pulsar **Deshacer** o **Ctrl+Z**. La conservación predeterminada es de 30 días.

### Configuración y protección de datos

El menú lateral y el buscador ayudan a encontrar los ajustes. Puedes elegir cómo registrar ventas y personalizar los atajos para ventas, gastos, compras y cotizaciones.

La contraseña de inicio es opcional. Puedes bloquear con **Ctrl+L**, programar el bloqueo por inactividad y recuperar el acceso mediante un código. Los [respaldos completos](docs/guias/copias-de-seguridad.md) se cifran en archivos `.nimbo` y se comprueban antes de restaurarlos. La contraseña de inicio y la del respaldo son independientes. La base local y los adjuntos del equipo siguen sin cifrar.

### PIN de inicio

Se admiten números o letras desde cuatro caracteres. Un aviso rojo señala las claves de cuatro o cinco caracteres y uno naranja las de seis o siete. Puedes continuar en ambos casos. Los respaldos cifrados mantienen el mínimo de 12 caracteres.

### Correcciones de consistencia

| Situación | Comportamiento en la 1.0.0 |
| --- | --- |
| Anulas una devolución ya reembolsada | Nimbo muestra el dinero por recuperar y bloquea otro reembolso de la misma venta hasta resolver el pendiente. |
| Corriges una devolución de productos de varios lotes | La anulación recupera el orden original de las unidades y su costo, incluidos los redondeos. |
| Intentas deshacer una recepción después de un ajuste | La recepción solo se revierte si conserva todas sus unidades. Las de otras compras no la sustituyen. |
| Recuperas una venta después de vender otras unidades | Nimbo respeta el orden original de consumo cuando es posible. Si se necesita otro lote con un costo distinto, muestra ambos importes y pide confirmación. |

### Cómo probarlo con la papelería

1. En **Ventas → Ventas registradas**, escribe un cliente ficticio y elige un cuaderno. Comprueba el precio sugerido y guarda la fila.
2. Abre el menú de la venta y guárdala como plantilla. Úsala para otra venta y verifica que el cliente siga en blanco.
3. Con el permiso de eliminación habilitado en el ejemplo, elimina la venta y pulsa **Ctrl+Z**. Comprueba el saldo y las unidades en Inventario.

[Recorrido con capturas](docs/capturas/papeleria/README.md) · [Auditoría de consistencia](docs/releases/auditoria-consistencia-1.0.md)
