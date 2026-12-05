"""Shared Qt palette derived from the UI UX Pro Max design review."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPalette


LIGHT = {
    "Window": "#F6F6F9", "Base": "#FFFFFF", "AlternateBase": "#EEEEF4",
    "WindowText": "#232531", "Text": "#232531", "Button": "#F2F1F6",
    "ButtonText": "#232531", "Mid": "#9A9BAA", "Highlight": "#5146AE",
    "HighlightedText": "#FFFFFF", "PlaceholderText": "#626574",
}
DARK = {
    "Window": "#17181E", "Base": "#202127", "AlternateBase": "#25262D",
    "WindowText": "#F1F0F6", "Text": "#F1F0F6", "Button": "#2A2B34",
    "ButtonText": "#F1F0F6", "Mid": "#707281", "Highlight": "#C0B4FF",
    "HighlightedText": "#211743", "PlaceholderText": "#ADAFBE",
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
    colors = dict(DARK if dark else LIGHT)
    colors.update(
        Divider="#353640" if dark else "#DFE0E9",
        Selection="#332C4E" if dark else "#EAE7FA",
        AccentText="#D4CBFF" if dark else "#463A9E",
        CanvasTop="#35334A" if dark else "#FCFBFF",
        CanvasBottom="#1D1E29" if dark else "#E6E7F4",
        CardOverlay="rgba(30, 31, 43, 222)" if dark else "rgba(255, 255, 255, 216)",
        GlassTop="rgba(40, 42, 59, 211)" if dark else "rgba(255, 255, 255, 187)",
        GlassBottom="rgba(25, 29, 43, 194)" if dark else "rgba(245, 245, 255, 155)",
        GlassEdge="rgba(218, 213, 255, 68)" if dark else "rgba(255, 255, 255, 238)",
        GlassRim="rgba(130, 120, 182, 96)" if dark else "rgba(108, 100, 160, 69)",
        GlassInset="rgba(210, 203, 255, 29)" if dark else "rgba(102, 89, 168, 20)",
        GlassHover="rgba(207, 198, 255, 125)" if dark else "rgba(112, 97, 190, 129)",
        CommandFill="#252733" if dark else "#FCFBFE",
        PoseTrack="rgba(25, 31, 45, 224)" if dark else "rgba(255, 255, 255, 222)",
        PoseInk="#C4D3EC" if dark else "#334463",
        PoseRim="#4C5C77" if dark else "#CDD6E9",
        PoseHover="#303C53" if dark else "#E4EDF9",
        PoseAccent="#82D2F5" if dark else "#428AB9",
    )
    window.setPalette(theme_palette(dark))
    sheet = """
    QWidget { color: @WindowText; }
    QMainWindow, QDialog#equipmentIconPicker { background: @Window; }
    QFrame#sidebar { background: @AlternateBase; border-right: 1px solid @Divider; }
    QFrame#panel {
        background: @Base; border: 1px solid @Divider; border-radius: 9px;
    }
    QFrame#characterCanvas {
        background: qradialgradient(cx:0.37, cy:0.31, radius:0.85, fx:0.37, fy:0.31,
                                   stop:0 @CanvasTop, stop:1 @CanvasBottom);
        border: 1px solid @Divider; border-radius: 14px;
    }
    QFrame#collectibleBadge, QFrame#skillBadge {
        background: @CardOverlay; border: 1px solid @Divider; border-radius: 9px;
    }
    QFrame#gear {
        background: qlineargradient(x1:0, y1:0, x2:0.95, y2:1, stop:0 @GlassTop, stop:1 @GlassBottom);
        border: 1px solid @GlassEdge; border-bottom-color: @GlassRim; border-radius: 11px;
    }
    QFrame#gear:hover { border-color: @GlassHover; }
    QFrame#gear QLabel { font-size: 12px; }
    QLabel#skillIcon { background: #56516B; border-radius: 7px; }
    QScrollArea#resultScroll, QWidget#resultDetails { background: @Window; }
    QScrollBar:vertical { background: @Window; width: 10px; margin: 0; }
    QScrollBar::handle:vertical { background: @Mid; min-height: 28px; border-radius: 4px; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: @Window; }
    QLabel#avatar {
        background: transparent; color: @AccentText;
        font-size: 24px; font-weight: 700;
    }
    QLabel[role="title"] { font-size: 26px; font-weight: 700; }
    QLabel[role="heading"] { font-size: 17px; font-weight: 600; }
    QLabel[role="characterName"] { font-size: 22px; font-weight: 700; color: #F6FAFF; }
    QLabel[role="characterSummary"] { color: #CED9EA; }
    QLabel[role="portraitNotice"] { background: @PoseTrack; color: @PoseInk; border-radius: 8px; padding: 5px 8px; }
    QLabel[role="muted"] { color: @PlaceholderText; }
    QLabel[role="gearTitle"] { font-size: 14px; font-weight: 600; }
    QLabel[role="gearLevel"] { color: @AccentText; background: @GlassInset; border-radius: 4px; padding: 0 5px; }
    QLabel[role="gearEffect"] { color: @WindowText; }
    QLabel[role="cardCaption"] { color: @PlaceholderText; font-weight: 600; }
    QLabel[role="cardMetric"] { font-size: 13px; font-weight: 700; color: @AccentText; }
    QLabel[role="gearValue"] { font-weight: 600; color: @AccentText; }
    QPushButton, QLineEdit, QComboBox, QListWidget, QPlainTextEdit {
        border: 1px solid @Mid;
        border-radius: 6px;
        background: @Base;
        selection-background-color: @Highlight;
        selection-color: @HighlightedText;
    }
    QPushButton { padding: 6px 14px; min-height: 22px; background: @Button; }
    QPushButton:hover { background: @AlternateBase; border-color: @WindowText; }
    QPushButton#gearThumbnail {
        padding: 2px; min-height: 0; background: @GlassInset; border: 1px solid @GlassRim; border-radius: 8px;
    }
    QPushButton#gearThumbnail:hover, QPushButton#gearThumbnail:focus { border-color: @Highlight; }
    QPushButton#gearIconChoice { padding: 0; min-height: 17px; min-width: 22px; background: @GlassInset; border-color: transparent; }
    QPushButton#gearIconChoice:hover { border-color: @GlassHover; }
    QPushButton:pressed { background: @Highlight; color: @HighlightedText; }
    QPushButton:focus, QLineEdit:focus, QComboBox:focus, QListWidget:focus,
    QPlainTextEdit:focus { border-color: @WindowText; }
    QPushButton[primary="true"]:enabled {
        background: @Highlight; color: @HighlightedText; border-color: @Highlight;
    }
    QPushButton[primary="true"]:hover, QPushButton[primary="true"]:focus {
        border-color: @WindowText;
    }
    QPushButton[primary="true"]:pressed { background: @Base; color: @WindowText; }
    QPushButton:disabled, QLineEdit:disabled { background: @AlternateBase; color: @PlaceholderText; }
    QListWidget#navigation, QListWidget#roster { border-color: transparent; background: transparent; }
    QListWidget#navigation:focus, QListWidget#roster:focus { border-color: @Mid; }
    QListWidget::item { padding: 7px 9px; border-radius: 4px; }
    QListWidget::item:!selected:hover { background: @AlternateBase; }
    QListWidget::item:selected { background: @Selection; color: @AccentText; }
    QListWidget#navigation::item:selected, QListWidget#roster::item:selected { border-left: 3px solid @Highlight; }
    QListWidget#equipmentIconChoices::item { padding: 3px; }
    QLineEdit, QComboBox { min-height: 30px; padding: 0 8px; }
    QComboBox#batchPicker, QLineEdit#roleSearch, QPushButton#resultCommand {
        background: @CommandFill; border: 1px solid @Divider; border-radius: 7px;
    }
    QPushButton#resultCommand:hover, QComboBox#batchPicker:focus, QLineEdit#roleSearch:focus { border-color: @Highlight; }
    QFrame#portraitPoseSwitch, QPushButton#portraitMenu, QComboBox#portraitControl {
        background: @PoseTrack; color: @PoseInk; border: 1px solid @PoseRim; border-radius: 13px;
    }
    QPushButton#portraitPose {
        color: @PoseInk; background: transparent; min-height: 24px;
        border: 1px solid transparent; border-radius: 9px; padding: 0 6px; font-weight: 600;
    }
    QPushButton#portraitPose:hover, QPushButton#portraitMenu:hover { background: @PoseHover; }
    QPushButton#portraitPose:checked {
        color: #F6FAFF; border-color: @PoseAccent;
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #194869, stop:1 #233453);
    }
    QPushButton#portraitPose:focus, QPushButton#portraitMenu:focus, QComboBox#portraitControl:focus {
        border-color: @PoseAccent;
    }
    QPushButton#portraitMenu { min-width: 33px; max-width: 33px; min-height: 31px; padding: 0; }
    QPushButton#portraitMenu::menu-indicator { width: 0; }
    QComboBox#portraitControl { min-height: 25px; padding: 0 6px; }
    QComboBox#portraitControl::drop-down { width: 17px; border: none; }
    QComboBox#portraitControl::down-arrow { width: 0; height: 0; }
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
