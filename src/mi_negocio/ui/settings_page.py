"""Configuración organizada por áreas del negocio."""
from decimal import Decimal, InvalidOperation
from PySide6.QtCore import Signal, QSignalBlocker
from ..purchases_repository import PurchasesRepository
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QGridLayout,QLineEdit,QCheckBox,QComboBox,QPushButton,QTableWidget,QTableWidgetItem,QHeaderView,QMessageBox)
from .settings_navigation import SettingsNavigation, panel
from .keyboard_shortcuts import ACTIONS, ShortcutSettings
from .sales_widgets import ToggleSwitch
from .numeric_spinbox import NumericSpinBox
from .form_validation import check, required, amount_issue, rate_issue
from ..sales import PaymentMethod, Account, money
from ..storage import StorageError
from ..catalog import ValidationError
from .sales_widgets import AmountEdit, SelectAllEdit, note, cents_text, error_text
from .carriers_editor import CarriersEditor
from .preferences import DisplayPreferences


class SettingsEditor(QWidget):
    changed=Signal()
    def __init__(self,repository,methods=True):
        super().__init__();self.setObjectName("settingsEditor");self.repository=repository;self.methods=methods;self.key=0;self.rows=[]
        root=QVBoxLayout(self)
        self.table=QTableWidget(0,3 if methods else 2)
        self.table.setHorizontalHeaderLabels(['Nombre','Comisión','Estado'] if methods else ['Cuenta','Estado'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows);self.table.setSelectionMode(QTableWidget.SingleSelection);self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(31)
        root.addWidget(self.table, 1)
        self.name=QLineEdit();self.enabled=QCheckBox('Habilitada');self.enabled.setChecked(True)
        if methods:
            self.provider=QLineEdit();self.rate=QLineEdit('0');self.fixed=AmountEdit('0');self.placement=QComboBox();self.placement.addItem('Principal','primary');self.placement.addItem('Adicional','additional');self.received=QCheckBox('Proponer dinero recibido al elegirla')
            self.tiers=();self.tiers_button=QPushButton('Tarifas por monto · 0');self.tiers_button.clicked.connect(self.edit_tiers)
        self.account_kind=QComboBox()
        if methods:
            self.account_kind.addItem('Cualquier cuenta','any')
            self.account_kind.addItem('Proponer efectivo','cash')
            self.account_kind.addItem('Solo bancos y billeteras','bank')
            form = QGridLayout()
            for i, (label, widget) in enumerate((
                ('Nombre', self.name), ('Proveedor (opcional)', self.provider),
                ('En venta rápida', self.placement), ('Comisión %', self.rate),
                ('Cargo fijo · COP', self.fixed), ('Cuentas al cobrar', self.account_kind),
            )):
                row, col = divmod(i, 3)
                widget.setAccessibleName(label)
                form.addWidget(note(label), 2 * row, col)
                form.addWidget(widget, 2 * row + 1, col)
                form.setColumnStretch(col, 1)
            root.addLayout(form)
            options = QHBoxLayout()
            options.addWidget(self.enabled)
            options.addWidget(self.received)
            options.addWidget(self.tiers_button)
            root.addLayout(options)
        else:
            form = QFormLayout()
            form.addRow('Nombre',self.name)
            self.account_kind.addItem('Banco o billetera (Nequi, Daviplata…)','bank')
            self.account_kind.addItem('Caja de efectivo','cash')
            form.addRow('Tipo de cuenta',self.account_kind)
            self.default_account=QCheckBox('Predeterminada para este tipo de cuenta')
            form.addRow(self.default_account)
            form.addRow(self.enabled);root.addLayout(form)
        buttons=QHBoxLayout();new=QPushButton('Crear nueva');self.save=QPushButton('Guardar cambios');self.save.setObjectName('primary');buttons.addWidget(new);buttons.addWidget(self.save);root.addLayout(buttons)
        self.error=note('','error');root.addWidget(self.error)
        new.clicked.connect(self.clear);self.save.clicked.connect(self.persist);self.table.itemSelectionChanged.connect(self.select)
        self.refresh()

    def refresh(self):
        try:
            self.rows=self.repository.list_methods(True) if self.methods else self.repository.list_accounts(True)
            self.table.setRowCount(len(self.rows))
            for i,row in enumerate(self.rows):
                values=[row.name]
                if self.methods: values.append(f'{row.rate_percent} % + {cents_text(row.fixed_cents)} COP'+(f' · {len(row.tiers)} tramos' if row.tiers else ''))
                values.append('Habilitada' if row.enabled else 'Deshabilitada')
                for j,value in enumerate(values): self.table.setItem(i,j,QTableWidgetItem(value))
            self.error.clear()
        except StorageError as e: self.error.setText(str(e))

    def select(self):
        i=self.table.currentRow()
        if not 0<=i<len(self.rows):return
        row=self.rows[i];self.key=row.id;self.name.setText(row.name);self.enabled.setChecked(row.enabled)
        self.account_kind.setCurrentIndex(self.account_kind.findData(row.account_kind if self.methods else row.kind))
        if not self.methods:self.default_account.setChecked(row.is_default)
        if self.methods:
            self.tiers=row.tiers;self.tiers_button.setText(f'Tarifas por monto · {len(self.tiers)}')
            self.provider.setText(row.provider);self.rate.setText(str(row.rate_percent));self.fixed.setText(cents_text(row.fixed_cents));self.placement.setCurrentIndex(self.placement.findData(row.placement));self.received.setChecked(row.default_received)

    def clear(self):
        self.table.clearSelection();self.table.setCurrentCell(-1,-1);self.key=0;self.name.clear();self.enabled.setChecked(True)
        if self.methods:
            self.tiers=();self.tiers_button.setText('Tarifas por monto · 0')
            self.provider.clear();self.rate.setText('0');self.fixed.setText('0');self.placement.setCurrentIndex(1);self.received.setChecked(False)
        self.account_kind.setCurrentIndex(0)
        if not self.methods:self.default_account.setChecked(False)
        self.error.clear();self.name.setFocus()

    def edit_tiers(self):
        from .commission_tiers import CommissionTiersDialog
        dialog=CommissionTiersDialog(self.tiers,self)
        if dialog.exec():
            self.tiers=dialog.tiers;self.tiers_button.setText(f'Tarifas por monto · {len(self.tiers)}')

    def persist(self):
        issues=[required(self.name,'el nombre')]
        if self.methods:issues.extend([rate_issue(self.rate,'Comisión porcentual',100),amount_issue(self.fixed,'Comisión fija')])
        if not check(self,issues,self.error):return
        try:
            if self.methods:
                row=self.repository.save_method(PaymentMethod(self.key,self.name.text(),self.provider.text(),Decimal(self.rate.text().replace(',','.')),money(self.fixed.text()),self.enabled.isChecked(),self.placement.currentData(),self.received.isChecked(),self.account_kind.currentData(),self.tiers))
            else: row=self.repository.save_account(Account(self.key,self.name.text(),self.enabled.isChecked(),self.account_kind.currentData(),self.default_account.isChecked()))
            self.key=row.id;self.refresh()
            for i,r in enumerate(self.rows):
                if r.id==self.key:self.table.selectRow(i);break
            self.changed.emit()
        except (StorageError,ValidationError,InvalidOperation) as e:
            self.error.setText('Escribe un porcentaje válido.' if isinstance(e,InvalidOperation) else error_text(e))


class SettingsPage(SettingsNavigation):
    settings_changed = Signal()
    sale_modes_changed = Signal()
    accounts_requested = Signal()
    loans_requested = Signal()
    stock_requested = Signal()

    def __init__(self, repository, parent=None, preferences=None):
        super().__init__(parent)
        from ..backup_archive import database_path
        from ..backup_preferences import BackupPreferences
        from ..credit_cards import CreditCardsRepository
        from ..expenses_repository import ExpensesRepository
        from ..inventory_repository import InventoryRepository
        from ..quick_entries import QuickEntriesRepository
        from ..quotes import QuotesRepository
        from ..sales_repository import SalesRepository
        from .backup_page import BackupPage
        from .business_settings import BusinessSettings
        from .credit_card_dialogs import CardSettingsWidget
        from .customer_returns import ReturnSettings
        from .expense_categories import ExpenseCategoriesEditor
        from .inventory_page import InventorySettings
        from .monthly_expense_settings import MonthlyExpenseSettings
        from .monthly_goals import MonthlyGoalsSettings
        from .purchase_concepts_editor import PurchaseConceptsEditor
        from .purchase_cost_rules_editor import PurchaseCostRulesEditor
        from .quote_design import edit_design
        from .unsaved_settings import UnsavedSettingsTracker

        self.preferences = preferences if preferences is not None else DisplayPreferences()
        db = repository.connection
        self.business = BusinessSettings(self.preferences, database_path(db).parent / 'logo.png', db)
        self.business.quotes.clicked.connect(
            lambda: edit_design(self, QuotesRepository(db), self.preferences))
        self.monthly_goals = MonthlyGoalsSettings(self.preferences)
        self.backup_page = BackupPage(db, self, BackupPreferences(self.preferences.settings))
        self.sales_management = SalesRepository(db)
        from .operation_trash import TrashSettings
        self.purchase_trash = TrashSettings(db, 'purchase')
        self.purchase_management = PurchasesRepository(db)
        self.purchase_trash.layout().insertWidget(0, self._purchase_edit_settings())
        self.expense_trash = TrashSettings(db, 'expense')
        from .custom_fields import FieldsPanel
        self.fields_panel = FieldsPanel(self.sales_management.fields)
        self.fields_panel.changed.connect(self.settings_changed)
        self.return_settings = ReturnSettings(db)
        self.carriers = CarriersEditor(repository)
        self.purchase_concepts = PurchaseConceptsEditor(db)
        self.cost_rules = PurchaseCostRulesEditor(db)
        self.inventory_settings = InventorySettings(InventoryRepository(db))
        self.expense_categories = ExpenseCategoriesEditor(ExpensesRepository(db))
        self.monthly_expenses = MonthlyExpenseSettings(db)
        self.quick_repository = QuickEntriesRepository(db)
        self.card_settings = CardSettingsWidget(CreditCardsRepository(db))
        self.method_editor = SettingsEditor(repository)
        self.account_editor = SettingsEditor(repository, False)

        editors = (self.cost_rules, self.purchase_concepts, self.expense_categories, self.card_settings,
                   self.monthly_goals, self.method_editor, self.account_editor, self.carriers)
        self.unsaved_trackers = [UnsavedSettingsTracker(editor) for editor in editors]
        self.rules_tracker = self.unsaved_trackers[0]
        self.purchase_concepts.changed.connect(self.refresh_rules)
        self.backup_page.has_unsaved_changes = lambda: any(t.dirty() for t in self.unsaved_trackers)
        for editor in (*editors, self.business, self.return_settings, self.inventory_settings, self.monthly_expenses):
            editor.changed.connect(self.settings_changed.emit)

        self.open_accounts = QPushButton('Configurar saldos iniciales →')
        self.open_accounts.clicked.connect(self.accounts_requested)
        self.account_editor.layout().addWidget(self.open_accounts)
        self.open_stock = QPushButton('Ir a Inventario →')
        self.open_stock.clicked.connect(self.stock_requested)
        self.inventory_settings.layout().insertWidget(self.inventory_settings.layout().count() - 1, self.open_stock)
        self.open_loans = QPushButton('Gestionar préstamos →')
        self.open_loans.clicked.connect(self.loans_requested)
        self.monthly_expenses.layout().addWidget(self.open_loans)

        self.category('Negocio', 'Mi negocio', 'home', ('business', '', self.business))
        self.category('Negocio', 'Documentos PDF', 'documents', ('documents', '', self._documents()))
        self.category('Negocio', 'Metas mensuales', 'goals', ('goals', '', self.monthly_goals))
        self.category('Operaciones', 'Ventas', 'sales',
                      ('sales', 'General', self._sales()), ('entry_modes', 'Registro', self._entry_modes()),
                      ('permissions', 'Permisos', self._permissions()),
                      ('carriers', 'Transportadoras', self.carriers), ('fields', 'Campos', self.fields_panel))
        self.category('Operaciones', 'Compras', 'purchases',
                      ('purchases', 'General', self._purchases()), ('purchase_trash', 'Permisos', self.purchase_trash),
                      ('costs', 'Conceptos', self.purchase_concepts),
                      ('rules', 'Por producto', self.cost_rules))
        self.category('Operaciones', 'Inventario', 'inventory', ('stock', '', self.inventory_settings))
        self.category('Operaciones', 'Gastos', 'expense',
                      ('categories', 'Categorías', self.expense_categories),
                      ('expense_trash', 'Permisos', self.expense_trash),
                      ('monthly', 'Gastos del mes', self.monthly_expenses))
        self.category('Operaciones', 'Ingreso rápido', 'table', ('quick', '', self._quick()))
        self.category('Dinero', 'Cuentas y tarjetas', 'wallet',
                      ('accounts', 'Cuentas', self.account_editor), ('cards', 'Tarjetas', self.card_settings))
        self.category('Dinero', 'Formas de pago', 'money', ('methods', '', self.method_editor))
        self.shortcuts = ShortcutSettings(self.preferences.settings)
        self.unsaved_trackers.append(UnsavedSettingsTracker(self.shortcuts))
        self.category('Sistema', 'Atajos de teclado', 'keyboard', ('shortcuts', '', self.shortcuts))
        self.shortcuts.changed.connect(self._index_shortcuts)
        from .security_settings import SecuritySettings
        self.security = SecuritySettings(database_path(db).parent)
        self.category('Sistema', 'Seguridad', 'lock', ('security', '', self.security))
        self.category('Sistema', 'Copias de seguridad', 'backup', ('backup', '', self.backup_page))
        demo = QWidget()
        box = QVBoxLayout(demo)
        box.addWidget(note('Papel y Punto', 'cardTitle'))
        box.addWidget(note('Prueba ventas, compras e informes con datos ficticios. Puedes reiniciar la papelería sin afectar tu negocio.'))
        box.addWidget(self.business.open_demo)
        box.addStretch()
        self.category('Sistema', 'Demostración', 'demo', ('demo', '', demo))
        self._index()
        self._index_shortcuts()
        self.navigate('Mi negocio')

    def _index_shortcuts(self):
        self.destinations = [d for d in self.destinations if d.section != 'shortcuts']
        for action, (label, _) in ACTIONS.items():
            key = self.shortcuts.keys[action]
            self.target('Atajos de teclado', 'shortcuts', 'Atajo para ' + label.lower(),
                        self.shortcuts.choices[action], f'{key} teclas acceso rápido shortcut')

    def refresh_rules(self):
        if not self.rules_tracker.dirty():
            self.cost_rules.refresh()
            self.rules_tracker.capture()

    def _documents(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.addWidget(note('Comprobantes y estados de cuenta', 'cardTitle'))
        box.addWidget(note('Personaliza el contacto, el logo, los mensajes y el papel para ventas, pagos y estados de cuenta.'))
        box.addWidget(self.business.receipts)
        box.addSpacing(12)
        box.addWidget(note('Cotizaciones', 'cardTitle'))
        box.addWidget(note('Configura los datos de la empresa, el logo, el fondo y los marcos de tus propuestas.'))
        box.addWidget(self.business.quotes)
        box.addWidget(self.business.document_status)
        box.addStretch()
        return page

    def _sales(self):
        page = QWidget()
        page.setProperty('separatePanels', True)
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        card, box = panel()
        layout.addWidget(card)
        box.addWidget(note('Al crear una venta', 'cardTitle'))
        self.require_identification = ToggleSwitch('Exigir cédula o NIT del cliente')
        self.require_identification.setChecked(self.preferences.require_sale_identification())
        self.require_identification.toggled.connect(self._save_sale_preference)
        self.vat_sales = ToggleSwitch('Activar IVA por defecto')
        self.vat_sales.setChecked(self.preferences.vat_default('sales'))
        self.vat_sales.toggled.connect(lambda checked: self._save_vat_preference('sales', checked))
        self.require_retention = ToggleSwitch('Exigir factura y correo cuando haya retención')
        self.require_retention.setChecked(self.preferences.require_retention_documents())
        self.require_retention.toggled.connect(self._save_retention_preference)
        self.sale_options_error = note('', 'error')
        for widget in (self.require_identification, self.vat_sales, self.require_retention):
            widget.trailing = True
            box.addWidget(widget)
        box.addWidget(self.sale_options_error)
        returns, policy = panel()
        policy.addWidget(self.return_settings)
        layout.addWidget(returns)
        layout.addStretch()
        return page

    def _entry_modes(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(note('Cómo registrar ventas', 'cardTitle'))
        layout.addWidget(note('Elige los accesos que quieres ver. Los cambios se guardan en este equipo.'))
        self.sale_modes = {}
        for key, title, hint in (
            ('form', 'Formulario de nueva venta', 'Completa una venta paso a paso con el botón «Nueva venta».'),
            ('sheet', 'Tabla de ventas registradas', 'Escribe por filas o pega desde Excel. Al ocultarla se conservan los pendientes.'),
            ('templates', 'Plantillas de venta', 'Usa tus productos y kits frecuentes. Al ocultarlas se conservan las plantillas.'),
        ):
            toggle = ToggleSwitch(title)
            toggle.trailing = True
            toggle.setChecked(self.preferences.sale_mode_enabled(key))
            toggle.toggled.connect(lambda enabled, mode=key: self._save_sale_mode(mode, enabled))
            self.sale_modes[key] = toggle
            layout.addWidget(toggle)
            layout.addWidget(note(hint))
        self.sale_mode_status = note('', 'fieldHeading')
        layout.addWidget(self.sale_mode_status)
        self._describe_sale_mode()
        layout.addStretch()
        return page

    def _describe_sale_mode(self):
        mode = self.preferences.preferred_sale_mode()
        self.sale_mode_status.setText(
            f'Inicio y el atajo de nueva venta abrirán «{self.sale_modes[mode].text()}».'
            if mode else 'Los tres accesos están ocultos. Puedes seguir consultando Movimientos y Cotizaciones.')

    def _save_sale_mode(self, mode, enabled):
        try:
            self.preferences.set_sale_mode(mode, enabled)
        except OSError as error:
            toggle = self.sale_modes[mode]
            with QSignalBlocker(toggle):
                toggle.setChecked(not enabled)
            self.sale_mode_status.setText(str(error))
            return
        self._describe_sale_mode()
        self.sale_modes_changed.emit()

    def _permissions(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.addWidget(note('Gestión de ventas guardadas', 'cardTitle'))
        self.sale_permissions = {}
        permissions = self.sales_management.permissions()
        for action, title in [('cancel', 'Permitir anular ventas y conservar su historial'),
                              ('edit', 'Permitir editar ventas, productos, cantidades y precios'),
                              ('delete', 'Permitir enviar ventas a la papelera')]:
            control = ToggleSwitch(title)
            control.setChecked(permissions[action])
            self.sale_permissions[action] = control
            box.addWidget(control)
            control.toggled.connect(lambda enabled, a=action: self._save_sale_permission(a, enabled))
        row = QHBoxLayout()
        row.addWidget(note('Días en la papelera de ventas'))
        self.trash_days = NumericSpinBox()
        self.trash_days.setRange(1, 365)
        self.trash_days.setAccessibleName('Días en la papelera de ventas')
        self.trash_days.setValue(self.sales_management.trash.days())
        self.trash_days.setKeyboardTracking(False)
        self.trash_days.valueChanged.connect(self._save_trash_days)
        row.addWidget(self.trash_days)
        row.addStretch()
        box.addLayout(row)
        box.addWidget(note('Se aplica a las próximas eliminaciones. Al vencer el plazo se borran la venta y sus cobros. Anular conserva el historial.'))
        box.addWidget(note('Plazo para editar productos de una venta', 'cardTitle'))
        row = QHBoxLayout()
        self.edit_window = QComboBox()
        self.edit_window.addItem('Hasta el cierre del día de la venta', 'end_day')
        self.edit_window.addItem('24 horas desde el registro', 'hours24')
        self.edit_window.addItem('Días calendario, incluido el día de la venta', 'days')
        self.edit_days = NumericSpinBox()
        self.edit_days.setRange(1, 365)
        self.edit_days.setAccessibleName('Días de edición')
        self.edit_days.setKeyboardTracking(False)
        row.addWidget(self.edit_window, 1)
        row.addWidget(self.edit_days)
        box.addLayout(row)
        self.allow_paid_products = ToggleSwitch('Permitir agregar productos después de un cobro o abono')
        box.addWidget(self.allow_paid_products)
        box.addWidget(note('El plazo se aplica también a ventas anteriores. El cierre manual es definitivo. '
                           'Los cobros pendientes siguen disponibles al cerrar.'))
        self._load_edit_policy()
        self.edit_window.currentIndexChanged.connect(self._save_edit_policy)
        self.edit_days.valueChanged.connect(self._save_edit_policy)
        self.allow_paid_products.toggled.connect(self._save_edit_policy)
        self.permission_error = note('', 'error')
        box.addWidget(self.permission_error)
        box.addStretch()
        return page

    def _purchases(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.addWidget(note('IVA en compras', 'cardTitle'))
        self.vat_purchases = ToggleSwitch('Activar IVA al agregar un producto comprado')
        self.vat_purchases.setChecked(self.preferences.vat_default('purchases'))
        self.vat_purchases.toggled.connect(lambda checked: self._save_vat_preference('purchases', checked))
        box.addWidget(self.vat_purchases)
        box.addWidget(note('La tarifa sugerida se puede cambiar en cada compra. Los pedidos anteriores se conservan.'))
        row = QHBoxLayout()
        row.addWidget(note('Tarifa inicial de IVA · %'))
        self.purchase_vat_rate = SelectAllEdit(str(self.preferences.purchase_vat_rate()))
        self.purchase_vat_rate.setMaximumWidth(120)
        row.addWidget(self.purchase_vat_rate)
        save = QPushButton('Guardar tarifa de compras')
        save.clicked.connect(self._save_rate)
        row.addWidget(save)
        row.addStretch()
        box.addLayout(row)
        self.vat_error = note('', 'error')
        box.addWidget(self.vat_error)
        box.addWidget(note('Visualización', 'cardTitle'))
        self.monthly_purchases = ToggleSwitch('Mostrar el total comprado en el mes actual')
        self.monthly_purchases.setChecked(self.preferences.show_monthly_purchases())
        self.monthly_purchases.toggled.connect(self._save_display_preference)
        box.addWidget(self.monthly_purchases)
        box.addWidget(note('Incluye mercancía y costos de los pedidos vigentes del mes, sin aplicar los filtros del listado.'))
        self.display_error = note('', 'error')
        box.addWidget(self.display_error)
        box.addStretch()
        return page

    def _save_rate(self):
        if not check(self, [rate_issue(self.purchase_vat_rate, 'IVA', 100)], self.vat_error):
            return
        try:
            self.preferences.set_purchase_vat_rate(Decimal(self.purchase_vat_rate.text().replace(',', '.')))
            self.vat_error.clear()
            self.settings_changed.emit()
        except (OSError, ValidationError) as exc:
            self.vat_error.setText(str(exc))

    def _quick(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.addWidget(note('Filas incompletas', 'cardTitle'))
        box.addWidget(note('Puedes guardar ventas y gastos incompletos. Quedan en rojo en Movimientos hasta que los completes.'))
        self.quick_provisional = ToggleSwitch('Mostrar importes provisionales en informes')
        self.quick_provisional.setChecked(self.quick_repository.include_provisional())
        box.addWidget(self.quick_provisional)
        box.addWidget(note('Los importes conocidos aparecen por separado. Nunca se suman a las operaciones confirmadas ni afectan dinero o inventario.'))
        self.quick_error = note('', 'error')
        box.addWidget(self.quick_error)
        box.addStretch()
        self.quick_provisional.toggled.connect(self._save_quick)
        return page

    def _save_quick(self, value):
        try:
            self.quick_repository.set_include_provisional(value)
            self.quick_error.clear()
            self.settings_changed.emit()
        except StorageError as exc:
            self.quick_error.setText(str(exc))
            self.quick_provisional.blockSignals(True)
            self.quick_provisional.setChecked(not value)
            self.quick_provisional.blockSignals(False)

    def _index(self):
        """Incluye términos de los diálogos sin ejecutarlos al buscar."""
        b, pay, bank = self.business, self.method_editor, self.account_editor
        entries = {
            'business': [
                ('Nombre del emprendimiento', b.name, 'empresa identidad'),
                ('Logo del emprendimiento', b.upload, 'imagen marca cargar cambiar quitar'),
                ('Datos de la empresa para cotizaciones', b.contact, 'nit cédula ciiu contacto teléfono correo web dirección ubicación red social'),
            ],
            'documents': [
                ('Comprobantes de venta y pago', b.receipts, 'recibo factura contacto mensaje logo fondo marco papel tamaño carta legal A4 agua márgenes'),
                ('Estado de cuenta de clientes', b.receipts, 'cartera mensaje diseño'),
                ('Personalizar cotizaciones', b.quotes, 'cotización logo fondo marco papel tamaño carta legal A4 márgenes agua'),
            ],
            'goals': [(toggle.text(), toggle, 'objetivos inicio indicador ' + ('ganancia' if key == 'profit' else ''))
                      for key, toggle in self.monthly_goals.enabled_goals.items()],
            'sales': [
                ('Exigir cédula o NIT', self.require_identification, 'identificación documento cliente'),
                ('Activar IVA al crear una venta', self.vat_sales, 'impuesto predeterminado'),
                ('Factura y correo con retención', self.require_retention, 'retenciones requisitos'),
                ('Plazo para aceptar devoluciones', self.return_settings.days, 'días devolución clientes'),
                ('Porcentaje a devolver', self.return_settings.percent, 'devolución devoluciones reembolso'),
            ],
            'entry_modes': [(v.text(), v, 'registro mostrar ocultar activar acceso rápido ' +
                             {'form': 'común normal tradicional', 'sheet': 'tablas filas Excel',
                              'templates': 'kits frecuentes'}[k]) for k, v in self.sale_modes.items()],
            'permissions': [(v.text(), v, 'permisos gestión guardadas') for v in self.sale_permissions.values()] + [
                ('Días en la papelera de ventas', self.trash_days, 'deshacer recuperar eliminar plazo'),
                ('Plazo para editar productos de una venta', self.edit_window, 'cierre día horas días edición ventas'),
                (self.allow_paid_products.text(), self.allow_paid_products, 'accesorios ventas pagadas'),
            ],
            'carriers': [('Transportadoras', self.carriers.name, 'envío envíos paquetería fletes habilitada')],
            'fields': [('Campos personalizados', self.fields_panel.add, 'agregar editar columnas ventas despacho información adicional')],
            'purchases': [
                ('Activar IVA en productos comprados', self.vat_purchases, 'impuesto predeterminado'),
                ('Tarifa inicial de IVA', self.purchase_vat_rate, 'impuesto porcentaje'),
                ('Mostrar el total comprado del mes', self.monthly_purchases, 'visualización resumen mensual'),
            ],
            'costs': [('Conceptos de costos adicionales', self.purchase_concepts.name, 'grupo envío importación impuestos quitar costo')],
            'rules': [('Aplicación de costos por producto', self.cost_rules.scope, 'conceptos subtipo excepciones heredar')],
            'stock': [
                ('Ajustes manuales de existencias', self.inventory_settings.enabled,
                 'editar ajustar modificar corregir cambiar cantidades stock habilitar permitir conteo físico'),
                ('Mínimo por producto', self.open_stock, 'alerta reposición reponer stock bajo'),
            ],
            'categories': [('Categorías de gastos', self.expense_categories.name, 'clasificar categoría habilitada')],
            'monthly': [
                ('Activar tabla de gastos del mes', self.monthly_expenses.enabled, 'mensuales mensual cierre recurrentes'),
                ('Conceptos habituales', self.monthly_expenses.name, 'agregar internet marketing arriendo electricidad cuota préstamo fijos mensual'),
                ('Gestionar préstamos', self.open_loans, 'banco cuota capital intereses'),
            ],
            'quick': [('Importes provisionales en informes', self.quick_provisional, 'pendientes filas incompletas excel gastos ventas')],
            'accounts': [
                ('Nombre de la cuenta', bank.name, 'crear habilitar'),
                ('Tipo de cuenta', bank.account_kind, 'banco billetera efectivo caja nequi daviplata'),
                ('Cuenta predeterminada', bank.default_account, 'defecto sugerida'),
                ('Configurar saldo inicial', self.open_accounts, 'saldos iniciales apertura dinero'),
            ],
            'cards': [
                ('Control de tarjetas de crédito', self.card_settings.enabled, 'activar'),
                ('Nueva tarjeta de crédito', self.card_settings.add, 'tasa corte día recordatorio'),
                ('Deuda e historial', self.card_settings.detail, 'conciliación extracto intereses cargos'),
            ],
            'methods': [
                ('Nombre de la forma de pago', pay.name, 'nueva habilitar medio'),
                ('Proveedor', pay.provider, 'plataforma'),
                ('Comisión porcentual', pay.rate, 'comisiones porcentaje'),
                ('Cargo fijo', pay.fixed, 'comisión comisiones cop'),
                ('Tarifas por monto', pay.tiers_button, 'tramos comisiones comisión'),
                ('En venta rápida', pay.placement, 'principal adicional'),
                ('Proponer dinero recibido', pay.received, 'cobro'),
                ('Cuentas al cobrar', pay.account_kind, 'efectivo bancos billeteras'),
            ],
            'security': [
                ('Contraseña de inicio', self.security.toggle, 'clave acceso contraseña cambiar recuperar código recuperación'),
                ('Bloqueo por inactividad', self.security.idle, 'automático minutos bloquear tiempo ctrl l'),
                ('Imagen de bloqueo', self.security.picture.choose, 'logo pantalla foto'),
            ],
            'backup': [
                ('Crear respaldo', self.backup_page.create, 'backup copia zip manual adjuntos cifrado encriptar'),
                ('Verificar copia', self.backup_page.verify, 'integridad comprobar validar respaldo'),
                ('Contraseña automática', self.backup_page.remember, 'respaldo clave contraseña cifrar'),
                ('Restaurar respaldo', self.backup_page.restore, 'backup copia recuperar'),
                ('Respaldos automáticos', self.backup_page.enabled, 'backup copia automática diario inicio'),
                ('Carpeta de respaldos', self.backup_page.choose, 'backup abrir ruta destino'),
            ],
            'demo': [('Explorar la papelería de ejemplo', b.open_demo, 'demo probar papel punto')],
        }
        for key, widget in (('purchase_trash', self.purchase_trash), ('expense_trash', self.expense_trash)):
            entries[key] = [(widget.enabled.text(), widget.enabled, 'eliminar permisos deshacer'),
                            (widget.days.accessibleName(), widget.days, 'plazo recuperar')]
        entries['purchase_trash'].append(('Plazo para editar productos de una compra', self.purchase_edit_window,
                                          'pedido cierre agregar productos días horas recepción'))
        for key, rows in entries.items():
            for label, field, aliases in rows:
                self.target(self.category_for[key], key, label, field, aliases)


    def _purchase_edit_settings(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 12)
        layout.addWidget(note('Edición de pedidos', 'cardTitle'))
        row = QHBoxLayout()
        layout.addLayout(row)
        self.purchase_edit_window = QComboBox()
        self.purchase_edit_window.setAccessibleName('Plazo para editar productos de una compra')
        self.purchase_edit_window.addItem('Hasta el final del día de registro', 'end_day')
        self.purchase_edit_window.addItem('24 horas desde el registro', 'hours24')
        self.purchase_edit_window.addItem('Días calendario desde el registro', 'days')
        self.purchase_edit_days = NumericSpinBox()
        self.purchase_edit_days.setRange(1, 365)
        self.purchase_edit_days.setKeyboardTracking(False)
        self.purchase_edit_days.setAccessibleName('Días para editar un pedido')
        self.purchase_edit_days.setSuffix(' días')
        row.addWidget(self.purchase_edit_window)
        row.addWidget(self.purchase_edit_days)
        row.addStretch()
        layout.addWidget(note('Puedes agregar o quitar productos y cambiar cantidades hasta que venza el plazo '
                              'o confirmes la recepción, lo que ocurra primero.'))
        layout.addWidget(note('El cambio también se aplica a pedidos anteriores. El día del registro cuenta como '
                              'primer día. Podrás seguir registrando costos, notas, guía, pagos y recepción.'))
        self.purchase_edit_error = note('', 'error')
        layout.addWidget(self.purchase_edit_error)
        self._show_purchase_policy(self.purchase_management.edit_policy())
        self.purchase_edit_window.currentIndexChanged.connect(self._save_purchase_policy)
        self.purchase_edit_days.valueChanged.connect(self._save_purchase_policy)
        return widget

    def _show_purchase_policy(self, policy):
        with QSignalBlocker(self.purchase_edit_window), QSignalBlocker(self.purchase_edit_days):
            self.purchase_edit_window.setCurrentIndex(self.purchase_edit_window.findData(policy['mode']))
            self.purchase_edit_days.setValue(policy['days'])
            self.purchase_edit_days.setVisible(policy['mode'] == 'days')
        self.purchase_policy = policy

    def _save_purchase_policy(self):
        mode = self.purchase_edit_window.currentData()
        days = self.purchase_edit_days.value()
        try:
            self.purchase_management.set_edit_policy(mode, days)
        except StorageError as exc:
            self._show_purchase_policy(self.purchase_policy)
            self.purchase_edit_error.setText(str(exc))
            return
        self._show_purchase_policy(dict(mode=mode, days=days))
        self.purchase_edit_error.clear()
        self.settings_changed.emit()

    def _save_display_preference(self,enabled):
        try:
            self.preferences.set_show_monthly_purchases(enabled)
            self.display_error.clear();self.settings_changed.emit()
        except OSError as error:
            self.display_error.setText(str(error))

    def _save_vat_preference(self,area,enabled):
        message = self.sale_options_error if area == 'sales' else self.vat_error
        try:self.preferences.set_vat_default(area,enabled);message.clear();self.settings_changed.emit()
        except OSError as error:message.setText(str(error))

    def _save_sale_preference(self,enabled):
        try:
            self.preferences.set_require_sale_identification(enabled)
            self.sale_options_error.clear();self.settings_changed.emit()
        except OSError as error:self.sale_options_error.setText(str(error))

    def _save_retention_preference(self,enabled):
        try:
            self.preferences.set_require_retention_documents(enabled)
            self.sale_options_error.clear();self.settings_changed.emit()
        except OSError as error:self.sale_options_error.setText(str(error))


    def _load_edit_policy(self):
        from PySide6.QtCore import QSignalBlocker
        policy = self.sales_management.edit_policy()
        with QSignalBlocker(self.edit_window), QSignalBlocker(self.edit_days), QSignalBlocker(self.allow_paid_products):
            self.edit_window.setCurrentIndex(self.edit_window.findData(policy['mode']))
            self.edit_days.setValue(policy['days'])
            self.edit_days.setVisible(policy['mode'] == 'days')
            self.allow_paid_products.setChecked(bool(policy['allow_paid']))

    def _save_edit_policy(self):
        mode = self.edit_window.currentData()
        try:
            self.sales_management.set_edit_policy(mode, self.edit_days.value(), self.allow_paid_products.isChecked())
            self.edit_days.setVisible(mode == 'days')
            self.permission_error.clear()
            self.settings_changed.emit()
        except StorageError as error:
            self._load_edit_policy()
            self.permission_error.setText(str(error))

    def _save_trash_days(self, days):
        try:
            self.sales_management.trash.set_days(days)
            self.permission_error.clear()
        except StorageError as error:
            self.trash_days.blockSignals(True)
            self.trash_days.setValue(self.sales_management.trash.days())
            self.trash_days.blockSignals(False)
            self.permission_error.setText(str(error))

    def _save_sale_permission(self,action,enabled):
        control=self.sale_permissions[action]
        previous=self.sales_management.permissions()[action]
        if action=='delete' and enabled:
            answer=QMessageBox.warning(self,'Habilitar eliminación de ventas',
                'Las ventas eliminadas dejarán de contar en saldos e inventario. Podrás restaurarlas desde Ventas → Papelera hasta que venza el plazo configurado.\n¿Quieres habilitar esta opción?',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)
            if answer!=QMessageBox.Yes:
                control.blockSignals(True);control.setChecked(previous);control.blockSignals(False);return
        try:
            self.sales_management.set_permission(action,enabled)
            self.permission_error.clear();self.settings_changed.emit()
        except StorageError as error:
            control.blockSignals(True);control.setChecked(previous);control.blockSignals(False)
            self.permission_error.setText(str(error))
