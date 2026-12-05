"""Collection settings, worker process and progress display."""
import json
from pathlib import Path
import sys
from uuid import uuid4

from PySide6.QtCore import QProcess, QTimer, Signal
from PySide6.QtWidgets import QFileDialog, QFormLayout, QHBoxLayout, QWidget
from qfluentwidgets import ComboBox, IndeterminateProgressBar, LineEdit, PlainTextEdit

from ...data import absolute_path, batch_summary, read_object
from ...paths import WORKBOOK_TEMPLATE
from ..components import button, label, open_path, page_layout, panel


class ExtractPage(QWidget):
    browse_requested = Signal(object)
    job_finished = Signal(object)

    def __init__(self, root):
        super().__init__()
        self.setObjectName("extractPage")
        self.root = root
        self.log_dir = root / "logs"
        self.process = None
        self.job_path = None
        self.run_kind = ""
        self.timer = QTimer(self, interval=400)
        self.timer.timeout.connect(self.update_log)
        page = page_layout(self, "练度提取")
        settings = {}
        settings_error = ""
        try:
            from ...launcher_settings import settings_arguments

            args = settings_arguments(self.root)
            settings = dict(zip(args[::2], args[1::2]))
        except (OSError, ValueError) as error:
            settings_error = str(error)

        self.output_roots = {
            self.root / "runs",
            Path(settings.get("--out", self.root / "runs")),
        }
        try:
            paths = read_object(self.root / "桌面设置.json").get("输出目录", [])
            self.output_roots.update(Path(path) for path in paths if isinstance(path, str))
        except (OSError, ValueError, TypeError):
            pass

        config = panel(page, "采集设置")
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(9)
        source = self.root / WORKBOOK_TEMPLATE
        self.workbook = LineEdit()
        self.workbook.setText(settings.get("--workbook", str(source)))
        self.output = LineEdit()
        self.output.setText(settings.get("--out", str(self.root / "runs")))
        self.target_mode = ComboBox()
        self.target_mode.addItems(["模板内全部角色", "指定角色", "游戏内全部已拥有角色"])
        self.targets = LineEdit()
        self.targets.setText(settings.get("--targets", ""))
        self.targets.setPlaceholderText("例如：爱丽丝、红莲")
        self.target_mode.setCurrentIndex(int(bool(self.targets.text())))
        self.targets.setEnabled(self.target_mode.currentIndex() == 1)
        self.target_mode.currentIndexChanged.connect(lambda index: self.targets.setEnabled(index == 1))
        form.addRow("Excel 模板", self.path_field(self.workbook, self.pick_workbook, "Excel 模板"))
        form.addRow("输出目录", self.path_field(self.output, self.pick_output, "输出目录"))
        form.addRow("采集范围", self.target_mode)
        form.addRow("指定角色", self.targets)
        self.target_mode.setAccessibleName("采集范围")
        self.targets.setAccessibleName("指定角色")
        config.addLayout(form)
        config.addWidget(label("开始前请将游戏停在大厅，游戏内全部导入也可从妮姬列表开始。采集时游戏保持前台，按 Esc 可停止。"))
        actions = QHBoxLayout()
        self.precheck = button("启动预检", lambda: self.start_job(check=True))
        self.start = button("开始提取", lambda: self.start_job(check=False), primary=True)
        self.run_folder = button("打开结果目录", lambda: open_path(self.run_batch))
        self.run_folder.setEnabled(False)
        self.browse_run = button("浏览我的 NIKKE", lambda: self.browse_requested.emit(self.run_batch))
        self.browse_run.setEnabled(False)
        for item in (self.precheck, self.start, self.browse_run, self.run_folder):
            actions.addWidget(item)
        actions.addStretch()
        config.addLayout(actions)
        activity = panel(page, "运行状态", stretch=1)
        self.status = label(settings_error or "等待开始")
        self.status.setAccessibleName("提取状态")
        activity.addWidget(self.status)
        self.progress = IndeterminateProgressBar()
        self.progress.setAccessibleName("采集进行中")
        self.progress.stop()
        self.progress.hide()
        activity.addWidget(self.progress)
        self.log = PlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("运行日志")
        self.log.setAccessibleName("运行日志")
        activity.addWidget(self.log, 1)
        self.run_batch = None

    @staticmethod
    def path_field(field, picker, name):
        wrap = QWidget()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 0, 0, 0)
        field.setAccessibleName(name)
        choose = button("浏览…", picker)
        choose.setAccessibleName(f"浏览{name}")
        row.addWidget(field, 1)
        row.addWidget(choose)
        return wrap

    def pick_workbook(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 Excel 模板", self.workbook.text(),
                                              "Excel 工作簿 (*.xlsx)")
        if path:
            self.workbook.setText(path)

    def pick_output(self):
        path = QFileDialog.getExistingDirectory(self, "选择输出目录", self.output.text())
        if path:
            self.output.setText(path)

    def retry_owned(self, batch):
        if self.process is not None:
            return
        try:
            report = read_object(batch / "完成情况.json")
            workbook = Path(report["模板"])
            if not workbook.is_file():
                raise ValueError("找不到这批采集使用的 Excel 模板。")
            arguments = ["--all-owned", "--owned-retry", str(batch), "--workbook",
                         str(workbook), "--out", str(batch.parent)]
        except (OSError, ValueError, KeyError) as error:
            self.status.setText(str(error))
            return
        self.start_job(check=False, arguments=arguments)

    def start_job(self, check, arguments=None):
        if self.process is not None:
            return
        self.run_kind = "预检" if check else "提取"
        try:
            if arguments is None:
                arguments = ["--check-startup"] if check else self.collect_arguments()
            self.log_dir.mkdir(parents=True, exist_ok=True)
            self.job_path = self.log_dir / f"桌面-{uuid4().hex}.json"
            self.job_path.write_text(json.dumps({"arguments": arguments}, ensure_ascii=False),
                                     encoding="utf-8")
        except (OSError, ValueError) as error:
            self.status.setText(str(error))
            return

        self.run_batch = None
        self.run_folder.setEnabled(False)
        self.browse_run.setEnabled(False)
        self.log.clear()
        self.status.setText("正在预检…" if check else "正在提取 · 按 Esc 停止")
        self.start.setEnabled(False)
        self.precheck.setEnabled(False)
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(self.root))
        self.process.finished.connect(self.finish_job)
        self.process.errorOccurred.connect(self.process_error)
        entry = [] if getattr(sys, "frozen", False) else ["-m", "nikkeaps"]
        self.progress.show()
        self.progress.start()
        self.timer.start()
        self.process.start(sys.executable, [*entry, "--collect-job", str(self.job_path)])

    def collect_arguments(self):
        source = self.workbook.text().strip()
        destination = self.output.text().strip()
        if not source or not destination:
            raise ValueError("请选择 Excel 模板和输出目录。")
        workbook = absolute_path(self.root, source)
        output = absolute_path(self.root, destination)
        if not workbook.is_file() or workbook.suffix.lower() != ".xlsx":
            raise ValueError("请选择可读取的 .xlsx 模板。")
        if output.exists() and not output.is_dir():
            raise ValueError("输出路径必须为目录。")
        arguments = ["--workbook", str(workbook), "--out", str(output)]
        if self.target_mode.currentIndex() == 2:
            arguments.append("--all-owned")
        elif self.target_mode.currentIndex() == 1:
            targets = [name.strip() for name in self.targets.text().replace("、", ",").replace("，", ",").split(",")]
            if not all(targets):
                raise ValueError("请输入角色名称，多个名称用逗号或顿号分隔。")
            arguments.extend(["--targets", ",".join(targets)])
        self.output_roots.add(output)
        settings = self.root / "桌面设置.json"
        temporary = settings.with_suffix(f".{uuid4().hex}.tmp")
        temporary.write_text(json.dumps({"输出目录": sorted(map(str, self.output_roots))},
                                        ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(settings)
        return arguments

    def update_log(self):
        if self.job_path is None:
            return
        try:
            with self.job_path.with_suffix(".log").open("rb") as stream:
                size = stream.seek(0, 2)
                stream.seek(max(0, size - 64 * 1024))
                data = stream.read().decode("utf-8", errors="replace")
        except OSError:
            return
        data = data.replace("\r\n", "\n")
        if data.rstrip("\n") == self.log.toPlainText().rstrip("\n"):
            return
        scrollbar = self.log.verticalScrollBar()
        value = scrollbar.value()
        at_end = value == scrollbar.maximum()
        self.log.setPlainText(data.rstrip("\n"))
        scrollbar.setValue(scrollbar.maximum() if at_end else value)

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.status.setText(f"无法启动{self.run_kind}：{self.process.errorString()}")
            self.clear_job()

    def finish_job(self, code, exit_status):
        self.update_log()
        try:
            result = read_object(self.job_path.with_suffix(".result.json"))
        except (OSError, ValueError):
            result = {}
        report = result.get("report")
        completed_batch = None
        if report:
            self.run_batch = Path(report["结果目录"]).resolve()
            self.run_folder.setEnabled(self.run_batch.is_dir())
            self.browse_run.setEnabled(self.run_batch.is_dir())
            if report.get("已采集") or report.get("已保存角色数"):
                completed_batch = self.run_batch
            issues = report.get("待核对", [])
            stopped = any(str(item.get("error", "")).startswith("KeyboardInterrupt:") for item in issues)
            title = "提取已停止" if stopped else ("提取完成" if code == 0 else "提取结束，有待核对项")
            self.status.setText(f"{title} · {batch_summary(report, {})}")
        elif result.get("error"):
            self.status.setText(f"{self.run_kind}失败：{result['error']}")
        elif result and code == 0 and exit_status == QProcess.ExitStatus.NormalExit:
            self.status.setText(f"{self.run_kind}完成")
        else:
            self.status.setText(f"{self.run_kind}进程异常退出，请查看日志。")
        self.clear_job()
        self.job_finished.emit(completed_batch)

    def clear_job(self):
        self.timer.stop()
        self.progress.stop()
        self.progress.hide()
        self.start.setEnabled(True)
        self.precheck.setEnabled(True)
        self.process.deleteLater()
        self.process = None
