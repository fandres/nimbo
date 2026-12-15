# Cotizaciones

En **Ventas → Cotizaciones** puedes preparar propuestas sin registrar ventas, reservar existencias ni mover dinero. La búsqueda y los filtros de esta pestaña son independientes de Movimientos.

## Personalizar el PDF

Abre **Ventas → Cotizaciones → Personalizar PDF** o **Configuración → General → Mi negocio → Personalizar cotizaciones**.

- En **Empresa** puedes indicar NIT o cédula, CIIU, persona de contacto, ubicación, teléfono, correo, página web y otra vía de contacto. El nombre se toma de **Mi negocio**. Deja en blanco los datos que quieras omitir.
- En **Logo y fondo** puedes mostrar el logo del negocio, subir uno exclusivo para cotizaciones u ocultarlo. Si tu marco ya incluye el logo, desmarca **Mostrar logo en las cotizaciones**.
- En **Página y marcos** elige el tamaño de papel. **Carta** (8,5 × 11 pulgadas) es el predeterminado. También puedes elegir **Legal** (8,5 × 14 pulgadas) o **A4** (210 × 297 mm). Nimbo recuerda tu elección para la vista previa y la exportación.
- Usa **Cargar marco superior** y **Cargar marco inferior** para añadir un encabezado, un pie o ambos. Las imágenes horizontales en PNG, JPG o WebP se repiten en cada página sin deformarse. Ajusta cada margen en milímetros para reservar espacio. Puedes quitar un marco sin cambiar el otro.
- Puedes combinar los marcos con el logo y el fondo. Elige **Marca de agua** para centrar una imagen tenue o **Marco de página completa** para una imagen vertical del tamaño de la hoja con el centro libre. Si tu diseño anterior estaba preparado para A4, selecciona ese tamaño en **Página y marcos**. **Sin fondo** conserva la imagen para volver a activarla.

Pulsa **Guardar cambios**. El diseño se usa en las siguientes exportaciones, incluso al volver a exportar una cotización anterior. Los PDF que ya guardaste se mantienen intactos. Las imágenes admitidas son PNG, JPG y WebP.

## Preparar una propuesta

1. Pulsa **+ Nueva cotización** o usa **Ctrl+N** desde la pestaña Cotizaciones.
2. Busca un cliente en Contactos o escribe su nombre. Puedes completar documento, correo y teléfono. La ciudad y dirección que indiques aquí son específicas de la propuesta.
3. Agrega productos o servicios y ajusta cantidades, precios e IVA. Si corresponde, pulsa **+ Agregar descuento** para aplicar un [descuento general](descuentos.md) en porcentaje o pesos. Si incluyes envío, separa el valor que cobras del costo interno.
4. Elige la vigencia. Nimbo propone 15 días. Puedes cambiar la fecha o desmarcar **Válida hasta** para dejarla sin límite.
5. Puedes cargar una foto del producto por cotización. Se imprime junto a los datos del cliente.
6. Usa **Observaciones** para las condiciones de entrega e **Información adicional** para requisitos, garantía u otros detalles. Si completas ambos campos, se muestran en dos columnas. Si completas uno, ocupa todo el ancho.
7. Pulsa **Vista previa** para revisar lo que has escrito. Puedes cambiar la ampliación y recorrer todas las páginas. **Volver a editar** conserva los datos del formulario. Una propuesta nueva se muestra como borrador y recibe su número al guardarla.
8. **Exportar PDF al guardar** está marcada por defecto al crear o editar una cotización. Si solo quieres registrar los cambios, desmárcala. Al exportar, revisa la versión numerada y pulsa **Guardar PDF…** para elegir dónde guardarla. Si cierras esta vista, la cotización sigue registrada en Nimbo.

En la columna **Acciones** puedes pulsar **Editar** para modificar una propuesta vigente o vencida. En las cotizaciones convertidas aparece **Ver venta** en su lugar. **Exportar PDF** sigue disponible en los tres estados.

También puedes hacer clic derecho en una fila o pulsar **Mayús + F10** con la fila seleccionada. El menú reúne **Editar**, **Exportar PDF**, **Convertir en venta** y **Ver venta**. Las opciones que aparecen en gris están desactivadas. La conversión usa la forma de pago y la cuenta elegidas en el panel inferior.

El PDF incluye el nombre y los datos de contacto configurados del negocio, el logo si está activado, la vigencia, el detalle y el total. El costo interno del envío queda fuera. El mensaje final de los comprobantes se reserva para ventas y pagos.

## Convertir una cotización en venta

Selecciona una cotización vigente y elige el **Cobro inicial** en el panel inferior.

- **Pendiente de cobro** es la opción predeterminada. Todo el importe queda por cobrar.
- **Abono** permite escribir cuánto recibiste en pesos y ver el saldo restante. El abono debe ser mayor que cero y menor que el total cotizado.
- **Pago completo** registra el total cotizado y deja el saldo en cero.

Revisa la forma de pago y la cuenta de destino. Pulsa **Convertir en venta** en el panel o con clic derecho sobre la misma fila. Al seleccionar otra cotización, el cobro vuelve a **Pendiente de cobro**.

La venta y el cobro inicial se registran con fecha de hoy. Si controlas inventario, en ese momento se comprueban y descuentan las unidades. La vigencia de la cotización es independiente del plazo de pago de la venta.

Pulsa **Ver venta** para abrir el detalle. Desde Ventas también puedes registrar un abono o confirmar el cobro cuando recibas el dinero.

- **Vigente**. Puedes editarla hasta convertirla. La fecha límite se incluye en la vigencia.
- **Vencida**. Revisa los precios y actualiza la vigencia antes de convertirla.
- **Convertida**. Conserva el número de venta y el PDF de la propuesta. La conversión queda bloqueada incluso si después anulas o eliminas la venta.

Si faltan unidades o algún producto se desactivó, la conversión se cancela y la cotización sigue disponible. Si activaste el requisito de identificación en Ventas, agrega la cédula o NIT antes de convertirla.

## Actualización

La primera apertura actualiza la base al esquema 42 y crea una copia previa si ya existían datos. Se conservan las propuestas y los datos del diseño anterior. El tamaño de papel, los marcos, el resto del diseño y las fotos de los productos se incluyen en la copia de la base. Antes de probarla con tu negocio, guarda un respaldo completo. Para volver a la RC4 utiliza el respaldo anterior.
