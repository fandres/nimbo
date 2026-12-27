# Nimbo

**Tu negocio, de un vistazo.**

Nimbo es una aplicación de escritorio para emprendedores que quieren organizar
sus ventas, compras, inventario y gastos en un solo lugar. Nació para gestionar
un negocio de maquinaria e impresión 3D, con categorías y costos configurables
para adaptarse a otros emprendimientos.

Funciona con datos locales, sin depender de un servicio en la nube. Está escrita
en **Python y Qt / PySide6**, utiliza **SQLite** y su código se distribuye bajo
licencia **MIT**.

> **Nimbo 1.0.0 estable** · [Descargar para Linux, Windows o macOS](https://github.com/fandres/nimbo/releases/tag/v1.0.0) · [Ver cambios desde la RC5](CAMBIOS.md)
>
> Antes de actualizar, crea un respaldo completo y cierra Nimbo. La base de la RC5 pasa del esquema 42 al 50. Las capturas se tomaron durante las pruebas finales con datos ficticios.

![Inicio de Papel y Punto con metas mensuales, ventas de seis meses, gastos, saldo disponible y cobros pendientes](docs/capturas/papeleria/metas.png)

**Prueba Nimbo sin introducir tus datos.** Al abrirlo por primera vez, selecciona **Probar la papelería de ejemplo**. Si ya usas Nimbo, ve a **Configuración → Demostración**. Los cambios que hagas en Papel y Punto se guardan por separado. Puedes reiniciar el ejemplo cuando quieras.

[Ver la bienvenida](docs/capturas/rc4/rc4-welcome0.png) · [Configurar un negocio](docs/capturas/rc4/rc4-welcome1.png) · [Guía de la papelería](docs/demo-papeleria.md)

## Novedades de la versión estable

- **Vende desde una tabla.** Escribe en la primera fila, acepta el precio sugerido con Tab y filtra por cliente, saldo o [campos personalizados](docs/guias/campos-personalizados.md). Puedes pegar filas desde Excel y exportar el resultado.
- **Repite ventas y gastos** con plantillas. Guarda productos sueltos o kits y reconoce cada uno por su foto.
- **Corrige un pedido** antes de recibirlo, añade notas internas y recupera ventas, compras o gastos desde la [papelera](docs/guias/papelera.md). Para deshacer una eliminación, pulsa **Ctrl+Z** en los primeros 30 segundos.
- **Protege el acceso** con una contraseña opcional, bloqueo por inactividad y código de recuperación. Los respaldos completos se guardan cifrados.

![Ventas registradas con fila de ingreso, filtros por columna y saldos de Papel y Punto](docs/capturas/papeleria/hoja-ventas.png)

[Cómo usar la hoja de ventas](docs/guias/hoja-de-ventas.md) · [Cómo ampliar un pedido](docs/guias/compras.md) · [Recorrido completo con capturas](docs/capturas/papeleria/README.md)

## Qué puedes hacer

| Área | Funciones |
| --- | --- |
| **Ventas** | Registrar productos y servicios, clientes, cobros pendientes, comisiones, envíos, IVA y retenciones. Consultar gráficos, filtrar movimientos y adjuntar facturas PDF/XML o imágenes. |
| **Compras** | Registrar mercancía en COP o USD, proveedor y alias, guía de seguimiento y costos adicionales. Distribuir gastos entre modelos y recibir pedidos completos. |
| **Inventario** | Confirmar existencias iniciales, consultar unidades disponibles y en tránsito, y controlar cantidades al vender. Ajustes manuales habilitables desde Configuración. |
| **Catálogo** | Conservar tus códigos, marcas, subtipos y precios recomendados. Editar y activar o desactivar productos y servicios. |
| **Gastos** | Registrar gastos pagados o pendientes, categorías personalizadas y documentos. Consultar distribución por categoría y comparar períodos equivalentes. |
| **Dinero** | Consultar cuentas y movimientos, transferencias y flujo de caja; controlar préstamos y tarjetas separando capital e intereses. |
| **Informes** | Filtrar y exportar PDF de ventas, compras (base, IVA y otros costos), gastos, dinero, retenciones con seguimiento anual de certificados y rentabilidad con valoración FIFO del inventario. |
| **Respaldos** | Crear y restaurar copias completas de la base y los documentos adjuntos. |

Las comisiones y los envíos registrados en las ventas se reflejan en Gastos para
no tener que introducirlos otra vez. Las reglas de costos de compra pueden
configurarse por subtipo, con excepciones por producto.

## Registro de ventas y fotos en cotizaciones

En **Configuración → Ventas → Registro** puedes mostrar u ocultar el formulario
de nueva venta, la tabla **Ventas registradas** y las **Plantillas**. Las tres
opciones vienen activadas. Inicio y el atajo de nueva venta abren la primera
opción activa en ese orden. Si ocultas las tres, se desactiva también ese atajo.
Los movimientos, los datos guardados y las cotizaciones siguen disponibles.

Al agregar productos a una cotización, Nimbo propone la primera foto disponible
del catálogo. Puedes cambiarla o quitarla antes de guardar. La imagen se guarda
con la cotización y aparece en la vista previa y en el PDF.

## Plantillas de ventas y gastos

En **Ventas** o **Gastos**, abre **Plantillas** junto al botón de nueva operación.
El panel sugiere los tres productos o servicios con más unidades vendidas y los
gastos más frecuentes de los últimos 90 días, según el módulo. Cambia **Mostrar**
en cada panel o escribe **0** para ver solo las plantillas que guardaste.

- En **Ventas**, elige un producto en **Crea tu primera plantilla** para empezar
  con el nombre y el precio del catálogo. Si no hay productos o servicios activos,
  Nimbo abre la ficha para agregar uno. Al guardarlo puedes continuar con la plantilla.
- En **Productos**, abre un registro nuevo o existente y pulsa **Cargar foto**.
  Las plantillas usan la primera foto disponible del catálogo según el orden
  de los productos. Puedes elegir una imagen propia para la plantilla y quitarla
  cuando quieras volver a la foto del catálogo.
- La insignia **Kit +2** indica un producto principal y otros dos distintos.
  Si agregas tres unidades del mismo producto, la tarjeta muestra **3 ud.** sin
  la insignia de kit.
- Elige **Crear plantilla** o pulsa **+** junto a una sugerencia. Con **Cargar foto**
  puedes elegir una imagen PNG, JPG o WebP. El lápiz permite cambiarla o quitarla.
- Para reutilizar una operación anterior, haz clic derecho en el movimiento.
  En ventas elige **Editar venta → Guardar como plantilla**. En gastos manuales,
  elige **Guardar como plantilla**.
- Una plantilla de venta admite varios productos, cantidades, precios del catálogo
  o fijos, descuento, IVA, envío, forma de pago y cuenta. En gastos puedes dejar
  el importe en cero si cambia cada vez.

Al elegir una plantilla se abre el formulario con la fecha de hoy. En ventas,
el cliente queda en blanco y el cobro sin marcar. En gastos, revisa el estado
de pago y el valor. Solo se registra la operación al guardar el formulario.
Las fotos se guardan con el negocio y se incluyen en las copias de seguridad.

![Sugerencias de la papelería y plantillas de kits escolares, dibujo y papel](docs/capturas/papeleria/plantillas.png)

## Atajos de teclado

Desde cualquier módulo, pulsa **F9** para abrir una nueva venta, **F8** para
un gasto, **F7** para una compra o **F6** para una cotización. El formulario
se abre sin guardar datos. En algunos portátiles también debes pulsar **Fn**.

Pasa el cursor sobre el botón para consultar la tecla asignada. En
**Configuración → Sistema → Atajos de teclado** puedes elegir una tecla
entre F2 y F12 o seleccionar **Sin atajo**. Pulsa **Guardar atajos** para
aplicar los cambios en este equipo. Para volver a la distribución original,
pulsa **Restablecer predeterminados** y guarda.

[Ver el menú lateral y los atajos configurables](docs/capturas/papeleria/atajos.png)

## Novedades de la RC5

- Prepara [cotizaciones](docs/guias/cotizaciones.md) y conviértelas en ventas pendientes, con abono o con pago completo.
- Aplica [descuentos comerciales](docs/guias/descuentos.md) en pesos o por porcentaje.
- Personaliza tus comprobantes y estados de cuenta. Revisa la vista previa antes de guardar el PDF.
- Define [metas mensuales](docs/guias/metas-mensuales.md) de ventas y utilidad y un presupuesto de gastos. Consulta el avance en Inicio.

[Notas de la RC5](docs/releases/1.0.0-rc.5.md) · [Guía de cartera e inventario](docs/guias/cartera-y-reposicion.md)

## Instalar Nimbo 1.0.0

Los paquetes se identifican por sistema y arquitectura. Consulta los archivos disponibles en [GitHub Releases](https://github.com/fandres/nimbo/releases) y verifica su SHA-256.

| Sistema | Archivo |
| --- | --- |
| Debian 13 · Intel/AMD de 64 bits | [Nimbo-1.0.0-linux-x86_64.AppImage](https://github.com/fandres/nimbo/releases/download/v1.0.0/Nimbo-1.0.0-linux-x86_64.AppImage) |
| Windows 11 · Intel/AMD de 64 bits | [Nimbo-1.0.0-windows-x86_64.zip](https://github.com/fandres/nimbo/releases/download/v1.0.0/Nimbo-1.0.0-windows-x86_64.zip) |
| macOS · Apple Silicon | [Nimbo-1.0.0-macos-arm64.dmg](https://github.com/fandres/nimbo/releases/download/v1.0.0/Nimbo-1.0.0-macos-arm64.dmg) |
| macOS · Intel | [Nimbo-1.0.0-macos-x86_64.dmg](https://github.com/fandres/nimbo/releases/download/v1.0.0/Nimbo-1.0.0-macos-x86_64.dmg) |
| Fuentes y licencias de dependencias | [Nimbo-1.0.0-sources.zip](https://github.com/fandres/nimbo/releases/download/v1.0.0/Nimbo-1.0.0-sources.zip) |

### Linux

Da permiso de ejecución al AppImage y ábrelo desde el administrador de archivos.
También puedes ejecutarlo desde una terminal:

```bash
chmod +x Nimbo-1.0.0-linux-x86_64.AppImage
./Nimbo-1.0.0-linux-x86_64.AppImage
```

Si el sistema no puede montar el AppImage:

```bash
./Nimbo-1.0.0-linux-x86_64.AppImage --appimage-extract-and-run
```

El paquete se construye en Debian 13. Otras distribuciones Linux necesitan su
propia comprobación; no se garantiza compatibilidad con Debian 12.

### Windows

Extrae **todo el ZIP** en una carpeta y abre `Nimbo.exe`. Conserva la carpeta
`_internal` junto al ejecutable. No necesitas instalar Python.

El ejecutable aún no tiene firma digital. La prueba manual en Windows 11 sigue
pendiente. Consulta la [guía de comprobación](docs/releases/PRUEBA-WINDOWS11.txt).

### macOS

Elige el DMG de tu arquitectura y arrastra Nimbo a Aplicaciones. La firma es
ad-hoc: no tiene Developer ID ni notarización de Apple. Gatekeeper puede impedir
su apertura. No desactives la seguridad global del equipo. Validación manual
pendiente en equipos reales.

## Un recorrido por Nimbo

### Ventas y cobros

En diciembre, Papel y Punto vendió $1.135.200. El informe muestra cuánto recibió
y qué facturas suman los $30.000 que faltan por cobrar.

![Informe de ventas de diciembre con los importes recibidos y por cobrar](docs/capturas/papeleria/informe-ventas.png)

### Catálogo propio

Conserva los códigos que ya usas en tu plataforma de facturación, incluidos los
ceros iniciales. Organiza productos por marca y subtipo. El precio recomendado
sirve de referencia: cada venta conserva su precio real.

![Catálogo de Nimbo con productos de demostración](docs/capturas/papeleria/catalogo.png)

### Entiende tus gastos

El resumen muestra dónde se concentra el gasto, la comparación con un período
equivalente y los últimos cuatro movimientos. La pestaña Movimientos permite
consultar el detalle; Préstamos separa el capital de los intereses.

![Resumen de gastos de Nimbo con datos ficticios](docs/capturas/papeleria/gastos.png)

### Inventario y rentabilidad

Las compras recibidas y las ventas alimentan las existencias. El informe de
rentabilidad distingue el costo de la mercancía, el margen y los demás gastos.
La demostración incluye meses de mayor y menor actividad; no presupone ganancias.

![Inventario de la papelería después de seis meses](docs/capturas/papeleria/inventario.png)

![Rentabilidad de diciembre con margen y resultado después de gastos](docs/capturas/papeleria/rentabilidad.png)

El video de demostración se preparará más adelante.

## Primeros pasos

1. Configura las cuentas, formas de pago, categorías y costos que utiliza tu negocio. En Dinero → Cuentas, haz doble clic sobre cada cuenta para indicar su saldo inicial (puede ser cero).
2. Agrega tu catálogo de productos y servicios.
3. Confirma las existencias actuales desde Inventario. Hasta configurar el control,
   las ventas no descuentan existencias.
4. Registra compras y confirma su recepción; después registra ventas y cobros.
5. Consulta gastos, flujo de caja e informes. Guarda respaldos periódicos.

Nimbo conserva referencias de facturas electrónicas, pero **no las emite** ni se
conecta a la DIAN. La lectura automática de facturas y XML sigue pendiente.

## Datos, respaldos y actualizaciones

Los datos se guardan en el equipo del usuario, fuera del AppImage o del ZIP.
En Linux, la ubicación habitual es
`~/.local/share/Fandres/MiNegocio/` (puede variar con `XDG_DATA_HOME`). En Windows
se utiliza la carpeta de datos que Qt asigna a `Fandres/MiNegocio`.

El nombre interno `MiNegocio` se mantiene para conservar los datos de versiones
anteriores. Los adjuntos son **copias** organizadas por año y mes junto a la base.

Antes de actualizar, crea un respaldo completo. No abras una versión antigua
sobre una base que ya haya sido migrada. La aplicación impide abrir dos instancias
sobre la misma base local.

En Nimbo 1.0.0, los respaldos completos se guardan cifrados en
archivos `.nimbo`. Conserva la contraseña fuera del equipo. **Verificar copia**
permite comprobar el archivo sin restaurarlo. Los ZIP anteriores siguen siendo
compatibles con la restauración.

- [Guía de copias de seguridad y restauración](docs/guias/copias-de-seguridad.md)
- [Guía de informes](docs/guias/informes.md)
- [Alcance y validación de la primera beta](docs/releases/primera-beta.md)

### Contraseña y bloqueo de pantalla

![Configuración de seguridad con buscador, menú lateral y opciones de bloqueo](docs/capturas/papeleria/seguridad.png)

En **Configuración → Sistema → Seguridad**, elige **Activar contraseña**. Puedes usar un PIN o una contraseña de 4 a 256 caracteres. El aviso rojo (4 o 5) y el naranja (6 o 7) te permiten continuar. Recomendamos una frase única de 12 caracteres o más. Guarda el código de recuperación en un lugar seguro fuera
del equipo y confirma que lo guardaste. Si lo exportas a un archivo de texto,
cualquiera que pueda leerlo podrá restablecer tu contraseña.

- La contraseña y el bloqueo automático vienen desactivados. Con la contraseña
  activa puedes bloquear Nimbo con **Ctrl+L** o **Bloquear ahora**.
- Activa **Bloquear por inactividad** y elige entre 1 y 1440 minutos. La opción
  propone 15 minutos. Los formularios quedan abiertos al bloquear la sesión.
- La pantalla muestra el nombre y el logo del negocio. **Cargar imagen** permite
  elegir otra foto solo para esta pantalla. **Usar logo** restablece la original.
- Si olvidas la contraseña, elige **Olvidé mi contraseña**, introduce el código y
  define una nueva. Al confirmar, el código anterior caduca. Guarda el nuevo.
  Si pierdes el código y recuerdas la contraseña, usa **Renovar código**.

El bloqueo protege el acceso desde Nimbo en este equipo. Quien tenga acceso
directo a los archivos de tu cuenta del sistema podría leer la base SQLite y
los adjuntos, que siguen sin cifrar. La protección de inicio se configura por
equipo y queda fuera de las copias. Para restaurar un archivo `.nimbo` necesitas
la contraseña independiente del respaldo.

## Estado y próximos pasos

La validación manual en equipos reales sigue pendiente.

La rentabilidad depende de la trazabilidad del costo: las existencias sin costo
conocido no se consideran gratuitas y los costos incompletos se identifican como
provisionales. El informe es una herramienta de gestión, no una liquidación fiscal.

Entre los pendientes están el cifrado de la base local, los códigos de barras
y la lectura asistida de facturas electrónicas.
Consulta las [notas de futuras versiones](docs/releases/futuras-versiones.md).

## Ejecutar desde el código fuente

Para ejecutar Nimbo desde las fuentes necesitas Python 3.11 o posterior. Desde la carpeta del proyecto, ejecuta

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
nimbo
```

En Windows, usa `python` para crear el entorno y
`.venv\Scripts\activate` para activarlo desde una terminal CMD.

Para ejecutar las pruebas en Linux sin escritorio:

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q
```

Las recetas de empaquetado usan Python 3.13 y las versiones fijadas en
[`packaging/requirements.txt`](packaging/requirements.txt). Consulta la
[guía de construcción](docs/releases/nimbo-alpha.md); sus antecedentes de alfas
se conservan como documentación histórica.

## Reportar problemas y colaborar

Al reportar un problema, incluye la versión, sistema operativo, escala de pantalla,
pasos para reproducirlo, resultado esperado y resultado observado. Utiliza datos
ficticios y oculta información personal en capturas. **No publiques tu base de
datos, facturas ni respaldos.**

Las sugerencias de emprendedores que prueben la aplicación ayudarán a orientar
las siguientes versiones.

## Licencia

Nimbo: [MIT](LICENSE), © 2026 **fandres**.

Qt, PySide6, Shiboken y las demás dependencias conservan sus licencias propias.
Los paquetes incluyen los avisos correspondientes y permiten sustituir las
bibliotecas según las instrucciones de distribución.

- [Avisos de terceros](docs/releases/THIRD-PARTY-NOTICES.txt)
- [Sustitución de bibliotecas](docs/releases/REEMPLAZAR-BIBLIOTECAS.txt)

Si compartes los binarios, conserva sus avisos y acompáñalos con el archivo de
fuentes de la misma versión.
