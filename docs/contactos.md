# Contactos: clientes y proveedores

Implementado en el código de desarrollo; todavía no empaquetado en una nueva versión.

## Uso

En el menú lateral, abrir **Contactos** y seleccionar **Clientes** o **Proveedores**.
Buscar por nombre, alias, documento, correo o celular. La ficha permite editar
nombre, documento, correo, celular, alias y notas. Una misma ficha puede ser cliente
y proveedor. Desmarcar **Activo** archiva el contacto; **Mostrar archivados** permite
consultarlo y volver a activarlo.

El historial muestra ventas y compras relacionadas. Doble clic abre la operación.
El importe **Por cobrar** suma ventas vigentes sin cobro confirmado; las compras
no se presentan automáticamente como deudas. Las ventas pendientes se resaltan.

En **Nueva venta**, escribir el nombre y elegir la sugerencia rellena los datos
del cliente. En **Nueva compra**, seleccionar un proveedor rellena nombre y alias;
se conserva la selección por alias y Tab. Guardar una operación con un contacto
nuevo crea su ficha. Los cambios en una ficha no modifican documentos históricos.

## Identificación y conservación

- Esquema 30, con copia de la base previa a la migración.
- Los datos existentes se incorporan sin modificar ventas ni compras.
- La coincidencia por documento debe ser inequívoca. Sin ese criterio, solo se
  agrupan nombres con los mismos datos normalizados de identificación, correo y
  teléfono. Los casos dudosos permanecen separados.
- Al guardar una ficha manual se avisa si hay otra con el mismo nombre o documento.
- No hay fusión automática de duplicados dudosos ni borrado de fichas con historial.
- Los contactos archivados dejan de aparecer en las sugerencias de contactos.
- Respaldos y restauración incluyen fichas y vínculos; se admiten respaldos anteriores.

## Verificación

Suite completa: **558 pruebas aprobadas** en Linux, Qt offscreen.
Revisión visual con la papelería ficticia a 1280 × 800.
Revisión de código realizada y correcciones de coincidencias ambiguas verificadas.

Pruebas específicas: migración con operaciones existentes sin alterar snapshots,
homónimos, identificaciones contradictorias y vacías, ficha con ambos roles,
edición concurrente, archivado, selección en formularios, apertura de historial,
reintentos de guardado y respaldo/restauración. Pendiente prueba manual en Windows.
