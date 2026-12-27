"""Lectura independiente del archivo producido, solo durante las pruebas."""
from PySide6.QtPdf import QPdfDocument


def preview_document(dialog):
    doc = QPdfDocument(dialog)
    dialog.buffer.seek(0)
    doc.load(dialog.buffer)
    assert doc.status() == QPdfDocument.Status.Ready
    assert doc.pageCount() == dialog.viewer.pageCount()
    return doc
