"""Plantillas mensuales; los movimientos pertenecen a gastos o préstamos."""
from datetime import date
from calendar import monthrange
import json
from .storage import operation,StorageError
from .expenses import ExpenseDraft,valid_day
from .expenses_repository import ExpensesRepository,payload
from .loans_repository import LoansRepository
from .sales import check_cents
from .catalog import ValidationError


def migrate_monthly(c):
    c.execute('CREATE TABLE IF NOT EXISTS monthly_expense_settings(id INTEGER PRIMARY KEY CHECK(id=1),enabled INTEGER NOT NULL DEFAULT 0)')
    c.execute('INSERT OR IGNORE INTO monthly_expense_settings VALUES(1,0)')
    c.execute('''CREATE TABLE IF NOT EXISTS monthly_expense_templates(id INTEGER PRIMARY KEY,name TEXT NOT NULL COLLATE NOCASE UNIQUE,
        category_id INTEGER REFERENCES expense_categories(id),loan_id INTEGER REFERENCES loans(id),enabled INTEGER NOT NULL DEFAULT 1,
        CHECK((category_id IS NULL)!=(loan_id IS NULL)))''')
    c.execute('''CREATE TABLE IF NOT EXISTS monthly_expense_entries(month TEXT NOT NULL,template_id INTEGER NOT NULL REFERENCES monthly_expense_templates(id),
        draft_json TEXT NOT NULL,expense_id INTEGER REFERENCES expenses(id),loan_payment_id INTEGER REFERENCES loan_payments(id),
        PRIMARY KEY(month,template_id))''')
    c.execute('PRAGMA user_version=36')

def seed_templates(c):
    for name in ('Electricidad','Internet','Arriendo','Marketing','Intereses'):
        category=c.execute('SELECT id FROM expense_categories WHERE name_key=?',(name.casefold(),)).fetchone()
        if not category:
            key=c.execute('INSERT INTO expense_categories(name,name_key,enabled) VALUES(?,?,1)',(name,name.casefold())).lastrowid
        else:key=category[0]
        c.execute('INSERT OR IGNORE INTO monthly_expense_templates(name,category_id) VALUES(?,?)',(name,key))



class MonthlyRowError(StorageError):
    def __init__(self,row,message):super().__init__(f'Fila {row+1}: {message}');self.row=row


class MonthlyDuplicate(MonthlyRowError):
    def __init__(self, row, matches):
        super().__init__(row, 'Ya hay movimientos similares. Revísalos antes de guardar.')
        self.matches = matches


class MonthlyExpenses:
    def __init__(self,c):self.connection=c
    def enabled(self):return bool(self.connection.execute('SELECT enabled FROM monthly_expense_settings WHERE id=1').fetchone()[0])
    def set_enabled(self,value):
        with operation(self.connection):
            if value and not self.templates():seed_templates(self.connection)
            self.connection.execute('UPDATE monthly_expense_settings SET enabled=? WHERE id=1',(int(bool(value)),))
    def templates(self):return [dict(r) for r in self.connection.execute('SELECT * FROM monthly_expense_templates ORDER BY id')]
    def add_template(self,name,category_id=None,loan_id=None):
        if not name.strip() or bool(category_id)==bool(loan_id):raise StorageError('Escribe el concepto y selecciona categoría o préstamo.')
        with operation(self.connection):
            if self.connection.execute('SELECT 1 FROM monthly_expense_templates WHERE lower(name)=lower(?)',(name.strip(),)).fetchone():raise StorageError('Ya existe ese concepto.')
            return self.connection.execute('INSERT INTO monthly_expense_templates(name,category_id,loan_id) VALUES(?,?,?)',(name.strip(),category_id,loan_id)).lastrowid
    def select_template(self,key,enabled):
        with operation(self.connection):self.connection.execute('UPDATE monthly_expense_templates SET enabled=? WHERE id=?',(int(enabled),key))
    def entries(self,month):
        result={}
        for r in self.connection.execute('SELECT * FROM monthly_expense_entries WHERE month=?',(month,)):
            item=dict(r);item['draft']=json.loads(item['draft_json'])
            item['record']=ExpensesRepository(self.connection).get(item['expense_id']) if item['expense_id'] else dict(self.connection.execute('SELECT * FROM loan_payments WHERE id=?',(item['loan_payment_id'],)).fetchone()) if item['loan_payment_id'] else None
            result[item['template_id']]=item
        return result
    def matches(self, month, template, amount=None, paid_on=None):
        """Same concept, or same category and amount, including quick entries."""
        with operation(self.connection):
            if template['loan_id']:
                rows = self.connection.execute("""
                    SELECT p.id, p.paid_on AS day, p.paid_on, p.capital_cents AS amount_cents,
                           p.interest_cents, p.account_id, a.name AS account, l.name AS concept,
                           EXISTS(SELECT 1 FROM monthly_expense_entries m WHERE m.loan_payment_id=p.id) AS linked
                    FROM loan_payments p JOIN loans l ON l.id=p.loan_id JOIN accounts a ON a.id=p.account_id
                    WHERE p.loan_id=? AND p.cancelled_at IS NULL
                      AND (p.paid_on BETWEEN ? AND ? OR p.paid_on=?) ORDER BY p.id""",
                    (template['loan_id'], month+'-01', month+'-31', paid_on))
            else:
                rows = self.connection.execute("""
                    SELECT e.id, e.spent_on AS day, e.paid_on, e.amount_cents, 0 AS interest_cents,
                           e.account_id, a.name AS account, e.concept, e.revision,
                           EXISTS(SELECT 1 FROM monthly_expense_entries m WHERE m.expense_id=e.id) AS linked
                    FROM expenses e LEFT JOIN accounts a ON a.id=e.account_id
                    WHERE e.cancelled_at IS NULL AND e.spent_on BETWEEN ? AND ?
                      AND (casefold(trim(e.concept))=? OR (e.category_id=? AND e.amount_cents=?))
                    ORDER BY e.id""", (month+'-01', month+'-31', template['name'].strip().casefold(),
                                       template['category_id'], amount))
            return [dict(r) for r in rows]

    def save(self,month,rows):
        try:
            first=date.fromisoformat(month+'-01');end=min(date(first.year,first.month,monthrange(first.year,first.month)[1]),date.today())
            if first>date.today():raise ValueError()
        except ValueError:raise StorageError('Selecciona un mes actual o anterior.')
        with operation(self.connection):
            if not self.enabled():raise StorageError('Activa Gastos del mes en Configuración.')
            templates={t['id']:t for t in self.templates()};existing=self.entries(month)
            for index,row in enumerate(rows):
                try:
                    key=row['template_id'];old=existing.get(key)
                    if old and old['record']:continue
                    t=templates.get(key)
                    if not t or (not t['enabled'] and not old):raise StorageError('Este concepto ya no está habilitado. Actualiza la tabla.')
                    value=row['amount_cents'];interest=row.get('interest_cents',0);check_cents(value);check_cents(interest)
                    if not value and not interest:continue
                    paid=bool(row['paid']);paid_on=date.fromisoformat(row['paid_on']) if paid else None
                    if paid_on:
                        valid_day(paid_on,'Fecha de pago')
                        if paid_on<first:raise StorageError('La fecha de pago debe estar dentro del mes elegido o después.')
                    if not t['loan_id'] and interest:raise StorageError('Los intereses separados solo aplican a cuotas de préstamos.')
                    expense_id=loan_payment_id=None
                    request=f'monthly:{month}:{key}'
                    matches = self.matches(month, t, value, str(paid_on) if paid else None)
                    if matches and row.get('reviewed') != matches:
                        raise MonthlyDuplicate(index, matches)
                    if row.get('link_id') is not None:
                        match = next((m for m in matches if m['id'] == row['link_id']), None)
                        if not match or match['linked']:
                            raise StorageError('El movimiento ya no se puede vincular. Revisa la tabla.')
                        if t['loan_id']:
                            loan_payment_id = match['id']
                        else:
                            expense_id = match['id']
                    elif t['loan_id']:
                        if paid:
                            loan_payment_id=LoansRepository(self.connection).pay(t['loan_id'],paid_on,row['account_id'],value,interest,request_id=request,note='Cuota del mes '+month)['id']
                    else:
                        spent_on=min(end,paid_on) if paid_on else end
                        draft=ExpenseDraft(t['name'],value,spent_on,t['category_id'],paid_on,row['account_id'] if paid else None,note='Gastos del mes '+month)
                        expense_id=ExpensesRepository(self.connection).save(draft,request_id=request)['id']
                    self.connection.execute('''INSERT INTO monthly_expense_entries VALUES(?,?,?,?,?) ON CONFLICT(month,template_id)
                        DO UPDATE SET draft_json=excluded.draft_json,expense_id=excluded.expense_id,loan_payment_id=excluded.loan_payment_id''',(month,key,payload({k:v for k,v in row.items() if k not in ('reviewed','link_id')}),expense_id,loan_payment_id))
                    existing=self.entries(month)
                except MonthlyDuplicate:
                    raise
                except (StorageError,ValidationError,ValueError) as exc:raise MonthlyRowError(index,str(exc)) from exc
        return self.entries(month)
