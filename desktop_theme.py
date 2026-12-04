"""Shared Qt palette derived from the UI UX Pro Max design review."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPalette


LIGHT = {
    "Window": "#F0FDFA", "Base": "#FFFFFF", "AlternateBase": "#E8F1F4",
    "WindowText": "#134E4A", "Text": "#134E4A", "Button": "#E8F1F4",
    "ButtonText": "#134E4A", "Mid": "#69938E", "Highlight": "#0D9488",
    "HighlightedText": "#000000", "PlaceholderText": "#475569",
}
DARK = {
    "Window": "#0F172A", "Base": "#1B2336", "AlternateBase": "#212C41",
    "WindowText": "#F8FAFC", "Text": "#F8FAFC", "Button": "#334155",
    "ButtonText": "#F8FAFC", "Mid": "#64748B", "Highlight": "#5EEAD4",
    "HighlightedText": "#0F172A", "PlaceholderText": "#B2BDD0",
}


def theme_palette(dark):
    palette = QPalette()
    for role, color in (DARK if dark else LIGHT).items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    disabled = QColor("#8290A6" if dark else "#64748B")
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, disabled)
    return palette


def apply_theme(window, dark):
    colors = DARK if dark else LIGHT
    window.setPalette(theme_palette(dark))
    sheet = """
    QWidget { color: @WindowText; }
    QMainWindow { background: @Window; }
    QFrame#sidebar { background: @Base; border-right: 1px solid @Mid; }
    QFrame#panel { background: @Base; border: 1px solid @Mid; border-radius: 10px; }
    QLabel[role="title"] { font-size: 26px; font-weight: 700; }
    QLabel[role="heading"] { font-size: 17px; font-weight: 600; }
    QPushButton, QLineEdit, QComboBox, QListWidget, QTableWidget, QPlainTextEdit {
        border: 1px solid @Mid;
        border-radius: 6px;
        background: @Base;
        selection-background-color: @Highlight;
        selection-color: @HighlightedText;
    }
    QPushButton { padding: 6px 14px; min-height: 22px; background: @Button; }
    QPushButton:hover { background: @AlternateBase; border-color: @WindowText; }
    QPushButton:pressed { background: @Highlight; color: @HighlightedText; }
    QPushButton:focus, QLineEdit:focus, QComboBox:focus, QListWidget:focus,
    QTableWidget:focus, QPlainTextEdit:focus { border-color: @WindowText; }
    QPushButton[primary="true"]:enabled {
        background: @Highlight; color: @HighlightedText; border-color: @Highlight;
    }
    QPushButton[primary="true"]:hover, QPushButton[primary="true"]:focus {
        border-color: @WindowText;
    }
    QPushButton[primary="true"]:pressed { background: @Base; color: @WindowText; }
    QPushButton:disabled, QLineEdit:disabled { background: @AlternateBase; color: @PlaceholderText; }
    QListWidget#navigation { min-height: 130px; border-color: @Base; }
    QListWidget#navigation:focus { border-color: @WindowText; }
    QListWidget::item { padding: 7px 9px; border-radius: 4px; }
    QListWidget::item:!selected:hover { background: @AlternateBase; }
    QListWidget::item:selected { background: @Highlight; color: @HighlightedText; }
    QLineEdit, QComboBox { min-height: 30px; padding: 0 8px; }
    QTableWidget { alternate-background-color: @AlternateBase; gridline-color: @Mid; }
    QHeaderView::section { background: @Button; color: @ButtonText; padding: 5px 8px; }
    """
    for token in sorted(colors, key=len, reverse=True):
        sheet = sheet.replace(f"@{token}", colors[token])
    window.setStyleSheet(sheet)


def follow_system(app, window):
    hints = app.styleHints()

    def apply():
        dark = hints.colorScheme() == Qt.ColorScheme.Dark
        app.setPalette(theme_palette(dark))
        apply_theme(window, dark)

    hints.colorSchemeChanged.connect(lambda _: QTimer.singleShot(0, apply))
    apply()
