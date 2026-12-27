# Devoluciones de clientes Implementation Plan

> Ejecutar con superpowers:executing-plans, en este checkout; desarrollo autorizado.

**Goal:** Devoluciones parciales trazables con política histórica, stock y reembolsos.
**Architecture:** Repositorio independiente, migración 32, eventos FIFO y cobro bruto histórico; UI Qt y reportes existentes.
**Tech Stack:** Python, SQLite, PySide6, pytest.
**Spec:** docs/superpowers/specs/2026-11-29-devoluciones-clientes-design.md

## Constraints
Sin garantías, proveedores ni datos reales. Conservar cambios locales anteriores. No publicar.
## Review Focus
Doble envío/concurrencia; centavos en devoluciones sucesivas; cambio de política; fechas límite; devolución después de cobro reducido; daño sin stock; recepción original y costos históricos.

## Task 1 — Dominio e integración
- [x] Pruebas RED de política, parcial, stock, reembolso, límites y redondeo.
- [x] Migración y CustomerReturnsRepository: policy/set_policy/adopt_policy/preview/create/refund/list.
- [x] Integrar SalesRepository, MoneyRepository, FIFO, respaldos e informes.
- [x] GREEN de dominio y suite existente.
## Task 2 — Interfaz
- [x] Pruebas RED de ajustes, selección/cantidades y listado/reembolso.
- [x] Configuración y acceso desde detalle de venta y listado de ventas.
- [x] Resumen previo con confirmación, errores claros y botones desactivados cuando no aplican.
## Task 3 — Verificación
- [x] Revisión independiente y regresiones necesarias.
- [x] Suite completa, capturas Qt y PDF, documentación.

Verificación final: 633 pruebas aprobadas (23,48 s), revisión independiente y comprobación visual Qt/PDF. Cambios locales; sin publicación ni empaquetado. Guía: docs/devoluciones-clientes.md.
