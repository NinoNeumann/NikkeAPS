"""Character presentation, equipment overlays and Spine controls."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QSettings, QSignalBlocker, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QInputDialog, QLabel, QListView, QListWidget, QListWidgetItem, QMenu,
    QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from ..data import LABELS, SLOTS, character_progress, equipment_media
from ..media.character_icons import character_collectible_icon, character_skill_icons
from ..media.equipment_icons import equipment_icons, match_equipment_icon
from ..media.gallery_portraits import GalleryArtwork
from ..media.game_source import current_asset_library
from ..media.spine_assets import (
    BATTLE, POSE_NAMES, STANDING, asset_libraries, asset_pose, default_asset,
    load_asset, runtime_files,
)
from ..media.spine_standing import Costume, StandingTake, standing_costumes, standing_libraries
from .components import open_path
from .portrait_controls import PortraitCombo, PortraitNameplate, PortraitPoseSwitch, portrait_control_icon


PORTRAIT_SIZE = QSize(780, 960)
EQUIPMENT_ICON_SIZE = QSize(42, 42)


def label(text="", role=None):
    item = QLabel(text)
    item.setWordWrap(True)
    item.setTextFormat(Qt.TextFormat.PlainText)
    if role:
        item.setProperty("role", role)
    return item


def card_button(text, action):
    item = QPushButton(text)
    item.setCursor(Qt.CursorShape.PointingHandCursor)
    item.clicked.connect(action)
    return item


def replace_portrait_choices(combo, entries, selection):
    with QSignalBlocker(combo):
        combo.clear()
        for title, value in entries:
            combo.addItem(title, value)
        combo.setCurrentIndex(max(0, combo.findData(selection)))


class CharacterCard(QFrame):
    spine_requested = Signal(str, str)

    def __init__(self, root):
        super().__init__(objectName="characterCanvas")
        self.setAccessibleName("角色预览卡")
        self.root = root
        self.active = False
        self.current_batch = None
        self.record = {}
        self.portrait_settings = QSettings("NikkeAPS", "角色预览")
        self.spine_preview = None
        self.current_spine = None
        self.portrait_role = ""
        self.standing_take = None
        self.static_portrait = QPixmap()
        self.imported_spine_states = {}
        self.imported_artwork = None
        self.card_grid = QGridLayout(self)
        self.card_grid.setContentsMargins(13, 13, 13, 13)
        self.card_grid.setSpacing(8)
        self.card_grid.setColumnStretch(0, 1)
        self.card_grid.setRowStretch(1, 1)
        self.portrait_surface = QWidget()
        self.portrait_surface.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.portrait_layout = QHBoxLayout(self.portrait_surface)
        self.portrait_layout.setContentsMargins(0, 0, 0, 0)
        self.avatar = label()
        self.avatar.setObjectName("avatar")
        self.avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar.setAccessibleName("角色立绘")
        self.portrait_stack = QStackedWidget()
        self.portrait_stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.portrait_stack.addWidget(self.avatar)
        self.portrait_stack.installEventFilter(self)
        self.portrait_layout.addWidget(self.portrait_stack)
        self.profile = profile = QFrame(objectName="profile")
        profile_layout = QVBoxLayout(profile)
        profile_layout.setContentsMargins(0, 0, 0, 0)
        profile_layout.setSpacing(6)
        nameplate = PortraitNameplate()
        identity = QVBoxLayout(nameplate)
        identity.setContentsMargins(23, 6, 11, 7)
        identity.setSpacing(1)
        self.role_title = label("选择角色", "characterName")
        self.role_summary = label("", "characterSummary")
        identity.addWidget(self.role_title)
        identity.addWidget(self.role_summary)
        profile_layout.addWidget(nameplate)
        profile_row = QHBoxLayout()
        profile_row.setSpacing(6)
        profile_layout.addLayout(profile_row)
        self.spine_pose = PortraitPoseSwitch(self.root)
        self.spine_pose.poseChanged.connect(self.refresh_portrait)
        profile_row.addWidget(self.spine_pose, 1)
        self.portrait_menu_button = QPushButton(objectName="portraitMenu")
        self.portrait_menu_button.setAccessibleName("立绘设置")
        self.portrait_menu_button.setToolTip("立绘设置")
        self.portrait_menu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        icon = portrait_control_icon(self.root, "icn_viewmode.png", QSize(18, 18))
        self.portrait_menu_button.setIcon(icon)
        self.portrait_menu_button.setIconSize(QSize(18, 18))
        if icon.isNull():
            self.portrait_menu_button.setText("⋯")
        menu = QMenu(self.portrait_menu_button)
        menu.addAction("关联站立 Spine…", lambda: self.pick_spine_asset(STANDING))
        menu.addAction("关联战斗 Spine…", lambda: self.pick_spine_asset(BATTLE))
        self.select_spine_motion = menu.addAction("选择 Spine 动作…", self.pick_spine_motion)
        self.select_spine_runtime = menu.addAction("选择本地 Spine 播放器…", self.pick_spine_runtime)
        self.remove_spine_asset = menu.addAction("取消当前姿态的关联", self.clear_spine_asset)
        menu.addSeparator()
        menu.addAction("选择静态封面…", self.pick_portrait)
        self.transparent_portrait = menu.addAction("透明灰底")
        self.transparent_portrait.setCheckable(True)
        self.transparent_portrait.setChecked(
            self.portrait_settings.value("transparentGray", True, type=bool)
        )
        self.transparent_portrait.triggered.connect(self.change_portrait_background)
        self.clear_portrait_action = menu.addAction("移除静态封面", self.clear_portrait)
        self.portrait_menu_button.setMenu(menu)
        profile_row.addWidget(self.portrait_menu_button, alignment=Qt.AlignmentFlag.AlignVCenter)
        self.portrait_note = label("", "portraitNotice")
        profile_layout.addWidget(self.portrait_note)
        self.costume_controls = QWidget()
        costume_row = QHBoxLayout(self.costume_controls)
        costume_row.setContentsMargins(0, 0, 0, 0)
        self.spine_costume = PortraitCombo("装扮")
        self.spine_costume.currentIndexChanged.connect(self.change_standing_costume)
        costume_label = label("装扮")
        costume_label.setWordWrap(False)
        costume_row.addWidget(costume_label)
        costume_row.addWidget(self.spine_costume, 1)
        self.version_controls = QWidget()
        version_row = QHBoxLayout(self.version_controls)
        version_row.setContentsMargins(0, 0, 0, 0)
        self.spine_version = PortraitCombo("版本")
        self.spine_version.currentIndexChanged.connect(self.change_standing_version)
        version_label = label("版本")
        version_label.setWordWrap(False)
        version_row.addWidget(version_label)
        version_row.addWidget(self.spine_version, 1)
        costume_row.addWidget(self.version_controls, 1)
        self.costume_controls.hide()
        profile_layout.addWidget(self.costume_controls)
        self.collection = QFrame(objectName="collectibleBadge")
        collection = QHBoxLayout(self.collection)
        collection.setContentsMargins(7, 5, 8, 5)
        collection.setSpacing(5)
        self.collectible_icon = QLabel()
        self.collectible_icon.hide()
        collection.addWidget(self.collectible_icon)
        collection_text = QVBoxLayout()
        collection_text.setSpacing(2)
        self.collectible_name = label("收藏品", "cardCaption")
        self.collectible_value = label("未采集", "muted")
        collection_text.addWidget(self.collectible_name)
        collection_text.addWidget(self.collectible_value)
        collection.addLayout(collection_text, 1)
        self.skill_rail = QWidget()
        skills = QVBoxLayout(self.skill_rail)
        skills.setContentsMargins(0, 0, 0, 0)
        skills.setSpacing(5)
        self.skill_levels = {}
        self.skill_icons = {}
        for key, title in (("skill1", "技能 1"), ("skill2", "技能 2"), ("burst", "爆裂技能")):
            badge = QFrame(objectName="skillBadge")
            metric = QHBoxLayout(badge)
            metric.setContentsMargins(5, 4, 7, 4)
            metric.setSpacing(6)
            caption = label(title, "cardCaption")
            icon = QLabel(objectName="skillIcon")
            icon.setFixedSize(32, 32)
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon.hide()
            value = label("—", "cardMetric")
            text = QVBoxLayout()
            text.setSpacing(0)
            text.addWidget(caption)
            text.addWidget(value)
            metric.addWidget(icon)
            metric.addLayout(text, 1)
            self.skill_levels[key] = value
            self.skill_icons[key] = icon
            skills.addWidget(badge)

        self.gear_area = QWidget()
        grid = QVBoxLayout(self.gear_area)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        self.gear_panels = []
        self.gear_fields = {}
        self.gear_levels = {}
        self.gear_thumbnails = {}
        self.gear_icon_buttons = {}
        self.screenshots = {}
        self.gear_backdrop_timer = QTimer(self, singleShot=True, interval=0)
        self.gear_backdrop_timer.timeout.connect(self.update_gear_backdrop)
        self.gear_area.installEventFilter(self)
        self.portrait_surface.installEventFilter(self)
        for slot, title in SLOTS.items():
            panel = QFrame(objectName="gear")
            self.gear_panels.append(panel)
            panel.installEventFilter(self)
            item_row = QHBoxLayout(panel)
            item_row.setContentsMargins(7, 5, 8, 5)
            item_row.setSpacing(7)
            content = QVBoxLayout()
            content.setSpacing(2)
            header = QHBoxLayout()
            header.setSpacing(5)
            header.addWidget(label(title, "gearTitle"))
            level = label("", "gearLevel")
            level.setWordWrap(False)
            level.setAccessibleName(f"{title}装备等级")
            level.hide()
            header.addWidget(level)
            header.addStretch()
            thumbnail = card_button("", lambda checked=False, slot=slot: self.open_equipment_image(slot))
            thumbnail.setObjectName("gearThumbnail")
            thumbnail.setIconSize(EQUIPMENT_ICON_SIZE)
            thumbnail.hide()
            item_row.addWidget(thumbnail, alignment=Qt.AlignmentFlag.AlignVCenter)
            values = QGridLayout()
            values.setContentsMargins(0, 0, 0, 0)
            values.setColumnStretch(0, 1)
            values.setHorizontalSpacing(6)
            values.setVerticalSpacing(1)
            choose_icon = card_button("⋯", lambda checked=False, slot=slot: self.choose_equipment_icon(slot))
            choose_icon.setObjectName("gearIconChoice")
            choose_icon.setAccessibleName(f"选择{title}装备图标")
            choose_icon.setToolTip(f"选择{title}装备图标")
            choose_icon.hide()
            header.addWidget(choose_icon)
            content.addLayout(header)
            content.addLayout(values)
            item_row.addLayout(content, 1)
            self.gear_fields[slot] = values
            self.gear_levels[slot] = level
            self.gear_thumbnails[slot] = thumbnail
            self.gear_icon_buttons[slot] = choose_icon
            grid.addWidget(panel)
        self.compact_card = None
        self.place_character_card(0)

    def set_active(self, active):
        if active == self.active:
            return
        self.active = active
        if active:
            self.set_spine_pose(STANDING)
            self.refresh_portrait()
        else:
            self.stop_spine_preview()

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.Type.Resize:
            if watched is getattr(self, "portrait_stack", None) and not self.static_portrait.isNull():
                self.fit_static_portrait(event.size())
        if kind in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show, QEvent.Type.Hide):
            surfaces = (getattr(self, "portrait_surface", None), getattr(self, "portrait_stack", None),
                        getattr(self, "gear_area", None), *getattr(self, "gear_panels", ()))
            if watched in surfaces and hasattr(self, "gear_backdrop_timer"):
                self.gear_backdrop_timer.start()
        return super().eventFilter(watched, event)

    def update_gear_backdrop(self):
        view = self.spine_preview
        if view is None:
            return
        rectangles = []
        if not self.compact_card and view.isVisible():
            origin = view.mapTo(self, QPoint())
            for panel in self.gear_panels:
                if not panel.isVisible():
                    continue
                rect = panel.rect().translated(panel.mapTo(self, QPoint()) - origin)
                if rect.intersects(view.rect()):
                    rectangles.append(rect.getRect())
        view.set_gear_backdrops(tuple(rectangles))

    def place_character_card(self, width):
        compact = width < 525
        if compact != self.compact_card:
            self.compact_card = compact
            for widget in (self.portrait_surface, self.profile, self.collection, self.skill_rail, self.gear_area):
                self.card_grid.removeWidget(widget)
            if compact:
                self.card_grid.addWidget(self.profile, 0, 0, 1, 2)
                self.card_grid.addWidget(self.collection, 1, 0, 1, 2, Qt.AlignmentFlag.AlignLeft)
                self.card_grid.addWidget(self.portrait_surface, 2, 0, 2, 2)
                self.card_grid.addWidget(self.skill_rail, 3, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft)
                self.card_grid.addWidget(self.gear_area, 4, 0, 1, 2)
            else:
                self.card_grid.addWidget(self.portrait_surface, 0, 0, 3, 2)
                self.card_grid.addWidget(self.profile, 0, 1, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
                self.card_grid.addWidget(self.collection, 0, 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
                self.card_grid.addWidget(self.skill_rail, 2, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft)
                self.card_grid.addWidget(self.gear_area, 2, 1, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
            self.card_grid.setRowStretch(1, 0 if compact else 1)
            self.card_grid.setRowStretch(2, 1 if compact else 0)
            self.portrait_surface.lower()
        rail_width = max(228, min(360, round(width * .38)))
        if compact:
            for widget in (self.gear_area, self.profile):
                widget.setMinimumWidth(0)
                widget.setMaximumWidth(16777215)
        else:
            self.gear_area.setFixedWidth(rail_width)
            self.profile.setFixedWidth(rail_width)
        self.collection.setMinimumWidth(0 if compact else min(220, width - rail_width - 40))
        self.collection.setMaximumWidth(236)
        self.portrait_surface.setMinimumHeight(366 if compact else 495)
        self.portrait_layout.setContentsMargins(8, 8, 8 if compact else round(width * .16), 8)

    def show_role(self, name, record, batch, *, empty_title):
        self.current_batch = batch
        if not isinstance(record, dict):
            record = {}
        self.role_title.setText(name or empty_title)
        if name != self.portrait_role:
            self.portrait_role = name
            self.set_spine_pose(STANDING)
        self.portrait_surface.setVisible(bool(name))
        self.collection.setVisible(bool(name))
        self.skill_rail.setVisible(bool(name))
        self.spine_pose.setVisible(bool(name))
        self.portrait_menu_button.setVisible(bool(name))
        self.portrait_note.clear()
        self.portrait_note.hide()
        self.gear_area.setVisible(bool(name))
        self.record = record
        self.show_equipment_media(name, record)
        if name:
            self.show_character_progress(name)
        if not name:
            self.costume_controls.hide()
            self.stop_spine_preview()
            self.role_summary.clear()
            return

        slots = [record[slot] for slot in SLOTS if isinstance(record.get(slot), dict)]
        self.role_summary.setText(f"已采集 {len(slots)}/{len(SLOTS)} 个部位 · {sum(map(len, slots))} 条词条")
        self.show_portrait(name)
        for slot, fields in self.gear_fields.items():
            while fields.count():
                widget = fields.takeAt(0).widget()
                widget.hide()
                widget.deleteLater()
            effects = record.get(slot)
            if not isinstance(effects, dict):
                fields.addWidget(label("无采集记录", "muted"), 0, 0, 1, 2)
            elif not effects:
                fields.addWidget(label("无已确认词条", "muted"), 0, 0, 1, 2)
            else:
                for index, (key, value) in enumerate(effects.items()):
                    text = f"{value:.2f}%" if isinstance(value, (int, float)) else str(value)
                    fields.addWidget(label(LABELS.get(key, key), "gearEffect"), index, 0)
                    amount = label(text, "gearValue")
                    amount.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    fields.addWidget(amount, index, 1)

    def show_character_progress(self, role):
        progress = character_progress(self.current_batch, role)
        skills = progress.get("skills", {})
        icons = character_skill_icons(self.root, role)
        for key, widget in self.skill_levels.items():
            level = skills.get(key) if isinstance(skills, dict) else None
            widget.setText(f"Lv. {level}" if type(level) is int and 1 <= level <= 10 else "—")
            path = icons.get(key)
            picture = self.read_scaled_image(str(path), QSize(27, 27)) if path else QPixmap()
            self.skill_icons[key].setPixmap(picture)
            self.skill_icons[key].setVisible(not picture.isNull())
        collectible = progress.get("collectible", {})
        if not isinstance(collectible, dict):
            collectible = {}
        value = collectible.get("level")
        name = collectible.get("name")
        name = name if isinstance(name, str) else ""
        rarity = collectible.get("rarity")
        if collectible.get("state") == "not_equipped":
            stage = "未装备"
        else:
            stage = f"第 {value} 阶段" if type(value) is int and value >= 0 else "未采集"
        self.collectible_name.setText(name or ("珍藏品" if rarity == "SSR" else "收藏品"))
        self.collectible_value.setText(f"{rarity} · {stage}" if rarity in ("R", "SR", "SSR") else stage)
        path = character_collectible_icon(self.root, name, role=role, rarity=rarity)
        picture = self.read_scaled_image(str(path), QSize(38, 38)) if path else QPixmap()
        self.collectible_icon.setPixmap(picture)
        self.collectible_icon.setVisible(not picture.isNull())

    def equipment_icon_key(self, name, slot):
        batch = sha256(str(self.current_batch).encode("utf-8")).hexdigest()
        return f"装备图标/{batch}/{self.portrait_key(name)}/{slot}"

    @staticmethod
    def equipment_pixmap(icon):
        picture = QPixmap()
        picture.loadFromData(icon.png, "PNG")
        return picture

    def show_equipment_media(self, name, record):
        media = equipment_media(self.current_batch, name) if record else {}
        catalog = equipment_icons(self.root) if record else {}
        self.screenshots = {}
        for slot, thumbnail in self.gear_thumbnails.items():
            evidence = media.get(slot)
            unequipped = evidence is not None and evidence.unequipped
            collected = isinstance(record.get(slot), dict)
            choices = catalog.get(slot, ()) if collected and not unequipped else ()
            level = evidence.level if evidence is not None else None
            level_label = self.gear_levels[slot]
            level_text = f"装备等级 {level:02d}" if level is not None else "等级未识别"
            review = evidence.metadata.get("equipment_level_review") if level is not None else None
            if isinstance(review, str) and review and not unequipped:
                level_text += "（待核实）"
                level_label.setToolTip(review)
            else:
                level_label.setToolTip("")
            level_label.setText("未装备" if unequipped else level_text)
            level_label.setVisible(collected)
            self.screenshots[slot] = (evidence.panel or evidence.tile) if evidence is not None else None
            self.gear_icon_buttons[slot].setVisible(bool(choices))
            selected = self.portrait_settings.value(self.equipment_icon_key(name, slot), "", type=str) if choices else ""
            chosen = next((item for item in choices if item.name == selected), None)
            if chosen is None:
                chosen = match_equipment_icon(choices, evidence)
            picture = self.equipment_pixmap(chosen) if chosen else QPixmap()
            if not picture.isNull():
                picture = picture.scaled(EQUIPMENT_ICON_SIZE, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation)
            thumbnail.setIcon(QIcon(picture) if not picture.isNull() else QIcon())
            thumbnail.setVisible(not picture.isNull())
            has_screenshot = self.screenshots[slot] is not None
            action = f"打开{SLOTS[slot]}装备原图" if has_screenshot else f"选择{SLOTS[slot]}装备图标"
            thumbnail.setAccessibleName(action)
            thumbnail.setToolTip(f"{chosen.title} · {action}" if chosen else action)

    def open_equipment_image(self, slot):
        if self.screenshots.get(slot):
            open_path(self.screenshots[slot])
        else:
            self.choose_equipment_icon(slot)

    def choose_equipment_icon(self, slot):
        name = self.portrait_role
        icons = equipment_icons(self.root).get(slot, ())
        if not icons:
            return
        key = self.equipment_icon_key(name, slot)
        selected = self.portrait_settings.value(key, "", type=str)
        dialog = QDialog(self)
        dialog.setObjectName("equipmentIconPicker")
        dialog.setWindowTitle(f"{name} · {SLOTS[slot]}装备图标")
        dialog.resize(615, 390)
        layout = QVBoxLayout(dialog)
        choices = QListWidget()
        choices.setObjectName("equipmentIconChoices")
        choices.setAccessibleName("装备图标")
        choices.setViewMode(QListView.ViewMode.IconMode)
        choices.setResizeMode(QListView.ResizeMode.Adjust)
        choices.setMovement(QListView.Movement.Static)
        choices.setIconSize(QSize(64, 64))
        choices.setGridSize(QSize(94, 98))
        for icon in icons:
            picture = self.equipment_pixmap(icon)
            if picture.isNull():
                continue
            item = QListWidgetItem(QIcon(picture), icon.title)
            item.setData(Qt.ItemDataRole.UserRole, icon.name)
            choices.addItem(item)
            if icon.name == selected:
                choices.setCurrentItem(item)
        choices.itemDoubleClicked.connect(dialog.accept)
        layout.addWidget(choices)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        apply = buttons.button(QDialogButtonBox.StandardButton.Ok)
        apply.setText("使用此图标")
        apply.setProperty("primary", True)
        apply.setEnabled(choices.currentItem() is not None)
        choices.currentItemChanged.connect(lambda item, _: apply.setEnabled(item is not None))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        restore = buttons.addButton("恢复自动匹配", QDialogButtonBox.ButtonRole.ResetRole)
        restore.setEnabled(bool(selected))
        restore.clicked.connect(lambda: dialog.done(2))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        result = dialog.exec()
        if result == 2:
            self.portrait_settings.remove(key)
        elif result == QDialog.DialogCode.Accepted and choices.currentItem():
            self.portrait_settings.setValue(key, choices.currentItem().data(Qt.ItemDataRole.UserRole))
        self.show_equipment_media(name, self.record)

    @staticmethod
    def portrait_key(name):
        return name.encode("utf-8").hex()

    @staticmethod
    def read_scaled_image(path, target_size):
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        if not reader.canRead():
            return QPixmap()
        size = reader.size()
        if size.isValid():
            reader.setScaledSize(size.scaled(target_size, Qt.AspectRatioMode.KeepAspectRatio))
        picture = QPixmap.fromImage(reader.read())
        return picture.scaled(
            target_size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        ) if not picture.isNull() else picture

    def stop_spine_preview(self):
        if self.spine_preview is not None:
            self.spine_preview.stop_preview()
        self.portrait_stack.setCurrentWidget(self.avatar)

    def set_portrait_frame(self, picture):
        if self.transparent_portrait.isChecked():
            from ..media.portrait_preview import transparent_gray_matte

            picture = transparent_gray_matte(picture)
        self.static_portrait = picture
        self.fit_static_portrait(self.portrait_stack.size())

    def fit_static_portrait(self, size):
        self.avatar.setPixmap(self.static_portrait.scaled(size, Qt.AspectRatioMode.KeepAspectRatio,
                                                          Qt.TransformationMode.SmoothTransformation))

    def change_portrait_background(self, transparent):
        self.portrait_settings.setValue("transparentGray", transparent)
        self.refresh_portrait()

    def set_portrait_note(self, text):
        self.portrait_note.setText(text)
        self.portrait_note.setVisible(bool(text))

    def set_spine_pose(self, pose):
        self.spine_pose.set_pose(pose)

    def refresh_portrait(self):
        if self.portrait_role:
            self.show_portrait(self.portrait_role)

    def linked_spine(self, name, pose):
        key = self.portrait_key(name)
        linked = self.portrait_settings.value(f"Spine/角色/{pose}/{key}", "", type=str)
        if linked:
            return linked
        legacy = self.portrait_settings.value(f"Spine/角色/{key}", "", type=str)
        if legacy == "-":
            return "-"
        if legacy:
            folder = Path(legacy)
            kind = asset_pose(folder)
            if kind is None:
                skeletons = list(folder.glob("*.skel"))
                kind = asset_pose(skeletons[0]) if len(skeletons) == 1 else None
            if (kind or BATTLE) == pose:
                return legacy
        return ""

    def spine_folder(self, name, pose):
        linked = self.linked_spine(name, pose)
        if linked:
            return None if linked == "-" else Path(linked)
        return default_asset(self.root, name, pose)

    def standing_options(self, name, linked, pose=STANDING):
        costumes = standing_costumes(self.root, name, battle=pose == BATTLE)
        if not costumes or linked in ("", "-"):
            return costumes, "00"
        manual = Path(linked).resolve()
        for costume in costumes:
            for take in costume.takes:
                if take.folder == manual:
                    return costumes, costume.code
        return costumes + (Costume("manual", "手动关联", (StandingTake(manual),)),), "manual"

    def costume_prefix(self, name, pose):
        group = "装扮" if pose == STANDING else "战斗装扮"
        return f"Spine/{group}/{self.portrait_key(name)}"

    def choose_standing_take(self, name, linked, pose):
        costumes, default_costume = self.standing_options(name, linked, pose)
        self.costume_controls.setVisible(bool(costumes))
        if not costumes:
            return None
        prefix = self.costume_prefix(name, pose)
        code = self.portrait_settings.value(prefix, default_costume, type=str)
        if not any(costume.code == code for costume in costumes):
            code = default_costume
        replace_portrait_choices(self.spine_costume, ((c.title, c.code) for c in costumes), code)
        costume = costumes[self.spine_costume.currentIndex()]
        self.spine_costume.setToolTip(costume.title)
        default_take = next((take.folder.name for take in costume.takes if str(take.folder) == linked), "")
        version = self.portrait_settings.value(f"{prefix}/{costume.code}", default_take, type=str)
        titles = ["默认版本", "其他版本"] if len(costume.takes) <= 2 else [
            "默认版本", *(f"其他版本 {i}" for i in range(1, len(costume.takes)))
        ]
        replace_portrait_choices(self.spine_version, ((title, take.folder.name) for title, take in zip(titles, costume.takes)), version)
        self.version_controls.setVisible(len(costume.takes) > 1)
        return costume.takes[self.spine_version.currentIndex()]

    def change_standing_costume(self):
        prefix = self.costume_prefix(self.portrait_role, self.spine_pose.current_pose())
        self.portrait_settings.setValue(prefix, self.spine_costume.currentData())
        self.refresh_portrait()

    def change_standing_version(self):
        prefix = self.costume_prefix(self.portrait_role, self.spine_pose.current_pose())
        costume = self.spine_costume.currentData()
        self.portrait_settings.setValue(f"{prefix}/{costume}", self.spine_version.currentData())
        self.refresh_portrait()

    def spine_action_key(self, name, pose):
        key = f"Spine/动作/{pose}/{self.portrait_key(name)}"
        return f"{key}/{self.standing_take.folder.name}" if self.standing_take else key

    def show_portrait(self, name):
        key = self.portrait_key(name)
        pose = self.spine_pose.current_pose()
        linked = self.linked_spine(name, pose)
        self.standing_take = self.choose_standing_take(name, linked, pose)
        folder = self.standing_take.folder if self.standing_take and linked != "-" else self.spine_folder(name, pose)
        imported = current_asset_library(self.root)
        self.current_spine = None
        self.remove_spine_asset.setText("取消手动站立关联" if pose == STANDING else "取消当前姿态的关联")
        self.remove_spine_asset.setEnabled(bool(linked and linked != "-") if pose == STANDING else folder is not None)
        self.set_portrait_note("")
        if folder is not None:
            try:
                self.current_spine = load_asset(folder)
                if self.standing_take and self.standing_take.animations:
                    self.current_spine = replace(self.current_spine, animations=self.standing_take.animations)
            except (OSError, ValueError, TypeError) as error:
                self.set_portrait_note(str(error))
        elif imported is not None and linked != "-":
            if self.active:
                self.spine_requested.emit(name, pose)
            note = self.imported_spine_states.get((name, pose), f"打开详情时读取{POSE_NAMES[pose]}素材。")
            self.set_portrait_note(note)
        else:
            self.set_portrait_note(f"还没有关联{POSE_NAMES[pose]} Spine。")
        asset = self.current_spine
        self.select_spine_motion.setEnabled(bool(asset and asset.animations))
        self.select_spine_runtime.setEnabled(asset is not None)
        if asset and self.active:
            configured = self.portrait_settings.value(f"Spine/播放器/{asset.version}", "", type=str)
            runtime = runtime_files(self.root, asset.version, configured)
            if runtime:
                if self.spine_preview is None:
                    from ..media.spine_preview import SpinePreview

                    self.spine_preview = SpinePreview(self.portrait_stack)
                    self.portrait_stack.addWidget(self.spine_preview)
                animation = self.portrait_settings.value(self.spine_action_key(name, pose), "", type=str)
                if animation not in asset.animations:
                    animation = asset.idle
                self.portrait_stack.setCurrentWidget(self.spine_preview)
                self.spine_preview.display_asset(asset, runtime, animation)
                self.gear_backdrop_timer.start()
                return
            self.set_portrait_note(f"请在「立绘」菜单选择本机的 Spine {asset.version} 播放器。")

        self.stop_spine_preview()
        path = self.portrait_settings.value(key, "", type=str)
        self.clear_portrait_action.setEnabled(bool(path))
        picture = self.read_scaled_image(path, PORTRAIT_SIZE) if path and Path(path).suffix.lower() != ".gif" else QPixmap()
        if picture.isNull() and imported is not None:
            if self.imported_artwork is None or self.imported_artwork[0] != imported:
                self.imported_artwork = imported, GalleryArtwork(self.root)
            fallback = self.imported_artwork[1].for_role(name, {})
            if fallback:
                picture = self.read_scaled_image(str(fallback), PORTRAIT_SIZE)
        if picture.isNull():
            self.static_portrait = QPixmap()
            self.avatar.setText(name[:1])
        else:
            self.set_portrait_frame(picture)

    def pick_spine_asset(self, pose):
        name = self.portrait_role
        libraries = standing_libraries(self.root) + asset_libraries(self.root) if pose == STANDING else asset_libraries(self.root)
        start = self.standing_take.folder if pose == STANDING and self.standing_take else self.spine_folder(name, pose)
        start = start or (libraries[0] if libraries else self.root)
        folder = QFileDialog.getExistingDirectory(self, f"选择{POSE_NAMES[pose]} Spine 素材", str(start))
        if not folder:
            return
        try:
            asset = load_asset(Path(folder))
            inferred = asset_pose(asset.skeleton)
            if inferred and inferred != pose:
                raise ValueError(f"这是{POSE_NAMES[inferred]}素材，请在对应姿态下关联。")
        except (OSError, ValueError, TypeError) as error:
            self.set_portrait_note(str(error))
            return
        key = self.portrait_key(name)
        self.portrait_settings.setValue(f"Spine/角色/{pose}/{key}", folder)
        self.portrait_settings.remove(f"Spine/动作/{pose}/{key}")
        if pose == STANDING:
            costumes, code = self.standing_options(name, folder)
            if costumes:
                self.portrait_settings.setValue(f"Spine/装扮/{key}", code)
                self.portrait_settings.setValue(f"Spine/装扮/{key}/{code}", Path(folder).name)
        self.set_spine_pose(pose)
        self.show_portrait(name)

    def pick_spine_runtime(self):
        version = self.current_spine.version
        folder = QFileDialog.getExistingDirectory(self, f"选择 Spine {version} 播放器目录")
        if not folder:
            return
        if not all((Path(folder) / filename).is_file() for filename in ("spine-player.js", "spine-player.css")):
            self.set_portrait_note("目录内需要有 spine-player.js 和 spine-player.css。")
            return
        self.portrait_settings.setValue(f"Spine/播放器/{version}", folder)
        self.show_portrait(self.portrait_role)

    def pick_spine_motion(self):
        name = self.portrait_role
        asset = self.current_spine
        if not asset or not asset.animations:
            return
        action, ok = QInputDialog.getItem(self, "Spine 动作", "循环播放", asset.animations, editable=False)
        if ok:
            pose = self.spine_pose.current_pose()
            self.portrait_settings.setValue(self.spine_action_key(name, pose), action)
            self.show_portrait(name)

    def clear_spine_asset(self):
        name = self.portrait_role
        key = self.portrait_key(name)
        pose = self.spine_pose.current_pose()
        self.portrait_settings.setValue(f"Spine/角色/{pose}/{key}", "-")
        self.portrait_settings.remove(f"Spine/动作/{pose}/{key}")
        self.show_portrait(name)

    def pick_portrait(self):
        name = self.portrait_role
        path, _ = QFileDialog.getOpenFileName(
            self, "选择静态封面", "", "图片 (*.png *.jpg *.jpeg *.webp)"
        )
        if not path:
            return
        picture = self.read_scaled_image(path, PORTRAIT_SIZE)
        if picture.isNull():
            self.set_portrait_note("无法读取这张图片，请选择其他文件。")
            return
        self.portrait_settings.setValue(self.portrait_key(name), path)
        self.refresh_portrait()

    def clear_portrait(self):
        name = self.portrait_role
        self.portrait_settings.remove(self.portrait_key(name))
        self.refresh_portrait()
