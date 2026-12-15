"""Diseño de página para documentos comerciales del negocio."""
from dataclasses import asdict, dataclass

from .storage import StorageError, operation


@dataclass(frozen=True, kw_only=True)
class PageDesign:
    background: bytes | None = None
    mode: str = 'none'
    top_mm: int = 25
    bottom_mm: int = 20
    paper_size: str = 'Letter'
    header_image: bytes | None = None
    footer_image: bytes | None = None

    def validate(self):
        if self.mode != 'none' and not self.background:
            raise StorageError('Carga una imagen para el fondo o selecciona Sin fondo.')


def migrate_receipt_design(connection):
    connection.execute("""CREATE TABLE IF NOT EXISTS receipt_design(
        id INTEGER PRIMARY KEY CHECK(id=1),
        paper_size TEXT NOT NULL DEFAULT 'Letter' CHECK(paper_size IN ('A4','Letter','Legal')),
        mode TEXT NOT NULL CHECK(mode IN ('none','frame','watermark')),
        background BLOB, header_image BLOB, footer_image BLOB,
        top_mm INTEGER NOT NULL CHECK(top_mm BETWEEN 12 AND 85),
        bottom_mm INTEGER NOT NULL CHECK(bottom_mm BETWEEN 12 AND 55))""")
    connection.execute('PRAGMA user_version=41')


def receipt_design(connection):
    with operation(connection):
        row = connection.execute("""SELECT paper_size, mode, background, header_image, footer_image,
                                    top_mm, bottom_mm FROM receipt_design WHERE id=1""").fetchone()
        return PageDesign(**row) if row else PageDesign()


def save_receipt_design(connection, design: PageDesign):
    design.validate()
    with operation(connection):
        connection.execute("""INSERT OR REPLACE INTO receipt_design(
            id, paper_size, mode, background, header_image, footer_image, top_mm, bottom_mm)
            VALUES(1, :paper_size, :mode, :background, :header_image, :footer_image, :top_mm, :bottom_mm)""",
                           asdict(design))
