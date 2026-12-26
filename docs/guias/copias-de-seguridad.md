# Copias de seguridad de Nimbo

En la versión en desarrollo, abre **Configuración → Copias de seguridad**. Si usas una versión que aún genera ZIP, conserva esos archivos. Podrás restaurarlos en la versión con cifrado.

## Crear un respaldo

1. Pulsa **Crear respaldo**. Elige un nombre nuevo y una carpeta, preferiblemente en otra unidad.
2. Escribe y confirma una contraseña de al menos 12 caracteres. Usa una frase larga y única. Guárdala en un gestor de contraseñas al que puedas acceder si pierdes este equipo.
3. Espera el mensaje de verificación. El archivo termina en `.nimbo`. Nimbo lo vuelve a leer y comprobar antes de publicarlo en la carpeta elegida.

**Sin la contraseña no podrás recuperar la copia.** Nimbo no guarda la contraseña de las copias manuales. Renombrar un ZIP antiguo no lo cifra. Para proteger tu información actual, crea un respaldo nuevo.

La copia contiene una instantánea de la base de datos, la carpeta Documentos con su historial, el logo y las preferencias portables del negocio. Si falta un adjunto vigente, Nimbo indica cuál falta y detiene la creación. No incluye otros respaldos ni las credenciales del equipo.

## Verificar sin restaurar

Pulsa **Verificar copia**, selecciona el archivo y escribe su contraseña. Verás la fecha, la versión y la cantidad de documentos si la comprobación tiene éxito. Esta operación conserva los datos actuales. También puedes comprobar un respaldo en otro equipo con una versión compatible de Nimbo.

Si falla la verificación, revisa la contraseña y el archivo seleccionado. Si vuelve a fallar, prueba otra copia. Conserva los originales.

## Copia diaria

Elige una carpeta y activa **Crear un respaldo al abrir Nimbo, como máximo una vez al día**. La opción viene desactivada. Una copia manual correcta también cuenta para ese día. Nimbo conserva los respaldos anteriores.

- **Guardar contraseña en este equipo** permite hacer la copia automática sin escribir la contraseña cada día. Nimbo usa el almacén del sistema (Secret Service en Linux, Llavero en macOS o el Administrador de credenciales de Windows). Conserva una copia independiente de la contraseña.
- Si no guardas la contraseña o el almacén no está disponible, Nimbo te pide una para la copia de ese día. Si cancelas, el respaldo queda pendiente. Puedes seguir trabajando y volver a intentarlo en el próximo inicio o crear una copia manual.
- **Cambiar contraseña** afecta solo a los próximos respaldos automáticos. **Olvidar contraseña** elimina la credencial del almacén del sistema. Desactivar la programación conserva la credencial. Cada archivo anterior sigue necesitando su contraseña original.

## Restaurar el negocio

1. Guarda o descarta las ediciones pendientes y cierra los formularios. Pulsa **Restaurar respaldo** o usa **Restaurar una copia de seguridad** en la bienvenida.
2. Selecciona el archivo. Para un `.nimbo`, escribe su contraseña. Para un ZIP antiguo, comprueba que provenga de una fuente de confianza. Esos ZIP permiten comprobar daños, pero alguien podría modificar sus datos y recalcular las sumas de verificación.
3. Revisa los datos de la copia verificada antes de confirmar. **La restauración sustituye todo el negocio**. Las preferencias de respaldo del equipo se conservan.
4. Elige y confirma una contraseña para proteger la copia del estado actual que Nimbo guardará en **Respaldos**, dentro de la carpeta local de datos. Si cancelas o si esta copia falla, se conserva el negocio actual.
5. Si restauraste desde Configuración, vuelve a abrir Nimbo. Desde la bienvenida, el asistente continúa con el negocio restaurado.

Nimbo vuelve a verificar el archivo confirmado, prepara las migraciones en una carpeta temporal y comprueba los archivos antes de sustituir los datos. Una operación interrumpida antes de completarse se revierte al siguiente inicio.

## Alcance del cifrado

El formato `.nimbo` v1 usa AES-256-GCM y deriva la clave con Argon2id (64 MiB, 3 pasadas, 4 vías). Cada archivo usa una sal y un valor de inicio aleatorios nuevos. Se verifica la autenticidad antes de abrir el ZIP interno. Después se validan las rutas, tamaños, sumas SHA-256, adjuntos, estructura, integridad y relaciones de SQLite. Se admiten hasta 100 000 archivos, 2 GiB por archivo y 8 GiB en total sin comprimir.

El cifrado protege los respaldos completos nuevos. La base de trabajo, los documentos locales, los temporales de procesamiento y las instantáneas internas `.backup-…` de las migraciones quedan fuera de este alcance. Mantén espacio libre para preparar y comprobar la copia y protege el acceso al equipo.
