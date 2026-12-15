# Nimbo

**Tu negocio, de un vistazo.**

Nimbo es una aplicación de escritorio para emprendedores que quieren organizar
sus ventas, compras, inventario y gastos en un solo lugar. Nació para gestionar
un negocio de maquinaria e impresión 3D, con categorías y costos configurables
para adaptarse a otros emprendimientos.

Funciona con datos locales, sin depender de un servicio en la nube. Está escrita
en **Python y Qt / PySide6**, utiliza **SQLite** y su código se distribuye bajo
licencia **MIT**.

> **[Descargar Nimbo 1.0.0-rc.5](https://github.com/fandres/nimbo/releases/tag/v1.0.0-rc.5)** · Versión preliminar para pruebas.
>
> Antes de actualizar, crea una copia de seguridad completa y cierra Nimbo. La RC5 actualiza la base de datos al esquema 42.

![Inicio de Papel y Punto con metas mensuales, ventas de seis meses, gastos, saldo disponible y cobros pendientes](docs/capturas/papeleria/metas.png)

**Prueba Nimbo sin introducir tus datos.** Al abrirlo por primera vez, selecciona **Probar la papelería de ejemplo**. Si ya usas Nimbo, ve a **Configuración → General → Mi negocio**. Los cambios que hagas en Papel y Punto se guardan por separado. Puedes reiniciar el ejemplo cuando quieras.

[Ver la bienvenida](docs/capturas/rc4/rc4-welcome0.png) · [Configurar un negocio](docs/capturas/rc4/rc4-welcome1.png) · [Guía de la papelería](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/demo-papeleria.md)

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

## Novedades de la RC5

- Prepara [cotizaciones](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/guias/cotizaciones.md) y conviértelas en ventas pendientes, con abono o con pago completo.
- Aplica [descuentos comerciales](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/guias/descuentos.md) en pesos o por porcentaje.
- Personaliza tus comprobantes y estados de cuenta. Revisa la vista previa antes de guardar el PDF.
- Define [metas mensuales](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/guias/metas-mensuales.md) de ventas y utilidad y un presupuesto de gastos. Consulta el avance en Inicio.

[Notas de la RC5](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/releases/1.0.0-rc.5.md) · [Guía de cartera e inventario](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/guias/cartera-y-reposicion.md)

## Instalar la RC5

Los paquetes se identifican por sistema y arquitectura. Consulta los archivos disponibles en [GitHub Releases](https://github.com/fandres/nimbo/releases) y verifica su SHA-256.

| Sistema | Archivo |
| --- | --- |
| Debian 13 · Intel/AMD de 64 bits | `Nimbo-1.0.0-rc.5-linux-x86_64.AppImage` |
| Windows 11 · Intel/AMD de 64 bits | `Nimbo-1.0.0-rc.5-windows-x86_64.zip` |
| macOS · Apple Silicon | `Nimbo-1.0.0-rc.5-macos-arm64.dmg` |
| macOS · Intel | `Nimbo-1.0.0-rc.5-macos-x86_64.dmg` |
| Fuentes y licencias de dependencias | `Nimbo-1.0.0-rc.5-sources.zip` |

### Linux

Da permiso de ejecución al AppImage y ábrelo desde el administrador de archivos.
También puedes ejecutarlo desde una terminal:

```bash
chmod +x Nimbo-1.0.0-rc.5-linux-x86_64.AppImage
./Nimbo-1.0.0-rc.5-linux-x86_64.AppImage
```

Si el sistema no puede montar el AppImage:

```bash
./Nimbo-1.0.0-rc.5-linux-x86_64.AppImage --appimage-extract-and-run
```

El paquete se construye en Debian 13. Otras distribuciones Linux necesitan su
propia comprobación; no se garantiza compatibilidad con Debian 12.

### Windows

Extrae **todo el ZIP** en una carpeta y abre `Nimbo.exe`. Conserva la carpeta
`_internal` junto al ejecutable. No necesitas instalar Python.

El ejecutable aún no tiene firma digital. La prueba manual en Windows 11 sigue
pendiente. Consulta la [guía de comprobación](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/releases/PRUEBA-WINDOWS11.txt).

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

- [Guía de copias de seguridad y restauración](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/guias/copias-de-seguridad.md)
- [Guía de informes](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/guias/informes.md)
- [Alcance y validación de la primera beta](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/releases/primera-beta.md)

## Estado y próximos pasos

La RC5 está destinada a pruebas. La validación manual en equipos reales sigue pendiente.

La rentabilidad depende de la trazabilidad del costo: las existencias sin costo
conocido no se consideran gratuitas y los costos incompletos se identifican como
provisionales. El informe es una herramienta de gestión, no una liquidación fiscal.

Entre los pendientes están la contraseña opcional de acceso, códigos de barras,
lectura asistida de facturas electrónicas.
Consulta las [notas de futuras versiones](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/releases/futuras-versiones.md).

## Ejecutar desde el código fuente

Descarga el [código de la RC5](https://github.com/fandres/nimbo/tree/v1.0.0-rc.5) y usa Python 3.11 o posterior. Desde la carpeta del proyecto, ejecuta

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
[`packaging/requirements.txt`](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/packaging/requirements.txt). Consulta la
[guía de construcción](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/releases/nimbo-alpha.md); sus antecedentes de alfas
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

- [Avisos de terceros](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/releases/THIRD-PARTY-NOTICES.txt)
- [Sustitución de bibliotecas](https://github.com/fandres/nimbo/blob/v1.0.0-rc.5/docs/releases/REEMPLAZAR-BIBLIOTECAS.txt)

Si compartes los binarios, conserva sus avisos y acompáñalos con el archivo de
fuentes de la misma versión.
