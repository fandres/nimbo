"""Bloqueo de las ventanas de Nimbo sin descartar formularios en curso."""
from time import time as clock

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QTimer
from PySide6.QtGui import (QColor, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import (QApplication, QDialog, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QToolTip, QVBoxLayout, QWidget)
from shiboken6 import isValid

from ..branding import app_icon
from ..local_access import AccessError
from .icons import icon
from .security_settings import AccessDialog, secret_field


def portrait(access, logo_path):
    image = QPixmap()
    custom = access.picture.is_file() and image.load(str(access.picture))
    if not custom and logo_path and logo_path.is_file():
        image.load(str(logo_path))
    if image.isNull():
        image = app_icon().pixmap(144, 144)
    result = QPixmap(240, 240)
    result.fill(Qt.transparent)
    painter = QPainter(result)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    painter.setBrush(Qt.white)
    painter.setPen(QPen(QColor(255, 255, 255, 90), 10))
    painter.drawEllipse(7, 7, 226, 226)
    circle = QPainterPath()
    circle.addEllipse(QRectF(11, 11, 218, 218))
    painter.setClipPath(circle)
    side = 218 if custom else 158
    scaled = image.scaled(side, side, Qt.KeepAspectRatioByExpanding if custom else Qt.KeepAspectRatio,
                          Qt.SmoothTransformation)
    scaled.setDevicePixelRatio(1)
    painter.drawPixmap((240-scaled.width())//2, (240-scaled.height())//2, scaled)
    painter.end()
    result.setDevicePixelRatio(2)
    return result


class LockScreen(QDialog):
    def __init__(self, access, preferences, logo, window=None):
        super().__init__()
        self.access = access
        self.startup = window is None
        self.authenticated = False
        self.setWindowTitle('Nimbo · Acceso')
        self.setWindowModality(Qt.ApplicationModal)
        self.background = QPixmap()
        if window:
            self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
            self.setGeometry(window.geometry())
            # Solo se conserva una miniatura en memoria, nunca la captura original.
            self.background = window.grab().scaled(36, 24, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        else:
            area = self.screen().availableGeometry()
            self.resize(min(900, area.width()-20), min(620, area.height()-40))
        self.setMinimumSize(410, 436)
        self.setStyleSheet("""
            QLabel { color: white; background: transparent; font-size: 14px; }
            QLabel#state { color: #c5d7ff; font-size: 13px; }
            QLineEdit { background: #f7faff; border: 2px solid #b6caf3; border-radius: 12px;
                padding: 10px 14px; color: #132b50; font-size: 16px; selection-background-color: #4065de; }
            QLineEdit:focus { border-color: #83baff; }
            QPushButton { color: #e1ebff; background: transparent; font-size: 14px;
                border: 1px solid transparent; border-radius: 10px; padding: 7px; }
            QPushButton:hover, QPushButton:focus { background: rgba(255,255,255,30); border-color: #a6bfff; }
            QPushButton#enter { background: #335fee; font-weight: bold; padding: 12px; color: white; }
            QPushButton#enter:hover, QPushButton#enter:focus { background: #4776ff; }
            QLabel#feedback { color: #ffdbb6; font-weight: 600; font-size: 13px; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.addStretch()
        center = QFrame()
        center.setFixedWidth(378)
        box = QVBoxLayout(center)
        box.setSpacing(9)
        avatar = QLabel()
        avatar.setPixmap(portrait(access, logo))
        avatar.setFixedSize(120, 120)
        box.addWidget(avatar, 0, Qt.AlignCenter)
        self.name = QLabel()
        self.name.setTextFormat(Qt.PlainText)
        self.name.setAlignment(Qt.AlignCenter)
        self.name.setFixedWidth(346)
        self.name.setWordWrap(True)
        business = preferences.business_name()
        self.name.setText(business)
        self.name.setToolTip(business)
        box.addWidget(self.name, 0, Qt.AlignCenter)
        self.name.ensurePolished()
        for size in (25, 21, 18, 15):
            self.name.setStyleSheet(f'font-size: {size}px; font-weight: bold;')
            metrics = self.name.fontMetrics()
            if (self.name.heightForWidth(346) <= 85 and
                    all(metrics.horizontalAdvance(word) <= 346 for word in business.split())):
                break
        else:
            self.name.setText(metrics.elidedText(business, Qt.ElideRight, 346))
        self.name.setFixedHeight(self.name.heightForWidth(346))
        state = QLabel('Nimbo  ·  Ingresa para continuar' if self.startup else 'Nimbo  ·  Sesión bloqueada')
        state.setObjectName('state')
        box.addWidget(state, 0, Qt.AlignCenter)
        box.addSpacing(9)
        self.password = secret_field('Contraseña de inicio')
        self.password.addAction(icon('lock', '#476293', 18), self.password.ActionPosition.LeadingPosition)
        box.addWidget(self.password)
        self.unlock = QPushButton('Ingresar' if self.startup else 'Desbloquear')
        self.unlock.setObjectName('enter')
        self.unlock.setDefault(True)
        self.unlock.clicked.connect(self.verify)
        box.addWidget(self.unlock)
        self.error = QLabel()
        self.error.setObjectName('feedback')
        self.error.setWordWrap(True)
        self.error.setAlignment(Qt.AlignCenter)
        self.error.hide()
        box.addWidget(self.error)
        actions = QHBoxLayout()
        self.forgot = QPushButton('Olvidé mi contraseña')
        self.forgot.setAutoDefault(False)
        self.forgot.clicked.connect(self.recover)
        actions.addWidget(self.forgot)
        if self.startup:
            leave = QPushButton('Salir')
            leave.setAutoDefault(False)
            leave.clicked.connect(self.reject)
            actions.addWidget(leave)
        box.addLayout(actions)
        layout.addWidget(center, 0, Qt.AlignCenter)
        layout.addStretch()
        self.password.setFocus()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#142a50'))
        if not self.background.isNull():
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawPixmap(self.rect(), self.background)
        shade = QLinearGradient(0, 0, self.width(), self.height())
        shade.setColorAt(0, QColor(18, 55, 101, 192))
        shade.setColorAt(.55, QColor(14, 31, 66, 230))
        shade.setColorAt(1, QColor(32, 37, 86, 198))
        painter.fillRect(self.rect(), shade)
        glow = QRadialGradient(self.width() * .5, self.height() * .24, self.height() * .63)
        glow.setColorAt(0, QColor(68, 140, 250, 74))
        glow.setColorAt(1, QColor(38, 88, 180, 0))
        painter.fillRect(self.rect(), glow)
        painter.end()

    def verify(self):
        try:
            self.access.authenticate(self.password.text())
        except AccessError as exc:
            self.error.setText(str(exc))
            self.error.show()
            self.password.clear()
            self.password.setFocus()
            return
        self.finish_login()

    def recover(self):
        self.reset_dialog = AccessDialog(self, self.access, 'recover')
        self.reset_dialog.accepted.connect(self.finish_login)
        self.reset_dialog.open()

    def finish_login(self):
        self.password.clear()
        self.authenticated = True
        self.accept()

    def reject(self):
        if self.startup:
            super().reject()

    def closeEvent(self, event):
        if self.startup or self.authenticated:
            super().closeEvent(event)
        else:
            event.ignore()


class SessionLock(QObject):
    activity = {QEvent.KeyPress, QEvent.MouseButtonPress, QEvent.MouseButtonDblClick,
                QEvent.MouseMove, QEvent.Wheel, QEvent.TouchBegin, QEvent.TouchUpdate,
                QEvent.TabletPress, QEvent.InputMethod}
    blocked = activity | {QEvent.KeyRelease, QEvent.ShortcutOverride, QEvent.Shortcut,
                          QEvent.MouseButtonRelease, QEvent.ContextMenu, QEvent.Drop, QEvent.Close}

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.page = window.settings_page.security
        self.access = self.page.access
        self.screen = None
        self.covers = {}
        self.windows = set()
        self.forced_qt_dialogs = False
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.check_idle)
        self.page.changed.connect(self.configure)
        self.page.lock_requested.connect(self.lock)
        self.configure()

    def stop(self):
        app = QApplication.instance()
        app.removeEventFilter(self)
        self.timer.stop()
        if self.forced_qt_dialogs:
            app.setAttribute(Qt.AA_DontUseNativeDialogs, False)
            self.forced_qt_dialogs = False

    def configure(self):
        self.stop()
        self.last_input = clock()
        if self.access.enabled:
            app = QApplication.instance()
            # Un selector nativo puede detener los temporizadores de Qt en Windows.
            if not app.testAttribute(Qt.AA_DontUseNativeDialogs):
                app.setAttribute(Qt.AA_DontUseNativeDialogs, True)
                self.forced_qt_dialogs = True
            app.installEventFilter(self)
            if self.access.minutes:
                self.timer.start()

    def check_idle(self):
        elapsed = clock() - self.last_input
        if self.screen is None and self.access.minutes and (elapsed < 0 or elapsed >= self.access.minutes * 60):
            self.lock()

    def cover(self, widget):
        if widget not in self.covers:
            cover = QWidget(widget)
            cover.setStyleSheet('background: #172f55;')
            cover.setAttribute(Qt.WA_StyledBackground)
            cover.setGeometry(widget.rect())
            self.covers[widget] = cover
            cover.show()
            cover.raise_()

    def lock(self):
        if not self.access.enabled or self.screen or not self.window.isVisible():
            return
        QToolTip.hideText()
        popup = QApplication.activePopupWidget()
        if popup:
            popup.close()
        self.previous = QApplication.focusWidget()
        self.screen = LockScreen(self.access, self.window.sales_page.preferences,
                                 self.window.settings_page.business.logo_path, self.window)
        self.timer.stop()
        # Evita enumerar ventanas globales que Qt puede estar destruyendo.
        for widget in self.windows | {self.window, QApplication.activeModalWidget()}:
            if widget is not None and isValid(widget) and widget.isVisible():
                self.cover(widget)
        self.screen.accepted.connect(self.resume)
        self.screen.show()
        self.screen.raise_()
        self.screen.activateWindow()

    def resume(self):
        if not self.screen.authenticated:
            return
        self.screen.deleteLater()
        self.screen = None
        for widget, cover in self.covers.items():
            if isValid(cover):
                cover.hide()
                cover.deleteLater()
        self.covers.clear()
        self.configure()
        if self.previous is not None and isValid(self.previous) and self.previous.isVisible():
            self.previous.window().activateWindow()
            self.previous.setFocus()

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind in (QEvent.Show, QEvent.Hide) and isinstance(obj, QWidget) and obj.isWindow():
            if kind == QEvent.Hide:
                self.windows.discard(obj)
            elif obj.windowType() not in (Qt.Popup, Qt.ToolTip):
                self.windows.add(obj)
        if self.screen is not None:
            # isAncestorOf no atraviesa los límites de un diálogo modal.
            widget = obj
            while isinstance(widget, QWidget):
                if widget is self.screen:
                    return False
                widget = widget.parentWidget()
            if kind == QEvent.Resize and obj in self.covers:
                self.covers[obj].setGeometry(obj.rect())
            if kind == QEvent.Show and isinstance(obj, QWidget) and obj.isWindow():
                self.cover(obj)
            if kind in self.blocked and isinstance(obj, QWidget):
                event.ignore()
                return True
            return False
        if kind in self.activity or kind == QEvent.ApplicationActivate:
            self.check_idle()
            if self.screen:
                return True
            if kind in self.activity:
                self.last_input = clock()
            if kind == QEvent.KeyPress and event.key() == Qt.Key_L and event.modifiers() == Qt.ControlModifier:
                self.lock()
                return True
        return False
