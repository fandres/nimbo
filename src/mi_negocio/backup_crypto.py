"""Nimbo envelope v1. Fixed parameters prevent file-controlled KDF costs."""
from os import urandom
from struct import Struct
from tempfile import TemporaryFile

from cryptography.exceptions import InvalidTag, UnsupportedAlgorithm
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id


class BackupError(Exception):
    pass


MAGIC = b'NIMBO\x00\x01'
HEADER = Struct('>7s16s12s')
TAG_SIZE = 16
CHUNK = 1024 * 1024
MIN_PASSWORD = 12
INVALID = 'Contraseña incorrecta o respaldo dañado. No se pudo verificar su integridad.'


def validate_password(password):
    if not isinstance(password, str) or len(password.strip()) < MIN_PASSWORD:
        raise BackupError(f'Usa una contraseña de al menos {MIN_PASSWORD} caracteres.')
    if '\x00' in password or len(password.encode('utf-8')) > 1024:
        raise BackupError('La contraseña contiene caracteres no admitidos o supera 1024 bytes.')


def _cipher(password, salt, nonce):
    try:
        key = Argon2id(salt=salt, length=32, iterations=3, lanes=4,
                       memory_cost=65536).derive(password.encode('utf-8'))
        return Cipher(algorithms.AES(key), modes.GCM(nonce))
    except (UnsupportedAlgorithm, MemoryError) as error:
        raise BackupError('El equipo no pudo iniciar el cifrado de respaldos.') from error


def encrypt(source, target, password):
    validate_password(password)
    salt, nonce = urandom(16), urandom(12)
    header = HEADER.pack(MAGIC, salt, nonce)
    encoder = _cipher(password, salt, nonce).encryptor()
    encoder.authenticate_additional_data(header)
    target.write(header)
    while chunk := source.read(CHUNK):
        target.write(encoder.update(chunk))
    target.write(encoder.finalize())
    target.write(encoder.tag)


def authenticated_archive(source, password, size):
    """Return a private, seekable file only after GCM has verified the whole stream."""
    if size <= HEADER.size + TAG_SIZE:
        raise BackupError(INVALID)
    header = source.read(HEADER.size)
    if len(header) != HEADER.size:
        raise BackupError(INVALID)
    magic, salt, nonce = HEADER.unpack(header)
    if magic != MAGIC:
        raise BackupError('Formato de respaldo cifrado no válido o incompatible.')
    if not password:
        raise BackupError('Escribe la contraseña del respaldo.')
    decoder = _cipher(password, salt, nonce).decryptor()
    decoder.authenticate_additional_data(header)
    result = TemporaryFile()
    try:
        remaining = size - HEADER.size - TAG_SIZE
        while remaining:
            chunk = source.read(min(CHUNK, remaining))
            if not chunk:
                raise BackupError(INVALID)
            result.write(decoder.update(chunk))
            remaining -= len(chunk)
        tag = source.read(TAG_SIZE)
        if len(tag) != TAG_SIZE or source.read(1):
            raise BackupError(INVALID)
        try:
            result.write(decoder.finalize_with_tag(tag))
        except InvalidTag as error:
            raise BackupError(INVALID) from error
        result.seek(0)
        return result
    except BaseException:
        result.close()
        raise
