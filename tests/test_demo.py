from datetime import date
import pytest
from mi_negocio.demo import seed, session
from mi_negocio.repository import CatalogRepository
from mi_negocio.sales_repository import SalesRepository
from mi_negocio.inventory_repository import InventoryRepository
from mi_negocio.home_dashboard import home_snapshot


def test_demo_has_coherent_inventory_and_cash(tmp_path):
    path = tmp_path / 'demo.sqlite3'
    manifest = seed(path)
    cat = CatalogRepository(path)
    try:
        snapshot = home_snapshot(cat, SalesRepository(cat.connection))
        assert manifest['sales'] == 174
        values = [m['value'] for m in snapshot['months']]
        assert any(b < a for a, b in zip(values, values[1:]))
        assert any(b > a for a, b in zip(values, values[1:]))
        assert manifest['expenses'] == 36
        assert snapshot['products'] == 8
        assert snapshot['services'] == 2
        assert snapshot['pending_total'] > 0
        assert snapshot['unpaid_total'] == 11000000
        assert snapshot['money']['available'] > 0
        from mi_negocio.profitability_repository import ProfitabilityRepository
        today = date.today()
        profit = ProfitabilityRepository(cat.connection).report(today.replace(day=1), today)
        assert profit['margin_cents'] is not None and profit['margin_cents'] > 0
        assert profit['unknown_count'] == 0
        assert all(row['available'] >= 0 for row in InventoryRepository(cat.connection).rows())
        assert cat.connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not cat.connection.execute('PRAGMA foreign_key_check').fetchall()
    finally:
        cat.close()
    before = path.read_bytes()
    with pytest.raises(ValueError):
        seed(path)
    assert path.read_bytes() == before


def test_reset_preserves_previous_session_and_rejects_escape(tmp_path):
    first = session(tmp_path)
    marker = first / 'keep.txt'
    marker.write_text('conservar')
    pointer = tmp_path / 'current.txt'
    pointer.write_text(first.name)
    assert session(tmp_path) == first
    second = session(tmp_path, reset=True)
    assert second != first and marker.read_text() == 'conservar'
    pointer.write_text('../elsewhere')
    with pytest.raises(ValueError):
        session(tmp_path)


def test_demo_can_start_on_first_day_of_year(tmp_path):
    manifest = seed(tmp_path / 'january.sqlite3', date(2026, 1, 1))
    assert manifest['sales'] == 174
