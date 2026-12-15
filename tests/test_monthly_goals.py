from datetime import date

import pytest
from PySide6.QtCore import QSettings

from mi_negocio.backup_archive import BackupError, portable_preferences
from mi_negocio.backup_preferences import BackupPreferences
from mi_negocio.expenses import ExpenseDraft
from mi_negocio.expenses_repository import ExpensesRepository
from mi_negocio.home_dashboard import home_snapshot
from mi_negocio.monthly_goals import progress
from mi_negocio.profitability_repository import ProfitabilityRepository
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.ui.main_window import MainWindow
from mi_negocio.ui.monthly_goals import GoalProgress
from mi_negocio.ui.preferences import DisplayPreferences
from test_fifo_repository import valued_buy
from test_inventory_repository import ctx, start, sell, buy


@pytest.fixture
def prefs(tmp_path):
    return DisplayPreferences(QSettings(str(tmp_path / 'goals.ini'), QSettings.IniFormat))


def test_goals_are_optional_portable_and_keep_integer_precision(prefs, tmp_path):
    assert not prefs.monthly_goals()
    goals = dict(sales=5_000_000_001, profit=12345)
    prefs.set_monthly_goals(goals)
    restored = DisplayPreferences(QSettings(str(tmp_path / 'restored.ini'), QSettings.IniFormat))
    backup = BackupPreferences(restored.settings)
    backup.apply(BackupPreferences(prefs.settings).export())
    assert restored.monthly_goals() == goals
    for invalid in (-1, True, '2.5', '9223372036854775808'):
        with pytest.raises(BackupError):
            portable_preferences({'home/profit_goal_cents': invalid})
    backup.apply({'business/name': 'Anterior'})
    assert not restored.monthly_goals()
    with pytest.raises(ValueError):
        prefs.set_monthly_goals({'sales': 1, 'profit': -100})
    assert prefs.monthly_goals() == goals


def test_profit_only_requested_when_enabled_and_uses_current_month(ctx, monkeypatch):
    cat, product, _, inv = ctx
    start(inv)
    valued_buy(cat, product, 1, 40, 'lot')
    sell(cat, product)
    expenses = ExpensesRepository(cat.connection)
    expenses.save(ExpenseDraft('Publicidad', 20, date.today(), expenses.categories()[0]['id']), request_id='ad')
    sales = SalesRepository(cat.connection)
    assert home_snapshot(cat, sales, include_profit=True)['profit_total'] == 40
    old = home_snapshot(cat, sales, date(2020, 2, 29), include_profit=True)
    assert old['profit_total'] == old['expenses_total'] == old['sales_total'] == 0
    monkeypatch.setattr(ProfitabilityRepository, 'report', lambda *args: pytest.fail('Consulta no solicitada'))
    assert home_snapshot(cat, sales)['profit_total'] is None


def test_limits_never_round_up_early_and_losses_have_no_fill(qtbot):
    assert progress(99999, 100000) < 1000
    widget = GoalProgress('expenses')
    qtbot.addWidget(widget)
    widget.display(8000, 10000)
    assert 'Disponible $ 20,00' == widget.detail.text() and widget.bar.value() == 800
    widget.display(10000, 10000)
    assert 'Límite alcanzado' == widget.detail.text()
    widget.display(11500, 10000)
    assert 'Exceso de $ 15,00' == widget.detail.text() and widget.bar.value() == 1000
    assert '115 %' in widget.caption.text() and '#b4232d' in widget.detail.styleSheet()
    profit = GoalProgress('profit')
    qtbot.addWidget(profit)
    profit.display(-1000, 5000)
    assert 'Faltan $ 60,00' == profit.detail.text() and profit.bar.value() == 0
    profit.display(5000, 5000)
    assert profit.detail.text() == 'Meta alcanzada'


def test_settings_save_and_open_profit_report_for_missing_costs(qtbot, ctx, prefs):
    cat, product, *_ = ctx
    sell(cat, product)
    window = MainWindow(cat, preferences=prefs)
    qtbot.addWidget(window)
    window.show()
    home = window.home_page
    assert all(g.isHidden() for g in home.goals.values()) and home.profit_card.isHidden()
    window.navigate('settings')
    page = window.settings_page
    editor = page.monthly_goals
    page.sections['General'].setCurrentWidget(editor)
    for toggle in editor.enabled_goals.values():
        toggle.click()
    assert page.backup_page.has_unsaved_changes()
    editor.amounts['sales'].setText('0')
    editor.amounts['profit'].setText('1.200,50')
    editor.save.click()
    assert editor.amounts['sales'].property('invalid') and not prefs.monthly_goals()
    editor.amounts['sales'].setText('2')
    editor.enabled_goals['expenses'].click()
    editor.save.click()
    assert prefs.monthly_goals() == {'sales': 200, 'profit': 120050}
    assert not page.backup_page.has_unsaved_changes()
    window.navigate('home')
    assert home.goals['sales'].bar.value() == 500 and home.goals['expenses'].isHidden()
    assert home.profit_card.isVisible() and home.goals['profit'].bar.isHidden()
    assert 'Faltan costos' in home.goals['profit'].detail.text()
    panel = next(p for p in window.reports_page.panels if p.kind == 'profitability')
    panel.search.setText('Otro')
    panel.apply_period('previous')
    home.profit_card.click()
    assert window.pages.currentWidget() is window.reports_page
    assert window.reports_page.tabs.currentWidget() is panel and not panel.search.text()
    assert panel.start.date().toPython() == date.today().replace(day=1)
    assert panel.end.date().toPython() == date.today()
    window.navigate('settings')
    editor.enabled_goals['sales'].click()
    editor.enabled_goals['profit'].click()
    editor.save.click()
    window.navigate('home')
    assert not prefs.monthly_goals() and home.profit_card.isHidden()
    assert all(g.isHidden() for g in home.goals.values())


def test_provisional_profit_is_labelled(qtbot, ctx, prefs):
    cat, product, _, inv = ctx
    start(inv)
    buy(cat, product)
    sell(cat, product)
    prefs.set_monthly_goals({'profit': 10000})
    window = MainWindow(cat, preferences=prefs)
    qtbot.addWidget(window)
    assert 'Provisional' in window.home_page.profit_value.text()
