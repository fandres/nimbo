from datetime import date

import pytest

from mi_negocio.expenses import ExpenseDraft
from mi_negocio.expenses_repository import ExpensesRepository
from mi_negocio.monthly_expenses import MonthlyExpenses, MonthlyRowError
from mi_negocio.repository import CatalogRepository

DAY = date(2024, 3, 18)
MONTH = '2024-03'


@pytest.fixture
def repos(tmp_path):
    cat = CatalogRepository(tmp_path / 'db')
    monthly = MonthlyExpenses(cat.connection)
    monthly.set_enabled(True)
    try:
        yield monthly, ExpensesRepository(cat.connection)
    finally:
        cat.close()


def row(template):
    return dict(template_id=template['id'], amount_cents=6000000, paid=True,
                paid_on='2024-03-31', account_id=2)


def test_preexisting_expense_requires_decision_and_can_be_linked_once(repos):
    monthly, expenses = repos
    electricity, internet = monthly.templates()[:2]
    original = expenses.save(ExpenseDraft(' INTERNET ', 6000000, DAY, internet['category_id'], DAY, 2),
                             request_id='manual')
    with pytest.raises(MonthlyRowError) as caught:
        monthly.save(MONTH, [row(electricity), row(internet)])
    assert caught.value.row == 1
    assert not monthly.entries(MONTH)
    assert caught.value.matches[0]['id'] == original['id']
    link = dict(row(internet), link_id=original['id'], reviewed=caught.value.matches)
    records = monthly.save(MONTH, [row(electricity), link])
    assert records[internet['id']]['expense_id'] == original['id']
    assert records[internet['id']]['record']['paid_on'] == '2024-03-18'
    assert monthly.connection.execute('SELECT count(*) FROM expenses').fetchone()[0] == 2


def test_another_payment_can_be_confirmed_but_a_changed_match_must_be_reviewed_again(repos):
    monthly, expenses = repos
    internet = monthly.templates()[1]
    first = expenses.save(ExpenseDraft('Internet', 1000, DAY, 1), request_id='manual')
    with pytest.raises(MonthlyRowError) as caught:
        monthly.save(MONTH, [row(internet)])
    confirmed = dict(row(internet), reviewed=caught.value.matches)
    expenses.save(ExpenseDraft('Internet', 2000, DAY, 1), expense_id=first['id'], expected_revision=1)
    with pytest.raises(MonthlyRowError) as changed:
        monthly.save(MONTH, [confirmed])
    records = monthly.save(MONTH, [dict(confirmed, reviewed=changed.value.matches)])
    assert records[internet['id']]['expense_id'] != first['id']


def test_cancelled_and_other_month_are_ignored(repos):
    monthly, expenses = repos
    internet = monthly.templates()[1]
    old = expenses.save(ExpenseDraft('Internet', 6000000, DAY, 1), request_id='manual')
    expenses.cancel(old['id'], 1, 'Error')
    expenses.save(ExpenseDraft('Internet', 6000000, date(2024, 2, 28), 1), request_id='earlier')
    assert monthly.save(MONTH, [row(internet)])[internet['id']]['expense_id'] != old['id']


def test_loan_installment_cannot_be_counted_twice_silently(repos):
    from mi_negocio.loans_repository import LoansRepository
    monthly, _ = repos
    loans = LoansRepository(monthly.connection)
    loan = loans.save_loan('Banco', DAY, 20000000, request_id='loan')
    key = monthly.add_template('Cuota', loan_id=loan['id'])
    loans.pay(loan['id'], DAY, 2, 6000000, 0, request_id='manual')
    with pytest.raises(MonthlyRowError) as caught:
        monthly.save(MONTH, [row({'id': key})])
    assert caught.value.matches[0]['amount_cents'] == 6000000
    assert loans.list_loans()[0]['balance_cents'] == 14000000


def test_dialog_shows_existing_and_allows_returning_without_saving(qtbot, repos, monkeypatch):
    from PySide6.QtCore import QDate
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.ui.monthly_expense_dialog import MonthlyExpenseDialog
    monthly, expenses = repos
    expenses.save(ExpenseDraft('Internet', 6000000, DAY, 1), request_id='manual')
    dialog = MonthlyExpenseDialog(monthly.connection, SettingsRepository(monthly.connection))
    qtbot.addWidget(dialog)
    dialog.month.setDate(QDate(2024, 3, 1))
    assert '60.000' in dialog.table.item(1, 6).toolTip()
    dialog.editors[1]['value'].setText('60000')
    dialog.editors[1]['account'].setCurrentIndex(1)
    monkeypatch.setattr(dialog, 'review_duplicate', lambda *args: None)
    dialog.persist()
    assert not monthly.entries(MONTH)
    assert dialog.dirty
    assert dialog.editors[1]['value'].text() == '60.000'


def test_duplicate_dialog_links_original_without_another_payment(qtbot, repos):
    from PySide6.QtCore import QDate, QTimer
    from PySide6.QtWidgets import QApplication, QPushButton
    from mi_negocio.settings_repository import SettingsRepository
    from mi_negocio.ui.monthly_expense_dialog import MonthlyExpenseDialog
    monthly, expenses = repos
    internet = monthly.templates()[1]
    original = expenses.save(ExpenseDraft('Internet', 6000000, DAY, 1, DAY, 2), request_id='manual')
    dialog = MonthlyExpenseDialog(monthly.connection, SettingsRepository(monthly.connection))
    qtbot.addWidget(dialog)
    dialog.month.setDate(QDate(2024, 3, 1))
    dialog.editors[1]['value'].setText('60000')

    def select_original():
        popup = QApplication.activeModalWidget()
        button = next((b for b in popup.findChildren(QPushButton) if b.text() == 'Usar el seleccionado'), None)
        if button and button.isEnabled():
            button.click()
        else:
            popup.reject()

    QTimer.singleShot(10, select_original)
    dialog.persist()
    assert monthly.entries(MONTH)[internet['id']]['expense_id'] == original['id']
    assert monthly.connection.execute('SELECT count(*) FROM expenses').fetchone()[0] == 1
    assert dialog.editors[1]['locked']
