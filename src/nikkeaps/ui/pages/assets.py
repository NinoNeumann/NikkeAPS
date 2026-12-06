"""Configure and monitor the app's local game asset import."""
from pathlib import Path
import sys
from uuid import uuid4

from PySide6.QtCore import QProcess, QTimer, Signal
from PySide6.QtWidgets import QFileDialog, QFormLayout, QHBoxLayout, QWidget
from qfluentwidgets import IndeterminateProgressBar, LineEdit, PlainTextEdit

from ...data import read_object
from ...media.game_source import current_asset_library, game_asset_settings, resource_cache, write_json
from ...media.spine_assets import POSE_NAMES
from ..components import button, label, page_layout, panel


class AssetPage(QWidget):
    library_changed = Signal()
    spine_changed = Signal(str, str)

    def __init__(self, root):
        super().__init__(objectName="assetsPage")
        self.root = root
        self.process = None
        self.job = None
        self.current = None
        self.waiting = []
        self.role_states = {}
        self.timer = QTimer(self, interval=350)
        self.timer.timeout.connect(self.show_progress)
        settings = game_asset_settings(root)
        page = page_layout(self, "素材导入")
        config = panel(page, "本机素材来源")
        form = QFormLayout()
        self.game = LineEdit()
        self.game.setText(settings.get("game", ""))
        self.game.setPlaceholderText("选择包含 nikke.exe 的国服 WeGame 安装目录")
        self.game.setAccessibleName("游戏安装目录")
        self.decoder = LineEdit()
        self.decoder.setText(settings.get("decoder", ""))
        self.decoder.setPlaceholderText("可选 · 当本机缓存需要转换时使用")
        self.decoder.setAccessibleName("本机资源转换器")
        self.pick_game_button, directory = self.path_field(self.game, self.pick_game)
        self.pick_decoder_button, decoder = self.path_field(self.decoder, self.pick_decoder)
        form.addRow("游戏目录", directory)
        form.addRow("已授权的本机转换器", decoder)
        config.addLayout(form)
        config.addWidget(label("首次选择游戏目录即开始读取。打开角色详情时按需整理对应的站立或战斗素材。"))
        actions = QHBoxLayout()
        self.update_button = button("读取或更新素材", self.import_library, primary=True)
        self.cancel_button = button("停止导入", self.cancel)
        self.cancel_button.setEnabled(False)
        actions.addWidget(self.update_button)
        actions.addWidget(self.cancel_button)
        actions.addStretch()
        config.addLayout(actions)
        activity = panel(page, "导入状态", stretch=1)
        self.status = label("选择游戏目录后开始。")
        self.status.setAccessibleName("素材导入状态")
        activity.addWidget(self.status)
        self.progress = IndeterminateProgressBar()
        self.progress.stop()
        self.progress.hide()
        activity.addWidget(self.progress)
        self.log = PlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setAccessibleName("素材导入记录")
        activity.addWidget(self.log, 1)
        library = current_asset_library(root)
        if library:
            try:
                self.show_report(read_object(library.parent / "report.json"))
            except (OSError, ValueError):
                self.status.setText("已有本地素材，可点击更新重新核对。")

    def path_field(self, field, action):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(field, 1)
        picker = button("浏览…", action)
        layout.addWidget(picker)
        return picker, widget

    def pick_game(self):
        directory = QFileDialog.getExistingDirectory(self, "选择国服游戏安装目录", self.game.text())
        if directory:
            self.game.setText(directory)
            self.import_library()

    def pick_decoder(self):
        file, _ = QFileDialog.getOpenFileName(self, "选择已授权的本机转换器", self.decoder.text(), "应用程序 (*.exe)")
        if file:
            self.decoder.setText(file)

    def import_library(self):
        game = self.game.text().strip()
        if not game:
            self.pick_game()
            return
        self.clear_waiting()
        self.start_job({"action": "library", "game": game, "decoder": self.decoder.text().strip()})

    def request_spine(self, role, pose):
        if current_asset_library(self.root) is None or (role, pose) in self.role_states:
            return
        self.clear_waiting()
        self.role_states[role, pose] = f"正在读取{POSE_NAMES[pose]}素材…"
        self.waiting[:] = [{"action": "spine", "role": role, "pose": pose}]
        self.start_waiting()

    def start_waiting(self):
        if self.process is None and self.waiting:
            self.start_job(self.waiting.pop())

    def clear_waiting(self):
        for job in self.waiting:
            self.role_states.pop((job["role"], job["pose"]), None)
        self.waiting.clear()

    def start_job(self, job):
        if self.process is not None:
            return
        request = resource_cache(self.root) / "jobs" / f"{uuid4().hex}.json"
        try:
            write_json(request, job)
        except OSError as error:
            self.status.setText(f"无法建立素材任务：{error}")
            return
        self.job, self.current = request, job
        self.status.setText("正在读取本地资源…")
        self.log.clear()
        for item in (self.pick_game_button, self.pick_decoder_button, self.update_button):
            item.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.progress.show()
        self.progress.start()
        self.timer.start()
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(self.root))
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)
        entry = [] if getattr(sys, "frozen", False) else ["-m", "nikkeaps"]
        self.process.start(sys.executable, [*entry, "--game-assets-job", str(request)])

    def cancel(self):
        if self.job:
            try:
                self.job.with_suffix(".cancel").touch()
            except OSError as error:
                self.status.setText(str(error))
                return
            self.status.setText("正在停止，等待当前组处理完成。")
            self.clear_waiting()

    def show_progress(self):
        if not self.job:
            return
        try:
            with self.job.with_suffix(".log").open("rb") as stream:
                end = stream.seek(0, 2)
                stream.seek(max(end - 16384, 0))
                text = stream.read().decode("utf-8", errors="replace")
        except OSError:
            return
        if text.rstrip() != self.log.toPlainText().rstrip():
            self.log.setPlainText(text)
            bar = self.log.verticalScrollBar()
            bar.setValue(bar.maximum())

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.finished(1, self.process.exitStatus())

    def finished(self, code, _status):
        request, job = self.job, self.current
        if request is None:
            return
        self.show_progress()
        try:
            report = read_object(request.with_suffix(".result.json"))
        except (OSError, ValueError):
            report = {}
        error = report.get("error", f"素材进程异常退出（{code}）" if code else "")
        self.timer.stop()
        self.progress.stop()
        self.progress.hide()
        self.process.deleteLater()
        self.process, self.job, self.current = None, None, None
        for item in (self.pick_game_button, self.pick_decoder_button, self.update_button):
            item.setEnabled(True)
        self.cancel_button.setEnabled(False)
        request.with_suffix(".cancel").unlink(missing_ok=True)
        if job["action"] == "library":
            if error:
                self.status.setText(error)
            else:
                self.role_states.clear()
                self.show_report(report)
                self.library_changed.emit()
        else:
            role, pose = job["role"], job["pose"]
            note = error or report.get("状态", "未找到已核验资源")
            self.role_states[role, pose] = f"{POSE_NAMES[pose]}素材 · {note}"
            self.status.setText(f"{role} · {self.role_states[role, pose]}")
            self.spine_changed.emit(role, pose)
        self.start_waiting()

    def show_report(self, report):
        counts = report.get("素材", {})
        packed = " · ".join(f"{name} {value}" for name, value in counts.items())
        self.status.setText(packed or "本机未找到可导入的展示图片。")
        messages = [
            f"站立候选包 {report.get('已缓存站立候选包', 0)} · 战斗候选包 {report.get('已缓存战斗候选包', 0)}",
            *(f"{name} · {value} 个候选包" for name, value in report.get("异常", {}).items()),
        ]
        self.log.setPlainText("\n".join(messages))
