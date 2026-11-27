"""Intercambio CSV del catálogo con vista previa y aplicación atómica."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import csv
import hashlib
import io
import json
import os
import tempfile
import unicodedata
from .catalog import ProductInput, validate_product, ValidationError
from .storage import operation, StorageError

HEADERS=('codigo','nombre','tipo','precio_cop','activo','marca','subtipo')
MODES=('create','update','both')
MAX_ROWS=10000
MAX_BYTES=10*1024*1024


def safe_text(value):
    value=str(value)
    return "'"+value if value.startswith("'") or value.lstrip().startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n')) else value


def original_text(value):
    if value.startswith("'") and safe_text(value[1:])==value:return value[1:]
    return value


def write_csv(path,products=()):
    path=Path(path)
    handle,name=tempfile.mkstemp(prefix='.nimbo-catalog-',dir=path.parent)
    try:
        with os.fdopen(handle,'w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.writer(stream,delimiter=';');writer.writerow(HEADERS)
            for p in products:
                writer.writerow([safe_text(p.code),safe_text(p.name),'Producto' if p.kind=='product' else 'Servicio',
                    f'{p.price_cop_cents//100},{p.price_cop_cents%100:02d}','Sí' if p.active else 'No',safe_text(p.brand),safe_text(p.subtype)])
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFD',value.strip().lower()) if not unicodedata.combining(c))


def read_csv(path):
    path=Path(path)
    if path.stat().st_size>MAX_BYTES:raise ValueError('El CSV supera 10 MB.')
    try:text=path.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError as exc:raise ValueError('Guarda el archivo como CSV UTF-8.') from exc
    try:
        first=text.splitlines()[0] if text.splitlines() else ''
        delimiter=max((';',',','\t'),key=first.count)
        reader=csv.reader(io.StringIO(text,newline=''),delimiter=delimiter,strict=True)
        headers=next(reader,None)
        if headers is None or tuple(normalized(h) for h in headers)!=HEADERS:
            raise ValueError('Usa las columnas de la plantilla: '+', '.join(HEADERS)+'.')
        rows=[]
        for values in reader:
            if not values or all(not v.strip() for v in values):continue
            if len(values)!=len(HEADERS):raise ValueError(f'Fila {reader.line_num}: se esperaban siete columnas.')
            rows.append(tuple(original_text(v) if i in (0,1,5,6) else v for i,v in enumerate(values)))
            if len(rows)>MAX_ROWS:raise ValueError('El archivo supera 10.000 registros.')
        if not rows:raise ValueError('La plantilla está vacía. Agrega productos o servicios.')
        return tuple(rows)
    except csv.Error as exc:raise ValueError('No se pudo leer el CSV: '+str(exc)) from exc


@dataclass(frozen=True)
class PreviewRow:
    line: int
    values: tuple
    action: str
    message: str
    data: object=None
    product_id: int|None=None


@dataclass(frozen=True)
class Preview:
    source: tuple
    mode: str
    token: str
    rows: tuple

    @property
    def valid(self):return not any(r.action=='error' for r in self.rows)

    @property
    def counts(self):return Counter(r.action for r in self.rows)


def snapshot(repo):
    rows=repo.connection.execute(repo.SELECT_PRODUCTS+' ORDER BY p.id').fetchall()
    data=[dict(r) for r in rows]
    return {r['code']:r for r in data},hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def preview(repo,source,mode='both'):
    if mode not in MODES:raise ValueError('Selecciona cómo importar el catálogo.')
    existing,token=snapshot(repo);duplicates=Counter(r[0] for r in source);result=[]
    for line,values in enumerate(source,2):
        code,name,kind,price,active,brand,subtype=values
        old=existing.get(code)
        try:
            if duplicates[code]>1:raise ValueError('Código repetido dentro del archivo.')
            kinds={'producto':'product','servicio':'service','product':'product','service':'service'}
            flags={'si':True,'no':False,'1':True,'0':False,'true':True,'false':False}
            if normalized(active) not in flags:raise ValueError('Activo debe ser Sí o No.')
            data=validate_product(ProductInput(code,name,kinds.get(normalized(kind),kind),price,flags[normalized(active)],brand,subtype))
            if (mode=='create' and old) or (mode=='update' and not old):
                result.append(PreviewRow(line,values,'skip','Código existente; no se crea.' if old else 'Código nuevo; no se actualiza.'));continue
            if old and old['kind']!=data.kind and repo.connection.execute('SELECT 1 FROM inventory_movements WHERE product_id=? LIMIT 1',(old['id'],)).fetchone():
                raise ValueError('No se puede cambiar el tipo: tiene movimientos de inventario.')
            changes=[]
            if old:
                for key,label in (('name','nombre'),('kind','tipo'),('price_cop_cents','precio'),('active','estado'),('brand','marca'),('subtype','subtipo')):
                    if old[key]!=getattr(data,key):changes.append(label)
            action='update' if old and changes else 'skip' if old else 'create'
            message='Cambiar: '+', '.join(changes) if changes else 'Sin cambios.' if old else 'Nuevo registro.'
            result.append(PreviewRow(line,values,action,message,data,old['id'] if old else None))
        except ValidationError as exc:result.append(PreviewRow(line,values,'error',' '.join(exc.errors.values())))
        except ValueError as exc:result.append(PreviewRow(line,values,'error',str(exc)))
    return Preview(tuple(source),mode,token,tuple(result))


def apply_preview(repo,plan):
    if not plan.valid:raise StorageError('Corrige los errores antes de importar.')
    with operation(repo.connection):
        fresh=preview(repo,plan.source,plan.mode)
        if fresh.token!=plan.token:raise StorageError('El catálogo cambió desde la vista previa. Vuelve a revisarla.')
        if not fresh.valid:raise StorageError('Los datos cambiaron. Vuelve a revisar la vista previa.')
        now=datetime.now(timezone.utc).isoformat()
        for row in fresh.rows:
            if row.action not in ('create','update'):continue
            d=row.data
            brand=repo._option_id('brand',d.brand);subtype=repo._option_id('subtype',d.subtype)
            values=(d.code,d.name,d.kind,d.price_cop_cents,int(d.active),now,brand,subtype)
            if row.action=='create':
                repo.connection.execute('INSERT INTO products(code,name,kind,price_cop_cents,active,updated_at,brand_id,subtype_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)',(*values,now))
            else:
                repo.connection.execute('UPDATE products SET code=?,name=?,kind=?,price_cop_cents=?,active=?,updated_at=?,brand_id=?,subtype_id=? WHERE id=?',(*values,row.product_id))
        return fresh.counts
