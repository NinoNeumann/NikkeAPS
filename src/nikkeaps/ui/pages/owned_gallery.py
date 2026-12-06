"""Browse the account's captured characters as a responsive gallery."""
from functools import lru_cache

from PySide6.QtCore import QCollator, QEvent, QLocale, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout, QListView, QListWidget, QListWidgetItem, QStackedWidget,
    QStyle, QStyledItemDelegate, QWidget,
)
from qfluentwidgets import CaptionLabel, ComboBox, SearchLineEdit, isDarkTheme, qconfig

from ...media.gallery_portraits import GalleryArtwork, portrait_name_key
from ...media.gallery_traits import BURSTS, CLASSES, ELEMENTS, RARITIES, gallery_profiles
from ...owned_gallery import read_gallery
from ..components import label, page_layout


COLLECTION_FILTERS = (
    ("所有收藏品状态", None), ("普通收藏品", "doll"), ("专用珍藏品", "treasure"),
    ("未装备收藏品", "empty"), ("收藏品待确认", "unknown"),
)
TRAIT_FILTERS = (
    ("rarity", "稀有度", RARITIES), ("element", "属性", ELEMENTS),
    ("profession", "职业", CLASSES), ("burst", "爆裂阶段", BURSTS),
)
CARD_HEIGHT = 272


@lru_cache(maxsize=192)
def portrait_pixmap(path):
    return QPixmap(str(path))


class GalleryCardDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return self.parent().gridSize()

    def paint(self, painter, option, index):
        role = index.data(Qt.ItemDataRole.UserRole)
        if role is None:
            return
        dark = isDarkTheme()
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        rect = QRectF(option.rect.adjusted(5, 5, -5, -5))
        if rect.width() < 26 or rect.height() < 100:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        outline = QPainterPath()
        outline.addRoundedRect(rect, 9, 9)
        painter.fillPath(outline, QColor("#2B2934" if dark else "#FBFAFD"))
        painter.setClipPath(outline)

        artwork = QRectF(rect.x(), rect.y(), rect.width(), rect.height() - 112)
        gradient = QLinearGradient(artwork.topLeft(), artwork.bottomRight())
        gradient.setColorAt(0, QColor("#443857" if dark else "#ECE7F7"))
        gradient.setColorAt(1, QColor("#262333" if dark else "#DADDEB"))
        painter.fillRect(artwork, gradient)
        picture = portrait_pixmap(role.portrait) if role.portrait else QPixmap()
        if picture.isNull():
            painter.setPen(QColor("#C7BED7" if dark else "#5B526C"))
            painter.drawText(artwork, Qt.AlignmentFlag.AlignCenter, "暂无立绘")
        else:
            scale = max(artwork.width() / picture.width(), artwork.height() / picture.height())
            source_width, source_height = artwork.width() / scale, artwork.height() / scale
            portrait_top = max(0, picture.height() - source_height) * .16
            source = QRectF((picture.width() - source_width) / 2, portrait_top, source_width, source_height)
            painter.drawPixmap(artwork, picture, source)

        x, y, width = rect.x() + 11, artwork.bottom() + 7, rect.width() - 22
        title_font = QFont(option.font)
        title_font.setPixelSize(15)
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        painter.setPen(QColor("#F4F1FA" if dark else "#252134"))
        name = painter.fontMetrics().elidedText(role.name, Qt.TextElideMode.ElideRight, int(width))
        painter.drawText(QRectF(x, y, width, 21), Qt.AlignmentFlag.AlignVCenter, name)

        detail_font = QFont(option.font)
        detail_font.setPixelSize(12)
        painter.setFont(detail_font)
        painter.setPen(QColor("#C4BFD3" if dark else "#615A70"))
        lines = (role.traits.rarity_element, role.traits.class_burst, role.skills, role.collection)
        for row, line in enumerate(lines):
            text = painter.fontMetrics().elidedText(line, Qt.TextElideMode.ElideRight, int(width))
            painter.drawText(QRectF(x, y + 23 + row * 17, width, 17), Qt.AlignmentFlag.AlignVCenter, text)
        painter.setClipping(False)
        border = "#B3A0F2" if dark else "#6A55B5"
        if not (selected or hovered):
            border = "#433D50" if dark else "#DED9E8"
        painter.strokePath(outline, QPen(QColor(border), 1.7 if selected else 1))
        painter.restore()


class OwnedGalleryPage(QWidget):
    role_requested = Signal(str)

    def __init__(self, root):
        super().__init__()
        self.setObjectName("ownedGalleryPage")
        self.root = root
        self.batch = None
        self.total = 0
        self.entries = []
        self.artwork = None
        self.profiles = None
        self.collator = QCollator(QLocale("zh_CN"))
        page = page_layout(self, "已拥有角色")

        controls = QHBoxLayout()
        self.search = SearchLineEdit()
        self.search.setPlaceholderText("搜索角色名称")
        self.search.setAccessibleName("搜索已拥有角色")
        controls.addWidget(self.search, 1)
        self.collection_filter = ComboBox()
        self.collection_filter.setAccessibleName("收藏品状态筛选")
        for title, value in COLLECTION_FILTERS:
            self.collection_filter.addItem(title, userData=value)
        controls.addWidget(self.collection_filter)
        self.sort_order = ComboBox()
        self.sort_order.addItems(["按游戏顺序", "按角色名称"])
        self.sort_order.setAccessibleName("图鉴排序")
        controls.addWidget(self.sort_order)
        page.addLayout(controls)

        traits = QHBoxLayout()
        self.trait_filters = {}
        for field, title, choices in TRAIT_FILTERS:
            picker = ComboBox()
            picker.setAccessibleName(f"{title}筛选")
            picker.addItem(f"全部{title}")
            for choice in choices:
                picker.addItem("全阶段" if choice == "ALL" else choice, userData=choice)
            picker.addItem("未核实", userData="")
            picker.currentIndexChanged.connect(self.apply_filters)
            traits.addWidget(picker)
            self.trait_filters[field] = picker
        traits.addStretch()
        page.addLayout(traits)
        self.count = label(cls=CaptionLabel)
        page.addWidget(self.count)

        self.grid = QListWidget()
        self.grid.setAccessibleName("已拥有角色图鉴")
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setGridSize(QSize(162, CARD_HEIGHT))
        self.grid.setMouseTracking(True)
        self.grid.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.grid.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.grid.setStyleSheet("QListWidget { background: transparent; border: 0; }")
        self.grid.setItemDelegate(GalleryCardDelegate(self.grid))
        self.grid.viewport().installEventFilter(self)
        self.grid.itemClicked.connect(self.open_role)
        self.grid.itemActivated.connect(self.open_role)
        self.empty = label("完成一次全量导入后可查看角色图鉴。")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.display = QStackedWidget()
        self.display.addWidget(self.empty)
        self.display.addWidget(self.grid)
        page.addWidget(self.display, 1)
        self.search.textChanged.connect(self.apply_filters)
        self.collection_filter.currentIndexChanged.connect(self.apply_filters)
        self.sort_order.currentIndexChanged.connect(self.apply_filters)
        qconfig.themeChangedFinished.connect(self.grid.viewport().update)
        self.set_overview(None)

    def eventFilter(self, watched, event):
        if watched is self.grid.viewport() and event.type() == QEvent.Type.Resize:
            width = event.size().width()
            columns = max(1, width // 154)
            size = QSize(max(1, width // columns), CARD_HEIGHT)
            if self.grid.gridSize() != size:
                self.grid.setGridSize(size)
        return super().eventFilter(watched, event)

    def set_overview(self, overview):
        previous_batch = self.batch
        scroll_position = self.grid.verticalScrollBar().value()
        self.batch = overview.batch if overview else None
        self.total = overview.total if overview else 0
        self.entries = []
        if overview is None:
            self.empty.setText("完成一次全量导入后可查看角色图鉴。")
        else:
            if self.artwork is None:
                self.artwork = GalleryArtwork(self.root)
                self.profiles = gallery_profiles(self.root)
            try:
                self.entries = list(read_gallery(overview.batch, self.artwork, self.profiles))
                self.empty.setText("本批次还没有保存角色记录。")
            except (OSError, ValueError) as error:
                self.empty.setText(f"无法读取本批次角色：{error}")
        self.apply_filters()
        if self.batch == previous_batch:
            self.grid.verticalScrollBar().setValue(scroll_position)

    def apply_filters(self):
        query = portrait_name_key(self.search.text())
        group = self.collection_filter.currentData()
        attributes = {field: picker.currentData() for field, picker in self.trait_filters.items()
                      if picker.currentIndex() > 0}
        shown = [role for role in self.entries if query in portrait_name_key(role.name)
                 and (group is None or role.collection_group == group)
                 and all((getattr(role.traits, field) or "") == value for field, value in attributes.items())]
        if self.sort_order.currentIndex() == 1:
            shown.sort(key=lambda role: self.collator.sortKey(role.name))
        self.grid.clear()
        for role in shown:
            item = QListWidgetItem(role.name)
            item.setData(Qt.ItemDataRole.UserRole, role)
            details = (role.name, role.traits.rarity_element, role.traits.class_burst, role.skills, role.collection)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, "，".join(details))
            item.setToolTip("\n".join(details))
            self.grid.addItem(item)
        self.count.setText(f"显示 {len(shown)} / {self.total} 位 · 单击角色查看练度详情" if self.batch else "")
        self.count.setVisible(self.batch is not None)
        if not shown and self.entries:
            self.empty.setText("没有符合当前筛选的角色。")
        self.display.setCurrentWidget(self.grid if shown else self.empty)

    def open_role(self, item):
        self.role_requested.emit(item.text())
