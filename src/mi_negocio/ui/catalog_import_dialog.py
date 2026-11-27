"""Vista previa de importación de catálogo; nada se guarda sin confirmación."""
from PySide6.QtCore import Signal, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QComboBox,QPushButton,QLabel,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QMessageBox
from ..catalog_transfer import read_csv,preview,apply_preview
from ..storage import StorageError

LABELS={'create':'Crear','update':'Actualizar','skip':'Omitir','error':'Error'}


class CatalogImportDialog(QDialog):
    imported=Signal()

    def __init__(self,repository,path,parent=None):
        super().__init__(parent);self.repository=repository;self.path=path;self.plan=None
        self.setWindowTitle('Importar catálogo — Nimbo');self.resize(1050,650)
        box=QVBoxLayout(self)
        intro=QLabel('Revisa cada fila antes de guardar. Los códigos identifican los registros; no se importan existencias.');intro.setWordWrap(True);box.addWidget(intro)
        actions=QHBoxLayout();self.mode=QComboBox()
        for label,value in [('Crear nuevos y actualizar existentes','both'),('Solo crear códigos nuevos','create'),('Solo actualizar códigos existentes','update')]:self.mode.addItem(label,value)
        actions.addWidget(self.mode);reload=QPushButton('Volver a leer el archivo');reload.clicked.connect(self.refresh);actions.addWidget(reload);actions.addStretch();box.addLayout(actions)
        self.table=QTableWidget(0,9);self.table.setHorizontalHeaderLabels(['Fila','Acción','Código','Nombre','Tipo','Precio COP','Activo','Marca / subtipo','Resultado'])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers);self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        for column,width in ((3,240),(7,170),(8,320)):
            self.table.horizontalHeader().setSectionResizeMode(column,QHeaderView.Interactive)
            self.table.setColumnWidth(column,width)
        self.table.setWordWrap(True)
        box.addWidget(self.table,1)
        self.summary=QLabel();self.summary.setWordWrap(True);box.addWidget(self.summary)
        self.error=QLabel();self.error.setWordWrap(True);self.error.setStyleSheet('color:#b42332');box.addWidget(self.error)
        buttons=QHBoxLayout();cancel=QPushButton('Cancelar');cancel.clicked.connect(self.reject)
        self.save=QPushButton('Confirmar importación');self.save.setObjectName('primary');self.save.clicked.connect(self.persist)
        buttons.addWidget(cancel);buttons.addWidget(self.save);box.addLayout(buttons)
        self.mode.currentIndexChanged.connect(self.refresh);self.refresh()

    def refresh(self,*args):
        self.plan=None;self.save.setEnabled(False);self.error.clear();self.table.setRowCount(0);self.summary.clear()
        try:
            self.plan=preview(self.repository,read_csv(self.path),self.mode.currentData())
            self.table.setRowCount(len(self.plan.rows))
            for i,row in enumerate(self.plan.rows):
                code,name,kind,price,active,brand,subtype=row.values
                for j,value in enumerate((str(row.line),LABELS[row.action],code,name,kind,price,active,brand+' / '+subtype,row.message)):
                    item=QTableWidgetItem(value);item.setToolTip(value)
                    if row.action=='error':item.setBackground(QColor('#fff0f0'));item.setForeground(QColor('#b42332'))
                    self.table.setItem(i,j,item)
            self.table.resizeRowsToContents()
            counts=self.plan.counts
            self.summary.setText(f"Crear: {counts['create']} · Actualizar: {counts['update']} · Omitir: {counts['skip']} · Errores: {counts['error']}")
            self.save.setEnabled(self.plan.valid and counts['create']+counts['update']>0)
            if not self.plan.valid:self.error.setText('Corrige el CSV y pulsa «Volver a leer el archivo». No se guardará ninguna fila mientras haya errores.')
        except (OSError,ValueError,StorageError) as exc:self.error.setText(str(exc))

    def persist(self):
        if not self.plan or not self.plan.valid:return
        counts=self.plan.counts
        message=f"Se crearán {counts['create']} registros y se actualizarán {counts['update']}.\nLas actualizaciones reemplazan los datos del catálogo con los valores del CSV, incluidos campos vacíos.\nLas ventas, compras y existencias no se modifican.\n¿Deseas continuar?"
        if QMessageBox.question(self,'Confirmar importación',message,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        try:
            apply_preview(self.repository,self.plan);self.imported.emit();self.accept()
        except (StorageError,ValueError) as exc:
            self.error.setText(str(exc));self.save.setEnabled(False)
