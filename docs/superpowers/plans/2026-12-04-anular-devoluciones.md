# Corrección de devoluciones Implementation Plan

**Goal:** Anular devoluciones conservando inventario, cuentas e historial coherentes.
**Architecture:** Migración33 aditiva y compensación de tramos FIFO; recuperación separada de efectivo.
**Tech Stack:** Python, SQLite, PySide6, pytest.
**Spec:** docs/superpowers/specs/2026-12-04-anular-devoluciones-design.md

Desarrollo autorizado, ejecución nativa en rama actual preservando cambios previos, sin publicación ni datos reales.

- [x] RED/GREEN: repositorio cancel/cancellation_preview/recover, migración y FIFO exacto.
- [x] RED/GREEN: saldos, filtros, informes y redondeo después de anulación.
- [x] RED/GREEN: formularios y acciones de historial/anulación/recuperación.
- [x] Revisión independiente, suite completa y revisión visual; guía de uso.

Riesgos prioritarios: lote revendido, dinero reembolsado no recuperado, venta cobrada después del descuento, duplicación y concurrencia, centavos tras anular devoluciones previas.
