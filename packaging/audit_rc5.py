"""Auditoría local reproducible. Ejecutar con PYTHONPATH=src python packaging/audit_rc5.py."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import date
from zipfile import ZipFile

from mi_negocio.backup_archive import create_backup
from mi_negocio.backup_restore import apply_restore, prepare_restore
from mi_negocio.database import SCHEMA_VERSION
from mi_negocio.fifo_repository import reconstruct_fifo
from mi_negocio.inventory_repository import InventoryRepository
from mi_negocio.money_repository import MoneyRepository
from mi_negocio.profitability_repository import ProfitabilityRepository
from mi_negocio.repository import CatalogRepository
from mi_negocio.sales_repository import SalesRepository

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'dist/Nimbo-1.0.0-rc.5-sources.zip'
# Ejecutar exclusivamente las fuentes locales verificadas de la RC5.
EXPECTED = '84831eb19f9416a3b7826f9437260f83cb97c36fc5d3c41697f244f23d7b8f44'
DAY = date(2025, 11, 27)


def generate_original(folder):
    with SOURCE.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != EXPECTED:
            raise ValueError('El archivo de fuentes no coincide con la RC5 de referencia.')
    prefix = SOURCE.stem + '/Nimbo/src/'
    with ZipFile(SOURCE) as archive:
        for item in archive.namelist():
            if item.startswith(prefix + 'mi_negocio/') and item.endswith('.py'):
                archive.extract(item, folder)
    subprocess.run([sys.executable, '-c', '''
from datetime import date
from pathlib import Path
import json
import runpy
import sys
from mi_negocio.demo import seed
from mi_negocio.repository import CatalogRepository
from mi_negocio.backup_archive import create_backup
path = Path('original/catalog.sqlite3')
seed(path, date.fromisoformat(sys.argv[1]))
repo = CatalogRepository(path)
try:
    assert repo.connection.execute('PRAGMA user_version').fetchone()[0] == 42
    indicators = runpy.run_path(sys.argv[2])['indicators']
    Path('indicadores.json').write_text(json.dumps(indicators(repo.connection)))
    create_backup(repo.connection, Path('anterior.zip').resolve(), {})
finally:
    repo.close()
''', DAY.isoformat(), str(Path(__file__).resolve())], cwd=folder, check=True, env=dict(os.environ, PYTHONPATH=str(folder / prefix)))
    return folder / 'original/catalog.sqlite3'


def compare(original, current, version):
    with closing(sqlite3.connect(original)) as old:
        assert current.execute('PRAGMA user_version').fetchone()[0] == version
        assert current.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not current.execute('PRAGMA foreign_key_check').fetchall()
        tables = old.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
        for (table,) in tables:
            columns = ','.join(f'"{r[1]}"' for r in old.execute(f'PRAGMA table_info("{table}")'))
            sql = f'SELECT {columns} FROM "{table}" ORDER BY rowid'
            assert old.execute(sql).fetchall() == list(map(tuple, current.execute(sql))), table
        return len(tables)


def indicators(db):
    sales = SalesRepository(db).list_sales()
    stock = InventoryRepository(db).rows()
    ledger = reconstruct_fifo(db)
    assert all(ledger.available(p['id']) == p['available'] for p in stock)
    profit = ProfitabilityRepository(db).report(date(DAY.year, 1, 1), DAY)
    assert all('Servicio sin costo directo registrado' in row['reasons']
               for row in profit['rows'] if row['cost_cents'] is None)
    return dict(unknown_count=profit['unknown_count'], result_cents=profit['result_cents'], known_cost_cents=profit['known_cost_cents'],
                sales=len(sales), sold_cents=sum(s['total_cents'] for s in sales),
                pending_cents=sum(s['pending_cents'] for s in sales),
                units=sum(p['available'] for p in stock),
                balances_cents={a['id']: a['balance_cents'] for a in MoneyRepository(db).balances(DAY)},
                purchases=db.execute('SELECT COUNT(*) FROM purchases').fetchone()[0],
                expenses=db.execute('SELECT COUNT(*) FROM expenses').fetchone()[0])


def audit(folder):
    original = generate_original(folder)
    target = folder / 'migrated/catalog.sqlite3'
    target.parent.mkdir()
    shutil.copyfile(original, target)
    password = secrets.token_urlsafe(24)
    encrypted = folder / 'actual.nimbo'
    with closing(CatalogRepository(target)) as repo:
        tables = compare(original, repo.connection, SCHEMA_VERSION)
        expected = indicators(repo.connection)
        assert json.loads((folder / 'indicadores.json').read_text()) == json.loads(json.dumps(expected))
        assert expected['sales'] == 174 and expected['units'] == 821
        create_backup(repo.connection, encrypted, {}, password=password)
    backup, = target.parent.glob('catalog.sqlite3.backup-*')
    with closing(sqlite3.connect(backup)) as db:
        compare(original, db, 42)
    for archive, key in [(folder / 'anterior.zip', None), (encrypted, password)]:
        path = folder / archive.stem / 'catalog.sqlite3'
        with closing(CatalogRepository(path)) as blank:
            prepare_restore(blank.connection, archive, {}, password=key, safety_password=secrets.token_urlsafe(24))
        apply_restore(path, lambda _: None)
        with closing(CatalogRepository(path)) as restored:
            compare(original if key is None else target, restored.connection, SCHEMA_VERSION)
            assert indicators(restored.connection) == expected
    print(json.dumps(dict(original_tables=tables, schema=SCHEMA_VERSION, **expected), indent=2))


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Ejecuta la comprobación sin -O.')
    with tempfile.TemporaryDirectory(prefix='nimbo-audit-') as temp:
        audit(Path(temp))
