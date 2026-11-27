# Clientes y proveedores: propuesta de desarrollo

Estado: aprobado por el usuario e implementado en desarrollo. Ver docs/contactos.md para alcance y validación.

## Objetivo

Administrar los contactos del emprendimiento, reutilizar sus datos al registrar
ventas o compras y consultar sus operaciones. Los perfiles de varios negocios
siguen como desarrollo futuro.

## Situación actual

Las ventas conservan nombre, identificación, correo, alias y teléfono. Las compras
conservan proveedor y alias; sus sugerencias se obtienen del historial. No existe
una ficha independiente de contacto.

## Organización propuesta

Una sección Contactos con pestañas Clientes y Proveedores. Una ficha puede cumplir
ambos roles. La alternativa es usar dos entradas separadas del menú, pero ocupa
más espacio y dificulta reconocer a quien es cliente y proveedor a la vez.

Campos: nombre, documento, correo, celular, alias y notas; nombre obligatorio,
resto opcional. Buscar por nombre, alias, documento o teléfono. Crear, editar y
archivar contactos. Los archivados conservan historial y dejan de sugerirse para
nuevas operaciones.

## Datos e historial

Una entidad de contacto con identificador estable, roles y revisión para detectar
ediciones concurrentes. Referencias opcionales en ventas y compras; conservar las
copias históricas de los datos de la operación. Editar una ficha no reescribe ventas,
facturas o compras anteriores, ni modifica certificados de retención.

Incorporar los contactos existentes con criterio conservador: documento inequívoco
cuando exista, o coincidencia exacta normalizada de nombre y datos compatibles.
No fusionar automáticamente personas por nombres parecidos ni contactos con
identificaciones contradictorias. Mostrar posibles duplicados para revisión.

Selección explícita del contacto en nuevas ventas/compras para rellenar sus campos.
Si se escribe un nombre nuevo, permitir crear la ficha sin impedir la operación.
No sobrescribir silenciosamente una ficha existente con datos de otra venta.

La ficha muestra operaciones relacionadas, enlaces al detalle y ventas pendientes
de cobro. Las compras no se presentarán como deuda solo por carecer de un pago:
el cálculo de saldos con proveedores debe respetar el modelo de pagos vigente.

## Verificación prevista

Migración desde la base actual con copia de seguridad; datos históricos intactos;
clientes homónimos y documentos distintos; ficha con ambos roles; selección y
relleno en formularios; archivado; historial tras cambiar de nombre; respaldo y
restauración del nuevo esquema; pruebas visuales a tamaño de ventana reducido.

## Fuera de esta entrega

Fusión masiva de contactos, sincronización remota, mensajería, cuentas de usuario,
perfiles de emprendimientos e importación automática de facturas.
