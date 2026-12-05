# Inventario mínimo y 0.7.0-rc.2

Usuario autorizó desarrollar la recomendación de inventario mínimo y publicar la nueva candidata con novedades y correcciones acumuladas. Abonos/vencimientos no se incluyen en esta entrega.

Enfoque: umbral opcional por producto, configurable desde Inventario al seleccionar una fila. Sin umbral por defecto; cero válido avisa solamente al agotarse. Alertas para productos activos, inventario iniciado y disponible <= mínimo. El tránsito se muestra pero no sustituye existencias disponibles. No genera compras ni cambia stock/dinero. Alternativa global descartada porque distintos productos requieren mínimos diferentes; predicción de demanda queda fuera.

Inventario: columnas mínimo/estado, filtro Necesitan reposición, botón Configurar mínimo deshabilitado sin producto. Formulario con activar/desactivar y cantidad entera0..999999999. Inicio: Para atender muestra número de productos y atajo al filtro. Cambios se actualizan desde datos reales, incluyendo ventas, salidas, recepción y devoluciones.

Persistencia: tabla independiente inventory_minimums(product_id PK FK products, minimum_quantity), esquema34, migración aditiva y compatibilidad de respaldos anteriores. Servicios no admitidos, productos archivados sin alertas, configuración conservada al archivar.

Publicación: 0.7.0rc2 / 0.7.0-rc.2, prerelease GitHub fandres/nimbo. Notas basadas en cambios desde0.6.0-rc.1: salidas, devoluciones de clientes y correcciones, alertas, acciones deshabilitadas, navegación y correcciones verificadas. No atribuir como bug la incidencia de venta duplicada aclarada por usuario. AppImage Debian13, Windows portable y DMG Mac mediante recetas existentes; documentar limitaciones reales de prueba/firma.
