# Salidas de inventario Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Registrar, consultar y anular salidas con costo trazable y reflejarlas en rentabilidad.
**Architecture:** Tabla propia y movimientos atómicos; asignaciones FIFO separadas de ventas, reutilizando adjuntos e informes existentes.
**Tech Stack:** Python, SQLite, PySide6, pytest.
**Spec:** docs/superpowers/specs/2026-11-28-salidas-inventario-design.md (aprobado).

## Global Constraints
- Sin devoluciones, sin pagos/ventas automáticos, sin cambios a datos reales ni publicación.
- Motivos: Consumo del negocio, Uso personal, Daño, Pérdida. Estado separado.
- Costos desconocidos no equivalen a cero. Anulación restituye tramos originales.
- Esquema 31 aditivo; aceptar respaldos anteriores compatibles.

## Review Focus
- Reintento tras cambios de stock: mismo request devuelve original, contenido distinto se rechaza.
- Compra actualizada mientras formulario está abierto: recalcular costo al confirmar; informar valor provisional.
- Costo desconocido solo en retiro personal: no debe invalidar resultado operativo.
- Fecha local del inicio frente a UTC: no rechazar el día de apertura local.
- Diálogos sin selección, títulos largos y ventanas pequeñas: acciones legibles, errores con foco.

### Task 1: Repositorio, FIFO y compatibilidad
**Files:** nuevo src/mi_negocio/inventory_outflows.py; modificar database.py, fifo_repository.py, inventory_repository.py, backup_archive.py, attachments.py; tests/test_inventory_outflows.py.
**Interfaces:** OutflowsRepository(connection).preview(product_id,quantity=1), create(product_id,quantity,occurred_on,reason,notes='', *, request_id,expected_revision), cancel(id,reason), get(id), list(start=None,end=None,query='',state='active'). Dicts con valor FIFO en `valuation`. Motivos exportados como REASONS.
- [x] Escribir y ejecutar pruebas (fallo por módulo ausente): salida 2 de 5, idempotencia, validación/atomicidad, anulación, FIFO intercalado, protección de recepción, respaldos.
- [x] Implementar migración 31, repositorio y enlaces FIFO; la clave de asignación es ('outflow',id).
- [x] Ejecutar tests/test_inventory_outflows.py tests/test_fifo_repository.py tests/test_inventory_repository.py tests/test_backup_archive.py; esperado PASS.
- [x] Registrar avance; conservar los cambios locales.

### Task 2: Rentabilidad y PDF
**Files:** profitability_repository.py, ui/profitability_report.py; tests/test_outflow_profitability.py.
**Interfaces:** report añade outflows, outflow_totals (por motivo, valor/parte conocida/provisional), outflow_cost_cents, outflow_unknown_count. La búsqueda de ventas oculta el bloque y mantiene resultado global None.
- [x] Pruebas RED: consumo/daño/pérdida restan una vez, personal separado, anulaciones, fechas, costos desconocidos y provisionales, HTML y búsqueda.
- [x] Implementar agregación usando ledger compartido y sección HTML exportable.
- [x] Ejecutar tests/test_outflow_profitability.py tests/test_profitability.py tests/test_profitability_report.py; esperado PASS.
- [x] Registrar avance; conservar los cambios locales.

### Task 3: Interfaz y validación integrada
**Files:** nuevo ui/inventory_outflows.py; modificar ui/inventory_page.py; tests/test_inventory_outflows_ui.py.
**Interfaces:** OutflowDialog(repository,product_id,parent), OutflowsDialog(repository,parent), signal changed en listado para refrescar Inventario y resto de páginas.
- [x] Pruebas RED: botones disponibles sin habilitar ajustes, sin selección; guardar/confirmación; campos requeridos y foco; historial/anulación/adjuntos; cambios se propagan.
- [x] Formulario con vista previa, confirmación y errores; listado con fechas/búsqueda/estado; detalle y anulación con motivo; integrar con InventoryPage.completed.
- [x] Ejecutar tests/test_inventory_outflows_ui.py tests/test_inventory_ui.py; esperado PASS.
- [x] Revisar capturas Qt offscreen en 1000x700 y tamaño habitual; suite completa QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q, esperado PASS.
- [x] Revisión independiente final, corregir hallazgos relevantes con regresiones, documentar uso y conservar los cambios locales.

### Ajuste adicional aprobado: acciones sin selección
- [x] Mostrar en gris las acciones deshabilitadas, incluso con estilos de color específicos.
- [x] Habilitar acciones dependientes de una fila solo con selección real y válida.
- [x] Regresiones de selección y estilo: 18 casos; suite final: 614 pruebas aprobadas.

Validación final: PDF exportado y sus dos páginas renderizadas revisadas visualmente; capturas Qt de formulario, inventario y listado. Cambios locales, sin empaquetar ni publicar.
