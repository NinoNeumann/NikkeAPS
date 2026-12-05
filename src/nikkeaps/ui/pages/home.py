"""Entry points for extraction and saved results."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel, CardWidget, FluentIcon, IconWidget, StrongBodyLabel, SubtitleLabel,
)

from ...data import batch_summary, read_object
from ..components import button, label, open_path, page_layout, panel
from .my_nikke import batch_title


class HomePage(QWidget):
    extract_requested = Signal()
    results_requested = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("homePage")
        self.batch = None
        page = page_layout(self, "首页")

        features = QHBoxLayout()
        features.setSpacing(14)
        features.addWidget(self.feature_card(
            FluentIcon.CAMERA, "练度提取", "从游戏采集装备词条、技能和收藏品等级，支持全量导入。",
            "进入练度提取", self.extract_requested.emit, primary=True,
        ), 1)
        features.addWidget(self.feature_card(
            FluentIcon.PEOPLE, "我的 NIKKE", "查看角色立绘、装备词条和历次提取记录。",
            "浏览我的 NIKKE", self.results_requested.emit,
        ), 1)
        page.addLayout(features)

        latest = panel(page, "最近一次采集")
        self.latest_title = label("", cls=StrongBodyLabel)
        latest.addWidget(self.latest_title)
        self.latest_status = label("", cls=CaptionLabel)
        latest.addWidget(self.latest_status)
        self.home_folder = button("打开结果目录", lambda: open_path(self.batch), icon=FluentIcon.FOLDER)
        latest.addWidget(self.home_folder, alignment=Qt.AlignmentFlag.AlignLeft)
        page.addStretch()

    @staticmethod
    def feature_card(icon, title, description, action_text, action, *, primary=False):
        card = CardWidget()
        card.setMaximumHeight(190)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(9)
        glyph = IconWidget(icon)
        glyph.setFixedSize(23, 23)
        layout.addWidget(glyph)
        layout.addWidget(label(title, cls=SubtitleLabel))
        layout.addWidget(label(description))
        layout.addStretch()
        layout.addWidget(button(action_text, action, primary=primary, icon=FluentIcon.RIGHT_ARROW),
                         alignment=Qt.AlignmentFlag.AlignLeft)
        return card

    def set_latest(self, batch, *, error=""):
        self.batch = batch
        self.home_folder.setEnabled(batch is not None)
        self.latest_title.setText(batch_title(batch) if batch else "暂无提取结果")
        status = error
        if batch:
            try:
                report = read_object(batch / "完成情况.json")
                records = read_object(batch / "records.json")
                status = batch_summary(report, records)
            except (OSError, ValueError, TypeError) as read_error:
                status = f"无法读取最近结果：{read_error}"
        self.latest_status.setText(status)
        self.latest_status.setVisible(bool(status))
