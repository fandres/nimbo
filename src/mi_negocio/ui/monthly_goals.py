"""Configuración y avance de los objetivos mensuales del negocio."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QHBoxLayout, QProgressBar,
                               QPushButton, QVBoxLayout, QWidget)

from ..monthly_goals import progress
from ..sales import money
from .form_validation import amount_issue, check, clear_field
from .sales_widgets import AmountEdit, cents_text, note
from .style import format_cop


TITLES = {'sales': 'Meta de ventas', 'expenses': 'Presupuesto de gastos', 'profit': 'Meta de utilidad'}


class MonthlyGoalsSettings(QWidget):
    changed = Signal()

    def __init__(self, preferences):
        super().__init__()
        self.preferences = preferences
        goals = preferences.monthly_goals()
        box = QVBoxLayout(self)
        box.setSpacing(12)
        box.addWidget(note('Metas y presupuesto del mes', 'cardTitle'))
        box.addWidget(note('Activa solo lo que quieras ver en Inicio. El avance se reinicia el primer día '
                           'de cada mes. Los importes en COP se mantienen hasta que los cambies.'))
        grid = QGridLayout()
        grid.setVerticalSpacing(12)
        grid.setHorizontalSpacing(16)
        box.addLayout(grid)
        self.enabled_goals = {}
        self.amounts = {}
        self.status = note('')
        hints = {
            'sales': 'Ventas vigentes, con IVA y envío cobrado.',
            'expenses': 'Gastos registrados, incluidos los pendientes. Te avisamos si superas el límite.',
            'profit': 'Resultado del informe de Rentabilidad. Requiere conocer los costos.',
        }
        for i, (key, title) in enumerate(TITLES.items()):
            active = QCheckBox(title)
            active.setChecked(key in goals)
            field = AmountEdit(cents_text(goals[key]) if key in goals else '')
            field.setPlaceholderText('Importe · COP')
            field.setAccessibleName(title + ' · COP')
            field.setEnabled(active.isChecked())
            field.setMaximumWidth(210)
            field.textChanged.connect(self.status.clear)
            active.toggled.connect(lambda checked, edit=field: self.toggle(edit, checked))
            self.enabled_goals[key] = active
            self.amounts[key] = field
            grid.addWidget(active, i, 0)
            grid.addWidget(field, i, 1)
            grid.addWidget(note(hints[key]), i, 2)
        grid.setColumnStretch(2, 1)
        actions = QHBoxLayout()
        actions.addWidget(self.status, 1)
        self.save = QPushButton('Guardar metas')
        self.save.setObjectName('primary')
        self.save.clicked.connect(self.persist)
        actions.addWidget(self.save)
        box.addLayout(actions)
        box.addStretch()

    def toggle(self, field, checked):
        self.status.clear()
        clear_field(field)
        field.setEnabled(checked)
        if checked:
            field.setFocus()
            field.selectAll()

    def persist(self):
        active = {key: field for key, field in self.amounts.items() if field.isEnabled()}
        issues = [amount_issue(field, TITLES[key], positive=True) for key, field in active.items()]
        self.status.setStyleSheet('color: #b4232d')
        if not check(self, issues, self.status):
            return
        try:
            self.preferences.set_monthly_goals({key: money(field.text()) for key, field in active.items()})
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))
            return
        for key, field in self.amounts.items():
            if key not in active:
                field.clear()
        self.status.setStyleSheet('color: #137844')
        self.status.setText('Metas guardadas. Revisa el avance en Inicio.' if active else 'Metas desactivadas.')
        self.changed.emit()


class GoalProgress(QWidget):
    def __init__(self, key):
        super().__init__()
        self.key = key
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        self.caption = note('')
        self.detail = note('')
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setAccessibleName(TITLES[key])
        for w in (self.caption, self.bar, self.detail):
            box.addWidget(w)
        self.hide()

    def display(self, current, target):
        self.setVisible(bool(target))
        if not target:
            return
        budget = self.key == 'expenses'
        title = 'Límite' if budget else 'Meta'
        self.bar.setVisible(current is not None)
        if current is None:
            self.caption.setText(f'{title} {format_cop(target)}')
            self.detail.setText('Faltan costos para calcular el avance.')
            self.detail.setStyleSheet('color: #975d00')
            return
        tenths = progress(current, target)
        percent = f'{abs(tenths) // 10}' + (f',{abs(tenths) % 10}' if tenths % 10 else '')
        if tenths < 0:
            percent = '−' + percent
        self.caption.setText(f'{title} {format_cop(target)} · {percent} %')
        self.bar.setValue(max(0, min(1000, tenths)))
        difference = target - current
        if budget:
            color = '#b4232d' if difference < 0 else '#975d00' if not difference else '#315dde'
            text = ('Exceso de ' + format_cop(-difference) if difference < 0 else
                    'Límite alcanzado' if not difference else 'Disponible ' + format_cop(difference))
        else:
            color = '#137844' if difference <= 0 else '#b4232d' if current < 0 else '#315dde'
            text = 'Meta alcanzada' if difference <= 0 else 'Faltan ' + format_cop(difference)
        self.detail.setText(text)
        self.detail.setStyleSheet(f'color: {color}; font-weight: 600;')
        self.bar.setStyleSheet('QProgressBar {border: none; border-radius: 3px; background: #eaf0fa;}'
                               'QProgressBar::chunk {border-radius: 3px; background: ' + color + ';}')
