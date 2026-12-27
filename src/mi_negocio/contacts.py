"""Contactos reutilizables; los documentos conservan sus propios datos históricos."""
from .storage import operation, StorageError

FIELDS = ('name','identification','email','phone','alias','notes')


def normalized(value):
    return ' '.join(str(value or '').split()).casefold()


def migrate_contacts(c):
    c.execute('''CREATE TABLE IF NOT EXISTS contacts (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, identification TEXT NOT NULL DEFAULT '',
        email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '', alias TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '', customer INTEGER NOT NULL DEFAULT 0 CHECK(customer IN(0,1)),
        supplier INTEGER NOT NULL DEFAULT 0 CHECK(supplier IN(0,1)),
        active INTEGER NOT NULL DEFAULT 1 CHECK(active IN(0,1)), revision INTEGER NOT NULL DEFAULT 1)''')
    c.execute('''CREATE TABLE IF NOT EXISTS contact_sales (
        sale_id INTEGER PRIMARY KEY REFERENCES sales(id) ON DELETE CASCADE,
        contact_id INTEGER NOT NULL REFERENCES contacts(id))''')
    c.execute('''CREATE TABLE IF NOT EXISTS contact_purchases (
        purchase_id INTEGER PRIMARY KEY REFERENCES purchases(id) ON DELETE CASCADE,
        contact_id INTEGER NOT NULL REFERENCES contacts(id))''')
    repo=ContactsRepository(c)
    for row in c.execute('SELECT * FROM sales ORDER BY id DESC').fetchall():
        if row['customer_name'].strip():
            repo.capture('customer',row['id'],dict(name=row['customer_name'], identification=row['customer_identification'],
                email=row['customer_email'],phone=row['customer_phone'],alias=row['customer_alias']))
    for row in c.execute('SELECT * FROM purchases ORDER BY id DESC').fetchall():
        if row['supplier'].strip():repo.capture('supplier',row['id'],dict(name=row['supplier'],alias=row['supplier_alias']))
    c.execute('PRAGMA user_version=30')


class ContactsRepository:
    def __init__(self,connection):self.connection=connection

    def get(self,key):
        row=self.connection.execute('SELECT * FROM contacts WHERE id=?',(key,)).fetchone()
        if not row:raise StorageError('El contacto ya no está disponible.')
        return dict(row)

    def list(self,role=None,query='',include_archived=False):
        rows=[dict(r) for r in self.connection.execute('SELECT * FROM contacts ORDER BY name COLLATE NOCASE,id')]
        needle=normalized(query)
        return [r for r in rows if (not role or r[role]) and (include_archived or r['active'])
            and (not needle or any(needle in normalized(r[f]) for f in FIELDS))]

    def duplicates(self,data,exclude=None):
        name=normalized(data.get('name'));document=normalized(data.get('identification'))
        return [r for r in self.list(include_archived=True) if r['id']!=exclude and
            ((document and normalized(r['identification'])==document) or normalized(r['name'])==name)]

    def save(self,data,key=None,revision=None):
        values={f:str(data.get(f,'')).strip() for f in FIELDS}
        if not values['name']:raise StorageError('Escribe el nombre del contacto.')
        if not (data.get('customer') or data.get('supplier')):raise StorageError('Selecciona Cliente, Proveedor o ambos.')
        values.update({f:int(bool(data.get(f,True if f=='active' else False))) for f in ('customer','supplier','active')})
        with operation(self.connection):
            if key:
                current=self.get(key)
                if current['revision']!=revision:raise StorageError('El contacto cambió. Recarga su ficha antes de guardar.')
                self.connection.execute('UPDATE contacts SET '+','.join(f'{f}=?' for f in values)+',revision=revision+1 WHERE id=?',(*values.values(),key))
            else:
                key=self.connection.execute('INSERT INTO contacts('+','.join(values)+') VALUES('+','.join('?' for _ in values)+')',tuple(values.values())).lastrowid
            return self.get(key)

    def check_replay(self,role,operation_id,selected):
        if selected is None:return
        table,column=('contact_sales','sale_id') if role=='customer' else ('contact_purchases','purchase_id')
        row=self.connection.execute(f'SELECT contact_id FROM {table} WHERE {column}=?',(operation_id,)).fetchone()
        if not row or row[0]!=selected:
            raise StorageError('La operación ya se guardó con otro contacto. Abre la operación para revisarla.')

    def capture(self,role,operation_id,data,selected=None):
        """Link once; never silently overwrite existing contact details."""
        table,column=('contact_sales','sale_id') if role=='customer' else ('contact_purchases','purchase_id')
        existing=self.connection.execute(f'SELECT contact_id FROM {table} WHERE {column}=?',(operation_id,)).fetchone()
        if existing:return existing[0]
        with operation(self.connection):
            if selected:
                contact=self.get(selected)
                if not contact['active'] or not contact[role]:raise StorageError('Selecciona un contacto activo del tipo correcto.')
            else:
                document=normalized(data.get('identification'))
                candidates=[]
                for r in self.list(include_archived=True):
                    # Only merge matching names with compatible evidence, or an unambiguous document.
                    same_document=document and normalized(r['identification'])==document
                    compatible=normalized(r['name'])==normalized(data.get('name')) and all(
                        normalized(r[f])==normalized(data.get(f))
                        for f in ('identification','email','phone'))
                    if same_document or compatible:candidates.append(r)
                if len(candidates)==1:
                    contact=candidates[0]
                else:
                    contact=self.save(dict(data,customer=role=='customer',supplier=role=='supplier'))
                if not contact[role]:
                    contact=self.save(dict(contact,**{role:True}),contact['id'],contact['revision'])
            self.connection.execute(f'INSERT INTO {table}({column},contact_id) VALUES(?,?)',(operation_id,contact['id']))
            return contact['id']

    def history(self,key):
        from .sales_repository import SalesRepository
        from .purchases_repository import PurchasesRepository
        sales=SalesRepository(self.connection);purchases=PurchasesRepository(self.connection)
        return ([sales.get(r[0]) for r in self.connection.execute('SELECT sale_id FROM contact_sales WHERE contact_id=?',(key,))],
                [purchases.get(r[0]) for r in self.connection.execute('SELECT purchase_id FROM contact_purchases WHERE contact_id=?',(key,))])
