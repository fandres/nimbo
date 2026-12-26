"""Atajos de creación locales al equipo y a la ventana activa de Nimbo."""
import json

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QVBoxLayout, QWidget,
)

from .sales_widgets import note

ACTIONS = {
    'sale': ('Nueva venta', 'F9'),
    'expense': ('Nuevo gasto', 'F8'),
    'purchase': ('Nueva compra', 'F7'),
    'quote': ('Nueva cotización', 'F6'),
}
DEFAULTS = {key: value for key, (_, value) in ACTIONS.items()}
KEYS = tuple(f'F{i}' for i in range(2, 13))
SETTING = 'keyboard/creation_shortcuts'


def read_keys(settings):
    try:
        keys = json.loads(settings.value(SETTING, '{}', type=str))
    except (TypeError, ValueError):
        return DEFAULTS.copy()
    if not isinstance(keys, dict) or keys.keys() != DEFAULTS.keys():
        return DEFAULTS.copy()
    assigned = [key for key in keys.values() if key != '']
    if not all(key in KEYS for key in assigned) or len(assigned) != len(set(assigned)):
        return DEFAULTS.copy()
    return keys


class ShortcutSettings(QWidget):
    changed = Signal()

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.keys = read_keys(settings)
        self.choices = {}
        box = QVBoxLayout(self)
        box.addWidget(note('Desde cualquier módulo', 'cardTitle'))
        box.addWidget(note('Cada tecla abre la opción sin guardar datos. En algunos portátiles debes pulsar también Fn.'))
        grid = QGridLayout()
        for row, (key, (name, _)) in enumerate(ACTIONS.items()):
            label = QLabel(name)
            choice = QComboBox()
            choice.setAccessibleName('Atajo para ' + name.lower())
            choice.addItem('Sin atajo', '')
            for value in KEYS:
                choice.addItem(value, value)
            choice.setCurrentIndex(choice.findData(self.keys[key]))
            choice.currentIndexChanged.connect(self.validate)
            label.setBuddy(choice)
            self.choices[key] = choice
            grid.addWidget(label, row, 0)
            grid.addWidget(choice, row, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        box.addLayout(grid)
        self.status = note('', 'error')
        box.addWidget(self.status)
        buttons = QHBoxLayout()
        self.restore = QPushButton('Restablecer predeterminados')
        self.restore.clicked.connect(lambda: self.fill(DEFAULTS))
        buttons.addWidget(self.restore)
        buttons.addStretch()
        self.save = QPushButton('Guardar atajos')
        self.save.setObjectName('primary')
        self.save.clicked.connect(self.persist)
        buttons.addWidget(self.save)
        box.addLayout(buttons)
        box.addSpacing(6)
        box.addWidget(note('Otros atajos según la pantalla', 'cardTitle'))
        box.addWidget(note('Ctrl+N    Crear en Ventas, Cotizaciones, Compras o Productos.\n'
                           'Ctrl+K    Buscar en Configuración.\n'
                           'Ctrl+L    Bloquear Nimbo si activaste la contraseña.\n'
                           'Mayús+F10    Abrir el menú de la fila en Ventas o Cotizaciones.'))
        box.addStretch()
        self.validate()

    def fill(self, mapping):
        for action, choice in self.choices.items():
            choice.setCurrentIndex(choice.findData(mapping[action]))
        self.validate()

    def selected(self):
        return {action: choice.currentData() for action, choice in self.choices.items()}

    def validate(self):
        selected = self.selected()
        used = {}
        for action, key in selected.items():
            if not key:
                continue
            if key in used:
                self.status.setText(f'{key} se repite en «{used[key]}» y «{ACTIONS[action][0]}». Elige otra tecla.')
                self.save.setEnabled(False)
                return
            used[key] = ACTIONS[action][0]
        self.status.clear()
        self.save.setEnabled(selected != self.keys)

    def persist(self):
        self.validate()
        if not self.save.isEnabled():
            return
        selected = self.selected()
        self.settings.setValue(SETTING, json.dumps(selected))
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            self.settings.setValue(SETTING, json.dumps(self.keys))
            self.status.setText('No se pudieron guardar los atajos en este equipo.')
            return
        self.keys = selected
        self.validate()
        self.changed.emit()


def install_shortcuts(window):
    editor = window.settings_page.shortcuts
    home = window.home_page
    buttons = {
        'sale': (home.new_sale_button, window.sales_page.new_button),
        'expense': (home.new_expense_button, window.expenses_page.new_button),
        'purchase': (home.new_purchase_button, window.purchases_page.new_button),
        'quote': (window.sales_page.quotes.new,),
    }
    shortcuts = {}

    def activate(button):
        host = window.window()
        if QApplication.activeWindow() != host or QApplication.activePopupWidget():
            return
        # Un formulario no modal puede estar visible antes de recibir el foco.
        if any(dialog.isVisible() for dialog in host.findChildren(QDialog)):
            return
        button.click()

    for action, (button, *_) in buttons.items():
        shortcut = QShortcut(window)
        shortcut.setContext(Qt.WindowShortcut)
        shortcut.setAutoRepeat(False)
        shortcut.activated.connect(lambda b=button: activate(b))
        shortcuts[action] = shortcut

    def update():
        for action, key in editor.keys.items():
            shortcut = shortcuts[action]
            shortcut.setKey(QKeySequence(key))
            shortcut.setEnabled(bool(key) and (action != 'sale' or home.new_sale_button.isEnabled()))
            name = ACTIONS[action][0]
            for button in buttons[action]:
                title = button.text().lstrip('+ ') if button is home.new_sale_button else name
                hint = f'{title} ({key})' if key else title
                if action != 'expense' and button is buttons[action][-1]:
                    hint += ' · Ctrl+N en esta sección'
                button.setToolTip(hint)
                button.setAccessibleDescription(hint)

    editor.changed.connect(update)
    window.settings_page.sale_modes_changed.connect(update)
    update()
