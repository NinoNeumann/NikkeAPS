import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PySide6.QtCore import QProcess, QSettings, Qt
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication
from qfluentwidgets import FluentWindow, isDarkTheme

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
