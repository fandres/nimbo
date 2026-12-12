# Abonos de ventas Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Abonos trazables, saldo real y menú contextual de ventas.
**Architecture:** Tabla de pagos individuales con instantáneas de comisión y retención; receipts permanece como proyección compatible, nunca fuente de movimientos nuevos. Cálculo central de deuda usado por ventas y devoluciones.
**Tech Stack:** Python, SQLite, PySide6.
**Spec:** docs/superpowers/specs/2026-12-05-abonos-ventas-design.md (aprobado).

## Global Constraints
- Comisión única por venta distribuida por cuota; importes enteros en centavos.
- No publicar una versión nueva. No cambiar inventario por cobrar.
- Mantener cobros históricos, permisos y reglas de devoluciones.

## Review Focus
- Cuota pequeña y redondeos: suma exacta sin netos negativos.
- Doble guardado y formularios viejos: transacciones e idempotencia.
- Devolución con pagos parciales: primero deuda, luego reembolso.
- Varias cuentas y meses: movimientos por abono, sin duplicación.
- Menú sobre espacio vacío o venta anulada: ninguna acción sobre fila previa.

### Task 1: Libro de abonos y compatibilidad
Files: src/mi_negocio/sale_payments.py (nuevo), database.py, backup_archive.py, sales_repository.py; tests/test_sale_payments.py.
Interfaces: SalesRepository.add_payment(sale_id, amount_cents, received_on, account_id, *, request_id, method_id=None, expected_sale=None); payment_history(sale_id); sale financial fields collected_cents, collection_pending_cents, partial, payments.
- [x] Escribir pruebas de cuotas, redondeo, idempotencia, migración y validaciones; comprobar RED.
- [x] Migración35 desde receipts/collection; proyección y cálculo compartido; confirmar cobro aplica saldo restante.
- [x] Bloquear cambios retroactivos de datos financieros con pagos registrados.
- [x] Comprobar GREEN y compatibilidad con cobro completo.

### Task 2: Dinero, gastos, devoluciones e informes
Files: money_repository.py, expenses_repository.py, customer_returns.py, customer_return_corrections.py y consumidores de ventas; tests/test_sale_payments.py.
- [x] Pruebas RED de pagos en dos meses/cuentas, devolución parcial y anulación.
- [x] Emitir un movimiento y gasto real por cuota; deuda/reembolso sin doble conteo, conservar correcciones anteriores.
- [x] Verificar listados, filtros, contactos, certificados e informes; GREEN.

### Task 3: Formulario y menú contextual
Files: ui/receipt_dialog.py, ui/sales_page.py, ui/sale_detail_dialog.py, ui/home_page.py, ui/sales_report.py; tests/test_sale_payments_ui.py.
- [x] Pruebas RED para abono visible, saldo, menú en fila y espacio vacío, permisos.
- [x] Entrada de importe bruto, vista previa de neto, historial y accesos por clic derecho/teclado; estado Abonada naranja.
- [x] Menú reutiliza validaciones existentes y abre sección pertinente.
- [x] GREEN; inspección visual offscreen con datos temporales.

### Task 4: Cierre
- [x] Suite completa, revisión independiente y corrección de hallazgos.
- [x] Documentar uso, límites y resultados. Commit local, sin release.

Ejecución: nativa en este chat, autorizada por aprobación del diseño; no repetir aprobación de pasos técnicos.

## Verificación final
2026-12-06: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q` — **678 passed**.
Revisión independiente sobre el cambio completo y regresiones RED→GREEN para migración de ventas gratuitas, redondeo conjunto, devoluciones, retenciones por año y permisos de creación. Inspección visual offscreen del formulario y listado. `git diff --check` sin errores.
Los criterios de fecha de venta frente a fecha de cobro y la atribución de comisiones se explican en [Cobros y abonos](../../cobros-rapidos.md).
