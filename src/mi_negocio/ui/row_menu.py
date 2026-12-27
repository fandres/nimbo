"""Acciones destacadas en los menús de las tablas."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidgetAction


def highlighted_action(menu, title, color, highlight):
    """QMenu pinta todas las acciones normales del mismo color con la hoja de estilos."""
    item = QWidgetAction(menu)
    item.setText(title)
    label = QLabel(title)
    label.setAttribute(Qt.WA_TransparentForMouseEvents)

    def update(selected):
        background = highlight if selected is item else 'transparent'
        label.setStyleSheet(f'color: {color}; background: {background}; padding: 8px 18px; font-weight: 600;')

    update(None)
    menu.hovered.connect(update)
    item.setDefaultWidget(label)
    menu.addAction(item)
    return item
