# Papel y Punto: demostración y guion de pruebas

Todos los nombres, precios y operaciones son ficticios. Los precios son ejemplos,
no cotizaciones. Esta demostración local para Linux utiliza el código actual.

## Abrir y reiniciar

Desde la carpeta del proyecto:

```bash
./abrir-demo.sh
./abrir-demo.sh --reiniciar
```

La primera orden continúa la sesión. La segunda crea otra base completa y conserva
la anterior. Para crearla sin abrir la ventana: `./abrir-demo.sh --preparar`.
Los datos y ajustes se guardan en `build/demo-papeleria/session-…/`;
`current.txt` identifica la sesión actual. El negocio real sigue abriéndose con
`./abrir.sh`. No importe esta demostración sobre la base real.

## Contenido inicial

- Ocho productos: cuaderno $8.000, bolígrafo $1.500, lápiz $1.000, borrador $800,
  colores $12.000, carpeta $3.000, resma $24.000 y pegante $4.000.
- Dos servicios: impresión blanco y negro $300 y anillado $6.000.
- Dos proveedores y cuatro clientes ficticios, con correos `example.test`.
- Seis meses hasta el mes actual, 174 ventas, seis compras recibidas y pagadas.
- Inventario controlado; los servicios no descuentan existencias.
- Saldo inicial de banco $8.000.000 y caja $500.000. Las compras, los cobros y
  los gastos pagados modifican esos saldos.
- Treinta y seis gastos: arriendo, internet, energía y agua, publicidad, transporte
  y materiales. Publicidad ($35.000) y materiales ($75.000) pendientes en el último mes.
- Dos ventas pendientes de cobro y un gasto incompleto de bolsas por $18.000.
- Sin IVA, retenciones ni comisiones para mantener sencillo el primer video.
  Las funciones siguen disponibles para pruebas posteriores.

El volumen de ventas sube y baja entre meses. Las compras de reposición también
varían. El último mes tiene ventas de mercancía con costo FIFO trazable; los meses
anteriores incluyen servicios sin costo directo registrado, que el informe señala
como incompletos. Los gastos pueden superar el margen: no se simula éxito constante.

Las fechas se calculan al crear la sesión. Reiníciela antes de grabar en otro mes.
La impresión se ofrece como servicio; no consume papel automáticamente.

## Video sugerido: un día administrando mi papelería (5–7 minutos)

1. **Inicio (45 s).** “Esta es Papel y Punto, una papelería ficticia”. Mostrar
   ventas, gastos, dinero, pendientes y gráfica. Explicar que saldo no es utilidad.
2. **Catálogo y compra (60 s).** Mostrar productos y servicios. Comprar diez
   cuadernos a $4.500: total $45.000. Recibir la compra y comprobar diez unidades
   adicionales. Registrar el pago desde Dinero si se quiere mostrar la salida.
3. **Nueva venta (60 s).** Ana compra dos cuadernos y tres bolígrafos: $20.500.
   Cobrar en efectivo. Verificar inventario: −2 cuadernos y −3 bolígrafos;
   caja: +$20.500. Mostrar el detalle de la venta.
4. **Cobro pendiente (45 s).** Abrir una venta pendiente desde Inicio, confirmar
   fecha y cuenta. El saldo aumenta y la venta desaparece de pendientes.
5. **Ingreso rápido de gastos (60 s).** Agregar transporte $12.000 y bolsas
   $18.000. Dejar una fila incompleta, guardarla y mostrar la advertencia roja.
   Completarla después; comprobar que se registra una sola vez.
6. **Informes y respaldo (60 s).** Filtrar el mes, mostrar vista previa y exportar
   PDF. Crear una copia de seguridad de la demostración.

## Lista de verificación manual

- Abrir demo y negocio real por separado; comprobar rótulo DEMOSTRACIÓN.
- Cambiar un ajuste en la demo y comprobar que no cambia el negocio real.
- Verificar los cambios de cantidades y saldo de los pasos 2–5.
- Confirmar que los gastos incompletos no mueven dinero.
- Cerrar y volver a abrir: conservar lo ingresado.
- Reiniciar: recuperar los datos iniciales en una nueva carpeta.
- Restaurar un respaldo solo dentro de la demostración.

Pruebas automatizadas: `tests/test_demo.py` comprueba integridad, existencias,
saldo positivo, pendientes, protección contra sobrescritura, reinicio y fechas
al comenzar un año. El video todavía debe grabarse; este documento es el guion.

## Capturas reproducibles

Ejecutar `.venv/bin/python packaging/capture_demo.py` genera nueve PNG en
`docs/capturas/papeleria/`, desde widgets reales de Qt y una base temporal nueva.
No abre ni lee la base real y no modifica la sesión interactiva de demostración.
El archivo `datos.json` identifica fecha, volumen y resolución de las capturas.
