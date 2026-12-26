"""Libro de una hoja. Los textos del usuario siempre son cadenas, nunca fórmulas."""
from decimal import Decimal
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile


def _column(number):
    name = ''
    while number:
        number, remainder = divmod(number - 1, 26)
        name = chr(65 + remainder) + name
    return name


def write_workbook(path, labels, rows):
    path = Path(path)
    base = 'http://schemas.openxmlformats.org'
    document = base + '/officeDocument/2006/relationships'
    spreadsheet = base + '/spreadsheetml/2006/main'
    package = base + '/package/2006'
    types = 'application/vnd.openxmlformats-officedocument.spreadsheetml'
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = tmp.name
    try:
        with ZipFile(name, 'w', ZIP_DEFLATED) as book:
            book.writestr('[Content_Types].xml', f'''<Types xmlns="{package}/content-types">
                <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
                <Override PartName="/xl/workbook.xml" ContentType="{types}.sheet.main+xml"/>
                <Override PartName="/xl/worksheets/sheet1.xml" ContentType="{types}.worksheet+xml"/>
                </Types>''')
            for file, kind, target in [('_rels/.rels', 'officeDocument', 'xl/workbook.xml'),
                    ('xl/_rels/workbook.xml.rels', 'worksheet', 'worksheets/sheet1.xml')]:
                book.writestr(file, f'''<Relationships xmlns="{package}/relationships">
                    <Relationship Id="rId1" Type="{document}/{kind}" Target="{target}"/>
                    </Relationships>''')
            book.writestr('xl/workbook.xml', f'''<workbook xmlns="{spreadsheet}" xmlns:r="{document}">
                <sheets><sheet name="Ventas" sheetId="1" r:id="rId1"/></sheets></workbook>''')
            with book.open('xl/worksheets/sheet1.xml', 'w') as out:
                out.write(f'<worksheet xmlns="{spreadsheet}"><sheetViews><sheetView workbookViewId="0">'
                          '<pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews>'
                          '<sheetFormatPr defaultColWidth="23" defaultRowHeight="16"/><sheetData>'.encode())
                from itertools import chain
                for n, row in enumerate(chain([labels], rows), 1):
                    element = ET.Element('row', r=str(n))
                    for i, value in enumerate(row, 1):
                        cell = ET.SubElement(element, 'c', r=f'{_column(i)}{n}')
                        if isinstance(value, (int, Decimal)):
                            ET.SubElement(cell, 'v').text = str(value)
                        elif value is not None:
                            cell.set('t', 'inlineStr')
                            text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', '', str(value))
                            ET.SubElement(ET.SubElement(cell, 'is'), 't').text = text
                    out.write(ET.tostring(element, encoding='utf-8'))
                out.write(f'</sheetData><autoFilter ref="A1:{_column(len(labels))}{n}"/></worksheet>'.encode())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)
