"""Navegación de ajustes. Cada editor se crea una vez y conserva sus cambios."""
from dataclasses import dataclass
from unicodedata import normalize

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from .icons import icon
from .sales_widgets import note


def words(text):
    return normalize('NFD', text.lower()).encode('ascii', 'ignore').decode().split()


@dataclass
class Destination:
    category: str
    section: str
    label: str
    field: QWidget
    aliases: str

    def match(self, terms):
        name = words(self.label)
        all_words = name + words(self.aliases) + words(self.category)
        if not all(any(word.startswith(term) for word in all_words) for term in terms):
            return 0
        return 1 + sum(any(word.startswith(term) for word in name) for term in terms)


def panel():
    frame = QFrame()
    frame.setObjectName('card')
    box = QVBoxLayout(frame)
    box.setContentsMargins(12, 10, 12, 10)
    return frame, box


class ListPager(QWidget):
    """Recorre listas largas por bloques sin sacar el formulario de la vista."""
    def __init__(self, view):
        super().__init__()
        view.setVerticalScrollMode(QAbstractItemView.ScrollPerItem)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bar = view.verticalScrollBar()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.back = QPushButton('‹')
        self.next = QPushButton('›')
        for button, label in ((self.back, 'Filas anteriores'), (self.next, 'Filas siguientes')):
            button.setAccessibleName(label)
            button.setToolTip(label)
            button.setFixedSize(30, 28)
            button.setStyleSheet('padding:0; font-size:17px; text-align:center')
            row.addWidget(button)
        self.back.clicked.connect(lambda: self.bar.setValue(self.bar.value() - self.bar.pageStep()))
        self.next.clicked.connect(lambda: self.bar.setValue(self.bar.value() + self.bar.pageStep()))
        self.bar.rangeChanged.connect(self.update_range)
        self.bar.valueChanged.connect(self.update_range)
        self.update_range()

    def update_range(self, *_):
        self.setVisible(self.bar.maximum() > 0)
        self.back.setEnabled(self.bar.value() > 0)
        self.next.setEnabled(self.bar.value() < self.bar.maximum())


class SettingsNavigation(QWidget):
    """El menú se convierte en selector cuando falta espacio para los editores."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('settingsPage')
        self.root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.root.addLayout(top)
        top.addWidget(note('Configuración', 'heading'))
        self.compact = QComboBox()
        self.compact.setAccessibleName('Categoría de configuración')
        self.compact.activated.connect(lambda i: self.navigate(self.compact.itemData(i)))
        top.addWidget(self.compact)
        top.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText('Buscar un ajuste…     Ctrl+K')
        self.search.addAction(icon('search', '#64748b', 17), QLineEdit.LeadingPosition)
        self.search.setAccessibleName('Buscar en toda la configuración')
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(435)
        top.addWidget(self.search, 2)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._first)
        shortcut = QShortcut('Ctrl+K', self)
        shortcut.activated.connect(self.focus_search)
        self.escape = QShortcut('Esc', self, context=Qt.WidgetWithChildrenShortcut)
        self.escape.setEnabled(False)
        self.escape.activated.connect(self.search.clear)
        body = QHBoxLayout()
        self.root.addLayout(body, 1)
        self.side, self.menu = panel()
        self.menu.setSpacing(2)
        self.menu.setContentsMargins(8, 8, 8, 8)
        body.addWidget(self.side, 0, Qt.AlignTop)
        self.side.setFixedWidth(211)
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        self.buttons = {}
        self.sections = {}
        self.category_for = {}
        self.editors = {}
        self.families = {}
        self.destinations = []
        self.current = None
        self.highlight = None
        self.results, box = panel()
        self.stack.addWidget(self.results)
        self.result_label = note('', 'cardTitle')
        box.addWidget(self.result_label)
        self.hits = []
        self.result_buttons = []
        for i in range(5):
            button = QPushButton()
            button.setObjectName('settingResult')
            button.clicked.connect(lambda _, row=i: self._choose(self.hits[self.start + row]))
            self.result_buttons.append(button)
            box.addWidget(button)
        box.addStretch()
        paging = QHBoxLayout()
        box.addLayout(paging)
        self.previous = QPushButton('← Anterior')
        self.more = QPushButton('Siguiente →')
        self.previous.clicked.connect(lambda: self._results(self.start - 5))
        self.more.clicked.connect(lambda: self._results(self.start + 5))
        paging.addWidget(self.previous)
        paging.addStretch()
        paging.addWidget(self.more)
        self.footer = note('Nimbo · MIT © 2026 fandres. Qt / PySide6 bajo LGPLv3. Consulta las licencias, avisos y sustitución de bibliotecas incluidos con el programa.')
        self.footer.setStyleSheet('font-size: 11px')
        self.root.addWidget(self.footer)

    def category(self, family, title, glyph, *sections):
        if family not in self.families:
            caption = QLabel(family.upper())
            caption.setObjectName('settingGroup')
            self.menu.addWidget(caption)
            self.families[family] = caption
        button = QPushButton(icon(glyph, '#526b92', 17), '  ' + title)
        button.setAccessibleName(title)
        button.setObjectName('settingCategory')
        button.setCheckable(True)
        button.setIconSize(QSize(17, 17))
        button.clicked.connect(lambda: self.navigate(title))
        self.menu.addWidget(button)
        self.buttons[title] = button
        self.compact.addItem(button.icon(), title, title)
        for key, _, editor in sections:
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(0, 0, 0, 0)
            heading = QHBoxLayout()
            heading.addWidget(note(title, 'sectionValue'))
            heading.addStretch()
            view = editor.findChild(QAbstractItemView, options=Qt.FindDirectChildrenOnly)
            if view is not None:
                heading.addWidget(ListPager(view))
            if len(sections) > 1:
                for target, text, _ in sections:
                    link = QPushButton(text)
                    link.setObjectName('settingSection')
                    link.setCheckable(target == key)
                    link.setChecked(target == key)
                    link.clicked.connect(lambda _, k=target: self.navigate(title, k))
                    if target == key:
                        link.setAutoExclusive(True)
                    heading.addWidget(link)
            layout.addLayout(heading)
            editor.layout().setContentsMargins(0, 0, 0, 0)
            if editor.property('separatePanels'):
                layout.addWidget(editor, 1)
            else:
                card, box = panel()
                box.addWidget(editor)
                layout.addWidget(card, 1)
            self.stack.addWidget(page)
            self.editors[key] = editor
            self.category_for[key] = title
            self.sections[key] = page
        self.buttons[title].setProperty('defaultSection', sections[0][0])

    def target(self, category, section, label, field, aliases=''):
        self.destinations.append(Destination(category, section, label, field, aliases))

    def navigate(self, category, section=None):
        if self.buttons[category].isHidden():
            return
        self._clear_highlight()
        key = section or self.buttons[category].property('defaultSection')
        self.current = (category, key)
        self.search.clear()
        self._display()

    def _display(self):
        category, section = self.current
        for name, button in self.buttons.items():
            button.setChecked(category == name)
        self.compact.setCurrentIndex(self.compact.findData(category))
        self.stack.setCurrentWidget(self.sections[section])

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def _filter(self, text):
        self._clear_highlight()
        self.escape.setEnabled(bool(text))
        terms = [term for term in words(text) if term not in ('de', 'del', 'el', 'la', 'en', 'los', 'las')]
        if not terms:
            self.hits = []
            self._display()
            return
        matches = [(dest.match(terms), dest) for dest in self.destinations
                   if not self.buttons[dest.category].isHidden()]
        self.hits = [dest for score, dest in sorted(matches, key=lambda pair: -pair[0]) if score]
        for button in self.buttons.values():
            button.setChecked(False)
        self._results(0)
        self.stack.setCurrentWidget(self.results)

    def _results(self, start):
        self.start = start
        total = len(self.hits)
        self.result_label.setText(f'Resultados · {start + 1}–{min(start + 5, total)} de {total}'
                                  if total else 'Sin resultados. Prueba con IVA, logo o saldo inicial.')
        self.previous.setVisible(start > 0)
        self.more.setVisible(start + 5 < total)
        for i, button in enumerate(self.result_buttons, start):
            button.setVisible(i < total)
            if i < total:
                hit = self.hits[i]
                button.setText(f'{hit.label}\n{hit.category}')
                button.setIcon(self.buttons[hit.category].icon())

    def _first(self):
        if self.hits:
            self._choose(self.hits[0])

    def _choose(self, dest):
        self.navigate(dest.category, dest.section)
        self.highlight = dest.field
        self._mark(dest.field, True)
        dest.field.setFocus(Qt.ShortcutFocusReason)

    def _clear_highlight(self):
        if self.highlight is not None:
            self._mark(self.highlight, False)
            self.highlight = None

    @staticmethod
    def _mark(field, active):
        field.setProperty('settingMatch', active)
        field.style().unpolish(field)
        field.style().polish(field)
        field.update()

    def set_demo_mode(self):
        for category in ('Copias de seguridad', 'Demostración', 'Seguridad'):
            self.buttons[category].hide()
            self.compact.removeItem(self.compact.findData(category))
        self.navigate('Mi negocio')

    def resizeEvent(self, event):
        super().resizeEvent(event)
        small = self.width() < 865 or self.height() < 540
        tight = self.height() < 690
        margins = (12, 8, 12, 8) if small or tight else (22, 16, 22, 12)
        self.root.setContentsMargins(*margins)
        self.root.setSpacing(6 if tight else 12)
        self.side.setVisible(not small)
        self.compact.setVisible(small)
        height = min(38, max(22, (self.height() - 240) // self.compact.count()))
        for button in self.buttons.values():
            button.setFixedHeight(height)
