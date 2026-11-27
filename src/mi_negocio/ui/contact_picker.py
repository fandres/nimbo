"""Selección explícita; el texto libre sigue disponible para contactos nuevos."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCompleter
from ..contacts import ContactsRepository


class ContactPicker:
    def __init__(self,connection,role,name,fields):
        self.repository=ContactsRepository(connection);self.role=role;self.name=name;self.fields=fields;self.selected_id=None
        rows=self.repository.list(role)
        self.options={f"{r['name']} · {r['identification'] or r['alias'] or 'Sin documento'} · #{r['id']}":r for r in rows}
        self.completer=QCompleter(list(self.options),name)
        self.completer.setCaseSensitivity(Qt.CaseInsensitive);self.completer.setFilterMode(Qt.MatchContains)
        name.setCompleter(self.completer)
        self.completer.activated[str].connect(self.select,Qt.QueuedConnection)
        name.textEdited.connect(self.clear_selection)

    def clear_selection(self,*args):self.selected_id=None

    def select(self,text):
        row=self.options.get(text)
        if row:
            self.selected_id=row['id'];self.name.setText(row['name'])
            for field,edit in self.fields.items():edit.setText(row[field])
