from PySide6.QtWidgets import QPushButton, QSizePolicy


class CardButton(QPushButton):
    """A keyboard-accessible button whose size follows its card contents."""
    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

    def sizeHint(self):
        return self.layout().sizeHint() if self.layout() else super().sizeHint()

    def minimumSizeHint(self):
        return self.layout().minimumSize() if self.layout() else super().minimumSizeHint()
