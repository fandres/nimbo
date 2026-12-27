# Nimbo · mejoras para futuras versiones

## Seguridad y protección de los datos del negocio

Solicitud del 25 de octubre de 2026, ampliada el 15 de diciembre de 2026.

### Respaldos cifrados · validación para la versión estable

Implementados en desarrollo los respaldos completos cifrados, la verificación independiente y la restauración compatible con ZIP anteriores. Consulta la [guía de respaldos](../guias/copias-de-seguridad.md).

Antes de publicar, validar una restauración entre equipos con los paquetes finales y el almacén de contraseñas real en Linux, Windows y macOS, tanto disponible como bloqueado.

### Acceso local · en desarrollo para la 1.0

Se implementaron la contraseña opcional al iniciar, la recuperación mediante
código de un solo uso y el bloqueo manual o por inactividad. En sistemas POSIX
se restringen al propietario la carpeta de datos, SQLite, los archivos auxiliares
y las copias de migración. En Windows se heredan los permisos del perfil.

Antes de publicar, comprobar el bloqueo al suspender el equipo y al volver a
la sesión, con varias pantallas y diálogos abiertos en cada sistema operativo.

### Otras medidas de seguridad pendientes

- **Documentos adjuntos.** Cifrar las copias de facturas, comprobantes, imágenes
  y otros archivos que Nimbo guarda al adjuntarlos. Revisar también los archivos
  temporales de las vistas previas y el tratamiento de los adjuntos existentes.
- **Base de datos local.** Para una versión posterior a la 1.0, evaluar el cifrado
  de SQLite, archivos auxiliares y copias de migración, con un procedimiento
  probado de migración y recuperación de los datos existentes.

Al diseñar la configuración, distinguir el bloqueo de acceso al programa del
cifrado de los archivos. Explicar al usuario qué protege cada opción.

## Próximas mejoras para el uso diario

14 de diciembre de 2026. **Orden y alcance inicial propuestos**, sin versión asignada.

1. **Descuentos comerciales.** Ya se implementó el [descuento general en ventas
   y cotizaciones](../guias/descuentos.md). Queda para una ampliación la opción
   de definir descuentos individuales por producto.
2. **Estado de cuenta del cliente.** Ya se implementaron el diseño compartido
   con los comprobantes, el mensaje independiente y la vista previa desde
   [Contactos → Clientes](../guias/cartera-y-reposicion.md).
3. **Presupuestos y metas mensuales.** Ya se implementaron las metas de ventas
   y utilidad, el presupuesto de gastos y sus indicadores opcionales en Inicio.
   Consulta la [guía de metas mensuales](../guias/metas-mensuales.md).

## Seguimiento de cotizaciones

14 de diciembre de 2026. **Prioridad baja. Aplazado para una versión futura.**

Mantener el flujo actual para quienes preparan pocas cotizaciones. Al retomar
esta mejora, evaluar los estados de borrador, enviada, aceptada y rechazada,
la duplicación de propuestas, los avisos de vencimiento, el motivo de rechazo
y el porcentaje de conversión.

## Plantillas para cotizaciones en PDF

Solicitud del 13 de diciembre de 2026. **Pendiente para una versión futura, sin fecha asignada.**

- Permitir que cada negocio previsualice varias plantillas, elija su favorita y la guarde como predeterminada.
- Al cambiar de plantilla, conservar el logo, el fondo, los datos de la empresa y del cliente, la foto y las dos secciones de texto de cada cotización.

## Plantillas para comprobantes de venta en PDF

Solicitud del 13 de diciembre de 2026. **Pendiente para una versión futura, sin fecha asignada.**

- Permitir elegir entre varias plantillas y estilos visuales desde
  **Configuración → General → Mi negocio → Personalizar comprobantes**.
- Guardar la plantilla preferida del negocio para usarla al generar nuevos comprobantes.
- Ofrecer un diseño de dos columnas con las **observaciones de esa venta** en una
  y el **texto personalizado del negocio** en la otra.
- Respetar la preferencia de mostrar el logo y los saltos de línea del mensaje.

## Devoluciones a proveedores

Decisión del usuario: 4 de diciembre de 2026. **Aplazadas para versiones futuras;
no desarrollar en la etapa actual, sin versión asignada.**

- Vincular la devolución con la compra original y registrar productos,
  cantidades, fecha y motivo, conservando el historial.
- Al retomarlo, definir la salida del inventario y su valoración, la reducción
  del saldo por pagar o el dinero pendiente de recibir del proveedor.
- Registrar el reintegro real de dinero por separado y reflejar los efectos
  en los informes, sin asumir pagos automáticos.
- Concretar estas reglas antes de implementar. Las devoluciones de clientes
  existentes son un proceso distinto y conservan su funcionamiento.

## Copia periódica de compras y ventas en PDF

Solicitud del usuario: 4 de diciembre de 2026. **Pendiente para desarrollo futuro;
no implementar ahora. Desactivada de forma predeterminada.**

- Permitir activar desde Configuración la generación periódica de un informe
  en PDF con compras y ventas, como copia legible de las operaciones.
- El usuario podrá elegir el período que abarca cada informe: por ejemplo,
  último mes, últimos 15 días o un intervalo configurable.
- Configurar por separado cada cuánto se genera la copia. La frecuencia de
  generación y el período incluido son dos ajustes distintos.
- Complementar el respaldo existente: el PDF permite consultar los datos,
  pero no sustituye la copia de seguridad que permite restaurar el negocio.
- Al diseñarlo, concretar el destino de los archivos, su identificación por
  período, la conservación de copias y qué sucede cuando Nimbo está cerrado
  en el momento programado. Aclarar también mes calendario frente a últimos
  30 días; estas decisiones quedan pendientes, no se asumen implementadas.

## Perfiles para varios emprendimientos

Solicitud del usuario: 22 de noviembre de 2026. **Desarrollo futuro, sin versión asignada.**

- Permitir que una misma persona administre dos o más emprendimientos desde Nimbo.
- Agregar un perfil para otro emprendimiento y cambiar entre los perfiles existentes.
- Mostrar claramente el perfil activo, con su nombre y logo, para identificar dónde se registra cada operación.
- Mantener separados los datos, documentos, cuentas, inventario y configuración de cada emprendimiento.
- Al diseñarlo, contemplar respaldos y restauración por perfil, conservar el negocio existente y resolver cambios sin guardar antes de cambiar de perfil.
- Estos perfiles representan emprendimientos; la administración de usuarios, contraseñas y permisos queda fuera de esta solicitud.

Por ahora solo se registra el pendiente; no se implementa el cambio de perfiles.

## Arquitectura de módulos opcionales

Acuerdo del usuario: 18 de noviembre de 2026. **Desarrollo futuro, sin versión
asignada. Tener presente esta dirección al diseñar nuevas funcionalidades.**

- Comenzar con módulos integrados que se puedan activar desde
  **Configuración → Módulos**. Cada emprendedor habilitará los que necesite.
- Mantener separados el código, los datos específicos y las migraciones de cada
  módulo. Esto no exige una base de datos distinta por módulo.
- Definir interfaces de acceso a compras, ventas, catálogo, adjuntos e informes,
  evitando que los módulos opcionales dependan de detalles internos de sus pantallas.
- Prever un registro común de módulos con identificador estable, versión,
  dependencias y puntos de integración en navegación y Configuración.
- Activar o desactivar un módulo debe controlar sus accesos y acciones. Desactivarlo
  no debe borrar datos, adjuntos ni historial, ni impedir usar las funciones básicas.
- Los respaldos deben incluir también los datos de módulos desactivados. Definir
  validaciones de compatibilidad y dependencias antes de habilitar o actualizar.
- Preparar esta separación para incorporar otros módulos futuros sin reestructurar
  toda la aplicación. No asumir que las funciones actuales ya son plugins independientes.
- Los plugins descargables o de terceros quedan como una etapa posterior: requerirán
  contratos de compatibilidad, instalación, permisos y actualizaciones propios.
  No implementar ahora un cargador de plugins ni un catálogo de extensiones.

Antes de construir la infraestructura, concretar sus contratos y ciclo de vida
mediante un diseño técnico y pruebas de activación, desactivación y restauración.
Por ahora se documenta la dirección; no se realiza una refactorización general.

## Garantías: futuro módulo opcional

Solicitud del usuario: 18 de noviembre de 2026. **Aplazado para el final;
no implementar ahora ni asignar a la siguiente beta.**

- Candidato inicial a la arquitectura de módulos opcionales descrita arriba.
- Desactivado de forma predeterminada y activable desde Configuración.
- Seguimiento desde la fecha de compra, con atajos de **3, 6 y 12 meses** y
  un plazo personalizado.
- Propuesta para concretar al retomarlo: vencimiento, tiempo restante, estados
  vigente/próxima a vencer/vencida y búsqueda por producto, proveedor o factura.
- Pendiente aclarar si cubre garantías recibidas del proveedor, garantías ofrecidas
  al cliente o ambas. No asumir resuelta esta distinción.
- Definir también el seguimiento por producto o unidad, las fechas y las reglas
  para compras/ventas corregidas o anuladas antes de implementarlo.

## Asistente inicial: modalidad de compras del negocio

Solicitud del usuario: 23 de octubre de 2026. Pendiente; no implementar en la
etapa actual de inventario ni asignar todavía a una versión concreta.

En una ampliación futura del asistente de primera apertura del programa,
preguntar qué modalidad necesita el emprendedor:

- **Compras e importación:** para negocios que necesitan registrar mercancía,
  transporte internacional, nacionalización, impuestos y demás costos asociados.
- **Compras simples, por ejemplo de insumos:** adaptar el módulo de Compras a
  negocios que no necesitan el proceso de importación.

La selección servirá para adecuar el menú y las opciones de Compras a las
necesidades del negocio. Esta pregunta es adicional a la configuración inicial
del inventario; no sustituye la confirmación de existencias actuales por modelo.

Antes de implementarla, definir el alcance exacto de cada modalidad y cómo
permitir cambiarla posteriormente conservando los datos existentes. No hay una
modalidad predeterminada acordada todavía.

## Costos adicionales propios de cada emprendimiento

- En una versión futura, iniciar la configuración de costos adicionales de compras
  sin conceptos predefinidos de importación. Cada emprendedor creará sus propios
  costos según su actividad (o elegirá una plantilla opcional en el asistente).
- Aplicar esta limpieza únicamente a instalaciones nuevas: conservar conceptos,
  importes y seguimiento de los pedidos existentes. No borrar datos históricos.
- Por ahora se mantienen los conceptos actuales, administrables desde Configuración.

## Beta 2
- Revisar los colores de los botones de toda la aplicación: coherencia entre acciones, diferenciación de compras y ventas, contraste y estados de interacción.

## Importación asistida de facturas electrónicas
Solicitud: 2 de noviembre de 2026. Pendiente.
- Permitir cargar el XML de la factura para proponer cliente/proveedor, identificación, factura, fecha, productos, cantidades, precios e impuestos.
- Mostrar una previsualización editable antes de registrar la operación; no guardar automáticamente ni asumir que una factura ya está pagada.
- Resolver la correspondencia con los códigos existentes del catálogo y detectar facturas duplicadas.
- La copia del XML como adjunto ya está disponible desde el 18 de noviembre de 2026; queda pendiente utilizar su contenido para proponer datos.
- Evaluar después extracción de PDF e imágenes mediante OCR, indicando datos incompletos o inciertos.
- Validar los formatos admitidos con muestras de facturas antes de implementar.

## Método de valoración del inventario configurable

Solicitud del usuario: 6 de noviembre de 2026.

- Primera implementación de costo de ventas: FIFO automático, sin elección manual
  del pedido en la venta. Consumir primero las unidades recibidas más antiguas.
- En una versión posterior, permitir elegir desde Configuración el método de
  valoración. Definir los métodos admitidos y cómo efectuar el cambio conservando
  trazabilidad; no recalcular ni alterar silenciosamente ventas anteriores.
- No añadir el selector en esta primera entrega.

## Tema claro, oscuro y automático

Solicitud del usuario: 18 de noviembre de 2026. **Pendiente para versiones futuras;
no incluir en 0.6.0-beta.2.**

- En Configuración, permitir elegir **Claro**, **Oscuro** o **Según el sistema**.
- Guardar la preferencia y, en modo automático, seguir el tema del sistema operativo.
- Centralizar colores y estilos para que los módulos actuales y futuros respeten
  el tema, incluidos diálogos, tablas, estados, iconos y gráficos.
- Verificar contraste y legibilidad en Debian y Windows. Definir por separado
  el aspecto de impresión/PDF para no trasladar fondos oscuros a los documentos.
