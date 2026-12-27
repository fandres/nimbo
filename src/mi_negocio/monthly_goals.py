"""Objetivos recurrentes de Inicio. Todos los importes se guardan en centavos."""
from .sales import MAX_CENTS

GOAL_KEYS = {key: f'home/{key}_goal_cents' for key in ('sales', 'expenses', 'profit')}


def valid_goal(value):
    # QSettings puede reducir los enteros a 32 bits. Guardamos dígitos en texto.
    return (isinstance(value, str) and 1 <= len(value) <= 19 and value.isascii()
            and value.isdecimal() and int(value) <= MAX_CENTS)


def progress(current, target):
    """Décimas de porcentaje. No adelantar el cumplimiento por redondeo."""
    return abs(current) * 1000 // target * (-1 if current < 0 else 1)
