"""Vista del PDF final en memoria. Solo se escribe al elegir un destino."""
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSaveFile
from PySide6.QtGui import QPageLayout
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewWidget
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QVBoxLayout)

from .money_report import render_pdf, render_pages
from .sales_widgets import note
from .style import STYLE


class PdfPreview(QDialog):
    def __init__(self, parent, title, filename, html, **options):
        super().__init__(parent)
        self.filename = filename
        self.saved_path = None
        self.title = title
        self.setWindowTitle(f'Vista previa · {title}')
        self.setStyleSheet(STYLE)
        space = self.screen().availableGeometry()
        self.resize(min(940, space.width() - 40), min(960, space.height() - 66))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        header = QHBoxLayout()
        header.addWidget(note(title, 'cardTitle'), 1)
        self.pages = QLabel()
        header.addWidget(self.pages)
        self.zoom = QComboBox()
        self.zoom.setAccessibleName('Ampliación del documento')
        self.zoom.addItems(['Ajustar al ancho', 'Página completa', '100 %', '125 %', '150 %', '200 %'])
        header.addWidget(self.zoom)
        layout.addLayout(header)
        self.printer = QPrinter()
        self.printer.setOutputFormat(QPrinter.PdfFormat)
        self.printer.setResolution(96)
        self.viewer = QPrintPreviewWidget(self.printer, self)
        self.viewer.setViewMode(QPrintPreviewWidget.SinglePageView)
        self.viewer.setZoomMode(QPrintPreviewWidget.FitToWidth)
        self.zoom.currentIndexChanged.connect(self.change_zoom)
        layout.addWidget(self.viewer, 1)
        footer = QHBoxLayout()
        layout.addLayout(footer)
        if filename:
            footer.addWidget(note('Revisa el documento antes de guardar el archivo.'), 1)
        else:
            footer.addWidget(note('Borrador · Vuelve al formulario para editar y guardar.'), 1)
        back = QPushButton('Cerrar' if filename else 'Volver a editar')
        back.clicked.connect(self.reject)
        footer.addWidget(back)
        if filename:
            self.save = QPushButton('Guardar PDF…')
            self.save.setObjectName('primary')
            self.save.clicked.connect(self.save_pdf)
            footer.addWidget(self.save)

        self.buffer = QBuffer(self)
        self.buffer.open(QIODevice.ReadWrite)
        # La vista y el archivo se dibujan con los mismos datos y márgenes.
        options.update(title=title, orientation=QPageLayout.Portrait)
        render_pdf(self.buffer, html, **options)
        self.buffer.seek(0)
        self.viewer.paintRequested.connect(lambda printer: render_pages(printer, html, **options))
        self.viewer.previewChanged.connect(self.update_count)
        self.viewer.updatePreview()

    def update_count(self):
        count = self.viewer.pageCount()
        self.pages.setText('1 página' if count == 1 else f'{count} páginas')

    def change_zoom(self, index):
        if index < 2:
            self.viewer.setZoomMode((QPrintPreviewWidget.FitToWidth, QPrintPreviewWidget.FitInView)[index])
        else:
            self.viewer.setZoomMode(QPrintPreviewWidget.CustomZoom)
            self.viewer.setZoomFactor((1, 1.25, 1.5, 2)[index - 2])

    def save_pdf(self):
        path, _ = QFileDialog.getSaveFileName(self, self.title, self.filename, 'PDF (*.pdf)')
        if not path:
            return
        if not path.lower().endswith('.pdf'):
            path += '.pdf'
            if Path(path).exists() and QMessageBox.question(
                    self, self.title, 'El PDF ya existe. ¿Quieres reemplazarlo?',
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        output = QSaveFile(path)
        if (not output.open(QIODevice.WriteOnly)
                or output.write(self.buffer.data()) != self.buffer.size() or not output.commit()):
            QMessageBox.warning(self, self.title, 'No se pudo guardar el PDF. Revisa la ubicación y los permisos.\n'
                                + output.errorString())
            return
        self.saved_path = path
        self.accept()


def preview_pdf(parent, title, filename, html, **options):
    dialog = PdfPreview(parent, title, filename, html, **options)
    try:
        dialog.exec()
        return dialog.saved_path
    finally:
        dialog.deleteLater()
