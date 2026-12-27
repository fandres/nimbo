from .selection import selected_row
from .style import DISABLED_BUTTON_STYLE
"""Listado filtrable de ventas y acceso a sus cobros."""
from .attachments_dialog import attachment_button, with_attachment
from PySide6.QtCore import Signal,Qt,QDate
from datetime import date
from html import escape
from pathlib import Path
from dataclasses import replace
from calendar import monthrange
from PySide6.QtGui import QShortcut,QKeySequence,QColor
from PySide6.QtWidgets import QWidget,QFrame,QSizePolicy,QVBoxLayout,QHBoxLayout,QPushButton,QLineEdit,QComboBox,QCheckBox,QTableWidget,QTableWidgetItem,QHeaderView,QTabBar,QStackedWidget,QFileDialog,QMessageBox,QMenu,QStyledItemDelegate
from ..receivables import AGING_FILTERS, due_label, matches_aging
from ..sales import SalesFilter
from ..custom_fields import BUILTIN_COLUMNS
from ..sales_analytics import comparison_dates,summarize_sales
from .sales_dashboard import SalesDashboard
from ..storage import StorageError
from .sales_widgets import note,date_edit
from .style import ROW_MENU_STYLE, format_cop
from .sale_actions import SaleActions
from .internal_note import note_tip
from .sales_sheet_model import sale_state
from .filter_popup import FilterPopup
from .sales_widgets import AmountEdit,error_text
from ..sales import money
from ..catalog import ValidationError
from .sales_report import build_sales_report
from .money_report import write_money_pdf


from .quick_entry_dialog import PendingEntries
from .quotes_page import QuotesPage
from .preferences import DisplayPreferences

class SaleRowDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        # El borde de la hoja de estilos de Qt oculta el fondo de cada celda.
        background = index.data(Qt.BackgroundRole)
        if background:
            painter.fillRect(option.rect.adjusted(0, 0, 0, -1), background)
        super().paint(painter, option, index)


class StatusBadgeDelegate(SaleRowDelegate):
    """Keep model status accessible without painting text under the badge widget."""
    def initStyleOption(self,option,index):
        super().initStyleOption(option,index)
        option.text=''


class PaymentBreakdownDelegate(SaleRowDelegate):
    def initStyleOption(self,option,index):
        super().initStyleOption(option,index)
        if index.data(Qt.UserRole+20):option.text=''


class MovementsTable(QTableWidget):
    """Reserva espacio para cliente aunque se añadan columnas a la tabla."""
    def __init__(self):
        super().__init__(0, 8)
        self.horizontalHeader().sectionResized.connect(self.fit_client)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_client()

    def fit_client(self, column=-1, *_):
        if column == 1 or self.columnCount() <= 8:
            return
        available = self.viewport().width() - sum(self.columnWidth(i) for i in range(self.columnCount()) if i != 1)
        self.setColumnWidth(1, max(135, available))


class SalesPage(QWidget, SaleActions):
    sales_changed=Signal()
    permissions_requested=Signal()
    opening_failed=Signal(str)
    def __init__(self,catalog,settings,sales,parent=None,preferences=None):
        super().__init__(parent);self.catalog=catalog;self.settings=settings;self.sales=sales;self.dialog=None;self.rows=[]
        self.preferences=preferences or DisplayPreferences()
        root=QVBoxLayout(self);root.setContentsMargins(24,18,24,18)
        header=QHBoxLayout();header.addWidget(note('Ventas','heading'))
        self.subtitle = note('Registra tus ventas y confirma el dinero cuando llegue.')
        header.addWidget(self.subtitle, 1)
        from .sale_trash import UndoOperation, SaleTrashDialog
        self.undo_sale = UndoOperation(self, sales.trash, 'Venta', self.changed)
        root.addWidget(self.undo_sale)
        self.trash_button = QPushButton('Papelera')
        self.trash_button.setToolTip('Recuperar ventas eliminadas')
        self.trash_button.clicked.connect(lambda: SaleTrashDialog(self).open())
        header.addWidget(self.trash_button)
        returns=QPushButton('Devoluciones');header.addWidget(returns);returns.clicked.connect(self.open_returns)
        from .operation_templates import TemplateButton
        self.template_button = TemplateButton(self, 'sale')
        header.addWidget(self.template_button)
        self.new_button = new = QPushButton('+ Nueva venta')
        new.setObjectName('primary');header.addWidget(new);root.addLayout(header)
        self.tabs=QTabBar();self.tabs.addTab('Resumen');self.tabs.addTab('Movimientos');self.tabs.setExpanding(False)
        self.registered_tab = self.tabs.addTab('Ventas registradas')
        self.quotes_tab = self.tabs.addTab('Cotizaciones')
        self.tabs.setTabToolTip(self.registered_tab, 'Escribe una venta en la primera fila o pega varias desde Excel.')
        self.tabs.setStyleSheet('QTabBar::tab { padding: 10px 16px; background: transparent; border-bottom: 2px solid transparent; } QTabBar::tab:selected { color: #315bea; border-bottom: 2px solid #315bea; }')
        tab_line = QHBoxLayout()
        tab_line.addWidget(self.tabs, 1)
        self.fields_button = QPushButton('+ Campos personalizados')
        self.fields_button.setObjectName('quietAction')
        self.fields_button.setCursor(Qt.PointingHandCursor)
        self.fields_button.setToolTip('Agrega columnas a tus ventas, por ejemplo quién despachó o desde dónde.')
        self.fields_button.clicked.connect(self.manage_fields)
        tab_line.addWidget(self.fields_button)
        root.addLayout(tab_line)
        self.pages=QStackedWidget();self.dashboard=SalesDashboard();self.dashboard.movements_requested.connect(self.open_summary_movements);self.movements=QWidget();movement_box=QVBoxLayout(self.movements);movement_box.setContentsMargins(0,0,0,0)
        self.dashboard.recent_requested.connect(self.open_recent_movement)
        self.dashboard.all_recent_requested.connect(lambda: self.tabs.setCurrentIndex(1))
        self.pages.addWidget(self.dashboard);self.pages.addWidget(self.movements);self.tabs.currentChanged.connect(self.pages.setCurrentIndex)
        self.quotes = QuotesPage(catalog, settings, self.preferences)
        self.registered = None
        self.sheet_container = QWidget()
        self.sheet_layout = QVBoxLayout(self.sheet_container)
        self.sheet_layout.setContentsMargins(0, 0, 0, 0)
        self.pages.addWidget(self.sheet_container)
        self.pages.addWidget(self.quotes)
        self.quotes.converted.connect(self.changed)
        self.quotes.open_sale.connect(self.open_sale_detail)
        summary=QHBoxLayout();summary.setSpacing(32)
        for title,attr,color in [('TOTAL DEL FILTRO','total_amount','#162e50'),('RECIBIDO DE ESTAS VENTAS','received_amount','#137844'),('POR COBRAR','pending_amount','#975d00')]:
            box=QVBoxLayout();box.setSpacing(4)
            caption=note(title);caption.setWordWrap(False);caption.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Fixed);box.addWidget(caption)
            label=note('—','summaryAmount');label.setWordWrap(False);label.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Fixed);label.setMinimumWidth(205);label.setStyleSheet('font-size: 25px; font-weight: 700; color: '+color+';')
            label.setToolTip('Importe bruto de ventas vigentes en esta vista. Incluye envío cobrado; no descuenta comisiones ni costos.')
            setattr(self,attr,label);box.addWidget(label);summary.addLayout(box)
        summary.addStretch();self.export_button=QPushButton('Exportar PDF');self.export_button.clicked.connect(self.export_pdf);summary.addWidget(self.export_button);movement_box.addLayout(summary)
        self.export_status=note('');self.export_status.hide();movement_box.addWidget(self.export_status)
        self.sales_filters = QWidget()
        filters = QVBoxLayout(self.sales_filters)
        filters.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.sales_filters)
        def show_tab(index):
            quoting = self.pages.widget(index) is self.quotes
            on_sheet = index == self.registered_tab
            self.sales_filters.setVisible(not quoting and not on_sheet)
            if on_sheet:
                self.refresh_sheet(entering=True)
            self.subtitle.setText('Prepara propuestas sin reservar existencias ni registrar cobros.'
                                  if quoting else 'Registra tus ventas y confirma el dinero cuando llegue.')
            if on_sheet:
                self.subtitle.setText('Cada fila es una venta. Las incompletas quedan pendientes.')
            for action in (returns, self.fields_button, self.trash_button):
                action.setVisible(not quoting)
            self._show_entry_buttons()
        self.tabs.currentChanged.connect(show_tab)
        self.summary_caption=note('');filters.addWidget(self.summary_caption)
        self.filter_group=QFrame();bar=QHBoxLayout(self.filter_group);bar.setContentsMargins(0,6,0,0)
        filters.addWidget(self.filter_group)
        self.search=QLineEdit();self.search.setClearButtonEnabled(True);self.search.setPlaceholderText('Buscar cliente, código, producto, factura o nota')
        self.state=QComboBox();self.state.addItem('Todos los estados',None);self.state.addItem('Sin pagar completamente',False);self.state.addItem('Recibido',True);self.state.addItem('Recibido parcialmente','partial')
        self.account=QComboBox();self.account.addItem('Todas las cuentas',None)
        self.date_button=QPushButton('Todos los meses');self.more_button=QPushButton('Más filtros')
        self.scope = QComboBox()
        self.scope.setAccessibleName('Buscar en')
        self.scope.setToolTip('Selecciona un campo para ver las ventas con ese dato y buscar por su contenido.')
        self.scope.setMaximumWidth(168)
        self.scope.currentIndexChanged.connect(self.refresh_sales)
        for widget in (self.search,self.scope,self.state,self.account,self.date_button,self.more_button):bar.addWidget(widget,1 if widget is self.search else 0)
        self.date_popup=FilterPopup('Fecha de venta',self)
        quick=QHBoxLayout();self.current_month_button=QPushButton('Este mes');self.quarter_button=QPushButton('Últimos 3 meses')
        quick.addWidget(self.current_month_button);quick.addWidget(self.quarter_button);self.date_popup.box.addLayout(quick)
        self.current_month_button.clicked.connect(self.current_month);self.quarter_button.clicked.connect(self.last_three_months)
        self.month=QComboBox();self.month.addItem('Todos los meses',0)
        for i,name in enumerate(('Enero','Febrero','Marzo','Abril','Mayo','Junio','Julio','Agosto','Septiembre','Octubre','Noviembre','Diciembre'),1):self.month.addItem(name,i)
        self.month.setCurrentIndex(self.month.findData(date.today().month))
        self.year=QComboBox();self._selected_year=date.today().year
        for year in range(self._selected_year,self._selected_year-6,-1):self.year.addItem(str(year),year)
        self.year.addItem('Más años anteriores…',None)
        self.month.setAccessibleName('Mes de venta');self.year.setAccessibleName('Año de venta')
        month_row=QHBoxLayout();month_row.addWidget(self.month);month_row.addWidget(self.year);self.date_popup.box.addLayout(month_row)
        self.use_dates=QCheckBox('Usar rango personalizado');self.date_popup.box.addWidget(self.use_dates)
        self.start=date_edit();self.start.setDate(self.start.date().addDays(1-self.start.date().day()));self.end=date_edit()
        self.date_fields=[note('Desde'),self.start,note('Hasta'),self.end]
        dates=QHBoxLayout()
        for widget in self.date_fields:dates.addWidget(widget);widget.setEnabled(False)
        self.date_popup.box.addLayout(dates);self.date_popup.finish()
        self.more_popup=FilterPopup('Más filtros',self)
        self.aging = QComboBox()
        self.aging.setAccessibleName('Cartera · vencimiento')
        for key, label in AGING_FILTERS:
            self.aging.addItem(label, key)
        self.more_popup.box.addWidget(note('Cartera · vencimiento', 'fieldHeading'))
        self.more_popup.box.addWidget(self.aging)
        self.validity=QComboBox();self.validity.addItem('Vigentes',False);self.validity.addItem('Anuladas',True);self.validity.addItem('Todas las ventas',None)
        self.vat_filter=QComboBox();self.vat_filter.addItem('Todas',None);self.vat_filter.addItem('Con IVA',True);self.vat_filter.addItem('Sin IVA',False)
        self.withholding=QComboBox();self.withholding.addItem('Todas',None);self.withholding.addItem('Con retención',True);self.withholding.addItem('Sin retención',False)
        for title,widget in [('Ventas incluidas',self.validity),('Retención en la fuente',self.withholding),('IVA',self.vat_filter)]:
            self.more_popup.box.addWidget(note(title,'fieldHeading'));self.more_popup.box.addWidget(widget)
        self.more_popup.box.addWidget(note('Total de venta · COP','fieldHeading'))
        amounts=QHBoxLayout();self.min_total=AmountEdit();self.min_total.setPlaceholderText('Mínimo · opcional')
        self.max_total=AmountEdit();self.max_total.setPlaceholderText('Máximo · opcional')
        amounts.addWidget(self.min_total);amounts.addWidget(self.max_total);self.more_popup.box.addLayout(amounts)
        self.more_popup.finish()
        self.date_button.clicked.connect(lambda:self.date_popup.open_below(self.date_button))
        self.more_button.clicked.connect(lambda:self.more_popup.open_below(self.more_button))
        self.chips=QHBoxLayout();self.chip_buttons=[];filters.addLayout(self.chips)
        self.min_total.textChanged.connect(self.refresh_sales);self.max_total.textChanged.connect(self.refresh_sales)
        self.month.currentIndexChanged.connect(self._month_changed);self.year.currentIndexChanged.connect(self._year_changed)
        self.use_dates.toggled.connect(self._custom_dates)
        self.table = MovementsTable()
        self.table.setHorizontalHeaderLabels(BUILTIN_COLUMNS['sales'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        movement_box.addWidget(self.table,1)
        self.table.verticalHeader().setDefaultSectionSize(66)
        self.table.setShowGrid(False)
        self.table.setItemDelegate(SaleRowDelegate(self.table))
        self.table.setItemDelegateForColumn(6,StatusBadgeDelegate(self.table))
        self.table.setItemDelegateForColumn(3,PaymentBreakdownDelegate(self.table))
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.show_sale_menu)
        self.table.horizontalHeader().setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.horizontalHeader().customContextMenuRequested.connect(self.show_columns_menu)
        self.column_fields = []
        self.field_config = None
        self.menu_shortcut=QShortcut(QKeySequence('Shift+F10'),self.table)
        self.menu_shortcut.setContext(Qt.WidgetWithChildrenShortcut)
        self.menu_shortcut.activated.connect(self.show_keyboard_menu)
        self.quick_pending=PendingEntries(sales.connection,'sales');movement_box.addWidget(self.quick_pending);self.quick_pending.open_requested.connect(self.open_quick)
        self.error=note('','error');self.error.hide();filters.addWidget(self.error);root.addWidget(self.pages,1);self.count=note('');movement_box.addWidget(self.count);detail=QPushButton('Ver detalle / Cobrar');movement_box.addWidget(detail)
        new.clicked.connect(self.open_new_sale);detail.clicked.connect(self.open_detail);self.table.cellDoubleClicked.connect(self.open_cell)
        self.detail_button=detail;detail.setEnabled(False)
        self.table.itemSelectionChanged.connect(lambda:detail.setEnabled(selected_row(self.table)>=0))
        for signal in (self.aging.currentIndexChanged,self.vat_filter.currentIndexChanged,self.validity.currentIndexChanged,self.search.textChanged,self.withholding.currentIndexChanged,self.state.currentIndexChanged,self.account.currentIndexChanged,self.use_dates.toggled,self.start.dateChanged,self.end.dateChanged):signal.connect(self.refresh_sales)
        self.new_shortcut=QShortcut(QKeySequence('Ctrl+N'),self);self.new_shortcut.setContext(Qt.WindowShortcut);self.new_shortcut.setEnabled(False)
        self.new_shortcut.activated.connect(
            lambda: self.quotes.open_editor() if self.pages.currentWidget() is self.quotes else self.start_sale())
        self.apply_sale_modes()
        self.refresh_accounts();self.refresh_sales()

    def _show_entry_buttons(self):
        visible = self.tabs.currentIndex() != self.quotes_tab
        self.new_button.setVisible(visible and self.preferences.sale_mode_enabled('form'))
        self.template_button.setVisible(visible and self.preferences.sale_mode_enabled('templates'))

    def apply_sale_modes(self):
        sheet = self.preferences.sale_mode_enabled('sheet')
        if not sheet and self.tabs.currentIndex() == self.registered_tab:
            self.tabs.setCurrentIndex(1)
        self.tabs.setTabVisible(self.registered_tab, sheet)
        self._show_entry_buttons()
        target = 'la hoja de ventas' if sheet else 'el detalle de la venta'
        self.table.setToolTip(f'Doble clic para abrir {target}. Clic derecho para ver acciones.')
        self.quick_pending.table.horizontalHeaderItem(2).setText(
            'Por completar · doble clic para editar' if sheet else 'Por completar · activa la tabla en Configuración')

    def start_sale(self):
        mode = self.preferences.preferred_sale_mode()
        if mode == 'form':
            self.open_new_sale()
        elif mode == 'sheet':
            self.open_sheet()
        elif mode == 'templates':
            if self.tabs.currentIndex() == self.quotes_tab:
                self.tabs.setCurrentIndex(1)
            self.template_button.click()

    def manage_fields(self, checked=False, *, create=False):
        from .custom_fields import FieldsDialog
        if self.dialog and self.dialog.isVisible():
            self.dialog.raise_()
            return
        self.dialog = FieldsDialog(self.sales.fields, self.window())
        self.dialog.panel.changed.connect(self.refresh_sales)
        self.dialog.open()
        if create:
            self.dialog.panel.edit()

    def columns_menu(self):
        menu = QMenu(self)
        menu.setStyleSheet(ROW_MENU_STYLE)
        for column in (0, 2, 3, 4, 5, 6):
            action = menu.addAction(self.table.horizontalHeaderItem(column).text())
            action.setCheckable(True)
            action.setChecked(not self.table.isColumnHidden(column))
            action.triggered.connect(lambda visible, c=column: self.toggle_column(c, visible))
        menu.addSeparator()
        for field in self.sales.fields.list():
            action = menu.addAction(field.name)
            action.setCheckable(True)
            action.setChecked(field.in_list)
            action.triggered.connect(lambda visible, f=field: self.toggle_column(f, visible))
        menu.addSeparator()
        menu.addAction('+ Agregar campo personalizado', lambda: self.manage_fields(create=True))
        menu.addAction('Administrar campos personalizados', self.manage_fields)
        return menu

    def toggle_column(self, column, visible):
        try:
            if isinstance(column, int):
                self.sales.fields.set_visible(str(column), visible)
            else:
                self.sales.fields.save(replace(column, in_list=visible))
            self.refresh_sales()
        except StorageError as exc:
            self.error.setText(str(exc))
            self.error.show()

    def show_columns_menu(self, pos):
        menu = self.columns_menu()
        menu.exec(self.table.horizontalHeader().mapToGlobal(pos))
        menu.deleteLater()

    def configure_columns(self):
        fields, hidden = self.sales.fields.list(), self.sales.fields.hidden()
        if self.field_config == (fields, hidden):
            return
        self.field_config = fields, hidden
        self.column_fields = [f for f in fields if f.in_list]
        header = self.table.horizontalHeader()
        self.table.setColumnCount(8 + len(self.column_fields))
        compact = bool(self.column_fields)
        self.table.setStyleSheet('QTableWidget::item {padding: 6px 3px;} QHeaderView::section {padding: 12px 3px;}'
                                 if compact else '')
        header.setSectionResizeMode(1, QHeaderView.Fixed if compact else QHeaderView.Stretch)
        widths = (92, 62, 114, 105, 89, 88, 124) if compact else (105, 65, 155, 135, 130, 105, 210)
        for i, width in zip((0,2,3,4,5,6,7), widths):
            header.setSectionResizeMode(i, QHeaderView.Fixed)
            self.table.setColumnWidth(i, width)
        for i in (0, 2, 3, 4, 5, 6):
            self.table.setColumnHidden(i, str(i) in hidden)
        for i, field in enumerate(self.column_fields):
            col = i + 8
            label = QTableWidgetItem(field.name)
            label.setToolTip(field.name + ' · Doble clic en una celda para editar. Clic derecho para gestionar columnas.')
            self.table.setHorizontalHeaderItem(col, label)
            header.setSectionResizeMode(col, QHeaderView.Interactive)
            self.table.setColumnWidth(col, min(240, max(105, self.fontMetrics().horizontalAdvance(field.name)+18)))
            header.moveSection(header.visualIndex(col), i+2)
        self.table.fit_client()
        selected = self.scope.currentData()
        self.scope.blockSignals(True)
        self.scope.clear()
        self.scope.addItem('Todos los campos', None)
        for field in fields:
            if field.searchable:
                self.scope.addItem(field.name, field.key)
        self.scope.setCurrentIndex(max(0, self.scope.findData(selected)))
        self.scope.setVisible(self.scope.count() > 1)
        self.scope.blockSignals(False)

    def open_cell(self, row, col):
        if not 0 <= row < len(self.rows):
            return
        if col < 8:
            self.open_sheet(sale_id=self.rows[row]['id'])
        else:
            self.open_values(self.rows[row]['id'], [self.column_fields[col-8]])

    def build_sale_menu(self, row):
        if 0 <= row < len(self.rows):
            return self.sale_menu(self.rows[row]['id'])

    def show_sale_menu(self,pos):
        row=self.table.rowAt(pos.y())
        if row<0:return
        self.table.selectRow(row)
        menu=self.build_sale_menu(row)
        if menu:
            menu.exec(self.table.viewport().mapToGlobal(pos))
            menu.deleteLater()

    def show_keyboard_menu(self):
        row=selected_row(self.table)
        if row<0:return
        menu=self.build_sale_menu(row)
        if menu:
            menu.exec(self.table.viewport().mapToGlobal(self.table.visualItemRect(self.table.item(row,0)).center()))
            menu.deleteLater()

    def open_returns(self):
        from .customer_returns import ReturnsDialog
        from ..customer_returns import CustomerReturnsRepository
        dialog=ReturnsDialog(CustomerReturnsRepository(self.sales.connection),self)
        dialog.changed.connect(self.changed);dialog.exec()

    def current_month(self):
        today=date.today()
        self.year.setCurrentIndex(self.year.findData(today.year));self.month.setCurrentIndex(self.month.findData(today.month))
        self.use_dates.setChecked(False);self._month_changed();self.date_popup.hide()

    def last_three_months(self):
        today=QDate.currentDate()
        for control in (self.month,self.use_dates,self.start,self.end):control.blockSignals(True)
        self.month.setCurrentIndex(0);self.use_dates.setChecked(True)
        self.start.setDate(QDate(today.year(),today.month(),1).addMonths(-2));self.end.setDate(today)
        for control in (self.month,self.use_dates,self.start,self.end):control.blockSignals(False)
        self._custom_dates(True);self.refresh_sales();self.date_popup.hide()

    def refresh_accounts(self):
        try:
            rows=self.settings.list_accounts(True)
            selected=self.account.currentData();self.account.blockSignals(True);self.account.clear();self.account.addItem('Todas las cuentas',None)
            for row in rows:self.account.addItem(row.name,row.id)
            self.account.setCurrentIndex(max(0,self.account.findData(selected)));self.account.blockSignals(False)
        except StorageError as e:self.error.setText(str(e));self.error.show()

    def _year_changed(self,*args):
        value=self.year.currentData()
        if value is None:
            oldest=min(self.year.itemData(i) for i in range(self.year.count()) if self.year.itemData(i) is not None)
            self.year.blockSignals(True);self.year.removeItem(self.year.count()-1)
            for year in range(oldest-1,max(1,oldest-5)-1,-1):self.year.addItem(str(year),year)
            if oldest-5>1:self.year.addItem('Más años anteriores…',None)
            self.year.setCurrentIndex(self.year.findData(self._selected_year));self.year.blockSignals(False)
            self.year.showPopup()
            return
        self._selected_year=value
        self._month_changed()

    def _month_changed(self,*args):
        if self.month.currentData():
            self.use_dates.blockSignals(True);self.use_dates.setChecked(False);self.use_dates.blockSignals(False)
            for widget in self.date_fields:widget.setEnabled(False)
        self.refresh_sales()

    def _custom_dates(self,checked):
        for widget in self.date_fields:widget.setEnabled(checked)
        if checked:
            self.month.blockSignals(True);self.month.setCurrentIndex(0);self.month.blockSignals(False)

    def open_recent_movement(self, sale_id):
        for row, sale in enumerate(self.rows):
            if sale['id'] == sale_id:
                self.tabs.setCurrentIndex(1)
                self.table.setCurrentCell(row, 0)
                self.table.selectRow(row)
                self.table.scrollToItem(self.table.item(row, 0))
                self.table.setFocus(Qt.OtherFocusReason)
                return

    def open_summary_movements(self,pending=False):
        # Summary figures exclude cancelled sales; retain the other active filters.
        self.validity.blockSignals(True);self.validity.setCurrentIndex(self.validity.findData(False));self.validity.blockSignals(False)
        if pending:
            self.state.blockSignals(True);self.state.setCurrentIndex(self.state.findData(False));self.state.blockSignals(False)
        self.refresh_sales()
        self.tabs.setCurrentIndex(1)

    def refresh_sales(self,*args):
        try:
            self.configure_columns()
            if self.tabs.currentIndex() == self.registered_tab:
                self.refresh_sheet()
            self.search.setPlaceholderText('Buscar en ' + self.scope.currentText() if self.scope.currentData() else
                'Buscar cliente, producto o campo…' if self.scope.count() > 1 else 'Buscar cliente, código, producto, factura o nota')
            self.quick_pending.refresh()
            if self.use_dates.isChecked() and self.start.date()>self.end.date():raise StorageError('La fecha inicial debe ser anterior o igual a la final.')
            month=self.month.currentData()
            start=date(self.year.currentData(),month,1) if month else (self.start.date().toPython() if self.use_dates.isChecked() else None)
            end=date(self.year.currentData(),month,monthrange(self.year.currentData(),month)[1]) if month else (self.end.date().toPython() if self.use_dates.isChecked() else None)
            filters=SalesFilter(start,end,self.account.currentData(),False if self.state.currentData()=='partial' else self.state.currentData(),self.search.text(),self.withholding.currentData(),self.validity.currentData(),self.vat_filter.currentData(),partial=True if self.state.currentData()=='partial' else None, aging=self.aging.currentData(), custom_key=self.scope.currentData())
            prior_dates=comparison_dates(start,end,date.today(),bool(month))
            previous=self.sales.list_sales(replace(filters,start=prior_dates[0],end=prior_dates[1])) if prior_dates else []
            self.rows=self.sales.list_sales(filters)
            minimum=money(self.min_total.text()) if self.min_total.text().strip() else None
            maximum=money(self.max_total.text()) if self.max_total.text().strip() else None
            if minimum is not None and maximum is not None and minimum>maximum:raise StorageError('El total mínimo debe ser menor o igual al máximo.')
            self.rows=[row for row in self.rows if (minimum is None or row['total_cents']>=minimum) and (maximum is None or row['total_cents']<=maximum)]
            previous=[row for row in previous if (minimum is None or row['total_cents']>=minimum) and (maximum is None or row['total_cents']<=maximum)]
            lines=self.sales.list_lines([row['id'] for row in self.rows])
            self.dashboard.update_data(summarize_sales(self.rows,lines,previous),self.rows,previous,(start,min(end,date.today()) if end else None,prior_dates))
            active=[row for row in self.rows if not row['cancelled_at']]
            self.total_amount.setText(format_cop(sum(row['total_cents'] for row in active)))
            received=sum(row['received_cents'] for row in active)
            self.received_amount.setText(('Neto: ' if received<0 else '')+format_cop(received))
            self.received_amount.setToolTip('Cobros acumulados de estas ventas, seleccionadas por fecha de venta. Para ingresos por fecha del abono, consulta Dinero. Cobro neto ajustado por devoluciones y dinero por recuperar. Puede ser negativo si los ajustes superan lo cobrado. Consulta los movimientos efectivos en Dinero.')
            self.pending_amount.setText(format_cop(sum(row['pending_cents'] for row in active)))
            self._refresh_filter_labels()
            if end and end>date.today():self.summary_caption.setText(self.summary_caption.text()+f' Datos hasta {date.today():%d/%m/%Y}.')
            if prior_dates:self.summary_caption.setText(self.summary_caption.text()+f' Comparación: {prior_dates[0]:%d/%m/%Y} – {prior_dates[1]:%d/%m/%Y}.')
            descriptions={}
            for line in lines:descriptions.setdefault(line['sale_id'],[]).append(line['name'])
            self.table.setRowCount(len(self.rows))
            for i,s in enumerate(self.rows):
                for j,value in enumerate([s['sold_on'],s['customer_name'] or '—',s['invoice_ref'] or '—',format_cop(s['total_cents']),s['method_name'],s['account_name'],sale_state(s)]):self.table.setItem(i,j,QTableWidgetItem(value))
                self.table.removeCellWidget(i,3)
                self.table.setRowHeight(i,66)
                if s.get('partial'):
                    self.table.item(i,3).setText(format_cop(s['total_cents'])+f"\nAbonado: {format_cop(s['collected_cents'])}\nPendiente: {format_cop(s['pending_cents'])}")
                    text=self.table.item(i,3).text()
                    self.table.item(i,3).setData(Qt.UserRole+20,True)
                    amounts=QWidget();amounts.setAttribute(Qt.WA_TransparentForMouseEvents)
                    amounts_layout=QVBoxLayout(amounts);amounts_layout.setContentsMargins(8,2,8,2);amounts_layout.setSpacing(1)
                    for caption,color in zip(text.splitlines(),('#162e50','#137844','#ad4b0d')):
                        label=note(caption);label.setWordWrap(False);label.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
                        label.setStyleSheet('background: transparent; color: '+('#758198' if s['cancelled_at'] else color)+';')
                        amounts_layout.addWidget(label)
                    amounts.setToolTip(text);self.table.setCellWidget(i,3,amounts)
                    self.table.item(i,3).setToolTip(text)
                    widest=max(self.table.fontMetrics().horizontalAdvance(line) for line in text.splitlines())
                    self.table.setColumnWidth(3,max(self.table.columnWidth(3),widest+40))
                    self.table.setRowHeight(i,max(82,self.table.fontMetrics().lineSpacing()*3+24))
                names=descriptions.get(s['id'],[])
                if names:
                    self.table.item(i,1).setText((s['customer_name'] or '—')+'\n'+names[0]+(f' +{len(names)-1}' if len(names)>1 else ''))
                    self.table.item(i,1).setToolTip('\n'.join(names))
                if s.get('internal_note'):
                    customer = self.table.item(i, 1)
                    customer.setText('✎ ' + customer.text())
                    customer.setToolTip(note_tip(s['internal_note']) + '<br>' + escape(customer.toolTip()))
                action=QPushButton('Recuperar dinero' if s.get('recovery_pending_cents') else 'Confirmar cobro' if not s['received'] and not s['cancelled_at'] and not s.get('settled_by_return') else 'Ver detalle')
                action.setStyleSheet('font-size: 12px; padding: 7px 10px;')
                action.setSizePolicy(QSizePolicy.Minimum,QSizePolicy.Fixed)
                action.setCursor(Qt.PointingHandCursor)
                action.setToolTip(action.text())
                if self.column_fields and action.text() == 'Confirmar cobro':
                    action.setText('Cobrar')
                if s['pending_cents']>0 and not s['cancelled_at']:action.setObjectName('primary')
                action.clicked.connect(lambda checked=False,key=s['id'],collect=s['pending_cents']>0 and not s['cancelled_at']:self.open_sale_detail(key,collect))
                actions=with_attachment(action,self.sales.connection,'sale',s['id'])
                actions.layout().setContentsMargins(4,0,4,0)
                actions.layout().setAlignment(Qt.AlignVCenter)
                self.table.setCellWidget(i,7,actions)
                actions.ensurePolished()
                # Qt removes the cell's horizontal padding from the widget area.
                self.table.setColumnWidth(7,max(self.table.columnWidth(7),actions.sizeHint().width()+(8 if self.column_fields else 24)))
                status_item=self.table.item(i,6)
                self.table.setColumnWidth(6,max(self.table.columnWidth(6),self.table.fontMetrics().horizontalAdvance(status_item.text())+(24 if self.column_fields else 36)))
                status_item.setForeground(QColor('#758198' if s['cancelled_at'] else '#137844' if s['received'] and not s['pending_cents'] else '#975d00'))
                badge=note(status_item.text());badge.setAlignment(Qt.AlignCenter);badge.setWordWrap(False)
                badge.setStyleSheet('font-size: 12px; border-radius: 10px; padding: 4px 6px; color: '+('#758198' if s['cancelled_at'] else '#137844' if s['received'] and not s['pending_cents'] else '#975d00')+'; background: '+('#edf0f6' if s['cancelled_at'] else '#ddf5e8' if s['received'] and not s['pending_cents'] else '#fff0cd')+';')
                holder=QWidget();layout=QHBoxLayout(holder);layout.setContentsMargins(4,0,4,0);layout.addWidget(badge,0,Qt.AlignVCenter)
                holder.setAttribute(Qt.WA_TransparentForMouseEvents);self.table.setCellWidget(i,6,holder)
                # Include the action cell so the warning spans the whole row.
                self.table.setItem(i,7,QTableWidgetItem(''))
                for col, field in enumerate(self.column_fields, 8):
                    text = s['custom_values'].get(field.key, '')
                    item = QTableWidgetItem(text or '—')
                    item.setToolTip((text + '\n' if text else '') + 'Doble clic para abrir ' + field.name)
                    self.table.setItem(i, col, item)
                if s['pending_cents']>0 and not s['cancelled_at']:
                    today = date.today()
                    overdue = matches_aging(s, 'overdue', today)
                    if s.get('due_on'):
                        due = date.fromisoformat(s['due_on'])
                        cell = self.table.item(i, 0)
                        label = due_label(s, today)
                        short = f"{(today - due).days} d atraso" if overdue else 'Vence hoy' if due == today else f"Vence {due:%d/%m}"
                        cell.setText(s['sold_on'] + '\n' + short)
                        cell.setToolTip(f"Vencimiento: {due:%d/%m/%Y} · {label}")
                        cell.setForeground(QColor('#ad2631' if overdue else '#875500'))
                    for column in range(self.table.columnCount()):
                        self.table.item(i,column).setBackground(QColor('#fde8e8' if overdue else '#fff3df'))
                    for widget in (actions,holder):
                        widget.setAutoFillBackground(False)
                self.table.item(i,3).setTextAlignment(Qt.AlignRight|Qt.AlignVCenter)
            self.count.setText(f'Mostrando {len(self.rows)} ventas · Totales según los filtros activos');self.error.clear();self.error.hide()
        except (StorageError,ValidationError) as e:
            self.dashboard.clear_data();self.rows=[];self.table.setRowCount(0);self.count.setText('No disponible');self.error.setText(error_text(e));self.error.show()
            for label in (self.total_amount,self.received_amount,self.pending_amount):label.setText('—')
            self._refresh_filter_labels()

    def export_pdf(self):
        self.export_status.hide()
        self.refresh_sales()
        if self.error.text():return
        query = self.search.text()
        if query and any(query.casefold() in row.get('internal_note', '').casefold() for row in self.rows):
            query = 'Filtro interno'
        filters=[('Fecha de venta',self.date_button.text()),('Estado de cobro',self.state.currentText()),
                 ('Cuenta',self.account.currentText()),('Ventas incluidas',self.validity.currentText()),
                 ('IVA',self.vat_filter.currentText()),('Retención',self.withholding.currentText()),('Búsqueda',query or 'Sin búsqueda'),
                 ('Total mínimo · COP',self.min_total.text() or 'Sin mínimo'),
                 ('Total máximo · COP',self.max_total.text() or 'Sin máximo')]
        if self.aging.currentData():
            filters.append(('Cartera', self.aging.currentText()))
        if self.scope.currentData():
            filters.append(('Campo', self.scope.currentText()))
        html=build_sales_report(self.rows,filters,fields=self.sales.fields.list())
        path,_=QFileDialog.getSaveFileName(self,'Exportar ventas a PDF',
            f'Nimbo-ventas-{date.today()}.pdf','Documento PDF (*.pdf)')
        if not path:return
        try:
            if not path.lower().endswith('.pdf'):
                path+='.pdf'
                if Path(path).exists() and QMessageBox.question(self,'Reemplazar informe',
                    'Ya existe este PDF. ¿Quieres reemplazarlo?',QMessageBox.Yes|QMessageBox.No,
                    QMessageBox.No)!=QMessageBox.Yes:return
            write_money_pdf(path,html,title='Nimbo · Ventas')
            self.export_status.setText('PDF guardado en: '+path);self.export_status.show()
        except (OSError,ValueError,RuntimeError) as exc:
            self.error.setText(error_text(exc));self.error.show()

    def _clear_amounts(self):
        self.min_total.clear();self.max_total.clear()

    def _clear_dates(self):
        self.use_dates.setChecked(False);self.month.setCurrentIndex(0)

    def _refresh_filter_labels(self):
        self.date_button.setText((self.start.date().toString('dd/MM/yyyy')+' – '+self.end.date().toString('dd/MM/yyyy')) if self.use_dates.isChecked() else
            (self.month.currentText()+' '+str(self.year.currentData()) if self.month.currentData() else 'Todos los meses'))
        self.summary_caption.setText('Ventas vigentes · '+self.date_button.text()+' · según los filtros seleccionados.')
        extra=int(self.aging.currentData() is not None)+int(self.vat_filter.currentData() is not None)+int(self.validity.currentData() is not None)+int(self.withholding.currentData() is not None)+int(bool(self.min_total.text().strip() or self.max_total.text().strip()))
        self.more_button.setText('Más filtros'+(' · '+str(extra) if extra else ''))
        while self.chips.count():
            item=self.chips.takeAt(0)
            if item.widget():item.widget().deleteLater()
        self.chip_buttons=[]
        selections=[]
        if self.scope.currentData():
            selections.append((self.scope.currentText()[:25], lambda: self.scope.setCurrentIndex(0)))
        for combo in (self.validity,self.aging,self.withholding,self.vat_filter,self.state,self.account):
            if combo.currentData() is not None:
                selections.append((combo.currentText(),lambda checked=False,c=combo:c.setCurrentIndex(c.findData(None))))
        if self.month.currentData() or self.use_dates.isChecked():selections.append(('Fecha: '+self.date_button.text(),self._clear_dates))
        if self.min_total.text().strip() or self.max_total.text().strip():selections.append(('Total: '+(self.min_total.text() or '0')+' – '+(self.max_total.text() or 'sin máximo'),self._clear_amounts))
        for text,clear in selections:
            button=QPushButton(text+' ×');button.setToolTip('Quitar filtro: '+text)
            button.setStyleSheet('QPushButton { background: #e5ecff; color: #284bb5; border: 0; border-radius: 12px; padding: 5px 10px; }' + DISABLED_BUTTON_STYLE)
            button.clicked.connect(clear);self.chips.addWidget(button);self.chip_buttons.append(button)
        self.chips.addStretch()

    def changed(self,*args):
        if self.quotes.isVisible():
            row = self.quotes.selected()
            self.quotes.refresh(select=row['id'] if row else None)
        self.refresh_sales()
        self.sales_changed.emit()

    def refresh_sheet(self, entering=False):
        from .sales_sheet import SalesSheet
        old = self.registered
        config = self.sales.fields.list()
        if old is None or config != self.sheet_fields:
            sheet = SalesSheet(self)
            if old is not None:
                sheet.restore_view(old)
                self.sheet_layout.removeWidget(old)
                old.hide()
                old.deleteLater()
            self.sheet_fields = config
            self.registered = sheet
            self.sheet_layout.addWidget(sheet)
            sheet.show()
        self.registered.refresh_registered()
        if entering:
            self.registered.table.setFocus()

    def open_quick(self, entry_id=None):
        self.open_sheet(entry_id=entry_id)

    def open_sheet(self, *, sale_id=None, entry_id=None):
        if not self.preferences.sale_mode_enabled('sheet'):
            if sale_id is not None:
                self.open_sale_detail(sale_id)
            elif entry_id is not None:
                self.error.setText('Para completar esta fila, activa la tabla en Configuración → Ventas → Registro.')
                self.error.show()
            return
        if self.dialog and self.dialog.isVisible():
            self.dialog.raise_()
            return
        self.tabs.setCurrentIndex(self.registered_tab)
        sheet = self.registered
        if entry_id is not None:
            sheet.focus_entry(entry_id)
        elif sale_id is not None:
            sheet.target = sale_id
            sheet.clear_filters()
            sheet.target = None
            sheet.grid.setFocus()
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, sheet, sheet.reveal)
        else:
            if not sheet.records or sheet.records[0] or sheet.row_changed(0):
                sheet.insert_blank()
            sheet.table.setCurrentCell(0, 1)
            sheet.table.setFocus()

    def open_detail(self,*args):
        if self.dialog and self.dialog.isVisible():self.dialog.raise_();return
        row=selected_row(self.table)
        if not 0<=row<len(self.rows):return
        self.open_sale_detail(self.rows[row]['id'])

    def show_period(self,start=None,end=None):
        self.scope.setCurrentIndex(0)
        controls=(self.aging,self.month,self.use_dates,self.start,self.end,self.search,self.account,self.state,self.validity,self.withholding,self.vat_filter,self.min_total,self.max_total)
        for control in controls:control.blockSignals(True)
        self.month.setCurrentIndex(0);self.use_dates.setChecked(start is not None)
        if start is not None:self.start.setDate(QDate(start.year,start.month,start.day));self.end.setDate(QDate(end.year,end.month,end.day))
        self.search.clear();self.min_total.clear();self.max_total.clear()
        for combo in (self.account,self.aging,self.state,self.validity,self.withholding,self.vat_filter):combo.setCurrentIndex(0)
        for control in controls:control.blockSignals(False)
        self._custom_dates(start is not None);self.tabs.setCurrentIndex(1);self.refresh_accounts();self.refresh_sales()

    def show_pending(self, aging=None):
        self.scope.setCurrentIndex(0)
        self.aging.setCurrentIndex(self.aging.findData(aging))
        self.tabs.setCurrentIndex(1)
        self._clear_amounts()
        self.month.setCurrentIndex(0)
        self.validity.setCurrentIndex(0);self.search.clear();self.withholding.setCurrentIndex(0);self.vat_filter.setCurrentIndex(0);self.account.setCurrentIndex(0);self.use_dates.setChecked(False);self.state.setCurrentIndex(1);self.refresh_sales()
