"""Portable, bounded and verified backups. No live data is changed here."""
from contextlib import closing
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import stat
from tempfile import TemporaryDirectory
import zipfile
import zlib

from .backup_crypto import BackupError, encrypt, authenticated_archive, validate_password
from .version import VERSION
from .storage import StorageError
from .database import SCHEMA_VERSION
from .monthly_goals import GOAL_KEYS, valid_goal

MAX_FILE = 2 * 1024**3
MAX_TOTAL = 8 * 1024**3
MAX_ENTRIES = 100000
MAX_MANIFEST = 16 * 1024**2
PORTABLE_KEYS = (
    *GOAL_KEYS.values(),
    'business/name',
    'purchases/show_current_month_total', 'sales/require_customer_identification',
    'sales/vat_enabled_default', 'purchases/vat_enabled_default',
    'sales/require_retention_documents',
)


def portable_preferences(values):
    def valid(key, value):
        if key in GOAL_KEYS.values():
            return valid_goal(value)
        if key == 'business/name':
            return isinstance(value, str) and value.strip() and len(value) <= 120
        return key in PORTABLE_KEYS and type(value) is bool

    if not isinstance(values, dict) or not all(valid(k, v) for k, v in values.items()):
        raise BackupError('Las preferencias del respaldo no son válidas.')
    return values


def safe_path(name):
    if not isinstance(name, str) or not name or '\\' in name or ':' in name or '\x00' in name:
        raise BackupError('El respaldo contiene una ruta no válida.')
    parts = name.split('/')
    if any(part in ('', '.', '..') or part.endswith((' ', '.')) or any(ord(c)<32 or c in '<>\"|?*' for c in part) for part in parts):
        raise BackupError('El respaldo contiene una ruta no segura.')
    # Reject Windows reserved device paths even when validating on Linux.
    reserved = {'CON', 'PRN', 'AUX', 'NUL'} | {f'{p}{i}' for p in ('COM', 'LPT') for i in range(1, 10)}
    if any(part.split('.')[0].upper() in reserved for part in parts):
        raise BackupError('El respaldo contiene una ruta no portable.')
    return PurePosixPath(name)


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):h.update(chunk)
    return h.hexdigest()


def database_path(connection):
    value = next(r[2] for r in connection.execute('PRAGMA database_list') if r[1] == 'main')
    if not value:raise BackupError('La base debe estar guardada en disco.')
    return Path(value).resolve()


@lru_cache(maxsize=1)
def expected_schema():
    from .database import open_database
    with TemporaryDirectory(prefix='nimbo-schema-') as temp:
        db=open_database(Path(temp)/'schema.sqlite3')
        try:
            return {row[0]:{c[1]:c[2].upper() for c in db.execute('PRAGMA table_info("'+row[0]+'")')}
                    for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        finally:db.close()


def check_database(path):
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if not 19 <= version <= SCHEMA_VERSION:
            raise BackupError('Versión de base incompatible. Actualiza Nimbo si el respaldo es más reciente.')
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchone():
            raise BackupError('La base del respaldo no supera la comprobación de integridad.')
        if db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view')").fetchone():
            raise BackupError('La base contiene objetos no admitidos por Nimbo.')
        if version>=28:
            tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            early_templates = (version == 49 and 'template_preferences' not in tables
                               and 'photo' not in {r[1] for r in db.execute('PRAGMA table_info(operation_templates)')})
            for table,columns in expected_schema().items():
                if version < 50 and table == 'product_photos':continue
                if early_templates and table == 'template_preferences':continue
                if early_templates and table == 'operation_templates':
                    columns = {k: v for k, v in columns.items() if k != 'photo'}
                if version < 49 and table in ('operation_templates','template_preferences'):continue
                if version < 48 and table == 'purchase_edit_policy':continue
                if version < 48 and table == 'purchases':
                    columns = {k: v for k, v in columns.items() if k != 'internal_note'}
                if version < 47 and table == 'sales':
                    columns = {k: v for k, v in columns.items() if k != 'internal_note'}
                if version < 46 and table in ('operation_trash', 'operation_trash_policy', 'trash_reserved_ids', 'trash_receipt_dates'):continue
                if version < 45 and table in ("sale_trash", "sale_trash_policy"):continue
                if version < 44 and table in ('custom_fields','sale_field_values','hidden_columns'):continue
                if version < 43 and table == 'sale_edit_policy':continue
                if version < 43 and table == 'sales':
                    columns = {k: v for k, v in columns.items() if k not in ('registered_at', 'products_closed_at')}
                if version < 42 and table in ('sales', 'quotes'):
                    columns = {k: v for k, v in columns.items() if k not in ('discount_bps', 'discount_cents')}
                if version < 41 and table == 'receipt_design':continue
                if version < 39 and table in ('quote_design', 'quote_details'):continue
                if version < 40 and table == 'quote_design':
                    columns = {k: v for k, v in columns.items()
                               if k not in ('paper_size', 'header_image', 'footer_image')}
                if version < 38 and table in ('quotes', 'quote_lines'):continue
                if version < 37 and table == 'sales':
                    columns = {k: v for k, v in columns.items() if k != 'due_on'}
                if version<36 and table.startswith('monthly_expense_'):continue
                if version<34 and table=='inventory_minimums':continue
                # Schema 29 only adds these independent draft tables.
                if version==28 and table in ('quick_entries','quick_entry_settings'):continue
                if version<30 and table in ('contacts','contact_sales','contact_purchases'):continue
                if version<31 and table=='inventory_outflows':continue
                if version<35 and table in ('sale_payments','sale_payment_terms'):continue
                if version<32 and table in ('return_policy','sale_return_policies','sale_collection_amounts','customer_returns','customer_return_lines'):continue
                if version<35 and table=='customer_returns':columns={k:v for k,v in columns.items() if k!='recovery_debt_cents'}
                if version<33 and table=='customer_returns':columns={k:v for k,v in columns.items() if k not in ('cancelled_at','cancelled_on','cancellation_reason','recovery_due_cents','recovered_on','recovery_account_id')}
                actual={c[1]:c[2].upper() for c in db.execute('PRAGMA table_info("'+table+'")')}
                if table not in tables or any(actual.get(name)!=kind for name,kind in columns.items()):
                    raise BackupError('La estructura de la base está incompleta o no es compatible: '+table)
        for table in ('products', 'sales', 'purchases', 'attachments'):
            db.execute('SELECT * FROM '+table+' LIMIT 0')
        attachments = db.execute('SELECT relative_path,removed_at FROM attachments').fetchall()
    return version, attachments


def check_documents(root, attachments):
    for relative, removed in attachments:
        if not isinstance(relative, str):
            raise BackupError('Un adjunto tiene una ruta no válida.')
        name = safe_path(relative.replace('\\', '/'))
        path = root/'Documentos'/name
        if path.is_symlink() or not path.resolve().is_relative_to((root/'Documentos').resolve()):
            raise BackupError('Un adjunto apunta fuera de Documentos.')
        if not removed and not path.is_file():
            raise BackupError('Falta un documento vigente: '+str(name))


def create_backup(connection, target, preferences, *, password):
    validate_password(password)
    target = Path(target).absolute()
    if target.suffix.lower() != '.nimbo':
        raise BackupError('Guarda el respaldo cifrado con extensión .nimbo.')
    portable_preferences(preferences)
    source = database_path(connection).parent
    if target.resolve().is_relative_to((source/'Documentos').resolve()):
        raise BackupError('Guarda el respaldo fuera de Documentos.')
    if connection.in_transaction:raise BackupError('Termina la operación actual antes de respaldar.')
    try:
        if target.exists():raise BackupError('Ya existe ese archivo. Elige otro nombre.')
        target.parent.mkdir(parents=True, exist_ok=True)
        # Only ciphertext is staged on the backup drive.
        with TemporaryDirectory(prefix='.nimbo-backup-', dir=source) as temporary:
            stage = Path(temporary)
            with closing(sqlite3.connect(stage/'catalog.sqlite3')) as snapshot:
                connection.backup(snapshot)
            version, attachments = check_database(stage/'catalog.sqlite3')
            # Validate source references; copying the entire folder also keeps historical copies.
            check_documents(source, attachments)
            sources = {'catalog.sqlite3':stage/'catalog.sqlite3'}
            if (source/'logo.png').is_symlink():raise BackupError('El logo no puede ser un enlace.')
            if (source/'logo.png').is_file():sources['logo.png']=source/'logo.png'
            documents = source/'Documentos'
            if documents.is_symlink():raise BackupError('Documentos no puede ser un enlace.')
            if documents.exists():
                for path in documents.rglob('*'):
                    if path.is_symlink():raise BackupError('Documentos contiene enlaces; copia los archivos reales antes de respaldar.')
                    if path.is_file():sources['Documentos/'+path.relative_to(documents).as_posix()]=path
            if len(sources)>MAX_ENTRIES:raise BackupError('Demasiados archivos para un respaldo.')
            manifest = dict(format='nimbo-backup',format_version=1,app_version=VERSION,
                            schema_version=version,created_at=datetime.now(timezone.utc).isoformat(),
                            preferences=preferences,files={})
            total = 0; names = set()
            archive = stage/'archive.zip'
            with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,allowZip64=True) as output:
                for name,path in sources.items():
                    safe_path(name)
                    if name.casefold() in names:raise BackupError('Hay nombres de archivos incompatibles entre Linux y Windows.')
                    names.add(name.casefold()); size=path.stat().st_size; total+=size
                    if size>MAX_FILE or total>MAX_TOTAL:raise BackupError('El respaldo supera el límite de tamaño permitido.')
                    manifest['files'][name]={'size':size,'sha256':digest(path)}
                    output.write(path,name)
                encoded=json.dumps(manifest,ensure_ascii=False).encode('utf-8')
                if len(encoded)>MAX_MANIFEST:raise BackupError('El manifiesto supera el tamaño permitido.')
                output.writestr('manifest.json',encoded)
            with TemporaryDirectory(prefix='.nimbo-write-', dir=target.parent) as output_dir:
                encrypted = Path(output_dir) / 'backup.nimbo'
                with archive.open('rb') as plain, encrypted.open('xb') as stream:
                    encrypt(plain, stream, password)
                    stream.flush()
                    os.fsync(stream.fileno())
                archive.unlink()
                if unpack_backup(encrypted, stage/'verified', password=password) != manifest:
                    raise BackupError('El respaldo creado no coincide con el original.')
                with target.open('xb'):
                    pass
                try:
                    os.replace(encrypted, target)
                except OSError:
                    target.unlink(missing_ok=True)
                    raise
            return manifest
    except (OSError,StorageError,sqlite3.Error,zipfile.BadZipFile,ValueError) as error:
        raise BackupError('No se pudo crear el respaldo: '+str(error)) from error


def unpack_backup(archive, destination, *, password=None):
    path = Path(archive)
    try:
        with path.open('rb') as source:
            size = os.fstat(source.fileno()).st_size
            if size > MAX_TOTAL + 128 * 1024**2:
                raise BackupError('El respaldo supera el límite de tamaño permitido.')
            if path.suffix.lower() == '.zip' and password is None:
                if source.read(4) != b'PK\x03\x04':
                    raise BackupError('El ZIP anterior no es válido.')
                source.seek(0)
                return _unpack_zip(source, destination)
            with authenticated_archive(source, password, size) as verified:
                return _unpack_zip(verified, destination)
    except OSError as error:
        raise BackupError('No se pudo leer el respaldo: ' + str(error)) from error


def _unpack_zip(archive, destination):
    destination=Path(destination).absolute()
    created=False
    try:
        destination.mkdir(mode=0o700,parents=True,exist_ok=False);created=True
        with zipfile.ZipFile(archive) as source:
            entries=source.infolist()
            if len(entries)>MAX_ENTRIES+1:raise BackupError('Demasiados archivos en el respaldo.')
            names=set();total=0
            for entry in entries:
                safe_path(entry.filename)
                if (entry.is_dir() or entry.flag_bits & 1 or stat.S_ISLNK(entry.external_attr >> 16)
                        or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    raise BackupError('El respaldo contiene entradas no admitidas.')
                folded=entry.filename.casefold()
                if folded in names:raise BackupError('El respaldo contiene rutas duplicadas.')
                names.add(folded);total+=entry.file_size
                if entry.file_size>MAX_FILE or total>MAX_TOTAL:raise BackupError('El respaldo supera el límite de tamaño permitido.')
            info=source.getinfo('manifest.json')
            if info.file_size>MAX_MANIFEST:raise BackupError('Manifiesto demasiado grande.')
            manifest=json.loads(source.read(info))
            if not isinstance(manifest,dict) or manifest.get('format')!='nimbo-backup' or manifest.get('format_version')!=1:
                raise BackupError('Este archivo no es un respaldo completo de Nimbo compatible.')
            # Only display bounded, plain metadata from imported archives.
            for key in ('app_version', 'created_at'):
                value = manifest.get(key)
                if (not isinstance(value, str) or not value or len(value) > 64
                        or not value.isprintable() or '<' in value or '>' in value):
                    raise BackupError('Los datos de identificación del respaldo no son válidos.')
            portable_preferences(manifest.get('preferences'))
            files=manifest.get('files')
            if not isinstance(files,dict) or 'catalog.sqlite3' not in files:raise BackupError('Falta la base del respaldo.')
            if set(files)|{'manifest.json'} != {e.filename for e in entries}:raise BackupError('El inventario del respaldo no coincide con sus archivos.')
            for name, expected in files.items():
                if name not in ('catalog.sqlite3','logo.png') and not name.startswith('Documentos/'):
                    raise BackupError('Archivo no permitido en el respaldo: '+name)
                if not isinstance(expected,dict) or type(expected.get('size')) is not int or not isinstance(expected.get('sha256'),str):
                    raise BackupError('Inventario de archivos no válido.')
                entry=source.getinfo(name)
                if entry.file_size!=expected['size']:raise BackupError('Tamaño incorrecto: '+name)
                path=destination/safe_path(name);path.parent.mkdir(parents=True,exist_ok=True)
                with source.open(entry) as incoming,path.open('xb') as outgoing:
                    shutil.copyfileobj(incoming,outgoing,1024*1024)
                if digest(path)!=expected['sha256']:raise BackupError('El archivo está dañado: '+name)
        version,attachments=check_database(destination/'catalog.sqlite3')
        if version!=manifest.get('schema_version'):raise BackupError('La versión de la base no coincide con el manifiesto.')
        check_documents(destination,attachments)
        return manifest
    except (BackupError,OSError,StorageError,sqlite3.Error,zipfile.BadZipFile,ValueError,KeyError,TypeError,RuntimeError,zlib.error,EOFError) as error:
        if created:shutil.rmtree(destination,ignore_errors=True)
        if isinstance(error,BackupError):raise
        raise BackupError('No se pudo validar el respaldo: '+str(error)) from error
