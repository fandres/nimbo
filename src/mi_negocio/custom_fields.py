"""Definiciones por módulo y valores separados de los importes contables."""
from dataclasses import dataclass, replace
from datetime import datetime
import json
import re

from .catalog import ValidationError
from .sales import money
from .storage import FieldError, StorageError, operation


KINDS = {'text': 'Texto corto', 'long': 'Texto largo', 'number': 'Número',
         'money': 'Importe · COP', 'date': 'Fecha', 'bool': 'Sí / No', 'choice': 'Lista desplegable'}
# Cada módulo registra su tabla con una clave foránea al registro propietario.
VALUE_TABLES = {'sales': 'sale_field_values'}
BUILTIN_COLUMNS = {'sales': ('Fecha', 'Cliente', 'Factura', 'Total · COP', 'Forma de pago',
                             'Cuenta', 'Estado', 'Acciones')}


def migrate(db):
    db.execute("""CREATE TABLE IF NOT EXISTS custom_fields(
        id INTEGER PRIMARY KEY, module TEXT NOT NULL, name TEXT NOT NULL,
        kind TEXT NOT NULL, options TEXT NOT NULL, default_value TEXT NOT NULL,
        active INTEGER NOT NULL, required INTEGER NOT NULL, on_form INTEGER NOT NULL,
        in_list INTEGER NOT NULL, quick INTEGER NOT NULL, searchable INTEGER NOT NULL,
        receipt INTEGER NOT NULL, report INTEGER NOT NULL, UNIQUE(module,name))""")
    db.execute("""CREATE TABLE IF NOT EXISTS sale_field_values(
        owner_id INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
        field_id INTEGER NOT NULL REFERENCES custom_fields(id),
        value TEXT NOT NULL, PRIMARY KEY(owner_id,field_id))""")
    db.execute("""CREATE TABLE IF NOT EXISTS hidden_columns(
        module TEXT NOT NULL, column_key TEXT NOT NULL, PRIMARY KEY(module,column_key))""")
    db.execute('PRAGMA user_version=44')


@dataclass(frozen=True)
class Field:
    name: str
    kind: str = 'text'
    options: tuple = ()
    default: str = ''
    active: bool = True
    required: bool = False
    on_form: bool = True
    in_list: bool = True
    quick: bool = True
    searchable: bool = True
    receipt: bool = False
    report: bool = False
    id: int | None = None

    @property
    def key(self):
        return f'custom_{self.id}'

    def normalize(self, raw, *, enforce=True):
        text = raw.strip()
        if not text:
            if enforce and self.required:
                raise ValueError('completa este campo.')
            return ''
        if self.kind in ('text', 'long'):
            limit = 200 if self.kind == 'text' else 4000
            if len(text) > limit:
                raise ValueError(f'usa hasta {limit} caracteres.')
            return ' '.join(text.splitlines()) if self.kind == 'text' else text
        if self.kind == 'number':
            if not re.fullmatch(r'-?[0-9]{1,18}([.,][0-9]{1,8})?', text):
                raise ValueError('escribe un número sin separadores de miles.')
            return text.replace('.', ',')
        if self.kind == 'money':
            try:
                cents = money(text)
            except ValidationError:
                raise ValueError('escribe un importe como 12.500,50.') from None
            return f'{cents//100:,}'.replace(',', '.') + f',{cents%100:02d}'
        if self.kind == 'date':
            for fmt in ('%d/%m/%Y', '%Y-%m-%d'):
                try:
                    return datetime.strptime(text, fmt).strftime('%d/%m/%Y')
                except ValueError:
                    pass
            raise ValueError('escribe una fecha válida en dd/mm/aaaa.')
        if self.kind == 'bool':
            result = {'sí':'Sí', 'si':'Sí', '1':'Sí', 'no':'No', '0':'No'}.get(text.casefold())
            if not result:
                raise ValueError('elige Sí o No.')
            return result
        for option in self.options:
            if text.casefold() == option.casefold():
                return option
        raise ValueError('elige una opción de la lista.')


class CustomFields:
    def __init__(self, db, module):
        self.db, self.module = db, module
        self.table = VALUE_TABLES[module]

    def list(self, include_inactive=False):
        rows = self.db.execute('SELECT * FROM custom_fields WHERE module=? ORDER BY id', (self.module,))
        return [Field(r['name'], r['kind'], tuple(json.loads(r['options'])), r['default_value'],
                      active=bool(r['active']), required=bool(r['required']), on_form=bool(r['on_form']),
                      quick=bool(r['quick']), searchable=bool(r['searchable']), in_list=bool(r['in_list']),
                      receipt=bool(r['receipt']), report=bool(r['report']), id=r['id'])
                for r in rows if r['active'] or include_inactive]

    def save(self, field):
        name = ' '.join(field.name.split())
        if not name or len(name) > 60 or field.kind not in KINDS:
            raise FieldError('name', 'Escribe un nombre de hasta 60 caracteres y elige un tipo.')
        if name.casefold() in {label.casefold() for label in BUILTIN_COLUMNS[self.module]}:
            raise FieldError('name', 'Ese nombre ya identifica una columna de la tabla. Elige otro.')
        options = tuple(s.strip() for s in field.options if s.strip()) if field.kind == 'choice' else ()
        if field.kind == 'choice' and (not options or any(len(s)>100 for s in options)
                                       or len(set(s.casefold() for s in options)) != len(options)):
            raise FieldError('options', 'Agrega opciones distintas, de hasta 100 caracteres cada una.')
        field = replace(field, name=name, options=options, quick=field.quick or field.required,
                        on_form=field.on_form or field.required)
        try:
            field = replace(field, default=field.normalize(field.default, enforce=False))
        except ValueError as exc:
            raise FieldError('default', f'Valor predeterminado: {exc}') from exc
        with operation(self.db):
            fields = self.list(True)
            if any(f.name.casefold() == name.casefold() and f.id != field.id for f in fields):
                raise FieldError('name', 'Ya existe un campo con ese nombre, activo o inactivo.')
            args = (name, field.kind, json.dumps(options), field.default, field.active, field.required,
                    field.on_form, field.in_list, field.quick, field.searchable, field.receipt, field.report, self.module)
            if field.id is None:
                key = self.db.execute("""INSERT INTO custom_fields(name,kind,options,default_value,active,
                    required,on_form,in_list,quick,searchable,receipt,report,module)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", args).lastrowid
                return replace(field, id=key)
            if not any(f.id == field.id and f.kind == field.kind for f in fields):
                raise StorageError('No se puede cambiar el tipo de un campo guardado.')
            self.db.execute("""UPDATE custom_fields SET name=?,kind=?,options=?,default_value=?,active=?,
                required=?,on_form=?,in_list=?,quick=?,searchable=?,receipt=?,report=?
                WHERE module=? AND id=?""", args + (field.id,))
            return field

    def hidden(self):
        return {r[0] for r in self.db.execute('SELECT column_key FROM hidden_columns WHERE module=?', (self.module,))}

    def set_visible(self, key, visible):
        with operation(self.db):
            if visible:
                self.db.execute('DELETE FROM hidden_columns WHERE module=? AND column_key=?', (self.module, key))
            else:
                self.db.execute('INSERT OR IGNORE INTO hidden_columns VALUES(?,?)', (self.module, key))

    def values(self, ids):
        result = {}
        for start in range(0, len(ids), 500):
            batch = ids[start:start+500]
            params = ','.join('?' for _ in batch)
            for owner, field_id, value in self.db.execute(
                    f'SELECT owner_id,field_id,value FROM {self.table} WHERE owner_id IN ({params})', batch):
                result.setdefault(owner, {})[f'custom_{field_id}'] = value
        return result

    def retain_archived(self, owner, draft):
        """Conservar datos de borradores previos a la desactivación del campo."""
        for field in self.list(True):
            if field.active or not draft.get(field.key):
                continue
            try:
                value = field.normalize(draft[field.key])
            except ValueError:
                # El borrador original conserva el dato inválido, fuera de la venta.
                continue
            self.db.execute(f'INSERT INTO {self.table} VALUES(?,?,?)', (owner, field.id, value))

    def write(self, owner, values, *, creating=False, previous=None):
        """El repositorio del módulo valida permisos y abre la transacción."""
        fields = {f.key:f for f in self.list()}
        issues = {}
        if values.keys() - fields.keys():
            raise StorageError('Cambió la configuración de los campos. Vuelve a abrir el formulario.')
        changes = []
        for key, field in fields.items():
            if not creating and key not in values:
                continue
            raw = values.get(key, field.default)
            if not creating and raw == previous.get(key, ''):
                continue
            try:
                changes.append((field.id, field.normalize(raw)))
            except ValueError as exc:
                issues[key] = f'{field.name}: {exc}'
        if issues:
            raise ValidationError(issues)
        for field_id, value in changes:
            if value:
                self.db.execute(f"""INSERT INTO {self.table} VALUES(?,?,?)
                    ON CONFLICT(owner_id,field_id) DO UPDATE SET value=excluded.value""", (owner, field_id, value))
            else:
                self.db.execute(f'DELETE FROM {self.table} WHERE owner_id=? AND field_id=?', (owner, field_id))
