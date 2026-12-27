"""Only automatic backups can opt into the native credential store."""
import sys
from uuid import uuid4

from .backup_crypto import BackupError, validate_password

SERVICE = 'Nimbo - respaldos automáticos'
REFERENCE = 'backup/credential_id'
UNAVAILABLE = ('No se pudo acceder al almacén de contraseñas del sistema. '
               'Desbloquéalo o escribe una contraseña para esta copia.')


def _native_store():
    # Do not use discovery, third-party plugins or plaintext fallback backends.
    if sys.platform == 'darwin':
        from keyring.backends.macOS import Keyring
    elif sys.platform == 'win32':
        from keyring.backends.Windows import WinVaultKeyring as Keyring
    else:
        from keyring.backends.SecretService import Keyring
    return Keyring()


def reference(preferences):
    return preferences.settings.value(REFERENCE, '', type=str)


def load(preferences):
    identifier = reference(preferences)
    if not identifier:
        return None
    try:
        password = _native_store().get_password(SERVICE, identifier)
        validate_password(password)
        return password
    except Exception:
        raise BackupError(UNAVAILABLE) from None


def save(preferences, password):
    validate_password(password)
    identifier = reference(preferences) or uuid4().hex
    try:
        store = _native_store()
        store.set_password(SERVICE, identifier, password)
        if store.get_password(SERVICE, identifier) != password:
            raise BackupError(UNAVAILABLE)
    except Exception:
        raise BackupError(UNAVAILABLE) from None
    preferences.settings.setValue(REFERENCE, identifier)
    preferences.sync()


def forget(preferences):
    identifier = reference(preferences)
    if identifier:
        try:
            store = _native_store()
            if store.get_password(SERVICE, identifier) is not None:
                store.delete_password(SERVICE, identifier)
        except Exception:
            raise BackupError('No se pudo quitar la contraseña. Desbloquea el almacén del sistema.') from None
        preferences.settings.remove(REFERENCE)
        preferences.sync()
