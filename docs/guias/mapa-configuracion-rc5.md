# Nimbo 1.0 RC5 · Mapa de Configuración

La pantalla de un negocio tiene **3 grupos y 15 subpestañas**. Los números siguen el orden de la interfaz. La sangría indica qué opciones se encuentran dentro de cada apartado. Los botones que abren otras ventanas también aparecen en el listado.

| General | Ventas y compras | Dinero y gastos |
| --- | --- | --- |
| 1.1 Mi negocio | 2.1 Ventas | 3.1 Cuentas |
| 1.2 Visualización | 2.2 Costos de compras | 3.2 Formas de pago |
| 1.3 Ingreso rápido | 2.3 IVA | 3.3 Tarjetas |
| 1.4 Copias de seguridad | 2.4 Inventario | 3.4 Categorías de gastos |
| 1.5 Metas mensuales | 2.5 Transportadoras | 3.5 Gastos del mes |

## 1. General

### 1.1 Mi negocio

- **Nombre del emprendimiento** (cambia el nombre que aparece en la barra lateral y en los documentos).
- **Logo del emprendimiento** (permite cargar, cambiar o quitar el logo propio. Al quitarlo vuelve a verse el icono de Nimbo).
- **Personalizar comprobantes** (abre el diseño de los comprobantes de venta, de pago y del estado de cuenta del cliente).
  - **Contacto y mensajes** (reúne los datos compartidos y los mensajes finales).
    - Contacto (muestra el teléfono, correo o dirección en los tres documentos).
    - Comprobantes de venta y pago (añade un mismo mensaje a ambos comprobantes).
    - Estado de cuenta (añade un mensaje independiente, por ejemplo instrucciones para pagar).
  - **Logo y fondo** (controla la identidad visual de los tres documentos).
    - Mostrar el logo de mi negocio (incluye u oculta el logo cargado en Mi negocio).
    - Fondo de cada página (permite elegir sin fondo, marco completo o marca de agua tenue y centrada).
    - Imagen de fondo (permite cargar, cambiar o quitar la imagen).
  - **Página y marcos** (define el formato común de los tres documentos).
    - Tamaño de papel (selecciona Carta, Legal o A4. Carta es el predeterminado).
    - Marco superior y margen (coloca una imagen en el encabezado y reserva espacio sobre el texto).
    - Marco inferior y margen (coloca una imagen en el pie y reserva espacio debajo del texto).
- **Personalizar cotizaciones** (abre un diseño propio para las propuestas comerciales).
  - **Empresa** (usa el nombre de Mi negocio y permite omitir los campos que se dejen vacíos).
    - Cédula / NIT (identifica a quien emite la cotización).
    - CIIU (muestra el código de actividad económica).
    - Persona de contacto (indica a quién puede dirigirse el cliente).
    - Ubicación (muestra la ciudad o dirección del negocio).
    - Teléfono y correo electrónico (indican cómo comunicarse con el negocio).
    - Página web y otro contacto o red social (añaden canales de consulta).
  - **Logo y fondo** (permite mostrar el logo del negocio, cargar uno exclusivo u ocultarlo. Admite imagen de fondo, marco completo o marca de agua).
  - **Página y marcos** (permite elegir Carta, Legal o A4 y configurar las imágenes y márgenes superior e inferior de las cotizaciones).
- **Explorar la papelería de ejemplo** (abre Papel y Punto en una sesión independiente con datos ficticios).

### 1.2 Visualización

- **Información de compras → Mostrar el total comprado en el mes actual** (añade un resumen de mercancía y costos de los pedidos vigentes del mes, aunque se apliquen otros filtros al listado).

### 1.3 Ingreso rápido

- **Filas incompletas → Mostrar los importes conocidos como provisionales** (incluye los pendientes en un apartado separado de los informes de ventas y gastos. Las filas incompletas siempre se pueden guardar y quedan en rojo, fuera de los totales confirmados, el dinero y el inventario).

### 1.4 Copias de seguridad

- **Crear respaldo** (guarda registros, adjuntos, logo y preferencias en un archivo cifrado `.nimbo` en la versión en desarrollo).
- **Verificar copia** (comprueba el respaldo sin sustituir los datos actuales).
- **Restaurar respaldo** (verifica una copia y pide confirmación para sustituir los datos actuales, con un respaldo previo).
- **Respaldos automáticos** (crea una copia al abrir Nimbo, como máximo una vez al día).
  - Elegir carpeta (define dónde guardar las copias automáticas).
  - Abrir carpeta (permite consultar los archivos guardados).
  - Guardar, cambiar u olvidar contraseña (gestiona la credencial de las copias automáticas en el almacén del sistema).
  - Estado del respaldo (informa sobre el resultado de la última operación).

En la demostración se ocultan esta subpestaña y el botón para abrir la propia demo.

### 1.5 Metas mensuales

- **Meta de ventas** (compara las ventas vigentes del mes con el objetivo, incluidos IVA y envío cobrado).
- **Presupuesto de gastos** (compara los gastos registrados, incluso los pendientes, con el límite y avisa si se supera).
- **Meta de utilidad** (compara el resultado de Rentabilidad con la utilidad deseada).

Cada indicador se activa por separado en Inicio. El avance se reinicia cada mes y los importes se conservan hasta que se cambien.

## 2. Ventas y compras

### 2.1 Ventas

- **Datos del cliente** (define qué información se exige al guardar).
  - Exigir cédula o NIT (hace obligatorio el documento en ventas nuevas. Viene desactivado).
  - Exigir factura y correo cuando se aplique retención (pide ambos datos en esas ventas. Viene activado).
- **Gestión de ventas guardadas** (habilita o restringe acciones sobre ventas existentes).
  - Permitir anular (deja sin efecto la venta y conserva su historial).
  - Permitir editar (habilita cambios en los datos, productos, cantidades y precios que admita el estado de la venta).
  - Plazo para editar productos (en **Ventas → Permisos**, elige el cierre del día de la venta, que es la opción predeterminada, 24 horas desde el registro o de 1 a 365 días calendario contando el día de venta).
  - Permitir agregar productos después de un cobro o abono (viene activado y permite añadir accesorios dentro del plazo, conservando lo pagado).
  - Permitir eliminar definitivamente (borra la venta y sus cobros y pagos asociados. Viene desactivado y requiere confirmación).
- **[Campos personalizados](campos-personalizados.md)** (crea, renombra y desactiva datos propios de cada venta).
  - Nombre, tipo, opciones y valor predeterminado (define qué dato se solicita).
  - Visibilidad y obligatoriedad (elige dónde se captura, se consulta y se busca).
  - Comprobante de venta e informe PDF (incluye el dato únicamente en los documentos elegidos).
- **Devoluciones de clientes** (guarda la política vigente en cada venta nueva y conserva las condiciones de las anteriores).
  - Plazo para aceptar (define cuántos días desde la venta se admite la devolución. Empieza en 7 días).
  - Porcentaje a devolver (define qué parte del valor de los productos devueltos se reconoce al cliente. Empieza en 80 %).

### 2.2 Compras

- **[Permisos de edición del pedido](compras.md)** (define hasta cuándo puedes agregar o quitar productos y modificar cantidades).
  - El plazo predeterminado vence al final del día de registro. Puedes elegir 24 horas exactas o de 1 a 365 días calendario.
  - La recepción protege productos y cantidades aunque todavía quede plazo. Las notas, los costos y la guía se pueden completar más adelante.

- **Conceptos** (administra los costos adicionales disponibles al registrar compras).
  - Nuevo concepto y nombre (crea o renombra un costo).
  - Grupo (lo clasifica en «Envío e importación» o «Impuestos y otros»).
  - Disponible en compras nuevas (activa o desactiva el concepto).
  - Quitar concepto (desactiva los usados o predefinidos y elimina los personalizados sin uso).
- **Aplicación por producto** (determina qué conceptos de costo corresponden a cada artículo).
  - Subtipos (aplica todos los conceptos activos o una selección para el subtipo elegido).
  - Excepciones por producto (permite heredar la selección del subtipo o definir una propia).
  - Lista de conceptos (selecciona los costos aplicables. Una lista propia vacía deja el producto sin costos adicionales).

Los cambios se aplican a compras nuevas. En pedidos guardados, **Actualizar conceptos** incorpora los cambios conservando los importes.

### 2.3 IVA

- **Activar IVA al crear una venta** (deja marcado el impuesto al iniciar una venta nueva).
- **Activar IVA al agregar un producto comprado** (propone el impuesto al añadir un producto a una compra).
- **Tarifa inicial de IVA en compras** (define el porcentaje sugerido en compras. Empieza en 19 % y se puede ajustar en cada operación).

### 2.4 Inventario

- **Permitir editar el inventario manualmente** (permite corregir el total de un producto después del conteo físico. Viene desactivado por defecto. Mientras esté activo se muestra una advertencia sobre el costo y el riesgo de duplicar unidades).
- **Ir a Inventario** (vuelve a la lista para ajustar existencias o configurar el mínimo del producto seleccionado).

### 2.5 Transportadoras

- **Crear nueva y nombre** (agrega o renombra una empresa de transporte).
- **Habilitada** (controla si se puede seleccionar. Las ventas anteriores conservan el nombre original).

## 3. Dinero y gastos

### 3.1 Cuentas

- **Crear nueva y nombre** (registra o renombra una cuenta).
- **Tipo de cuenta** (distingue una caja de efectivo de un banco o billetera digital).
- **Predeterminada para este tipo de cuenta** (indica qué cuenta sugerir para ese tipo).
- **Habilitada** (controla si la cuenta está disponible para nuevas operaciones).

### 3.2 Formas de pago

- **Nombre y proveedor** (identifican el medio de pago y, opcionalmente, la plataforma que lo procesa).
- **Comisión %** (define el porcentaje base que cobra el proveedor).
- **Cargo fijo en COP** (añade un importe fijo a la comisión base).
- **Tarifas por monto** (abre la tabla de tramos. La tarifa elegida se aplica al total de la venta con envío).
  - Desde (indica el valor mínimo para aplicar el tramo. Por debajo del primero se usa la tarifa base).
  - Comisión y cargo fijo (definen el porcentaje y el valor fijo del tramo).
  - Agregar o quitar tramo (modifica la lista de tarifas).
- **En venta rápida** (ubica el medio entre las opciones principales o adicionales).
- **Proponer dinero recibido al elegirla** (sugiere marcar el cobro como recibido).
- **Cuentas al cobrar** (permite cualquier cuenta, propone efectivo con opción de cambio o limita el cobro a bancos y billeteras).
- **Habilitada** (muestra u oculta esta forma de pago para operaciones nuevas).

### 3.3 Tarjetas

- **Control de tarjetas de crédito** (activa el seguimiento de la deuda. Al desactivarlo se conservan las deudas y el historial).
- **Nueva tarjeta / Editar tarjeta** (abre los datos de cada tarjeta).
  - Nombre (identifica la tarjeta).
  - Tasa de referencia y unidad (guarda una tasa mensual o efectiva anual orientativa. Los intereses reales se registran con el extracto).
  - Día de corte (indica cuándo cierra el período del extracto).
  - Recordatorio (avisa entre uno y tres días antes del corte o permite desactivar el aviso).
- **Ver deuda e historial** (abre la deuda registrada y el estado de conciliación).
  - Intereses y cargos (registra fecha, intereses, otros cargos y nota. Permite anular un cargo seleccionado).
  - Conciliación e historial (permite definir el período, confirmar la deuda real al cierre y consultar extractos anteriores).

### 3.4 Categorías de gastos

- **Crear nueva y nombre** (crea o renombra categorías para clasificar gastos).
- **Habilitada** (permite desactivar una categoría conservando los gastos anteriores).

### 3.5 Gastos del mes

- **Activar tabla de gastos del mes** (habilita el registro de varios importes al cierre mensual. Los gastos se registran cuando el usuario completa la tabla).
- **Selección de conceptos** (marca qué filas aparecen cada mes. Desmarcar una conserva los meses anteriores).
- **Agregar concepto** (añade un gasto habitual a la lista).
  - Nombre (identifica la fila, por ejemplo «Internet» o «Arriendo»).
  - Categoría o préstamo (clasifica el gasto o vincula una cuota para separar capital e intereses).

## Ajustes relacionados que se hacen fuera de Configuración

- **Dinero → Cuentas → Configurar saldo inicial** (registra la fecha y el saldo de partida. También se abre con doble clic en la cuenta).
- **Inventario → Configurar mínimo** (define el umbral de aviso para el producto seleccionado).
- **Gastos → Préstamos** (crea el préstamo que después puede vincularse a una cuota en Gastos del mes).
- **Ventas → Cotizaciones → Personalizar PDF** (abre el mismo diseño de cotizaciones que Mi negocio).
