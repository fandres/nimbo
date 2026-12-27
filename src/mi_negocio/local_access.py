"""Acceso local a la interfaz. Independiente de SQLite y de los respaldos."""
import json
import math
import os
from pathlib import Path
import secrets
import stat
import tempfile
import time

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id


class AccessError(Exception):
    pass


def protect_directory(directory):
    """Limita los permisos únicamente en la carpeta privada de la aplicación."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != 'posix':
        return  # En Windows se heredan los permisos del perfil.
    if directory.is_symlink():
        raise AccessError('La carpeta de datos debe ser una carpeta local sin enlaces.')
    directory.chmod(0o700)
    for path in directory.iterdir():
        if (path.name in ('catalog.sqlite3', 'catalog.sqlite3-wal', 'catalog.sqlite3-shm',
                          'catalog.sqlite3-journal', '.acceso.json', '.bloqueo')
                or path.name.startswith('catalog.sqlite3.backup-')):
            info = path.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                path.chmod(0o600)


def private_write(path, data):
    """Reemplazo atómico. Un fallo de escritura conserva la clave anterior."""
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def recovery_code():
    value = secrets.token_hex(16).upper()
    return '-'.join(value[i:i+4] for i in range(0, len(value), 4))


def normalize_code(code):
    return ''.join(code.split()).replace('-', '').upper()


MIN_ACCESS_LENGTH = 4


def validate_password(password):
    if len(password.strip()) < MIN_ACCESS_LENGTH or len(password) > 256:
        raise AccessError(f'Usa un PIN o contraseña de {MIN_ACCESS_LENGTH} a 256 caracteres.')


def _digest(value, salt):
    try:
        return Argon2id(salt=salt, length=32, iterations=3, lanes=4, memory_cost=65536).derive(
            value.encode('utf-8'))
    except (UnsupportedAlgorithm, MemoryError) as error:
        raise AccessError('No se pudo comprobar la contraseña en este equipo.') from error


def _verifier(value):
    salt = secrets.token_bytes(16)
    return (salt + _digest(value, salt)).hex()


class LocalAccess:
    def __init__(self, directory):
        self.path = directory / '.acceso.json'
        self.picture = directory / '.bloqueo'
        self.failures = 0
        self.retry_at = 0
        self._state = {}
        try:
            state = json.loads(self.path.read_text(encoding='utf-8'))
            if (state['version'] != 1 or type(state['minutes']) is not int
                    or not 0 <= state['minutes'] <= 1440
                    or any(len(bytes.fromhex(state[k])) != 48 for k in ('password', 'recovery'))):
                raise ValueError
            self._state = state
        except FileNotFoundError:
            pass
        except (KeyError, TypeError, ValueError, OSError) as error:
            raise AccessError('No se pudo leer la configuración de acceso. Se conservan tus datos.') from error

    @property
    def enabled(self):
        return bool(self._state)

    @property
    def minutes(self):
        return self._state.get('minutes', 0)

    def _save(self, **changes):
        state = dict(self._state, **changes)
        try:
            private_write(self.path, json.dumps(state).encode('utf-8'))
        except OSError as error:
            raise AccessError('No se pudo guardar la configuración de acceso.') from error
        self._state = state

    def _verify(self, key, value):
        remaining = math.ceil(self.retry_at - time.monotonic())
        if remaining > 0:
            raise AccessError(f'Espera {remaining} segundos antes de volver a intentar.')
        if not self.enabled:
            raise AccessError('La contraseña de inicio está desactivada.')
        stored = bytes.fromhex(self._state[key])
        if not secrets.compare_digest(_digest(value, stored[:16]), stored[16:]):
            self.failures += 1
            if self.failures >= 5:
                self.retry_at = time.monotonic() + min(60, 5 * (self.failures - 4))
            raise AccessError('Código de recuperación incorrecto.' if key == 'recovery'
                              else 'Contraseña incorrecta.')
        self.failures = 0
        self.retry_at = 0

    def authenticate(self, password):
        self._verify('password', password)

    def enable(self, password, code):
        if self.enabled:
            raise AccessError('Ya hay una contraseña configurada.')
        validate_password(password)
        self._save(version=1, minutes=0, password=_verifier(password),
                   recovery=_verifier(normalize_code(code)))

    def set_minutes(self, minutes):
        if not self.enabled or type(minutes) is not int or not 0 <= minutes <= 1440:
            raise AccessError('Activa la contraseña y elige entre 1 y 1440 minutos.')
        self._save(minutes=minutes)

    def change(self, current, password):
        self.authenticate(current)
        validate_password(password)
        self._save(password=_verifier(password))

    def rotate(self, current, code):
        self.authenticate(current)
        self._save(recovery=_verifier(normalize_code(code)))

    def verify_code(self, code):
        self._verify("recovery", normalize_code(code))

    def recover(self, old_code, password, code):
        self.verify_code(old_code)
        validate_password(password)
        self._save(password=_verifier(password), recovery=_verifier(normalize_code(code)))

    def disable(self, password):
        self.authenticate(password)
        try:
            self.path.unlink()
        except OSError as error:
            raise AccessError('No se pudo desactivar la contraseña.') from error
        self._state = {}
