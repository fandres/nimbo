"""Vencimiento de saldos de clientes, en días calendario desde la venta."""
from datetime import date

ALERT_DAYS = 7
AGING_FILTERS = (
    (None, 'Todos los vencimientos'),
    ('overdue', 'Vencidos'),
    ('soon', 'Hoy y próximos 7 días'),
    ('later', 'Vencen en más de 7 días'),
    ('undated', 'Sin vencimiento'),
    ('1-30', '1 a 30 días de atraso'),
    ('31-60', '31 a 60 días de atraso'),
    ('61-90', '61 a 90 días de atraso'),
    ('91+', 'Más de 90 días de atraso'),
)


def aging_group(sale, today):
    if sale['cancelled_at'] or sale['pending_cents'] <= 0:
        return None
    if not sale.get('due_on'):
        return 'undated'
    days = (today - date.fromisoformat(sale['due_on'])).days
    if days <= 0:
        return 'soon' if days >= -ALERT_DAYS else 'later'
    if days <= 30:
        return '1-30'
    if days <= 60:
        return '31-60'
    return '61-90' if days <= 90 else '91+'


def matches_aging(sale, category, today):
    group = aging_group(sale, today)
    if category == 'overdue':
        return group in ('1-30', '31-60', '61-90', '91+')
    return group == category


def due_label(sale, today):
    group = aging_group(sale, today)
    if not group:
        return ''
    if group == 'undated':
        return 'Sin vencimiento'
    due = date.fromisoformat(sale['due_on'])
    if due == today:
        return 'Vence hoy'
    if due > today:
        return f'Vence el {due:%d/%m/%Y}'
    days = (today - due).days
    return '1 día de atraso' if days == 1 else f'{days} días de atraso'
