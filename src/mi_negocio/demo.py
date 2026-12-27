"""Datos ficticios de demostración. Nunca utiliza la ubicación del negocio real."""
from datetime import date, timedelta
from pathlib import Path
import json
import uuid

PRODUCTS = (
    ('P01', 'Cuaderno universitario', 8000, 4500),
    ('P02', 'Bolígrafo azul', 1500, 700),
    ('P03', 'Lápiz negro', 1000, 400),
    ('P04', 'Borrador', 800, 300),
    ('P05', 'Caja de colores', 12000, 7000),
    ('P06', 'Carpeta', 3000, 1200),
    ('P07', 'Resma de papel', 24000, 17000),
    ('P08', 'Pegante', 4000, 2000),
    ('S01', 'Impresión blanco y negro', 300, 0),
    ('S02', 'Anillado', 6000, 0),
)


def month_start(today, offset):
    number = today.year * 12 + today.month - 1 + offset
    return date(number // 12, number % 12 + 1, 1)


def seed(path, today=None):
    from .repository import CatalogRepository
    from .catalog import ProductInput, validate_product
    from .settings_repository import SettingsRepository
    from .sales import SaleDraft, SaleLineInput, ReceiptInput
    from .sales_repository import SalesRepository
    from .purchases import PurchaseDraft, PurchaseLineInput
    from .purchases_repository import PurchasesRepository
    from .purchase_receipts_repository import PurchaseReceiptsRepository
    from .inventory_repository import InventoryRepository
    from .money_repository import MoneyRepository
    from .expenses import ExpenseDraft
    from .expenses_repository import ExpensesRepository
    from .quick_entries import QuickEntriesRepository
    today = today or date.today()
    path = Path(path)
    if path.exists():
        raise ValueError('La demostración solo se genera en una base nueva.')
    cat = CatalogRepository(path)
    try:
        c = cat.connection
        settings = SettingsRepository(c)
        cash = MoneyRepository(c)
        bank = next(a for a in settings.list_accounts() if a.kind == 'bank')
        wallet = next(a for a in settings.list_accounts() if a.kind == 'cash')
        start = month_start(today, -5)
        for a in settings.list_accounts():
            cash.set_opening(a.id, start, 800000000 if a.id == bank.id else 50000000 if a.id == wallet.id else 0)
        products = [cat.create(validate_product(ProductInput(code, name,
            'service' if code.startswith('S') else 'product', str(price))))
            for code, name, price, cost in PRODUCTS]
        inventory = InventoryRepository(c)
        preview = inventory.preview()
        inventory.initialize('physical', {r['id']: 0 for r in preview['rows']}, expected_token=preview['token'])
        purchases = PurchasesRepository(c)
        sales = SalesRepository(c)
        expenses = ExpensesRepository(c)
        categories = {name: expenses.save_category(None, name) for name in
            ('Arriendo', 'Servicios públicos', 'Conectividad', 'Publicidad', 'Transporte', 'Materiales')}
        methods = settings.list_methods()
        transfer = next(m for m in methods if m.name == 'Transferencia')
        effective = next(m for m in methods if m.name == 'Efectivo')
        customers = ('Ana Torres (demo)', 'Luis Rojas (demo)', 'Academia Horizonte (demo)', 'Diana Ruiz (demo)')
        for month in range(6):
            first = month_start(today, month - 5)
            restock = (60, 35, 25, 40, 30, 35)[month]
            purchase = purchases.create(PurchaseDraft(first,
                ('Distribuidora Escolar (demo)' if month % 2 else 'Papeles del Centro (demo)'),
                f'DEMO-C{month+1}', tuple(PurchaseLineInput(p.id, restock, spec[3]*100)
                    for p, spec in zip(products[:8], PRODUCTS[:8])), costs_complete=True), request_id=f'demo-purchase-{month}')
            PurchaseReceiptsRepository(c).receive(purchase['id'], first, expected_revision=purchase['revision'])
            cash.add('purchase_payment', first, sum(p[3]*restock*100 for p in PRODUCTS[:8]),
                'Mercancía de papelería (demo)', from_account=bank.id,
                request_id=f'demo-payment-{month}', purchase_id=purchase['id'], purchase_category='merchandise')
            for index in range((26, 32, 23, 35, 28, 30)[month]):
                day = min(first + timedelta(days=1 + index % 26), today)
                item = index % 8
                quantity = (5, 6, 4, 7, 5, 6)[month]
                method, account = (effective, wallet) if index % 2 else (transfer, bank)
                pending = month == 5 and index in (0, 2)
                partial = pending and index == 0
                due = max(day, today - timedelta(days=1)) if partial else (
                    today + timedelta(days=4) if pending else None)
                lines = (SaleLineInput(products[item].id, quantity, PRODUCTS[item][2]*100),)
                # Last month has traceable merchandise margins; earlier months
                # also demonstrate services whose direct cost is not recorded.
                if month < 5 and index % 3 == 0:
                    lines += (SaleLineInput(products[8 + index % 2].id,
                        10 if index % 2 == 0 else 1, PRODUCTS[8 + index % 2][2]*100),)
                sales.create(SaleDraft(day, f'DEMO-V{month+1}-{index+1}', lines, method.id, account.id,
                    due_on=due, customer_name=customers[index % 4], customer_email=f'cliente{index % 4}@example.test'),
                    request_id=f'demo-sale-{month}-{index}', expected_method=method,
                    receipt=None if pending and not partial else ReceiptInput(day, account.id, 0),
                    initial_payment_cents=2400000 if partial else None)
            monthly_expenses = [('Arriendo', 350000, 'Arriendo'),
                ('Internet', 60000, 'Conectividad'),
                ('Energía y agua', (78000, 85000, 72000, 98000, 81000, 89000)[month], 'Servicios públicos'),
                ('Publicidad', (35000, 70000, 20000, 90000, 45000, 35000)[month], 'Publicidad'),
                ('Transporte de mercancía', (28000, 35000, 22000, 42000, 26000, 32000)[month], 'Transporte'),
                ('Tinta y materiales de impresión', (55000, 95000, 40000, 115000, 65000, 75000)[month], 'Materiales')]
            for index, (concept, amount, category_name) in enumerate(monthly_expenses):
                day = min(first + timedelta(days=3+index), today)
                unpaid = month == 5 and index in (3, 5)
                expenses.save(ExpenseDraft(concept+' (demo)', amount*100, day, categories[category_name],
                    paid_on=None if unpaid else day, account_id=None if unpaid else bank.id,
                    due_on=today+timedelta(days=4) if unpaid else None), request_id=f'demo-expense-{month}-{index}')
        inventory.set_minimum(products[0].id, 100)
        inventory.set_minimum(products[1].id, 60)
        QuickEntriesRepository(c).save('expenses', {'concept': 'Bolsas para pedidos (demo)', 'amount': '18000'})
        result = {'business': 'Papel y Punto — DEMOSTRACIÓN', 'as_of': str(today),
                  'products': 8, 'services': 2, 'sales': len(sales.list_sales()), 'purchases': 6,
                  'pending_sales': 2, 'pending_expenses': 2, 'expenses': 36, 'incomplete_expenses': 1}
        assert c.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not c.execute('PRAGMA foreign_key_check').fetchall()
        return result
    finally:
        cat.close()


def session(root, reset=False):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    pointer = root / 'current.txt'
    if pointer.exists() and not reset:
        name = pointer.read_text().strip()
        target = (root / name).resolve()
        if target.parent != root or not name.startswith('session-') or not target.is_dir():
            raise ValueError('La sesión de demostración no es válida.')
        return target
    target = root / ('session-' + uuid.uuid4().hex)
    target.mkdir()
    return target


def main():
    import argparse
    import os
    parser = argparse.ArgumentParser(description='Papelería ficticia independiente y reiniciable')
    parser.add_argument('--reiniciar', action='store_true')
    parser.add_argument('--preparar', action='store_true', help='Crear datos sin abrir la ventana')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2] / 'build' / 'demo-papeleria'
    folder = session(root, args.reiniciar)
    os.environ['XDG_DATA_HOME'] = str(folder / 'data')
    os.environ['XDG_CONFIG_HOME'] = str(folder / 'config')
    os.environ['XDG_CACHE_HOME'] = str(folder / 'cache')
    if args.preparar:
        os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    from PySide6.QtWidgets import QApplication, QLabel
    from .app import configure_identity, data_directory
    app = QApplication([])
    configure_identity(app)
    database = data_directory() / 'catalog.sqlite3'
    if not database.is_relative_to(folder):
        raise RuntimeError('No se pudo aislar la carpeta de demostración.')
    from .instance_lock import DatabaseInstanceLock
    with DatabaseInstanceLock(database):
        from .backup_preferences import BackupPreferences
        from .backup_restore import recover_restore, apply_restore
        preferences = BackupPreferences()
        recover_restore(database, preferences.apply)
        if not database.exists():
            manifest = seed(database)
            (folder / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
        (root / 'current.txt').write_text(folder.name)
        print(f'Demostración: {folder}', flush=True)
        if args.preparar:
            return 0
        from .repository import CatalogRepository
        from .ui.main_window import MainWindow
        cat = CatalogRepository(database)
        pending_restore = False
        try:
            window = MainWindow(cat)
            def request_restore():
                nonlocal pending_restore
                pending_restore = True
                window.close()
                app.quit()
            window.settings_page.backup_page.restore_requested.connect(request_restore)
            for label in window.findChildren(QLabel):
                if label.text() == 'Mi negocio':
                    label.setText('Papel y Punto\nDEMO')
                    label.setToolTip('Demostración con datos ficticios; independiente de tu negocio real.')
            window.show()
            result = app.exec()
        finally:
            cat.close()
        if pending_restore:
            apply_restore(database, preferences.apply)
        return result


if __name__ == '__main__':
    raise SystemExit(main())
