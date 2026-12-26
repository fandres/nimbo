"""Render actual Qt widgets with a fresh, isolated fictional database."""
import os
from pathlib import Path
import tempfile
import sys
import json
from datetime import date

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
folder = Path(tempfile.mkdtemp(prefix='nimbo-capturas-'))
for key, child in [('XDG_DATA_HOME','data'), ('XDG_CONFIG_HOME','config'), ('XDG_CACHE_HOME','cache')]:
    os.environ[key] = str(folder / child)
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from mi_negocio.app import configure_identity
from mi_negocio.demo import seed
from mi_negocio.repository import CatalogRepository
from mi_negocio.ui.main_window import MainWindow
from mi_negocio.ui.preferences import DisplayPreferences

app = QApplication([])
configure_identity(app)
manifest = seed(folder / 'demo.sqlite3')
preferences = DisplayPreferences(QSettings(str(folder / 'demo.ini'), QSettings.IniFormat))
preferences.set_business_name('Papel y Punto · DEMO')
repository = CatalogRepository(folder / 'demo.sqlite3')
window = MainWindow(repository, logo_path=folder/'no-logo.png', preferences=preferences)
window.resize(1440, 1000)
window.show()
output = ROOT / 'docs/capturas/papeleria'
output.mkdir(parents=True, exist_ok=True)

def capture(name):
    app.processEvents()
    QTest.qWait(300)
    assert window.grab().save(str(output / (name + '.png')))

for page, name in [('home','inicio'), ('catalog','catalogo'), ('inventory','inventario'), ('purchases','compras'), ('expenses','gastos'), ('money','dinero')]:
    window.navigate(page)
    capture(name)
window.navigate('sales')
window.sales_page.show_period(date.today().replace(month=1,day=1), date.today())
window.sales_page.tabs.setCurrentIndex(1)
capture('ventas')
window.sales_page.tabs.setCurrentIndex(2)
capture('hoja-ventas')
window.sales_page.tabs.setCurrentIndex(0)
capture('resumen-ventas')
templates = window.sales_page.template_button.store
products = {p.code: p for p in repository.list_products(active=True)}
for title, codes in [('Kit escolar', ['P01', 'P02', 'P03']), ('Kit de dibujo', ['P05', 'P03', 'P04']), ('Resma de papel', ['P07'])]:
    lines = [dict(product_id=products[c].id, quantity=1, unit_price_cents=products[c].price_cop_cents) for c in codes]
    templates.save(title, dict(lines=lines, catalog_prices=True, method_id=None, account_id=None, vat_enabled=False, vat_included=False, vat_rate='19', discount_bps=0, discount_fixed_cents=0, shipping_enabled=False, shipping_charged_cents=0, shipping_cost_cents=0))
window.sales_page.template_button.click()
QTest.qWait(250)
panel=window.sales_page.template_button.panel
assert panel.grab().save(str(output/'plantillas.png'))
panel.close()
window.navigate('reports')
for index, name in [(0,'informe-ventas'), (3,'rentabilidad')]:
    window.reports_page.tabs.setCurrentIndex(index)
    panel = window.reports_page.panels[index]
    panel.apply_period('month')
    capture(name)
window.navigate('settings')
window.settings_page.navigate('Seguridad')
capture('seguridad')
window.settings_page.navigate('Atajos de teclado')
capture('atajos')
goals = window.settings_page.monthly_goals
window.settings_page.navigate('Metas mensuales')
for key, amount in [('sales', '1.600.000'), ('expenses', '600.000'), ('profit', '480.000')]:
    goals.enabled_goals[key].setChecked(True)
    goals.amounts[key].setText(amount)
goals.save.click()
assert preferences.monthly_goals() == {'sales': 160000000, 'expenses': 60000000, 'profit': 48000000}
capture('configuracion-metas')
window.navigate('home')
capture('metas')
manifest.update(captured_on=str(date.today()), size='1440x1000', renderer='Qt QWidget.grab, offscreen; interfaz real sin retoques')
(output/'datos.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n')
window.close()
repository.close()
print(output)
