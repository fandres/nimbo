"""Separación de miles durante la edición, sin redondear ni convertir a float."""
import re

from PySide6.QtGui import QValidator


_GROUPED = re.compile(r'-?[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]*)?')


def ungroup(text):
    """Quita solo los puntos de miles válidos, conservando el decimal alternativo."""
    return text.replace('.', '') if _GROUPED.fullmatch(text) else text


def grouped(text):
    # El punto decimal también se admite al pegar valores sin separadores.
    if re.fullmatch(r'-?[0-9]{4,}\.[0-9]{0,2}', text):
        text = text.replace('.', ',')
    if not re.fullmatch(r'-?[0-9]+(?:,[0-9]*)?', text):
        return text
    whole, comma, fraction = text.partition(',')
    digits = whole.removeprefix('-')
    first = len(digits) % 3 or 3
    parts = [digits[:first]]
    parts.extend(digits[i:i+3] for i in range(first, len(digits), 3))
    return ('-' if whole.startswith('-') else '') + '.'.join(parts) + comma + fraction


class AmountFormatter(QValidator):
    """Qt aplica el formato antes de emitir textEdited y actualizar los totales."""
    def __init__(self, field):
        super().__init__(field)
        self.previous = field.text()
        self.selection_start = -1
        self.manual_groups = False
        field.textChanged.connect(self._remember)
        field.selectionChanged.connect(self._selection_changed)

    def _selection_changed(self):
        self.selection_start = self.parent().selectionStart()

    def _remember(self, text):
        # Conserva la escritura explícita de grupos como 1.234.567.
        if '.' not in text or ',' in text:
            self.manual_groups = False
        elif text == self.previous + '.' and '.' not in self.previous:
            self.manual_groups = True
        self.previous = text

    def validate(self, text, pos):
        # Tras insertar o borrar, los puntos anteriores pueden estar desplazados.
        # Solo se retiran si pertenecen al texto conservado a ambos lados del cursor.
        old = self.previous
        if self.parent().isModified() and _GROUPED.fullmatch(old):
            start = 0
            limit = min(pos, len(old) - (len(text) - pos))
            while start < limit and old[start] == text[start]:
                start += 1
            if self.selection_start >= 0:
                start = min(start, self.selection_start)
            if old[start:].endswith(text[pos:]):
                left = text[:start].replace('.', '') + text[start:pos]
                right = text[pos:].replace('.', '')
                if text == old + '.' and not self.manual_groups and ',' not in text:
                    left = left[:-1] + ','
                raw = left + right
                if re.fullmatch(r'-?[0-9]*(?:,[0-9]*)?', raw):
                    text, pos = raw, len(left)
        result = grouped(text)
        if result != text:
            # El cursor sigue a la misma cifra aunque cambie el número de puntos.
            remaining = len(text) - pos
            pos = len(result)
            while remaining and pos:
                pos -= 1
                if result[pos] != '.':
                    remaining -= 1
        return self.State.Acceptable, result, pos
