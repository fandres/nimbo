"""Primer inicio. La configuración se guarda solo al confirmar el formulario."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

from ..backup_archive import BackupError
from ..backup_preferences import BackupPreferences
from ..backup_restore import prepare_restore
from ..branding import app_icon
from ..inventory_repository import InventoryRepository
from ..money_repository import MoneyRepository
from ..monthly_expenses import MonthlyExpenses
from ..sales import Account, money
from ..settings_repository import SettingsRepository
from ..storage import StorageError, operation
from .backup_page import confirm_restore, inspect_backup
from .business_settings import read_logo, save_logo
from .card_button import CardButton
from .demo_window import open_demo
from .form_validation import amount_issue, check
from .icons import icon
from .sales_widgets import AmountEdit, ToggleSwitch, date_edit, error_text, note
from .style import STYLE


def option(title, detail, glyph, color, background):
    button = CardButton()
    button.setAutoDefault(False)
    button.setCursor(Qt.PointingHandCursor)
    button.setAccessibleName(title)
    button.setAccessibleDescription(detail)
    button.setStyleSheet('QPushButton {border-radius:14px; padding:0;} '
                         'QPushButton:hover, QPushButton:focus {background:#f9fbff; border:2px solid #6386ec;}')
    row = QHBoxLayout(button)
    row.setContentsMargins(18, 15, 18, 15)
    row.setSpacing(16)
    symbol = QLabel()
    symbol.setFixedSize(44, 44)
    symbol.setAlignment(Qt.AlignCenter)
    symbol.setPixmap(icon(glyph, color).pixmap(24, 24))
    symbol.setStyleSheet(f'background:{background};border-radius:12px;')
    row.addWidget(symbol)
    text = QVBoxLayout()
    text.setSpacing(4)
    text.addWidget(note(title, 'cardTitle'))
    text.addWidget(note(detail))
    row.addLayout(text, 1)
    arrow = QLabel('→')
    arrow.setStyleSheet('font-size:21px; color:#315fda;')
    row.addWidget(arrow)
    for label in button.findChildren(QLabel):
        label.setAttribute(Qt.WA_TransparentForMouseEvents)
    return button


class WelcomeDialog(QDialog):
    def __init__(self, connection, preferences, directory):
        super().__init__()
        self.connection = connection
        self.preferences = preferences
        self.directory = directory
        self.restore_pending = False
        self.logo = None
        self.setWindowTitle('Bienvenido a Nimbo')
        self.setWindowIcon(app_icon())
        self.setStyleSheet(STYLE)
        self.resize(680, min(620, self.screen().availableGeometry().height() - 56))
        root = QVBoxLayout(self)
        root.setContentsMargins(28, 18, 28, 18)
        self.pages = QStackedWidget()
        root.addWidget(self.pages)
        self.error = note('', 'error')
        self.error.hide()
        root.addWidget(self.error)
        page = QWidget()
        self.pages.addWidget(page)
        box = QVBoxLayout(page)
        box.setSpacing(14)
        box.addStretch()
        brand = QLabel()
        brand.setPixmap(app_icon().pixmap(56, 56))
        box.addWidget(brand, alignment=Qt.AlignCenter)
        for label in (note('Bienvenido a Nimbo', 'heading'), note('¿Cómo quieres empezar?')):
            label.setAlignment(Qt.AlignCenter)
            box.addWidget(label)
        box.addSpacing(6)
        self.start = option('Comenzar con mi negocio', 'Dale un nombre y configura tus saldos iniciales.',
                            'home', '#315fda', '#eaf0ff')
        self.demo = option('Probar la papelería de ejemplo', 'Explora seis meses de actividad con datos ficticios.',
                           'reports', '#137854', '#e1f6ec')
        self.restore = option('Restaurar una copia de seguridad', 'Recupera tu negocio desde un archivo ZIP de Nimbo.',
                              'inventory', '#7040b0', '#f0eafa')
        for button in (self.start, self.demo, self.restore):
            box.addWidget(button)
        box.addStretch()
        local = note('Tus datos se guardan en este equipo.')
        local.setWordWrap(False)
        local.setAlignment(Qt.AlignCenter)
        box.addWidget(local)
        self.start.clicked.connect(self.show_setup)
        self.demo.clicked.connect(lambda: open_demo(self, directory))
        self.restore.clicked.connect(self.restore_backup)

    def show_setup(self):
        self.error.hide()
        if self.pages.count() == 1:
            self.build_setup()
        self.pages.setCurrentIndex(1)
        self.name.setFocus()

    def build_setup(self):
        page = QWidget()
        self.pages.addWidget(page)
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(note('Configura tu negocio', 'heading'))
        root.addWidget(note('Todo es opcional. Puedes completar los datos más adelante.'))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        root.addWidget(scroll, 1)
        content = QFrame()
        content.setObjectName('card')
        scroll.setWidget(content)
        box = QVBoxLayout(content)
        box.setContentsMargins(18, 14, 18, 14)
        box.setSpacing(8)
        box.addWidget(note('Nombre del emprendimiento', 'cardTitle'))
        row = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setMaxLength(120)
        self.name.setPlaceholderText('Mi negocio')
        self.logo_button = QPushButton('Agregar logo')
        self.logo_button.clicked.connect(self.choose_logo)
        row.addWidget(self.name, 1)
        row.addWidget(self.logo_button)
        box.addLayout(row)
        box.addSpacing(4)
        row = QHBoxLayout()
        row.addWidget(note('Saldos iniciales · COP', 'cardTitle'), 1)
        self.day = date_edit()
        self.day.setAccessibleName('Fecha de inicio')
        row.addWidget(note('Fecha de inicio'))
        row.addWidget(self.day)
        box.addLayout(row)
        box.addWidget(note('Indica cuánto había al empezar ese día. Escribe 0 si la cuenta estaba vacía.'))
        self.accounts = SettingsRepository(self.connection).list_accounts()
        self.account_rows = QVBoxLayout()
        box.addLayout(self.account_rows)
        self.balances = []
        self.extra_accounts = []
        for account in self.accounts:
            row = QHBoxLayout()
            row.addWidget(note(account.name, 'accountLabel'), 1)
            self.add_balance(row, account.name)
        self.add_account = QPushButton('+ Agregar cuenta')
        self.add_account.setObjectName('quietAction')
        self.add_account.clicked.connect(self.new_account)
        box.addWidget(self.add_account, alignment=Qt.AlignLeft)
        box.addWidget(note('Preferencias', 'cardTitle'))
        self.inventory = ToggleSwitch('Controlar existencias desde cero')
        self.inventory.setToolTip('Si ya tienes mercancía, deja esta opción apagada y comienza desde Inventario.')
        self.monthly = ToggleSwitch('Registrar gastos en una tabla mensual')
        self.purchases = ToggleSwitch('Mostrar el total comprado en el mes')
        for switch in (self.inventory, self.monthly, self.purchases):
            box.addWidget(switch)
        box.addStretch()
        footer = QHBoxLayout()
        back = QPushButton('Atrás')
        back.clicked.connect(self.go_back)
        self.skip = QPushButton('Configurar más tarde')
        self.skip.clicked.connect(self.accept)
        self.save = QPushButton('Comenzar a usar Nimbo')
        self.save.setObjectName('primary')
        self.save.clicked.connect(self.save_setup)
        footer.addWidget(back)
        footer.addStretch()
        footer.addWidget(self.skip)
        footer.addWidget(self.save)
        root.addLayout(footer)
        for button in page.findChildren(QPushButton):
            button.setAutoDefault(False)

    def go_back(self):
        self.error.hide()
        self.pages.setCurrentIndex(0)

    def add_balance(self, row, title):
        value = AmountEdit()
        value.setPlaceholderText('Sin configurar')
        value.setAccessibleName('Saldo inicial · ' + title)
        value.setFixedWidth(190)
        row.addWidget(value)
        self.balances.append(value)
        self.account_rows.addLayout(row)

    def new_account(self):
        row = QHBoxLayout()
        name = QLineEdit()
        name.setPlaceholderText('Nombre de la cuenta')
        row.addWidget(name, 1)
        kind = QComboBox()
        kind.addItem('Banco o billetera', 'bank')
        kind.addItem('Efectivo', 'cash')
        row.addWidget(kind)
        self.extra_accounts.append((name, kind))
        self.add_balance(row, 'Nueva cuenta')
        name.setFocus()

    def choose_logo(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Logo del emprendimiento', '',
                                              'Imágenes (*.png *.jpg *.jpeg *.webp)')
        if path:
            try:
                self.logo = read_logo(path)
                self.logo_button.setIcon(QIcon(QPixmap.fromImage(self.logo)))
                self.logo_button.setText('Cambiar logo')
                self.error.hide()
            except ValueError as error:
                self.show_error(error)

    def show_error(self, error):
        self.error.setText(error_text(error))
        self.error.show()

    def save_setup(self):
        accounts = list(self.accounts)
        names = {a.name.casefold() for a in accounts}
        issues = []
        for name, kind in self.extra_accounts:
            title = name.text().strip()
            if title.casefold() in names:
                issues.append((name, 'Ya hay una cuenta con ese nombre.'))
            elif not title and self.balances[len(accounts)].text().strip():
                issues.append((name, 'Escribe el nombre de la nueva cuenta.'))
            if title:
                names.add(title.casefold())
            accounts.append(Account(0, title, True, kind.currentData()))
        issues.extend(amount_issue(field, 'Saldo inicial') for field in self.balances if field.text().strip())
        if not check(self, issues, self.error, clear_message_on_edit=True):
            return
        try:
            settings = SettingsRepository(self.connection)
            cash = MoneyRepository(self.connection)
            with operation(self.connection):
                for account, field in zip(accounts, self.balances):
                    if not account.name:
                        continue
                    if not account.id:
                        account = settings.save_account(account)
                    if field.text().strip():
                        cash.set_opening(account.id, self.day.date().toPython(), money(field.text()))
                if self.inventory.isChecked():
                    inventory = InventoryRepository(self.connection)
                    inventory.initialize('physical', {}, expected_token=inventory.preview()['token'])
                if self.monthly.isChecked():
                    MonthlyExpenses(self.connection).set_enabled(True)
                self.preferences.set_business_name(self.name.text().strip() or 'Mi negocio')
                self.preferences.set_show_monthly_purchases(self.purchases.isChecked())
                if self.logo is not None:
                    save_logo(self.directory / 'logo.png', self.logo)
            self.accept()
        except (OSError, StorageError, ValueError) as error:
            self.show_error(error)

    def restore_backup(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Restaurar respaldo completo', '', 'Respaldo Nimbo (*.zip)')
        if not path:
            return
        try:
            if confirm_restore(self, inspect_backup(path), welcome=True):
                preferences = BackupPreferences(self.preferences.settings)
                prepare_restore(self.connection, path, preferences.export())
                self.restore_pending = True
                self.accept()
        except (BackupError, OSError) as error:
            self.show_error(error)
