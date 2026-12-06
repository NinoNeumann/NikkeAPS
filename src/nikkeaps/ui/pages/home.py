"""Dashboard for the newest full-roster capture."""
from PySide6.QtCore import QRectF, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel, CardWidget, FluentIcon, LargeTitleLabel, ProgressBar,
    StrongBodyLabel, SubtitleLabel, isDarkTheme, qconfig,
)

from ...overview import latest_roster_overview
from ..components import button, label, open_path, page_layout
from .my_nikke import batch_title


COLLECTIBLE_SERIES = {
    "R": ("R 收藏品", "#6388C2", "#81A9E1"),
    "SR": ("SR 收藏品", "#735BC2", "#A18AE7"),
    "SSR": ("专用珍藏品", "#BA7936", "#E9A95A"),
    "not_equipped": ("未装备", "#CECAD9", "#625B70"),
    "unknown": ("状态未知", "#697180", "#A5ADB9"),
}


def overview_card():
    card = CardWidget()
    layout = QVBoxLayout(card)
    layout.setContentsMargins(18, 15, 18, 16)
    layout.setSpacing(8)
    return card, layout


class CollectibleBar(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(12)
        self.counts = {}

    def set_counts(self, counts):
        self.counts = counts
        parts = (f"{title} {counts[key]} 位" for key, (title, _, _) in COLLECTIBLE_SERIES.items() if key in counts)
        self.setAccessibleName("收藏品分布 · " + "，".join(parts) if counts else "暂无收藏品分布")
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(track, 6, 6)
        dark = isDarkTheme()
        painter.fillPath(path, QColor("#403B4C" if dark else "#EBE7F1"))
        total = sum(self.counts.values())
        if not total:
            return
        painter.setClipPath(path)
        left = 0.0
        for key, (_, light, night) in COLLECTIBLE_SERIES.items():
            width = track.width() * self.counts.get(key, 0) / total
            if width:
                painter.fillRect(QRectF(left, 0.0, width, track.height()), QColor(night if dark else light))
            left += width


class HomePage(QWidget):
    extract_requested = Signal()
    results_requested = Signal()
    assets_requested = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("homePage")
        self.batch = None
        self.overview = None
        page = page_layout(self, "我的 NIKKE 总览")
        self.batch_label = label(cls=CaptionLabel)
        page.addWidget(self.batch_label)

        metrics = QHBoxLayout()
        metrics.setSpacing(14)
        roster, roster_layout = overview_card()
        roster_layout.addWidget(label("已拥有角色", cls=StrongBodyLabel))
        self.role_count = label(cls=LargeTitleLabel)
        roster_layout.addWidget(self.role_count)
        roster_layout.addWidget(label("按游戏全量名单统计", cls=CaptionLabel))
        roster_layout.addStretch()
        metrics.addWidget(roster, 1)

        captured, captured_layout = overview_card()
        captured_layout.addWidget(label("练度采集进度", cls=StrongBodyLabel))
        self.capture_count = label(cls=LargeTitleLabel)
        captured_layout.addWidget(self.capture_count)
        self.progress = ProgressBar(useAni=False)
        self.progress.setFixedHeight(5)
        self.progress.setAccessibleName("练度采集进度")
        self.progress.setCustomBackgroundColor("#E6E1EF", "#474152")
        captured_layout.addWidget(self.progress)
        captured_layout.addStretch()
        metrics.addWidget(captured, 1)

        reviews, review_layout = overview_card()
        review_layout.addWidget(label("核实情况", cls=StrongBodyLabel))
        self.identity_review = self.review_row(review_layout, "身份待确认")
        self.level_review = self.review_row(review_layout, "装备等级待核实")
        review_layout.addStretch()
        metrics.addWidget(reviews, 1)
        page.addLayout(metrics)

        inventory, inventory_layout = overview_card()
        header = QHBoxLayout()
        header.addWidget(label("收藏品统计", cls=SubtitleLabel))
        header.addStretch()
        self.equipped_count = label(cls=StrongBodyLabel)
        header.addWidget(self.equipped_count)
        inventory_layout.addLayout(header)
        self.collectible_bar = CollectibleBar()
        inventory_layout.addWidget(self.collectible_bar)
        legend = QHBoxLayout()
        legend.setSpacing(16)
        self.legend_items = {}
        for key, (title, _, _) in COLLECTIBLE_SERIES.items():
            item = QWidget()
            column = QVBoxLayout(item)
            column.setContentsMargins(0, 0, 0, 0)
            column.setSpacing(4)
            caption = QHBoxLayout()
            caption.setSpacing(6)
            swatch = QWidget()
            swatch.setFixedSize(8, 8)
            caption.addWidget(swatch)
            caption.addWidget(label(title, cls=CaptionLabel))
            caption.addStretch()
            column.addLayout(caption)
            value = label(cls=SubtitleLabel)
            column.addWidget(value)
            legend.addWidget(item, 1)
            self.legend_items[key] = (item, swatch, value)
        inventory_layout.addLayout(legend)
        page.addWidget(inventory)

        actions = QHBoxLayout()
        self.browse = button("查看本批角色", self.results_requested.emit, primary=True, icon=FluentIcon.PEOPLE)
        actions.addWidget(self.browse)
        actions.addWidget(button("练度提取", self.extract_requested.emit, icon=FluentIcon.CAMERA))
        actions.addWidget(button("素材导入", self.assets_requested.emit, icon=FluentIcon.FOLDER))
        self.home_folder = button("打开结果目录", lambda: open_path(self.batch), icon=FluentIcon.FOLDER)
        actions.addWidget(self.home_folder)
        actions.addStretch()
        page.addLayout(actions)
        page.addStretch()
        qconfig.themeChangedFinished.connect(self.refresh_palette)
        self.refresh_palette()
        self.set_batches([])

    @staticmethod
    def review_row(parent, title):
        row = QHBoxLayout()
        row.addWidget(label(title))
        row.addStretch()
        value = label(cls=StrongBodyLabel)
        row.addWidget(value)
        parent.addLayout(row)
        return value

    def refresh_palette(self):
        dark = isDarkTheme()
        for key, (_, swatch, _) in self.legend_items.items():
            _, light, night = COLLECTIBLE_SERIES[key]
            swatch.setStyleSheet(f"background: {night if dark else light}; border-radius: 2px;")
        self.collectible_bar.update()

    def set_batches(self, batches, *, error=""):
        overview = latest_roster_overview(batches)
        self.overview = overview
        self.batch = overview.batch if overview else batches[0] if batches else None
        self.home_folder.setEnabled(self.batch is not None)
        self.browse.setEnabled(self.batch is not None)
        self.browse.setText("查看已拥有角色" if overview else "浏览我的 NIKKE")
        if overview:
            stamp = batch_title(overview.batch).rsplit(" · ", 1)[0]
            self.batch_label.setText(f"最近一次全量采集 · {stamp.split('.', 1)[0]}")
            self.role_count.setText(f"{overview.total} 位")
            self.capture_count.setText(f"{overview.saved} / {overview.total}")
            self.progress.setRange(0, overview.total)
            self.progress.setValue(overview.saved)
            self.identity_review.setText(f"{overview.pending_identities} 位")
            self.level_review.setText(f"{overview.pending_equipment_levels} 项")
            self.equipped_count.setText(f"{overview.equipped} / {overview.total} 位已装备")
            counts = overview.collectibles
        else:
            self.batch_label.setText(error or "暂无全量采集结果。完成一次全量导入后可查看总览。")
            for value in (self.role_count, self.capture_count, self.identity_review, self.level_review):
                value.setText("—")
            self.progress.setRange(0, 1)
            self.progress.setValue(0)
            self.equipped_count.setText("— 位已装备")
            counts = {}
        self.collectible_bar.set_counts(counts)
        for key, (item, _, value) in self.legend_items.items():
            item.setVisible(key != "unknown" or counts.get(key, 0) > 0)
            value.setText(f"{counts[key]} 位" if key in counts else "—")
