"""Fluent application shell and coordination between the desktop pages."""
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
from qfluentwidgets import FluentIcon, FluentWindow, setThemeColor

from ..data import find_batches
from ..paths import APP_ICON
from .desktop_theme import apply_system_theme
from .pages.assets import AssetPage
from .pages.extract import ExtractPage
from .pages.home import HomePage
from .pages.my_nikke import MyNikkePage
from .pages.owned_gallery import OwnedGalleryPage


class MainWindow(FluentWindow):
    def __init__(self, root):
        super().__init__()
        self.setWindowTitle("NikkeAPS")
        self.setWindowIcon(QIcon(str(APP_ICON)))
        self.resize(1180, 805)
        self.setMinimumSize(880, 630)
        self.setMicaEffectEnabled(False)
        self.setCustomBackgroundColor("#F1F0F8", "#202027")
        setThemeColor("#6454B9")

        self.home = HomePage()
        self.extract = ExtractPage(root)
        self.gallery = OwnedGalleryPage(root)
        self.results = MyNikkePage(root)
        self.assets = AssetPage(root)
        self.addSubInterface(self.home, FluentIcon.HOME, "首页", isTransparent=True)
        self.addSubInterface(self.extract, FluentIcon.CAMERA, "练度提取", isTransparent=True)
        self.addSubInterface(self.gallery, FluentIcon.TILES, "已拥有角色", isTransparent=True)
        self.addSubInterface(self.results, FluentIcon.PEOPLE, "我的 NIKKE", isTransparent=True)
        self.addSubInterface(self.assets, FluentIcon.FOLDER, "素材导入", isTransparent=True)
        self.navigationInterface.setExpandWidth(172)
        self.navigationInterface.expand(useAni=False)

        self.home.extract_requested.connect(self.open_extract)
        self.home.results_requested.connect(self.open_owned_from_home)
        self.home.assets_requested.connect(lambda: self.switchTo(self.assets))
        self.gallery.role_requested.connect(self.open_gallery_role)
        self.results.refresh_requested.connect(self.refresh_results)
        self.results.retry_requested.connect(self.retry_owned)
        self.extract.browse_requested.connect(self.open_run_results)
        self.extract.job_finished.connect(self.refresh_results)
        self.results.card.spine_requested.connect(self.assets.request_spine)
        self.results.card.imported_spine_states = self.assets.role_states
        self.assets.library_changed.connect(self.refresh_assets)
        self.assets.spine_changed.connect(self.refresh_spine)
        self.stackedWidget.currentChanged.connect(self.page_changed)

        hints = QApplication.styleHints()
        hints.colorSchemeChanged.connect(self.system_theme_changed)
        self.system_theme_changed(hints.colorScheme())
        self.refresh_results()

    def system_theme_changed(self, scheme):
        apply_system_theme(scheme, self.results.card)

    def page_changed(self, index):
        page = self.stackedWidget.widget(index)
        if page in (self.home, self.gallery, self.results):
            self.refresh_results()
        self.results.card.set_active(page is self.results)

    def open_extract(self):
        self.switchTo(self.extract)

    def open_latest(self):
        self.switchTo(self.results)
        if self.home.batch:
            self.results.select_batch(self.home.batch)

    def open_owned_from_home(self):
        if self.home.overview:
            self.switchTo(self.gallery)
        else:
            self.open_latest()

    def open_gallery_role(self, name):
        if self.stackedWidget.currentWidget() is self.gallery and self.gallery.batch is not None:
            self.results.select_batch(self.gallery.batch)
            self.results.select_role(name)
            self.switchTo(self.results)

    def open_run_results(self, batch):
        if batch is None:
            return
        self.results.search.clear()
        self.switchTo(self.results)
        self.results.select_batch(batch)

    def retry_owned(self, batch):
        self.open_extract()
        self.extract.retry_owned(batch)

    def refresh_assets(self):
        self.gallery.artwork = None
        self.refresh_results()

    def refresh_spine(self, role, pose):
        card = self.results.card
        if card.active and card.portrait_role == role and card.spine_pose.current_pose() == pose:
            card.refresh_portrait()

    def refresh_results(self, completed_batch=None):
        try:
            batches = find_batches(self.extract.output_roots)
        except OSError as error:
            notice = f"无法读取结果目录：{error}"
            self.results.result_summary.setText(notice)
            self.home.set_batches([], error=notice)
            self.gallery.set_overview(None)
            return
        self.home.set_batches(batches)
        self.results.set_batches(batches, completed_batch)
        if self.stackedWidget.currentWidget() is self.gallery:
            self.gallery.set_overview(self.home.overview)

    def closeEvent(self, event):
        if self.extract.process is not None:
            self.extract.status.setText("任务仍在运行，请在游戏中按 Esc 停止后再关闭。")
            self.open_extract()
            event.ignore()
            return
        if self.assets.process is not None:
            self.switchTo(self.assets)
            self.assets.status.setText("素材导入正在运行，请等待完成或点击停止导入。")
            event.ignore()
            return
        self.results.card.set_active(False)
        super().closeEvent(event)
