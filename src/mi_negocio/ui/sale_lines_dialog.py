"""Corrección desde el detalle o ampliación directa de una venta."""
from .numeric_spinbox import NumericSpinBox as QSpinBox
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QTableWidget,QPushButton,QComboBox,QHeaderView
from ..sales import SaleLineInput,money
from ..sale_editing import edited_totals, extended_lines
from ..catalog import ValidationError
from ..storage import StorageError
from .sales_widgets import amount,note,cents_text,error_text
from .form_validation import check,choice,amount_issue
from .style import STYLE,format_cop
from .discount_fields import DiscountFields


class SaleLinesDialog(QDialog):
    def __init__(self,connection,lines,parent=None, *, discount=None, shipping_charged=0,
                 sale=None, sales=None):
        super().__init__(parent)
        self.sale, self.sales = sale, sales
        self.collect_after = False
        self.setModal(True)
        self.setWindowTitle('Agregar productos o accesorios' if sale else 'Corregir productos de la venta')
        self.resize(900,480);self.setStyleSheet(STYLE)
        self.rows=[];self.result_lines=None
        root=QVBoxLayout(self)
        if sale:
            root.addWidget(note(f"Venta #{sale['id']} · {sale['customer_name']} · {format_cop(sale['total_cents'])}", 'cardTitle'))
            root.addWidget(note('Agrega solo los artículos nuevos. Se conservan los cobros y se aplican el IVA y el descuento de la venta.'))
            root.addWidget(note(sales.edit_deadline_text(sale)))
            if not sale['stock_tracked']:
                root.addWidget(note('Esta venta no controla existencias. Los artículos nuevos no descontarán inventario.'))
        else:
            root.addWidget(note('Productos, cantidades y precios','cardTitle'))
            self.instructions = note('Los cambios se aplicarán al pulsar Guardar cambios en el detalle. Se comprobará el stock disponible.')
            root.addWidget(self.instructions)
        self.catalog=[dict(r) for r in connection.execute('SELECT id,code,name,active,price_cop_cents FROM products ORDER BY name')]
        self.table=QTableWidget(0,4);self.table.setHorizontalHeaderLabels(['Producto','Cantidad','Precio · COP',''])
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch)
        self.table.setColumnWidth(1,110);self.table.setColumnWidth(2,180)
        root.addWidget(self.table,1)
        for line in lines:self.add_line(line)
        add=QPushButton('+ Agregar producto');add.clicked.connect(lambda:self.add_line());root.addWidget(add)
        self.shipping_charged = shipping_charged
        if sale:
            self.summary = note('', 'fieldHeading')
            root.addWidget(self.summary)
        else:
            self.discount = DiscountFields(**(discount or {}))
            root.addWidget(self.discount)
        self.error=note('','error');root.addWidget(self.error)
        self.footer=footer=QHBoxLayout();cancel=QPushButton('Cancelar');apply=QPushButton('Aplicar al detalle');apply.setObjectName('primary')
        self.apply_button = apply
        footer.addWidget(cancel);footer.addWidget(apply);root.addLayout(footer)
        cancel.clicked.connect(self.reject);apply.clicked.connect(self.apply)
        if sale:
            apply.setText('Guardar productos')
            self.collect = QPushButton('Guardar y cobrar saldo')
            footer.addWidget(self.collect)
            self.collect.clicked.connect(lambda: self.apply(collect=True))
            self.add_line()

    def add_line(self,line=None):
        row=self.table.rowCount();self.table.insertRow(row)
        product=QComboBox();product.addItem('Selecciona un producto',None)
        for p in self.catalog:
            if p['active'] or (line and p['id']==line.product_id):product.addItem(p['code']+' · '+p['name'],p['id'])
        qty=QSpinBox();qty.setRange(1,999999999);price=amount(line.unit_price_cents if line else 0)
        if line:product.setCurrentIndex(product.findData(line.product_id));qty.setValue(line.quantity)
        remove=QPushButton('Quitar');remove.setObjectName('removeAction')
        controls=(product,qty,price,remove);self.rows.append(controls)
        for col,w in enumerate(controls):self.table.setCellWidget(row,col,w)
        self.table.setColumnWidth(3, remove.sizeHint().width() + 24)
        self.table.setRowHeight(row,54)
        remove.clicked.connect(lambda:self.remove_line(controls))
        def fill_price():
            value = next((p['price_cop_cents'] for p in self.catalog if p['id'] == product.currentData()), 0)
            price.setText(cents_text(value))
        product.currentIndexChanged.connect(fill_price)
        if self.sale:
            for signal in (product.currentIndexChanged, qty.valueChanged, price.textChanged):
                signal.connect(self.update_summary)
            self.update_summary()

    def remove_line(self,controls):
        row=self.rows.index(controls);self.rows.pop(row);self.table.removeRow(row)
        if self.sale:
            self.update_summary()

    def current_lines(self):
        return tuple(SaleLineInput(p.currentData(),q.value(),money(v.text())) for p,q,v,_ in self.rows)

    def update_summary(self):
        self.collect.setEnabled(False)
        try:
            lines = extended_lines(self.sale, self.current_lines())
            total = edited_totals(self.sale, lines).total_cents
        except ValidationError as error:
            self.summary.setText(error_text(error))
            return
        paid = self.sale['collected_cents']
        self.summary.setText(f'Nuevo total {format_cop(total)}  ·  Cobrado {format_cop(paid)}  ·  '
                             f'Saldo por cobrar {format_cop(total-paid)}')
        self.collect.setEnabled(total > paid and bool(self.rows) and all(p.currentData() for p, *_ in self.rows))

    def apply(self, *, collect=False):
        issues=[]
        for product,qty,price,_ in self.rows:
            issues.extend([choice(product,'un producto'),amount_issue(price,'Precio')])
        if not self.rows:issues.append((self.table,'Agrega al menos un producto o servicio.'))
        if not check(self,issues,self.error):return
        lines=self.current_lines()
        if self.sale:
            try:
                self.sales.add_products(self.sale['id'], lines, expected_sale=self.sale)
            except (StorageError, ValidationError) as error:
                self.error.setText(error_text(error))
                self.error.show()
                return
            self.collect_after = collect
            self.accept()
            return
        if not check(self, [self.discount.issue(lines, self.shipping_charged)], self.error,
                     clear_message_on_edit=True):
            return
        self.save_correction(lines, self.discount.values())

    def save_correction(self, lines, discount):
        self.result_lines = lines
        self.result_discount = discount
        self.accept()


class SheetLinesDialog(SaleLinesDialog):
    """Desde la hoja se guarda la corrección sin pasar por el detalle completo."""
    def __init__(self, sales, sale, column, parent):
        from ..discounts import discount_inputs
        self.original = sale
        self.original_lines = extended_lines(sale, ())
        super().__init__(sales.connection, self.original_lines, parent, sales=sales,
                         discount=discount_inputs(sale), shipping_charged=sale['shipping_charged_cents'])
        self.setWindowTitle(f"Editar venta #{sale['id']} — Nimbo")
        self.apply_button.setText('Guardar cambios')
        self.table.horizontalHeaderItem(2).setText('Precio unitario · COP')
        self.instructions.setText(f"Venta #{sale['id']} · {sale['customer_name']} · {sales.edit_deadline_text(sale)}")
        self.summary = note('', 'fieldHeading')
        self.layout().insertWidget(self.layout().indexOf(self.error), self.summary)
        self.discount.changed.connect(self.update_summary)
        self.update_summary()
        if self.rows:
            control = self.rows[0][{'product':0, 'quantity':1, 'total':2}[column]]
            control.setFocus()
            if column != 'product':
                control.selectAll()

    def add_line(self, line=None):
        super().add_line(line)
        product, qty, price, _ = self.rows[-1]
        for signal in (product.currentIndexChanged, qty.valueChanged, price.textChanged):
            signal.connect(self.update_summary)
        if line is None:
            self.update_summary()

    def remove_line(self, controls):
        super().remove_line(controls)
        self.update_summary()

    def update_summary(self):
        try:
            totals = edited_totals(self.original, self.current_lines(), self.discount.values())
        except ValidationError as exc:
            self.summary.setText(error_text(exc))
            return
        self.summary.setText(f"Total anterior {format_cop(self.original['total_cents'])}    ·    "
                             f"Nuevo total {format_cop(totals.total_cents)}")

    def save_correction(self, lines, discount):
        from ..discounts import discount_inputs
        sale = self.original
        if lines == self.original_lines and discount == discount_inputs(sale):
            self.reject()
            return
        try:
            self.sales.save_detail(sale['id'], invoice_ref=sale['invoice_ref'],
                has_withholding=sale['has_withholding'], tracking_number=sale['tracking_number'],
                lines=lines, discount=discount, expected_sale=sale)
        except (StorageError, ValidationError) as exc:
            self.error.setText(error_text(exc))
            self.error.show()
            return
        self.accept()
