from datetime import date, timedelta
from test_inventory_repository import ctx, start, sell, buy
from test_fifo_repository import valued_buy
from test_inventory_outflows import take
from mi_negocio.inventory_outflows import OutflowsRepository
from mi_negocio.profitability_repository import ProfitabilityRepository
from mi_negocio.ui.profitability_report import build_profitability_report


def report(cat, query=''):
    return ProfitabilityRepository(cat.connection).report(date.today(), date.today(), query)


def test_consumption_damage_loss_once_personal_separate_and_cancel(ctx):
    cat,p,s,inv=ctx;start(inv);valued_buy(cat,p,10,10,'stock');sell(cat,p)
    a=take(cat,p,2,'consumption','a')
    take(cat,p,1,'damage','b');take(cat,p,1,'loss','c');take(cat,p,3,'personal','d')
    r=report(cat)
    assert r['margin_cents']==90 and r['expenses_cents']==0
    assert r['outflow_cost_cents']==40 and r['result_cents']==50
    assert r['outflow_totals']['personal']['cost_cents']==30
    assert len(r['outflows'])==4
    OutflowsRepository(cat.connection).cancel(a['id'],'Error')
    assert report(cat)['result_cents']==70
    assert len(report(cat)['outflows'])==3
    filtered=report(cat,'Prueba')
    assert filtered['result_cents'] is None and filtered['outflows']==[]
    assert 'Salidas de inventario' not in build_profitability_report(filtered,date.today(),date.today())


def test_unknown_personal_does_not_hide_operating_result(ctx):
    cat,p,s,inv=ctx;start(inv,{p.id:3});take(cat,p,1,'personal')
    r=report(cat)
    assert r['result_cents']==0
    assert r['outflow_totals']['personal']['cost_cents'] is None
    assert r['outflow_unknown_count']==0
    take(cat,p,1,'damage','damage')
    r=report(cat)
    assert r['margin_cents']==0 and r['result_cents'] is None
    assert r['outflow_cost_cents'] is None and r['outflow_unknown_count']==1
    html=build_profitability_report(r,date.today(),date.today())
    assert 'Costo por determinar' in html and 'salidas sin costo' in html
    assert 'Retiro para uso personal' in html


def test_provisional_outflow_and_period_without_sales(ctx):
    cat,p,s,inv=ctx;start(inv);buy(cat,p,3);take(cat,p)
    r=report(cat)
    assert r['result_cents']==-100 and r['provisional']
    assert r['outflow_totals']['consumption']['provisional']
    html=build_profitability_report(r,date.today(),date.today())
    assert 'Consumo del negocio' in html and 'Salidas de inventario' in html
    assert 'provisional' in html.lower() and 'Sin ventas' in html
    other=ProfitabilityRepository(cat.connection).report(date.today()-timedelta(days=2),date.today()-timedelta(days=1))
    assert not other['outflows'] and other['result_cents']==0


def test_html_escapes_product_and_is_readonly(ctx):
    cat,p,s,inv=ctx;start(inv,{p.id:2})
    with cat.connection:cat.connection.execute('UPDATE products SET name=? WHERE id=?',('<img src="file:///secret">',p.id))
    take(cat,p)
    before=cat.connection.total_changes
    r=report(cat);html=build_profitability_report(r,date.today(),date.today())
    assert '&lt;img' in html and '<img' not in html
    assert cat.connection.total_changes==before
