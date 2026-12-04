"""Run the collector outside the Qt process, with a dedicated log and report."""
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
import traceback


@contextmanager
def collector_lock():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateMutexW(None, False, r"Local\NIKKEEquipmentCollector")
    error = ctypes.get_last_error()
    if not handle:
        raise ctypes.WinError(error)
    try:
        if error == 183:
            raise RuntimeError("已有采集或预检正在运行。")
        yield
    finally:
        kernel.CloseHandle(handle)


def run(job_path: Path):
    result_path = job_path.with_suffix(".result.json")
    result = {"code": 1}
    with job_path.with_suffix(".log").open("w", encoding="utf-8", buffering=1) as log:
        with redirect_stdout(log), redirect_stderr(log):
            original_argv = sys.argv
            try:
                job = json.loads(job_path.read_text(encoding="utf-8"))
                with collector_lock():
                    from . import oneclick

                    sys.argv = [original_argv[0], *job["arguments"]]
                    result["code"] = oneclick.main()
                    if oneclick.LAST_REPORT:
                        result["report"] = oneclick.LAST_REPORT
            except (Exception, KeyboardInterrupt, SystemExit) as error:
                traceback.print_exc()
                result["error"] = str(error) or type(error).__name__
            finally:
                sys.argv = original_argv
    result_path.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    return result["code"]
