import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PySide6.QtCore import QProcess, QSettings
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication

from nikkeaps.ui.desktop_app import MainWindow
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
        self.window.portrait_settings = QSettings(str(self.root / "settings.ini"), QSettings.Format.IniFormat)
        self.addCleanup(self.window.close)
        self.window.open_latest()
        self.window.search.setText("历史角色")
        self.window.navigation.setCurrentRow(1)

    def save_batch(self, time, records):
        batch = self.root / "runs" / time
        batch.mkdir(parents=True)
        (batch / "records.json").write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        return batch

    def finish_worker(self, batch, collected, code=0):
        self.window.job_path = self.root / "job.json"
        self.window.process = QProcess(self.window)
        report = {"结果目录": str(batch), "已采集": collected, "未采集": [], "待核对": []}
        self.window.job_path.with_suffix(".result.json").write_text(
            json.dumps({"report": report}, ensure_ascii=False), encoding="utf-8"
        )
        self.window.finish_job(code, QProcess.ExitStatus.NormalExit)

    def test_successful_run_selects_records_without_manual_refresh(self):
        records = {"测试角色": {"head": {"攻击": 9.0}}}
        batch = self.save_batch("20260101-125000", records)
        self.finish_worker(batch, list(records))

        self.assertEqual(self.window.current_batch, batch)
        self.assertEqual(self.window.records, records)
        self.window.navigation.setCurrentRow(2)
        self.assertEqual(self.window.role_title.text(), "测试角色")
        self.assertEqual(self.window.gear_fields["head"].itemAtPosition(0, 1).widget().text(), "9.00%")

    def test_empty_run_preserves_current_results(self):
        batch = self.save_batch("20260101-125000", {})
        self.finish_worker(batch, [], code=1)

        self.assertEqual(self.window.current_batch, self.previous)
        self.assertEqual(self.window.search.text(), "历史角色")

    def test_portrait_pose_switch_emits_only_for_a_new_user_selection(self):
        switch = self.window.spine_pose
        changes = QSignalSpy(switch.poseChanged)
        switch.buttons[BATTLE].click()
        switch.buttons[BATTLE].click()
        self.assertEqual(switch.current_pose(), BATTLE)
        self.assertEqual(changes.count(), 1)

        self.window.set_spine_pose(STANDING)
        self.assertEqual(switch.current_pose(), STANDING)
        self.assertEqual(changes.count(), 1)
