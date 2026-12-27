from datetime import date
import pytest
from PySide6.QtCore import QDate
from test_inventory_repository import ctx
from mi_negocio.storage import StorageError


def test_monthly_atomic_unique_and_resume(ctx):
    from mi_negocio.monthly_expenses import MonthlyExpenses
    cat,*_=ctx;r=MonthlyExpenses(cat.connection)
    assert not r.enabled();r.set_enabled(True)
    a,b=r.templates()[:2];month=f'{date.today():%Y-%m}'
    row=lambda t,account:dict(template_id=t['id'],amount_cents=10000,interest_cents=0,paid=True,paid_on=str(date.today()),account_id=account)
    with pytest.raises(StorageError):r.save(month,[row(a,1),row(b,None)])
    assert cat.connection.execute('SELECT count(*) FROM expenses').fetchone()[0]==0
    r.save(month,[row(a,1)]);r.save(month,[row(a,1),row(b,1)])
    assert cat.connection.execute('SELECT count(*) FROM expenses').fetchone()[0]==2
    assert len(r.entries(month))==2
    r.set_enabled(False)
    with pytest.raises(StorageError):r.save(month,[row(a,1)])


def test_monthly_loan_separates_capital_interest(ctx):
    from mi_negocio.monthly_expenses import MonthlyExpenses
    from mi_negocio.loans_repository import LoansRepository
    cat,*_=ctx;r=MonthlyExpenses(cat.connection);r.set_enabled(True)
    loans=LoansRepository(cat.connection);loan=loans.save_loan('Banco',date.today(),100000,request_id='loan')
    key=r.add_template('Cuota banco',loan_id=loan['id'])
    month=f'{date.today():%Y-%m}'
    row=dict(template_id=key,amount_cents=20000,interest_cents=2000,paid=False,paid_on=str(date.today()),account_id=None)
    r.save(month,[row]);assert not loans.payments(loan['id'])
    r.save(month,[dict(row,paid=True,account_id=1)])
    assert loans.payments(loan['id'])[0]['capital_cents']==20000
    assert loans.list_loans()[0]['balance_cents']==80000
    assert cat.connection.execute('SELECT count(*) FROM expenses').fetchone()[0]==0


def test_monthly_ui_paid_default_common_and_reopen(qtbot,ctx):
    from mi_negocio.monthly_expenses import MonthlyExpenses
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.ui.monthly_expense_dialog import MonthlyExpenseDialog
    cat,*_=ctx;r=MonthlyExpenses(cat.connection);r.set_enabled(True)
    d=MonthlyExpenseDialog(cat.connection,SettingsRepository(cat.connection));qtbot.addWidget(d);d.show()
    assert all(e['state'].currentData() for e in d.editors)
    d.common_account.setCurrentIndex(1);d.apply_common();d.editors[0]['value'].setText('100000')
    d.persist();assert d.editors[0]['locked'] and not d.dirty
    d.persist();assert cat.connection.execute('SELECT count(*) FROM expenses').fetchone()[0]==1


def test_monthly_templates_refresh_and_disabled_history(qtbot,ctx):
    from mi_negocio.monthly_expenses import MonthlyExpenses
    from mi_negocio.ui.monthly_expense_settings import MonthlyExpenseSettings
    from mi_negocio.loans_repository import LoansRepository
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.ui.monthly_expense_dialog import MonthlyExpenseDialog
    cat,*_=ctx;r=MonthlyExpenses(cat.connection)
    widget=MonthlyExpenseSettings(cat.connection);qtbot.addWidget(widget);widget.show();widget.hide()
    loan=LoansRepository(cat.connection).save_loan('Nuevo banco',date.today(),10000,request_id='fresh')
    widget.show();assert widget.source.findData('loan:'+str(loan['id']))>=0
    r.set_enabled(True);t=r.templates()[0];month=f'{date.today():%Y-%m}'
    r.save(month,[dict(template_id=t['id'],amount_cents=100,paid=False,interest_cents=0,paid_on=str(date.today()),account_id=None)])
    r.select_template(t['id'],False)
    d=MonthlyExpenseDialog(cat.connection,SettingsRepository(cat.connection));qtbot.addWidget(d);d.month.setDate(QDate.currentDate())
    assert any(e['template']['id']==t['id'] and e['locked'] for e in d.editors)


def test_monthly_backup_preserves_links(ctx,tmp_path):
    from mi_negocio.monthly_expenses import MonthlyExpenses
    from mi_negocio.backup_archive import check_database
    cat,*_=ctx;r=MonthlyExpenses(cat.connection);r.set_enabled(True)
    t=r.templates()[0];month=f'{date.today():%Y-%m}'
    r.save(month,[dict(template_id=t['id'],amount_cents=500,paid=True,paid_on=str(date.today()),account_id=1)])
    import sqlite3
    path=tmp_path/'backup.sqlite3'
    target=sqlite3.connect(path);cat.connection.backup(target);target.close();check_database(path)
    from mi_negocio.repository import CatalogRepository
    restored=CatalogRepository(path)
    assert MonthlyExpenses(restored.connection).entries(month)[t['id']]['record']['amount_cents']==500
    restored.connection.close()


def test_monthly_button_follows_setting_and_opens_table(qtbot,ctx):
    from mi_negocio.expenses_repository import ExpensesRepository
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.ui.expenses_page import ExpensesPage
    from mi_negocio.ui.monthly_expense_settings import MonthlyExpenseSettings
    from mi_negocio.ui.monthly_expense_dialog import MonthlyExpenseDialog
    cat,*_=ctx
    page=ExpensesPage(ExpensesRepository(cat.connection),SettingsRepository(cat.connection))
    settings=MonthlyExpenseSettings(cat.connection)
    qtbot.addWidget(page);qtbot.addWidget(settings);page.show()
    settings.changed.connect(page.refresh_options)
    assert page.monthly_button.isHidden()
    settings.enabled.click()
    assert page.monthly_button.isVisible()
    page.monthly_button.click();qtbot.addWidget(page.dialog)
    assert isinstance(page.dialog,MonthlyExpenseDialog) and page.dialog.isVisible()
    assert page.dialog.table.rowCount()==5
