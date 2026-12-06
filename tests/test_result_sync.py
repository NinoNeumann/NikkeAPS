import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PySide6.QtCore import QProcess, QSettings, Qt
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication
from qfluentwidgets import FluentWindow, isDarkTheme

from nikkeaps.media.gallery_traits import BADGE_CACHE, PROFILE_FILE
from nikkeaps.ui.main_window import MainWindow
from nikkeaps.media.spine_assets import BATTLE, STANDING


class ResultSyncTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["nikkeaps-tests", "-platform", "offscreen"])

    def setUp(self):
        workdir = TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        self.root = Path(workdir.name).resolve()
        self.previous = self.save_batch("20260101-120000", {"历史角色": {"head": {"攻击": 5.0}}})
        self.window = MainWindow(self.root)
        self.results = self.window.results
        self.extract = self.window.extract
        self.card = self.results.card
        self.card.portrait_settings = QSettings(str(self.root / "settings.ini"), QSettings.Format.IniFormat)
        self.addCleanup(self.window.close)
        self.window.open_latest()
        self.results.search.setText("历史角色")
        self.window.open_extract()

    def save_batch(self, time, records):
        batch = self.root / "runs" / time
        batch.mkdir(parents=True)
        (batch / "records.json").write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        return batch

    def finish_worker(self, batch, collected, code=0):
        self.extract.job_path = self.root / "job.json"
        self.extract.process = QProcess(self.extract)
        report = {"结果目录": str(batch), "已采集": collected, "未采集": [], "待核对": []}
        self.extract.job_path.with_suffix(".result.json").write_text(
            json.dumps({"report": report}, ensure_ascii=False), encoding="utf-8"
        )
        self.extract.finish_job(code, QProcess.ExitStatus.NormalExit)

    def test_successful_run_selects_records_without_manual_refresh(self):
        records = {"测试角色": {"head": {"攻击": 9.0}}}
        batch = self.save_batch("20260101-125000", records)
        self.finish_worker(batch, list(records))

        self.assertEqual(self.results.current_batch, batch)
        self.assertEqual(self.results.records, records)
        self.window.switchTo(self.results)
        self.assertEqual(self.card.role_title.text(), "测试角色")
        self.assertEqual(self.card.gear_fields["head"].itemAtPosition(0, 1).widget().text(), "9.00%")

    def test_empty_run_preserves_current_results(self):
        batch = self.save_batch("20260101-125000", {})
        self.finish_worker(batch, [], code=1)

        self.assertEqual(self.results.current_batch, self.previous)
        self.assertEqual(self.results.search.text(), "历史角色")

    def test_home_keeps_full_roster_summary_when_a_targeted_run_finishes(self):
        unnamed = "顺位 003（身份待核对）"
        full = self.save_batch("20260101-123000", {"角色甲": {}, "角色乙": {}, unnamed: {}})
        (full / "完成情况.json").write_text(json.dumps({
            "模式": "按游戏列表全部导入", "账号名单已确认到底": True, "名单总数": 4,
            "本轮目标数": 4, "身份待核对角色数": 1, "待核对": [
                {"role": "顺位 3", "error": "角色详情名称未确认"},
                {"role": "角色甲", "error": "头部：装备等级采用 Top 1：01，待核实；arms：装备等级未识别"},
                {"role": "角色甲", "error": "head：装备等级未识别"},
                {"role": "角色乙", "error": "收藏品：有字段尚未确认"},
            ],
        }, ensure_ascii=False), encoding="utf-8")
        for folder, item in (("001-角色甲", {"rarity": "SSR"}), ("002-角色乙", {"state": "not_equipped"})):
            path = full / folder
            path.mkdir()
            (path / "角色养成.json").write_text(json.dumps({"collectible": item}), encoding="utf-8")
        badges = {"角色甲": {"rarity": "SSR", "element": "风压", "burst": "II"},
                  "角色乙": {"rarity": "SR", "element": "燃烧", "burst": "I"}}
        (full / BADGE_CACHE).write_text(json.dumps(badges), encoding="utf-8")
        profiles = {"角色甲": {**badges["角色甲"], "profession": "辅助型"},
                    "角色乙": {**badges["角色乙"], "burst": "III", "profession": "火力型"}}
        (self.root / PROFILE_FILE).write_text(json.dumps(profiles), encoding="utf-8")
        retry = self.save_batch("20260101-124000", {"角色甲": {}})
        (retry / "完成情况.json").write_text(json.dumps({
            "模式": "按游戏列表全部导入", "账号名单已确认到底": True, "名单总数": 4, "本轮目标数": 1,
        }, ensure_ascii=False), encoding="utf-8")
        targeted = self.save_batch("20260101-125000", {"角色乙": {}})
        self.finish_worker(targeted, ["角色乙"])

        home = self.window.home
        self.assertEqual(home.batch, full)
        self.assertEqual(home.role_count.text(), "4 位")
        self.assertEqual(home.capture_count.text(), "3 / 4")
        self.assertEqual(home.identity_review.text(), "1 位")
        self.assertEqual(home.level_review.text(), "2 项")
        self.assertEqual(home.collectible_bar.counts, {
            "R": 0, "SR": 0, "SSR": 1, "not_equipped": 1, "unknown": 2,
        })
        self.assertEqual(self.results.current_batch, targeted)
        home.browse.click()
        gallery = self.window.gallery
        self.assertIs(self.window.stackedWidget.currentWidget(), gallery)
        self.assertEqual(gallery.batch, full)
        self.assertEqual(gallery.grid.count(), 3)
        for field, value in (("rarity", "SSR"), ("element", "风压"), ("profession", "辅助型"), ("burst", "II")):
            picker = gallery.trait_filters[field]
            picker.setCurrentIndex(picker.findData(value))
        self.assertEqual(gallery.grid.count(), 1)
        self.assertEqual(gallery.grid.item(0).text(), "角色甲")
        for picker in gallery.trait_filters.values():
            picker.setCurrentIndex(0)
        picker = gallery.trait_filters["profession"]
        picker.setCurrentIndex(picker.findData(""))
        self.assertEqual(gallery.grid.count(), 2)
        self.assertIn("职业未核实", gallery.grid.item(0).toolTip())
        picker.setCurrentIndex(0)
        gallery.collection_filter.setCurrentIndex(2)
        self.assertEqual(gallery.grid.count(), 1)
        gallery.grid.itemClicked.emit(gallery.grid.item(0))
        self.assertIs(self.window.stackedWidget.currentWidget(), self.results)
        self.assertEqual(self.results.card.role_title.text(), "角色甲")
        self.window.open_latest()
        self.assertEqual(self.results.current_batch, full)

    def test_home_explains_missing_full_roster_data(self):
        home = self.window.home
        self.assertIn("暂无全量采集结果", home.batch_label.text())
        self.assertEqual(home.role_count.text(), "—")
        self.assertEqual(home.collectible_bar.counts, {})
        self.assertEqual(home.batch, self.previous)

    def test_portrait_pose_switch_emits_only_for_a_new_user_selection(self):
        switch = self.card.spine_pose
        changes = QSignalSpy(switch.poseChanged)
        switch.buttons[BATTLE].click()
        switch.buttons[BATTLE].click()
        self.assertEqual(switch.current_pose(), BATTLE)
        self.assertEqual(changes.count(), 1)

        self.card.set_spine_pose(STANDING)
        self.assertEqual(switch.current_pose(), STANDING)
        self.assertEqual(changes.count(), 1)

    def test_fluent_navigation_and_system_theme(self):
        self.assertIsInstance(self.window, FluentWindow)
        page = self.window.stackedWidget
        self.window.navigationInterface.widget(self.window.home.objectName()).click()
        self.assertIs(page.currentWidget(), self.window.home)
        self.window.navigationInterface.widget(self.results.objectName()).click()
        self.assertIs(page.currentWidget(), self.results)
        self.assertTrue(self.card.active)
        self.window.navigationInterface.widget(self.extract.objectName()).click()
        self.assertIs(page.currentWidget(), self.extract)
        self.assertFalse(self.card.active)

        self.window.system_theme_changed(Qt.ColorScheme.Dark)
        self.assertTrue(isDarkTheme())
        self.assertIn("rgba(40, 42, 59, 211)", self.card.styleSheet())
        self.window.system_theme_changed(Qt.ColorScheme.Light)
        self.assertFalse(isDarkTheme())
        self.assertIn("rgba(255, 255, 255, 187)", self.card.styleSheet())
