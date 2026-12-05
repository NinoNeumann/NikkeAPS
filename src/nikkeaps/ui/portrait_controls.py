"""Game-inspired nameplate and controls for the character preview."""

from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QButtonGroup, QComboBox, QFrame, QHBoxLayout, QPushButton

from ..media.spine_assets import BATTLE, POSE_NAMES, STANDING
from ..paths import preview_directories


def portrait_control_icon(root, filename, size):
    for base in preview_directories(root, "game_assets"):
        for path in sorted(base.glob(f"*/05_通用图标/atlas_character_detail_res/{filename}"), reverse=True):
            source = QPixmap(str(path))
            if source.isNull():
                continue
            mask = source.scaled(size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            icon = QIcon()
            for state, color in ((QIcon.State.Off, "#7187A8"), (QIcon.State.On, "#FFFFFF")):
                tinted = mask.copy()
                with QPainter(tinted) as painter:
                    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                    painter.fillRect(tinted.rect(), QColor(color))
                icon.addPixmap(tinted, QIcon.Mode.Normal, state)
            return icon
    return QIcon()


class PortraitNameplate(QFrame):
    def paintEvent(self, event):
        if self.width() < 22:
            return
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        left, top, right, bottom = rect.left(), rect.top(), rect.right(), rect.bottom()
        outline = QPainterPath()
        outline.moveTo(left + 17, top)
        outline.lineTo(right - 10, top)
        outline.quadTo(right, top, right, top + 10)
        outline.lineTo(right, bottom - 9)
        outline.quadTo(right, bottom, right - 9, bottom)
        outline.lineTo(left + 7, bottom)
        outline.quadTo(left, bottom, left, bottom - 7)
        outline.lineTo(left, top + 17)
        outline.closeSubpath()
        fill = QLinearGradient(left, top, right, bottom)
        fill.setColorAt(0, QColor("#233149"))
        fill.setColorAt(1, QColor("#101B2D"))
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setBrush(fill)
            painter.setPen(QPen(QColor("#576984"), 1))
            painter.drawPath(outline)
            accent = QPen(QColor("#7DD6F5"), 2)
            accent.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(accent)
            painter.drawLine(QPointF(left + 4, top + 19), QPointF(left + 15, top + 8))


class PortraitPoseSwitch(QFrame):
    poseChanged = Signal()

    def __init__(self, root):
        super().__init__(objectName="portraitPoseSwitch")
        self.setAccessibleName("立绘姿态")
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(3)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for pose, filename in ((STANDING, "icn_stand.png"), (BATTLE, "icn_battle.png")):
            title = POSE_NAMES[pose]
            control = QPushButton(title, objectName="portraitPose", checkable=True)
            control.setAccessibleName(f"{title}立绘")
            control.setCursor(Qt.CursorShape.PointingHandCursor)
            control.setIcon(portrait_control_icon(root, filename, QSize(17, 19)))
            control.setIconSize(QSize(17, 19))
            self.group.addButton(control)
            self.buttons[pose] = control
            row.addWidget(control, 1)
        self.set_pose(STANDING)
        self.group.buttonToggled.connect(self.emit_selection)

    def emit_selection(self, button, checked):
        if checked:
            self.poseChanged.emit()

    def current_pose(self):
        return BATTLE if self.buttons[BATTLE].isChecked() else STANDING

    def set_pose(self, pose):
        with QSignalBlocker(self.group):
            self.buttons[pose].setChecked(True)


class PortraitCombo(QComboBox):
    def __init__(self, name):
        super().__init__(objectName="portraitControl")
        self.setAccessibleName(name)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(4)

    def paintEvent(self, event):
        super().paintEvent(event)
        x, y = self.width() - 11, self.height() / 2
        arrow = QPainterPath(QPointF(x - 3, y - 1.5))
        arrow.lineTo(x, y + 1.5)
        arrow.lineTo(x + 3, y - 1.5)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(self.palette().color(QPalette.ColorRole.ButtonText), 1.5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawPath(arrow)
