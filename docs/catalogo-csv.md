# Importación y exportación del catálogo

Disponible en Productos: **Importar CSV**, **Exportar catálogo** y **Descargar plantilla**.
Esta entrega usa CSV UTF-8, compatible con Excel y LibreOffice, no archivos XLSX.

## Plantilla

Columnas, en este orden:

`codigo;nombre;tipo;precio_cop;activo;marca;subtipo`

- Código: texto obligatorio y único. Se compara exactamente con el catálogo,
  incluidas mayúsculas y ceros iniciales. En Excel/LibreOffice importe la columna
  como **Texto** para conservar códigos como `001`.
- Nombre: obligatorio.
- Tipo: Producto o Servicio.
- Precio COP: mayor o igual a cero, sin separadores de miles, hasta dos decimales.
  Ejemplos: `8000`, `8000,50` o `8000.50`.
- Activo: Sí o No (también 1/0).
- Marca y subtipo: opcionales; se crean las opciones nuevas de clasificación.

La exportación usa punto y coma y UTF-8 con BOM. Se admiten también archivos con
coma o tabulador como delimitador, manteniendo las siete columnas. Los textos
que podrían interpretarse como fórmulas se protegen con un apóstrofo; Nimbo lo
retira al volver a importar su exportación.

## Flujo

1. Descargar plantilla vacía o exportar el catálogo completo, incluidos inactivos.
   La exportación no aplica los filtros de la pantalla y pide confirmación.
2. Completar el archivo y guardarlo como CSV UTF-8.
3. Importar y elegir crear nuevos, actualizar existentes o ambas acciones.
4. Revisar fila, acción y resultado. Los duplicados dentro del archivo y datos
   inválidos aparecen en rojo. Corregir el archivo y volver a leerlo.
5. Confirmar el resumen. Si hay errores no se guarda ninguna fila.

Las actualizaciones sustituyen nombre, tipo, precio recomendado, estado, marca y
subtipo, incluidos campos vacíos. No cambian códigos ni eliminan registros.
Los registros idénticos y los excluidos por el modo elegido se omiten.

No se importan existencias, saldos ni documentos. Se conservan los datos históricos
de ventas y compras. No se permite cambiar producto/servicio si el registro tiene
movimientos de inventario. El guardado usa una sola transacción y vuelve a validar;
si el catálogo cambió después de la vista previa se requiere volver a revisarla.

Límites: 10 MB y 10.000 filas por archivo. No se generó una nueva versión empaquetada.
