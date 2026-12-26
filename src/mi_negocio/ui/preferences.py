"""Preferencias visuales locales, independientes de los datos contables."""
from PySide6.QtCore import QSettings
from ..monthly_goals import GOAL_KEYS, valid_goal


class DisplayPreferences:
    def monthly_goals(self):
        goals = {}
        for name, key in GOAL_KEYS.items():
            value = self.settings.value(key, '0', type=str)
            if valid_goal(value) and int(value):
                goals[name] = int(value)
        return goals

    def set_monthly_goals(self, goals):
        if any(name not in GOAL_KEYS or type(value) is not int or not valid_goal(str(value)) or not value
               for name, value in goals.items()):
            raise ValueError('Cada importe activo debe ser mayor que cero.')
        for name, key in GOAL_KEYS.items():
            self.settings.setValue(key, str(goals.get(name, 0)))
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            raise OSError('No se pudieron guardar las metas mensuales.')

    def show_receipt_logo(self):
        return self.settings.value('business/receipt_logo', True, type=bool)

    def receipt_text(self):
        return (self.settings.value('business/receipt_contact', '', type=str),
                self.settings.value('business/receipt_message', 'Gracias por tu compra.', type=str))

    def statement_message(self):
        return self.settings.value('business/statement_message', '', type=str)

    def set_receipt_text(self, contact, message, *, show_logo=None, statement_message=None):
        self.settings.setValue('business/receipt_contact', contact.strip())
        self.settings.setValue('business/receipt_message', message.strip())
        if show_logo is not None:
            self.settings.setValue('business/receipt_logo', show_logo)
        if statement_message is not None:
            self.settings.setValue('business/statement_message', statement_message.strip())
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            raise OSError('No se pudieron guardar los datos del comprobante.')

    def business_name(self):
        return self.settings.value('business/name','Mi negocio',type=str)

    def set_business_name(self, name):
        name=' '.join(name.split())
        if not name or len(name)>120:raise ValueError('Escribe un nombre de hasta 120 caracteres.')
        self.settings.setValue('business/name',name);self.settings.sync()
        if self.settings.status()!=QSettings.NoError:raise OSError('No se pudo guardar el nombre.')

    def __init__(self, settings=None):
        self.settings=settings if settings is not None else QSettings('Nimbo','Nimbo')
        self.business_logo_path = None

    def show_monthly_purchases(self):
        return self.settings.value('purchases/show_current_month_total',False,type=bool)

    def set_show_monthly_purchases(self, enabled):
        self.settings.setValue('purchases/show_current_month_total',bool(enabled))
        self.settings.sync()
        if self.settings.status()!=QSettings.NoError:
            raise OSError('No se pudo guardar la preferencia de visualización.')

    def require_sale_identification(self):
        return self.settings.value('sales/require_customer_identification',False,type=bool)

    def sale_mode_enabled(self, mode):
        return self.settings.value('sales/entry/' + mode, True, type=bool)

    def set_sale_mode(self, mode, enabled):
        previous = self.sale_mode_enabled(mode)
        key = 'sales/entry/' + mode
        self.settings.setValue(key, bool(enabled))
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            self.settings.setValue(key, previous)
            raise OSError('No se pudo guardar la forma de registrar ventas.')

    def preferred_sale_mode(self):
        return next((mode for mode in ('form', 'sheet', 'templates') if self.sale_mode_enabled(mode)), None)

    def set_require_sale_identification(self, enabled):
        self.settings.setValue('sales/require_customer_identification',bool(enabled))
        self.settings.sync()
        if self.settings.status()!=QSettings.NoError:
            raise OSError('No se pudo guardar la preferencia de ventas.')

    def vat_default(self,area):
        if area not in ('sales','purchases'):raise ValueError('Área de IVA no válida')
        return self.settings.value(area+'/vat_enabled_default',False,type=bool)

    def set_vat_default(self,area,enabled):
        if area not in ('sales','purchases'):raise ValueError('Área de IVA no válida')
        self.settings.setValue(area+'/vat_enabled_default',bool(enabled));self.settings.sync()
        if self.settings.status()!=QSettings.NoError:raise OSError('No se pudo guardar la preferencia de IVA.')

    def require_retention_documents(self):
        return self.settings.value('sales/require_retention_documents',True,type=bool)

    def set_require_retention_documents(self,enabled):
        self.settings.setValue('sales/require_retention_documents',bool(enabled));self.settings.sync()
        if self.settings.status()!=QSettings.NoError:raise OSError('No se pudo guardar la preferencia de retenciones.')

    def purchase_vat_rate(self):
        from decimal import Decimal, InvalidOperation
        from ..vat import split_vat
        from ..catalog import ValidationError
        try:
            rate=Decimal(str(self.settings.value('purchases/vat_rate','19')))
            split_vat(0,True,rate,True)
            return rate
        except (InvalidOperation,ValidationError):return Decimal('19')

    def set_purchase_vat_rate(self,rate):
        from ..vat import split_vat
        split_vat(0,True,rate,True)
        self.settings.setValue('purchases/vat_rate',str(rate));self.settings.sync()
        if self.settings.status()!=QSettings.NoError:raise OSError('No se pudo guardar la tarifa de IVA.')
