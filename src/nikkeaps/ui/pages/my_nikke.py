"""Browse historical batches and their character records."""
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, CardWidget, ComboBox, ListWidget, PlainTextEdit, ScrollArea, SearchLineEdit

from ...data import WORKBOOK, batch_summary, read_object
from ..character_card import CharacterCard
from ..components import button, label, open_path, page_layout


def batch_title(path):
    try:
        time = datetime.strptime(path.name[:15], "%Y%m%d-%H%M%S")
    except ValueError:
        return path.name
    suffix = f".{path.name[16:]}" if len(path.name) > 15 else ""
    return f"{time:%Y-%m-%d %H:%M:%S}{suffix} · {path.parent.name}"


class MyNikkePage(QWidget):
    refresh_requested = Signal()
    retry_requested = Signal(object)

    def __init__(self, root):
        super().__init__()
        self.setObjectName("myNikkePage")
        self.current_batch = None
        self.records = {}
        page = page_layout(self, "我的 NIKKE")
        toolbar = QHBoxLayout()
        self.batches = ComboBox()
        self.batches.setObjectName("batchPicker")
        self.batches.setAccessibleName("历史批次")
        self.batches.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.batches.currentIndexChanged.connect(self.load_batch)
        toolbar.addWidget(label("批次"))
        toolbar.addWidget(self.batches, 1)
        refresh = button("刷新", self.refresh_requested.emit)
        refresh.setObjectName("resultCommand")
        toolbar.addWidget(refresh)
        self.result_book = button("打开 Excel", lambda: open_path(
            self.current_batch / WORKBOOK if self.current_batch else None))
        self.result_folder = button("打开目录", lambda: open_path(self.current_batch))
        self.result_retry = button("补采待核对角色", self.request_retry)
        self.result_retry.setToolTip("核对游戏名单后，只采集待补采顺位，结果保存为新批次。")
        self.result_retry.setVisible(False)
        self.result_book.setObjectName("resultCommand")
        self.result_folder.setObjectName("resultCommand")
        toolbar.addWidget(self.result_book)
        toolbar.addWidget(self.result_folder)
        toolbar.addWidget(self.result_retry)
        page.addLayout(toolbar)
        self.result_summary = label("", cls=CaptionLabel)
        page.addWidget(self.result_summary)

        body = QHBoxLayout()
        body.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(9)
        self.search = SearchLineEdit()
        self.search.setObjectName("roleSearch")
        self.search.setPlaceholderText("搜索角色")
        self.search.setAccessibleName("搜索角色")
        self.search.textChanged.connect(self.filter_roles)
        self.roles = ListWidget()
        self.roles.setAccessibleName("已采集角色")
        self.roles.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.roles.currentTextChanged.connect(self.show_role)
        left.addWidget(self.search)
        left.addWidget(self.roles, 1)
        roster = CardWidget()
        roster.setFixedWidth(186)
        roster_layout = QVBoxLayout(roster)
        roster_layout.setContentsMargins(10, 10, 10, 8)
        roster_layout.addLayout(left)
        body.addWidget(roster)
        scroll = ScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.enableTransparentBackground()
        details = QWidget()
        scroll.setWidget(details)
        card_layout = QVBoxLayout(details)
        card_layout.setContentsMargins(0, 0, 9, 0)
        self.card = CharacterCard(root)
        card_layout.addWidget(self.card, 1)
        body.addWidget(scroll, 1)
        self.result_viewport = scroll.viewport()
        self.result_viewport.installEventFilter(self)
        page.addLayout(body, 1)
        self.issues = PlainTextEdit()
        self.issues.setReadOnly(True)
        self.issues.setAccessibleName("未采集与待核对")
        self.issues.setFixedHeight(58)
        self.issues.hide()
        page.addWidget(self.issues)

    def eventFilter(self, watched, event):
        if watched is getattr(self, "result_viewport", None) and event.type() == QEvent.Type.Resize:
            self.card.place_character_card(event.size().width())
        return super().eventFilter(watched, event)

    def set_batches(self, batches, completed_batch=None):
        selection = self.batches.currentData()
        if completed_batch in batches:
            with QSignalBlocker(self.search):
                self.search.clear()
            selection = str(completed_batch)
        with QSignalBlocker(self.batches):
            self.batches.clear()
            for path in batches:
                self.batches.addItem(batch_title(path), userData=str(path))
            if batches:
                self.batches.setCurrentIndex(max(0, self.batches.findData(selection)))
        self.load_batch()

    def select_batch(self, batch):
        index = self.batches.findData(str(batch.resolve()))
        if index >= 0:
            self.batches.setCurrentIndex(index)

    def select_role(self, name):
        self.search.clear()
        matches = self.roles.findItems(name, Qt.MatchFlag.MatchExactly)
        if matches:
            self.roles.setCurrentItem(matches[0])
            self.roles.scrollToItem(matches[0])

    def request_retry(self):
        if self.current_batch is not None:
            self.retry_requested.emit(self.current_batch)

    def load_batch(self):
        selected = self.batches.currentData()
        self.current_batch = Path(selected) if selected else None
        self.result_folder.setEnabled(bool(selected))
        self.result_book.setEnabled(bool(selected) and (self.current_batch / WORKBOOK).is_file())
        self.result_retry.setVisible(False)
        self.records = {}
        notes = []
        summary = "暂无提取结果。"
        if self.current_batch:
            try:
                self.records = read_object(self.current_batch / "records.json")
                report = read_object(self.current_batch / "完成情况.json")
                self.result_retry.setVisible(bool(report.get("待补采顺位")) and
                                             (self.current_batch / "名单快照.npz").is_file())
                summary = batch_summary(report, self.records)
                missing = report.get("未采集", [])
                if missing:
                    notes.append("未采集：" + "、".join(map(str, missing)))
                for item in report.get("待核对", []):
                    if isinstance(item, dict):
                        reason = item.get("error") or item.get("写表失败") or str(item)
                        notes.append(f"{item.get('role', '待核对')}：{reason}")
                    else:
                        notes.append(str(item))
            except (OSError, ValueError, TypeError) as error:
                summary = f"无法读取批次：{error}"
        self.result_summary.setText(summary)
        self.issues.setPlainText("\n".join(notes))
        self.issues.setVisible(bool(notes))
        self.filter_roles()

    def filter_roles(self):
        previous = self.roles.currentItem()
        previous = previous.text() if previous else None
        query = self.search.text().strip().casefold()
        names = [name for name in self.records if query in name.casefold()]
        blocked = self.roles.blockSignals(True)
        try:
            self.roles.clear()
            self.roles.addItems(names)
            if names:
                self.roles.setCurrentRow(names.index(previous) if previous in names else 0)
        finally:
            self.roles.blockSignals(blocked)
        current = self.roles.currentItem()
        self.show_role(current.text() if current else "")

    def show_role(self, name):
        self.card.show_role(
            name, self.records.get(name, {}), self.current_batch,
            empty_title="没有匹配的角色" if self.records else "暂无角色记录",
        )
