"""Identidad y datos de empresa de las cotizaciones."""
from PySide6.QtWidgets import QCheckBox, QFormLayout, QLineEdit, QMessageBox

from ..backup_archive import BackupError
from ..quotes import QuoteDesign
from ..storage import StorageError
from .document_design import DocumentDesignDialog, ImageField, business_logo
from .sales_widgets import note


def current_design(repo, preferences):
    return repo.design() or QuoteDesign(contact=preferences.receipt_text()[0],
                                        show_logo=preferences.show_receipt_logo())


class QuoteDesignDialog(DocumentDesignDialog):
    def __init__(self, repo, preferences, parent=None):
        design = current_design(repo, preferences)
        super().__init__(design, preferences.business_name(),
                         'El PDF usa el nombre de Mi negocio. Deja en blanco los datos que prefieras omitir.',
                         'Empresa', parent)
        self.repo = repo
        self.setWindowTitle('Personalizar cotizaciones')
        form = QFormLayout(self.details)
        self.fields = {}
        for key, label in [('tax_id', 'Cédula / NIT'), ('ciiu', 'CIIU'), ('representative', 'Persona de contacto'),
                           ('location', 'Ubicación'), ('phone', 'Teléfono'), ('email', 'Correo electrónico'),
                           ('website', 'Página web'), ('contact', 'Otro contacto o red social')]:
            field = QLineEdit(getattr(design, key))
            field.setMaxLength(180)
            self.fields[key] = field
            form.addRow(label, field)
        box = self.logo_box
        self.show_logo = QCheckBox('Mostrar logo en las cotizaciones')
        self.show_logo.setChecked(bool(design.show_logo))
        box.addWidget(self.show_logo)
        self.logo = ImageField('logo', design.logo, 700, business_logo(repo.connection, preferences))
        box.addWidget(self.logo)
        self.logo.changed.connect(lambda: self.show_logo.setChecked(True))
        box.addWidget(note('Usa el logo de Mi negocio o carga uno exclusivo para cotizaciones.'))
        self.logo.choose.setAutoDefault(False)
        self.logo.remove.setAutoDefault(False)

    def save_design(self):
        self.repo.save_design(QuoteDesign(
            **{key: field.text().strip() for key, field in self.fields.items()},
            show_logo=self.show_logo.isChecked(), logo=self.logo.data, **self.page_values()))


def edit_design(parent, repo, preferences):
    try:
        dialog = QuoteDesignDialog(repo, preferences, parent)
    except (StorageError, BackupError) as exc:
        QMessageBox.warning(parent, 'Personalizar cotizaciones', str(exc))
        return
    dialog.exec()
    dialog.deleteLater()
