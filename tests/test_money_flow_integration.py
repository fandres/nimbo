"""Cross-module acceptance scenario using only temporary business data."""
from datetime import date
from decimal import Decimal
import pytest

from mi_negocio.repository import CatalogRepository
from mi_negocio.catalog import ProductInput, validate_product
from mi_negocio.settings_repository import SettingsRepository
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.sales import PaymentMethod, SaleDraft, SaleLineInput, ReceiptInput, money
from mi_negocio.quick_entries import QuickEntriesRepository
from mi_negocio.money_repository import MoneyRepository
from mi_negocio.expenses_repository import ExpensesRepository
from mi_negocio.home_dashboard import home_snapshot
from mi_negocio.attachments import AttachmentsRepository
from mi_negocio.backup_archive import create_backup
from mi_negocio.backup_restore import prepare_restore, apply_restore
from mi_negocio.storage import StorageError
from mi_negocio.ui.sales_report import build_sales_report
from mi_negocio.ui.expenses_report import build_expenses_report
from mi_negocio.ui.money_report import build_money_report


def test_cash_flow_reports_and_full_restore(tmp_path):
    db=tmp_path/'business'/'catalog.sqlite3'
    cat=CatalogRepository(db)
    settings=SettingsRepository(cat.connection)
    sales=SalesRepository(cat.connection)
    cash=MoneyRepository(cat.connection)
    quick=QuickEntriesRepository(cat.connection)
    today=date.today()
    accounts=settings.list_accounts()
    bank=next(a for a in accounts if a.kind=='bank')
    for account in accounts:
        cash.set_opening(account.id,today,money('1000000') if account.id==bank.id else 0)
    category=ExpensesRepository(cat.connection).categories()[0]['name']

    # Saving an incomplete row must not affect the bank or expenses.
    pending=quick.save('expenses',{'concept':'Campaña de prueba','amount':'50000'})
    assert pending['operation_id'] is None
    assert cash.summary(today,today)['available']==money('1000000')
    assert ExpensesRepository(cat.connection).summary()['total_cents']==0
    completed=quick.save('expenses',dict(pending['payload'],date=today.isoformat(),
        category=category,paid='Sí',paid_on=today.isoformat(),account=bank.name),
        pending['id'],pending['revision'])
    assert completed['operation_id']
    assert quick.save('expenses',completed['payload'],completed['id'],completed['revision'])['operation_id']==completed['operation_id']
    assert cash.summary(today,today)['available']==money('950000')
    # Keep another incomplete row to verify it survives backup without affecting totals.
    draft=quick.save('expenses',{'concept':'Por completar','amount':'999999'})

    product=cat.create(validate_product(ProductInput('FLOW','Producto de prueba','product','200000')))
    method=settings.save_method(PaymentMethod(0,'Plataforma de prueba','Prueba',Decimal(5),0))
    sale=sales.create(SaleDraft(today,'PRUEBA-1',(SaleLineInput(product.id,1,money('200000')),),
        method.id,bank.id,customer_name='Cliente de prueba',has_withholding=True,
        customer_email='cliente@example.test'),request_id='flow-sale',expected_method=method)
    before=home_snapshot(cat,sales)
    assert before['pending_total']==money('200000')
    assert before['money']['available']==money('950000')
    # Estimated commission appears in expenses, but does not leave the bank before receipt.
    assert before['expenses_total']==money('60000')
    assert before['expenses_estimated']

    receipt=ReceiptInput(today,bank.id,money('10000'))
    received=sales.confirm_receipt(sale['id'],receipt,expected_sale=sale)
    assert received['deposit_cents']==money('185000')
    with pytest.raises(StorageError):
        sales.confirm_receipt(sale['id'],receipt,expected_sale=sale)

    def verify(c):
        s=SalesRepository(c.connection);m=MoneyRepository(c.connection)
        h=home_snapshot(c,s)
        assert h['sales_total']==money('200000')
        assert h['expenses_total']==money('60000')
        assert not h['expenses_estimated']
        assert h['pending_total']==0
        assert h['money']['available']==money('1135000')
        assert h['money']['incoming']==money('185000')
        assert h['money']['outgoing']==money('50000')
        assert h['money']['net']==money('135000')
        retention=next(a for a in m.balances() if a['kind']=='withholding')
        assert retention['balance_cents']==money('5000')
        assert QuickEntriesRepository(c.connection).get(draft['id'])['operation_id'] is None
        expense_rows=ExpensesRepository(c.connection).list_movements()
        assert sum(r['amount_cents'] for r in expense_rows)==money('60000')
        sale_html=build_sales_report(s.list_sales(),[])
        assert '200.000,00' in sale_html and '5.000,00' in sale_html
        expense_html=build_expenses_report(expense_rows,[])
        assert '60.000,00' in expense_html
        cash_html=build_money_report(m.movements(),today,today,'Todas las cuentas')
        assert '185.000,00' in cash_html and '135.000,00' in cash_html
        assert c.connection.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert not c.connection.execute('PRAGMA foreign_key_check').fetchall()

    verify(cat)
    document=tmp_path/'invoice.xml';document.write_text('<factura>Prueba sin datos reales</factura>')
    attachments=AttachmentsRepository(cat.connection)
    attachments.add('sale',sale['id'],document)
    backup=tmp_path/'full-backup.nimbo'
    create_backup(cat.connection,backup,{'sales/vat_enabled_default':False}, password='prueba de respaldo')

    # Changes after backup must disappear only from the restored test copy.
    sales.cancel(sale['id'],'Prueba de restauración')
    assert cash.summary(today,today)['available']==money('950000')
    safety=prepare_restore(cat.connection,backup,{'sales/vat_enabled_default':True}, password='prueba de respaldo', safety_password='otra clave de prueba')
    assert safety.is_file()
    cat.close()
    preferences={}
    apply_restore(db,lambda values:preferences.update(values))
    restored=CatalogRepository(db)
    verify(restored)
    assert preferences['sales/vat_enabled_default'] is False
    docs=AttachmentsRepository(restored.connection)
    assert docs.path(docs.list('sale',sale['id'])[0]).read_bytes()==document.read_bytes()
    restored.close()
