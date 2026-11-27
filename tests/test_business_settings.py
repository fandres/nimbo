from PySide6.QtCore import QSettings
from PySide6.QtGui import QImage, QColor
from mi_negocio.repository import CatalogRepository
from mi_negocio.ui.preferences import DisplayPreferences
from mi_negocio.ui.main_window import MainWindow
from mi_negocio.backup_preferences import BackupPreferences
from mi_negocio.backup_archive import portable_preferences, BackupError
import pytest


def test_identity_updates_and_persists_without_changing_original(qtbot,tmp_path):
    settings=QSettings(str(tmp_path/'prefs.ini'),QSettings.IniFormat)
    prefs=DisplayPreferences(settings)
    repo=CatalogRepository(tmp_path/'business'/'db')
    window=MainWindow(repo,preferences=prefs);qtbot.addWidget(window)
    editor=window.settings_page.business
    editor.name.setText('Papelería y servicios escolares del barrio')
    editor.save_name()
    assert window.business_name.text()==prefs.business_name()
    assert window.business_name.wordWrap()
    image=QImage(240,100,QImage.Format_ARGB32);image.fill(QColor('green'))
    source=tmp_path/'original.png';assert image.save(str(source))
    original=source.read_bytes()
    editor.load_logo(source)
    assert editor.logo_path.is_file()
    saved=editor.logo_path.read_bytes()
    assert window.business_logo.pixmap().width()==110
    editor.load_logo(tmp_path/'missing.png')
    assert editor.logo_path.read_bytes()==saved
    assert source.read_bytes()==original
    exported=BackupPreferences(settings).export()
    assert exported['business/name']==prefs.business_name()
    other=QSettings(str(tmp_path/'restored.ini'),QSettings.IniFormat)
    BackupPreferences(other).apply(exported)
    assert DisplayPreferences(other).business_name()==prefs.business_name()
    editor.remove_logo()
    assert not editor.logo_path.exists() and source.read_bytes()==original
    assert not window.business_logo.pixmap().isNull()
    repo.close()


def test_name_validation_and_old_backup_compatibility(tmp_path):
    prefs=DisplayPreferences(QSettings(str(tmp_path/'prefs.ini'),QSettings.IniFormat))
    for name in (' ', 'x'*121):
        with pytest.raises(ValueError):prefs.set_business_name(name)
    assert portable_preferences({'sales/vat_enabled_default':False})
    for value in (False, '', 'x'*121):
        with pytest.raises(BackupError):portable_preferences({'business/name':value})
