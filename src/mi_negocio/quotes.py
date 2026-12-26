"""Propuestas comerciales sin efectos contables hasta su conversión."""
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal

from .document_design import PageDesign
from .discounts import discount_inputs
from .sales import ReceiptInput, SaleDraft, SaleLineInput, calculate_totals
from .sales_repository import SalesRepository
from .storage import operation, StorageError


def migrate_quotes(connection):
    # La secuencia de ventas nunca reutiliza números. Conservamos el número incluso
    # si el usuario elimina después la venta con su permiso de eliminación.
    connection.execute("""CREATE TABLE IF NOT EXISTS quotes(
        id INTEGER PRIMARY KEY AUTOINCREMENT, revision INTEGER NOT NULL DEFAULT 1,
        issued_on TEXT NOT NULL, valid_until TEXT,
        customer_name TEXT NOT NULL, customer_identification TEXT NOT NULL,
        customer_email TEXT NOT NULL, customer_phone TEXT NOT NULL,
        contact_id INTEGER REFERENCES contacts(id), notes TEXT NOT NULL,
        vat_enabled INTEGER NOT NULL, vat_rate TEXT NOT NULL, vat_included INTEGER NOT NULL,
        vat_cents INTEGER NOT NULL, shipping_enabled INTEGER NOT NULL,
        shipping_charged_cents INTEGER NOT NULL, shipping_cost_cents INTEGER NOT NULL,
        total_cents INTEGER NOT NULL, sale_id INTEGER UNIQUE)""")
    connection.execute("""CREATE TABLE IF NOT EXISTS quote_lines(
        id INTEGER PRIMARY KEY, quote_id INTEGER NOT NULL REFERENCES quotes(id),
        product_id INTEGER NOT NULL REFERENCES products(id), code TEXT NOT NULL, name TEXT NOT NULL,
        quantity INTEGER NOT NULL CHECK(quantity > 0), unit_price_cents INTEGER NOT NULL CHECK(unit_price_cents >= 0))""")
    connection.execute('CREATE INDEX IF NOT EXISTS quote_lines_parent ON quote_lines(quote_id)')
    connection.execute('PRAGMA user_version=38')


def migrate_quote_design(connection):
    # Las imágenes no se leen al buscar o filtrar el listado de cotizaciones.
    connection.execute("""CREATE TABLE IF NOT EXISTS quote_details(
        quote_id INTEGER PRIMARY KEY REFERENCES quotes(id) ON DELETE CASCADE,
        customer_city TEXT NOT NULL, customer_address TEXT NOT NULL,
        additional_notes TEXT NOT NULL, photo BLOB)""")
    connection.execute("""CREATE TABLE IF NOT EXISTS quote_design(
        id INTEGER PRIMARY KEY CHECK(id=1), tax_id TEXT NOT NULL, ciiu TEXT NOT NULL,
        representative TEXT NOT NULL, location TEXT NOT NULL, website TEXT NOT NULL,
        phone TEXT NOT NULL, email TEXT NOT NULL, contact TEXT NOT NULL,
        show_logo INTEGER NOT NULL, logo BLOB, background BLOB,
        mode TEXT NOT NULL CHECK(mode IN ('none','frame','watermark')),
        top_mm INTEGER NOT NULL CHECK(top_mm BETWEEN 12 AND 85),
        bottom_mm INTEGER NOT NULL CHECK(bottom_mm BETWEEN 12 AND 55))""")
    connection.execute('PRAGMA user_version=39')


def migrate_quote_paper(connection):
    columns = {row[1] for row in connection.execute('PRAGMA table_info(quote_design)')}
    if 'paper_size' not in columns:
        connection.execute("""ALTER TABLE quote_design ADD COLUMN paper_size TEXT NOT NULL
                              DEFAULT 'Letter' CHECK(paper_size IN ('A4','Letter','Legal'))""")
    for name in ('header_image', 'footer_image'):
        if name not in columns:
            connection.execute(f'ALTER TABLE quote_design ADD COLUMN {name} BLOB')
    connection.execute('PRAGMA user_version=40')


@dataclass(frozen=True)
class QuoteDesign(PageDesign):
    tax_id: str = ''
    ciiu: str = ''
    representative: str = ''
    location: str = ''
    website: str = ''
    phone: str = ''
    email: str = ''
    contact: str = ''
    show_logo: bool = True
    logo: bytes | None = None


@dataclass(frozen=True)
class QuoteDraft:
    customer_name: str
    lines: tuple[SaleLineInput, ...]
    valid_until: date | None = None
    customer_identification: str = ''
    customer_email: str = ''
    customer_phone: str = ''
    contact_id: int | None = None
    notes: str = ''
    vat_enabled: bool = False
    vat_rate: Decimal = Decimal('19')
    vat_included: bool = False
    shipping_enabled: bool = False
    shipping_charged_cents: int = 0
    shipping_cost_cents: int = 0
    customer_city: str = ''
    customer_address: str = ''
    additional_notes: str = ''
    photo: bytes | None = None
    discount_bps: int = 0
    discount_fixed_cents: int = 0

    def totals(self):
        return calculate_totals(self.lines, self.shipping_charged_cents, self.shipping_cost_cents,
                                Decimal(0), 0, vat_enabled=self.vat_enabled, vat_rate=self.vat_rate,
                                vat_included=self.vat_included, discount_bps=self.discount_bps,
                                discount_fixed_cents=self.discount_fixed_cents)


def quote_status(row):
    if row['sale_id'] is not None:
        return 'Convertida'
    if row['valid_until'] and row['valid_until'] < date.today().isoformat():
        return 'Vencida'
    return 'Vigente'


def conversion_payment(total_cents, mode, initial_payment_cents):
    """Importe bruto que se cobra al convertir, calculado también en la vista previa."""
    if mode == 'partial':
        if type(initial_payment_cents) is not int or initial_payment_cents <= 0:
            raise StorageError('Escribe un abono mayor que cero.')
        if initial_payment_cents >= total_cents:
            raise StorageError('El abono debe ser menor que el total. Para cobrar todo, elige «Pago completo».')
        return initial_payment_cents
    if initial_payment_cents is not None or mode not in ('pending', 'full'):
        raise StorageError('Revisa el tipo de cobro y el importe del abono.')
    if mode == 'full' and total_cents <= 0:
        raise StorageError('El total debe ser mayor que cero para registrar un cobro.')
    return total_cents if mode == 'full' else 0


class QuotesRepository:
    def __init__(self, connection):
        self.connection = connection

    def design(self):
        with operation(self.connection):
            row = self.connection.execute('SELECT * FROM quote_design WHERE id=1').fetchone()
            if row:
                return QuoteDesign(**{k: row[k] for k in row.keys() if k != 'id'})
            return None

    def save_design(self, design: QuoteDesign):
        design.validate()
        data = asdict(design)
        columns = ','.join(data)
        values = ','.join(':' + key for key in data)
        with operation(self.connection):
            self.connection.execute(f'INSERT OR REPLACE INTO quote_design(id,{columns}) VALUES(1,{values})', data)

    def list_quotes(self):
        with operation(self.connection):
            return [dict(r) for r in self.connection.execute("""
                SELECT q.*, s.id AS linked_sale, s.cancelled_at AS sale_cancelled
                FROM quotes q LEFT JOIN sales s ON s.id=q.sale_id ORDER BY q.id DESC""")]

    def get(self, key):
        with operation(self.connection):
            row = self.connection.execute("""
                SELECT q.*, COALESCE(d.customer_city,'') AS customer_city,
                    COALESCE(d.customer_address,'') AS customer_address,
                    COALESCE(d.additional_notes,'') AS additional_notes, d.photo
                FROM quotes q LEFT JOIN quote_details d ON d.quote_id=q.id WHERE q.id=?""", (key,)).fetchone()
            if not row:
                raise StorageError('La cotización ya no existe.')
            lines = self.connection.execute('SELECT * FROM quote_lines WHERE quote_id=? ORDER BY id', (key,))
            return dict(row, lines=[dict(line) for line in lines])

    def _open(self, key, revision):
        quote = self.get(key)
        if quote['sale_id'] is not None:
            raise StorageError(f"Ya se generó la venta #{quote['sale_id']} con esta cotización.")
        if revision != quote['revision']:
            raise StorageError('La cotización cambió. Vuelve a abrirla para revisar el importe.')
        return quote

    def preview(self, draft, *, key=None, revision=None):
        with operation(self.connection):
            data, details, lines = self._prepare(draft, key, revision)
            return dict(data, **details, lines=lines, id=key)

    def _prepare(self, draft, key, revision):
        if not draft.customer_name.strip():
            raise StorageError('Escribe el nombre del cliente.')
        if not draft.shipping_enabled and (draft.shipping_cost_cents or draft.shipping_charged_cents):
            raise StorageError('Activa el envío para incluir sus valores.')
        totals = draft.totals()
        issued = self._open(key, revision)['issued_on'] if key is not None else date.today().isoformat()
        if draft.valid_until and draft.valid_until.isoformat() < issued:
            raise StorageError('La vigencia debe terminar el día de emisión o después.')
        data = dict(issued_on=issued, valid_until=draft.valid_until.isoformat() if draft.valid_until else None,
                    discount_bps=draft.discount_bps, discount_cents=totals.discount_cents,
                    customer_name=draft.customer_name.strip(), customer_identification=draft.customer_identification.strip(),
                    customer_email=draft.customer_email.strip(), customer_phone=draft.customer_phone.strip(),
                    contact_id=draft.contact_id, notes=draft.notes.strip(), vat_enabled=int(draft.vat_enabled),
                    vat_rate=str(draft.vat_rate), vat_included=int(draft.vat_included), vat_cents=totals.vat_cents,
                    shipping_enabled=int(draft.shipping_enabled), shipping_charged_cents=draft.shipping_charged_cents,
                    shipping_cost_cents=draft.shipping_cost_cents, total_cents=totals.total_cents)
        details = dict(customer_city=draft.customer_city.strip(), customer_address=draft.customer_address.strip(),
                       additional_notes=draft.additional_notes.strip(), photo=draft.photo)
        lines = []
        for line in draft.lines:
            item = self.connection.execute('SELECT code,name FROM products WHERE id=? AND active=1',
                                           (line.product_id,)).fetchone()
            if not item:
                raise StorageError('Reemplaza el producto inactivo antes de guardar.')
            lines.append(dict(item, product_id=line.product_id, quantity=line.quantity,
                              unit_price_cents=line.unit_price_cents))
        return data, details, lines

    def save(self, draft, *, key=None, revision=None):
        with operation(self.connection):
            data, details, lines = self._prepare(draft, key, revision)
            if key is None:
                fields = ','.join(data)
                placeholders = ','.join(':'+field for field in data)
                key = self.connection.execute(f'INSERT INTO quotes({fields}) VALUES({placeholders})', data).lastrowid
            else:
                assignments = ','.join(f'{field}=:{field}' for field in data)
                self.connection.execute(f'UPDATE quotes SET {assignments},revision=revision+1 WHERE id=:id',
                                        dict(data, id=key))
                self.connection.execute('DELETE FROM quote_lines WHERE quote_id=?', (key,))
            self.connection.execute("""INSERT OR REPLACE INTO quote_details
                (quote_id,customer_city,customer_address,additional_notes,photo)
                VALUES(:quote_id,:customer_city,:customer_address,:additional_notes,:photo)""",
                dict(details, quote_id=key))
            self.connection.executemany("""INSERT INTO quote_lines
                (quote_id,product_id,code,name,quantity,unit_price_cents)
                VALUES(:quote_id,:product_id,:code,:name,:quantity,:unit_price_cents)""",
                [dict(line, quote_id=key) for line in lines])
            return self.get(key)

    def convert(self, key, revision, method, account_id, *, require_identification=False,
                payment_mode='pending', initial_payment_cents=None, custom_values=None):
        """La venta, su cobro inicial y el vínculo se confirman o revierten juntos."""
        with operation(self.connection):
            quote = self._open(key, revision)
            if quote_status(quote) == 'Vencida':
                raise StorageError('La cotización venció. Revisa su vigencia antes de convertirla.')
            if require_identification and not quote['customer_identification']:
                raise StorageError('Edita la cotización y agrega la cédula o NIT para crear la venta.')
            if method is None or not account_id:
                raise StorageError('Selecciona una forma de pago y una cuenta.')
            paid = conversion_payment(quote['total_cents'], payment_mode, initial_payment_cents)
            lines = tuple(SaleLineInput(r['product_id'], r['quantity'], r['unit_price_cents'])
                          for r in quote['lines'])
            draft = SaleDraft(date.today(), '', lines, method.id, account_id,
                              customer_name=quote['customer_name'], customer_identification=quote['customer_identification'],
                              customer_email=quote['customer_email'], customer_phone=quote['customer_phone'],
                              shipping_enabled=bool(quote['shipping_enabled']),
                              shipping_charged_cents=quote['shipping_charged_cents'],
                              shipping_cost_cents=quote['shipping_cost_cents'],
                              vat_enabled=bool(quote['vat_enabled']), vat_rate=Decimal(quote['vat_rate']),
                              vat_included=bool(quote['vat_included']), **discount_inputs(quote))
            receipt = ReceiptInput(draft.sold_on, account_id, commission_cents=None) if paid else None
            sale = SalesRepository(self.connection).create(
                draft, request_id=f'quote:{key}', expected_method=method, contact_id=quote['contact_id'],
                receipt=receipt, initial_payment_cents=initial_payment_cents, custom_values=custom_values)
            if sale['total_cents'] != quote['total_cents']:
                raise StorageError('El total cambió. Revisa los precios y el IVA de la cotización.')
            self.connection.execute('UPDATE quotes SET sale_id=?,revision=revision+1 WHERE id=?',
                                    (sale['id'], key))
            return sale
