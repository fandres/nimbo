# Inventario mínimo y RC2 — plan
Spec: docs/superpowers/specs/2026-12-04-inventario-minimo-rc2-design.md
Ejecución autorizada en rama actual codex/catalogo; conservar cambios acumulados destinados a esta versión.

1. RED/GREEN repositorio: set_minimum(product_id, minimum_or_None), rows incluye minimum_quantity/needs_restock, low_stock(). Validar límites, servicios, archivados, stock sin iniciar, igualdad y tránsito. Migración34 y backup.
2. RED/GREEN interfaz: diálogo de mínimo, selección/filtro Inventario, tarjeta Inicio y navegación. Verificación visual con base temporal.
3. Notas desde release anterior, versión y README/paquetes; suite completa y revisión independiente. Resolver defectos importantes con regresiones.
4. Compilar y verificar paquetes, commit/tag y publicar prerelease con notas y artefactos. Confirmar archivos y checksums publicados. No incluir bases reales.

Review focus: cero vs ausencia, stock no inicializado, inactivos/servicios, backup antiguo, actualización y filtro desde Inicio, notas no prometen funcionalidades futuras.
