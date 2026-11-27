# Catálogo CSV

Alcance aprobado: exportación y plantilla; importación con vista previa, validación,
modos crear/actualizar/ambos y confirmación. Sin cambios en existencias.

Implementación: servicio CSV independiente de Qt; previsualización con huella del
catálogo; revalidación y guardado atómico; diálogo de importación y acciones en
Productos. CSV UTF-8 evita dependencias adicionales para el empaquetado actual.

Validación: roundtrip, ceros iniciales, Unicode y protección de fórmulas; duplicados,
precios inválidos, archivos vacíos; concurrencia; rollback; confirmación cancelada;
stock y documentos históricos conservados. Guía: docs/catalogo-csv.md.
