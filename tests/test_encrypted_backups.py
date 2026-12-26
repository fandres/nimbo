"""Security boundaries exercised against temporary businesses and a fake keychain."""
import os
from pathlib import Path
import shutil
import zipfile

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QFileDialog, QMessageBox, QLineEdit

from mi_negocio import backup_archive, backup_keys
from mi_negocio.backup_archive import BackupError, create_backup, unpack_backup
from mi_negocio.backup_crypto import authenticated_archive, HEADER, CHUNK
from mi_negocio.backup_preferences import BackupPreferences
from mi_negocio.backup_restore import STAGE, apply_restore, prepare_restore
from mi_negocio.repository import CatalogRepository
from mi_negocio.ui import backup_page
from mi_negocio.ui.backup_password import BackupPasswordDialog

PASSWORD = 'Contraseña portátil de prueba 🔒'
SAFETY = 'Clave para copia previa'


@pytest.fixture
def business(tmp_path):
    root = tmp_path / 'local'
    repo = CatalogRepository(root / 'catalog.sqlite3')
    (root / 'Documentos').mkdir()
    (root / 'Documentos' / 'privado.pdf').write_bytes(b'original')
    try:
        yield repo.connection, root
    finally:
        repo.close()


@pytest.fixture
def copy(business, tmp_path):
    db, root = business
    archive = tmp_path / 'drive' / 'copy.nimbo'
    create_backup(db, archive, {'business/name': 'Empresa privada'}, password=PASSWORD)
    (root / 'Documentos' / 'privado.pdf').write_bytes(b'current')
    return archive


@pytest.fixture
def legacy(copy, tmp_path):
    legacy = tmp_path / 'old.zip'
    with copy.open('rb') as stream, authenticated_archive(stream, PASSWORD, copy.stat().st_size) as plain:
        with legacy.open('xb') as output:
            shutil.copyfileobj(plain, output)
    return legacy


def test_large_archive_is_randomized_and_portable(business, tmp_path):
    db, root = business
    data = os.urandom(CHUNK * 2 + 50)
    (root / 'Documentos' / 'privado.pdf').write_bytes(data)
    one, two = (tmp_path / 'drive' / name for name in ('one.nimbo', 'two.nimbo'))
    for file in (one, two):
        create_backup(db, file, {'business/name': 'Empresa privada'}, password=PASSWORD)
        assert not zipfile.is_zipfile(file)
        assert b'privado.pdf' not in file.read_bytes()
        assert b'manifest.json' not in file.read_bytes()
    assert one.read_bytes()[:HEADER.size] != two.read_bytes()[:HEADER.size]
    assert set(one.parent.iterdir()) == {one, two}
    assert not list(root.glob('.nimbo-backup-*'))
    restored = tmp_path / 'other'
    result = unpack_backup(one, restored, password=PASSWORD)
    assert result['preferences'] == {'business/name': 'Empresa privada'}
    assert (restored / 'Documentos' / 'privado.pdf').read_bytes() == data


@pytest.mark.parametrize('attack', ['wrong', 'empty', 'version', 'salt', 'nonce', 'data', 'tag',
                                    'truncated', 'append', 'short'])
def test_authentication_precedes_zip_processing(copy, business, attack, monkeypatch):
    db, root = business
    contents = bytearray(copy.read_bytes())
    offsets = {'version': 6, 'salt': 9, 'nonce': HEADER.size - 1, 'data': HEADER.size + 1, 'tag': -1}
    if attack in offsets:
        contents[offsets[attack]] ^= 1
    elif attack == 'truncated':
        del contents[-100:]
    elif attack == 'short':
        contents = contents[:20]
    elif attack == 'append':
        contents.extend(b'x')
    copy.write_bytes(contents)
    password = {'wrong': 'una clave diferente', 'empty': None}.get(attack, PASSWORD)
    monkeypatch.setattr(backup_archive, '_unpack_zip', lambda *a: pytest.fail('ZIP opened before authentication'))
    with pytest.raises(BackupError):
        prepare_restore(db, copy, {}, password=password, safety_password=SAFETY)
    assert (root / 'Documentos' / 'privado.pdf').read_bytes() == b'current'
    assert not (root / STAGE).exists() and not (root / 'Respaldos').exists()
    assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def test_legacy_restore_requires_new_encrypted_safety_copy(legacy, business, tmp_path):
    db, root = business
    with pytest.raises(BackupError):
        prepare_restore(db, legacy, {}, safety_password='')
    assert not (root / STAGE).exists()
    with pytest.raises(BackupError):
        unpack_backup(legacy, tmp_path / 'wrong', password=PASSWORD)
    renamed = tmp_path / 'disguised.nimbo'
    shutil.copyfile(legacy, renamed)
    with pytest.raises(BackupError):
        unpack_backup(renamed, tmp_path / 'disguised')
    safety = prepare_restore(db, legacy, {}, safety_password=SAFETY)
    assert safety.suffix == '.nimbo' and not zipfile.is_zipfile(safety)
    unpack_backup(safety, tmp_path / 'prior', password=SAFETY)
    assert (tmp_path / 'prior' / 'Documentos' / 'privado.pdf').read_bytes() == b'current'
    assert SAFETY not in (root / STAGE / 'journal.json').read_text()
    db.close()
    apply_restore(root / 'catalog.sqlite3', lambda _: None)
    assert (root / 'Documentos' / 'privado.pdf').read_bytes() == b'original'


def test_different_verified_copy_and_changed_staging_are_rejected(copy, business):
    db, root = business
    expected = backup_page.inspect_backup(copy, PASSWORD)
    copy.unlink()
    create_backup(db, copy, {}, password=PASSWORD)
    with pytest.raises(BackupError, match='cambió'):
        prepare_restore(db, copy, {}, password=PASSWORD, safety_password=SAFETY, expected=expected)
    assert not (root / STAGE).exists()
    prepare_restore(db, copy, {}, password=PASSWORD, safety_password=SAFETY)
    db.close()
    (root / STAGE / 'incoming' / 'Documentos' / 'privado.pdf').write_bytes(b'changed')
    with pytest.raises(BackupError, match='cambió'):
        apply_restore(root / 'catalog.sqlite3', lambda _: pytest.fail('preferences changed'))
    assert (root / 'Documentos' / 'privado.pdf').read_bytes() == b'current'
    assert not (root / STAGE).exists()


def test_failed_verification_never_publishes(business, tmp_path, monkeypatch):
    db, root = business
    target = tmp_path / 'external' / 'new.nimbo'
    original = backup_archive.encrypt

    def damaged(source, output, password):
        assert Path(source.name).is_relative_to(root)
        original(source, output, password)
        output.write(b'x')

    monkeypatch.setattr(backup_archive, 'encrypt', damaged)
    with pytest.raises(BackupError):
        create_backup(db, target, {}, password=PASSWORD)
    assert not list(target.parent.iterdir())
    assert not list(root.glob('.nimbo-backup-*'))


@pytest.fixture
def page(business, tmp_path, qtbot):
    prefs = BackupPreferences(QSettings(str(tmp_path / 'prefs.ini'), QSettings.IniFormat))
    widget = backup_page.BackupPage(business[0], preferences=prefs)
    qtbot.addWidget(widget)
    widget.show()
    return widget


def test_daily_keychain_and_locked_store_never_fall_back_to_zip(page, monkeypatch, tmp_path):
    from keyring.errors import KeyringLocked

    credentials = {}

    class Store:
        def get_password(self, service, identifier):
            return credentials.get((service, identifier))

        def set_password(self, service, identifier, value):
            credentials[service, identifier] = value

        def delete_password(self, service, identifier):
            del credentials[service, identifier]

    monkeypatch.setattr(backup_keys, '_native_store', Store)
    prefs = page.preferences
    folder = tmp_path / 'daily'
    prefs.configure(True, folder)
    backup_keys.save(prefs, PASSWORD)
    assert PASSWORD not in (tmp_path / 'prefs.ini').read_text()
    assert backup_keys.REFERENCE not in prefs.export()
    with monkeypatch.context() as locked:
        def fail(*args):
            raise KeyringLocked('locked')
        locked.setattr(Store, 'get_password', fail)
        locked.setattr(backup_page, 'ask_password', lambda *a: None)
        locked.setattr(QMessageBox, 'warning', lambda *a: None)
        page.automatic_backup()
        assert prefs.due() and not folder.exists()
    page.automatic_backup()
    assert not prefs.due()
    archive, = folder.iterdir()
    assert archive.suffix == '.nimbo'
    assert backup_page.inspect_backup(archive, PASSWORD)['preferences'] == prefs.export()
    backup_keys.forget(prefs)
    assert not credentials and backup_keys.load(prefs) is None


def test_unavailable_store_accepts_password_for_one_day_only(page, tmp_path, monkeypatch):
    prefs = page.preferences
    folder = tmp_path / 'daily'
    prefs.configure(True, folder)
    prefs.settings.setValue(backup_keys.REFERENCE, 'test-reference')

    def unavailable():
        raise RuntimeError('backend unavailable')

    monkeypatch.setattr(backup_keys, '_native_store', unavailable)
    monkeypatch.setattr(backup_page, 'ask_password', lambda *a: PASSWORD)
    page.automatic_backup()
    archive, = folder.iterdir()
    assert not prefs.due() and archive.suffix == '.nimbo'
    assert backup_page.inspect_backup(archive, PASSWORD)['preferences'] == prefs.export()
    assert backup_keys.reference(prefs) == 'test-reference'
    assert PASSWORD not in (tmp_path / 'prefs.ini').read_text()


def test_manual_verify_and_cancel_safety(page, tmp_path, monkeypatch):
    target = tmp_path / 'manual.nimbo'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *a: (str(target.with_suffix('')), ''))
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *a: (str(target), ''))
    passwords = iter([PASSWORD, PASSWORD, 'wrong', PASSWORD, None])
    monkeypatch.setattr(backup_page, 'ask_password', lambda *a, **kw: next(passwords))
    confirmations = []
    monkeypatch.setattr(QMessageBox, 'information', lambda *a: confirmations.append(a[2]))
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.Yes)
    page.create.click()
    assert target.is_file()
    page.verify.click()
    assert len(confirmations) == 1 and 'verificaron' in confirmations[0]
    page.restore.click()
    assert 'incorrecta' in page.message.text() and page.isEnabled()
    page.restore.click()
    assert not (tmp_path / 'local' / STAGE).exists()


def test_dialog_hides_and_confirms_password(qtbot):
    dialog = BackupPasswordDialog(None, 'Crear', 'Prueba')
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.password.echoMode() == dialog.confirm.echoMode() == QLineEdit.Password
    dialog.password.setText('short')
    dialog.accept()
    assert dialog.error.isVisible() and dialog.isVisible()
    assert dialog.password.property('invalid')
    dialog.password.setText(PASSWORD)
    assert not dialog.password.property('invalid')
    dialog.confirm.setText('other')
    dialog.accept()
    assert dialog.isVisible() and 'coinciden' in dialog.error.text()
    assert dialog.confirm.property('invalid')
    dialog.confirm.setText(PASSWORD)
    dialog.accept()
    assert dialog.result() == dialog.DialogCode.Accepted
