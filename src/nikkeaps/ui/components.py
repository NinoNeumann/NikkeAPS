"""Shared Fluent controls for the three desktop pages."""
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QVBoxLayout
from qfluentwidgets import BodyLabel, CardWidget, PrimaryPushButton, PushButton, SubtitleLabel, TitleLabel


def label(text="", *, cls=BodyLabel):
    item = cls(text)
    item.setWordWrap(True)
    item.setTextFormat(Qt.TextFormat.PlainText)
    return item


def button(text, action, *, primary=False, icon=None):
    cls = PrimaryPushButton if primary else PushButton
    item = cls(icon, text) if icon else cls(text)
    item.setCursor(Qt.CursorShape.PointingHandCursor)
    item.clicked.connect(action)
    return item


def page_layout(widget, title):
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(28, 13, 27, 22)
    layout.setSpacing(16)
    layout.addWidget(label(title, cls=TitleLabel))
    return layout


def panel(parent, title, *, stretch=0):
    card = CardWidget()
    layout = QVBoxLayout(card)
    layout.setContentsMargins(18, 14, 18, 16)
    layout.setSpacing(11)
    layout.addWidget(label(title, cls=SubtitleLabel))
    parent.addWidget(card, stretch)
    return layout


def open_path(path):
    if path is not None and path.exists():
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
